# Security

Demo data only. The design still follows what a real utility would need: the public can try the form, but nothing a visitor sends can reach production data, and the automation trusts nothing it receives.

## Data boundaries

| Content | Shared with | Anonymous visitor can |
|---|---|---|
| `FieldInspections` (crew submissions + defects) | Field Inspection Crew, Water Network Inspectors, Water Network Supervisors | nothing (403 / token required) |
| `FieldInspections_Demo` (demo source layer) | nobody (private) | nothing |
| `FieldInspections_Demo_Submit` (view) | everyone | **add** records only; cannot query, update or delete (capabilities `Create`; tested: anonymous query returns "This operation is not supported") |
| `FieldWorkTables_Demo` (sandbox WorkOrders, Inspections) | nobody (private) | nothing |
| App 2 editable layer (production WorkOrders, Inspections) | App 2's two groups | nothing |
| Demo form | everyone | open and submit |
| Crew form, Field Maps map, QuickCapture project | the three crew groups | nothing |

Only the function writes to the sandbox tables and to App 2. Which tables it writes to is decided by **which service raised the webhook**, never by a field in the record (`is_demo` is user-supplied and ignored for routing).

## Webhook authentication

Feature-layer webhooks in ArcGIS Online support a secret: created with a `signatureKey`, every delivery carries `x-esriHook-Signature`, the HMAC-SHA256 hex digest of the body (developers.arcgis.com, *Create Webhook (Feature Service)*; also the `signature_key` parameter of `webhook_manager.create` in the ArcGIS API for Python 2.4.2). The function checks two things, both in constant time:

1. **URL token.** The hook URL is `/api/webhook/<WEBHOOK_URL_TOKEN>` (64 random characters). A wrong token gets 404 before any other work.
2. **Signature.** `x-esriHook-Signature` must match the HMAC of the raw body with `WEBHOOK_SIGNATURE_KEY`. Wrong or missing: 401.

Survey123's own webhooks were not used: their payload and secret support could not be verified in the current documentation, and they only fire for Survey123 clients. The URL token remains as defence in depth and would be the only control if you switch to a Survey123 webhook.

## Scheduled sweep

`POST /api/sweep` needs `Authorization: Bearer <WEBHOOK_URL_TOKEN>` (constant-time check; wrong token gets 404 before any ArcGIS call). It runs exactly the same validation, re-scoring and idempotent writes as the webhook. GitHub Actions holds the token as the repository secret `SWEEP_TOKEN`; the workflow prints only the outcome summary. Rotating the token means updating Vercel, `.env` and that secret.

## The payload is only a trigger

- The payload's `changesUrl` is **never called** (it would receive our ArcGIS token and could point anywhere). The function takes the service name and the server generations from it, then calls `extractChanges` on the **configured** service URL. A sweep of unprocessed records covers missed deliveries.
- Each record is re-read with server-side credentials, validated (asset ID pattern, asset type matches the ID, inspection ID pattern, condition 1 to 5, App 2 defect codes only), and its score is **recomputed** with the same `condition_score.js` the form uses. A record posted straight to the REST endpoint with `condition_score = 1` but observed condition 5 still raises a P1 work order (tested).
- The asset's GlobalID comes from App 2's layer, not from the submission.
- Body size limit 64 KB; at most 50 events and 25 records per call; SQL values are validated and quoted.

## Idempotency and retries

- Deterministic IDs: work order `WO-<inspection timestamp>-<suffix>` for inspection `INS-<timestamp>-<suffix>`.
- Look before write on `inspection_id`; after inserting, the function re-queries and deletes duplicates a concurrent delivery may have created (tested).
- The outcome is written back to the submission (`processing_status`, `app2_workorder_id`, `processed_on`). Final states are never processed again, so the function's own write-back (which fires the webhook again) is a no-op.
- ArcGIS calls retry transient errors (HTTP 408/429/5xx, ArcGIS 5xx codes, expired app token) with exponential back-off; 4xx errors are not retried. If ArcGIS stays down the function returns 503 so the delivery can be retried; everything already done is idempotent.

## Demo abuse controls

- **Daily cap:** `DEMO_DAILY_CAP` (default 25) demo submissions processed per UTC day, counted on the sandbox table's server-set `CreationDate`, so it cannot be dodged by back-dating. Over the cap, submissions are marked `CAPPED` and get no work order.
- **Purge:** `python scripts/purge_sandbox.py` deletes all sandbox records (demo submissions, defects, sandbox work orders and inspections). `--older-than-days N` keeps recent ones.
- **Kill switch:** in ArcGIS Online, set the **demo form** and the **`FieldInspections_Demo_Submit` view** to private (Share > Owner). The public form stops accepting submissions at once. To stop only the automation, set `DEMO_DAILY_CAP=0` in Vercel, or run `scripts/register_webhooks.py --disable`.
- Photos are optional and resized to 1024 px in the form; the public form shows "Do not enter personal information".

## ArcGIS credentials for the function

Least privilege first. Never a user password, never in the repository (only in Vercel's encrypted environment variables).

Tested in `grel.maps.arcgis.com` on 2026-11-29: creating an API key of the older app type is refused (*"Registering as an API Key is not supported for this item"*), so this org uses option 2. The item-scoped app credentials pass the deep health check (read every layer, write the sandbox).

1. **API key credential (preferred).** ArcGIS Online > Content > New item > Developer credentials > API key credentials. Privileges: none beyond item access. Item access: add `FieldInspections`, `FieldInspections_Demo`, `FieldWorkTables_Demo` and App 2's `Water Network Assets (editable)` (four items; the limit is 100 items you own). Set an expiration and note it. Put the key in `ARCGIS_API_KEY`.
2. **App credentials (fallback).** Developer credentials > OAuth 2.0 credentials, with the same item access. Put the client ID and secret in `ARCGIS_CLIENT_ID` and `ARCGIS_CLIENT_SECRET`. The function exchanges them at `https://www.arcgis.com/sharing/rest/oauth2/token` (`grant_type=client_credentials`) and caches the token in memory.

**Editor tracking and app tokens (found 2026-11-29):** an app token has no user identity, so on layers with editor tracking ArcGIS Online applies the *anonymous* rules: with `allowAnonymousToQuery: false` the token can count records created by others but gets no features back. So the three services the function reads and writes (`FieldInspections`, `FieldInspections_Demo`, `FieldWorkTables_Demo`, flag `appTokenAccess` in `config/app3-schema.json`) allow anonymous **query and update at row level** (never delete). This is safe only because **sharing is the gate**: none of the three is shared with everyone or the org, so an anonymous visitor is refused before row rules apply (smoke test: "Token Required"), and the public demo view has only the `Create` capability. `smoke_test_org.py` **fails** if any of the three is ever shared with everyone or the org. Applied 2026-11-29 with the owner's approval; the alternative was switching editor tracking off and losing the created-by / edited-by audit trail.

**Not verified:** Esri's documentation lists data-service item access for API keys as *"Supported, but not recommended"* and does not say explicitly that edits (`applyEdits`) are allowed with an API key or with app credentials. The deep health check (`/api/health?deep=1`) proves it by writing to the sandbox; run it after setting the credential. Creating developer credentials needs a Creator-level user type with the "Generate API keys" privilege; check that your account type has it.

## Secrets handling

- Secrets live only in Vercel environment variables and your local `.env` (git-ignored). `.env.example` has names only.
- The org scripts sign in with ArcGIS Pro (`--auth pro`, they never see a password), environment variables, or a `getpass` prompt. Nothing is written to disk.
- Logs are JSON lines with secrets redacted by key name and in URLs (tested). The webhook URL is never printed in full by `register_webhooks.py`.
- CI fails on hard-coded org hostnames, hosted service URLs or 32-character IDs anywhere outside `.env.example` and docs, including inside `.xlsx` and `.docx` templates.

## Rotating secrets

1. `python scripts/generate_secrets.py`, update Vercel and `.env`, redeploy.
2. `python scripts/register_webhooks.py` (updates the hook URL and signing key in place).
