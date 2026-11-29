// Structured JSON logs (one line per event, readable in Vercel's log view). Secrets are never logged:
// redact() masks tokens, keys and URL path tokens before anything is written.

export type Level = 'debug' | 'info' | 'warn' | 'error'
const ORDER: Record<Level, number> = { debug: 10, info: 20, warn: 30, error: 40 }

const SECRET_KEYS = /token|secret|key|password|authorization|signature/i

export function redact (value: unknown, depth = 0): unknown {
  if (depth > 6) return '[depth]'
  if (typeof value === 'string') {
    return value
      .replace(/([?&](?:token|f_token|key|apikey)=)[^&\s]+/gi, '$1[redacted]')
      .replace(/(\/api\/webhook\/)[^/?\s]+/g, '$1[redacted]')
  }
  if (Array.isArray(value)) return value.map(v => redact(v, depth + 1))
  if (value && typeof value === 'object') {
    const out: Record<string, unknown> = {}
    for (const [k, v] of Object.entries(value)) out[k] = SECRET_KEYS.test(k) ? '[redacted]' : redact(v, depth + 1)
    return out
  }
  return value
}

export interface Logger {
  debug: (msg: string, data?: Record<string, unknown>) => void
  info: (msg: string, data?: Record<string, unknown>) => void
  warn: (msg: string, data?: Record<string, unknown>) => void
  error: (msg: string, data?: Record<string, unknown>) => void
  lines?: string[]
}

export function createLogger (level: Level = 'info', requestId = '', sink: (line: string) => void = l => console.log(l)): Logger {
  const write = (lvl: Level, msg: string, data?: Record<string, unknown>) => {
    if (ORDER[lvl] < ORDER[level]) return
    sink(JSON.stringify({ t: new Date().toISOString(), level: lvl, requestId, msg, ...(data ? redact(data) as object : {}) }))
  }
  return {
    debug: (m, d) => write('debug', m, d),
    info: (m, d) => write('info', m, d),
    warn: (m, d) => write('warn', m, d),
    error: (m, d) => write('error', m, d)
  }
}

/** Logger that keeps lines in memory (tests). */
export function memoryLogger (): Logger & { lines: string[] } {
  const lines: string[] = []
  return { ...createLogger('debug', 'test', l => lines.push(l)), lines }
}
