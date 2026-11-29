// Request authentication, two independent checks (docs/SECURITY.md):
//  1. URL token: the webhook URL path ends in a long random token (/api/webhook/<token>). Wrong token -> 404.
//  2. HMAC signature: ArcGIS Online feature-service webhooks created with a signatureKey send
//     x-esriHook-Signature: sha256=<hex HMAC-SHA256 of the raw body> (developers.arcgis.com, Create Webhook).
// Both compare in constant time. The payload is still never trusted: it is only a trigger (see handler.ts).
import { createHmac, timingSafeEqual } from 'node:crypto'

export const SIGNATURE_HEADER = 'x-esrihook-signature'
export const MAX_BODY_BYTES = 64 * 1024

function safeEqual (a: string, b: string): boolean {
  const ab = Buffer.from(a, 'utf8')
  const bb = Buffer.from(b, 'utf8')
  if (ab.length !== bb.length) {
    timingSafeEqual(ab, ab) // keep timing similar on length mismatch
    return false
  }
  return timingSafeEqual(ab, bb)
}

export function tokenFromPath (pathname: string): string | null {
  const m = /^\/api\/webhook\/([A-Za-z0-9_-]{32,256})\/?$/.exec(pathname)
  return m ? m[1] : null
}

export function checkUrlToken (pathname: string, expected: string): boolean {
  const got = tokenFromPath(pathname)
  return got !== null && expected.length > 0 && safeEqual(got, expected)
}

export function signBody (rawBody: string, key: string): string {
  return createHmac('sha256', key).update(rawBody, 'utf8').digest('hex')
}

/** Accepts "sha256=<hex>" or a bare hex digest, case-insensitive hex. */
export function checkSignature (rawBody: string, header: string | null, key: string): boolean {
  if (!header || !key) return false
  const value = header.trim().replace(/^sha256=/i, '').toLowerCase()
  if (!/^[0-9a-f]{64}$/.test(value)) return false
  return safeEqual(value, signBody(rawBody, key))
}

/** Reads the body with a size limit so a large request cannot exhaust the function. */
export async function readBodyLimited (request: Request, limit = MAX_BODY_BYTES): Promise<string | null> {
  const declared = Number(request.headers.get('content-length') ?? '0')
  if (declared > limit) return null
  const buf = await request.arrayBuffer()
  if (buf.byteLength > limit) return null
  return new TextDecoder('utf-8', { fatal: false }).decode(buf)
}
