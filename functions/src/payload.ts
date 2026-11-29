// Parses an ArcGIS Online feature-service webhook payload (developers.arcgis.com, "Webhook payloads (Feature Service)"):
// a JSON array of { name, layerId, orgId, serviceName, lastUpdatedTime, changesUrl, events }.
//
// The payload is a TRIGGER only. We take two things from it: which service changed (matched against the services we
// are configured for) and the server generations from changesUrl. We never call changesUrl itself (it would receive
// our token and could point anywhere); the handler calls extractChanges on the CONFIGURED service URL instead.

export interface WebhookEvent {
  serviceName: string
  layerId: number
  serverGens: [number, number] | null
  changeTypes: string[]
}

export class PayloadError extends Error {
  constructor (message: string) { super(message); this.name = 'PayloadError' }
}

const SERVICE_NAME = /^[A-Za-z0-9_]{1,128}$/

function parseServerGens (changesUrl: unknown): [number, number] | null {
  if (typeof changesUrl !== 'string' || changesUrl.length > 4096) return null
  let url: URL
  try { url = new URL(changesUrl) } catch { return null }
  const raw = url.searchParams.get('serverGens')
  if (!raw) return null
  let parsed: unknown
  try { parsed = JSON.parse(raw) } catch { return null }
  const arr = Array.isArray(parsed) ? parsed : [parsed]
  const nums = arr.map(Number).filter(n => Number.isSafeInteger(n) && n >= 0)
  if (nums.length === 1) return [nums[0], nums[0]]
  if (nums.length === 2 && nums[0] <= nums[1]) return [nums[0], nums[1]]
  return null
}

export function parsePayload (rawBody: string): WebhookEvent[] {
  let data: unknown
  try { data = JSON.parse(rawBody) } catch { throw new PayloadError('body is not JSON') }
  const list = Array.isArray(data) ? data : [data]
  if (list.length === 0 || list.length > 50) throw new PayloadError('expected 1 to 50 events')
  return list.map((e, i) => {
    if (!e || typeof e !== 'object') throw new PayloadError(`event ${i} is not an object`)
    const o = e as Record<string, unknown>
    const serviceName = typeof o.serviceName === 'string' ? o.serviceName : ''
    if (!SERVICE_NAME.test(serviceName)) throw new PayloadError(`event ${i}: invalid serviceName`)
    // layerId is informational: the handler matches on the service and always processes its submissions layer.
    const rawLayer = o.layerId
    const layerId = rawLayer === undefined || rawLayer === null || rawLayer === '' ? -1 : Number(rawLayer)
    if (!Number.isInteger(layerId) || layerId < -1 || layerId > 1000) throw new PayloadError(`event ${i}: invalid layerId`)
    const events = Array.isArray(o.events) ? o.events.filter((x): x is string => typeof x === 'string').slice(0, 20) : []
    return { serviceName, layerId, serverGens: parseServerGens(o.changesUrl), changeTypes: events }
  })
}

/** "https://host/org/arcgis/rest/services/FieldInspections/FeatureServer/0" -> "FieldInspections" */
export function serviceNameOf (layerUrl: string): string {
  const m = /\/rest\/services\/([^/]+)\/FeatureServer(?:\/\d+)?\/?$/i.exec(layerUrl)
  return m ? m[1] : ''
}

export function layerIdOf (layerUrl: string): number {
  const m = /\/FeatureServer\/(\d+)\/?$/i.exec(layerUrl)
  return m ? Number(m[1]) : -1
}

export function serviceUrlOf (layerUrl: string): string {
  return layerUrl.replace(/\/\d+\/?$/, '')
}

/** Shape of a payload for logs: keys and value types only, never values (values may contain URLs and IDs). */
export function describeShape (rawBody: string): unknown {
  let data: unknown
  try { data = JSON.parse(rawBody) } catch { return { json: false, bytes: rawBody.length } }
  const shape = (v: unknown, depth = 0): unknown => {
    if (Array.isArray(v)) return depth > 2 ? `array(${v.length})` : [`array(${v.length})`, v.length ? shape(v[0], depth + 1) : null]
    if (v && typeof v === 'object') return depth > 2 ? 'object' : Object.fromEntries(Object.entries(v).slice(0, 30).map(([k, x]) => [k, shape(x, depth + 1)]))
    return typeof v
  }
  return shape(data)
}
