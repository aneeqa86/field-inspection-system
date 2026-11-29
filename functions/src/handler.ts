// Webhook handler: feature-layer webhook (FieldInspections or FieldInspections_Demo) -> work order and inspection
// summary in App 2 (production) or in the demo sandbox tables. Demo data.
//
// Never trusts the payload. Order of operations:
//   1. URL token (404 if wrong), body size limit, HMAC signature (401 if wrong), payload shape (400).
//   2. Map the event to a CONFIGURED submissions layer by service name. The path (production or demo) comes from
//      which service changed, never from a field in the record (is_demo is user-supplied).
//   3. Find changed object IDs with extractChanges on the configured service URL, plus a sweep of unprocessed records
//      (catches missed or retried deliveries).
//   4. For each record: re-read it and its defects with server-side credentials, validate, recompute the score,
//      resolve the asset's GlobalID in App 2, then write idempotently (deterministic IDs, look-before-write,
//      duplicate clean-up) and record the outcome on the submission.
import { ArcGISClient, ArcGISError, sqlString, type FetchLike } from './arcgis.js'
import { ConfigError, validateConfig, type Config, type Env } from './config.js'
import { createLogger, type Logger } from './log.js'
import { notifySafely, selectNotifier, type Notifier } from './notifier.js'
import { describeShape, layerIdOf, parsePayload, PayloadError, serviceNameOf, serviceUrlOf, type WebhookEvent } from './payload.js'
import { checkSignature, checkUrlToken, readBodyLimited, SIGNATURE_HEADER } from './security.js'
import {
  assess, buildInspectionSummary, buildWorkOrder, capReached, FINAL_STATES, parseDefects, parseSubmission,
  sqlTimestamp, utcDayStart, ValidationError, workOrderId, type Submission
} from './workorders.js'

export type Path = 'production' | 'demo'
export const MAX_RECORDS_PER_CALL = 25

export interface Deps {
  fetch: FetchLike
  now: () => number
  logger?: Logger
  retry?: { retries: number, baseDelayMs: number }
}

export interface Outcome { objectId: number, status: string, workOrderId?: string, reason?: string }

interface Target {
  path: Path
  submissionsUrl: string
  defectsUrl: string
  workOrdersUrl: string
  inspectionsUrl: string
}

const json = (body: unknown, status = 200) => Response.json(body, { status, headers: { 'cache-control': 'no-store' } })

export function targetFor (cfg: Config, e: WebhookEvent): Target | null {
  for (const path of ['production', 'demo'] as const) {
    const t = cfg[path]
    // Match on the service only. Esri's payload layerId is informational here: the function always processes the
    // configured submissions layer and re-reads everything itself (the payload is only a trigger).
    if (serviceNameOf(t.submissionsUrl).toLowerCase() === e.serviceName.toLowerCase()) {
      const service = serviceUrlOf(t.submissionsUrl)
      return { path, submissionsUrl: t.submissionsUrl, defectsUrl: `${service}/${layerIdOf(t.submissionsUrl) + 1}`,
        workOrdersUrl: t.workOrdersUrl, inspectionsUrl: t.inspectionsUrl }
    }
  }
  return null
}

export async function handleWebhook (request: Request, env: Env, deps: Deps): Promise<Response> {
  const requestId = request.headers.get('x-vercel-id') ?? crypto.randomUUID()
  let cfg: Config
  try {
    cfg = validateConfig(env)
  } catch (e) {
    const log = deps.logger ?? createLogger('info', requestId)
    log.error('configuration invalid', { problems: e instanceof ConfigError ? e.problems : [String(e)] })
    return json({ ok: false, error: 'server not configured' }, 500)
  }
  const log = deps.logger ?? createLogger(cfg.logLevel, requestId)
  const url = new URL(request.url)
  if (request.method !== 'POST') return json({ ok: false, error: 'method not allowed' }, 405)
  if (!checkUrlToken(url.pathname, cfg.webhookUrlToken)) {
    log.warn('rejected: bad url token')
    return json({ ok: false, error: 'not found' }, 404)
  }
  const raw = await readBodyLimited(request)
  if (raw === null) return json({ ok: false, error: 'payload too large' }, 413)
  if (!checkSignature(raw, request.headers.get(SIGNATURE_HEADER), cfg.signatureKey)) {
    const h = request.headers.get(SIGNATURE_HEADER)
    log.warn('rejected: bad or missing signature', { headerPresent: h !== null, headerLength: h?.length ?? 0, headerPrefix: h?.slice(0, 7) ?? '',
      headerNames: Array.from(request.headers as unknown as Iterable<[string, string]>, ([k]) => k).filter(k => !/authorization|cookie/i.test(k)), shape: describeShape(raw) })
    return json({ ok: false, error: 'invalid signature' }, 401)
  }
  let events: WebhookEvent[]
  try {
    events = parsePayload(raw)
  } catch (e) {
    log.warn('rejected: bad payload', { error: String(e), shape: describeShape(raw) })
    return json({ ok: false, error: e instanceof PayloadError ? e.message : 'bad payload' }, 400)
  }

  const client = new ArcGISClient(cfg.credentials, deps.fetch, log, { ...(deps.retry ?? { retries: 3, baseDelayMs: 300 }), now: deps.now })
  const notifier = selectNotifier(cfg, deps.fetch, log)
  const outcomes: Outcome[] = []
  let ignored = 0
  const seen = new Set<string>()
  log.info('webhook received', { events: events.map(e => ({ serviceName: e.serviceName, layerId: e.layerId, serverGens: e.serverGens, changeTypes: e.changeTypes })) })
  try {
    for (const e of events) {
      const target = targetFor(cfg, e)
      if (!target) { ignored++; log.info('ignored event', { serviceName: e.serviceName, layerId: e.layerId }); continue }
      if (seen.has(target.path)) continue // one pass per service per delivery
      seen.add(target.path)
      const ids = await changedIds(client, target, e, log)
      for (const oid of ids.slice(0, MAX_RECORDS_PER_CALL)) {
        outcomes.push(await processSubmission(client, cfg, target, oid, deps.now(), notifier, log))
      }
    }
  } catch (e) {
    // Transient ArcGIS or network failure: 503 so the sender can retry; everything done so far is idempotent.
    log.error('processing failed', { error: String(e), retryable: e instanceof ArcGISError ? e.retryable : true })
    return json({ ok: false, error: 'processing failed', outcomes }, 503)
  }
  log.info('webhook processed', { events: events.length, ignored, outcomes })
  return json({ ok: true, ignored, outcomes })
}

async function changedIds (client: ArcGISClient, t: Target, e: WebhookEvent, log: Logger): Promise<number[]> {
  const ids = new Set<number>()
  if (e.serverGens) {
    try {
      const ch = await client.extractChangedIds(serviceUrlOf(t.submissionsUrl), layerIdOf(t.submissionsUrl), e.serverGens)
      for (const id of [...ch.adds, ...ch.updates]) ids.add(id)
    } catch (err) {
      log.warn('extractChanges failed, falling back to the unprocessed sweep', { error: String(err) })
    }
  }
  // Sweep: records not yet processed (missed deliveries, retries, or a payload without serverGens).
  const pending = await client.query(t.submissionsUrl, {
    where: "processing_status IS NULL OR processing_status = 'PENDING'", outFields: 'objectid', orderByFields: 'objectid DESC',
    resultRecordCount: String(MAX_RECORDS_PER_CALL)
  })
  for (const f of pending.features) ids.add(Number(f.attributes.objectid ?? f.attributes.OBJECTID))
  return [...ids].filter(Number.isSafeInteger).sort((a, b) => a - b)
}

async function markSubmission (client: ArcGISClient, t: Target, objectId: number, status: string, now: number, woId: string | null): Promise<void> {
  await client.applyEdits(t.submissionsUrl, { updates: [{ attributes: {
    objectid: objectId, processing_status: status, processed_on: now, ...(woId ? { app2_workorder_id: woId } : {})
  } }] })
}

/** Look-before-write insert keyed on a unique business field; removes duplicates a concurrent delivery may have added. */
async function insertOnce (client: ArcGISClient, layerUrl: string, keyField: string, key: string, attrs: Record<string, unknown>, log: Logger): Promise<'created' | 'existed'> {
  const where = `${keyField} = ${sqlString(key)}`
  const existing = await client.query(layerUrl, { where, outFields: '*' })
  if (existing.features.length > 0) return 'existed'
  await client.applyEdits(layerUrl, { adds: [{ attributes: attrs }] })
  const after = await client.query(layerUrl, { where, outFields: '*' })
  if (after.features.length > 1) {
    const oidField = after.objectIdFieldName ?? 'OBJECTID'
    const oids = after.features.map(f => Number(f.attributes[oidField])).sort((a, b) => a - b)
    log.warn('duplicate created by a concurrent delivery, removing extras', { layer: layerUrl.split('/').slice(-3).join('/'), key, extras: oids.slice(1) })
    await client.applyEdits(layerUrl, { deletes: oids.slice(1) })
  }
  return 'created'
}

export async function processSubmission (client: ArcGISClient, cfg: Config, t: Target, objectId: number, now: number,
  notifier: Notifier, log: Logger): Promise<Outcome> {
  const res = await client.query(t.submissionsUrl, { where: `objectid = ${objectId}`, outFields: '*' })
  const rec = res.features[0]
  if (!rec) return { objectId, status: 'MISSING' }
  if (typeof rec.attributes.processing_status === 'string' && FINAL_STATES.has(rec.attributes.processing_status)) {
    return { objectId, status: 'ALREADY_DONE', workOrderId: (rec.attributes.app2_workorder_id as string) ?? undefined }
  }
  let s: Submission
  try {
    s = parseSubmission(rec.attributes)
  } catch (e) {
    if (e instanceof ValidationError) {
      log.warn('invalid submission', { objectId, path: t.path, error: e.message })
      await markSubmission(client, t, objectId, 'ERROR', now, null)
      return { objectId, status: 'ERROR', reason: e.message }
    }
    throw e
  }

  if (t.path === 'demo') {
    // Counted on the sandbox Inspections table's CreationDate (editor tracking, set by the server), not on any
    // submitted date, so a visitor cannot dodge the cap by back-dating a record.
    const processedToday = await client.count(t.inspectionsUrl, `CreationDate >= ${sqlTimestamp(utcDayStart(now))}`)
    if (capReached(processedToday, cfg.demo.dailyCap)) {
      log.warn('demo daily cap reached', { objectId, cap: cfg.demo.dailyCap })
      await markSubmission(client, t, objectId, 'CAPPED', now, null)
      return { objectId, status: 'CAPPED' }
    }
  }

  const defects = parseDefects((await client.query(t.defectsUrl, {
    where: `parentglobalid = ${sqlString(`{${s.globalId.replace(/[{}]/g, '').toUpperCase()}}`)}`, outFields: 'defect_type,severity,defect_component'
  })).features.map(f => f.attributes))
  const a = assess(s, defects, now)
  const submittedScore = Number(rec.attributes.condition_score)
  if (Number.isFinite(submittedScore) && submittedScore !== a.score) {
    log.warn('submitted score differs from recomputed score; using recomputed', { objectId, submittedScore, recomputed: a.score })
  }

  // The asset's GlobalID comes from App 2's editable layer, not from the submission.
  const assetLayer = cfg.assets[s.assetType]
  const asset = (await client.query(assetLayer, { where: `asset_id = ${sqlString(s.assetId)}`, outFields: 'asset_id,GlobalID' })).features[0]
  const assetGuid = asset ? String(asset.attributes.GlobalID ?? asset.attributes.globalid ?? '') : ''
  if (!assetGuid) {
    log.warn('asset not found in App 2', { objectId, assetId: s.assetId })
    await markSubmission(client, t, objectId, 'ERROR', now, null)
    return { objectId, status: 'ERROR', reason: `asset ${s.assetId} not found` }
  }

  await insertOnce(client, t.inspectionsUrl, 'inspection_id', s.inspectionId, buildInspectionSummary(s, a, assetGuid), log)
  if (!a.needsWorkOrder) {
    await markSubmission(client, t, objectId, 'NO_ACTION', now, null)
    return { objectId, status: 'NO_ACTION' }
  }
  const wo = buildWorkOrder(s, a, assetGuid, now, t.path === 'demo')
  const created = await insertOnce(client, t.workOrdersUrl, 'inspection_id', s.inspectionId, wo, log)
  const woId = workOrderId(s.inspectionId)
  await markSubmission(client, t, objectId, 'WO_CREATED', now, woId)
  if (created === 'created') {
    await notifySafely(notifier, {
      workOrderId: woId, inspectionId: s.inspectionId, assetId: s.assetId, assetType: s.assetType, priority: a.priority,
      score: a.score, result: a.result, defects: a.defectCodes, dueOn: wo.due_on as number, demo: t.path === 'demo'
    }, log)
  }
  log.info('work order', { objectId, path: t.path, workOrderId: woId, created, priority: a.priority })
  return { objectId, status: created === 'created' ? 'WO_CREATED' : 'WO_EXISTED', workOrderId: woId }
}

/**
 * Scheduled sweep (POST /api/sweep, header Authorization: Bearer <WEBHOOK_URL_TOKEN>), called every 5 minutes by
 * .github/workflows/sweep.yml. Processes unprocessed submissions on both services with exactly the same logic as the
 * webhook. Why it exists: on 2026-11-29 ArcGIS Online recorded the edits (extractChanges listed them) but never attempted
 * a webhook delivery (0 attempts), so the sweep guarantees the loop closes; if webhooks start firing it finds nothing.
 */
export async function handleSweep (request: Request, env: Env, deps: Deps): Promise<Response> {
  const requestId = request.headers.get('x-vercel-id') ?? crypto.randomUUID()
  let cfg: Config
  try {
    cfg = validateConfig(env)
  } catch (e) {
    const log = deps.logger ?? createLogger('info', requestId)
    log.error('configuration invalid', { problems: e instanceof ConfigError ? e.problems : [String(e)] })
    return json({ ok: false, error: 'server not configured' }, 500)
  }
  const log = deps.logger ?? createLogger(cfg.logLevel, requestId)
  if (request.method !== 'POST') return json({ ok: false, error: 'method not allowed' }, 405)
  const bearer = (request.headers.get('authorization') ?? '').replace(/^Bearer\s+/i, '')
  if (!checkUrlToken(`/api/webhook/${bearer}`, cfg.webhookUrlToken)) {
    log.warn('sweep rejected: bad token')
    return json({ ok: false, error: 'not found' }, 404)
  }
  const client = new ArcGISClient(cfg.credentials, deps.fetch, log, { ...(deps.retry ?? { retries: 3, baseDelayMs: 300 }), now: deps.now })
  const notifier = selectNotifier(cfg, deps.fetch, log)
  const outcomes: Array<Outcome & { path: Path }> = []
  try {
    for (const path of ['production', 'demo'] as const) {
      const target = targetFor(cfg, { serviceName: serviceNameOf(cfg[path].submissionsUrl), layerId: -1, serverGens: null, changeTypes: [] })!
      const ids = await changedIds(client, target, { serviceName: '', layerId: -1, serverGens: null, changeTypes: [] }, log)
      for (const oid of ids.slice(0, MAX_RECORDS_PER_CALL)) {
        outcomes.push({ path, ...await processSubmission(client, cfg, target, oid, deps.now(), notifier, log) })
      }
    }
  } catch (e) {
    log.error('sweep failed', { error: String(e) })
    return json({ ok: false, error: 'sweep failed', outcomes }, 503)
  }
  log.info('sweep processed', { outcomes })
  return json({ ok: true, outcomes })
}
