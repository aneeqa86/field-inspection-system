from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import _common as c  # noqa: E402
import build_quickcapture as bq  # noqa: E402

MANIFEST = {"portalUrl": "https://example.invalid/", "items": {
    "quickReports": {"id": "1" * 32, "url": "https://svc.invalid/x/FieldQuickReports/FeatureServer"},
    "fieldWebMap": {"id": "2" * 32, "url": ""},
    "crewSurvey": {"id": "3" * 32, "url": ""},
}}
DATA = bq.render(MANIFEST, "4" * 32)
APP3 = c.load_app3_schema()
TEMPLATES = DATA["templateGroups"][0]["templates"]


def test_template_renders_without_placeholders():
    assert not c.placeholders_in(json.dumps(DATA))
    assert "$comment" not in DATA
    assert DATA["itemId"] == "4" * 32
    assert DATA["dataSources"][0]["url"].endswith("/FieldQuickReports/FeatureServer/0")
    assert DATA["basemap"]["itemId"] == "2" * 32


def test_buttons_cover_required_defects():
    types = {f["value"] for t in TEMPLATES for f in t["fieldInfos"] if f["fieldName"] == "report_type"}
    assert {"LEAK", "DAMAGED_HYDRANT", "STUCK_VALVE", "ILLEGAL_CONNECTION"} <= types


def test_field_values_match_layer_schema_and_domains():
    fields = {f[0]: f for f in APP3["fieldSets"]["quickReport"]}
    for t in TEMPLATES:
        for fi in t["fieldInfos"]:
            assert fi["fieldName"] in fields, fi
            dom = fields[fi["fieldName"]][3]
            if dom and not fi["value"].startswith("${"):
                assert fi["value"] in {code for code, _ in APP3["domains"][dom]}, fi


def test_every_button_captures_point_user_time_and_optional_photo():
    for t in TEMPLATES:
        assert t["captureInfo"]["type"] == "esriGeometryPoint"
        values = {f["fieldName"]: f["value"] for f in t["fieldInfos"]}
        assert values["reported_by"] == "${username}" and values["reported_on"] == "${captureTime}"
        assert values["severity"] in {"LOW", "MEDIUM", "HIGH", "CRITICAL"}
        cam = t["cameraInfo"]
        assert cam["required"] is False and cam["maxMedia"] == 1 and cam["imageSize"] == "Small"


def test_ids_unique_and_data_sources_consistent():
    ids = [t["id"] for t in TEMPLATES]
    assert len(set(ids)) == len(ids)
    ds = {d["dataSourceId"] for d in DATA["dataSources"]}
    for t in TEMPLATES:
        assert t["captureInfo"]["dataSourceId"] in ds and t["dataSourceId"] in ds


def test_survey123_link_returns_to_quickcapture():
    assert bq.survey123_link(MANIFEST) == f"arcgis-survey123://?itemID={'3' * 32}&callback=https://quickcapture.arcgis.app"
