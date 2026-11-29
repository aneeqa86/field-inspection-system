# Plan

App 3 of the ESRI portfolio: field inspection system for the App 2 water network. Demo data only. Status: [STATUS.md](STATUS.md).

| # | Milestone | Done when | State |
|---|---|---|---|
| 1 | Setup: repo, CI, config approach (manifest + `.env.example`), hard-coded-ID check, App 2 dependency check | CI green, App 2 content confirmed | done |
| 2 | Survey layers, sandbox layers, groups, `publish_content.py` | content-manifest.json written for the org | done |
| 3 | XLSForm templates (crew + public demo), JS scoring, translations (en/ar/ur), `build_forms.py` | forms render, lint and publish | done |
| 4 | Field Maps web map, smart forms (Arcade), offline area plan, `build_fieldmaps.py` | web map built, field guide written | done (offline area waits for App 2 R1) |
| 5 | QuickCapture project template and `build_quickcapture.py` | project item created or designer steps documented | done (one designer step) |
| 6 | `functions/`: webhook, idempotent work orders, notifier, daily cap, health, security docs | unit tests pass, Vercel-ready | done (deploy is yours) |
| 7 | Feature report template (certificate) and `build_reports.py` | template uploaded, syntax checked | done (server check after first record) |
| 8 | `clone_to_org.py`, `smoke_test_org.py`, all docs, `STATUS.md` | smoke test passes against the org | done (51 pass, 0 fail) |
