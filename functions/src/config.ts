// Environment configuration for the function. Everything org-specific comes from env vars set in Vercel;
// nothing is hard-coded. validateConfig() fails closed: a missing or malformed value stops the request.

export type Env = Record<string, string | undefined>

export type NotifierKind = 'log' | 'teams' | 'email'

export interface Credentials {
  kind: 'apiKey' | 'appCredentials'
  apiKey?: string
  clientId?: string
  clientSecret?: string
  tokenUrl: string
}

export interface Config {
  webhookUrlToken: string
  signatureKey: string
  credentials: Credentials
  production: { submissionsUrl: string, workOrdersUrl: string, inspectionsUrl: string }
  demo: { submissionsUrl: string, workOrdersUrl: string, inspectionsUrl: string, dailyCap: number }
  assets: { PIPE: string, VALVE: string, HYDRANT: string }
  notifier: NotifierKind
  teamsWebhookUrl?: string
  email?: { provider: 'resend' | 'sendgrid', apiKey: string, from: string, to: string }
  logLevel: 'debug' | 'info' | 'warn' | 'error'
}

export const DEFAULT_TOKEN_URL = 'https://www.arcgis.com/sharing/rest/oauth2/token'
export const MIN_SECRET_LENGTH = 32

const LAYER_URL = /^https:\/\/[^\s/]+\/.+\/FeatureServer\/\d+$/i

const REQUIRED_URLS = [
  'SUBMISSIONS_URL', 'WORKORDERS_URL', 'INSPECTIONS_URL',
  'DEMO_SUBMISSIONS_URL', 'DEMO_WORKORDERS_URL', 'DEMO_INSPECTIONS_URL',
  'ASSETS_PIPES_URL', 'ASSETS_VALVES_URL', 'ASSETS_HYDRANTS_URL'
] as const

export class ConfigError extends Error {
  constructor (public readonly problems: string[]) {
    super(`Invalid configuration: ${problems.join('; ')}`)
    this.name = 'ConfigError'
  }
}

function trimmed (env: Env, key: string): string | undefined {
  const v = env[key]?.trim()
  return v === undefined || v === '' ? undefined : v
}

export function isLayerUrl (value: string | undefined): boolean {
  return value !== undefined && LAYER_URL.test(value)
}

export function validateConfig (env: Env): Config {
  const problems: string[] = []
  const get = (k: string) => trimmed(env, k)

  const webhookUrlToken = get('WEBHOOK_URL_TOKEN') ?? ''
  if (webhookUrlToken.length < MIN_SECRET_LENGTH) problems.push(`WEBHOOK_URL_TOKEN must be at least ${MIN_SECRET_LENGTH} characters`)
  const signatureKey = get('WEBHOOK_SIGNATURE_KEY') ?? ''
  if (signatureKey.length < MIN_SECRET_LENGTH) problems.push(`WEBHOOK_SIGNATURE_KEY must be at least ${MIN_SECRET_LENGTH} characters`)

  const urls: Record<string, string> = {}
  for (const k of REQUIRED_URLS) {
    const v = get(k)
    if (!isLayerUrl(v)) problems.push(`${k} must be an https feature layer URL ending in /FeatureServer/<id>`)
    else urls[k] = v!.replace(/\/+$/, '')
  }

  const apiKey = get('ARCGIS_API_KEY')
  const clientId = get('ARCGIS_CLIENT_ID')
  const clientSecret = get('ARCGIS_CLIENT_SECRET')
  const tokenUrl = get('ARCGIS_TOKEN_URL') ?? DEFAULT_TOKEN_URL
  let credentials: Credentials | undefined
  if (apiKey) credentials = { kind: 'apiKey', apiKey, tokenUrl }
  else if (clientId && clientSecret) credentials = { kind: 'appCredentials', clientId, clientSecret, tokenUrl }
  else problems.push('set ARCGIS_API_KEY, or ARCGIS_CLIENT_ID and ARCGIS_CLIENT_SECRET')
  if (!/^https:\/\//.test(tokenUrl)) problems.push('ARCGIS_TOKEN_URL must be https')

  const capRaw = get('DEMO_DAILY_CAP') ?? '25'
  const dailyCap = Number(capRaw)
  if (!Number.isInteger(dailyCap) || dailyCap < 0 || dailyCap > 1000) problems.push('DEMO_DAILY_CAP must be an integer from 0 to 1000')

  const notifier = (get('NOTIFIER') ?? 'log').toLowerCase()
  if (!['log', 'teams', 'email'].includes(notifier)) problems.push('NOTIFIER must be log, teams or email')
  const teamsWebhookUrl = get('TEAMS_WEBHOOK_URL')
  if (notifier === 'teams' && !(teamsWebhookUrl && /^https:\/\//.test(teamsWebhookUrl))) problems.push('NOTIFIER=teams needs an https TEAMS_WEBHOOK_URL')
  let email: Config['email']
  if (notifier === 'email') {
    const provider = (get('EMAIL_PROVIDER') ?? 'resend').toLowerCase()
    const e = { provider, apiKey: get('EMAIL_API_KEY'), from: get('EMAIL_FROM'), to: get('EMAIL_TO') }
    if (provider !== 'resend' && provider !== 'sendgrid') problems.push('EMAIL_PROVIDER must be resend or sendgrid')
    if (!e.apiKey || !e.from || !e.to) problems.push('NOTIFIER=email needs EMAIL_API_KEY, EMAIL_FROM and EMAIL_TO')
    else email = { provider: provider as 'resend' | 'sendgrid', apiKey: e.apiKey, from: e.from, to: e.to }
  }

  const logLevel = (get('LOG_LEVEL') ?? 'info').toLowerCase()
  if (!['debug', 'info', 'warn', 'error'].includes(logLevel)) problems.push('LOG_LEVEL must be debug, info, warn or error')

  if (problems.length > 0 || !credentials) throw new ConfigError(problems)
  return {
    webhookUrlToken,
    signatureKey,
    credentials,
    production: { submissionsUrl: urls.SUBMISSIONS_URL, workOrdersUrl: urls.WORKORDERS_URL, inspectionsUrl: urls.INSPECTIONS_URL },
    demo: { submissionsUrl: urls.DEMO_SUBMISSIONS_URL, workOrdersUrl: urls.DEMO_WORKORDERS_URL, inspectionsUrl: urls.DEMO_INSPECTIONS_URL, dailyCap },
    assets: { PIPE: urls.ASSETS_PIPES_URL, VALVE: urls.ASSETS_VALVES_URL, HYDRANT: urls.ASSETS_HYDRANTS_URL },
    notifier: notifier as NotifierKind,
    teamsWebhookUrl,
    email,
    logLevel: logLevel as Config['logLevel']
  }
}

/** Presence-only summary for the health endpoint. Never returns values. */
export function configStatus (env: Env): { ok: boolean, checks: Record<string, boolean>, missing: string[] } {
  const checks: Record<string, boolean> = {}
  for (const k of REQUIRED_URLS) checks[k] = isLayerUrl(trimmed(env, k))
  checks.WEBHOOK_URL_TOKEN = (trimmed(env, 'WEBHOOK_URL_TOKEN') ?? '').length >= MIN_SECRET_LENGTH
  checks.WEBHOOK_SIGNATURE_KEY = (trimmed(env, 'WEBHOOK_SIGNATURE_KEY') ?? '').length >= MIN_SECRET_LENGTH
  checks.credentials = Boolean(trimmed(env, 'ARCGIS_API_KEY') ?? (trimmed(env, 'ARCGIS_CLIENT_ID') && trimmed(env, 'ARCGIS_CLIENT_SECRET')))
  let ok = true
  try { validateConfig(env) } catch { ok = false }
  return { ok, checks, missing: Object.entries(checks).filter(([, v]) => !v).map(([k]) => k) }
}
