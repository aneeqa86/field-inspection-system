import { beforeEach, describe, expect, it } from 'vitest'
import { resetTokenCache } from '../src/arcgis.js'
import { getStatus, handleStatus, MAX_BYTES, MAX_ROWS, resetStatusCache, shapeStatus, SUBMISSION_FIELDS, type RawSource } from '../src/status.js'
import { env, FakeArcGIS, URLS } from './fake-arcgis.js'

const NOW = Date.UTC(2026, 10, 29, 12, 0, 0)
const zeros = { inspectionsToday: 0, failedOrHighToday: 0, openWorkOrders: 0 }

function sub (i: number, extra: Record<string, unknown> = {}) {
  const hex = i.toString(16).padStart(4, '0')
  return {
    inspection_id: `INS-20261129${String(1000 + i).slice(-4)}-${hex}`, asset_id: 'VALV-000123', asset_type: 'VALVE', condition_score: 4,
    result: 'FAIL', max_severity: 3, inspected_on: NOW - i * 60_000, processing_status: 'WO_CREATED',
    app2_workorder_id: `WO-20261129${String(1000 + i).slice(-4)}-${hex}`,
    // Fields that must never leave the server:
    inspector: 'Crew Member Name', notes: 'phone 0500000000', globalid: '{AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE}', sign_off_name: 'Someone',
    ...extra
  }
}

describe('shapeStatus (response shaping)', () => {
  it('keeps only the safe fields', () => {
    const body = shapeStatus([{ source: 'demo', submissions: [sub(1)], workOrders: [], counts: zeros }], {}, NOW)
    const json = JSON.stringify(body)
    for (const banned of ['Crew Member Name', '0500000000', 'AAAAAAAA', 'Someone', 'inspector', 'notes', 'globalid']) expect(json).not.toContain(banned)
    expect(Object.keys(body.rows[0]).sort()).toEqual(['assetId', 'assetType', 'conditionScore', 'date', 'highSeverity', 'processing', 'reference',
      'result', 'source', 'workOrder'].sort())
  })

  it('links each inspection to its work order, with status and priority from the work order table', () => {
    const s = sub(1)
    const body = shapeStatus([{ source: 'demo', submissions: [s], counts: zeros,
      workOrders: [{ inspection_id: s.inspection_id, workorder_id: s.app2_workorder_id, status: 'IN_PROGRESS', priority: 'P2', assigned_to: 'X' }] }], {}, NOW)
    expect(body.rows[0].workOrder).toEqual({ id: s.app2_workorder_id, status: 'IN_PROGRESS', priority: 'P2' })
    expect(JSON.stringify(body)).not.toContain('assigned_to')
  })

  it('reports none / pending / capped instead of a work order', () => {
    const rows = shapeStatus([{ source: 'demo', counts: zeros, workOrders: [], submissions: [
      sub(1, { processing_status: 'NO_ACTION', app2_workorder_id: null, result: 'PASS', max_severity: 0 }),
      sub(2, { processing_status: null, app2_workorder_id: null }),
      sub(3, { processing_status: 'CAPPED', app2_workorder_id: null })
    ] }], {}, NOW).rows
    expect(rows.map(r => [r.processing, r.workOrder])).toEqual([['done', null], ['pending', null], ['capped', null]])
  })

  it('drops rows with invalid identifiers and nulls invalid values', () => {
    const body = shapeStatus([{ source: 'demo', workOrders: [], counts: zeros, submissions: [
      sub(1, { asset_id: '<script>' }), sub(2, { inspection_id: 'x' }), sub(3, { asset_type: 'BOMB' }),
      sub(4, { condition_score: 9, result: 'MAYBE', app2_workorder_id: 'WO-evil' })
    ] }], {}, NOW)
    expect(body.rows).toHaveLength(1)
    expect(body.rows[0]).toMatchObject({ conditionScore: null, result: null, workOrder: null })
  })

  it('caps rows at 20, newest first, and flags truncation', () => {
    const subs = Array.from({ length: 30 }, (_, i) => sub(i + 1))
    const body = shapeStatus([{ source: 'demo', submissions: subs, workOrders: [], counts: zeros }], {}, NOW)
    expect(body.rows).toHaveLength(MAX_ROWS)
    expect(body.truncated).toBe(true)
    expect(body.rows[0].date! > body.rows[1].date!).toBe(true)
    expect(JSON.stringify(body).length).toBeLessThanOrEqual(MAX_BYTES)
  })

  it('handles empty data', () => {
    const body = shapeStatus([{ source: 'demo', submissions: [], workOrders: [], counts: zeros }], {}, NOW)
    expect(body).toMatchObject({ ok: true, rows: [], truncated: false, summary: zeros, sources: ['demo'] })
  })

  it('sanitises counts and sums sources', () => {
    const raw: RawSource[] = [
      { source: 'demo', submissions: [], workOrders: [], counts: { inspectionsToday: 3, failedOrHighToday: -2, openWorkOrders: Number.NaN } },
      { source: 'production', submissions: [], workOrders: [], counts: { inspectionsToday: 2, failedOrHighToday: 1, openWorkOrders: 4 } }
    ]
    expect(shapeStatus(raw, {}, NOW).summary).toEqual({ inspectionsToday: 5, failedOrHighToday: 1, openWorkOrders: 4 })
  })

  it('passes only https links from the environment', () => {
    const ok = shapeStatus([], { APP2_URL: 'https://app2.example.test', DEMO_FORM_URL: 'https://survey123.arcgis.com/share/abc' }, NOW).links
    expect(ok.app2Url).toBe('https://app2.example.test/')
    const bad = shapeStatus([], { APP2_URL: 'javascript:alert(1)', DEMO_FORM_URL: 'http://plain.example.test' }, NOW).links
    expect(bad).toEqual({ app2Url: null, demoFormUrl: null })
  })
})

describe('getStatus against the ArcGIS fake', () => {
  let fake: FakeArcGIS
  beforeEach(() => {
    resetTokenCache()
    resetStatusCache()
    fake = new FakeArcGIS()
    fake.now = NOW
    fake.add(URLS.demoSubmissions, { ...sub(1), CreationDate: NOW - 60_000 })
    fake.add(URLS.demoSubmissions, { ...sub(2, { result: 'PASS', max_severity: 0, processing_status: 'NO_ACTION', app2_workorder_id: null }), CreationDate: NOW - 120_000 })
    fake.add(URLS.demoWorkOrders, { inspection_id: sub(1).inspection_id, workorder_id: sub(1).app2_workorder_id, status: 'OPEN', priority: 'P2' })
    fake.add(URLS.submissions, { ...sub(5), CreationDate: NOW - 30_000 })
  })

  it('reads the demo sandbox only by default, asking ArcGIS for allow-listed fields only', async () => {
    const body = await getStatus(env(), fake.fetch, NOW)
    expect(body.sources).toEqual(['demo'])
    expect(body.summary).toEqual({ inspectionsToday: 2, failedOrHighToday: 1, openWorkOrders: 1 })
    expect(body.rows.map(r => r.workOrder?.status ?? 'none')).toEqual(['OPEN', 'none'])
    const queried = fake.calls.filter(c => c.url.endsWith('/query') && c.body.get('outFields'))
    for (const c of queried) {
      for (const f of (c.body.get('outFields') ?? '').split(',')) expect([...SUBMISSION_FIELDS, 'workorder_id', 'status', 'priority']).toContain(f)
    }
    expect(fake.calls.some(c => c.url.startsWith(URLS.submissions))).toBe(false)
  })

  it('includes crew inspections only when STATUS_INCLUDE_PRODUCTION=true', async () => {
    const body = await getStatus(env({ STATUS_INCLUDE_PRODUCTION: 'true' }), fake.fetch, NOW)
    expect(body.sources).toEqual(['demo', 'production'])
    expect(body.rows.map(r => r.source)).toEqual(['demo', 'demo', 'production']) // newest inspection first
  })

  it('caches for about 60 seconds', async () => {
    await getStatus(env(), fake.fetch, NOW)
    const calls = fake.calls.length
    await getStatus(env(), fake.fetch, NOW + 59_000)
    expect(fake.calls.length).toBe(calls)
    await getStatus(env(), fake.fetch, NOW + 61_000)
    expect(fake.calls.length).toBeGreaterThan(calls)
  })

  it('serves GET with a CDN cache header, 405 for other methods, 503 without detail on failure', async () => {
    const ok = await handleStatus(new Request('https://x/api/status'), env(), fake.fetch, NOW)
    expect(ok.status).toBe(200)
    expect(ok.headers.get('cache-control')).toMatch(/s-maxage=60/)
    expect((await handleStatus(new Request('https://x/api/status', { method: 'POST' }), env(), fake.fetch, NOW)).status).toBe(405)
    resetStatusCache()
    for (let i = 0; i < 4; i++) fake.failNext.push({ match: /FieldInspections_Demo\/FeatureServer\/0\/query/, status: 502 })
    const bad = await handleStatus(new Request('https://x/api/status'), env(), fake.fetch, NOW)
    expect(bad.status).toBe(503)
    expect(await bad.json()).toEqual({ ok: false, error: 'status unavailable' })
  })
})
