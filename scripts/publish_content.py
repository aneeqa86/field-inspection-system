"""Publish App 3's hosted content to the signed-in org and record every ID in content-manifest.json (git-ignored).

    python scripts/publish_content.py                 # create or reuse everything (idempotent, resumable)
    python scripts/publish_content.py --dry-run       # show what would be created; no writes
    python scripts/publish_content.py --print-env     # print the function's layer-URL env vars from the manifest

What it creates (all tagged field-inspection-system, in folder "Field Inspection System"):
  * group "Field Inspection Crew" (private, invitation only)
  * FieldInspections         inspection_submissions (point) + defects (point, related by parentglobalid). Crew only.
                             Change tracking (webhook), sync (offline), attachments.
  * FieldInspections_Demo    same schema, private; plus FieldInspections_Demo_Submit, a public ADD-ONLY view used by the
                             anonymous demo form. Anonymous visitors can add records but not read, update or delete.
  * FieldWorkTables_Demo     sandbox copies of App 2's WorkOrders and Inspections tables (App 2's own field list), private.
  * FieldQuickReports        quick_reports (point) for QuickCapture. Crew only.
App 2 content (editable layer, public view, groups) is discovered by tag and title, or taken from APP2_* env vars.

Credits: empty hosted feature layers cost only feature storage (a few KB here). Nothing else in this script uses credits.
"""
from __future__ import annotations

import argparse
import sys

import _common as c
import esri_defs as ed

CREW_SERVICES = ("inspections", "quickReports")


# ---------------------------------------------------------------- lookups

def find_owned(gis, title: str, item_type: str):
    me = gis.users.me.username
    for it in gis.content.search(f'title:"{title}" AND owner:{me}', item_type=item_type, max_items=20):
        if it.title == title:
            return it
    return None


def get_item(gis, manifest: dict, key: str, title: str, item_type: str):
    ref = manifest.get("items", {}).get(key)
    if ref:
        it = gis.content.get(ref["id"])
        if it is not None:
            return it
    return find_owned(gis, title, item_type)


def discover_app2(gis, manifest: dict, env: dict) -> dict:
    """App 2 items and groups. Env overrides win; otherwise search by App 2's tag and exact title."""
    found: dict = {"items": {}, "groups": {}}
    for key, title in c.APP2_TITLES.items():
        override = env.get({"editService": "APP2_EDIT_SERVICE_ITEM_ID", "publicView": "APP2_PUBLIC_VIEW_ITEM_ID"}[key])
        it = gis.content.get(override) if c.is_item_id(override) else None
        if it is None:
            hits = [i for i in gis.content.search(f'tags:"{c.APP2_TAG}" AND title:"{title}"', item_type="Feature Layer", max_items=10)
                    if i.title == title]
            it = hits[0] if hits else None
        if it is None:
            sys.exit(f"App 2 item '{title}' not found in {gis.url}. Publish App 2 first, or set APP2_* in .env.")
        found["items"]["app2" + key[0].upper() + key[1:]] = c.item_ref(it)
    for key, title in c.APP2_GROUP_TITLES.items():
        override = env.get(f"APP2_{key.upper()}_GROUP_ID")
        g = gis.groups.get(override) if c.is_item_id(override) else None
        if g is None:
            hits = [gr for gr in gis.groups.search(f'title:"{title}"') if gr.title == title]
            g = hits[0] if hits else None
        if g is None:
            sys.exit(f"App 2 group '{title}' not found. Publish App 2 first, or set APP2_{key.upper()}_GROUP_ID.")
        found["groups"]["app2" + key.capitalize()] = {"id": g.id, "title": g.title}
    # Optional: App 2's registered Application item carries the public app URL (for the status page link).
    hits = [i for i in gis.content.search(f'tags:"{c.APP2_TAG}" AND title:"{c.APP2_APP_TITLE}"', item_type="Application", max_items=5)
            if i.title == c.APP2_APP_TITLE and (i.url or "").startswith("https://")]
    if hits:
        found["items"]["app2App"] = c.item_ref(hits[0])
    return found


def app2_extent(gis, public_view_url: str) -> dict:
    from arcgis.features import FeatureLayer

    lyr = FeatureLayer(f"{public_view_url.rstrip('/')}/{c.APP2_LAYERS['Pipes']}", gis=gis)
    res = lyr.query(where="1=1", return_extent_only=True, out_sr=102100)
    ext = res.get("extent") if isinstance(res, dict) else None
    if not ext:
        ext = dict(lyr.properties.extent)
    return ed.expand_extent(dict(ext))


# ---------------------------------------------------------------- create

def ensure_folder(gis):
    folders = gis.content.folders
    existing = [f for f in folders.list() if f.name == c.FOLDER]
    return existing[0] if existing else folders.create(c.FOLDER)


def ensure_group(gis, manifest: dict, key: str):
    spec = c.GROUPS[key]
    ref = manifest.get("groups", {}).get(key)
    if ref:
        g = gis.groups.get(ref["id"])
        if g is not None:
            return g
    for g in gis.groups.search(f'title:"{spec["title"]}" AND owner:{gis.users.me.username}'):
        if g.title == spec["title"]:
            return g
    print(f"Creating group {spec['title']}")
    return gis.groups.create(title=spec["title"], tags=c.APP_TAG, snippet=spec["snippet"], access="private",
                             is_invitation_only=True, description=c.DEMO_NOTICE)


def create_service(gis, key: str, app3: dict, extent: dict):
    svc = app3["services"][key]
    name = svc["serviceName"]
    if not gis.content.is_service_name_available(name, "featureService"):
        sys.exit(f"Service name {name} is taken in this org but not in the manifest. Delete it or rename it in config/app3-schema.json.")
    print(f"Creating hosted feature layer {name}")
    params = ed.create_params(key, app3, extent)
    item = gis.content.create_service(
        name=name, service_description=ed.DEMO_DESCRIPTION, has_static_data=False, max_record_count=2000,
        supported_query_formats="JSON", capabilities=params["capabilities"], wkid=app3["spatialReference"]["wkid"],
        create_params=params, item_properties={"title": svc["title"]}, folder=c.FOLDER, service_type="featureService",
    )
    item.update(item_properties={
        "snippet": f"{svc['title']}. Demo data.",
        "description": f"<p>{c.DEMO_NOTICE}</p><p>App 3 schema {app3['schemaVersion']}; see config/app3-schema.json in the repository.</p>",
        "tags": f"{c.APP_TAG},water,inspection,field,demo data",
    })
    return item


def ensure_definition(item, key: str, app3: dict, app2: dict, extent: dict) -> None:
    """Adds layers/tables first, relationships second, then editor tracking. Resumable."""
    from arcgis.features import FeatureLayerCollection

    flc = FeatureLayerCollection.fromitem(item)
    have = {lyr.properties.name for lyr in list(flc.layers) + list(flc.tables)}
    defn, rels = ed.split_relationships(ed.service_definition(key, app3, app2, extent))
    missing = {"layers": [d for d in defn["layers"] if d["name"] not in have], "tables": [d for d in defn["tables"] if d["name"] not in have]}
    if missing["layers"] or missing["tables"]:
        print(f"  adding {len(missing['layers'])} layers and {len(missing['tables'])} tables")
        res = flc.manager.add_to_definition(missing)
        if not res.get("success"):
            sys.exit(f"addToDefinition (layers) failed: {res}")
        flc = FeatureLayerCollection.fromitem(item)
    existing = {lyr.properties.id: len(lyr.properties.get("relationships", []) or []) for lyr in list(flc.layers) + list(flc.tables)}
    todo = [r for r in rels if existing.get(r["id"], 0) == 0]
    if todo:
        print(f"  adding relationships on {len(todo)} layers")
        body = {"layers": [{"id": r["id"], "relationships": r["relationships"]} for r in todo if r["kind"] == "layers"],
                "tables": [{"id": r["id"], "relationships": r["relationships"]} for r in todo if r["kind"] == "tables"]}
        res = flc.manager.add_to_definition(body)
        if not res.get("success"):
            sys.exit(f"addToDefinition (relationships) failed: {res}")
    # Schema evolution: add fields that the schema has and the published layer lacks (never removes or alters fields).
    flc = FeatureLayerCollection.fromitem(item)
    wanted = {d["name"]: d for d in defn["layers"] + defn["tables"]}
    for lyr in list(flc.layers) + list(flc.tables):
        spec = wanted.get(lyr.properties.name)
        if not spec:
            continue
        have_fields = {f["name"].lower() for f in lyr.properties.fields}
        new_fields = [f for f in spec["fields"] if f["name"].lower() not in have_fields]
        if new_fields:
            res = lyr.manager.add_to_definition({"fields": new_fields})
            print(f"  {lyr.properties.name}: added fields {[f['name'] for f in new_fields]}: {'ok' if res.get('success') else res}")
    flc = FeatureLayerCollection.fromitem(item)
    want_et = ed.editor_tracking(app3["services"][key])
    have_et = dict(flc.properties.get("editorTrackingInfo") or {})
    if any(have_et.get(k) != v for k, v in want_et["editorTrackingInfo"].items()):
        res = flc.manager.update_definition(want_et)
        anon = want_et["editorTrackingInfo"]["allowAnonymousToQuery"]
        print(f"  editor tracking{' (app-token row access)' if anon else ''}: {'ok' if res.get('success') else res}")
    caps = app3["services"][key]["capabilities"]
    if set(caps.split(",")) - set((flc.properties.get("capabilities") or "").split(",")):
        res = flc.manager.update_definition({"capabilities": caps, "syncEnabled": "Sync" in caps.split(",")})
        print(f"  capabilities {caps}: {'ok' if res.get('success') else res}")


def ensure_public_view(gis, manifest: dict, source_item, app3: dict):
    from arcgis.features import FeatureLayerCollection

    spec = app3["services"]["inspectionsDemo"]["publicView"]
    view = get_item(gis, manifest, "inspectionsDemoView", spec["title"], "Feature Layer")
    if view is None:
        if not gis.content.is_service_name_available(spec["serviceName"], "featureService"):
            sys.exit(f"View name {spec['serviceName']} is taken but not in the manifest.")
        print(f"Creating public add-only view {spec['serviceName']}")
        flc = FeatureLayerCollection.fromitem(source_item)
        view = flc.manager.create_view(name=spec["serviceName"], updateable=True, capabilities=spec["capabilities"], folder=c.FOLDER)
        view.update(item_properties={
            "title": spec["title"],
            "snippet": "Public add-only view for the demo inspection form. Visitors can submit; they cannot read, edit or delete. Demo data.",
            "description": f"<p>{c.DEMO_NOTICE}</p><p>Kill switch: unshare this view and the demo form (docs/SECURITY.md).</p>",
            "tags": f"{c.APP_TAG},demo data,public,survey123",
        })
    vflc = FeatureLayerCollection.fromitem(view)
    # Add only, for the service and every layer. Anonymous users can never query existing records.
    vflc.manager.update_definition({"capabilities": spec["capabilities"], "syncEnabled": False})
    for lyr in list(vflc.layers) + list(vflc.tables):
        if lyr.properties.get("capabilities") != spec["capabilities"]:
            lyr.manager.update_definition({"capabilities": spec["capabilities"]})
    return view


def recreate_empty(gis, manifest: dict, key: str, app3: dict) -> None:
    """Delete one of App 3's services so the next step recreates it from the current schema. Refuses unless the item is
    owned by the signed-in user, tagged field-inspection-system, and every layer and table holds zero records.
    Used for schema changes that addToDefinition cannot make (for example renaming the ObjectID field)."""
    from arcgis.features import FeatureLayerCollection

    svc = app3["services"][key]
    it = get_item(gis, manifest, key, svc["title"], "Feature Layer")
    if it is None:
        print(f"  {svc['title']}: nothing to recreate")
        return
    if it.owner != gis.users.me.username or c.APP_TAG not in it.tags:
        sys.exit(f"Refusing to delete {it.title}: not owned by you or not tagged {c.APP_TAG}.")
    flc = FeatureLayerCollection.fromitem(it)
    counts = {lyr.properties.name: lyr.query(where="1=1", return_count_only=True) for lyr in list(flc.layers) + list(flc.tables)}
    if any(counts.values()):
        sys.exit(f"Refusing to delete {it.title}: it holds records {counts}. Export and purge first.")
    views = [v for v in it.related_items("Service2Service", "forward")]
    for v in views:
        print(f"  deleting empty view {v.title}")
        v.protect(False)
        v.delete(permanent=True)
    print(f"  deleting empty service {it.title} {counts}")
    it.protect(False)
    it.delete(permanent=True)
    manifest["items"].pop(key, None)
    if key == "inspectionsDemo":
        manifest["items"].pop("inspectionsDemoView", None)


def share(item, everyone: bool, groups: list) -> None:
    sm = item.sharing
    sm.sharing_level = "EVERYONE" if everyone else "PRIVATE"
    for g in groups:
        sm.groups.add(g)


# ---------------------------------------------------------------- env output

FUNCTION_ENV = [
    ("SUBMISSIONS_URL", "inspections", 0),
    ("DEMO_SUBMISSIONS_URL", "inspectionsDemo", 0),
    ("DEMO_WORKORDERS_URL", "workTablesDemo", 0), ("DEMO_INSPECTIONS_URL", "workTablesDemo", 1),
    ("WORKORDERS_URL", "app2EditService", c.APP2_LAYERS["WorkOrders"]),
    ("INSPECTIONS_URL", "app2EditService", c.APP2_LAYERS["Inspections"]),
    ("ASSETS_PIPES_URL", "app2EditService", c.APP2_LAYERS["Pipes"]),
    ("ASSETS_VALVES_URL", "app2EditService", c.APP2_LAYERS["Valves"]),
    ("ASSETS_HYDRANTS_URL", "app2EditService", c.APP2_LAYERS["Hydrants"]),
]


def function_env(manifest: dict) -> list[str]:
    items = manifest.get("items", {})
    lines = [f"{name}={c.layer_url(manifest, key, lid)}" for name, key, lid in FUNCTION_ENV if key in items]
    # Status page links (not secret).
    if items.get("app2App", {}).get("url"):
        lines.append(f"APP2_URL={items['app2App']['url'].rstrip('/')}")
    if "demoSurvey" in items:
        lines.append(f"DEMO_FORM_URL=https://survey123.arcgis.com/share/{items['demoSurvey']['id']}")
    return lines


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_auth_args(ap)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--print-env", action="store_true", help="print the function's layer URL env vars and exit")
    ap.add_argument("--recreate", action="append", default=[], metavar="KEY",
                    help="delete and recreate an EMPTY App 3 service (inspections, inspectionsDemo, workTablesDemo, quickReports)")
    args = ap.parse_args()
    manifest = c.read_manifest(args.manifest)
    if args.print_env:
        if not manifest:
            sys.exit("No manifest yet.")
        print("\n".join(function_env(manifest)))
        return

    gis = c.connect(args.auth, args.portal)
    env = c.load_env()
    app3, app2 = c.load_app3_schema(), c.load_app2_schema()
    app2_found = discover_app2(gis, manifest, env)
    manifest.setdefault("items", {}).update(app2_found["items"])
    manifest.setdefault("groups", {}).update(app2_found["groups"])
    manifest["portalUrl"] = gis.url
    manifest["schemaVersion"] = app3["schemaVersion"]
    manifest["app2SchemaVersion"] = app2["schemaVersion"]
    extent = app2_extent(gis, manifest["items"]["app2PublicView"]["url"])
    manifest["extent"] = extent
    print(f"App 2 found: {', '.join(i['title'] for i in app2_found['items'].values())}")

    if args.dry_run:
        for key, svc in app3["services"].items():
            it = get_item(gis, manifest, key, svc["title"], "Feature Layer")
            print(f"  {svc['title']}: {'exists' if it else 'would create'}")
        return

    for key in args.recreate:
        if key not in app3["services"]:
            sys.exit(f"--recreate: unknown service key {key}")
        recreate_empty(gis, manifest, key, app3)
        c.write_manifest(manifest, args.manifest)

    ensure_folder(gis)
    crew = ensure_group(gis, manifest, "crew")
    manifest["groups"]["crew"] = {"id": crew.id, "title": crew.title}
    app2_groups = [gis.groups.get(manifest["groups"][k]["id"]) for k in ("app2Inspectors", "app2Supervisors")]

    for key, svc in app3["services"].items():
        it = get_item(gis, manifest, key, svc["title"], "Feature Layer") or create_service(gis, key, app3, extent)
        manifest["items"][key] = c.item_ref(it)
        c.write_manifest(manifest, args.manifest)  # resumable: record each item as soon as it exists
        ensure_definition(it, key, app3, app2, extent)
        if key in CREW_SERVICES:
            share(it, everyone=False, groups=[crew, *app2_groups])
        else:
            share(it, everyone=False, groups=[])
        print(f"  {svc['title']}: ready ({svc['sharing']})")

    demo_src = gis.content.get(manifest["items"]["inspectionsDemo"]["id"])
    view = ensure_public_view(gis, manifest, demo_src, app3)
    share(view, everyone=True, groups=[])
    manifest["items"]["inspectionsDemoView"] = c.item_ref(view)
    c.write_manifest(manifest, args.manifest)
    print("\nFunction env vars (paste into Vercel, see docs/DEPLOY.md):")
    print("\n".join(function_env(manifest)))


if __name__ == "__main__":
    main()
