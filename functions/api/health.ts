// GET /api/health - configuration check (and ?deep=1 credential/read/write check) for scripts/smoke_test_org.py.
import { handleHealth } from '../src/health.js'

export async function GET (request: Request): Promise<Response> {
  return handleHealth(request, process.env, (input, init) => fetch(input, init))
}
