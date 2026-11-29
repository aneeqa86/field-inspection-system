"""App 2 contract: App 3 depends on these App 2 layers, fields and domains (docs/DATA-MODEL.md in App 2).

config/app2-schema.json is a verbatim copy of App 2's data/schema/schema.json. Refresh it with
`python scripts/sync_app2_contract.py` when App 2 bumps its schema version, then re-run these tests.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import _common as c  # noqa: E402

APP2 = c.load_app2_schema()
APP3 = c.load_app3_schema()

# Fields App 3 reads (form lookups, Field Maps) or writes (function) in App 2.
READS = {
    "Pipes": ["asset_id", "material", "diameter_mm", "install_year", "pressure_zone", "risk_band", "last_inspected_on", "status"],
    "Valves": ["asset_id", "valve_type", "diameter_mm", "install_year", "pressure_zone", "risk_band", "last_inspected_on", "condition_score"],
    "Hydrants": ["asset_id", "hydrant_type", "diameter_mm", "install_year", "pressure_zone", "risk_band", "last_inspected_on", "condition_score"],
}
WRITES = {
    "WorkOrders": ["workorder_id", "pipe_guid", "valve_guid", "hydrant_guid", "asset_guid", "asset_id", "asset_type", "type",
                   "priority", "status", "created_on", "due_on", "inspection_id", "description"],
    "Inspections": ["inspection_id", "pipe_guid", "valve_guid", "hydrant_guid", "asset_guid", "asset_id", "asset_type", "inspector",
                    "inspected_on", "condition_score", "defects", "notes", "source"],
}
APP2_DEFECT_CODES = {"LEAK", "CORROSION", "SEIZED", "DAMAGED_COVER", "MISSING_MARKER", "OBSTRUCTED", "LOW_FLOW", "NONE"}


def fields_of(name: str) -> set[str]:
    return {f[0] for f in c.app2_table(APP2, name)["fields"]}


def test_schema_version_matches():
    assert APP2["schemaVersion"] == APP3["app2SchemaVersion"]


def test_layer_ids_match_app2():
    for name, layer_id in c.APP2_LAYERS.items():
        assert c.app2_table(APP2, name)["id"] == layer_id, name


def test_fields_app3_reads_exist():
    for name, fields in READS.items():
        missing = set(fields) - fields_of(name)
        assert not missing, f"{name} missing {missing}"


def test_fields_app3_writes_exist():
    for name, fields in WRITES.items():
        missing = set(fields) - fields_of(name)
        assert not missing, f"{name} missing {missing}"


def test_source_domain_has_survey():
    assert ["SURVEY", "Survey123"] in APP2["domains"]["Source"]


def test_shared_domains_identical():
    for name in ("AssetType", "Priority"):
        assert APP2["domains"][name] == APP3["domains"][name], name


def test_sandbox_tables_copy_app2_fields():
    # The demo sandbox WorkOrders / Inspections tables are built from App 2's own field list at publish time.
    for t in APP3["services"]["workTablesDemo"]["tables"]:
        assert c.app2_table(APP2, t["app2Table"])["fields"]
