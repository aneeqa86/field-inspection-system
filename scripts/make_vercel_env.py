"""Write .env.vercel (git-ignored): every environment variable the function needs, ready for Vercel's
"Import .env" (Settings > Environment Variables > Import). Layer URLs come from content-manifest.json, secrets from .env.

    python scripts/make_vercel_env.py

Values are never printed. Delete .env.vercel after importing it.
"""
from __future__ import annotations

import sys

import _common as c
from publish_content import function_env

OUT = c.ROOT / ".env.vercel"
SECRETS = ("WEBHOOK_URL_TOKEN", "WEBHOOK_SIGNATURE_KEY")
CREDENTIALS = ("ARCGIS_API_KEY", "ARCGIS_CLIENT_ID", "ARCGIS_CLIENT_SECRET")
DEFAULTS = {"DEMO_DAILY_CAP": "25", "NOTIFIER": "log", "LOG_LEVEL": "info"}
OPTIONAL = ("TEAMS_WEBHOOK_URL", "EMAIL_PROVIDER", "EMAIL_API_KEY", "EMAIL_FROM", "EMAIL_TO", "ARCGIS_TOKEN_URL")


def build(manifest: dict, env: dict) -> list[str]:
    missing = [k for k in SECRETS if len(env.get(k, "")) < 32]
    if missing:
        raise SystemExit(f"{', '.join(missing)} missing or short in .env (python scripts/generate_secrets.py)")
    creds = [k for k in CREDENTIALS if env.get(k)]
    if not ("ARCGIS_API_KEY" in creds or {"ARCGIS_CLIENT_ID", "ARCGIS_CLIENT_SECRET"} <= set(creds)):
        raise SystemExit("No ArcGIS credentials in .env (ARCGIS_API_KEY, or ARCGIS_CLIENT_ID and ARCGIS_CLIENT_SECRET)")
    lines = ["# Field Inspection System function env (Vercel import). Contains secrets: do not commit, delete after import."]
    lines += [f"{k}={env[k]}" for k in SECRETS + tuple(creds)]
    lines += function_env(manifest)
    lines += [f"{k}={env.get(k, v)}" for k, v in DEFAULTS.items()]
    lines += [f"{k}={env[k]}" for k in OPTIONAL if env.get(k)]
    return lines


def main() -> int:
    manifest = c.require_manifest(c.MANIFEST_PATH, "inspections", "inspectionsDemo", "workTablesDemo", "app2EditService")
    lines = build(manifest, c.load_env())
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {OUT.name} with {len(lines) - 1} variables (values not shown).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
