import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { configStatus, validateConfig, ConfigError } from '../src/config.js'
import { memoryLogger, redact } from '../src/log.js'
import { EmailNotifier, LogNotifier, notifySafely, selectNotifier, TeamsNotifier, type WorkOrderEvent } from '../src/notifier.js'
import { parsePayload, PayloadError, serviceNameOf } from '../src/payload.js'
import { checkSignature, checkUrlToken, readBodyLimited, signBody, tokenFromPath } from '../src/security.js'
import {
  assess, buildInspectionSummary, buildWorkOrder, capReached, parseDefects, parseSubmission, sqlTimestamp, utcDayStart,
  ValidationError, workOrderId, workOrderType
} from '../src/workorders.js'
import { env, SECRET_TOKEN, SIGNING_KEY } from './fake-arcgis.js'

const app2 = JSON.parse(readFileSync(new URL('../../config/app2-schema.json', import.meta.url), 'utf8')) as {
  tables: Array<{ name: string, fields: Array<[string, string, number, boolean, string | null, string]> }>
  domains: Record<string, Array<[string, string]>>
}
const app2Fields = (t: string) => new Map(app2.tables.find(x => x.name === t)!.fields.map(f => [f[0], f]))
const NOW = Date.UTC(2026, 10, 29, 12, 0, 0)

const sub = (o: Record<string, unknown> = {}) => parseSubmission({
  objectid: 7, globalid: '{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}', inspection_id: 'INS-202611291130-ab12', asset_id: 'PIPE-000001',
  asset_type: 'PIPE', observed_condition: 3, install_year: 1970, inspected_on: NOW, inspector: 'crew.one', notes: '', ...o
})

describe('config validation', () => {
  it('accepts a complete configuration', () => {
    const c = validateConfig(env())
    expect(c.credentials.kind).toBe('appCredentials')
    expect(c.demo.dailyCap).toBe(3)
    expect(c.notifier).toBe('log')
  })
  it('prefers an API key over app credentials', () => {
    expect(validateConfig(env({ ARCGIS_API_KEY: 'k' })).credentials.kind).toBe('apiKey')
  })
  it('rejects short secrets, bad URLs, bad caps and incomplete notifiers, listing every problem', () => {
    try {
      validateConfig(env({ WEBHOOK_URL_TOKEN: 'short', SUBMISSIONS_URL: 'http://x/FeatureServer/0', DEMO_DAILY_CAP: '-1', NOTIFIER: 'teams' }))
      throw new Error('should fail')
    } catch (e) {
      expect(e).toBeInstanceOf(ConfigError)
      const p = (e as ConfigError).problems.join('\n')
      expect(p).toMatch(/WEBHOOK_URL_TOKEN/)
      expect(p).toMatch(/SUBMISSIONS_URL/)
      expect(p).toMatch(/DEMO_DAILY_CAP/)
      expect(p).toMatch(/TEAMS_WEBHOOK_URL/)
    }
  })
  it('requires credentials', () => {
    expect(() => validateConfig(env({ ARCGIS_CLIENT_ID: '', ARCGIS_CLIENT_SECRET: '' }))).toThrow(/ARCGIS_API_KEY/)
  })
  it('health status reports presence only, never values', () => {
    const s = configStatus(env())
    expect(s.ok).toBe(true)
    expect(JSON.stringify(s)).not.toContain(SECRET_TOKEN)
    expect(configStatus({}).missing).toContain('credentials')
  })
})

describe('security', () => {
  it('checks the URL token in constant time and only on the webhook path', () => {
    expect(checkUrlToken(`/api/webhook/${SECRET_TOKEN}`, SECRET_TOKEN)).toBe(true)
    expect(checkUrlToken(`/api/webhook/${SECRET_TOKEN}x`, SECRET_TOKEN)).toBe(false)
    expect(checkUrlToken('/api/webhook/short', 'short')).toBe(false)
    expect(tokenFromPath('/api/other/' + SECRET_TOKEN)).toBeNull()
  })
  it('verifies the x-esriHook-Signature HMAC in both formats', () => {
    const body = '[{"a":1}]'
    const hex = signBody(body, SIGNING_KEY)
    expect(checkSignature(body, `sha256=${hex}`, SIGNING_KEY)).toBe(true)
    expect(checkSignature(body, hex.toUpperCase(), SIGNING_KEY)).toBe(true)
    expect(checkSignature(body + ' ', `sha256=${hex}`, SIGNING_KEY)).toBe(false)
    expect(checkSignature(body, 'sha256=nothex', SIGNING_KEY)).toBe(false)
    expect(checkSignature(body, null, SIGNING_KEY)).toBe(false)
  })
  it('limits the body size', async () => {
    const big = new Request('https://x/api', { method: 'POST', body: 'x'.repeat(70 * 1024) })
    expect(await readBodyLimited(big)).toBeNull()
  })
})

describe('payload parsing', () => {
  it('reads service, layer and server generations, never trusting the URL host', () => {
    const [e] = parsePayload(JSON.stringify([{ serviceName: 'FieldInspections', layerId: 0,
      changesUrl: 'https://anything/x/FeatureServer/extractChanges?serverGens=[12,34]&async=true', events: ['FeaturesCreated'] }]))
    expect(e).toEqual({ serviceName: 'FieldInspections', layerId: 0, serverGens: [12, 34], changeTypes: ['FeaturesCreated'] })
  })
  it('tolerates a missing or odd changesUrl (falls back to the sweep)', () => {
    expect(parsePayload('{"serviceName":"S","layerId":0}')[0].serverGens).toBeNull()
    expect(parsePayload('{"serviceName":"S","layerId":0,"changesUrl":"https://x/?serverGens=[5,1]"}')[0].serverGens).toBeNull()
  })
  it('rejects junk', () => {
    expect(() => parsePayload('not json')).toThrow(PayloadError)
    expect(() => parsePayload('[]')).toThrow(PayloadError)
    expect(() => parsePayload('{"serviceName":"a/b","layerId":0}')).toThrow(PayloadError)
    expect(() => parsePayload('{"serviceName":"S","layerId":-2}')).toThrow(PayloadError)
    expect(parsePayload('{"serviceName":"S"}')[0].layerId).toBe(-1)
  })
  it('derives the service name from a layer URL', () => {
    expect(serviceNameOf('https://h/o/arcgis/rest/services/FieldInspections_Demo/FeatureServer/0')).toBe('FieldInspections_Demo')
  })
})

describe('work-order logic', () => {
  it('validates submissions', () => {
    expect(() => sub({ asset_id: "PIPE-1' OR 1=1" })).toThrow(ValidationError)
    expect(() => sub({ asset_type: 'VALVE' })).toThrow(/does not match/)
    expect(() => sub({ inspection_id: 'x' })).toThrow(/inspection_id/)
    expect(() => sub({ observed_condition: 9 })).toThrow(/observed_condition/)
    expect(sub().assetType).toBe('PIPE')
  })
  it('keeps only App 2 defect codes and valid severities', () => {
    expect(parseDefects([{ defect_type: 'leak', severity: 'high' }, { defect_type: 'EVIL', severity: 'HIGH' }, { defect_type: 'NONE', severity: 'LOW' }]))
      .toEqual([{ defectType: 'LEAK', severity: 'HIGH', component: '' }])
  })
  it('assesses with the shared scoring rules', () => {
    const a = assess(sub(), [{ defectType: 'CORROSION', severity: 'MEDIUM', component: 'P_BARREL' }], NOW)
    // observed 3, worst MEDIUM (3), age 56 -> 4 -> FAIL, P2
    expect(a).toMatchObject({ score: 4, result: 'FAIL', priority: 'P2', needsWorkOrder: true, defectCodes: ['CORROSION'] })
    expect(assess(sub({ observed_condition: 1, install_year: 2015 }), [], NOW)).toMatchObject({ score: 1, result: 'PASS', needsWorkOrder: false })
  })
  it('uses deterministic work order IDs within the App 2 field length', () => {
    expect(workOrderId('INS-202611291130-ab12')).toBe('WO-202611291130-ab12')
    expect(workOrderId('INS-202611291130-ab12').length).toBeLessThanOrEqual(24)
  })
  it('chooses the work order type', () => {
    const s = sub()
    expect(workOrderType(assess(sub({ observed_condition: 5 }), [], NOW), sub({ observed_condition: 5 }), NOW)).toBe('REPLACE')
    expect(workOrderType(assess(s, [{ defectType: 'SEIZED', severity: 'HIGH', component: 'V_SPINDLE' }], NOW), s, NOW)).toBe('EXERCISE')
    expect(workOrderType(assess(s, [{ defectType: 'LEAK', severity: 'HIGH', component: 'P_JOINT' }], NOW), s, NOW)).toBe('REPAIR')
  })
  it('builds App 2 records that match the App 2 contract exactly', () => {
    const s = sub()
    const a = assess(s, [{ defectType: 'LEAK', severity: 'CRITICAL', component: 'P_JOINT' }], NOW)
    const wo = buildWorkOrder(s, a, '{G}', NOW, false)
    const woFields = app2Fields('WorkOrders')
    for (const [k, v] of Object.entries(wo)) {
      expect(woFields.has(k), k).toBe(true)
      const [, type, len, , domain] = woFields.get(k)!
      if (type === 'esriFieldTypeString' && typeof v === 'string') expect(v.length, k).toBeLessThanOrEqual(len)
      if (domain && v !== null) expect(app2.domains[domain].map(d => d[0]), k).toContain(v)
    }
    expect(wo).toMatchObject({ pipe_guid: '{G}', valve_guid: null, priority: 'P1', due_on: NOW + 2 * 86_400_000 })
    const ins = buildInspectionSummary(s, a, '{G}')
    const insFields = app2Fields('Inspections')
    for (const k of Object.keys(ins)) expect(insFields.has(k), k).toBe(true)
    expect(ins).toMatchObject({ source: 'SURVEY', defects: 'LEAK', condition_score: 5 })
  })
  it('daily cap helpers', () => {
    expect(utcDayStart(Date.UTC(2026, 10, 29, 23, 59))).toBe(Date.UTC(2026, 10, 29))
    expect(capReached(25, 25)).toBe(true)
    expect(capReached(24, 25)).toBe(false)
    expect(capReached(0, 0)).toBe(true) // cap 0 switches the demo path off
    expect(sqlTimestamp(Date.UTC(2026, 0, 2, 3, 4, 5))).toBe("TIMESTAMP '2026-01-02 03:04:05'")
  })
})

describe('notifier selection', () => {
  const ev: WorkOrderEvent = { workOrderId: 'WO-1', inspectionId: 'INS-1', assetId: 'VALV-000001', assetType: 'VALVE', priority: 'P1',
    score: 5, result: 'FAIL', defects: ['LEAK'], dueOn: NOW, demo: true }
  const ok = async () => new Response('{}', { status: 200 })
  it('defaults to log, picks Teams or email when configured', () => {
    const log = memoryLogger()
    expect(selectNotifier({ notifier: 'log' }, ok, log)).toBeInstanceOf(LogNotifier)
    expect(selectNotifier({ notifier: 'teams', teamsWebhookUrl: 'https://t' }, ok, log)).toBeInstanceOf(TeamsNotifier)
    expect(selectNotifier({ notifier: 'email', email: { provider: 'resend', apiKey: 'k', from: 'a@x', to: 'b@x' } }, ok, log)).toBeInstanceOf(EmailNotifier)
    expect(selectNotifier({ notifier: 'teams' }, ok, log)).toBeInstanceOf(LogNotifier)
  })
  it('builds an Adaptive Card for Teams and provider requests for email', () => {
    const card = JSON.stringify(TeamsNotifier.body(ev))
    expect(card).toContain('application/vnd.microsoft.card.adaptive')
    expect(card).toContain('[DEMO] P1 work order WO-1')
    const sg = new EmailNotifier({ provider: 'sendgrid', apiKey: 'k', from: 'a@x', to: 'b@x, c@x' }, ok).request(ev)
    expect(sg.url).toBe('https://api.sendgrid.com/v3/mail/send')
    expect(JSON.parse(String(sg.init.body)).personalizations[0].to).toEqual([{ email: 'b@x' }, { email: 'c@x' }])
  })
  it('never throws when a channel fails', async () => {
    const log = memoryLogger()
    const failing = new TeamsNotifier('https://t', async () => new Response('', { status: 500 }))
    expect(await notifySafely(failing, ev, log)).toBe(false)
    expect(log.lines.join()).toMatch(/notification failed/)
  })
})

describe('log redaction', () => {
  it('masks secrets by key and in URLs', () => {
    expect(redact({ token: 'abc', nested: { client_secret: 'x' }, url: 'https://h/q?token=abc&x=1', path: '/api/webhook/SECRET' }))
      .toEqual({ token: '[redacted]', nested: { client_secret: '[redacted]' }, url: 'https://h/q?token=[redacted]&x=1', path: '/api/webhook/[redacted]' })
  })
})
