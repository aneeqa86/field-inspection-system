from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _common as c  # noqa: E402
import esri_defs as ed  # noqa: E402

APP3 = c.load_app3_schema()
APP2 = c.load_app2_schema()
EXTENT = {"xmin": 0, "ymin": 0, "xmax": 10, "ymax": 10, "spatialReference": {"wkid": 102100}}


def names(layer: dict) -> list[str]:
    return [f["name"] for f in layer["fields"]]


def test_inspection_service_has_related_defects_layer():
    d = ed.service_definition("inspections", APP3, APP2, EXTENT)
    sub, defects = d["layers"]
    assert sub["name"] == "inspection_submissions" and defects["name"] == "defects"
    assert "parentglobalid" in names(defects)
    origin = sub["relationships"][0]
    dest = defects["relationships"][0]
    assert origin["keyField"] == "globalid" and origin["role"] == "esriRelRoleOrigin" and origin["relatedTableId"] == 1
    assert dest["keyField"] == "parentglobalid" and dest["role"] == "esriRelRoleDestination"


def test_demo_service_has_same_schema_as_crew_service():
    crew = ed.service_definition("inspections", APP3, APP2, EXTENT)
    demo = ed.service_definition("inspectionsDemo", APP3, APP2, EXTENT)
    assert [names(lyr) for lyr in crew["layers"]] == [names(lyr) for lyr in demo["layers"]]


def test_sandbox_tables_mirror_app2_exactly():
    d = ed.service_definition("workTablesDemo", APP3, APP2, None)
    for t in d["tables"]:
        src = c.app2_table(APP2, t["name"])
        assert names(t)[2:] == [f[0] for f in src["fields"]]
        assert t["type"] == "Table"


def test_layer_capabilities_exclude_service_only_flags():
    d = ed.service_definition("inspections", APP3, APP2, EXTENT)
    for lyr in d["layers"]:
        assert "Sync" not in lyr["capabilities"] and "ChangeTracking" not in lyr["capabilities"]


def test_split_relationships_removes_and_returns_them():
    defn, rels = ed.split_relationships(ed.service_definition("inspections", APP3, APP2, EXTENT))
    assert all(lyr["relationships"] == [] for lyr in defn["layers"])
    assert sorted(r["id"] for r in rels) == [0, 1]


def test_create_params_enable_change_tracking_only_where_needed():
    assert ed.create_params("inspections", APP3, EXTENT)["changeTrackingInfo"]["enableChangeTracking"] is True
    assert "changeTrackingInfo" not in ed.create_params("quickReports", APP3, EXTENT)
    assert ed.create_params("inspections", APP3, EXTENT)["syncEnabled"] is True
    assert ed.create_params("inspectionsDemo", APP3, EXTENT)["syncEnabled"] is False


def test_public_demo_view_is_add_only():
    view = APP3["services"]["inspectionsDemo"]["publicView"]
    assert view["capabilities"] == "Create" and view["sharing"] == "everyone"
    assert APP3["services"]["inspectionsDemo"]["sharing"] == "private"


def test_domains_used_exist():
    for fs in APP3["fieldSets"].values():
        for _n, _t, _ln, dom, _a in fs:
            assert dom is None or dom in APP3["domains"], dom


def test_placeholders_render_strictly():
    assert c.render_placeholders("a {{X}} b", {"X": "1"}) == "a 1 b"
    try:
        c.render_placeholders("{{MISSING}}", {})
    except KeyError:
        pass
    else:
        raise AssertionError("missing placeholder must raise")


def test_function_env_from_manifest():
    import publish_content as pc

    m = {"items": {k: {"url": f"https://h/{k}/FeatureServer", "id": "x"} for k in ("inspections", "inspectionsDemo", "workTablesDemo", "app2EditService")}}
    lines = dict(line.split("=", 1) for line in pc.function_env(m))
    assert lines["WORKORDERS_URL"] == "https://h/app2EditService/FeatureServer/7"
    assert lines["DEMO_INSPECTIONS_URL"] == "https://h/workTablesDemo/FeatureServer/1"


def test_purge_where_clause():
    import purge_sandbox as ps

    assert ps.where_for(None) == "1=1"
    assert ps.where_for(1, now_ms=86_400_000 * 2) == "CreationDate < TIMESTAMP '1970-01-02 00:00:00'"
    assert all(key in ("inspectionsDemo", "workTablesDemo") for key, _ in ps.SANDBOX)


def test_webhook_names_and_masking():
    import register_webhooks as rw

    assert rw.hook_name("inspections") == "field-inspection-crew"
    assert rw.hook_name("inspectionsDemo") == "field-inspection-demo"
    assert rw.mask("https://fn.example/api/webhook/SECRET") == "https://fn.example/api/webhook/***"


def test_clone_plan_is_ordered_and_uses_target_manifest():
    import clone_to_org as cto

    cmds = cto.plan("https://neworg.example.test", "env", have_function=False)
    scripts = [Path(cmd[1]).name for cmd in cmds]
    assert scripts == ["publish_content.py", "build_forms.py", "build_fieldmaps.py", "build_quickcapture.py", "build_reports.py",
                       "smoke_test_org.py"]
    assert all(cmd[cmd.index("--manifest") + 1].endswith("content-manifest.neworg.json") for cmd in cmds)
    assert "register_webhooks.py" in [Path(cmd[1]).name for cmd in cto.plan("https://x.example.test", "env", True)]


def test_smoke_refusal_detection():
    import smoke_test_org as st

    assert st.refused({"error": {"code": 499}})
    assert st.refused({"error": {"code": 400, "details": ["This operation is not supported."]}})
    assert not st.refused({"count": 0})


def test_app_token_row_access_only_where_the_function_needs_it():
    svcs = APP3["services"]
    assert {k for k, s in svcs.items() if s.get("appTokenAccess")} == {"inspections", "inspectionsDemo", "workTablesDemo"}
    for key, svc in svcs.items():
        info = ed.editor_tracking(svc)["editorTrackingInfo"]
        assert info["allowAnonymousToDelete"] is False and info["enableOwnershipAccessControl"] is False
        assert info["allowAnonymousToQuery"] is bool(svc.get("appTokenAccess")), key
        if svc.get("appTokenAccess"):
            assert svc["sharing"] in ("private", "groups"), f"{key} must never be public"


def test_function_env_includes_status_page_links():
    import publish_content as pc

    m = {"items": {"app2App": {"id": "x", "url": "https://app2.example.test/"}, "demoSurvey": {"id": "d" * 32, "url": ""}}}
    lines = dict(line.split("=", 1) for line in pc.function_env(m))
    assert lines["APP2_URL"] == "https://app2.example.test"
    assert lines["DEMO_FORM_URL"] == "https://survey123.arcgis.com/share/" + "d" * 32
