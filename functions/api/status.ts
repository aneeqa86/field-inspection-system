// GET /api/status - public, read-only feed for the Field Inspection Status page. Safe fields only, cached ~60 s.
import { handleStatus } from '../src/status.js'

export async function GET (request: Request): Promise<Response> {
  return handleStatus(request, process.env, (input, init) => fetch(input, init))
}
