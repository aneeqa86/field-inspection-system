# Deploy the function (Vercel)

The function project is `functions/`. You create and deploy the Vercel project yourself; nothing in this repository runs the `vercel` CLI or links a project.

## 1. Create the project

| Vercel setting | Value |
|---|---|
| Repository | `aneeqa86/field-inspection-system` |
| Framework Preset | **Other** |
| Root Directory | `functions` (Settings > Build and Deployment > Root Directory) |
| Build Command | leave empty (Vercel compiles `api/*.ts` itself) |
| Output Directory | leave empty |
| Install Command | leave the default (pnpm is detected from the lockfile) |
| Node.js Version | **24.x** (CI tests on 24; `engines.node` is `>=22`) |

`functions/vercel.json` sets `maxDuration: 60` for every function and includes `src/scoring/**` (the shared scoring script) in the bundle.

Endpoints after deployment:

| Endpoint | Purpose |
|---|---|
| `/` | **Field Inspection Status** page (public). |
| `GET /api/status` | Public JSON for the page: safe fields only, latest 20 inspections, cached about 60 seconds. |
| `GET /api/health` | Lists which settings are present (never their values). 200 when complete, 503 otherwise. |
| `GET /api/health?deep=1` with header `Authorization: Bearer <WEBHOOK_URL_TOKEN>` | Also gets an ArcGIS token, reads every configured layer, and adds then deletes one marker row in the **demo sandbox** Inspections table to prove write access. Never writes to App 2. |
| `POST /api/webhook/<WEBHOOK_URL_TOKEN>` | The feature-layer webhook target. |
| `POST /api/sweep` with `Authorization: Bearer <WEBHOOK_URL_TOKEN>` | Processes every unprocessed submission (crew and demo). Called every 5 minutes by `.github/workflows/sweep.yml`. |

## 2. Environment variables (Vercel > Settings > Environment Variables, Production)

Print the layer URLs from your manifest (no secrets in the output):

```powershell
& 'C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe' scripts\publish_content.py --print-env
```

| Variable | Value | Secret |
|---|---|---|
| `WEBHOOK_URL_TOKEN` | from `python scripts/generate_secrets.py` | yes |
| `WEBHOOK_SIGNATURE_KEY` | from `python scripts/generate_secrets.py` | yes |
| `ARCGIS_API_KEY` | API key credential (preferred, see [SECURITY.md](SECURITY.md#arcgis-credentials-for-the-function)) | yes |
| `ARCGIS_CLIENT_ID`, `ARCGIS_CLIENT_SECRET` | only if you use app credentials instead of an API key | secret: yes |
| `SUBMISSIONS_URL`, `DEMO_SUBMISSIONS_URL` | App 3 submission layers (`--print-env`) | no |
| `WORKORDERS_URL`, `INSPECTIONS_URL` | App 2 WorkOrders and Inspections tables (`--print-env`) | no |
| `ASSETS_PIPES_URL`, `ASSETS_VALVES_URL`, `ASSETS_HYDRANTS_URL` | App 2 editable asset layers (`--print-env`) | no |
| `DEMO_WORKORDERS_URL`, `DEMO_INSPECTIONS_URL` | sandbox tables (`--print-env`) | no |
| `DEMO_DAILY_CAP` | `25` (demo submissions processed per UTC day; `0` switches the demo automation off) | no |
| `NOTIFIER` | `log` (default), `teams` or `email` | no |
| `TEAMS_WEBHOOK_URL` | Teams incoming webhook or Workflows webhook URL, when `NOTIFIER=teams` | yes |
| `EMAIL_PROVIDER`, `EMAIL_API_KEY`, `EMAIL_FROM`, `EMAIL_TO` | when `NOTIFIER=email` (`resend` or `sendgrid`) | key: yes |
| `LOG_LEVEL` | `info` | no |
| `APP2_URL` | App 2's public web app (status page link; from `--print-env`, found via App 2's registered Application item) | no |
| `DEMO_FORM_URL` | Survey123 link to the public demo form (status page link; from `--print-env`) | no |
| `STATUS_INCLUDE_PRODUCTION` | `false` (default) shows demo inspections only; `true` also lists crew inspections on the public page, safe fields only | no |

Redeploy after changing variables (Vercel applies them to new deployments only).

## 3. Check it

```powershell
curl.exe -s https://<your-project>.vercel.app/api/health
```

All checks `true` and `ok: true`. Then the deep check (PowerShell, token from your `.env`):

```powershell
curl.exe -s -H "Authorization: Bearer $env:WEBHOOK_URL_TOKEN" "https://<your-project>.vercel.app/api/health?deep=1"
```

`read` must be `true` for every layer and `demoWrite` must be `true`. If `demoWrite` fails with an API key, switch to app credentials (SECURITY.md).

## 4. Register the webhooks

Put `FUNCTION_BASE_URL=https://<your-project>.vercel.app`, `WEBHOOK_URL_TOKEN` and `WEBHOOK_SIGNATURE_KEY` in `.env`, then:

```powershell
& 'C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe' scripts\register_webhooks.py
```

It creates `field-inspection-crew` on `FieldInspections` and `field-inspection-demo` on `FieldInspections_Demo` (`FeaturesCreated,FeaturesUpdated`, signed, active). `--list` shows them with the token masked; `--disable` turns them off.

## 4b. Scheduled sweep (required in practice)

In `grel.maps.arcgis.com` the feature-layer webhooks are registered and active, but ArcGIS Online has made **no delivery attempts** (tested 2026-11-29; change tracking records every edit). The sweep closes the loop instead: GitHub Actions calls `/api/sweep` every 5 minutes.

```powershell
# from the project folder; the token is read from .env and never printed
(Get-Content .env | Where-Object { $_ -like 'WEBHOOK_URL_TOKEN=*' }) -replace '^WEBHOOK_URL_TOKEN=', '' | gh secret set SWEEP_TOKEN --repo aneeqa86/field-inspection-system
gh variable set FUNCTION_BASE_URL --repo aneeqa86/field-inspection-system --body "https://<your-project>.vercel.app"
```

Run it once by hand with `gh workflow run sweep.yml`. GitHub runs schedules best effort (often a few minutes late) and pauses them after 60 days without repository activity: re-enable under Actions if that happens.

## 5. Test end to end

1. Open the **public demo form** in a browser (item page > View survey, or `https://survey123.arcgis.com/share/<demo form id>`). Submit an inspection for a real asset ID (for example one from App 2's map) with observed condition **5**.
2. Within about 5 to 10 minutes (the next sweep), the submission's `processing_status` becomes `WO_CREATED` and a row appears in the sandbox **WorkOrders** table with `workorder_id` `WO-<timestamp>-<suffix>`.
3. In Vercel > Logs, find `work order` with `created: "created"`. Re-deliveries log `ALREADY_DONE`.
4. Crew path: sign in to the crew form (field app or browser) and submit a failed inspection. The work order lands in App 2's WorkOrders table and shows in App 2's Work Orders widget.

**Field app caching:** the Survey123 field app keeps its own copy of a form. After `build_forms.py --publish`, each device must update the survey (the field app shows an update prompt, or open the survey's menu and download it again) before changes apply there. The webhook itself is on the layer, so it does not depend on the form version.

## Costs

Vercel Hobby is enough (a few invocations per inspection). ArcGIS: the function only queries and edits hosted layers, which costs no credits beyond feature storage.
