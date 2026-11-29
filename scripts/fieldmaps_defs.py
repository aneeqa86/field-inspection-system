"""Pure builders for the Field Maps web map: layers, Arcade renderers, pop-ups with a Survey123 launch link,
Field Maps smart forms (formInfo) and offline settings. Demo data.

No arcgis import here; tests_py/test_fieldmaps.py checks the JSON without a portal. Every ID and URL comes from the
content manifest at build time, nothing is hard-coded.

Web map JSON property names follow the ArcGIS web map specification (operationalLayers, popupInfo.popupElements,
formInfo.formElements, expressionInfos, applicationProperties.offline). The Survey123 launch URL follows
doc.esri.com "Launch the field app" (arcgis-survey123://?itemID=...&field:<question>={field}&callback=...).
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import _common as c

ARCADE = c.ROOT / "fieldmaps" / "arcade"
INTERVALS = {"Pipes": 1826, "Valves": 730, "Hydrants": 365}  # App 2's illustrative inspection intervals, days
ASSET_CLASSES = [("Overdue, high risk", "#B3261E"), ("High risk", "#E8710A"), ("Overdue", "#7B3FB8"), ("Up to date", "#2E7D32")]
SUBMISSION_CLASSES = [("Follow-up overdue", "#B3261E"), ("Failed", "#E8710A"), ("Follow-up open", "#F2B705"), ("Passed", "#2E7D32")]
SEVERITY_CLASSES = [("CRITICAL", "Critical", "#B3261E"), ("HIGH", "High", "#E8710A"), ("MEDIUM", "Medium", "#F2B705"), ("LOW", "Low", "#6B8E23")]
ASSET_POPUP_FIELDS = {
    "Pipes": [("asset_id", "Asset ID"), ("material", "Material"), ("diameter_mm", "Diameter (mm)"), ("install_year", "Install year"),
              ("pressure_zone", "Pressure zone"), ("street_name", "Street"), ("risk_band", "Risk band"), ("last_inspected_on", "Last inspected")],
    "Valves": [("asset_id", "Asset ID"), ("valve_type", "Valve type"), ("diameter_mm", "Diameter (mm)"), ("install_year", "Install year"),
               ("pressure_zone", "Pressure zone"), ("normal_position", "Normal position"), ("condition_score", "Condition"),
               ("risk_band", "Risk band"), ("last_inspected_on", "Last inspected")],
    "Hydrants": [("asset_id", "Asset ID"), ("hydrant_type", "Hydrant type"), ("diameter_mm", "Diameter (mm)"), ("install_year", "Install year"),
                 ("pressure_zone", "Pressure zone"), ("flow_lps", "Flow (l/s)"), ("condition_score", "Condition"),
                 ("risk_band", "Risk band"), ("last_inspected_on", "Last inspected")],
}
SR = {"wkid": 102100, "latestWkid": 3857}


def read_arcade(name: str, **tokens: Any) -> str:
    src = (ARCADE / name).read_text(encoding="utf-8").replace("\r\n", "\n")
    for k, v in tokens.items():
        src = src.replace(f"__{k}__", str(v))
    if re.search(r"__[A-Z_]+__", src):
        raise ValueError(f"{name}: unreplaced token")
    # Drop full-line comments and blank lines to keep the web map JSON small.
    return "\n".join(line for line in src.split("\n") if line.strip() and not line.strip().startswith("//"))


def arcade_classes(name: str) -> list[str]:
    """String literals an Arcade renderer returns (so tests can check every class has a symbol)."""
    src = (ARCADE / name).read_text(encoding="utf-8")
    return re.findall(r"return '([^']+)';", src)


def _rgba(hexcolor: str, a: int = 255) -> list[int]:
    h = hexcolor.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)] + [a]


def _symbol(geometry: str, color: str, size: float = 7) -> dict:
    if geometry == "esriGeometryPolyline":
        return {"type": "esriSLS", "style": "esriSLSSolid", "color": _rgba(color), "width": 2}
    return {"type": "esriSMS", "style": "esriSMSCircle", "color": _rgba(color), "size": size,
            "outline": {"type": "esriSLS", "style": "esriSLSSolid", "color": [255, 255, 255, 230], "width": 1}}


def class_renderer(geometry: str, expression: str, title: str, classes: list[tuple[str, str]]) -> dict:
    return {
        "type": "uniqueValue", "valueExpression": expression, "valueExpressionTitle": title,
        "uniqueValueInfos": [{"value": v, "label": v, "symbol": _symbol(geometry, col)} for v, col in classes],
        "defaultSymbol": _symbol(geometry, "#9E9E9E"), "defaultLabel": "Other",
    }


def survey_links(form_item_id: str, field_name: str = "asset_id") -> str:
    """HTML for the pop-up: open the crew form in the field app (pre-filled, returns to Field Maps) or in a browser."""
    app = (f"arcgis-survey123://?itemID={form_item_id}&field:{field_name}={{{field_name}}}"
           f"&callback=https://fieldmaps.arcgis.app")
    web = f"https://survey123.arcgis.com/share/{form_item_id}?field:{field_name}={{{field_name}}}"
    return (f'<p><a href="{app}"><b>Inspect in Survey123</b></a> (field app, returns to Field Maps)</p>'
            f'<p><a href="{web}" target="_blank">Open the form in a browser</a></p>')


def asset_layer(name: str, layer_url: str, item_id: str, form_item_id: str) -> dict:
    geometry = "esriGeometryPolyline" if name == "Pipes" else "esriGeometryPoint"
    interval = INTERVALS[name]
    fields = ASSET_POPUP_FIELDS[name]
    renderer_expr = read_arcade("asset-status-renderer.arcade", INTERVAL_DAYS=interval)
    popup_expr = read_arcade("asset-inspection-popup.arcade", INTERVAL_DAYS=interval)
    return {
        "id": f"app2-{name.lower()}", "title": name, "url": layer_url, "itemId": item_id, "layerType": "ArcGISFeatureLayer",
        "visibility": True, "opacity": 1,
        # Read-only in this map: crews inspect App 2 assets through Survey123, they do not edit them here.
        "capabilities": "Query",
        "layerDefinition": {
            "definitionExpression": "status = 'IN_SERVICE'",
            "drawingInfo": {"renderer": class_renderer(geometry, renderer_expr, "Inspection status", ASSET_CLASSES)},
        },
        "popupInfo": {
            "title": f"{name[:-1]} {{asset_id}}",
            "popupElements": [
                {"type": "expression", "expressionInfo": {"title": "Inspection status", "returnType": "dictionary", "expression": popup_expr}},
                {"type": "fields", "fieldInfos": [{"fieldName": n, "label": a, "visible": True} for n, a in fields]},
                {"type": "text", "text": survey_links(form_item_id)},
            ],
            "fieldInfos": [{"fieldName": n, "label": a, "visible": True,
                            **({"format": {"dateFormat": "shortDate"}} if n.endswith("_on") else {})} for n, a in fields],
            "outFields": ["*"],
        },
    }


def _expr(name: str, title: str, expression: str, return_type: str = "boolean") -> dict:
    return {"name": f"expr/{name}", "title": title, "expression": expression, "returnType": return_type}


def submission_form() -> dict:
    """Field Maps form for editing an existing submission (closing follow-ups). New inspections use Survey123."""
    exprs = [
        _expr("follow-up-visible", "Follow-up needed", "$feature.follow_up_required == 'yes'"),
        _expr("follow-up-required", "Follow-up needs a due date", "$feature.follow_up_required == 'yes'"),
        _expr("is-failed", "Failed inspection", "$feature.result == 'FAIL'"),
        _expr("days-to-due", "Days until follow-up due",
              "IIf(IsEmpty($feature.follow_up_due), null, Round(DateDiff($feature.follow_up_due, Now(), 'days'), 0))", "number"),
        _expr("never", "Read-only", "false"),
    ]

    def field(name: str, label: str, **kw: Any) -> dict:
        return {"type": "field", "fieldName": name, "label": label, **kw}

    ro = {"editableExpression": "expr/never"}
    elements = [
        {"type": "group", "label": "Asset and result", "initialState": "expanded", "formElements": [
            field("asset_id", "Asset ID", **ro), field("asset_type", "Asset type", **ro), field("inspected_on", "Inspected on", **ro),
            field("condition_score", "Condition score (1-5)", **ro), field("result", "Result", **ro),
            field("priority", "Suggested priority", **ro, visibilityExpression="expr/is-failed"),
            field("defect_codes", "Defects", **ro), field("app2_workorder_id", "Work order (App 2)", **ro),
        ]},
        {"type": "group", "label": "Follow-up", "initialState": "expanded", "formElements": [
            field("follow_up_required", "Follow-up required"),
            field("follow_up_due", "Follow-up due", visibilityExpression="expr/follow-up-visible", requiredExpression="expr/follow-up-required"),
            field("follow_up_status", "Follow-up status", visibilityExpression="expr/follow-up-visible"),
            field("notes", "Notes"),
        ]},
    ]
    return {"title": "Inspection (demo data)", "formElements": elements, "expressionInfos": exprs}


def quick_report_form() -> dict:
    exprs = [
        _expr("reported-by", "Signed-in user", "var u = GetUser($layer); return IIf(IsEmpty(u), null, u.username);", "string"),
        _expr("reported-on", "Now", "IIf(IsEmpty($feature.reported_on), Now(), $feature.reported_on)", "date"),
        _expr("nearest-asset", "Nearest valve or hydrant (30 m)", read_arcade("form-nearest-asset.arcade"), "string"),
        _expr("never", "Read-only", "false"),
    ]
    return {"title": "Quick report (demo data)", "formElements": [
        {"type": "field", "fieldName": "report_type", "label": "What did you find?"},
        {"type": "field", "fieldName": "severity", "label": "Severity"},
        {"type": "field", "fieldName": "asset_id", "label": "Nearest asset ID", "valueExpression": "expr/nearest-asset"},
        {"type": "field", "fieldName": "note", "label": "Note"},
        {"type": "field", "fieldName": "reported_by", "label": "Reported by", "valueExpression": "expr/reported-by", "editableExpression": "expr/never"},
        {"type": "field", "fieldName": "reported_on", "label": "Reported on", "valueExpression": "expr/reported-on", "editableExpression": "expr/never"},
    ], "expressionInfos": exprs}


def app3_layers(manifest: dict) -> list[dict]:
    items = manifest["items"]
    sub_url = c.layer_url(manifest, "inspections", 0)
    sub_expr = read_arcade("submission-renderer.arcade")
    sev_renderer = {"type": "uniqueValue", "field1": "severity",
                    "uniqueValueInfos": [{"value": v, "label": lbl, "symbol": _symbol("esriGeometryPoint", col, 6)} for v, lbl, col in SEVERITY_CLASSES],
                    "defaultSymbol": _symbol("esriGeometryPoint", "#9E9E9E", 6), "defaultLabel": "Other"}
    return [
        {"id": "app3-submissions", "title": "Inspections", "url": sub_url, "itemId": items["inspections"]["id"],
         "layerType": "ArcGISFeatureLayer", "visibility": True, "opacity": 1, "capabilities": "Query,Update",
         "layerDefinition": {"drawingInfo": {"renderer": class_renderer("esriGeometryPoint", sub_expr, "Inspection status", SUBMISSION_CLASSES)}},
         "formInfo": submission_form(),
         "popupInfo": {"title": "Inspection {asset_id} ({result})", "popupElements": [
             {"type": "fields", "fieldInfos": [{"fieldName": n, "label": n.replace("_", " ").capitalize(), "visible": True}
                                               for n in ("asset_id", "inspected_on", "inspector", "condition_score", "result", "priority",
                                                         "defect_codes", "follow_up_status", "follow_up_due", "app2_workorder_id")]},
             {"type": "relationship", "relationshipId": 0, "title": "Defects", "displayCount": 5, "displayType": "list"},
             {"type": "attachments", "displayType": "preview", "title": "Photos"},
         ], "outFields": ["*"]}},
        {"id": "app3-defects", "title": "Defects", "url": c.layer_url(manifest, "inspections", 1), "itemId": items["inspections"]["id"],
         "layerType": "ArcGISFeatureLayer", "visibility": True, "opacity": 1, "capabilities": "Query",
         "layerDefinition": {"drawingInfo": {"renderer": sev_renderer}},
         "popupInfo": {"title": "{defect_type} ({severity})", "popupElements": [
             {"type": "fields", "fieldInfos": [{"fieldName": n, "label": n.replace("_", " ").capitalize(), "visible": True}
                                               for n in ("defect_component", "defect_type", "severity", "defect_note")]},
             {"type": "attachments", "displayType": "preview", "title": "Photo"}], "outFields": ["*"]}},
        {"id": "app3-quick-reports", "title": "Quick reports", "url": c.layer_url(manifest, "quickReports", 0),
         "itemId": items["quickReports"]["id"], "layerType": "ArcGISFeatureLayer", "visibility": True, "opacity": 1,
         "capabilities": "Create,Query,Update", "formInfo": quick_report_form(),
         "layerDefinition": {"drawingInfo": {"renderer": sev_renderer}},
         "popupInfo": {"title": "{report_type} ({severity})", "popupElements": [
             {"type": "fields", "fieldInfos": [{"fieldName": n, "label": n.replace("_", " ").capitalize(), "visible": True}
                                               for n in ("report_type", "severity", "asset_id", "note", "reported_by", "reported_on")]},
             {"type": "attachments", "displayType": "preview", "title": "Photo"}], "outFields": ["*"]}},
    ]


def build_webmap(manifest: dict, form_item_id: str, basemap: dict | None, bookmarks: list[dict]) -> dict:
    items = manifest["items"]
    app2 = items["app2EditService"]
    layers = [asset_layer(n, c.layer_url(manifest, "app2EditService", c.APP2_LAYERS[n]), app2["id"], form_item_id)
              for n in ("Pipes", "Valves", "Hydrants")]
    layers += app3_layers(manifest)
    return {
        "operationalLayers": layers,
        "baseMap": basemap or {"title": "Topographic", "baseMapLayers": [{"id": "World_Topo", "layerType": "ArcGISTiledMapServiceLayer",
                                                                            "url": "https://services.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer",
                                                                            "visibility": True, "opacity": 1, "title": "World Topographic Map"}]},
        "spatialReference": SR,
        "version": "2.31",
        "authoringApp": "field-inspection-system build_fieldmaps.py",
        "authoringAppVersion": "1.0.0",
        "initialState": {"viewpoint": {"targetGeometry": manifest["extent"]}},
        "bookmarks": bookmarks,
        "applicationProperties": {
            "viewing": {"search": {"enabled": True, "disablePlaceFinder": True, "hintText": "Asset ID, e.g. VALV-000123",
                                   "layers": [{"id": f"app2-{n.lower()}", "field": {"name": "asset_id", "exactMatch": False,
                                                                                   "type": "esriFieldTypeString"}}
                                              for n in ("Pipes", "Valves", "Hydrants")]}},
            # Offline: edited layers download features (no attachments, to keep packages small) and upload photos on sync.
            "offline": {"editableLayers": {"download": "features", "sync": "syncFeaturesUploadAttachments"},
                        "readonlyLayers": {"downloadAttachments": False}},
        },
    }


def zone_bookmarks(zones: list[dict]) -> list[dict]:
    """One bookmark per App 2 pressure zone; the offline map area uses one of them as its extent."""
    return [{"name": f"{z['zone_code']} {z['zone_name']}", "extent": {**z["extent"], "spatialReference": SR}} for z in zones]


def offline_area_title(zone_code: str) -> str:
    return f"Field Inspection - {zone_code} (demo data)"


def path_of(name: str) -> Path:
    return ARCADE / name
