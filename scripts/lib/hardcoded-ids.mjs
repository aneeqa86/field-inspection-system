// Detects org-specific ArcGIS values that must never be hard-coded in committed source:
// org portal hostnames, hosted service URLs and 32-character item / client IDs.
// Real values flow through content-manifest.json (git-ignored) and environment variables.
import fs from 'node:fs'
import path from 'node:path'

export const RULES = [
  { id: 'org-hostname', re: /\b[a-z0-9-]+\.maps\.arcgis\.com\b/gi, message: 'ArcGIS Online org hostname' },
  { id: 'hosted-service-url', re: /\bservices\d*\.arcgis\.com\b/gi, message: 'hosted feature service URL' },
  { id: 'item-id', re: /(?<![0-9a-f-])[0-9a-f]{32}(?![0-9a-f-])/gi, message: '32-character item or client ID' }
]

// Paths (relative, forward slashes) where example values are allowed: env example and docs.
export const ALLOW = [/^\.env\.example$/, /^docs\//, /\.md$/i]

const SKIP_DIRS = new Set([
  '.git', 'node_modules', 'dist', 'coverage', 'build', '.vercel', '.pnpm-store',
  '__pycache__', '.venv', 'venv', '.pytest_cache', '.ruff_cache', '.mypy_cache'
])
const SKIP_FILES = new Set(['pnpm-lock.yaml', 'package-lock.json', 'content-manifest.json'])
// Git-ignored, per-org outputs of the scripts.
const SKIP_FILE_RE = [/^content-manifest\..+\.json$/, /^clone-report\..+\.json$/, /^\.env(\.(?!example$).+)?$/]
const TEXT_EXT = new Set([
  '.ts', '.js', '.mjs', '.cjs', '.json', '.py', '.arcade', '.yml', '.yaml', '.html', '.css', '.svg',
  '.txt', '.toml', '.cfg', '.ini', '.ps1', '.sh', '.csv', '.xml', ''
])
// Binary Office files are unzipped and their XML parts scanned (XLSForm templates, report templates).
const ZIP_EXT = new Set(['.xlsx', '.docx'])

/** Returns findings for one text. */
export function scanText (text) {
  const findings = []
  text.split(/\r?\n/).forEach((line, i) => {
    for (const rule of RULES) {
      rule.re.lastIndex = 0
      let m
      while ((m = rule.re.exec(line)) !== null) {
        findings.push({ line: i + 1, rule: rule.id, message: rule.message, match: m[0] })
      }
    }
  })
  return findings
}

export function isAllowed (relPath) {
  return ALLOW.some(re => re.test(relPath))
}

export function listFiles (root) {
  const out = []
  const walk = dir => {
    for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
      const abs = path.join(dir, entry.name)
      const rel = path.relative(root, abs).split(path.sep).join('/')
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) continue
        walk(abs)
      } else if (entry.isFile()) {
        if (SKIP_FILES.has(entry.name) || SKIP_FILE_RE.some(re => re.test(entry.name))) continue
        const ext = path.extname(entry.name).toLowerCase()
        if (entry.name.startsWith('~$')) continue
        if (!TEXT_EXT.has(ext) && !ZIP_EXT.has(ext) && !entry.name.startsWith('.env')) continue
        out.push(rel)
      }
    }
  }
  walk(root)
  return out
}

/** Minimal ZIP reader (stored and deflated entries) so Office files can be scanned without dependencies. */
export async function zipTexts (buffer) {
  const { inflateRawSync } = await import('node:zlib')
  const texts = []
  let eocd = -1
  for (let i = buffer.length - 22; i >= 0; i--) {
    if (buffer.readUInt32LE(i) === 0x06054b50) { eocd = i; break }
  }
  if (eocd < 0) return texts
  const count = buffer.readUInt16LE(eocd + 10)
  let p = buffer.readUInt32LE(eocd + 16)
  for (let n = 0; n < count; n++) {
    if (buffer.readUInt32LE(p) !== 0x02014b50) break
    const method = buffer.readUInt16LE(p + 10)
    const csize = buffer.readUInt32LE(p + 20)
    const nameLen = buffer.readUInt16LE(p + 28)
    const extraLen = buffer.readUInt16LE(p + 30)
    const commentLen = buffer.readUInt16LE(p + 32)
    const local = buffer.readUInt32LE(p + 42)
    const name = buffer.toString('utf8', p + 46, p + 46 + nameLen)
    const lNameLen = buffer.readUInt16LE(local + 26)
    const lExtraLen = buffer.readUInt16LE(local + 28)
    const start = local + 30 + lNameLen + lExtraLen
    const raw = buffer.subarray(start, start + csize)
    if (name.endsWith('.xml')) {
      const data = method === 8 ? inflateRawSync(raw) : raw
      texts.push({ name, text: data.toString('utf8') })
    }
    p += 46 + nameLen + extraLen + commentLen
  }
  return texts
}

export async function scanRepo (root) {
  const results = []
  for (const rel of listFiles(root)) {
    if (isAllowed(rel)) continue
    const abs = path.join(root, rel)
    if (ZIP_EXT.has(path.extname(rel).toLowerCase())) {
      for (const part of await zipTexts(fs.readFileSync(abs))) {
        for (const f of scanText(part.text)) results.push({ file: `${rel}!${part.name}`, ...f })
      }
      continue
    }
    for (const f of scanText(fs.readFileSync(abs, 'utf8'))) results.push({ file: rel, ...f })
  }
  return results
}
