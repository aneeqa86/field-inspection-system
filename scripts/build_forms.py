"""Build, validate, render and publish the Survey123 inspection forms. Demo data.

    python scripts/build_forms.py                 # regenerate the template folders from surveys/form_source.py and lint them
    python scripts/build_forms.py --check         # CI: templates are fresh, lint passes, pyxform converts (no org access)
    python scripts/build_forms.py --render        # fill {{PLACEHOLDERS}} from content-manifest.json into surveys/<form>/build/
    python scripts/build_forms.py --publish       # render, then create/update and share the surveys (ArcGIS API for Python)

Template folders are Survey123 Connect-compatible (XLSForm + media/ + scripts/). The rendered build folders contain
org URLs and are git-ignored. Publishing uses arcgis.apps.survey123 (SurveyManager.create, Survey.publish) from
ArcGIS API for Python 2.4.x; run --publish with the ArcGIS Pro Python.

Credits: publishing a survey costs nothing beyond feature storage. No reports are generated here.
"""
from __future__ import annotations

import argparse
import csv
import io
import re
import shutil
import sys
from pathlib import Path

import _common as c

SURVEYS = c.ROOT / "surveys"
sys.path.insert(0, str(SURVEYS))
import form_source as fs  # noqa: E402

FORM_VERSION = "1.0.0"
REF_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
NON_STORED_TYPES = {"note", "begin group", "end group", "begin repeat", "end repeat"}
FUNCTION_OWNED = {"processing_status", "app2_workorder_id", "processed_on"}  # written by the webhook function, not the form
CREW_ONLY_FIELDS = {"sign_off_name", "report_requested"}  # exist in both layers; only the crew form fills them
SYSTEM_PREFIXES = ("generated_note_",)
KNOWN_PLACEHOLDERS = {"SUBMISSIONS_URL", "DEMO_SUBMIT_URL", "APP2_PIPES_PUBLIC_URL", "APP2_VALVES_PUBLIC_URL", "APP2_HYDRANTS_PUBLIC_URL"}
ESRI_TYPE_FOR = {
    "text": "esriFieldTypeString", "barcode": "esriFieldTypeString", "calculate": "esriFieldTypeString",
    "integer": "esriFieldTypeInteger", "decimal": "esriFieldTypeDouble", "date": "esriFieldTypeDate", "dateTime": "esriFieldTypeDate",
}


# ---------------------------------------------------------------- sheets

def lang_col(col: str, name: str, code: str) -> str:
    return f"{col}::{name} ({code})"


def survey_header() -> list[str]:
    out: list[str] = []
    for col in fs.SURVEY_COLUMNS:
        out += [lang_col(col, n, cd) for n, cd in fs.LANGS] if col in fs.TRANSLATED else [col]
    return out


def _schema_lengths() -> dict[str, dict[str, int]]:
    app3 = c.load_app3_schema()
    return {k: {f[0]: f[2] for f in app3["fieldSets"][k] if f[1] == "esriFieldTypeString"} for k in ("submission", "defect")}


def resolved(variant: str) -> list[fs.Row]:
    """Rows with Survey123 storage settings filled in from the layer schema (single source: config/app3-schema.json):
    notes are never stored (fieldType null), and stored string questions get the layer's field length, which
    Survey.publish requires to match (it rejects the default 255 when the layer field is shorter)."""
    from dataclasses import replace

    lengths = _schema_lengths()
    out, in_repeat = [], False
    for r in fs.rows_for(variant):
        if r.type == "begin repeat":
            in_repeat = True
        elif r.type == "end repeat":
            in_repeat = False
        if r.type == "note" and not r.name.startswith(SYSTEM_PREFIXES) and not r.field_type:
            r = replace(r, field_type=fs.NULL)
        if r.field_type != fs.NULL and not r.field_length:
            n = lengths["defect" if in_repeat else "submission"].get(r.name)
            if n and r.type.split()[0] in ("text", "barcode", "calculate", "select_one"):
                r = replace(r, field_length=str(n))
        out.append(r)
    return out


def survey_rows(variant: str) -> list[list[str]]:
    rows = []
    for r in resolved(variant):
        values = {
            "type": r.type, "name": r.name, "constraint": r.constraint, "required": r.required, "relevant": r.relevant,
            "calculation": r.calculation, "default": r.default, "readonly": r.readonly, "appearance": r.appearance,
            "choice_filter": r.choice_filter, "parameters": r.parameters, "bind::esri:fieldType": r.field_type,
            "bind::esri:fieldLength": r.field_length, "bind::esri:parameters": r.esri_parameters,
            "body::esri:style": r.extra.get("body::esri:style", ""), "body::accuracyThreshold": r.accuracy_threshold,
            "bind::esri:warning": r.warning,
        }
        keys = {"label": r.label, "hint": r.hint, "constraint_message": r.constraint_message, "bind::esri:warning_message": r.warning_message}
        row: list[str] = []
        for col in fs.SURVEY_COLUMNS:
            if col in fs.TRANSLATED:
                k = keys[col]
                row += list(fs.S[k]) if k else ["", "", ""]
            else:
                row.append(values[col])
        rows.append(row)
    return rows


CHOICE_EXTRA = ["asset_type", "components", "rank"]


def choice_header() -> list[str]:
    return ["list_name", "name"] + [lang_col("label", n, cd) for n, cd in fs.LANGS] + CHOICE_EXTRA


def choice_rows(variant: str) -> list[list[str]]:
    used = used_lists(variant)
    out = []
    for list_name, items in fs.C.items():
        if list_name not in used:
            continue
        for name, labels, extra in items:
            out.append([list_name, name, *labels] + [extra.get(k, "") for k in CHOICE_EXTRA])
    return out


def settings_rows(form_key: str) -> list[list[str]]:
    f = fs.FORMS[form_key]
    header = ["form_title", "form_id", "instance_name", "submission_url", "default_language", "version", "style"]
    return [header, [f["title"], f["form_id"], "concat(${asset_id}, ' ', ${result}, ' ', format-date(${inspected_on}, '%Y-%m-%d'))",
                     f["submission_url"], fs.DEFAULT_LANGUAGE, FORM_VERSION, "pages"]]


def used_lists(variant: str) -> set[str]:
    return {r.type.split()[1] for r in fs.rows_for(variant) if r.type.startswith(("select_one ", "select_multiple "))}


def sheets_for(form_key: str) -> dict[str, list[list[str]]]:
    variant = fs.FORMS[form_key]["variant"]
    return {
        "survey": [survey_header()] + survey_rows(variant),
        "choices": [choice_header()] + choice_rows(variant),
        "settings": settings_rows(form_key),
    }


def defect_rules_csv() -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(fs.DEFECT_RULES)
    return buf.getvalue()


# ---------------------------------------------------------------- xlsx

def write_xlsx(sheets: dict[str, list[list[str]]], path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.worksheet.properties import WorksheetProperties

    wb = Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for row in rows:
            ws.append([v if v != "" else None for v in row])
        for cell in ws[1]:
            cell.font = Font(bold=True)
        ws.freeze_panes = "C2" if title == "survey" else "A2"
        ws.sheet_properties = WorksheetProperties()
    wb.properties.creator = "Field Inspection System build_forms.py"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def read_xlsx(path: Path) -> dict[str, list[list[str]]]:
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True, data_only=True)
    out = {}
    for ws in wb.worksheets:
        out[ws.title] = [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]
    return out


def template_dir(form_key: str) -> Path:
    return SURVEYS / form_key


def template_path(form_key: str) -> Path:
    return template_dir(form_key) / f"{form_key}.xlsx"


def write_template(form_key: str) -> Path:
    d = template_dir(form_key)
    write_xlsx(sheets_for(form_key), template_path(form_key))
    (d / "media").mkdir(parents=True, exist_ok=True)
    (d / "media" / "defect_rules.csv").write_text(defect_rules_csv(), encoding="utf-8", newline="\n")
    if fs.FORMS[form_key]["variant"] == "demo":
        # The public form has no custom JavaScript (not supported for public surveys).
        shutil.rmtree(d / "scripts", ignore_errors=True)
    XPATH_FIXTURE.write_text(xpath_fixture(), encoding="utf-8", newline="\n")
    return template_path(form_key)


# ---------------------------------------------------------------- lint (Survey123-aware, offline)

def lint(form_key: str) -> list[str]:
    """Returns problems; empty means OK. Checks what pyxform cannot see: Survey123 extensions, the layer schema,
    translations, cascades, JS and CSV references, and placeholders."""
    variant = fs.FORMS[form_key]["variant"]
    rows = resolved(variant)
    app3 = c.load_app3_schema()
    sub_fields = {f[0]: f for f in app3["fieldSets"]["submission"]}
    defect_fields = {f[0]: f for f in app3["fieldSets"]["defect"]}
    problems: list[str] = []
    names: dict[str, Row] = {}
    stack: list[str] = []
    in_repeat = False
    stored_parent: set[str] = set()
    stored_child: set[str] = set()

    for r in rows:
        if r.type.startswith("end "):
            if not stack:
                problems.append(f"{r.name}: '{r.type}' without a matching begin")
            else:
                kind = stack.pop()
                if kind != r.type.split()[1]:
                    problems.append(f"{r.name}: '{r.type}' closes a {kind}")
                if kind == "repeat":
                    in_repeat = False
            continue
        if r.type.startswith("begin "):
            stack.append(r.type.split()[1])
            if r.type == "begin repeat":
                if in_repeat:
                    problems.append(f"{r.name}: nested repeats are not used in this form")
                in_repeat = True
                if r.name != app3["services"]["inspections"]["layers"][1]["name"]:
                    problems.append(f"{r.name}: repeat name must match the related layer name")
        if r.name in names:
            problems.append(f"{r.name}: duplicate question name in the {variant} form")
        names[r.name] = r
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", r.name):
            problems.append(f"{r.name}: invalid name")
        # translations
        for attr in ("label", "hint", "constraint_message", "warning_message"):
            key = getattr(r, attr)
            if key is None:
                continue
            if key not in fs.S:
                problems.append(f"{r.name}: {attr} key {key!r} missing from strings")
            elif any(not s.strip() for s in fs.S[key]):
                problems.append(f"{r.name}: {attr} {key!r} missing a translation")
        if r.type not in ("calculate",) and r.type not in NON_STORED_TYPES - {"note"} and r.type != "note" and not r.label:
            problems.append(f"{r.name}: visible question without a label")
        if r.constraint and not r.constraint_message:
            problems.append(f"{r.name}: constraint without a translated constraint_message")
        if r.warning and not r.warning_message:
            problems.append(f"{r.name}: esri:warning without a warning message")
        # choices
        if r.type.startswith(("select_one ", "select_multiple ")):
            lst = r.type.split()[1]
            if lst not in fs.C:
                problems.append(f"{r.name}: choice list {lst!r} not defined")
            elif r.choice_filter:
                cols = set().union(*[set(x[2]) for x in fs.C[lst]])
                for token in re.findall(r"(?<![\$\{\w])([a-z_]+)(?=\s*(?:=|<=|>=|<|>|,))", r.choice_filter):
                    if token not in cols and token not in ("contains",):
                        problems.append(f"{r.name}: choice_filter column {token!r} not on list {lst!r}")
        # stored fields vs the layer schema
        stored = r.type not in NON_STORED_TYPES and r.field_type != fs.NULL and not r.name.startswith(SYSTEM_PREFIXES) \
            and not (r.type == "image" and r.appearance == "signature")
        if r.type in ("image", "audio", "file"):
            stored = False  # attachments, not fields
        if r.type == "geopoint":
            stored = False  # geometry
        if stored:
            target = defect_fields if in_repeat else sub_fields
            (stored_child if in_repeat else stored_parent).add(r.name)
            if r.name not in target:
                problems.append(f"{r.name}: no field '{r.name}' in the {'defects' if in_repeat else 'submissions'} layer schema")
            else:
                _n, ftype, flen, _d, _a = target[r.name]
                base = r.type.split()[0]
                want = r.field_type or ("esriFieldTypeString" if base in ("select_one", "select_multiple") else ESRI_TYPE_FOR.get(base))
                if want and want != ftype and not (want == "esriFieldTypeInteger" and ftype == "esriFieldTypeSmallInteger"):
                    problems.append(f"{r.name}: form type {want} does not match layer type {ftype}")
                if ftype == "esriFieldTypeString" and r.field_length and int(r.field_length) != flen:
                    problems.append(f"{r.name}: fieldLength {r.field_length} != layer length {flen}")
    if stack:
        problems.append(f"unclosed {stack}")
    # every form-owned layer field is filled by the form
    expected_parent = set(sub_fields) - FUNCTION_OWNED - (CREW_ONLY_FIELDS if variant == "demo" else set())
    for missing in sorted(expected_parent - stored_parent):
        problems.append(f"layer field {missing!r} is not written by the {variant} form")
    for missing in sorted(set(defect_fields) - {"parentglobalid"} - stored_child):
        problems.append(f"defects field {missing!r} is not written by the {variant} form")
    # references
    for r in rows:
        for col in ("relevant", "constraint", "calculation", "default", "readonly", "choice_filter", "appearance", "warning"):
            for ref in REF_RE.findall(getattr(r, col)):
                if ref not in names:
                    problems.append(f"{r.name}: {col} references unknown ${{{ref}}}")
        if r.label:
            for s in fs.S[r.label]:
                for ref in REF_RE.findall(s):
                    if ref not in names:
                        problems.append(f"{r.name}: label references unknown ${{{ref}}}")
    # javascript
    js_file = SURVEYS / "inspection" / "scripts" / "condition_score.js"
    js = js_file.read_text(encoding="utf-8")
    for r in rows:
        for fn in re.findall(r'pulldata\("@javascript",\s*"condition_score\.js",\s*"(\w+)"', r.calculation):
            if variant == "demo":
                problems.append(f"{r.name}: custom JavaScript is not supported in public surveys")
            if not re.search(rf"\bfunction {fn}\(", js):
                problems.append(f"{r.name}: function {fn} not found in condition_score.js")
    # csv pulldata
    header = fs.DEFECT_RULES[0]
    for r in rows:
        for _file, col, key in re.findall(r"pulldata\('(\w+)',\s*'(\w+)',\s*'(\w+)'", r.calculation):
            if col not in header or key not in header:
                problems.append(f"{r.name}: pulldata CSV column not in defect_rules.csv")
    # cascades: every component has at least one defect; component codes are not substrings of each other
    comps = [n for n, _l, _e in fs.C["component"]]
    for comp in comps:
        if not any(comp in e.get("components", "").split() for _n, _l, e in fs.C["defect"]):
            problems.append(f"component {comp} has no defect types")
        if any(comp != o and comp in o for o in comps):
            problems.append(f"component code {comp} is a substring of another (breaks contains() filter)")
    for _n, _l, e in fs.C["defect"]:
        for comp in e["components"].split():
            if comp not in comps:
                problems.append(f"defect list references unknown component {comp}")
    if {d for d, *_ in fs.DEFECT_RULES[1:]} != {n for n, _l, _e in fs.C["defect"]}:
        problems.append("defect_rules.csv codes differ from the defect choice list")
    # placeholders
    text = "\n".join("\t".join(x) for sheet in sheets_for(form_key).values() for x in sheet)
    unknown = c.placeholders_in(text) - KNOWN_PLACEHOLDERS
    if unknown:
        problems.append(f"unknown placeholders {sorted(unknown)}")
    # choice labels translated
    for lst, items in fs.C.items():
        for name, labels, _e in items:
            if len(labels) != 3 or any(not s.strip() for s in labels):
                problems.append(f"choice {lst}/{name} missing a translation")
    return problems


Row = fs.Row


def pyxform_check(xlsx: Path) -> list[str]:
    """Convert with pyxform (no ODK Validate/Java). Survey123-only columns (esri:*, body::accuracyThreshold) are
    stripped first because pyxform does not know them; everything else (syntax, references, choices) is checked."""
    try:
        from pyxform.xls2xform import convert
    except ImportError:
        return ["pyxform not installed (pip install -r requirements-dev.txt)"]
    sheets = read_xlsx(xlsx)
    drop = {i for i, h in enumerate(sheets["survey"][0]) if "esri:" in h or h == "body::accuracyThreshold"}
    survey = [[v for i, v in enumerate(row) if i not in drop] for row in sheets["survey"]]
    # pyxform does not know Survey123's search() appearance or @layer/@json/@javascript/@property/@geopoint pulldata
    # forms; they are valid XPath function calls, so they pass. The `barcode` type is standard XLSForm.
    tmp = xlsx.parent / f".pyxform-{xlsx.stem}.xlsx"
    try:
        write_xlsx({"survey": survey, "choices": sheets["choices"], "settings": sheets["settings"]}, tmp)
        warnings: list[str] = []
        convert(xlsform=str(tmp), validate=False, warnings=warnings)
        for w in warnings:
            print(f"  pyxform note ({xlsx.stem}): {w}")
        return []
    except Exception as e:  # pyxform raises PyXFormError with a readable message
        return [f"pyxform: {e}"]
    finally:
        tmp.unlink(missing_ok=True)


XPATH_FIXTURE = c.ROOT / "tests" / "fixtures-xpath.json"


def xpath_fixture() -> str:
    """The demo form's scoring formulas, for tests/xpath-parity.test.ts (same strings as the XLSForm)."""
    import json

    return json.dumps({"xpath": fs.XPATH, "result": fs.RESULT, "priority": fs.PRIORITY}, indent=2) + "\n"


def check_fresh(form_key: str) -> list[str]:
    if not XPATH_FIXTURE.exists() or XPATH_FIXTURE.read_text(encoding="utf-8") != xpath_fixture():
        return [f"{XPATH_FIXTURE.relative_to(c.ROOT)} is stale; run python scripts/build_forms.py"]
    p = template_path(form_key)
    if not p.exists():
        return [f"{p.relative_to(c.ROOT)} missing; run python scripts/build_forms.py"]
    if read_xlsx(p) != {k: [list(r) for r in v] for k, v in sheets_for(form_key).items()}:
        return [f"{p.relative_to(c.ROOT)} is stale; run python scripts/build_forms.py and commit"]
    media = template_dir(form_key) / "media" / "defect_rules.csv"
    if not media.exists() or media.read_text(encoding="utf-8") != defect_rules_csv():
        return [f"{media.relative_to(c.ROOT)} is stale"]
    return []


# ---------------------------------------------------------------- render and publish

def render(form_key: str, manifest: dict) -> Path:
    values = c.placeholder_values(manifest)
    out = template_dir(form_key) / "build" / form_key
    shutil.rmtree(out, ignore_errors=True)
    sheets = sheets_for(form_key)
    rendered = {k: [[c.render_placeholders(v, values) for v in row] for row in rows] for k, rows in sheets.items()}
    write_xlsx(rendered, out / f"{form_key}.xlsx")
    shutil.copytree(template_dir(form_key) / "media", out / "media")
    if (template_dir(form_key) / "scripts").exists():
        shutil.copytree(template_dir(form_key) / "scripts", out / "scripts")
    left = c.placeholders_in("\n".join(v for rows in rendered.values() for row in rows for v in row))
    if left:
        sys.exit(f"{form_key}: unrendered placeholders {left}")
    print(f"Rendered {out.relative_to(c.ROOT)}")
    return out


SURVEY_INFO = {
    # Inbox: open follow-ups, editable from the field app (ArcGIS API for Python Survey.publish docstring: info/queryInfo).
    # Key names confirmed against the .info the API writes (applySpatialFilter, copyEnabled, editEnabled, mode, viewEnabled, where).
    "inspection": {"queryInfo": {"mode": "manual", "where": "follow_up_status = 'OPEN'", "editEnabled": True, "copyEnabled": False,
                                 "applySpatialFilter": False}},
    "inspection-demo": {},
}
MANIFEST_KEY = {"inspection": "crewSurvey", "inspection-demo": "demoSurvey"}
TARGET_KEY = {"inspection": "inspections", "inspection-demo": "inspectionsDemoView"}


class _SubmissionItemIdPatch:
    """ArcGIS API for Python 2.4.2 bug workaround (found 2026-11-29): Survey.publish resolves a submission_url survey with
    Item(gis, submission_url.split("/")[-1]), so a feature service URL (".../FeatureServer", what Survey123 expects in the
    form) never resolves. While publishing, report the URL with the target item ID appended; the form keeps the real URL."""

    def __init__(self, item_id: str):
        self.item_id = item_id

    def __enter__(self):
        import arcgis.apps.survey123._survey as s123

        self.mod, self.orig = s123, s123._identify_sub_url
        item_id, orig = self.item_id, self.orig

        def patched(xml):
            sub, url, parent = orig(xml)
            return (sub, f"{url.rstrip('/')}/{item_id}" if sub and url else url, parent)

        s123._identify_sub_url = patched
        return self

    def __exit__(self, *exc):
        self.mod._identify_sub_url = self.orig
        return False


def publish(gis, form_key: str, manifest: dict, folder_out: Path) -> None:
    from arcgis.apps.survey123 import SurveyManager

    f = fs.FORMS[form_key]
    target = manifest["items"][TARGET_KEY[form_key]]
    sm = SurveyManager(gis)
    key = MANIFEST_KEY[form_key]
    ref = manifest.get("items", {}).get(key)
    survey = sm.get(ref["id"]) if ref and gis.content.get(ref["id"]) is not None else None
    if survey is None:
        # Reuse a form item with this title (e.g. left by an earlier interrupted run) rather than creating another.
        me = gis.users.me.username
        hits = sorted([i for i in gis.content.search(f'title:"{f["title"]}" AND owner:{me}', item_type="Form", max_items=20)
                       if i.title == f["title"]], key=lambda i: i.created)
        if hits:
            survey = sm.get(hits[0].id)
            if len(hits) > 1:
                print(f"  note: {len(hits) - 1} more form item(s) titled {f['title']!r}; delete the newer ones in ArcGIS Online")
    if survey is None:
        print(f"Creating survey {f['title']}")
        survey = sm.create(title=f["title"], folder=c.FOLDER, tags=f"{c.APP_TAG},survey123,inspection,demo data",
                           summary=f"{f['title']}. Demo data.")
    print(f"Publishing {form_key} (schema changes off: the layer is owned by publish_content.py)")
    with _SubmissionItemIdPatch(target["id"]):
        survey = survey.publish(
            xlsform=str(folder_out / f"{form_key}.xlsx"), info=SURVEY_INFO[form_key] or None,
            media=str(folder_out / "media"), scripts=str(folder_out / "scripts") if (folder_out / "scripts").exists() else None,
            create_web_form=True, create_web_map=False, schema_changes=False,
            summary=f"{f['title']}. Demo data.", description=f"<p>{c.DEMO_NOTICE}</p>", tags=f"{c.APP_TAG},survey123,inspection,demo data",
        )
    item = survey._si  # the form item (Survey keeps it as _si in 2.4.x)
    service = gis.content.get(target["id"])
    if service is not None and not any(r.id == service.id for r in item.related_items("Survey2Service", "forward")):
        item.add_relationship(service, "Survey2Service")
        print("  linked form to its feature layer (Survey2Service)")
    sm_share = item.sharing
    if f["variant"] == "demo":
        sm_share.sharing_level = "EVERYONE"
    else:
        sm_share.sharing_level = "PRIVATE"
        for gkey in ("crew", "app2Inspectors", "app2Supervisors"):
            g = gis.groups.get(manifest["groups"][gkey]["id"])
            if g is not None:
                sm_share.groups.add(g)
    manifest["items"][key] = c.item_ref(item)
    print(f"  {item.title}: published and shared ({'everyone' if f['variant'] == 'demo' else 'crew groups'})")


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_auth_args(ap)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--render", action="store_true")
    mode.add_argument("--publish", action="store_true")
    ap.add_argument("--form", choices=list(fs.FORMS), action="append", help="limit to one form (repeatable)")
    args = ap.parse_args()
    forms = args.form or list(fs.FORMS)
    problems: list[str] = []
    org_mode = args.render or args.publish
    for key in forms:
        if args.check or org_mode:
            problems += [f"{key}: {p}" for p in check_fresh(key)]
        else:
            write_template(key)
            print(f"Wrote {template_path(key).relative_to(c.ROOT)}")
        problems += [f"{key}: {p}" for p in lint(key)]
        px = pyxform_check(template_path(key))
        if org_mode and px and px[0].startswith("pyxform not installed"):
            # The ArcGIS Pro Python has no pyxform; CI and the dev venv run that check on every push.
            print(f"  {key}: pyxform not in this Python, skipped (CI runs it)")
            px = []
        problems += [f"{key}: {p}" for p in px]
    if problems:
        print("\n".join(problems), file=sys.stderr)
        print(f"{len(problems)} problem(s).", file=sys.stderr)
        return 1
    print(f"OK: {', '.join(forms)} lint and pyxform checks passed.")
    if args.render or args.publish:
        manifest = c.require_manifest(args.manifest, "app2PublicView", "inspections", "inspectionsDemoView")
        outs = {key: render(key, manifest) for key in forms}
        if args.publish:
            gis = c.connect(args.auth, args.portal)
            for key in forms:
                publish(gis, key, manifest, outs[key])
                c.write_manifest(manifest, args.manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
