// Public, read-only status feed for the "Field Inspection Status" page (GET /api/status). Demo data.
//
// Privacy by construction: the queries ask only for an allow-list of fields, and shapeStatus() rebuilds every row from
// validated values, so inspector names, notes, signatures, photos, locations and GlobalIDs can never reach the response.
// Demo (sandbox) layers are always included; production layers only when STATUS_INCLUDE_PRODUCTION=true.
import { ArcGISClient, sqlString, type FetchLike } from './arcgis.js'
import { validateConfig, type Config, type Env } from './config.js'
import { createLogger, type Logger } from './log.js'
import { sqlTimestamp, utcDayStart } from './workorders.js'

export const MAX_ROWS = 20
export const MAX_BYTES = 24_000
export const CACHE_SECONDS = 60
export const SUBMISSION_FIELDS = ['inspection_id', 'asset_id', 'asset_type', 'condition_score', 'result', 'max_severity', 'inspected_on',
  'processing_status', 'app2_workorder_id', 'CreationDate'] as const
export const WORK_ORDER_FIELDS = ['inspection_id', 'workorder_id', 'status', 'priority'] as const
const OPEN_WO = "status NOT IN ('DONE', 'CANCELLED') AND inspection_id LIKE 'INS-%-%'" // only work orders raised from Survey123

const REFERENCE = /^INS-\d{12}-[0-9a-f]{4}$/
const ASSET_ID = /^(PIPE|VALV|HYDR)-\d{6}$/
const WO_ID = /^WO-\d{12}-[0-9a-f]{4}$/
const ASSET_TYPES = new Set(['PIPE', 'VALVE', 'HYDRANT'])
const WO_STATUS = new Set(['OPEN', 'ASSIGNED', 'IN_PROGRESS', 'ON_HOLD', 'DONE', 'CANCELLED'])
const PRIORITY = new Set(['P1', 'P2', 'P3', 'P4'])
const PROCESSING: Record<string, StatusRow['processing']> = { WO_CREATED: 'done', NO_ACTION: 'done', CAPPED: 'capped', ERROR: 'error' }

export type Source = 'demo' | 'production'

export interface StatusRow {
  reference: string
  assetId: string
  assetType: 'PIPE' | 'VALVE' | 'HYDRANT'
  conditionScore: number | null
  result: 'PASS' | 'FAIL' | null
  highSeverity: boolean
  date: string | null
  processing: 'pending' | 'done' | 'capped' | 'error'
  workOrder: { id: string, status: string | null, priority: string | null } | null
  source: Source
}

export interface StatusSummary { inspectionsToday: number, failedOrHighToday: number, openWorkOrders: number }

export interface StatusBody {
  ok: true
  generatedAt: string
  sources: Source[]
  summary: StatusSummary
  rows: StatusRow[]
  truncated: boolean
  links: { app2Url: string | null, demoFormUrl: string | null }
}

export interface RawSource {
  source: Source
  submissions: Array<Record<string, unknown>>
  workOrders: Array<Record<string, unknown>>
  counts: StatusSummary
}

function count (n: unknown): number {
  const v = Number(n)
  return Number.isFinite(v) && v >= 0 ? Math.min(Math.floor(v), 1_000_000) : 0
}

function safeUrl (value: string | undefined): string | null {
  if (!value) return null
  try {
    const u = new URL(value)
    return u.protocol === 'https:' ? u.toString() : null
  } catch {
    return null
  }
}

/** Rebuilds each row from validated values only; anything unexpected is dropped or nulled. Pure, unit-tested. */
export function shapeStatus (raw: RawSource[], env: Env, now: number): StatusBody {
  const rows: StatusRow[] = []
  for (const src of raw) {
    const wo = new Map<string, Record<string, unknown>>()
    for (const w of src.workOrders) if (typeof w.inspection_id === 'string') wo.set(w.inspection_id, w)
    for (const s of src.submissions) {
      const reference = typeof s.inspection_id === 'string' ? s.inspection_id : ''
      const assetId = typeof s.asset_id === 'string' ? s.asset_id.toUpperCase() : ''
      const assetType = typeof s.asset_type === 'string' ? s.asset_type : ''
      if (!REFERENCE.test(reference) || !ASSET_ID.test(assetId) || !ASSET_TYPES.has(assetType)) continue
      const score = Number(s.condition_score)
      const when = Number(s.inspected_on ?? s.CreationDate)
      const w = wo.get(reference)
      const woId = typeof w?.workorder_id === 'string' && WO_ID.test(w.workorder_id) ? w.workorder_id
        : typeof s.app2_workorder_id === 'string' && WO_ID.test(s.app2_workorder_id) ? s.app2_workorder_id : null
      rows.push({
        reference,
        assetId,
        assetType: assetType as StatusRow['assetType'],
        conditionScore: Number.isInteger(score) && score >= 1 && score <= 5 ? score : null,
        result: s.result === 'PASS' || s.result === 'FAIL' ? s.result : null,
        highSeverity: Number(s.max_severity) >= 3,
        date: Number.isFinite(when) && when > 0 ? new Date(when).toISOString() : null,
        processing: PROCESSING[String(s.processing_status)] ?? 'pending',
        workOrder: woId ? {
          id: woId,
          status: typeof w?.status === 'string' && WO_STATUS.has(w.status) ? w.status : null,
          priority: typeof w?.priority === 'string' && PRIORITY.has(w.priority) ? w.priority : null
        } : null,
        source: src.source
      })
    }
  }
  rows.sort((a, b) => (b.date ?? '').localeCompare(a.date ?? ''))
  const body: StatusBody = {
    ok: true,
    generatedAt: new Date(now).toISOString(),
    sources: raw.map(r => r.source),
    summary: raw.reduce((acc, r) => ({
      inspectionsToday: acc.inspectionsToday + count(r.counts.inspectionsToday),
      failedOrHighToday: acc.failedOrHighToday + count(r.counts.failedOrHighToday),
      openWorkOrders: acc.openWorkOrders + count(r.counts.openWorkOrders)
    }), { inspectionsToday: 0, failedOrHighToday: 0, openWorkOrders: 0 }),
    rows: rows.slice(0, MAX_ROWS),
    truncated: rows.length > MAX_ROWS,
    links: { app2Url: safeUrl(env.APP2_URL), demoFormUrl: safeUrl(env.DEMO_FORM_URL) }
  }
  // Hard cap on the response size: drop the oldest rows until it fits.
  while (body.rows.length > 0 && JSON.stringify(body).length > MAX_BYTES) {
    body.rows.pop()
    body.truncated = true
  }
  return body
}

export function includeProduction (env: Env): boolean {
  return (env.STATUS_INCLUDE_PRODUCTION ?? '').trim().toLowerCase() === 'true'
}

async function readSource (client: ArcGISClient, source: Source, submissionsUrl: string, workOrdersUrl: string, now: number): Promise<RawSource> {
  const today = `CreationDate >= ${sqlTimestamp(utcDayStart(now))}`
  const recent = await client.query(submissionsUrl, {
    where: '1=1', outFields: SUBMISSION_FIELDS.join(','), orderByFields: 'CreationDate DESC', resultRecordCount: String(MAX_ROWS)
  })
  const submissions = recent.features.map(f => f.attributes)
  const refs = submissions.map(s => s.inspection_id).filter((r): r is string => typeof r === 'string' && REFERENCE.test(r))
  const workOrders = refs.length
    ? (await client.query(workOrdersUrl, { where: `inspection_id IN (${refs.map(sqlString).join(', ')})`, outFields: WORK_ORDER_FIELDS.join(',') }))
        .features.map(f => f.attributes)
    : []
  const [inspectionsToday, failedOrHighToday, openWorkOrders] = await Promise.all([
    client.count(submissionsUrl, today),
    client.count(submissionsUrl, `${today} AND (result = 'FAIL' OR max_severity >= 3)`),
    client.count(workOrdersUrl, OPEN_WO)
  ])
  return { source, submissions, workOrders, counts: { inspectionsToday, failedOrHighToday, openWorkOrders } }
}

let cache: { expires: number, body: StatusBody } | null = null
export function resetStatusCache (): void { cache = null }

export async function getStatus (env: Env, fetchFn: FetchLike, now: number, log?: Logger): Promise<StatusBody> {
  if (cache && cache.expires > now) return cache.body
  const cfg: Config = validateConfig(env)
  const logger = log ?? createLogger(cfg.logLevel, 'status')
  const client = new ArcGISClient(cfg.credentials, fetchFn, logger, { retries: 1, baseDelayMs: 200, now: () => now })
  const raw = [await readSource(client, 'demo', cfg.demo.submissionsUrl, cfg.demo.workOrdersUrl, now)]
  if (includeProduction(env)) raw.push(await readSource(client, 'production', cfg.production.submissionsUrl, cfg.production.workOrdersUrl, now))
  const body = shapeStatus(raw, env, now)
  cache = { expires: now + CACHE_SECONDS * 1000, body }
  return body
}

export async function handleStatus (request: Request, env: Env, fetchFn: FetchLike, now = Date.now()): Promise<Response> {
  if (request.method !== 'GET') return Response.json({ ok: false, error: 'method not allowed' }, { status: 405 })
  try {
    const body = await getStatus(env, fetchFn, now)
    return Response.json(body, { headers: { 'cache-control': `public, max-age=0, s-maxage=${CACHE_SECONDS}, stale-while-revalidate=${CACHE_SECONDS}` } })
  } catch (e) {
    createLogger('warn', 'status').error('status unavailable', { error: String(e) })
    return Response.json({ ok: false, error: 'status unavailable' }, { status: 503, headers: { 'cache-control': 'no-store' } })
  }
}
