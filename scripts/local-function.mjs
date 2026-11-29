#!/usr/bin/env node
// Runs the function's own handlers locally against the real org, with the variables in .env.vercel. No server is started.
//
//   node scripts/local-function.mjs health      deep health check: token, reads every layer, sandbox write + delete
//   node scripts/local-function.mjs e2e         end-to-end on the DEMO path: submits one failing inspection anonymously
//                                               to the public add-only view (exactly what the public form does), then
//                                               calls the webhook handler with a correctly signed payload
//
// Needs `pnpm build` first (compiles functions/dist). Demo data only: e2e writes to the sandbox, never to App 2.
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import crypto from 'node:crypto'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const envFile = path.join(root, '.env.vercel')
if (!fs.existsSync(envFile)) { console.error('Run python scripts/make_vercel_env.py first.'); process.exit(1) }
const env = Object.fromEntries(fs.readFileSync(envFile, 'utf8').split(/\r?\n/).filter(l => l && !l.startsWith('#') && l.includes('='))
  .map(l => [l.slice(0, l.indexOf('=')), l.slice(l.indexOf('=') + 1)]))
const dist = path.join(root, 'functions', 'dist', 'src')
fs.mkdirSync(path.join(dist, 'scoring'), { recursive: true })
fs.copyFileSync(path.join(root, 'functions', 'src', 'scoring', 'condition_score.cjs'), path.join(dist, 'scoring', 'condition_score.cjs'))
const mod = name => import(pathToFileURL(path.join(dist, name)).href)
const mode = process.argv[2] ?? 'health'

async function health () {
  const { handleHealth } = await mod('health.js')
  const req = new Request('https://local.test/api/health?deep=1', { headers: { authorization: `Bearer ${env.WEBHOOK_URL_TOKEN}` } })
  const res = await handleHealth(req, env, fetch)
  const body = await res.json()
  console.log(JSON.stringify({ status: res.status, ok: body.ok, credentials: body.credentials, read: body.read, demoWrite: body.demoWrite, missing: body.missing }, null, 2))
  return body.ok ? 0 : 1
}

async function e2e () {
  const { handleWebhook } = await mod('handler.js')
  const view = env.DEMO_SUBMISSIONS_URL.replace('/FieldInspections_Demo/', '/FieldInspections_Demo_Submit/')
  // 1. Anonymous submission to the public add-only view (what the demo web form sends): one failing inspection + one defect.
  const assetId = process.argv[3] ?? 'VALV-000001'
  const now = new Date()
  const stamp = now.toISOString().replace(/[-:T]/g, '').slice(0, 12)
  const inspectionId = `INS-${stamp}-${crypto.randomBytes(2).toString('hex')}`
  const gid = `{${crypto.randomUUID().toUpperCase()}}`
  const assetType = { PIPE: 'PIPE', VALV: 'VALVE', HYDR: 'HYDRANT' }[assetId.slice(0, 4)]
  // Point near Al Malqa, Riyadh (Web Mercator); the demo record is synthetic.
  const geometry = { x: 5191000, y: 2898000, spatialReference: { wkid: 102100 } }
  const adds = [{ geometry, attributes: { globalid: gid, inspection_id: inspectionId, asset_id: assetId, asset_type: assetType, visit_type: 'ROUTINE',
    inspected_on: now.getTime(), inspector: 'Demo visitor (local e2e test)', observed_condition: 5, condition_score: 5, result: 'FAIL', priority: 'P1',
    defect_codes: 'LEAK', defect_count: 1, max_severity: 3, high_defect_count: 1, follow_up_required: 'yes', follow_up_status: 'OPEN', is_demo: 'yes',
    notes: 'Local end-to-end test. Demo data.' } }]
  const defects = [{ geometry, attributes: { globalid: `{${crypto.randomUUID().toUpperCase()}}`, parentglobalid: gid, defect_component: 'V_BODY', defect_type: 'LEAK', severity: 'HIGH', severity_rank: 3,
    defect_note: 'Local end-to-end test. Demo data.' } }]
  const service = view.replace(/\/\d+$/, '')
  const body = new URLSearchParams({ f: 'json', useGlobalIds: 'true', rollbackOnFailure: 'true',
    edits: JSON.stringify([{ id: 0, adds }, { id: 1, adds: defects }]) })
  const r = await (await fetch(`${service}/applyEdits`, { method: 'POST', body })).json()
  const ok = Array.isArray(r) && r.every(l => (l.addResults ?? []).every(a => a.success))
  console.log('1. anonymous submission to the public view:', ok ? 'accepted' : JSON.stringify(r))
  if (!ok) return 1
  // 2. Signed webhook call, as ArcGIS Online would send it (payload format from the Esri docs).
  const payload = JSON.stringify([{ name: 'field-inspection-demo', layerId: 0, orgId: 'local', serviceName: 'FieldInspections_Demo',
    lastUpdatedTime: Date.now(), changesUrl: 'https://example.invalid/extractChanges?serverGens=[0,0]', events: ['FeaturesCreated'] }])
  const sig = crypto.createHmac('sha256', env.WEBHOOK_SIGNATURE_KEY).update(payload).digest('hex')
  const req = new Request(`https://local.test/api/webhook/${env.WEBHOOK_URL_TOKEN}`, { method: 'POST', body: payload,
    headers: { 'content-type': 'application/json', 'x-esriHook-Signature': `sha256=${sig}` } })
  const res = await handleWebhook(req, env, { fetch, now: Date.now, logger: { debug () {}, info () {}, warn: (m, d) => console.log('   warn:', m, JSON.stringify(d ?? {})), error: (m, d) => console.log('   error:', m, JSON.stringify(d ?? {})) } })
  const out = await res.json()
  console.log('2. webhook handler:', res.status, JSON.stringify(out.outcomes ?? out))
  // 3. Second delivery of the same event must not create a second work order.
  const res2 = await handleWebhook(new Request(req.url, { method: 'POST', body: payload, headers: req.headers }), env, { fetch, now: Date.now, logger: { debug () {}, info () {}, warn () {}, error () {} } })
  console.log('3. redelivery:', res2.status, JSON.stringify((await res2.json()).outcomes))
  console.log(`   inspection ${inspectionId}, expected work order WO-${inspectionId.slice(4)}`)
  return res.status === 200 ? 0 : 1
}

// process.exitCode (not process.exit) so open keep-alive sockets close cleanly on Windows.
if (mode === 'health') process.exitCode = await health()
else if (mode === 'e2e') process.exitCode = await e2e()
else { console.error('usage: node scripts/local-function.mjs health|e2e [ASSET-ID]'); process.exitCode = 2 }
