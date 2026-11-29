import { beforeEach, describe, expect, it } from 'vitest'
import { resetTokenCache } from '../src/arcgis.js'
import { handleSweep, handleWebhook } from '../src/handler.js'
import { memoryLogger } from '../src/log.js'
import { signBody } from '../src/security.js'
import { env, FakeArcGIS, HOST, SECRET_TOKEN, SIGNING_KEY, URLS } from './fake-arcgis.js'

const VALVE_GUID = '{11111111-2222-3333-4444-555555555555}'
let fake: FakeArcGIS

function submission (overrides: Record<string, unknown> = {}) {
  return {
    globalid: '{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}', inspection_id: 'INS-202611291130-ab12', asset_id: 'VALV-000123', asset_type: 'VALVE',
    observed_condition: 2, install_year: 1990, inspected_on: fake.now - 3_600_000, inspector: 'crew.one', notes: 'Weeping at gland',
    condition_score: 4, processing_status: null, ...overrides
  }
}

function payload (service = 'FieldInspections', layerId = 0, gens = '[100,105]', changesHost = 'https://attacker.example') {
  return JSON.stringify([{ name: 'inspections', layerId, orgId: 'org', serviceName: service, lastUpdatedTime: fake.now,
    changesUrl: `${changesHost}/org/ArcGIS/rest/services/${service}/FeatureServer/extractChanges?serverGens=${gens}&async=true`,
    events: ['FeaturesCreated'] }])
}

function request (body: string, opts: { token?: string, signature?: string | null } = {}) {
  const headers: Record<string, string> = { 'content-type': 'application/json' }
  const sig = opts.signature === undefined ? `sha256=${signBody(body, SIGNING_KEY)}` : opts.signature
  if (sig !== null) headers['x-esriHook-Signature'] = sig
  return new Request(`https://fn.example.test/api/webhook/${opts.token ?? SECRET_TOKEN}`, { method: 'POST', body, headers })
}

async function run (body: string, opts: Parameters<typeof request>[1] = {}, e = env()) {
  const logger = memoryLogger()
  const res = await handleWebhook(request(body, opts), e, { fetch: fake.fetch, now: () => fake.now, logger, retry: { retries: 2, baseDelayMs: 1 } })
  return { res, json: await res.json() as { ok: boolean, outcomes: Array<{ status: string, workOrderId?: string }>, ignored: number }, logger }
}

beforeEach(() => {
  resetTokenCache()
  fake = new FakeArcGIS()
  fake.add(URLS.valves, { asset_id: 'VALV-000123', GlobalID: VALVE_GUID })
})

describe('authentication', () => {
  it('404s on a wrong URL token without touching ArcGIS', async () => {
    const { res } = await run(payload(), { token: 'x'.repeat(40) })
    expect(res.status).toBe(404)
    expect(fake.calls).toHaveLength(0)
  })

  it('401s on a missing or wrong signature', async () => {
    expect((await run(payload(), { signature: null })).res.status).toBe(401)
    expect((await run(payload(), { signature: 'sha256=' + '0'.repeat(64) })).res.status).toBe(401)
    expect(fake.calls).toHaveLength(0)
  })

  it('400s on a malformed payload', async () => {
    expect((await run('{"serviceName": "../etc"}')).res.status).toBe(400)
  })

  it('500s, without detail, when configuration is incomplete', async () => {
    const { res, json } = await run(payload(), {}, env({ WEBHOOK_SIGNATURE_KEY: 'short' }))
    expect(res.status).toBe(500)
    expect(JSON.stringify(json)).not.toMatch(/short|WEBHOOK/)
  })
})

describe('production path', () => {
  it('creates one work order and one inspection summary for a failed inspection', async () => {
    const oid = fake.add(URLS.submissions, submission())
    fake.add(URLS.defects, { parentglobalid: 'AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE', defect_type: 'LEAK', severity: 'HIGH', defect_component: 'V_BODY' })
    const { res, json } = await run(payload())
    expect(res.status).toBe(200)
    expect(json.outcomes).toEqual([{ objectId: oid, status: 'WO_CREATED', workOrderId: 'WO-202611291130-ab12' }])
    const wo = fake.table(URLS.workOrders).rows
    expect(wo).toHaveLength(1)
    expect(wo[0]).toMatchObject({ workorder_id: 'WO-202611291130-ab12', valve_guid: VALVE_GUID, asset_guid: VALVE_GUID, pipe_guid: null,
      priority: 'P2', status: 'OPEN', type: 'REPAIR', inspection_id: 'INS-202611291130-ab12', asset_type: 'VALVE' })
    expect(fake.table(URLS.inspections).rows[0]).toMatchObject({ source: 'SURVEY', condition_score: 4, defects: 'LEAK', valve_guid: VALVE_GUID })
    expect(fake.table(URLS.submissions).rows[0]).toMatchObject({ processing_status: 'WO_CREATED', app2_workorder_id: 'WO-202611291130-ab12' })
    expect(fake.table(URLS.demoWorkOrders).rows).toHaveLength(0)
  })

  it('is idempotent: the same event delivered twice creates one work order', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    await run(payload())
    const second = await run(payload())
    expect(second.json.outcomes[0].status).toBe('ALREADY_DONE')
    expect(fake.table(URLS.workOrders).rows).toHaveLength(1)
    expect(fake.table(URLS.inspections).rows).toHaveLength(1)
  })

  it('does not duplicate when the work order exists but the write-back was lost', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    await run(payload())
    fake.table(URLS.submissions).rows[0].processing_status = null // simulate a crash after the insert
    const again = await run(payload())
    expect(again.json.outcomes[0].status).toBe('WO_EXISTED')
    expect(fake.table(URLS.workOrders).rows).toHaveLength(1)
  })

  it('removes a duplicate created by a concurrent delivery', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    const orig = fake.fetch
    let injected = false
    fake.fetch = async (input, init) => {
      const r = await orig(input, init)
      // Right after our insert, a parallel delivery inserts the same work order.
      if (!injected && String(input) === `${URLS.workOrders}/applyEdits` && new URLSearchParams(String(init?.body)).get('adds')) {
        injected = true
        fake.add(URLS.workOrders, { workorder_id: 'WO-202611291130-ab12', inspection_id: 'INS-202611291130-ab12' })
      }
      return r
    }
    const { logger } = await run(payload())
    expect(fake.table(URLS.workOrders).rows).toHaveLength(1)
    expect(logger.lines.join('\n')).toMatch(/duplicate created by a concurrent delivery/)
  })

  it('passed inspection: summary only, no work order', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 1, condition_score: 1 }))
    const { json } = await run(payload())
    expect(json.outcomes[0].status).toBe('NO_ACTION')
    expect(fake.table(URLS.workOrders).rows).toHaveLength(0)
    expect(fake.table(URLS.inspections).rows).toHaveLength(1)
  })

  it('high-severity defect on an otherwise passing asset still raises a work order', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 1, install_year: 2020 }))
    fake.add(URLS.defects, { parentglobalid: 'AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE', defect_type: 'MISSING_MARKER', severity: 'HIGH', defect_component: 'V_COVER' })
    const { json } = await run(payload())
    expect(json.outcomes[0].status).toBe('WO_CREATED')
  })

  it('recomputes the score instead of trusting the submitted one', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5, condition_score: 1 }))
    const { json, logger } = await run(payload())
    expect(json.outcomes[0].status).toBe('WO_CREATED')
    expect(fake.table(URLS.workOrders).rows[0].priority).toBe('P1')
    expect(logger.lines.join('\n')).toMatch(/submitted score differs/)
  })

  it('marks invalid or unknown-asset submissions as ERROR', async () => {
    fake.add(URLS.submissions, submission({ asset_id: 'DROP TABLE' }))
    fake.add(URLS.submissions, submission({ asset_id: 'VALV-999999', inspection_id: 'INS-202611291130-cd34', globalid: '{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEE0}' }))
    const { json } = await run(payload())
    expect(json.outcomes.map(o => o.status)).toEqual(['ERROR', 'ERROR'])
    expect(fake.table(URLS.workOrders).rows).toHaveLength(0)
  })

  it('never calls the changesUrl host from the payload', async () => {
    fake.add(URLS.submissions, submission())
    await run(payload('FieldInspections', 0, '[1,2]', 'https://attacker.example'))
    expect(fake.calls.every(c => c.url.startsWith(HOST) || c.url.includes('oauth2/token'))).toBe(true)
    expect(fake.calls.some(c => c.url === `${HOST}/FieldInspections/FeatureServer/extractChanges`)).toBe(true)
  })

  it('ignores services it is not configured for, but treats any layer of a configured service as a trigger', async () => {
    const a = await run(payload('SomeOtherService'))
    expect(a.json.ignored).toBe(1)
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    const b = await run(payload('FieldInspections', 1)) // e.g. a defects-layer change, or an unexpected layerId
    expect(b.json.ignored).toBe(0)
    expect(b.json.outcomes[0].status).toBe('WO_CREATED')
  })

  it('accepts a payload without layerId and processes each service once per delivery', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    const body = JSON.stringify([{ serviceName: 'FieldInspections' }, { serviceName: 'FieldInspections', layerId: 1 }])
    const { res, json } = await run(body)
    expect(res.status).toBe(200)
    expect(json.outcomes).toHaveLength(1)
  })

  it('logs the payload shape, never its values, when rejecting', async () => {
    const { logger } = await run(JSON.stringify([{ serviceName: 'bad/name', changesUrl: 'https://secret.example/x' }]))
    const all = logger.lines.join('\n')
    expect(all).toMatch(/"serviceName":"string"/)
    expect(all).not.toContain('secret.example')
  })

  it('retries transient errors and still succeeds', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    fake.failNext.push({ match: /WaterNetworkAssets\/FeatureServer\/7\/applyEdits/, status: 503 })
    fake.failNext.push({ match: /FieldInspections\/FeatureServer\/0\/query/, arcgisCode: 504 })
    const { res } = await run(payload())
    expect(res.status).toBe(200)
    expect(fake.table(URLS.workOrders).rows).toHaveLength(1)
  })

  it('returns 503 when ArcGIS stays down, so the delivery can be retried', async () => {
    fake.add(URLS.submissions, submission())
    for (let i = 0; i < 5; i++) fake.failNext.push({ match: /FieldInspections\/FeatureServer\/0\/query/, status: 502 })
    const { res } = await run(payload())
    expect(res.status).toBe(503)
  })

  it('works with an API key instead of app credentials', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    const { res } = await run(payload(), {}, env({ ARCGIS_API_KEY: 'test-api-key', ARCGIS_CLIENT_ID: '', ARCGIS_CLIENT_SECRET: '' }))
    expect(res.status).toBe(200)
    expect(fake.calls.some(c => c.url.includes('oauth2/token'))).toBe(false)
  })
})

describe('demo path', () => {
  it('writes to the sandbox tables, never to App 2 production tables', async () => {
    fake.add(URLS.demoSubmissions, submission({ observed_condition: 5, is_demo: 'no' })) // is_demo is ignored: the service decides
    const { json } = await run(payload('FieldInspections_Demo'))
    expect(json.outcomes[0].status).toBe('WO_CREATED')
    expect(fake.table(URLS.demoWorkOrders).rows).toHaveLength(1)
    expect(String(fake.table(URLS.demoWorkOrders).rows[0].description)).toMatch(/Demo data \(public demo form, sandbox\)/)
    expect(fake.table(URLS.workOrders).rows).toHaveLength(0)
    expect(fake.table(URLS.inspections).rows).toHaveLength(0)
  })

  it('stops at the daily cap (counted on server-set CreationDate)', async () => {
    for (let i = 0; i < 3; i++) fake.add(URLS.demoInspections, { inspection_id: `INS-202611290000-000${i}` })
    fake.add(URLS.demoInspections, { inspection_id: 'INS-202611280000-old0', CreationDate: fake.now - 2 * 86_400_000 })
    fake.add(URLS.demoSubmissions, submission({ observed_condition: 5 }))
    const { json } = await run(payload('FieldInspections_Demo'))
    expect(json.outcomes[0].status).toBe('CAPPED')
    expect(fake.table(URLS.demoWorkOrders).rows).toHaveLength(0)
    expect(fake.table(URLS.demoSubmissions).rows[0].processing_status).toBe('CAPPED')
  })
})

describe('logging', () => {
  it('never writes the URL token, signing key or ArcGIS token to the log', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    const { logger } = await run(payload())
    const all = logger.lines.join('\n')
    expect(all).not.toContain(SECRET_TOKEN)
    expect(all).not.toContain(SIGNING_KEY)
    expect(all).not.toContain('app-token')
  })
})

describe('scheduled sweep', () => {
  const sweep = async (token: string | null, method = 'POST') => {
    const headers: Record<string, string> = token ? { authorization: `Bearer ${token}` } : {}
    const res = await handleSweep(new Request('https://fn.example.test/api/sweep', { method, headers }), env(),
      { fetch: fake.fetch, now: () => fake.now, logger: memoryLogger(), retry: { retries: 1, baseDelayMs: 1 } })
    return { res, json: await res.json() as { ok: boolean, outcomes: Array<{ path: string, status: string }> } }
  }

  it('rejects a missing or wrong token without touching ArcGIS', async () => {
    expect((await sweep(null)).res.status).toBe(404)
    expect((await sweep('x'.repeat(40))).res.status).toBe(404)
    expect((await sweep(SECRET_TOKEN, 'GET')).res.status).toBe(405)
    expect(fake.calls).toHaveLength(0)
  })

  it('processes unprocessed submissions on both services, then finds nothing on the next run', async () => {
    fake.add(URLS.submissions, submission({ observed_condition: 5 }))
    fake.add(URLS.demoSubmissions, submission({ observed_condition: 1, inspection_id: 'INS-202611291130-cd34' }))
    const first = await sweep(SECRET_TOKEN)
    expect(first.res.status).toBe(200)
    expect(first.json.outcomes.map(o => `${o.path}:${o.status}`)).toEqual(['production:WO_CREATED', 'demo:NO_ACTION'])
    expect(fake.table(URLS.workOrders).rows).toHaveLength(1)
    const second = await sweep(SECRET_TOKEN)
    expect(second.json.outcomes).toEqual([])
  })
})
