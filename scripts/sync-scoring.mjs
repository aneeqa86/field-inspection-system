#!/usr/bin/env node
// Copies the Survey123 scoring script into the function project, byte for byte, as a .cjs file
// (the function package is ESM; .cjs keeps the same source loadable with require). Run after editing
// surveys/inspection/scripts/condition_score.js. tests/scoring-sync.test.ts fails if the copies differ.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const src = path.join(root, 'surveys', 'inspection', 'scripts', 'condition_score.js')
const dst = path.join(root, 'functions', 'src', 'scoring', 'condition_score.cjs')
const check = process.argv.includes('--check')
const a = fs.readFileSync(src)
const same = fs.existsSync(dst) && Buffer.compare(a, fs.readFileSync(dst)) === 0
if (check) {
  console.log(same ? 'sync-scoring: copies identical.' : 'sync-scoring: functions copy is STALE, run node scripts/sync-scoring.mjs')
  process.exit(same ? 0 : 1)
}
fs.mkdirSync(path.dirname(dst), { recursive: true })
fs.copyFileSync(src, dst)
console.log(`sync-scoring: copied to ${path.relative(root, dst)}`)
