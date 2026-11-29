# Move to another ArcGIS Online org

About an hour, no code changes. Every item is built by an idempotent script from committed templates; org-specific IDs and URLs live only in a git-ignored manifest per org (`content-manifest.<org>.json`). CI fails if any org hostname, service URL or item ID is committed outside docs and `.env.example`.

Use the **ArcGIS Pro Python** for every command (it ships `arcgis` 2.4.x):

```powershell
$py = 'C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe'
```

## Checklist

1. **App 2 first.** Move the Water Network Asset Risk Platform with its own `clone_to_org.py` and confirm its smoke test passes in the target org. App 3 finds App 2's items by tag and title (or set `APP2_*` in `.env`).
2. **Sign in to the target org.** Either sign ArcGIS Pro in to the target org and use `--auth pro`, or set `ARCGIS_PORTAL_URL`, `ARCGIS_USERNAME`, `ARCGIS_PASSWORD` in the shell (not in a file) and use `--auth env`.
3. **Build everything** (publish content, forms, Field Maps map, QuickCapture project, report template, smoke test):

   ```powershell
   & $py scripts\clone_to_org.py --auth env --portal https://<target-org>.maps.arcgis.com
   ```

   It runs `publish_content.py`, `build_forms.py --publish`, `build_fieldmaps.py`, `build_quickcapture.py`, `build_reports.py --upload` and `smoke_test_org.py`, all with `--manifest content-manifest.<target-org>.json`. Every step is safe to re-run. Add `--dry-run` to see the commands first.
4. **New secrets:** `python scripts\generate_secrets.py`.
5. **Function for the new org.** Create a Vercel project (or a new environment) as in [DEPLOY.md](DEPLOY.md). Set the env vars from

   ```powershell
   & $py scripts\publish_content.py --manifest content-manifest.<target-org>.json --print-env
   ```

   plus the two secrets and the target org's API key or app credentials ([SECURITY.md](SECURITY.md#arcgis-credentials-for-the-function)). Redeploy.
6. **Re-register the webhooks** with the new function URL (put `FUNCTION_BASE_URL`, `WEBHOOK_URL_TOKEN`, `WEBHOOK_SIGNATURE_KEY` in `.env` first):

   ```powershell
   & $py scripts\register_webhooks.py --auth env --portal https://<target-org>.maps.arcgis.com --manifest content-manifest.<target-org>.json
   ```

7. **QuickCapture designer step** (two minutes, once): add the "Full inspection" link button ([FIELD-GUIDE.md](FIELD-GUIDE.md#quickcapture-designer-step)).
8. **Smoke test:**

   ```powershell
   & $py scripts\smoke_test_org.py --auth env --portal https://<target-org>.maps.arcgis.com --manifest content-manifest.<target-org>.json
   ```

   0 failures. Warnings are allowed only for steps you have deliberately not done (offline areas, for example).
9. **People:** invite field users to the target org's *Field Inspection Crew* group (and App 2's groups).

## What `clone_items` does and does not do

`clone_to_org.py --strategy clone` tries `ContentManager.clone_items` (ArcGIS API for Python 2.4.2) for the two forms, the web map and the QuickCapture project, following their dependencies. Esri's clone code handles Survey123 forms and QuickCapture projects (it rewrites `qc.project.json` data sources). It has **not been tested** here: only one org was available. Even when it works it leaves gaps that the rebuild strategy fixes, so run the checklist above afterwards in any case:

| Not handled by clone_items | Fixed by |
|---|---|
| Feature-layer webhooks (they belong to the service, and must point at the new function) | `register_webhooks.py` |
| Demo view's add-only capabilities and public sharing, crew group sharing | `publish_content.py` |
| Survey123 `submission_url` (we publish to our own layers) and the API 2.4.2 item lookup | `build_forms.py --publish` |
| Web map pop-up links that embed the crew form ID | `build_fieldmaps.py` |
| Survey records (demo data stays behind) | not moved, by design |

## What is not moved

Submissions, defects, quick reports and sandbox rows (demo data), Vercel environment variables, the API key (create a new one in the target org), and offline map areas (create them again if you need them: `build_fieldmaps.py --offline-area <zone>`).
