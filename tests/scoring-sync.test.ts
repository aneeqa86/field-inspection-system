import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'

describe('scoring script copies', () => {
  it('the function uses a byte-identical copy of the form script (node scripts/sync-scoring.mjs)', () => {
    const form = readFileSync(new URL('../surveys/inspection/scripts/condition_score.js', import.meta.url))
    const fn = readFileSync(new URL('../functions/src/scoring/condition_score.cjs', import.meta.url))
    expect(Buffer.compare(form, fn)).toBe(0)
  })
})
