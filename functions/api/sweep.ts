// POST /api/sweep - scheduled processing of unprocessed submissions (see handleSweep in src/handler.ts).
import { handleSweep } from '../src/handler.js'

export async function POST (request: Request): Promise<Response> {
  return handleSweep(request, process.env, { fetch: (input, init) => fetch(input, init), now: Date.now })
}
