import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { scoring } from './scoring.js'

const { conditionScore, inspectionResult, workOrderPriority, scoreExplanation } = scoring

describe('conditionScore (Survey123 crew form JS)', () => {
  it('is empty until the observed condition is answered', () => {
    expect(conditionScore('', '0', '0', '10')).toBe('')
    expect(conditionScore(undefined, undefined, undefined, undefined)).toBe('')
    expect(conditionScore(null, null, null, null)).toBe('')
    expect(conditionScore('9', '0', '0', '10')).toBe('')
  })

  it('uses the observed condition when there are no defects', () => {
    for (const o of [1, 2, 3, 4, 5]) expect(conditionScore(String(o), '0', '0', '10')).toBe(o)
  })

  it('takes the worse of observed condition and worst defect severity', () => {
    expect(conditionScore('1', '1', '0', '10')).toBe(2) // LOW
    expect(conditionScore('2', '2', '0', '10')).toBe(3) // MEDIUM
    expect(conditionScore('2', '3', '1', '10')).toBe(4) // HIGH
    expect(conditionScore('1', '4', '1', '10')).toBe(5) // CRITICAL
    expect(conditionScore('4', '1', '0', '10')).toBe(4) // observed wins
  })

  it('adds one for two or more high defects, capped at 5', () => {
    expect(conditionScore('2', '3', '2', '10')).toBe(5)
    expect(conditionScore('3', '2', '2', '10')).toBe(4)
    expect(conditionScore('5', '4', '3', '10')).toBe(5)
  })

  it('adds one for assets of 50 years or more only when already fair or worse', () => {
    expect(conditionScore('3', '0', '0', '50')).toBe(4)
    expect(conditionScore('2', '0', '0', '80')).toBe(2)
    expect(conditionScore('3', '0', '0', '49')).toBe(3)
    expect(conditionScore('4', '0', '0', '')).toBe(4) // unknown age
  })

  it('accepts numbers as well as strings and ignores junk', () => {
    expect(conditionScore(3, 2, 0, 12)).toBe(3)
    expect(conditionScore('3', 'x', 'y', 'z')).toBe(3)
    expect(conditionScore('3', '99', '0', '0')).toBe(5) // severity clamped to CRITICAL
  })
})

describe('inspectionResult and workOrderPriority', () => {
  it('fails at score 4 or with a critical defect', () => {
    expect(inspectionResult(3, 3)).toBe('PASS')
    expect(inspectionResult(4, 0)).toBe('FAIL')
    expect(inspectionResult(3, 4)).toBe('FAIL')
    expect(inspectionResult('', 0)).toBe('')
  })

  it('maps score and severity to App 2 priority codes', () => {
    expect(workOrderPriority(5, 0)).toBe('P1')
    expect(workOrderPriority(2, 4)).toBe('P1')
    expect(workOrderPriority(4, 3)).toBe('P2')
    expect(workOrderPriority(3, 2)).toBe('P3')
    expect(workOrderPriority(1, 0)).toBe('P4')
  })
})

describe('scoreExplanation', () => {
  it('lists the factors that drove the score', () => {
    expect(scoreExplanation('2', '3', '2', '60')).toBe('observed 2, worst defect high, 2 high defects (+1), age 60 years')
    expect(scoreExplanation('', '0', '0', '0')).toBe('')
  })
})

describe('Survey123 script constraints', () => {
  const src = readFileSync(new URL('../surveys/inspection/scripts/condition_score.js', import.meta.url), 'utf8')
    .replace(/\/\/.*$/gm, '').replace(/\/\*[\s\S]*?\*\//g, '')
  it('uses no network, DOM, async or module syntax (doc.esri.com pulldata JavaScript limits)', () => {
    for (const banned of [/\bfetch\(/, /XMLHttpRequest/, /\bdocument\./, /\bwindow\./, /\basync\b/, /\bawait\b/, /^\s*import\s/m, /^\s*export\s/m, /=>/, /\blet\b/, /\bconst\b/]) {
      expect(src).not.toMatch(banned)
    }
  })
})
