// In-memory ArcGIS REST fake for handler tests: query, applyEdits, extractChanges and the OAuth token endpoint.
// Supports exactly the where clauses the function sends, and records every request so tests can assert on them.
import type { FetchLike } from '../src/arcgis.js'

type Row = Record<string, unknown>
interface Table { oidField: string, rows: Row[], nextOid: number, adds: number[], updates: number[] }

export const HOST = 'https://svc.example.test/org/arcgis/rest/services'
export const URLS = {
  submissions: `${HOST}/FieldInspections/FeatureServer/0`,
  defects: `${HOST}/FieldInspections/FeatureServer/1`,
  demoSubmissions: `${HOST}/FieldInspections_Demo/FeatureServer/0`,
  demoDefects: `${HOST}/FieldInspections_Demo/FeatureServer/1`,
  workOrders: `${HOST}/WaterNetworkAssets/FeatureServer/7`,
  inspections: `${HOST}/WaterNetworkAssets/FeatureServer/6`,
  pipes: `${HOST}/WaterNetworkAssets/FeatureServer/0`,
  valves: `${HOST}/WaterNetworkAssets/FeatureServer/1`,
  hydrants: `${HOST}/WaterNetworkAssets/FeatureServer/2`,
  demoWorkOrders: `${HOST}/FieldWorkTables_Demo/FeatureServer/0`,
  demoInspections: `${HOST}/FieldWorkTables_Demo/FeatureServer/1`
}
export const TOKEN_URL = 'https://auth.example.test/sharing/rest/oauth2/token'

export class FakeArcGIS {
  tables = new Map<string, Table>()
  calls: Array<{ url: string, body: URLSearchParams }> = []
  failNext: Array<{ match: RegExp, status?: number, arcgisCode?: number }> = []
  now = Date.UTC(2026, 10, 29, 12, 0, 0)

  constructor () {
    for (const [k, u] of Object.entries(URLS)) {
      const app3 = /FieldInspections|FieldWorkTables/.test(u)
      this.tables.set(u, { oidField: app3 && !/FieldWorkTables/.test(u) ? 'objectid' : 'OBJECTID', rows: [], nextOid: 1, adds: [], updates: [] })
      void k
    }
  }

  table (url: string): Table {
    const t = this.tables.get(url)
    if (!t) throw new Error(`no table ${url}`)
    return t
  }

  add (url: string, row: Row): number {
    const t = this.table(url)
    const oid = t.nextOid++
    t.rows.push({ ...row, [t.oidField]: oid, CreationDate: row.CreationDate ?? this.now })
    t.adds.push(oid)
    return oid
  }

  private matches (row: Row, where: string): boolean {
    const w = where.trim()
    if (w === '1=1') return true
    if (w === '1=0') return false
    let m: RegExpExecArray | null
    if (w === "processing_status IS NULL OR processing_status = 'PENDING'") return row.processing_status == null || row.processing_status === 'PENDING'
    if ((m = /^(\w+) = (\d+)$/.exec(w))) return Number(row[m[1]] ?? row[m[1].toUpperCase()]) === Number(m[2])
    if ((m = /^(\w+) = '((?:[^']|'')*)'$/.exec(w))) {
      const want = m[2].replace(/''/g, "'")
      const have = String(row[m[1]] ?? '')
      // GUID fields compare without regard to braces or case, as on the server.
      const guid = (s: string) => s.replace(/[{}]/g, '').toUpperCase()
      return /^\{?[0-9A-Fa-f-]{36}\}?$/.test(want) ? guid(have) === guid(want) : have === want
    }
    if ((m = /^CreationDate >= TIMESTAMP '([\d-]+) ([\d:]+)'$/.exec(w))) return Number(row.CreationDate) >= Date.parse(`${m[1]}T${m[2]}Z`)
    // Status feed queries
    if ((m = /^CreationDate >= TIMESTAMP '([\d-]+) ([\d:]+)' AND \(result = 'FAIL' OR max_severity >= 3\)$/.exec(w))) {
      return Number(row.CreationDate) >= Date.parse(`${m[1]}T${m[2]}Z`) && (row.result === 'FAIL' || Number(row.max_severity) >= 3)
    }
    if ((m = /^inspection_id IN \((.*)\)$/.exec(w))) {
      const keys = [...m[1].matchAll(/'((?:[^']|'')*)'/g)].map(x => x[1].replace(/''/g, "'"))
      return keys.includes(String(row.inspection_id))
    }
    if (w === "status NOT IN ('DONE', 'CANCELLED') AND inspection_id LIKE 'INS-%-%'") {
      return !['DONE', 'CANCELLED'].includes(String(row.status)) && /^INS-.*-.*/.test(String(row.inspection_id ?? ''))
    }
    throw new Error(`fake: unsupported where ${w}`)
  }

  fetch: FetchLike = async (input, init) => {
    const url = String(input)
    const body = new URLSearchParams(String(init?.body ?? ''))
    this.calls.push({ url, body })
    const fail = this.failNext.findIndex(f => f.match.test(url))
    if (fail >= 0) {
      const f = this.failNext.splice(fail, 1)[0]
      if (f.status) return new Response('fail', { status: f.status })
      return Response.json({ error: { code: f.arcgisCode, message: 'injected' } })
    }
    if (url === TOKEN_URL) {
      if (body.get('grant_type') !== 'client_credentials' || !body.get('client_secret')) return Response.json({ error: { code: 400, message: 'bad' } })
      return Response.json({ access_token: 'app-token', expires_in: 7200 })
    }
    if (!url.startsWith(HOST)) return new Response('unexpected host', { status: 599 })
    if (body.get('token') !== 'app-token' && body.get('token') !== 'test-api-key') return Response.json({ error: { code: 498, message: 'Invalid token' } })
    if (url.endsWith('/extractChanges')) {
      const service = url.replace(/\/extractChanges$/, '')
      const layers = JSON.parse(body.get('layers') ?? '[]') as number[]
      return Response.json({ edits: layers.map(id => {
        const t = this.table(`${service}/${id}`)
        return { id, objectIds: { adds: [...t.adds], updates: [...t.updates], deletes: [] } }
      }) })
    }
    const m = /^(.*\/FeatureServer\/\d+)\/(query|applyEdits)$/.exec(url)
    if (!m) return new Response('not found', { status: 404 })
    const t = this.table(m[1])
    if (m[2] === 'query') {
      const rows = t.rows.filter(r => this.matches(r, body.get('where') ?? '1=1'))
      if (body.get('returnCountOnly') === 'true') return Response.json({ count: rows.length })
      const n = Number(body.get('resultRecordCount') ?? '0')
      const sorted = body.get('orderByFields')?.endsWith('DESC') ? [...rows].reverse() : rows
      return Response.json({ objectIdFieldName: t.oidField, features: (n ? sorted.slice(0, n) : sorted).map(r => ({ attributes: { ...r } })) })
    }
    const out: Record<string, unknown[]> = { addResults: [], updateResults: [], deleteResults: [] }
    for (const f of JSON.parse(body.get('adds') ?? '[]') as Array<{ attributes: Row }>) {
      out.addResults.push({ success: true, objectId: this.add(m[1], f.attributes) })
    }
    for (const f of JSON.parse(body.get('updates') ?? '[]') as Array<{ attributes: Row }>) {
      const oid = Number(f.attributes[t.oidField] ?? f.attributes.objectid)
      const row = t.rows.find(r => Number(r[t.oidField]) === oid)
      if (!row) { out.updateResults.push({ success: false, error: { code: 1019, description: 'not found' } }); continue }
      Object.assign(row, f.attributes)
      t.updates.push(oid)
      out.updateResults.push({ success: true, objectId: oid })
    }
    const deletes = (body.get('deletes') ?? '').split(',').filter(Boolean).map(Number)
    for (const oid of deletes) {
      t.rows = t.rows.filter(r => Number(r[t.oidField]) !== oid)
      out.deleteResults.push({ success: true, objectId: oid })
    }
    return Response.json(out)
  }
}

export const SECRET_TOKEN = 'u'.repeat(20) + 'RANDOMurlTOKEN1234567890'
export const SIGNING_KEY = 'k'.repeat(16) + 'signing-key-for-tests-0123456789'

export function env (overrides: Record<string, string> = {}): Record<string, string> {
  return {
    WEBHOOK_URL_TOKEN: SECRET_TOKEN,
    WEBHOOK_SIGNATURE_KEY: SIGNING_KEY,
    ARCGIS_CLIENT_ID: 'client',
    ARCGIS_CLIENT_SECRET: 'secret',
    ARCGIS_TOKEN_URL: TOKEN_URL,
    SUBMISSIONS_URL: URLS.submissions,
    WORKORDERS_URL: URLS.workOrders,
    INSPECTIONS_URL: URLS.inspections,
    DEMO_SUBMISSIONS_URL: URLS.demoSubmissions,
    DEMO_WORKORDERS_URL: URLS.demoWorkOrders,
    DEMO_INSPECTIONS_URL: URLS.demoInspections,
    ASSETS_PIPES_URL: URLS.pipes,
    ASSETS_VALVES_URL: URLS.valves,
    ASSETS_HYDRANTS_URL: URLS.hydrants,
    DEMO_DAILY_CAP: '3',
    ...overrides
  }
}
