"""Pure builders for Esri JSON: hosted service definitions for App 3's services, built from config/app3-schema.json
(and, for the demo sandbox tables, App 2's own field list in config/app2-schema.json).

No arcgis import here, so tests_py can check everything without a portal.
"""
from __future__ import annotations

from typing import Any

DEMO_DESCRIPTION = "Demo data. Synthetic records for demonstration; not a real utility."
INDEXED = {"inspection_id", "asset_id", "asset_guid", "parentglobalid", "processing_status", "is_demo", "result", "follow_up_status",
           "workorder_id", "created_on", "inspected_on"}


def _field(name: str, ftype: str, length: int, domain: str | None, alias: str, domains: dict) -> dict:
    f: dict[str, Any] = {"name": name, "type": ftype, "alias": alias, "nullable": True, "editable": True}
    if ftype in ("esriFieldTypeString", "esriFieldTypeGUID"):
        f["length"] = length or 38
    if domain:
        f["domain"] = {"type": "codedValue", "name": domain, "codedValues": [{"name": n, "code": c} for c, n in domains[domain]]}
    return f


def _base(spec_id: int, name: str, fields: list[dict], capabilities: str, extent: dict | None, geometry: str | None,
          attachments: bool, relationships: list[dict]) -> dict:
    d: dict[str, Any] = {
        "id": spec_id, "name": name, "type": "Feature Layer" if geometry else "Table",
        "objectIdField": "objectid", "globalIdField": "globalid",
        "fields": [
            {"name": "objectid", "type": "esriFieldTypeOID", "alias": "ObjectID", "nullable": False, "editable": False},
            {"name": "globalid", "type": "esriFieldTypeGlobalID", "alias": "GlobalID", "length": 38, "nullable": False, "editable": False},
        ] + fields,
        "hasAttachments": attachments, "supportsApplyEditsWithGlobalIds": True,
        "capabilities": capabilities, "relationships": relationships,
        "description": DEMO_DESCRIPTION, "copyrightText": "Demo data.",
        "displayField": fields[0]["name"],
        "indexes": [{"name": f"idx_{f['name']}", "fields": f["name"], "isAscending": True, "isUnique": False}
                    for f in fields if f["name"] in INDEXED],
    }
    if geometry:
        d.update({"geometryType": geometry, "extent": extent, "hasZ": False, "hasM": False})
    return d


def relationship_defs(service: dict) -> dict[int, list[dict]]:
    """Per layer id, relationship entries for both sides (origin key GlobalID, destination key from the schema)."""
    out: dict[int, list[dict]] = {}
    for rid, r in enumerate(service.get("relationships", [])):
        common = {"id": rid, "name": r["name"], "cardinality": "esriRelCardinalityOneToMany", "composite": True}
        out.setdefault(r["origin"], []).append({**common, "relatedTableId": r["destination"], "role": "esriRelRoleOrigin", "keyField": "globalid"})
        out.setdefault(r["destination"], []).append({**common, "relatedTableId": r["origin"], "role": "esriRelRoleDestination",
                                                     "keyField": r["destinationKey"]})
    return out


def service_definition(service_key: str, app3: dict, app2: dict, extent: dict | None) -> dict:
    """{"layers": [...], "tables": [...]} for addToDefinition. Relationships are included; callers split them out."""
    svc = app3["services"][service_key]
    caps = svc["capabilities"].replace(",ChangeTracking", "").replace(",Sync", "")
    rels = relationship_defs(svc)
    layers = []
    for spec in svc.get("layers", []):
        fields = [_field(n, t, ln, d, a, app3["domains"]) for n, t, ln, d, a in app3["fieldSets"][spec["fieldSet"]]]
        layers.append(_base(spec["id"], spec["name"], fields, caps, extent, spec["geometryType"], spec.get("attachments", False),
                            rels.get(spec["id"], [])))
    tables = []
    for spec in svc.get("tables", []):
        src = next(t for t in app2["tables"] if t["name"] == spec["app2Table"])
        # App 2 field tuple: [name, type, length, public, domain, alias]
        fields = [_field(n, t, ln, d, a, app2["domains"]) for n, t, ln, _pub, d, a in src["fields"]]
        tables.append(_base(spec["id"], spec["name"], fields, caps, None, None, False, rels.get(spec["id"], [])))
    return {"layers": layers, "tables": tables}


def split_relationships(defn: dict) -> tuple[dict, list[dict]]:
    """ArcGIS Online rejects relationships in the same addToDefinition call as the layers they reference
    (found when publishing App 2). Returns (definition without relationships, [{id, relationships}])."""
    rels = []
    out = {"layers": [], "tables": []}
    for kind in ("layers", "tables"):
        for d in defn[kind]:
            d = dict(d)
            r = d.pop("relationships", [])
            d["relationships"] = []
            out[kind].append(d)
            if r:
                rels.append({"id": d["id"], "kind": kind, "relationships": r})
    return out, rels


def create_params(service_key: str, app3: dict, extent: dict | None) -> dict:
    svc = app3["services"][service_key]
    caps = svc["capabilities"]
    p: dict[str, Any] = {
        "name": svc["serviceName"], "serviceDescription": DEMO_DESCRIPTION, "hasStaticData": False, "maxRecordCount": 2000,
        "supportedQueryFormats": "JSON", "spatialReference": app3["spatialReference"], "capabilities": caps,
        "allowGeometryUpdates": True, "units": "esriMeters",
        "syncEnabled": "Sync" in caps.split(","),
        "xssPreventionInfo": {"xssPreventionEnabled": True, "xssPreventionRule": "InputOnly", "xssInputRule": "rejectInvalid"},
    }
    if "ChangeTracking" in caps.split(","):
        p["changeTrackingInfo"] = {"enableChangeTracking": True}
    if extent:
        p["initialExtent"] = extent
    return p


EDITOR_TRACKING = {
    # Applied with updateDefinition after the layers exist; ArcGIS Online then adds CreationDate/Creator/EditDate/Editor.
    "editorTrackingInfo": {"enableEditorTracking": True, "enableOwnershipAccessControl": False, "allowOthersToQuery": True,
                           "allowOthersToUpdate": True, "allowOthersToDelete": False, "allowAnonymousToQuery": False,
                           "allowAnonymousToUpdate": False, "allowAnonymousToDelete": False},
}


def editor_tracking(service: dict) -> dict:
    """Editor tracking for one service. With appTokenAccess, rows created by others are visible and updatable for tokens
    without a user identity. Found 2026-11-29: an app token (client_credentials) counted a demo record but got no features
    back while allowAnonymousToQuery was false. Sharing still gates access: these services are never shared publicly
    (smoke test), and the public demo view has only the Create capability. Delete stays off for everyone but the owner."""
    info = dict(EDITOR_TRACKING["editorTrackingInfo"])
    if service.get("appTokenAccess"):
        info.update({"allowAnonymousToQuery": True, "allowAnonymousToUpdate": True})
    return {"editorTrackingInfo": info}


def expand_extent(extent: dict, factor: float = 0.1) -> dict:
    dx = (extent["xmax"] - extent["xmin"]) * factor
    dy = (extent["ymax"] - extent["ymin"]) * factor
    return {**extent, "xmin": extent["xmin"] - dx, "ymin": extent["ymin"] - dy, "xmax": extent["xmax"] + dx, "ymax": extent["ymax"] + dy}
