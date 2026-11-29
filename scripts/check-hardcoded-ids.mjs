#!/usr/bin/env node
// Fails (exit 1) if org hostnames, hosted service URLs or 32-character IDs appear outside
// .env.example and docs. Also scans the XML inside .xlsx/.docx templates. CI runs it on every push.
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { scanRepo } from './lib/hardcoded-ids.mjs'

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const findings = await scanRepo(repoRoot)
if (findings.length === 0) {
  console.log('check:ids: no hard-coded org URLs, service URLs or item IDs found.')
  process.exit(0)
}
for (const f of findings) console.error(`${f.file}:${f.line}  ${f.message}  (${f.match})`)
console.error(`check:ids: ${findings.length} finding(s). Move these values to content-manifest.json or .env.example.`)
process.exit(1)
