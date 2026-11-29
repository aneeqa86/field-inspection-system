# Status

Last updated 2026-11-29. Demo data throughout.

## Done

| Area | State | Verified by |
|---|---|---|
| Repo, CI | Public repo `aneeqa86/field-inspection-system`, GitHub Actions on every push and PR (Node: ID check, lint, type-check, tests, function build; Python: ruff, pytest, XLSForm and report freshness, pyxform) | CI green |
| App 2 dependency | App 2's published content found in `grel.maps.arcgis.com`; schema 1.1.0 vendored as the contract | contract tests; smoke test checks the live App 2 layers against it |
| Content | `FieldInspections` (submissions + related defects, change tracking, sync), `FieldInspections_Demo` + public add-only view, `FieldWorkTables_Demo` (sandbox WorkOrders and Inspections with App 2's fields), `FieldQuickReports`, group *Field Inspection Crew* | smoke test: anonymous query of the demo view is refused, crew layer requires a token |
| Survey123 forms | Crew form (lookups, `search()` finder, cascades, related defects repeat, calculations, JS scoring, accuracy warning, signature, Inbox, certificate request) and public demo form (XPath scoring), en/ar/ur, thank-you screens; published and shared | Survey123-aware lint, pyxform conversion, 22 form tests, Esri's own schema check during publish, published package inspected (submission URL, Inbox query) |
| Scoring | `condition_score.js` shared by form, tests and function | unit tests; XPath parity on 275 inputs; byte-identical copy check |
| Field Maps | Crew web map: App 2 assets (read-only, overdue / high-risk renderer, pop-up with inspection status and Survey123 launch link), inspections, defects, quick reports, smart forms, zone bookmarks, offline settings | Arcade executed with `@arcgis/core`; web map JSON tests; smoke test |
| QuickCapture | Project item with five one-tap buttons | `qc.project.json` written and read back; template tests; smoke test |
| Function | Webhook (token + HMAC, payload as trigger, server-side re-read and re-score, idempotent writes, retries, demo cap, notifier), health and deep health | 43 function tests with an in-memory ArcGIS fake (end to end, idempotency, concurrent duplicate, retries, outage, demo routing, cap, log redaction); builds |
| Reports | Bilingual certificate template uploaded and linked to the crew survey; capped, credit-gated generation | template tests (placeholders exist, sections balance) |
| Function against the real org (local, not deployed) | Item-scoped app credentials (4 items) created; secrets and credentials in git-ignored `.env`; `.env.vercel` ready for Vercel's Import .env | `node scripts/local-function.mjs health`: reads all 9 layers, sandbox write ok. `e2e`: anonymous submission to the public view -> signed webhook -> 2 sandbox work orders (P1) and inspection summaries, submissions marked `WO_CREATED`, redelivery created nothing, App 2 production tables unchanged (612 / 1,721) |
| Live loop | Function deployed on Vercel (Git deploys from `main`, v1.1.0); webhooks registered and active; **GitHub Actions sweep every 5 minutes** | Live: a demo submission waiting in ArcGIS Online became work order `WO-202611291638-9bd7` through the sweep workflow (HTTP 200) |
| Status page | Public **Field Inspection Status** page at the function's root and `GET /api/status`: tiles (inspections today, failed or high severity today, open work orders), latest 20 inspections linked to their work orders, App 2 link, en/ar, 60 s refresh, loading / empty / error states | 22 tests (field allow-list, caps, empty data, cache, link safety, escaping, strings); run locally against the org: HTTP 200, 3 demo inspections each linked to its work order, 1.2 KB |
| Portability | `clone_to_org.py` (rebuild strategy runs every script against a new manifest; clone strategy experimental), `smoke_test_org.py`, hard-coded-ID check | **smoke test: 63 passed, 1 warning, 0 failed** (warning: App 2 sync for offline areas) |
| Docs | README, ARCHITECTURE, DEPLOY, MOVE-TO-ANOTHER-ORG, SECURITY, FIELD-GUIDE, I18N, SCHEMA-REQUESTS, DATA-SOURCES, LICENSE | |

Credits used: feature storage for empty layers only (the org had 81.7 credits at the start). No reports generated, no offline areas created.

## Still manual for you

1. ~~Secrets~~ and ~~ArcGIS credential~~: done 2026-11-29 (app credentials, item access to 4 items; the org refuses legacy API keys).
2. ~~Vercel~~, ~~webhooks~~, ~~sweep schedule~~: done 2026-11-29. Delete `.env.vercel` and `.env.urls` from the project folder if they are still there (they hold secrets / are no longer needed).
3. **Webhook deliveries (optional diagnosis):** ArcGIS Online shows 0 delivery attempts for both webhooks. If you want to chase it, run `vercel login` once so I can read the function's request logs, or ask Esri support whether feature-layer webhooks are available for this licence. Nothing depends on it: the sweep processes everything.
6. **First end-to-end test:** submit one failing inspection on the public demo form (DEPLOY.md step 5). Afterwards run `build_reports.py --check-syntax` and `build_reports.py --sample <objectid>` (both free) on a crew record to validate the certificate.
7. **QuickCapture designer, once:** open the project and add the *Full inspection* link button ([docs/FIELD-GUIDE.md](docs/FIELD-GUIDE.md#quickcapture-designer-step)). Tell me if the designer reports any problem with the scripted JSON.
8. **Languages:** review the Urdu, and arrange a native-speaker review of the Arabic ([docs/I18N.md](docs/I18N.md)).
9. **Optional:** a Teams incoming or Workflows webhook URL for `TEAMS_WEBHOOK_URL` (set `NOTIFIER=teams`).
10. **Optional, App 2:** decide on [request R1](docs/SCHEMA-REQUESTS.md) (enable Sync on App 2's editable layer). Only after that can the map go offline; then approve the storage cost and run `build_fieldmaps.py --offline-area PZ-NW --yes-spend-credits`.
11. **Optional, App 2:** set App 2's `SURVEY123_FORM_ITEM_ID` to the crew form's item ID (`content-manifest.json` > `items.crewSurvey.id`) so App 2's Work Orders widget opens this form.
12. **Media** for the README (planned for a later cloud session).

## Status page: your step

Add to Vercel (Settings > Environment Variables) and redeploy: `APP2_URL=https://water-network-asset-risk-platform.vercel.app` and `DEMO_FORM_URL` (print both with `publish_content.py --print-env`). Leave `STATUS_INCLUDE_PRODUCTION` unset to show demo data only. Without `APP2_URL` the page works but hides the App 2 button.

## Not verified (no browser, no device, one org)

- The status page has not been opened in a browser (Calcite rendering, RTL layout, contrast and keyboard order are by construction and tests, not visual checks).
- Nothing has been opened in Survey123 (field or web app), Field Maps, QuickCapture or the designers. Specifically unconfirmed on a device: `pulldata("@layer")` lookups, the `search()` finder, the JS score in the field app, `calculationMode=whenEmpty` with the finder, the accuracy warning, RTL layout, the Inbox list, Field Maps smart forms and the `$map` nearest-asset expression, the QuickCapture JSON in the designer.
- Feature-layer webhook delivery: registered, active and correctly scheduled, but ArcGIS Online has made 0 delivery attempts in this org; the real payload shape is therefore unseen (the function now matches by service name and logs the payload shape). The scheduled sweep is the working path.
- Esri's server-side report syntax check (skipped while the layer is empty).
- `clone_items` (only one org available).
- Teams and email delivery (no channel configured).

## Decisions made

- **Scheduled sweep** (GitHub Actions, every 5 minutes, bearer token in the repo secret `SWEEP_TOKEN`) because webhooks were never delivered; chosen over a Survey123 webhook, which is unsigned and only fires for Survey123 clients.
- **Feature-layer webhook** instead of a Survey123 webhook: signed, client-independent, documented; the URL token stays as defence in depth.
- **Two form variants from one source** because custom JavaScript is not supported in public surveys; the XPath copy is proven equal by test.
- **Asset lookups use App 2's public view**, which works anonymously for the public form. The function uses App 2's editable layer for GlobalIDs.
- **Sandbox work tables owned by App 3** (App 2's field list, App 3's service), so demo traffic never reaches App 2's production tables and App 2 needed no change.
- **Inspection summary for every processed submission, work order only for failed or high-severity ones** (any HIGH or CRITICAL defect). Work order type: REPLACE for very poor old assets the inspector also judged poor, EXERCISE for a lone seized valve, FLUSH for low flow only, otherwise REPAIR. Due dates P1 2 days, P2 7, P3 30, P4 90 (illustrative).
- **Demo daily cap 25**, counted on the sandbox table's server-set `CreationDate`.
- **App-token row access** on the three services the function uses (anonymous query and update at row level, never delete), because app tokens get the anonymous editor-tracking rules; sharing stays the gate and the smoke test fails if those services are ever shared publicly. Approved by you on 2026-11-29 over switching editor tracking off.
- **App credentials instead of an API key:** the org refuses legacy API keys; the empty item from that attempt is in the recycle bin.
- **Lowercase `objectid`/`globalid`** (Survey123's convention): Esri's publish-time schema check needs them on repeat layers. The first services, empty and minutes old, were deleted and recreated for this; `publish_content.py --recreate` refuses to delete anything holding records.
- **Three empty duplicate form items** left by failed first publish attempts were moved to the ArcGIS Online recycle bin (recoverable), and publishing now reuses items by title.
- **ArcGIS API for Python 2.4.2 workarounds** (documented in code): `submission_url` item lookup during `Survey.publish`; report template upload while the layer is empty.
- **No offline area created:** App 2's layer is not sync-enabled, and ArcGIS Online refuses a sync-enabled view of a non-sync service (tested; the test view was deleted).
- **QuickCapture Survey123 link button** left to the designer: its JSON is not documented.
- **Python 3.14 venv for offline checks, ArcGIS Pro Python for org scripts** (pyxform is not installed into the Pro environment; CI runs it).
- **pnpm store kept inside the project** (`.pnpm-store`, git-ignored).
