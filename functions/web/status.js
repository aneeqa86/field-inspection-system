// @ts-check
// Field Inspection Status page logic. Plain ES module (no build step), type-checked with checkJs.
// Pure helpers are exported for tests/status-page.test.ts; the browser bootstrap at the bottom only runs in a browser.
import { STRINGS } from './i18n.js'

/** @typedef {import('./i18n.js').Lang} Lang */
/** @typedef {{ reference: string, assetId: string, assetType: string, conditionScore: number | null, result: 'PASS' | 'FAIL' | null,
 *   highSeverity: boolean, date: string | null, processing: 'pending' | 'done' | 'capped' | 'error',
 *   workOrder: { id: string, status: string | null, priority: string | null } | null, source: 'demo' | 'production' }} Row */
/** @typedef {{ ok: true, generatedAt: string, sources: string[], summary: { inspectionsToday: number, failedOrHighToday: number,
 *   openWorkOrders: number }, rows: Row[], truncated: boolean, links: { app2Url: string | null, demoFormUrl: string | null } }} Status */

export const REFRESH_MS = 60_000

/** @param {unknown} value */
export function escapeHtml (value) {
  return String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c)
}

/** @param {Lang} lang @param {string} key */
export function t (lang, key) {
  const table = /** @type {Record<string, string>} */ (STRINGS[lang] ?? STRINGS.en)
  return table[key] ?? /** @type {Record<string, string>} */ (STRINGS.en)[key] ?? key
}

/** @param {Lang} lang @param {number} n */
export function formatNumber (lang, n) {
  return new Intl.NumberFormat(lang === 'ar' ? 'ar' : 'en-GB').format(n)
}

/** @param {Lang} lang @param {string | null} iso */
export function formatDate (lang, iso) {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  return new Intl.DateTimeFormat(lang === 'ar' ? 'ar' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' }).format(d) + ' UTC'
}

/** Text for the work-order cell: the work order, or why there is none. @param {Lang} lang @param {Row} row */
export function workOrderText (lang, row) {
  if (row.workOrder) return row.workOrder.status ? `${row.workOrder.id} · ${t(lang, row.workOrder.status)}` : row.workOrder.id
  if (row.processing === 'pending') return t(lang, 'pending')
  if (row.processing === 'capped') return t(lang, 'capped')
  if (row.processing === 'error') return t(lang, 'error')
  return t(lang, 'none')
}

/** One table row as HTML (every value escaped). @param {Lang} lang @param {Row} row */
export function rowHtml (lang, row) {
  const result = row.result === 'FAIL' ? t(lang, 'fail') : row.result === 'PASS' ? t(lang, 'pass') : '—'
  const resultKind = row.result === 'FAIL' ? 'danger' : row.result === 'PASS' ? 'success' : 'neutral'
  const high = row.highSeverity ? ` <calcite-chip scale="s" kind="danger" appearance="outline-fill">${escapeHtml(t(lang, 'highSeverity'))}</calcite-chip>` : ''
  const source = row.source === 'production' ? t(lang, 'sourceProduction') : t(lang, 'sourceDemo')
  return '<tr>' +
    `<th scope="row"><span class="mono">${escapeHtml(row.reference)}</span> <span class="muted">(${escapeHtml(source)})</span></th>` +
    `<td class="mono">${escapeHtml(row.assetId)}</td>` +
    `<td>${escapeHtml(t(lang, row.assetType))}</td>` +
    `<td>${row.conditionScore === null ? '—' : escapeHtml(formatNumber(lang, row.conditionScore) + ' / ' + formatNumber(lang, 5))}</td>` +
    `<td><calcite-chip scale="s" kind="${resultKind}">${escapeHtml(result)}</calcite-chip>${high}</td>` +
    `<td>${escapeHtml(formatDate(lang, row.date))}</td>` +
    `<td class="mono">${escapeHtml(workOrderText(lang, row))}</td>` +
    `<td>${escapeHtml(row.workOrder?.priority ?? '—')}</td>` +
    '</tr>'
}

/** @param {unknown} body @returns {body is Status} */
export function isStatus (body) {
  const b = /** @type {any} */ (body)
  return !!b && b.ok === true && Array.isArray(b.rows) && !!b.summary && typeof b.summary.inspectionsToday === 'number'
}

/** @returns {Lang} */
function initialLang () {
  try {
    const saved = localStorage.getItem('fis-lang')
    if (saved === 'ar' || saved === 'en') return saved
  } catch { /* storage unavailable: fall back to the browser language */ }
  return (navigator.language || '').toLowerCase().startsWith('ar') ? 'ar' : 'en'
}

function boot () {
  /** @type {Lang} */
  let lang = initialLang()
  /** @type {Status | null} */
  let last = null
  let state = 'loading'
  /** @param {string} id */
  const el = id => /** @type {HTMLElement} */ (document.getElementById(id))

  function applyText () {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
    document.title = t(lang, 'title')
    for (const node of document.querySelectorAll('[data-i18n]')) node.textContent = t(lang, /** @type {string} */ (node.getAttribute('data-i18n')))
    const toggle = el('lang-toggle')
    toggle.textContent = t(lang, 'language')
    toggle.setAttribute('label', t(lang, 'languageLabel'))
    toggle.setAttribute('lang', lang === 'ar' ? 'en' : 'ar')
  }

  function render () {
    applyText()
    el('loading').hidden = state !== 'loading'
    el('error').hidden = state !== 'error'
    const hasRows = !!last && last.rows.length > 0
    el('empty').hidden = !(state === 'ready' && !hasRows)
    el('table-wrap').hidden = !hasRows
    if (last) {
      el('tile-today').textContent = formatNumber(lang, last.summary.inspectionsToday)
      el('tile-failed').textContent = formatNumber(lang, last.summary.failedOrHighToday)
      el('tile-open').textContent = formatNumber(lang, last.summary.openWorkOrders)
      el('rows').innerHTML = last.rows.map(r => rowHtml(lang, r)).join('')
      el('updated').textContent = `${t(lang, 'updated')}: ${formatDate(lang, last.generatedAt)}`
      const app2 = el('app2-link')
      if (last.links.app2Url) { app2.setAttribute('href', last.links.app2Url); app2.hidden = false } else app2.hidden = true
      const form = el('form-link')
      if (last.links.demoFormUrl) { form.setAttribute('href', last.links.demoFormUrl); form.hidden = false } else form.hidden = true
    }
  }

  async function load () {
    try {
      const res = await fetch('/api/status', { headers: { accept: 'application/json' } })
      const body = await res.json()
      if (!res.ok || !isStatus(body)) throw new Error('bad response')
      last = body
      state = 'ready'
    } catch {
      state = last ? 'ready' : 'error' // keep showing the last good data if a refresh fails
      if (!last) el('error').hidden = false
    }
    render()
  }

  el('lang-toggle').addEventListener('click', () => {
    lang = lang === 'ar' ? 'en' : 'ar'
    try { localStorage.setItem('fis-lang', lang) } catch { /* not persisted; fine */ }
    render()
  })
  el('retry').addEventListener('click', () => { state = 'loading'; render(); void load() })
  render()
  void load()
  setInterval(() => { if (document.visibilityState === 'visible') void load() }, REFRESH_MS)
}

if (typeof document !== 'undefined') {
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot)
  else boot()
}
