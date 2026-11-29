// Loads the Survey123 scoring script exactly as committed (surveys/inspection/scripts/condition_score.js) and runs
// it as a classic script in a bare VM context: no require, no globals, the same way Survey123 treats it.
import { readFileSync } from 'node:fs'
import vm from 'node:vm'

export interface Scoring {
  conditionScore: (observed: unknown, maxSeverityRank: unknown, highDefectCount: unknown, ageYears: unknown) => number | ''
  inspectionResult: (score: unknown, maxSeverityRank: unknown) => 'PASS' | 'FAIL' | ''
  workOrderPriority: (score: unknown, maxSeverityRank: unknown) => 'P1' | 'P2' | 'P3' | 'P4'
  scoreExplanation: (observed: unknown, maxSeverityRank: unknown, highDefectCount: unknown, ageYears: unknown) => string
}

export const scoringSource = readFileSync(new URL('../surveys/inspection/scripts/condition_score.js', import.meta.url), 'utf8')

export function loadScoring (src: string = scoringSource): Scoring {
  const sandbox = { module: { exports: {} as Scoring } }
  vm.runInNewContext(src, sandbox, { filename: 'condition_score.js' })
  return sandbox.module.exports
}

export const scoring = loadScoring()
