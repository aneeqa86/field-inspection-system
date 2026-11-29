# Architecture

Demo data. App 3 of the portfolio; App 2 is the [Water Network Asset Risk Platform](https://github.com/aneeqa86/water-network-asset-risk-platform).

```mermaid
flowchart LR
  subgraph Field["Field (phone or browser)"]
    FM["Field Maps<br/>crew web map"]
    S123C["Survey123 crew form<br/>Inbox, JS scoring"]
    S123D["Survey123 public demo form<br/>anonymous, XPath scoring"]
    QC["QuickCapture<br/>one-tap reports"]
  end
  subgraph AGO["ArcGIS Online (one org)"]
    APP2V[("App 2 public view<br/>assets, read-only")]
    APP2E[("App 2 editable layer<br/>WorkOrders, Inspections")]
    SUB[("FieldInspections<br/>submissions + defects")]
    DEMOV[("FieldInspections_Demo_Submit<br/>public, add-only view")]
    DEMO[("FieldInspections_Demo")]
    SBX[("FieldWorkTables_Demo<br/>sandbox WorkOrders, Inspections")]
    QR[("FieldQuickReports")]
    RPT["Feature report<br/>certificate template"]
  end
  FN["Vercel function<br/>/api/webhook/&lt;token&gt;"]
  N["Teams / email / log"]

  FM -- "pop-up link field:asset_id" --> S123C
  QC -- "Full inspection link" --> S123C
  S123C -- "pulldata(@layer), search()" --> APP2V
  S123D -- "pulldata(@layer)" --> APP2V
  S123C --> SUB
  S123D --> DEMOV --> DEMO
  QC --> QR
  GH["GitHub Actions<br/>every 5 min"] -- "/api/sweep (bearer)" --> FN
  SUB -- "signed webhook" --> FN
  DEMO -- "signed webhook" --> FN
  FN -- "extractChanges, re-read, recompute" --> SUB
  FN -- "crew path" --> APP2E
  FN -- "demo path, daily cap" --> SBX
  FN --> N
  ST["Field Inspection Status page<br/>/ and GET /api/status"]
  DEMO -. "safe fields, 60 s cache" .-> ST
  SBX -. "work order status" .-> ST
  ST -- "Open App 2 link" --> A2["App 2 web app"]
  SUB --> RPT
```

## Components

| Part | Where | What it does |
|---|---|---|
| Content | `config/app3-schema.json`, `scripts/publish_content.py`, `scripts/esri_defs.py` | Four hosted services, one public add-only view, crew group. Survey123 conventions (`objectid`, `globalid`, `parentglobalid`). Change tracking on the submission services (webhooks), sync on the crew services (offline), editor tracking everywhere. |
| App 2 contract | `config/app2-schema.json` (verbatim copy of App 2's schema 1.1.0), `tests_py/test_contract.py`, `scripts/sync_app2_contract.py` | Every App 2 field App 3 reads or writes is tested against the contract and, in the smoke test, against the live layers. |
| Forms | `surveys/form_source.py` -> `surveys/inspection/` and `surveys/inspection-demo/` (Connect-compatible folders), `scripts/build_forms.py` | One source, two variants. Templates hold `{{PLACEHOLDERS}}`; rendering fills them from the manifest. Survey123-aware lint plus pyxform conversion in CI. |
| Scoring | `surveys/inspection/scripts/condition_score.js` | Used by the crew form (`pulldata("@javascript")`), unit-tested in Node from the same file, copied byte for byte into the function. The demo form uses the same rules in XPath (custom JS is not supported in public surveys); `tests/xpath-parity.test.ts` evaluates the real XPath strings against the JS for 275 input combinations. |
| Field Maps | `fieldmaps/arcade/*.arcade`, `scripts/fieldmaps_defs.py`, `scripts/build_fieldmaps.py` | Web map JSON: App 2 assets read-only with an overdue / high-risk renderer, App 3 layers with smart forms (Arcade visibility, required, editable and calculated values), Survey123 launch links, zone bookmarks, offline settings. Arcade is executed in tests with Esri's own engine (`@arcgis/core`). |
| QuickCapture | `quickcapture/project.template.json`, `scripts/build_quickcapture.py` | `QuickCapture Project` item with a `qc.project.json` resource (layout verified in Esri's clone code). |
| Function | `functions/` | `POST /api/webhook/<token>` and `GET /api/health`. No runtime dependencies. |
| Status page | `functions/index.html`, `functions/web/status.js`, `functions/web/i18n.js`, `functions/src/status.ts`, `functions/api/status.ts` | Public page at the function's root: summary tiles, latest 20 inspections with their work orders, App 2 link; English and Arabic; auto-refresh 60 s. Calcite 5.2.1 from Esri's CDN, no framework, no build step (page JS type-checked with `checkJs`). `GET /api/status` queries an allow-list of fields and rebuilds each row from validated values (no names, notes, photos, locations or GlobalIDs), caps at 20 rows and 24 KB, and caches 60 s in memory plus `s-maxage=60` at Vercel's edge. Demo layers always; crew layers only with `STATUS_INCLUDE_PRODUCTION=true`. |
| Reports | `scripts/make_report_template.py` -> `reports/inspection-certificate.docx`, `scripts/build_reports.py` | Bilingual certificate; generation capped and credit-gated. |
| Portability | `scripts/clone_to_org.py`, `scripts/smoke_test_org.py`, `scripts/check-hardcoded-ids.mjs` | Rebuild any org from templates; verify it; fail CI on committed org values. |

## Key decisions

- **Scheduled sweep as the delivery path that works today.** In this org ArcGIS Online recorded the edits but never attempted webhook deliveries (0 attempts). A GitHub Actions job calls `/api/sweep` every 5 minutes; it processes unprocessed submissions with the webhook's own logic, so the two paths cannot disagree and either one alone closes the loop.

- **Feature-layer webhook, not a Survey123 webhook.** It is signed (HMAC-SHA256, `x-esriHook-Signature`), fires for every client (Survey123 field and web apps, Field Maps edits, scripts), and carries a pointer to the changes rather than the record, which suits "never trust the payload". Survey123 webhook payload and secret support could not be verified in the current docs. Trade-off: delivery is not instant (the delay is not documented; measure it after deployment) and the function needs read access to the layer, which it has anyway.
- **App 3 owns its layers.** Submissions and defects live in App 3's services, so App 2's schema stays decoupled. The function writes a summary (`source = SURVEY`) to App 2's Inspections table for every processed submission and a work order for failed or high-severity ones.
- **Demo sandbox.** The public form writes to an add-only view of a private layer; the function routes by service, never by a field; sandbox copies of App 2's tables take the demo work orders. Daily cap on server-set dates, purge script, kill switch.
- **Idempotency without a database.** Deterministic IDs derived from the inspection ID, look-before-write, post-insert duplicate clean-up, and a final-state write-back on the submission.
- **Score recomputed server-side** with the form's own JS file, so the REST endpoint cannot be used to fake a pass or a fail.
- **Templates plus manifest.** No org-specific value in committed files; CI scans even the XML inside `.xlsx` and `.docx`.
- **ArcGIS API for Python 2.4.2 quirks handled in code:** `Survey.publish` resolves `submission_url` by its last path segment (patched during publish only); `upload_report_template` refuses to upload while the layer is empty (same item properties and relationship applied directly); Survey123's schema check needs lowercase `objectid`/`globalid` on repeat layers.

## Data flow, one failed inspection

1. Crew opens an asset in Field Maps, taps **Inspect in Survey123**: `arcgis-survey123://?itemID=<crew form>&field:asset_id=VALV-000123&callback=https://fieldmaps.arcgis.app`.
2. The form looks the asset up in App 2's public view, the crew records defects, the JS scores 4 (FAIL, P2), the record goes to `FieldInspections` with its defects.
3. ArcGIS Online calls the function with a signed payload. The function checks token and signature, calls `extractChanges` on the configured service, re-reads the submission and defects, recomputes the score, finds the valve's GlobalID in App 2, writes the Inspections summary and the work order `WO-<timestamp>-<suffix>` (once), marks the submission `WO_CREATED`, and notifies the supervisor.
4. The work order appears in App 2's Work Orders widget; the follow-up appears in the crew's Survey123 Inbox; a passed re-inspection can produce a PDF certificate on request.
