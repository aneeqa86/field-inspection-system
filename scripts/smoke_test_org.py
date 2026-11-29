"""Smoke test any org that runs the Field Inspection System, from its content-manifest.json. Read-only except where noted.

    python scripts/smoke_test_org.py                          # org checks; function checks if FUNCTION_BASE_URL is set
    python scripts/smoke_test_org.py --manifest content-manifest.neworg.json --auth prompt

Checks: every manifest item resolves; sharing (crew vs public vs private); anonymous access (crew layer refused, demo
view add-only); App 2 contract fields exist on the live layers; change tracking and sync; each form submits to the right
layer and the crew Inbox query is set; the web map layers and Survey123 links use this org's IDs; the QuickCapture project
points at the quick reports layer; the report template is linked; webhooks are registered and active; the function's
health endpoint answers (and its deep check, which writes and deletes one marker row in the DEMO sandbox, when
WEBHOOK_URL_TOKEN is set). Exit code 1 if any check FAILs; WARN does not fail (for steps not done yet).
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import urllib.error
import urllib.request
import zipfile

import _common as c

PASS, WARN, FAIL = "PASS", "WARN", "FAIL"


class Report:
    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str]] = []

    def add(self, status: str, name: str, detail: str = "") -> None:
        self.rows.append((status, name, detail))
        print(f"  [{status}] {name}{(': ' + detail) if detail else ''}")

    def check(self, ok: bool, name: str, detail: str = "", warn: bool = False) -> bool:
        self.add(PASS if ok else (WARN if warn else FAIL), name, detail)
        return ok

    def counts(self) -> dict[str, int]:
        return {s: sum(1 for r in self.rows if r[0] == s) for s in (PASS, WARN, FAIL)}


def anon_get(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=30) as r:  # noqa: S310 (URLs from the manifest)
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"error": {"code": e.code}}


def refused(resp: dict) -> bool:
    code = (resp.get("error") or {}).get("code")
    return code in (400, 403, 498, 499) or "not supported" in json.dumps(resp).lower()


def health(base: str, token: str | None = None, deep: bool = False) -> tuple[int, dict]:
    url = f"{base.rstrip('/')}/api/health" + ("?deep=1" if deep else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if token else {})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {}
    except Exception as e:  # DNS, TLS, timeout
        return 0, {"error": str(e)}


def form_package(item) -> dict:
    """Reads the published form zip: submission URL (from the .xml) and queryInfo (from the .info)."""
    raw = item.get_data(try_json=False)
    data = raw if isinstance(raw, (bytes, bytearray)) else open(raw, "rb").read()  # noqa: SIM115
    z = zipfile.ZipFile(io.BytesIO(data))
    out: dict = {}
    for n in z.namelist():
        if n.endswith(".info"):
            out["queryInfo"] = json.loads(z.read(n)).get("queryInfo", {})
        elif n.endswith(".xml") and "/" not in n.strip("/").split("/")[-1][:0]:
            m = re.search(r'<submission[^>]*action="([^"]+)"', z.read(n).decode("utf-8", "replace"))
            if m:
                out["submission"] = m.group(1)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_auth_args(ap)
    ap.add_argument("--skip-function", action="store_true")
    args = ap.parse_args()
    m = c.require_manifest(args.manifest)
    gis = c.connect(args.auth, args.portal)
    from arcgis.features import FeatureLayerCollection

    rep = Report()
    items = m["items"]
    app3 = c.load_app3_schema()

    print("Items")
    resolved = {}
    for key, ref in sorted(items.items()):
        it = gis.content.get(ref["id"])
        resolved[key] = it
        rep.check(it is not None, f"item {key}", ref.get("title", ""))
    for key, g in m.get("groups", {}).items():
        rep.check(gis.groups.get(g["id"]) is not None, f"group {key}", g.get("title", ""))

    print("Sharing")
    crew_groups = {m["groups"][k]["id"] for k in ("crew", "app2Inspectors", "app2Supervisors") if k in m.get("groups", {})}
    expectations = {"inspections": "crew", "quickReports": "crew", "crewSurvey": "crew", "fieldWebMap": "crew", "quickCaptureProject": "crew",
                    "inspectionsDemo": "private", "workTablesDemo": "private", "inspectionsDemoView": "everyone", "demoSurvey": "everyone"}
    for key, want in expectations.items():
        it = resolved.get(key)
        if it is None:
            rep.check(False, f"sharing {key}", "item missing", warn=key in ("quickCaptureProject", "fieldWebMap"))
            continue
        level = str(it.sharing.sharing_level).split(".")[-1]
        groups = {g.id for g in it.sharing.groups.list()}
        if want == "everyone":
            rep.check(level == "EVERYONE", f"sharing {key}", level)
        elif want == "private":
            rep.check(level == "PRIVATE" and not groups, f"sharing {key}", f"{level}, {len(groups)} groups")
        else:
            rep.check(level == "PRIVATE" and crew_groups <= groups, f"sharing {key}", f"{level}, crew groups {'ok' if crew_groups <= groups else 'missing'}")

    print("App-token row access (must stay private)")
    import esri_defs as ed

    for key, svc in app3["services"].items():
        it = resolved.get(key)
        if it is None:
            continue
        want = ed.editor_tracking(svc)["editorTrackingInfo"]
        have = dict(FeatureLayerCollection.fromitem(it).properties.get("editorTrackingInfo") or {})
        rep.check(all(have.get(k) == v for k, v in want.items()), f"{key} editor tracking as configured",
                  f"anonymous row query={have.get('allowAnonymousToQuery')}")
        if svc.get("appTokenAccess"):
            level = str(it.sharing.sharing_level).split(".")[-1]
            # Guard: these services allow row access to tokens without a user identity, so sharing is the only gate.
            rep.check(level == "PRIVATE", f"{key} not shared with everyone or the org", level)

    print("Anonymous access")
    rep.check(refused(anon_get(c.layer_url(m, "inspections", 0) + "?f=json")), "crew layer refuses anonymous")
    rep.check(refused(anon_get(c.layer_url(m, "workTablesDemo", 0) + "?f=json")), "sandbox tables refuse anonymous")
    view = anon_get(c.layer_url(m, "inspectionsDemoView", 0) + "?f=json")
    rep.check(set((view.get("capabilities") or "").split(",")) <= {"Create", "Editing"} and "Create" in (view.get("capabilities") or ""),
              "demo view is add-only for anonymous users", view.get("capabilities", str(view.get("error"))))
    rep.check(refused(anon_get(c.layer_url(m, "inspectionsDemoView", 0) + "/query?where=1%3D1&f=json")), "demo view cannot be queried anonymously")
    rep.check(not refused(anon_get(c.layer_url(m, "app2PublicView", 1) + "/query?where=1%3D0&f=json")), "App 2 public view readable (form lookups)")

    print("Layers")
    for key in ("inspections", "inspectionsDemo"):
        props = FeatureLayerCollection.fromitem(resolved[key]).properties
        rep.check("ChangeTracking" in (props.get("capabilities") or ""), f"{key} change tracking (webhooks)")
    for key in ("inspections", "quickReports"):
        rep.check(bool(FeatureLayerCollection.fromitem(resolved[key]).properties.get("syncEnabled")), f"{key} sync (offline)")
    app2 = c.load_app2_schema()
    app2_flc = FeatureLayerCollection.fromitem(resolved["app2EditService"])
    by_name = {lyr.properties.name: lyr for lyr in list(app2_flc.layers) + list(app2_flc.tables)}
    for name in ("WorkOrders", "Inspections", "Pipes", "Valves", "Hydrants"):
        live = {f["name"] for f in by_name[name].properties.fields} if name in by_name else set()
        want = {f[0] for f in c.app2_table(app2, name)["fields"]}
        rep.check(want <= live, f"App 2 {name} matches contract {app2['schemaVersion']}", f"missing {sorted(want - live)}" if want - live else "")
    app2_sync = bool(app2_flc.properties.get("syncEnabled"))
    rep.check(app2_sync, "App 2 sync (offline areas)", "" if app2_sync else "not enabled: docs/SCHEMA-REQUESTS.md R1", warn=True)
    sub_layer = FeatureLayerCollection.fromitem(resolved["inspections"]).layers[0]
    have = {f["name"] for f in sub_layer.properties.fields}
    want = {f[0] for f in app3["fieldSets"]["submission"]}
    rep.check(want <= have, "submissions layer matches App 3 schema", f"missing {sorted(want - have)}" if want - have else "")

    print("Forms")
    for key, target, inbox in (("crewSurvey", "inspections", True), ("demoSurvey", "inspectionsDemoView", False)):
        it = resolved.get(key)
        if it is None:
            rep.check(False, f"{key} published")
            continue
        pkg = form_package(it)
        svc = items[target]["url"].rstrip("/")
        rep.check(pkg.get("submission", "").rstrip("/") == svc, f"{key} submits to {target}", pkg.get("submission", "none").split("/rest/services/")[-1])
        linked = [r.id for r in it.related_items("Survey2Service", "forward")]
        rep.check(items[target]["id"] in linked, f"{key} linked to its layer (Survey2Service)")
        where = (pkg.get("queryInfo") or {}).get("where", "")
        if inbox:
            rep.check(where == "follow_up_status = 'OPEN'" and pkg["queryInfo"].get("mode") == "manual", f"{key} Inbox query", where)
        else:
            rep.check(not (pkg.get("queryInfo") or {}).get("mode"), f"{key} has no Inbox")

    print("Field Maps")
    wm = resolved.get("fieldWebMap")
    if wm is not None:
        data = wm.get_data()
        urls = {lyr.get("url", "") for lyr in data.get("operationalLayers", [])}
        rep.check(c.layer_url(m, "inspections", 0) in urls and c.layer_url(m, "app2EditService", 1) in urls, "web map layers from this org")
        rep.check(items["crewSurvey"]["id"] in json.dumps(data), "pop-ups launch this org's crew form")
        rep.check(any(lyr.get("formInfo") for lyr in data.get("operationalLayers", [])), "smart forms present")

    print("QuickCapture and reports")
    qc = resolved.get("quickCaptureProject")
    if qc is not None:
        proj = qc.resources.get("qc.project.json", try_json=True)
        ds = (proj.get("dataSources") or [{}])[0]
        rep.check(ds.get("featureServiceItemId") == items["quickReports"]["id"] and ds.get("url", "").startswith(items["quickReports"]["url"].rstrip("/")),
                  "QuickCapture points at quick reports layer")
        rep.check(proj.get("itemId") == qc.id, "QuickCapture itemId matches item")
    crew = resolved.get("crewSurvey")
    if crew is not None:
        linked = [r.title for r in crew.related_items("Survey2Data", "forward")]
        rep.check("Inspection certificate" in linked, "report template linked to crew survey", ", ".join(linked))

    print("Webhooks")
    env = c.load_env()
    base = env.get("FUNCTION_BASE_URL", "")
    for key in ("inspections", "inspectionsDemo"):
        hooks = FeatureLayerCollection.fromitem(resolved[key]).manager.webhook_manager.list
        props = [h.properties for h in hooks]
        name = f"field-inspection-{'demo' if key == 'inspectionsDemo' else 'crew'}"
        mine = [p for p in props if p.get("name") == name]
        ok = bool(mine) and bool(mine[0].get("active"))
        detail = "not registered yet (docs/DEPLOY.md step 4)" if not mine else f"active={mine[0].get('active')}"
        if mine and base:
            ok = ok and mine[0].get("hookUrl", "").startswith(base.rstrip("/") + "/api/webhook/")
        rep.check(ok, f"webhook {name}", detail, warn=not mine)

    print("Function")
    if args.skip_function or not base or "your-project" in base:
        rep.add(WARN, "function health", "FUNCTION_BASE_URL not set (deploy first, docs/DEPLOY.md)")
    else:
        status, body = health(base)
        rep.check(status == 200 and body.get("ok") is True, "function /api/health", f"HTTP {status}, missing {body.get('missing')}")
        token = env.get("WEBHOOK_URL_TOKEN")
        if token:
            status, body = health(base, token, deep=True)
            rep.check(status == 200 and body.get("ok") is True, "function deep check (credentials, reads, sandbox write)",
                      f"HTTP {status}, credentials={body.get('credentials')}, demoWrite={body.get('demoWrite')}")
        else:
            rep.add(WARN, "function deep check", "WEBHOOK_URL_TOKEN not in .env")

    n = rep.counts()
    print(f"\n{n[PASS]} passed, {n[WARN]} warnings, {n[FAIL]} failed")
    return 1 if n[FAIL] else 0


if __name__ == "__main__":
    sys.exit(main())
