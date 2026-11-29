"""Create or update the Field Maps web map: App 2 assets (read-only, overdue / high-risk symbology, Survey123 launch link),
App 3 inspections, defects and quick reports with Field Maps smart forms (Arcade), pressure-zone bookmarks and offline
settings. Optionally create an offline map area for one district. Demo data.

    python scripts/build_fieldmaps.py                                  # build or update the web map (no credits)
    python scripts/build_fieldmaps.py --offline-area PZ-NW             # explain what an offline area needs and costs; no changes
    python scripts/build_fieldmaps.py --offline-area PZ-NW --yes-spend-credits   # create it (after you approve the cost)

What the API cannot set and stays manual (docs/FIELD-GUIDE.md): the Field Maps Designer "map settings" toggles that are not
part of the web map JSON, and testing on a device.
"""
from __future__ import annotations

import argparse
import json
import sys

import _common as c
import fieldmaps_defs as fd

WEBMAP_TITLE = "Field Inspection Map (crew)"
TYPE_KEYWORDS = "ArcGIS Online,Collector,Data Editing,Explorer Web Map,Map,Online Map,Web Map"


def org_basemap(gis) -> dict | None:
    try:
        bm = dict(gis.properties.get("defaultBasemap") or {})
        return bm if bm.get("baseMapLayers") else None
    except Exception:
        return None


def pressure_zones(gis, manifest: dict) -> list[dict]:
    from arcgis.features import FeatureLayer

    url = f"{manifest['items']['app2PublicView']['url'].rstrip('/')}/4"  # App 2 PressureZones (layer 4)
    fset = FeatureLayer(url, gis=gis).query(where="1=1", out_fields="zone_code,zone_name", out_sr=102100, return_geometry=True)
    zones = []
    for f in fset.features:
        xs = [p[0] for ring in f.geometry["rings"] for p in ring]
        ys = [p[1] for ring in f.geometry["rings"] for p in ring]
        zones.append({"zone_code": f.attributes["zone_code"], "zone_name": f.attributes["zone_name"],
                      "extent": {"xmin": min(xs), "ymin": min(ys), "xmax": max(xs), "ymax": max(ys)}})
    return sorted(zones, key=lambda z: z["zone_code"])


def find_webmap(gis, manifest: dict):
    ref = manifest.get("items", {}).get("fieldWebMap")
    if ref:
        it = gis.content.get(ref["id"])
        if it is not None:
            return it
    me = gis.users.me.username
    hits = [i for i in gis.content.search(f'title:"{WEBMAP_TITLE}" AND owner:{me}', item_type="Web Map", max_items=10) if i.title == WEBMAP_TITLE]
    return hits[0] if hits else None


def unsynced_services(gis, manifest: dict) -> list[str]:
    from arcgis.features import FeatureLayerCollection

    out = []
    for key in ("app2EditService", "inspections", "quickReports"):
        it = gis.content.get(manifest["items"][key]["id"])
        if not FeatureLayerCollection.fromitem(it).properties.get("syncEnabled"):
            out.append(it.title)
    return out


def upsert(gis, manifest: dict) -> object:
    zones = pressure_zones(gis, manifest)
    data = fd.build_webmap(manifest, manifest["items"]["crewSurvey"]["id"], org_basemap(gis), fd.zone_bookmarks(zones))
    text = json.dumps(data)
    props = {
        "title": WEBMAP_TITLE, "type": "Web Map", "typeKeywords": TYPE_KEYWORDS,
        "snippet": "Field Maps map for water network inspections: assets by inspection status, inspections, defects, quick reports. Demo data.",
        "description": f"<p>{c.DEMO_NOTICE}</p><p>Built by scripts/build_fieldmaps.py. Pop-ups open the Survey123 inspection form "
                       "pre-filled with the asset ID. See docs/FIELD-GUIDE.md.</p>",
        "tags": f"{c.APP_TAG},field maps,water,inspection,demo data",
    }
    it = find_webmap(gis, manifest)
    if it is None:
        print(f"Creating web map {WEBMAP_TITLE}")
        folder = next(f for f in gis.content.folders.list() if f.name == c.FOLDER)
        it = folder.add(item_properties={**props, "text": text}).result()
    else:
        print(f"Updating web map {WEBMAP_TITLE}")
        it.update(item_properties={k: v for k, v in props.items() if k != "type"}, data=text)
    sm = it.sharing
    sm.sharing_level = "PRIVATE"
    for gkey in ("crew", "app2Inspectors", "app2Supervisors"):
        g = gis.groups.get(manifest["groups"][gkey]["id"])
        if g is not None:
            sm.groups.add(g)
    manifest["items"]["fieldWebMap"] = c.item_ref(it)
    print(f"  {len(data['operationalLayers'])} layers, {len(data['bookmarks'])} zone bookmarks, shared with the crew groups")
    return it


OFFLINE_NOTE = """Offline map area for {zone}:
  * Needs every feature layer in the map to be sync-enabled. Not sync-enabled now: {unsynced}
    (App 2's editable layer: see docs/SCHEMA-REQUESTS.md, request R1; App 3's layers are already sync-enabled).
  * Cost: creating the area packages the basemap tiles and features for the zone and stores the packages in your org
    as items, billed as storage credits every month while they exist. The package size is only known after packaging;
    check it on the item page and delete the area if it is larger than expected. Check Esri's current credit rates
    before approving. Field Maps users can instead define their own areas on the device (no org storage).
  * Re-run with --yes-spend-credits to create it."""


def create_offline_area(gis, webmap_item, zone: str, manifest: dict) -> None:
    from arcgis.map import Map

    m = Map(item=webmap_item)
    names = [b.name for b in m.bookmarks.list()] if hasattr(m.bookmarks, "list") else [b["name"] for b in m.bookmarks]
    bm = next((n for n in names if n.startswith(zone)), None)
    if bm is None:
        sys.exit(f"No bookmark for {zone}. Known: {names}")
    print(f"Creating offline map area for {bm} (packaging runs on the server, this can take minutes)")
    item = m.offline_areas.create(area=bm, item_properties={"title": fd.offline_area_title(zone), "tags": f"{c.APP_TAG},offline,demo data",
                                                            "snippet": f"Offline map area {bm}. Demo data."},
                                  refresh_schedule="Never")
    manifest["items"][f"offlineArea_{zone}"] = c.item_ref(item)
    print(f"  created {item.title}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_auth_args(ap)
    ap.add_argument("--offline-area", metavar="ZONE", help="pressure zone code, e.g. PZ-NW")
    ap.add_argument("--yes-spend-credits", action="store_true", help="confirm the storage cost of an offline map area")
    args = ap.parse_args()
    manifest = c.require_manifest(args.manifest, "crewSurvey", "inspections", "quickReports", "app2EditService", "app2PublicView")
    gis = c.connect(args.auth, args.portal)
    it = upsert(gis, manifest)
    c.write_manifest(manifest, args.manifest)
    if args.offline_area:
        unsynced = unsynced_services(gis, manifest)
        if unsynced or not args.yes_spend_credits:
            print(OFFLINE_NOTE.format(zone=args.offline_area, unsynced=", ".join(unsynced) or "none"))
            return 1 if unsynced else 0
        create_offline_area(gis, it, args.offline_area, manifest)
        c.write_manifest(manifest, args.manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
