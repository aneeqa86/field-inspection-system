# Plan

App 3 of the ESRI portfolio: field inspection system for the App 2 water network. Demo data only.

| # | Milestone | Done when |
|---|---|---|
| 1 | Setup: repo, CI, config approach (manifest + `.env.example`), hard-coded-ID check, App 2 dependency check | CI green, App 2 content confirmed |
| 2 | Survey layers, sandbox layers, groups, `publish_content.py` | content-manifest.json written for the org |
| 3 | XLSForm templates (crew + public demo), JS scoring, translations (en/ar/ur), `build_forms.py` | forms render, lint and publish |
| 4 | Field Maps web map, smart forms (Arcade), offline area plan, `build_fieldmaps.py` | web map built, field guide written |
| 5 | QuickCapture project template and `build_quickcapture.py` | project item created or designer steps documented |
| 6 | `functions/`: webhook, idempotent work orders, notifier, daily cap, health, security docs | unit tests pass, Vercel-ready |
| 7 | Feature report template (certificate) and `build_reports.py` | template uploaded, syntax checked |
| 8 | `clone_to_org.py`, `smoke_test_org.py`, all docs, `STATUS.md` | smoke test passes against the org |
