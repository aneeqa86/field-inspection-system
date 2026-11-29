// The same scoring rules the crew form runs (surveys/inspection/scripts/condition_score.js), loaded from a byte-identical
// copy (scripts/sync-scoring.mjs; tests/scoring-sync.test.ts checks it). The function recomputes the score from the
// stored answers, so a record posted straight to the REST endpoint cannot choose its own result.
import { createRequire } from 'node:module'

const require = createRequire(import.meta.url)

interface ScoringModule {
  conditionScore: (o: unknown, s: unknown, h: unknown, a: unknown) => number | ''
  inspectionResult: (score: unknown, s: unknown) => 'PASS' | 'FAIL' | ''
  workOrderPriority: (score: unknown, s: unknown) => 'P1' | 'P2' | 'P3' | 'P4'
}

export const scoring = require('./scoring/condition_score.cjs') as ScoringModule
