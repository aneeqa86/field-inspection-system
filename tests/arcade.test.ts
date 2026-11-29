// Field Maps Arcade: every file compiles with Esri's own Arcade executor (@arcgis/core), and the renderers and pop-up
// return what the web map's symbols expect. Same approach as App 2.
import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'

const arcadeDir = path.resolve(import.meta.dirname, '..', 'fieldmaps', 'arcade')
const DAY = 86400000

let mods: {
  arcade: typeof import('@arcgis/core/arcade.js')
  Graphic: typeof import('@arcgis/core/Graphic.js').default
  FeatureLayer: typeof import('@arcgis/core/layers/FeatureLayer.js').default
} | null = null
async function load () {
  if (!mods) {
    mods = {
      arcade: await import('@arcgis/core/arcade.js'),
      Graphic: (await import('@arcgis/core/Graphic.js')).default,
      FeatureLayer: (await import('@arcgis/core/layers/FeatureLayer.js')).default
    }
  }
  return mods
}

// Date fields must be typed (as on a real layer); values are epoch milliseconds, as the REST API returns them.
const DATE_FIELDS = ['last_inspected_on', 'follow_up_due']

function read (name: string, interval = 730): string {
  return fs.readFileSync(path.join(arcadeDir, name), 'utf8').replace(/__INTERVAL_DAYS__/g, String(interval))
}

async function featureExpr (src: string) {
  const { arcade, Graphic, FeatureLayer } = await load()
  const ex = await arcade.createArcadeExecutor(src, { variables: [{ name: '$feature', type: 'feature' }] })
  return (attributes: Record<string, unknown>) => {
    const fields = [{ name: 'oid', type: 'oid' as const }, ...Object.keys(attributes).map(name => ({
      name, type: DATE_FIELDS.includes(name) ? 'date' as const : 'string' as const
    }))]
    const layer = new FeatureLayer({ source: [], objectIdField: 'oid', geometryType: 'point', fields })
    return ex.execute({ $feature: new Graphic({ attributes: { oid: 1, ...attributes }, layer }) })
  }
}

describe('Field Maps Arcade', () => {
  it('finds the expression files', () => {
    expect(fs.readdirSync(arcadeDir).filter(f => f.endsWith('.arcade')).length).toBeGreaterThanOrEqual(4)
  })

  it('asset renderer classes overdue and high-risk assets', async () => {
    const run = await featureExpr(read('asset-status-renderer.arcade', 730))
    const now = Date.now()
    expect(run({ last_inspected_on: now - 10 * DAY, risk_band: 'Low' })).toBe('Up to date')
    expect(run({ last_inspected_on: now - 800 * DAY, risk_band: 'Moderate' })).toBe('Overdue')
    expect(run({ last_inspected_on: now - 10 * DAY, risk_band: 'Critical' })).toBe('High risk')
    expect(run({ last_inspected_on: null, risk_band: 'High' })).toBe('Overdue, high risk')
  }, 60000)

  it('asset pop-up reports days overdue', async () => {
    const run = await featureExpr(read('asset-inspection-popup.arcade', 365))
    const out = run({ last_inspected_on: Date.now() - 400 * DAY }) as { type: string, text: string }
    expect(out.type).toBe('text')
    expect(out.text).toMatch(/Overdue by 3[45] days/)
    expect((run({ last_inspected_on: null }) as { text: string }).text).toMatch(/Never inspected/)
  }, 60000)

  it('submission renderer flags overdue follow-ups before failures', async () => {
    const run = await featureExpr(read('submission-renderer.arcade'))
    const now = Date.now()
    expect(run({ follow_up_status: 'OPEN', follow_up_due: now - 2 * DAY, result: 'FAIL' })).toBe('Follow-up overdue')
    expect(run({ follow_up_status: null, result: 'FAIL' })).toBe('Failed')
    expect(run({ follow_up_status: 'OPEN', follow_up_due: now + 5 * DAY, result: 'PASS' })).toBe('Follow-up open')
    expect(run({ follow_up_status: 'DONE', result: 'PASS' })).toBe('Passed')
  }, 60000)

  it('form nearest-asset expression compiles with $feature and $map', async () => {
    const { arcade } = await load()
    const ex = await arcade.createArcadeExecutor(read('form-nearest-asset.arcade'), {
      variables: [{ name: '$feature', type: 'feature' }, { name: '$map', type: 'featureSetCollection' }]
    })
    expect(ex).toBeTruthy()
  }, 60000)
})
