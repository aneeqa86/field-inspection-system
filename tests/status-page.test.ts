// Field Inspection Status page: strings, escaping, states, and the static HTML (no browser).
import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
// @ts-expect-error plain ES module checked with checkJs in the functions project
import { STRINGS } from '../functions/web/i18n.js'
// @ts-expect-error plain ES module checked with checkJs in the functions project
import { escapeHtml, formatNumber, isStatus, rowHtml, t, workOrderText } from '../functions/web/status.js'

const html = readFileSync(new URL('../functions/index.html', import.meta.url), 'utf8')
type Row = Record<string, unknown>
const row = (o: Row = {}): Row => ({
  reference: 'INS-202611291200-ab12', assetId: 'VALV-000123', assetType: 'VALVE', conditionScore: 4, result: 'FAIL', highSeverity: true,
  date: '2026-11-29T12:00:00.000Z', processing: 'done', workOrder: { id: 'WO-202611291200-ab12', status: 'OPEN', priority: 'P2' }, source: 'demo', ...o
})

describe('page strings', () => {
  it('English and Arabic have the same keys and no empty values', () => {
    expect(Object.keys(STRINGS.ar).sort()).toEqual(Object.keys(STRINGS.en).sort())
    for (const lang of ['en', 'ar'] as const) for (const [k, v] of Object.entries(STRINGS[lang])) expect(String(v).trim(), `${lang}.${k}`).not.toBe('')
  })

  it('Arabic is in Arabic script (machine-drafted, docs/I18N.md)', () => {
    const arabic = (s: string) => /[؀-ۿ]/.test(s)
    const skip = new Set(['language']) // the toggle shows the other language's name
    for (const [k, v] of Object.entries(STRINGS.ar as Record<string, string>)) if (!skip.has(k)) expect(arabic(v), k).toBe(true)
  })

  it('every data-i18n key in the HTML exists', () => {
    for (const m of html.matchAll(/data-i18n="([^"]+)"/g)) expect(STRINGS.en, m[1]).toHaveProperty(m[1])
  })
})

describe('rendering helpers', () => {
  it('escapes everything that reaches innerHTML', () => {
    expect(escapeHtml('<img src=x onerror=1>"\'&')).toBe('&lt;img src=x onerror=1&gt;&quot;&#39;&amp;')
    const out = rowHtml('en', row({ reference: '<script>alert(1)</script>' }))
    expect(out).not.toContain('<script>')
    expect(out).toContain('&lt;script&gt;')
  })

  it('shows the work order, or why there is none', () => {
    expect(workOrderText('en', row())).toBe('WO-202611291200-ab12 · Open')
    expect(workOrderText('en', row({ workOrder: null, processing: 'done' }))).toBe('none')
    expect(workOrderText('en', row({ workOrder: null, processing: 'pending' }))).toBe('processing…')
    expect(workOrderText('ar', row({ workOrder: null, processing: 'done' }))).toBe('لا يوجد')
  })

  it('renders a row with header scope, result chip and translated labels', () => {
    const en = rowHtml('en', row())
    expect(en).toMatch(/<th scope="row">/)
    expect(en).toContain('kind="danger">Failed</calcite-chip>')
    expect(en).toContain('high severity')
    expect(rowHtml('ar', row())).toContain('صمام')
    expect(t('ar', 'title')).toBe('حالة الفحص الميداني')
    expect(formatNumber('en', 1234)).toBe('1,234')
  })

  it('accepts only well-formed status bodies', () => {
    expect(isStatus({ ok: true, rows: [], summary: { inspectionsToday: 0 } })).toBe(true)
    expect(isStatus({ ok: false })).toBe(false)
    expect(isStatus(null)).toBe(false)
  })
})

describe('static page', () => {
  it('has the title, demo notice, App 2 link slot, states and an accessible table', () => {
    expect(html).toContain('<title>Field Inspection Status</title>')
    expect(html).toContain('data-i18n="demoNotice"')
    expect(html).toContain('id="app2-link"')
    for (const id of ['loading', 'error', 'empty', 'table-wrap', 'retry', 'lang-toggle']) expect(html).toContain(`id="${id}"`)
    expect(html).toMatch(/<caption/)
    expect((html.match(/<th scope="col"/g) ?? []).length).toBe(8)
    expect(html).toContain('aria-live="polite"')
  })

  it('pins the Calcite version and loads nothing else from third parties', () => {
    const srcs = [...html.matchAll(/(?:src|href)="(https?:\/\/[^"]+)"/g)].map(m => m[1])
    for (const s of srcs) expect(s).toMatch(/^https:\/\/(js\.arcgis\.com\/calcite-components\/5\.2\.1\/|github\.com\/aneeqa86\/)/)
  })

  it('contains no org-specific link (they come from /api/status)', () => {
    expect(html).not.toMatch(/vercel\.app|maps\.arcgis\.com|survey123\.arcgis\.com\/share/)
  })
})
