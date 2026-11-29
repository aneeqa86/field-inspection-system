// Pure work-order logic: validate a submission, recompute its score, decide whether it needs a work order, and build
// App 2 records (contract: App 2 docs/DATA-MODEL.md schema 1.1.0, WorkOrders and Inspections tables). Demo data.
import { scoring } from './scoring.js'

export type AssetType = 'PIPE' | 'VALVE' | 'HYDRANT'
export type Priority = 'P1' | 'P2' | 'P3' | 'P4'

export const SEVERITY_RANK: Record<string, number> = { LOW: 1, MEDIUM: 2, HIGH: 3, CRITICAL: 4 }
export const APP2_DEFECTS = new Set(['LEAK', 'CORROSION', 'SEIZED', 'DAMAGED_COVER', 'MISSING_MARKER', 'OBSTRUCTED', 'LOW_FLOW', 'NONE'])
export const DUE_DAYS: Record<Priority, number> = { P1: 2, P2: 7, P3: 30, P4: 90 }
const ASSET_ID = /^(PIPE|VALV|HYDR)-\d{6}$/
const INSPECTION_ID = /^INS-\d{12}-[0-9a-f]{4}$/
const PREFIX: Record<string, AssetType> = { PIPE: 'PIPE', VALV: 'VALVE', HYDR: 'HYDRANT' }
// Final states: a submission in one of these is never processed again (idempotency, and no loop on our own write-back).
export const FINAL_STATES = new Set(['WO_CREATED', 'NO_ACTION', 'CAPPED', 'ERROR'])

export interface Submission {
  objectId: number
  globalId: string
  inspectionId: string
  assetId: string
  assetType: AssetType
  observedCondition: number
  installYear: number | null
  inspectedOn: number
  inspector: string
  notes: string
  processingStatus: string | null
}

export interface DefectRow { defectType: string, severity: string, component: string }

export interface Assessment {
  score: number
  result: 'PASS' | 'FAIL'
  priority: Priority
  maxSeverity: number
  highCount: number
  defectCodes: string[]
  needsWorkOrder: boolean
}

export class ValidationError extends Error {
  constructor (message: string) { super(message); this.name = 'ValidationError' }
}

function str (v: unknown, max: number): string {
  return typeof v === 'string' ? v.trim().slice(0, max) : ''
}

/** Reads and validates a submission record as stored in the feature layer (field names: config/app3-schema.json). */
export function parseSubmission (attrs: Record<string, unknown>, objectIdField = 'objectid', globalIdField = 'globalid'): Submission {
  const assetId = str(attrs.asset_id, 20).toUpperCase()
  if (!ASSET_ID.test(assetId)) throw new ValidationError(`invalid asset_id ${JSON.stringify(attrs.asset_id)}`)
  const assetType = PREFIX[assetId.slice(0, 4)]
  if (attrs.asset_type && attrs.asset_type !== assetType) throw new ValidationError(`asset_type ${String(attrs.asset_type)} does not match ${assetId}`)
  const inspectionId = str(attrs.inspection_id, 24)
  if (!INSPECTION_ID.test(inspectionId)) throw new ValidationError(`invalid inspection_id ${JSON.stringify(attrs.inspection_id)}`)
  const observed = Number(attrs.observed_condition)
  if (!Number.isInteger(observed) || observed < 1 || observed > 5) throw new ValidationError('observed_condition must be 1 to 5')
  const globalId = str(attrs[globalIdField] ?? attrs.GlobalID, 38)
  if (!/^\{?[0-9A-Fa-f-]{36}\}?$/.test(globalId)) throw new ValidationError('missing globalid')
  const inspectedOn = Number(attrs.inspected_on)
  const installYear = Number(attrs.install_year)
  return {
    objectId: Number(attrs[objectIdField] ?? attrs.OBJECTID),
    globalId,
    inspectionId,
    assetId,
    assetType,
    observedCondition: observed,
    installYear: Number.isInteger(installYear) && installYear > 1800 ? installYear : null,
    inspectedOn: Number.isFinite(inspectedOn) && inspectedOn > 0 ? inspectedOn : Date.now(),
    inspector: str(attrs.inspector, 60) || 'unknown',
    notes: str(attrs.notes, 1000),
    processingStatus: typeof attrs.processing_status === 'string' ? attrs.processing_status : null
  }
}

export function parseDefects (rows: Array<Record<string, unknown>>): DefectRow[] {
  return rows.slice(0, 50).map(r => ({
    defectType: str(r.defect_type, 16).toUpperCase(),
    severity: str(r.severity, 8).toUpperCase(),
    component: str(r.defect_component, 16)
  })).filter(d => APP2_DEFECTS.has(d.defectType) && d.defectType !== 'NONE' && d.severity in SEVERITY_RANK)
}

/** Recomputes the score with the form's own rules. High-severity = any HIGH or CRITICAL defect. */
export function assess (s: Submission, defects: DefectRow[], now = Date.now()): Assessment {
  const ranks = defects.map(d => SEVERITY_RANK[d.severity])
  const maxSeverity = ranks.length ? Math.max(...ranks) : 0
  const highCount = ranks.filter(r => r >= 3).length
  const age = s.installYear ? new Date(now).getUTCFullYear() - s.installYear : ''
  const score = Number(scoring.conditionScore(s.observedCondition, maxSeverity, highCount, age))
  const result = scoring.inspectionResult(score, maxSeverity) as 'PASS' | 'FAIL'
  const priority = scoring.workOrderPriority(score, maxSeverity)
  const defectCodes = [...new Set(defects.map(d => d.defectType))].sort()
  return { score, result, priority, maxSeverity, highCount, defectCodes, needsWorkOrder: result === 'FAIL' || maxSeverity >= 3 }
}

/** Deterministic IDs: the same submission always maps to the same work order and summary (idempotency key). */
export function workOrderId (inspectionId: string): string {
  return `WO-${inspectionId.slice(4)}` // "INS-202611291530-ab12" -> "WO-202611291530-ab12" (20 chars, field length 24)
}

function guidFields (assetType: AssetType, assetGuid: string): Record<string, string | null> {
  return {
    pipe_guid: assetType === 'PIPE' ? assetGuid : null,
    valve_guid: assetType === 'VALVE' ? assetGuid : null,
    hydrant_guid: assetType === 'HYDRANT' ? assetGuid : null,
    asset_guid: assetGuid
  }
}

export function workOrderType (a: Assessment, s: Submission, now: number): 'REPAIR' | 'REPLACE' | 'EXERCISE' | 'FLUSH' {
  const age = s.installYear ? new Date(now).getUTCFullYear() - s.installYear : 0
  // Replace only an old asset the inspector also judged poor; a single seized spindle on an old valve is exercised first.
  if (a.score === 5 && age >= 50 && s.observedCondition >= 4) return 'REPLACE'
  if (a.defectCodes.length === 1 && a.defectCodes[0] === 'SEIZED') return 'EXERCISE'
  if (a.defectCodes.length === 1 && a.defectCodes[0] === 'LOW_FLOW') return 'FLUSH'
  return 'REPAIR'
}

export function buildWorkOrder (s: Submission, a: Assessment, assetGuid: string, now: number, demo: boolean): Record<string, unknown> {
  const defects = a.defectCodes.length ? a.defectCodes.join(', ') : 'none recorded'
  const description = [
    `Raised automatically from Survey123 inspection ${s.inspectionId}.`,
    `Condition ${a.score}/5 (${a.result}). Defects: ${defects}.`,
    s.notes ? `Inspector notes: ${s.notes}` : '',
    demo ? 'Demo data (public demo form, sandbox).' : 'Demo data.'
  ].filter(Boolean).join(' ').slice(0, 1000)
  return {
    workorder_id: workOrderId(s.inspectionId),
    ...guidFields(s.assetType, assetGuid),
    asset_id: s.assetId,
    asset_type: s.assetType,
    type: workOrderType(a, s, now),
    priority: a.priority,
    status: 'OPEN',
    created_on: now,
    due_on: now + DUE_DAYS[a.priority] * 86_400_000,
    assigned_to: null,
    inspection_id: s.inspectionId,
    description
  }
}

export function buildInspectionSummary (s: Submission, a: Assessment, assetGuid: string): Record<string, unknown> {
  return {
    inspection_id: s.inspectionId,
    ...guidFields(s.assetType, assetGuid),
    asset_id: s.assetId,
    asset_type: s.assetType,
    inspector: s.inspector,
    inspected_on: s.inspectedOn,
    condition_score: a.score,
    defects: (a.defectCodes.length ? a.defectCodes.join(',') : 'NONE').slice(0, 255),
    notes: s.notes || null,
    source: 'SURVEY'
  }
}

/** Start of the current UTC day (epoch ms), for the demo daily cap. */
export function utcDayStart (now: number): number {
  const d = new Date(now)
  return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate())
}

export function capReached (processedToday: number, cap: number): boolean {
  return processedToday >= cap
}

/** ArcGIS SQL for "on or after" an epoch time. */
export function sqlTimestamp (epochMs: number): string {
  const d = new Date(epochMs)
  const p = (n: number) => String(n).padStart(2, '0')
  return `TIMESTAMP '${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}'`
}
