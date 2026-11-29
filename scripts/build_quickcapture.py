"""Create or update the QuickCapture project from quickcapture/project.template.json. Demo data.

    python scripts/build_quickcapture.py             # create or update the project item and its qc.project.json
    python scripts/build_quickcapture.py --render    # write quickcapture/build/qc.project.json only (no org changes)

How a QuickCapture project is stored was verified in Esri's own code (ArcGIS API for Python 2.4.2, arcgis/_impl/common/
_clone.py, which clones QuickCapture projects): an item of type "QuickCapture Project" whose definition is the item
resource "qc.project.json" (dataSources[].featureServiceItemId/url, templateGroups[].templates[], captureInfo, fieldInfos).

One button is not scripted: the "Survey123 field app" link that opens the full inspection and returns to QuickCapture.
Its JSON is not documented, so docs/FIELD-GUIDE.md lists the exact QuickCapture designer steps (two minutes, once).
Credits: none (no storage beyond a few KB of JSON).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import _common as c

TEMPLATE = c.ROOT / "quickcapture" / "project.template.json"
OUT = c.ROOT / "quickcapture" / "build" / "qc.project.json"
TITLE = "Field Inspection Quick Reports"
ITEM_TYPE = "QuickCapture Project"
TYPE_KEYWORDS = ["QuickCapture", "QuickCapture Project"]


def render(manifest: dict, item_id: str) -> dict:
    values = {**c.placeholder_values(manifest), "QUICKCAPTURE_ITEM_ID": item_id}
    text = c.render_placeholders(TEMPLATE.read_text(encoding="utf-8"), values)
    data = json.loads(text)
    data.pop("$comment", None)
    return data


def survey123_link(manifest: dict) -> str:
    """The launch URL for the designer's Link button (doc.esri.com 'Launch the field app': callback returns to QuickCapture)."""
    return f"arcgis-survey123://?itemID={manifest['items']['crewSurvey']['id']}&callback=https://quickcapture.arcgis.app"


def find_project(gis, manifest: dict):
    ref = manifest.get("items", {}).get("quickCaptureProject")
    if ref:
        it = gis.content.get(ref["id"])
        if it is not None:
            return it
    me = gis.users.me.username
    hits = [i for i in gis.content.search(f'title:"{TITLE}" AND owner:{me}', item_type=ITEM_TYPE, max_items=10) if i.title == TITLE]
    return hits[0] if hits else None


def write_resource(item, data: dict, tmp: Path) -> None:
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    names = [r["resource"] for r in item.resources.list()]
    if "qc.project.json" in names:
        item.resources.update(file=str(tmp), file_name="qc.project.json")
    else:
        item.resources.add(file=str(tmp), file_name="qc.project.json")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_auth_args(ap)
    ap.add_argument("--render", action="store_true")
    args = ap.parse_args()
    manifest = c.require_manifest(args.manifest, "quickReports", "fieldWebMap", "crewSurvey")
    if args.render:
        data = render(manifest, manifest["items"].get("quickCaptureProject", {}).get("id", "0" * 32))
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(data, indent=2), encoding="utf-8")
        print(f"Wrote {OUT.relative_to(c.ROOT)}")
        return 0
    gis = c.connect(args.auth, args.portal)
    it = find_project(gis, manifest)
    if it is None:
        print(f"Creating {ITEM_TYPE} {TITLE}")
        folder = next(f for f in gis.content.folders.list() if f.name == c.FOLDER)
        it = folder.add(item_properties={
            "title": TITLE, "type": ITEM_TYPE, "typeKeywords": ",".join(TYPE_KEYWORDS),
            "snippet": "One-tap field reports: leak, damaged hydrant, stuck valve, illegal connection. Demo data.",
            "description": f"<p>{c.DEMO_NOTICE}</p><p>Built by scripts/build_quickcapture.py. See docs/FIELD-GUIDE.md.</p>",
            "tags": f"{c.APP_TAG},quickcapture,water,demo data",
        }).result()
    else:
        print(f"Updating {TITLE}")
    data = render(manifest, it.id)
    write_resource(it, data, OUT)
    back = it.resources.get("qc.project.json", try_json=True)
    if back.get("itemId") != it.id or len(back.get("templateGroups", [{}])[0].get("templates", [])) != 5:
        sys.exit("qc.project.json did not read back as written")
    sm = it.sharing
    sm.sharing_level = "PRIVATE"
    for gkey in ("crew", "app2Inspectors", "app2Supervisors"):
        g = gis.groups.get(manifest["groups"][gkey]["id"])
        if g is not None:
            sm.groups.add(g)
    manifest["items"]["quickCaptureProject"] = c.item_ref(it)
    c.write_manifest(manifest, args.manifest)
    print(f"  {it.title}: qc.project.json written and read back, shared with the crew groups")
    print(f"  Designer step (docs/FIELD-GUIDE.md): add a Link button 'Full inspection' with\n    {survey123_link(manifest)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
