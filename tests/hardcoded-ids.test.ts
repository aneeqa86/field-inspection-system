import { describe, expect, it } from 'vitest'
// @ts-expect-error plain ESM module without type declarations
import { scanText, isAllowed } from '../scripts/lib/hardcoded-ids.mjs'

type Finding = { rule: string }

describe('hard-coded ID check', () => {
  it('flags org hostnames, hosted service URLs and 32-character IDs', () => {
    // Built at runtime so this test file does not trip the repo scan itself.
    const host = ['example-org', 'maps', 'arcgis', 'com'].join('.')
    const services = ['services7', 'arcgis', 'com'].join('.')
    const id = '0123456789abcdef'.repeat(2)
    const text = [
      `portal = "https://${host}"`,
      `url = "https://${services}/AbC/arcgis/rest/services/X/FeatureServer/0"`,
      `id = "${id}"`
    ].join('\n')
    const rules = (scanText(text) as Finding[]).map(f => f.rule)
    expect(rules).toEqual(['org-hostname', 'hosted-service-url', 'item-id'])
  })

  it('ignores placeholders, GUIDs with dashes and generic hosts', () => {
    const text = [
      'url = "{{SUBMISSIONS_URL}}"',
      'guid = "{0123ABCD-0123-0123-0123-0123456789AB}"',
      'portal = "https://www.arcgis.com/sharing/rest"',
      'survey = "https://survey123.arcgis.com/share/{{FORM_ITEM_ID}}"'
    ].join('\n')
    expect(scanText(text)).toEqual([])
  })

  it('does not flag longer hex runs (hashes) as item IDs', () => {
    expect(scanText('sha256=' + 'a'.repeat(64))).toEqual([])
  })

  it('allows example values only in .env.example and docs', () => {
    expect(isAllowed('.env.example')).toBe(true)
    expect(isAllowed('docs/SECURITY.md')).toBe(true)
    expect(isAllowed('README.md')).toBe(true)
    expect(isAllowed('scripts/publish_content.py')).toBe(false)
    expect(isAllowed('surveys/inspection/inspection.xlsx')).toBe(false)
  })
})
