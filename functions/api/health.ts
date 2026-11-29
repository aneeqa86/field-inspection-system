// GET /api/health - liveness and configuration check for scripts/smoke_test_org.py.
// Reports which settings are present (never their values) so a mis-configured deployment is obvious.
import { configStatus } from '../src/config.js'

export function GET (): Response {
  const status = configStatus(process.env)
  return Response.json(
    { ok: status.ok, service: 'field-inspection-system', version: '1.0.0', checks: status.checks, missing: status.missing },
    { status: status.ok ? 200 : 503, headers: { 'cache-control': 'no-store' } }
  )
}
