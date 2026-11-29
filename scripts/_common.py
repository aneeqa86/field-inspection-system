"""Shared helpers for the org scripts (publish, build, clone, smoke test).

Credentials are never read from files in the repo. Authentication, in order of preference:

  --auth pro     the portal ArcGIS Pro is signed in to (the script never sees a password)
  --auth env     <PREFIX>_PORTAL_URL, <PREFIX>_USERNAME, <PREFIX>_PASSWORD from the environment
  --auth prompt  interactive prompt; the password goes through getpass, is never echoed or stored

Item IDs and URLs flow through content-manifest.json (git-ignored), never source code.
Run the org scripts with the ArcGIS Pro Python (it ships `arcgis` 2.4.x):
  & 'C:\\Program Files\\ArcGIS\\Pro\\bin\\Python\\envs\\arcgispro-py3\\python.exe' scripts\\publish_content.py
Pure helpers in this module import nothing from `arcgis`, so the tests run without it.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
APP3_SCHEMA_PATH = CONFIG / "app3-schema.json"
APP2_SCHEMA_PATH = CONFIG / "app2-schema.json"
MANIFEST_PATH = ROOT / "content-manifest.json"
APP_TAG = "field-inspection-system"
APP2_TAG = "water-network-asset-risk-platform"
FOLDER = "Field Inspection System"
DEMO_NOTICE = "Demo data. Synthetic water network for demonstration; not a real utility."
APP2_TITLES = {
    "editService": "Water Network Assets (editable)",
    "publicView": "Water Network Assets (public view)",
}
APP2_APP_TITLE = "Water Network Asset Risk Platform"
APP2_GROUP_TITLES = {"inspectors": "Water Network Inspectors", "supervisors": "Water Network Supervisors"}
APP2_LAYERS = {"Pipes": 0, "Valves": 1, "Hydrants": 2, "Inspections": 6, "WorkOrders": 7}
GROUPS = {
    "crew": {
        "title": "Field Inspection Crew",
        "snippet": "Field crews: submit inspections, quick reports and follow-ups in the Field Inspection System (demo data).",
    },
}
PLACEHOLDER_RE = re.compile(r"\{\{([A-Z0-9_]+)\}\}")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_app3_schema() -> dict:
    return load_json(APP3_SCHEMA_PATH)


def load_app2_schema() -> dict:
    return load_json(APP2_SCHEMA_PATH)


def app2_table(schema: dict, name: str) -> dict:
    for group in ("layers", "tables"):
        for t in schema.get(group, []):
            if t["name"] == name:
                return t
    raise KeyError(f"App 2 schema has no layer or table {name!r}")


def parse_env_file(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        out[key.strip()] = value
    return out


def load_env() -> dict[str, str]:
    """Merged settings: .env < process env. Empty values are ignored. .env.example is never read for values."""
    merged: dict[str, str] = {}
    p = ROOT / ".env"
    if p.exists():
        merged.update({k: v for k, v in parse_env_file(p.read_text(encoding="utf-8")).items() if v})
    merged.update({k: v for k, v in os.environ.items() if v})
    return merged


def is_item_id(value: str | None) -> bool:
    return bool(value) and len(value) == 32 and all(c in "0123456789abcdefABCDEF" for c in value)


def render_placeholders(text: str, values: dict[str, str], *, strict: bool = True) -> str:
    """Replace {{NAME}} placeholders. With strict=True a missing value raises, so nothing half-rendered is published."""

    def sub(m: re.Match[str]) -> str:
        key = m.group(1)
        if key not in values or values[key] in (None, ""):
            if strict:
                raise KeyError(f"No value for placeholder {{{{{key}}}}}")
            return m.group(0)
        return str(values[key])

    return PLACEHOLDER_RE.sub(sub, text)


def placeholders_in(text: str) -> set[str]:
    return set(PLACEHOLDER_RE.findall(text))


def connect(auth: str = "auto", portal_url: str | None = None, prefix: str = "ARCGIS"):
    """Authenticated arcgis.gis.GIS. `prefix` lets clone_to_org use SRC_ / TGT_ variables."""
    from arcgis.gis import GIS  # lazy so pure helpers stay testable without arcgis

    env = load_env()
    url = portal_url or env.get(f"{prefix}_PORTAL_URL")
    user, password = os.environ.get(f"{prefix}_USERNAME"), os.environ.get(f"{prefix}_PASSWORD")
    if auth == "auto":
        auth = "env" if user and password else "pro"
    if auth == "pro":
        gis = GIS("pro")
    elif auth == "env":
        if not (url and user and password):
            sys.exit(f"--auth env needs {prefix}_PORTAL_URL, {prefix}_USERNAME and {prefix}_PASSWORD in the environment")
        gis = GIS(url, user, password)
    elif auth == "prompt":
        import getpass

        url = url or input("Portal URL (https://<org>.maps.arcgis.com): ").strip()
        user = user or input(f"Username for {url}: ").strip()
        gis = GIS(url, user, getpass.getpass("Password (not stored): "))
    else:
        sys.exit(f"Unknown auth mode {auth!r}")
    me = gis.users.me
    if me is None:
        sys.exit("Not signed in. Sign in to ArcGIS Pro, or use --auth prompt.")
    print(f"Signed in to {gis.url} as {me.username}")
    if url and auth != "pro" and url.rstrip("/").lower() not in gis.url.rstrip("/").lower():
        print(f"warning: requested {url} but connected to {gis.url}")
    return gis


def add_auth_args(ap, default: str = "auto") -> None:
    ap.add_argument("--auth", choices=["auto", "pro", "env", "prompt"], default=default,
                    help="auto = env vars if set, else ArcGIS Pro sign-in")
    ap.add_argument("--portal", help="portal URL (default: ARCGIS_PORTAL_URL)")
    ap.add_argument("--manifest", type=Path, default=MANIFEST_PATH, help="content manifest path (git-ignored)")


def item_ref(item) -> dict[str, str]:
    return {"id": item.id, "title": item.title, "type": item.type, "url": item.url or ""}


def read_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def write_manifest(manifest: dict[str, Any], path: Path = MANIFEST_PATH) -> None:
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {path.name} (git-ignored)")


def require_manifest(path: Path = MANIFEST_PATH, *keys: str) -> dict[str, Any]:
    m = read_manifest(path)
    if not m.get("items"):
        sys.exit(f"{path.name} not found or empty. Run scripts/publish_content.py first.")
    missing = [k for k in keys if k not in m["items"]]
    if missing:
        sys.exit(f"{path.name} is missing {', '.join(missing)}. Run the earlier build step first.")
    return m


def layer_url(manifest: dict, service_key: str, layer_id: int) -> str:
    return f"{manifest['items'][service_key]['url'].rstrip('/')}/{layer_id}"


def placeholder_values(manifest: dict) -> dict[str, str]:
    """Every {{PLACEHOLDER}} the templates may use, derived from the manifest only."""
    items = manifest.get("items", {})
    v: dict[str, str] = {"PORTAL_URL": manifest.get("portalUrl", "").rstrip("/")}
    if "app2PublicView" in items:
        v["APP2_PIPES_PUBLIC_URL"] = layer_url(manifest, "app2PublicView", APP2_LAYERS["Pipes"])
        v["APP2_VALVES_PUBLIC_URL"] = layer_url(manifest, "app2PublicView", APP2_LAYERS["Valves"])
        v["APP2_HYDRANTS_PUBLIC_URL"] = layer_url(manifest, "app2PublicView", APP2_LAYERS["Hydrants"])
    if "app2EditService" in items:
        v["APP2_EDIT_SERVICE_ITEM_ID"] = items["app2EditService"]["id"]
    for key, prefix in (("inspections", "SUBMISSIONS"), ("inspectionsDemoView", "DEMO_SUBMIT"), ("quickReports", "QUICK_REPORTS")):
        if key in items:
            v[f"{prefix}_URL"] = items[key]["url"].rstrip("/")
            v[f"{prefix}_ITEM_ID"] = items[key]["id"]
    for key, name in (("crewSurvey", "CREW_FORM_ITEM_ID"), ("demoSurvey", "DEMO_FORM_ITEM_ID"), ("fieldWebMap", "FIELD_WEBMAP_ITEM_ID"),
                      ("quickCaptureProject", "QUICKCAPTURE_ITEM_ID")):
        if key in items:
            v[name] = items[key]["id"]
    return v
