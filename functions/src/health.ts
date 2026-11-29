// Health checks for scripts/smoke_test_org.py.
//   GET /api/health                     presence of every setting (never values); no ArcGIS calls.
//   GET /api/health?deep=1  + header    authorization: Bearer <WEBHOOK_URL_TOKEN>
//                                       also gets an ArcGIS token, reads every configured layer, and proves write access
//                                       by adding and deleting one marker row in the DEMO sandbox Inspections table.
//                                       Production App 2 tables are only read, never written by the health check.
import { ArcGISClient, type FetchLike } from './arcgis.js'
import { configStatus, validateConfig, type Env } from './config.js'
import { createLogger } from './log.js'
import { checkUrlToken } from './security.js'

export const VERSION = '1.1.0'

export async function handleHealth (request: Request, env: Env, fetchFn: FetchLike): Promise<Response> {
  const headers = { 'cache-control': 'no-store' }
  const status = configStatus(env)
  const base = { service: 'field-inspection-system', version: VERSION, checks: status.checks, missing: status.missing }
  const url = new URL(request.url)
  if (url.searchParams.get('deep') !== '1') return Response.json({ ok: status.ok, ...base }, { status: status.ok ? 200 : 503, headers })
  if (!status.ok) return Response.json({ ok: false, ...base }, { status: 503, headers })
  const cfg = validateConfig(env)
  const bearer = (request.headers.get('authorization') ?? '').replace(/^Bearer\s+/i, '')
  if (!checkUrlToken(`/api/webhook/${bearer}`, cfg.webhookUrlToken)) return Response.json({ ok: false, error: 'not found' }, { status: 404, headers })

  const log = createLogger(cfg.logLevel, 'health')
  const client = new ArcGISClient(cfg.credentials, fetchFn, log, { retries: 1, baseDelayMs: 200, now: Date.now })
  const layers: Record<string, string> = {
    submissions: cfg.production.submissionsUrl, workOrders: cfg.production.workOrdersUrl, inspections: cfg.production.inspectionsUrl,
    demoSubmissions: cfg.demo.submissionsUrl, demoWorkOrders: cfg.demo.workOrdersUrl, demoInspections: cfg.demo.inspectionsUrl,
    pipes: cfg.assets.PIPE, valves: cfg.assets.VALVE, hydrants: cfg.assets.HYDRANT
  }
  const read: Record<string, boolean | string> = {}
  let ok = true
  try {
    await client.token()
  } catch (e) {
    return Response.json({ ok: false, ...base, credentials: cfg.credentials.kind, token: String(e) }, { status: 503, headers })
  }
  for (const [k, u] of Object.entries(layers)) {
    try { await client.count(u, '1=0'); read[k] = true } catch (e) { read[k] = String(e).slice(0, 200); ok = false }
  }
  let write: boolean | string = false
  try {
    const marker = `INS-000000000000-${Math.random().toString(16).slice(2, 6).padEnd(4, '0')}`
    const res = await client.applyEdits(cfg.demo.inspectionsUrl, { adds: [{ attributes: { inspection_id: marker, source: 'SURVEY', notes: 'health check marker, deleted immediately' } }] })
    const oid = res.addResults[0]?.objectId
    if (oid !== undefined) await client.applyEdits(cfg.demo.inspectionsUrl, { deletes: [oid] })
    write = true
  } catch (e) {
    write = String(e).slice(0, 200)
    ok = false
  }
  return Response.json({ ok, ...base, credentials: cfg.credentials.kind, read, demoWrite: write }, { status: ok ? 200 : 503, headers })
}
