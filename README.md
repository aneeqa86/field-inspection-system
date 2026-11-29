# Field Inspection System

Field data collection for a water utility on the Esri field stack. Crews find overdue and high-risk assets in **Field Maps**, inspect them with a **Survey123** form, flag quick problems with **QuickCapture**, and a signed **webhook** turns failed inspections into work orders in the [Water Network Asset Risk Platform](https://github.com/aneeqa86/water-network-asset-risk-platform) (App 2). Passed inspections can produce a bilingual PDF **certificate**.

> **Demo data.** The network is synthetic (generated for App 2 along OpenStreetMap roads in Al Malqa, Riyadh). Nothing here describes a real utility.

## The problem

Inspection results often stay in the form that collected them. A supervisor learns about a leaking valve when someone remembers to tell them, and the asset register never hears about it. This project closes that loop: the field record, the work order and the asset platform stay in step, without anyone re-typing anything.

**Users:** field crews (inspect, report, follow up), supervisors (receive and assign work orders in App 2), and the public (a sandboxed demo form anyone can try).

## How it works

```mermaid
flowchart LR
  A["Field Maps<br/>overdue / high-risk assets"] -- "Inspect in Survey123<br/>(asset ID pre-filled)" --> B["Survey123 form<br/>lookups, cascades, scoring"]
  Q["QuickCapture<br/>one-tap reports"] -- "Full inspection" --> B
  B --> L[("Inspection submissions<br/>+ related defects")]
  L -- "signed feature-layer webhook" --> F["Vercel function<br/>verify, re-read, recompute"]
  F -- "work order + summary<br/>(idempotent)" --> W[("App 2<br/>WorkOrders, Inspections")]
  F --> N["Teams / email"]
  L -- "on request, passed only" --> R["PDF certificate<br/>(feature report)"]
  L -. "safe fields, cached 60 s" .-> S["Field Inspection Status<br/>public page"]
  W -. "work order status" .-> S
  S -- "Open App 2" --> A2["App 2 asset risk platform"]
```

1. **Find:** the Field Maps map colours App 2's assets by inspection status (overdue, high risk, both) with Arcade.
2. **Inspect:** the pop-up opens the Survey123 form pre-filled with the asset ID. The form pulls the asset's details from App 2's layer, cascades asset type > component > defect > severity, records each defect (photo, location) in a related layer, computes age, days since last inspection and an overdue flag, and scores the condition with a JavaScript function. English, Arabic and Urdu.
3. **Close the loop:** the submission fires a signed webhook, and a 5-minute scheduled sweep catches anything a webhook misses (in this org ArcGIS Online has not delivered webhooks yet, so the sweep does the work). The function trusts nothing in the payload: it re-reads the record with its own credentials, recomputes the score with the same JavaScript, and writes a work order and an inspection summary to App 2, exactly once.
4. **Follow up:** open follow-ups appear in the crew's Survey123 Inbox. Passed inspections can generate a certificate (capped, because reports cost credits).

5. **Show it:** the public **Field Inspection Status** page (the function's root URL) lists the latest 20 inspections, the work order each one raised, and today's totals, in English or Arabic, refreshing every minute. It reads safe fields only (no names, photos or locations) through `GET /api/status`.

Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Key decisions

- **Feature-layer webhook over a Survey123 webhook:** signed (HMAC-SHA256), fires for every editing client, and carries a pointer rather than the data. The function also checks a long random URL token.
- **Public demo without risk:** anonymous visitors submit to an add-only view of a private layer; their work orders go to sandbox copies of App 2's tables, with a daily cap, a purge script and a kill switch. Routing depends on which service fired, never on a field the visitor controls.
- **One scoring file, three users:** the crew form, the Node tests and the function all run `condition_score.js`. The public form cannot run custom JavaScript (an Esri restriction), so it uses the same rules in XPath, and a test proves both agree on 275 input combinations.
- **Portable by construction:** forms, maps and projects are templates filled from a per-org manifest. CI fails if an org hostname, service URL or item ID is committed, even inside `.xlsx` and `.docx` files.
- **App 3 owns its layers:** App 2's schema is a versioned contract (`config/app2-schema.json`), tested offline and against the live layers.

## Cost notes (ArcGIS Online credits)

| Item | Cost | Control |
|---|---|---|
| Hosted layers | feature storage only (a few KB empty) | photos optional, resized to 1024 px |
| Feature reports | 0.5 credits per record | passed + requested only, 1 per run, 5 per day, `estimate()` first, explicit flag |
| Offline map areas | storage of the packages | not created by default; needs your approval |
| Function, webhooks, forms, QuickCapture | none | |

## Run it

Requirements: Node 22+ with pnpm 11, Python 3.11+, and the ArcGIS Pro Python (ships `arcgis` 2.4.x) for the org scripts.

```powershell
pnpm install
pnpm verify
python -m venv .venv; .venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests_py
.venv\Scripts\python scripts\build_forms.py --check
```

Build an org from scratch (ArcGIS Pro signed in to the org):

```powershell
$py = 'C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe'
& $py scripts\publish_content.py
& $py scripts\build_forms.py --publish
& $py scripts\build_fieldmaps.py
& $py scripts\build_quickcapture.py
& $py scripts\build_reports.py --upload
& $py scripts\smoke_test_org.py
```

## Deploy

The function and the status page deploy to Vercel from `functions/` (Root Directory `functions`, preset Other). Status page settings: `APP2_URL`, `DEMO_FORM_URL` (both printed by `publish_content.py --print-env`) and `STATUS_INCLUDE_PRODUCTION`. Settings, env vars, webhook registration and an end-to-end test: [docs/DEPLOY.md](docs/DEPLOY.md). Security model: [docs/SECURITY.md](docs/SECURITY.md).

## Move to another org

About an hour, no code changes: [docs/MOVE-TO-ANOTHER-ORG.md](docs/MOVE-TO-ANOTHER-ORG.md) (`scripts/clone_to_org.py` runs the whole rebuild).

## How it connects to App 2

- Reads App 2's assets (public view) for form lookups and Field Maps, and its editable layer for asset GlobalIDs.
- Writes work orders and inspection summaries (`source = SURVEY`) to App 2's WorkOrders and Inspections tables, using App 2's relationship keys (`pipe_guid`, `valve_guid`, `hydrant_guid`, `asset_guid`).
- App 2's Work Orders widget can open this form: set App 2's `SURVEY123_FORM_ITEM_ID` to the crew form's item ID (the form accepts App 2's `field:asset_id` deep link).
- Changes App 3 needs from App 2 are requests, never edits: [docs/SCHEMA-REQUESTS.md](docs/SCHEMA-REQUESTS.md).

## More

[Field guide](docs/FIELD-GUIDE.md) · [Languages](docs/I18N.md) · [Data sources](DATA-SOURCES.md) · [Status](STATUS.md) · [Plan](PLAN.md) · MIT [licence](LICENSE)

## Media

To be added.
