// The public demo form cannot run custom JavaScript, so it scores with XPath. This test evaluates the demo form's
// exact XPath strings (tests/fixtures-xpath.json, generated from surveys/form_source.py by build_forms.py) with a
// small evaluator for the subset they use, and checks they agree with condition_score.js on every input.
import { describe, expect, it } from 'vitest'
import { readFileSync } from 'node:fs'
import { scoring } from './scoring.js'

type Val = number | string | boolean
type Vars = Record<string, Val>

const fixture = JSON.parse(readFileSync(new URL('./fixtures-xpath.json', import.meta.url), 'utf8')) as {
  xpath: Record<string, string>, result: string, priority: string
}

// ---- tiny XPath subset: if(), and, or, = != < <= > >=, + -, numbers, 'strings', ${refs}
function tokenize (s: string): string[] {
  const re = /\s*(\$\{[A-Za-z_]\w*\}|'[^']*'|\d+(?:\.\d+)?|<=|>=|!=|[(),=<>+-]|and\b|or\b|if\b)/y
  const out: string[] = []
  let m: RegExpExecArray | null
  re.lastIndex = 0
  while (re.lastIndex < s.length && (m = re.exec(s)) !== null) out.push(m[1])
  if (re.lastIndex < s.trimEnd().length) throw new Error(`cannot tokenize at ${s.slice(re.lastIndex)}`)
  return out
}

const num = (v: Val): number => (v === '' ? NaN : typeof v === 'boolean' ? (v ? 1 : 0) : Number(v))

function evaluate (expr: string, vars: Vars): Val {
  const t = tokenize(expr)
  let i = 0
  const peek = () => t[i]
  const take = (x?: string) => { const v = t[i++]; if (x && v !== x) throw new Error(`expected ${x} got ${v}`); return v }
  const orExpr = (): Val => { let l = andExpr(); while (peek() === 'or') { take(); const r = andExpr(); l = Boolean(l) || Boolean(r) } return l }
  const andExpr = (): Val => { let l = cmpExpr(); while (peek() === 'and') { take(); const r = cmpExpr(); l = Boolean(l) && Boolean(r) } return l }
  const cmpExpr = (): Val => {
    const l = addExpr()
    const op = peek()
    if (!['=', '!=', '<', '<=', '>', '>='].includes(op)) return l
    take()
    const r = addExpr()
    if (op === '=' || op === '!=') {
      // XPath 1.0: if either side is a string literal compare as strings, else as numbers.
      const eq = (typeof l === 'string' && typeof r === 'string') ? String(l) === String(r) : num(l) === num(r)
      return op === '=' ? eq : !eq
    }
    const a = num(l); const b = num(r)
    return op === '<' ? a < b : op === '<=' ? a <= b : op === '>' ? a > b : a >= b
  }
  const addExpr = (): Val => {
    let l = atom()
    while (peek() === '+' || peek() === '-') { const op = take(); const r = atom(); l = op === '+' ? num(l) + num(r) : num(l) - num(r) }
    return l
  }
  const atom = (): Val => {
    const x = take()
    if (x === 'if') {
      take('('); const c = orExpr(); take(','); const a = orExpr(); take(','); const b = orExpr(); take(')')
      return c ? a : b
    }
    if (x === '(') { const v = orExpr(); take(')'); return v }
    if (x.startsWith('${')) {
      const name = x.slice(2, -1)
      if (!(name in vars)) throw new Error(`unknown variable ${name}`)
      return vars[name]
    }
    if (x.startsWith("'")) return x.slice(1, -1)
    if (/^\d/.test(x)) return Number(x)
    throw new Error(`unexpected token ${x}`)
  }
  const v = orExpr()
  if (i !== t.length) throw new Error(`trailing tokens in ${expr}`)
  return v
}

/** Runs the demo form's calculate chain in document order, like Survey123 would. Values are stored as strings. */
function demoForm (inputs: { observed: string, maxSev: number, high: number, age: string }): Vars {
  // XLSForm values are strings; a calculated number is stored as its string form.
  const vars: Vars = { observed_condition: inputs.observed, max_severity: String(inputs.maxSev), high_defect_count: String(inputs.high), asset_age_years: inputs.age }
  const store = (v: Val) => (typeof v === 'boolean' ? String(v) : String(v))
  for (const name of ['sev_score', 'base_score', 'score_high', 'condition_score']) vars[name] = store(evaluate(fixture.xpath[name], vars))
  vars.result = store(evaluate(fixture.result, vars))
  vars.priority = store(evaluate(fixture.priority, vars))
  return vars
}

describe('evaluator sanity', () => {
  it('handles the subset', () => {
    expect(evaluate("if(${a} >= 2 and ${b} = '', 'x', 'y')", { a: '3', b: '' })).toBe('x')
    expect(evaluate('${a} + 1', { a: '4' })).toBe(5)
  })
})

describe('demo XPath scoring matches condition_score.js', () => {
  const ages = ['', '5', '49', '50', '75']
  const cases: Array<{ observed: string, maxSev: number, high: number, age: string }> = []
  for (const observed of ['1', '2', '3', '4', '5']) {
    for (let maxSev = 0; maxSev <= 4; maxSev++) {
      for (const high of [0, 1, 2, 3]) {
        if (high > 0 && maxSev < 3) continue // high defects imply a HIGH or CRITICAL worst severity
        for (const age of ages) cases.push({ observed, maxSev, high, age })
      }
    }
  }

  it(`agrees on all ${cases.length} input combinations`, () => {
    for (const c of cases) {
      const form = demoForm(c)
      const js = scoring.conditionScore(c.observed, c.maxSev, c.high, c.age)
      expect(form.condition_score, JSON.stringify(c)).toBe(String(js))
      expect(form.result, JSON.stringify(c)).toBe(scoring.inspectionResult(js, c.maxSev))
      expect(form.priority, JSON.stringify(c)).toBe(scoring.workOrderPriority(js, c.maxSev))
    }
  })

  it('stays empty while the observed condition is unanswered', () => {
    const form = demoForm({ observed: '', maxSev: 0, high: 0, age: '' })
    expect(form.condition_score).toBe('')
    expect(form.result).toBe('')
    expect(form.priority).toBe('')
  })
})
