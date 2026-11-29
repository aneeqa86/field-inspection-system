// POST /api/webhook/<WEBHOOK_URL_TOKEN> - ArcGIS Online feature-layer webhook for inspection submissions.
// All logic is in src/handler.ts (unit-tested with a fake fetch).
// maxDuration and the scoring file include are set in functions/vercel.json.
import { handleWebhook } from '../../src/handler.js'

export async function POST (request: Request): Promise<Response> {
  return handleWebhook(request, process.env, { fetch: (input, init) => fetch(input, init), now: Date.now })
}

export function GET (): Response {
  return Response.json({ ok: false, error: 'method not allowed' }, { status: 405 })
}
