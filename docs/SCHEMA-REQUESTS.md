# Requests to App 2

App 3 never changes App 2's repository or its hosted content. Anything App 3 needs from App 2 is listed here for the App 2 owner to decide on.

| # | Request | Why | Change in App 2 | Status |
|---|---|---|---|---|
| R1 | **Enable Sync** on the editable hosted feature layer `WaterNetworkAssets` (capability `Sync`, no schema change) | Field Maps offline map areas need every feature layer in the map to be sync-enabled. A sync-enabled view owned by App 3 is not possible: ArcGIS Online refused it with *"Sync can be enabled in view services ... Need to enable sync on service WaterNetworkAssets"* (tested 2026-11-29). | Add `Sync` to the service capabilities in `scripts/publish_content.py` (`create_service` and the `update_definition` call), then re-run it. The public view stays query-only. | Open |
| R2 | *(optional)* An index on `WorkOrders.inspection_id` | The webhook function looks up existing work orders by `inspection_id` to stay idempotent. With about 600 rows this is fast without an index; it matters only at scale. | Add `inspection_id` to the indexed fields in `scripts/esri_json.py`. | Open, low priority |

## Not requested (decided inside App 3)

- **Sandbox tables for the demo path.** App 2 has no sandbox copies of `WorkOrders` and `Inspections`. App 3 owns `FieldWorkTables_Demo` with App 2's exact field list (built from `config/app2-schema.json`), so anonymous demo submissions never touch App 2's production tables.
- **`Inspections.source`.** App 2's `Source` domain already has `SURVEY`. The function writes `SURVEY` for every inspection summary.
- **Defect codes.** The form uses App 2's documented `Defect` codes unchanged, so `Inspections.defects` stays comparable across both apps.

## After App 2 changes its schema

1. `python scripts/sync_app2_contract.py` copies the new `schema.json` into `config/app2-schema.json`.
2. Update `app2SchemaVersion` in `config/app3-schema.json`.
3. Run `python -m pytest tests_py` (the contract tests list every App 2 field App 3 reads or writes).
