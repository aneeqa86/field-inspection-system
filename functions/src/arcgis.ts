// Minimal ArcGIS REST client for the function: query, applyEdits, extractChanges, token handling.
// Uses Node's fetch (injectable for tests); no SDK dependency.
//
// Credentials, least privilege first (docs/SECURITY.md): an API key credential scoped to the specific items, else
// app credentials (OAuth client_credentials, token endpoint https://www.arcgis.com/sharing/rest/oauth2/token).
// Never a user password.
import type { Credentials } from './config.js'
import type { Logger } from './log.js'

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>

export class ArcGISError extends Error {
  constructor (message: string, public readonly code: number | null, public readonly retryable: boolean) {
    super(message)
    this.name = 'ArcGISError'
  }
}

export interface Feature { attributes: Record<string, unknown>, geometry?: unknown }
export interface EditResult { objectId?: number, globalId?: string, success: boolean, error?: { code: number, description: string } }

const RETRYABLE_HTTP = new Set([408, 425, 429, 500, 502, 503, 504])
// ArcGIS REST returns HTTP 200 with {error:{code}}; these codes are transient.
const RETRYABLE_ARCGIS = new Set([500, 502, 503, 504])

interface TokenCache { token: string, expires: number }
let cachedAppToken: TokenCache | null = null

export function resetTokenCache (): void { cachedAppToken = null }

export class ArcGISClient {
  constructor (
    private readonly creds: Credentials,
    private readonly fetchFn: FetchLike,
    private readonly log: Logger,
    private readonly opts: { retries: number, baseDelayMs: number, now: () => number } = { retries: 3, baseDelayMs: 300, now: Date.now }
  ) {}

  async token (): Promise<string> {
    if (this.creds.kind === 'apiKey') return this.creds.apiKey!
    const now = this.opts.now()
    if (cachedAppToken && cachedAppToken.expires - 60_000 > now) return cachedAppToken.token
    const body = new URLSearchParams({
      grant_type: 'client_credentials', client_id: this.creds.clientId!, client_secret: this.creds.clientSecret!,
      expiration: '120', f: 'json'
    })
    const json = await this.request(this.creds.tokenUrl, body, false) as { access_token?: string, expires_in?: number }
    if (!json.access_token) throw new ArcGISError('token endpoint returned no access_token', null, false)
    cachedAppToken = { token: json.access_token, expires: now + (json.expires_in ?? 7200) * 1000 }
    return cachedAppToken.token
  }

  private async request (url: string, body: URLSearchParams, withToken = true): Promise<unknown> {
    if (withToken) body.set('token', await this.token())
    body.set('f', 'json')
    let lastErr: unknown
    for (let attempt = 0; attempt <= this.opts.retries; attempt++) {
      if (attempt > 0) await new Promise(r => setTimeout(r, this.opts.baseDelayMs * 2 ** (attempt - 1)))
      try {
        const res = await this.fetchFn(url, {
          method: 'POST', body, headers: { 'content-type': 'application/x-www-form-urlencoded' }, signal: AbortSignal.timeout(20_000)
        })
        if (!res.ok) {
          const err = new ArcGISError(`HTTP ${res.status} from ${new URL(url).pathname}`, res.status, RETRYABLE_HTTP.has(res.status))
          if (!err.retryable) throw err
          lastErr = err
          continue
        }
        const json = await res.json() as { error?: { code?: number, message?: string, details?: string[] } }
        if (json && json.error) {
          const code = Number(json.error.code ?? 0)
          const err = new ArcGISError(`ArcGIS error ${code}: ${json.error.message ?? ''} ${(json.error.details ?? []).join(' ')}`.trim(),
            code, RETRYABLE_ARCGIS.has(code))
          if (code === 498 && this.creds.kind === 'appCredentials') { resetTokenCache(); body.set('token', await this.token()); lastErr = err; continue }
          if (!err.retryable) throw err
          lastErr = err
          continue
        }
        return json
      } catch (e) {
        if (e instanceof ArcGISError && !e.retryable) throw e
        lastErr = e
        this.log.warn('arcgis request failed, retrying', { path: new URL(url).pathname, attempt, error: String(e) })
      }
    }
    throw lastErr instanceof Error ? lastErr : new ArcGISError(String(lastErr), null, true)
  }

  async query (layerUrl: string, params: Record<string, string>): Promise<{ features: Feature[], objectIdFieldName?: string, count?: number }> {
    const body = new URLSearchParams({ outFields: '*', returnGeometry: 'false', ...params })
    return await this.request(`${layerUrl}/query`, body) as { features: Feature[], objectIdFieldName?: string, count?: number }
  }

  async count (layerUrl: string, where: string): Promise<number> {
    const res = await this.request(`${layerUrl}/query`, new URLSearchParams({ where, returnCountOnly: 'true' })) as { count?: number }
    return Number(res.count ?? 0)
  }

  async applyEdits (layerUrl: string, edits: { adds?: Feature[], updates?: Feature[], deletes?: number[] }): Promise<{
    addResults: EditResult[], updateResults: EditResult[], deleteResults: EditResult[]
  }> {
    const body = new URLSearchParams({ rollbackOnFailure: 'true' })
    if (edits.adds?.length) body.set('adds', JSON.stringify(edits.adds))
    if (edits.updates?.length) body.set('updates', JSON.stringify(edits.updates))
    if (edits.deletes?.length) body.set('deletes', edits.deletes.join(','))
    const res = await this.request(`${layerUrl}/applyEdits`, body) as {
      addResults?: EditResult[], updateResults?: EditResult[], deleteResults?: EditResult[]
    }
    const out = { addResults: res.addResults ?? [], updateResults: res.updateResults ?? [], deleteResults: res.deleteResults ?? [] }
    const failed = [...out.addResults, ...out.updateResults, ...out.deleteResults].filter(r => !r.success)
    if (failed.length) throw new ArcGISError(`applyEdits failed: ${JSON.stringify(failed[0].error ?? failed[0])}`, failed[0].error?.code ?? null, false)
    return out
  }

  /** Object IDs added/updated in a layer between two server generations (synchronous: returnIdsOnly=true). */
  async extractChangedIds (serviceUrl: string, layerId: number, serverGens: [number, number]): Promise<{ adds: number[], updates: number[] }> {
    const body = new URLSearchParams({
      layers: JSON.stringify([layerId]), serverGens: JSON.stringify(serverGens),
      returnInserts: 'true', returnUpdates: 'true', returnDeletes: 'false', returnIdsOnly: 'true', dataFormat: 'json'
    })
    const res = await this.request(`${serviceUrl}/extractChanges`, body) as {
      edits?: Array<{ id: number, objectIds?: { adds?: number[], updates?: number[] } }>
    }
    const e = (res.edits ?? []).find(x => Number(x.id) === layerId)
    return { adds: (e?.objectIds?.adds ?? []).map(Number), updates: (e?.objectIds?.updates ?? []).map(Number) }
  }
}

/** SQL string literal for a where clause (single quotes doubled). Values are also validated before use. */
export function sqlString (value: string): string {
  return `'${value.replace(/'/g, "''")}'`
}
