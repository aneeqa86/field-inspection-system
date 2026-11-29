from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import _common as c  # noqa: E402
import fieldmaps_defs as fd  # noqa: E402

FORM_ID = "f" * 32
MANIFEST = {
    "portalUrl": "https://example.invalid/",
    "extent": {"xmin": 0, "ymin": 0, "xmax": 1, "ymax": 1, "spatialReference": {"wkid": 102100}},
    "items": {
        "app2EditService": {"id": "a" * 32, "url": "https://svc.invalid/x/rest/services/WaterNetworkAssets/FeatureServer"},
        "app2PublicView": {"id": "b" * 32, "url": "https://svc.invalid/x/rest/services/WaterNetworkAssets_Public/FeatureServer"},
        "inspections": {"id": "c" * 32, "url": "https://svc.invalid/x/rest/services/FieldInspections/FeatureServer"},
        "quickReports": {"id": "d" * 32, "url": "https://svc.invalid/x/rest/services/FieldQuickReports/FeatureServer"},
    },
}
WM = fd.build_webmap(MANIFEST, FORM_ID, None, fd.zone_bookmarks([{"zone_code": "PZ-NW", "zone_name": "NW", "extent": {"xmin": 0, "ymin": 0, "xmax": 1, "ymax": 1}}]))
LAYERS = {lyr["id"]: lyr for lyr in WM["operationalLayers"]}
APP3 = c.load_app3_schema()
APP2 = c.load_app2_schema()


def test_layers_present_and_urls_from_manifest():
    assert list(LAYERS) == ["app2-pipes", "app2-valves", "app2-hydrants", "app3-submissions", "app3-defects", "app3-quick-reports"]
    assert LAYERS["app2-valves"]["url"].endswith("/WaterNetworkAssets/FeatureServer/1")
    assert LAYERS["app3-defects"]["url"].endswith("/FieldInspections/FeatureServer/1")


def test_app2_assets_are_read_only_in_this_map():
    for k in ("app2-pipes", "app2-valves", "app2-hydrants"):
        assert LAYERS[k]["capabilities"] == "Query"


def test_renderer_has_a_symbol_for_every_arcade_class():
    asset_classes = set(fd.arcade_classes("asset-status-renderer.arcade"))
    for k in ("app2-pipes", "app2-valves", "app2-hydrants"):
        r = LAYERS[k]["layerDefinition"]["drawingInfo"]["renderer"]
        assert {u["value"] for u in r["uniqueValueInfos"]} == asset_classes
    sub = LAYERS["app3-submissions"]["layerDefinition"]["drawingInfo"]["renderer"]
    assert {u["value"] for u in sub["uniqueValueInfos"]} == set(fd.arcade_classes("submission-renderer.arcade"))


def test_intervals_rendered_per_layer():
    assert "var interval = 365;" in LAYERS["app2-hydrants"]["layerDefinition"]["drawingInfo"]["renderer"]["valueExpression"]
    assert "var interval = 1826;" in LAYERS["app2-pipes"]["layerDefinition"]["drawingInfo"]["renderer"]["valueExpression"]


def test_popup_launches_survey123_prefilled():
    text = next(e["text"] for e in LAYERS["app2-valves"]["popupInfo"]["popupElements"] if e["type"] == "text")
    assert f"arcgis-survey123://?itemID={FORM_ID}&field:asset_id={{asset_id}}&callback=https://fieldmaps.arcgis.app" in text
    assert f"https://survey123.arcgis.com/share/{FORM_ID}?field:asset_id={{asset_id}}" in text


def test_popup_fields_exist_in_app2_schema():
    for name, fields in fd.ASSET_POPUP_FIELDS.items():
        have = {f[0] for f in c.app2_table(APP2, name)["fields"]}
        assert {n for n, _ in fields} <= have, name


def test_smart_form_expressions_resolve_and_fields_exist():
    sub_fields = {f[0] for f in APP3["fieldSets"]["submission"]}
    qr_fields = {f[0] for f in APP3["fieldSets"]["quickReport"]}
    for key, fields in (("app3-submissions", sub_fields), ("app3-quick-reports", qr_fields)):
        form = LAYERS[key]["formInfo"]
        names = {e["name"] for e in form["expressionInfos"]}

        def walk(elements):
            for el in elements:
                if el["type"] == "group":
                    yield from walk(el["formElements"])
                else:
                    yield el

        for el in walk(form["formElements"]):
            assert el["fieldName"] in fields, (key, el["fieldName"])
            for prop in ("visibilityExpression", "requiredExpression", "editableExpression", "valueExpression"):
                if prop in el:
                    assert el[prop] in names, (key, el[prop])


def test_offline_and_search_settings():
    off = WM["applicationProperties"]["offline"]
    assert off["editableLayers"]["download"] == "features"
    assert WM["applicationProperties"]["viewing"]["search"]["disablePlaceFinder"] is True
    assert WM["bookmarks"][0]["name"].startswith("PZ-NW")


def test_no_unreplaced_tokens_or_comments_in_expressions():
    blob = json.dumps(WM)
    assert "__INTERVAL_DAYS__" not in blob
    assert not re.search(r'"expression": "//', blob)
