"""XLSForm structure and translation completeness (no org, no Connect)."""
from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "surveys"))

import build_forms as bf  # noqa: E402
import form_source as fs  # noqa: E402

FORMS = list(fs.FORMS)


@pytest.mark.parametrize("form", FORMS)
def test_lint_clean(form):
    assert bf.lint(form) == []


@pytest.mark.parametrize("form", FORMS)
def test_templates_fresh(form):
    assert bf.check_fresh(form) == []


def test_every_string_has_all_three_languages():
    for key, values in fs.S.items():
        assert len(values) == len(fs.LANGS) == 3, key
        assert all(v.strip() for v in values), f"{key} has an empty translation"


def test_every_choice_label_has_all_three_languages():
    for lst, items in fs.C.items():
        for name, labels, _extra in items:
            assert len(labels) == 3 and all(x.strip() for x in labels), f"{lst}/{name}"


def test_translations_are_not_english_copies():
    # Field references in search() lists are the only allowed identical values.
    for key, (en, ar, ur) in fs.S.items():
        assert ar != en and ur != en, key
    for lst, items in fs.C.items():
        if lst.endswith("_lookup"):
            continue
        for name, (en, ar, ur), _e in items:
            assert ar != en and ur != en, f"{lst}/{name}"


def test_arabic_and_urdu_use_their_scripts():
    arabic_block = range(0x0600, 0x06FF + 1)
    for key, (_en, ar, ur) in fs.S.items():
        assert any(ord(ch) in arabic_block for ch in ar), key
        assert any(ord(ch) in arabic_block for ch in ur), key


def test_placeholders_survive_translation():
    import re

    for key, values in fs.S.items():
        refs = [sorted(re.findall(r"\$\{\w+\}", v)) for v in values]
        assert refs[0] == refs[1] == refs[2], f"{key}: ${{}} references differ between languages"


def test_xlsx_has_language_columns_for_every_translated_column():
    sheets = bf.read_xlsx(bf.template_path("inspection"))
    header = sheets["survey"][0]
    for col in fs.TRANSLATED:
        for name, code in fs.LANGS:
            assert f"{col}::{name} ({code})" in header
    assert sheets["settings"][1][4] == fs.DEFAULT_LANGUAGE


def test_template_rows_have_full_translations():
    """Read back the committed XLSX: every non-empty English cell has Arabic and Urdu neighbours."""
    for form in FORMS:
        sheets = bf.read_xlsx(bf.template_path(form))
        for sheet in ("survey", "choices"):
            header, *rows = sheets[sheet]
            en_cols = [i for i, h in enumerate(header) if h.endswith("::English (en)")]
            for row in rows:
                for i in en_cols:
                    if row[i]:
                        assert row[i + 1] and row[i + 2], f"{form}/{sheet}: {row[1]} {header[i]}"


def test_demo_form_has_no_javascript_search_or_signature():
    rows = fs.rows_for("demo")
    text = " ".join(r.calculation + r.appearance for r in rows)
    assert "@javascript" not in text
    assert "search(" not in text
    assert not any(r.appearance == "signature" for r in rows)
    assert not (ROOT / "surveys" / "inspection-demo" / "scripts").exists()


def test_crew_form_scores_with_shared_js():
    calc = {r.name: r.calculation for r in fs.rows_for("crew")}
    assert '"conditionScore"' in calc["condition_score"]


def test_submission_targets():
    assert fs.FORMS["inspection"]["submission_url"] == "{{SUBMISSIONS_URL}}"
    assert fs.FORMS["inspection-demo"]["submission_url"] == "{{DEMO_SUBMIT_URL}}"
    assert bf.SURVEY_INFO["inspection"]["queryInfo"]["where"] == "follow_up_status = 'OPEN'"
    assert bf.SURVEY_INFO["inspection-demo"] == {}


def test_demo_notice_and_thank_you_in_both_forms():
    for variant in ("crew", "demo"):
        names = {r.name for r in fs.rows_for(variant)}
        assert {"demo_notice", "generated_note_prompt_submitted", "generated_note_form_title"} <= names


def test_defect_codes_are_app2_codes():
    app2_codes = {"LEAK", "CORROSION", "SEIZED", "DAMAGED_COVER", "MISSING_MARKER", "OBSTRUCTED", "LOW_FLOW", "NONE"}
    assert {n for n, _l, _e in fs.C["defect"]} <= app2_codes


# ---- the linter catches mistakes (inject one fault at a time)

def lint_with(monkeypatch, rows):
    monkeypatch.setattr(fs, "ROWS", rows)
    return bf.lint("inspection")


def test_lint_catches_unknown_reference(monkeypatch):
    rows = [replace(r, relevant="${nope} = 1") if r.name == "material" else r for r in fs.ROWS]
    assert any("unknown ${nope}" in p for p in lint_with(monkeypatch, rows))


def test_lint_catches_missing_translation(monkeypatch):
    monkeypatch.setitem(fs.S, "material", ("Material", "", "میٹیریل"))
    assert any("missing a translation" in p for p in bf.lint("inspection"))


def test_lint_catches_field_not_in_layer(monkeypatch):
    rows = fs.ROWS + [fs.Row("text", "not_a_field", "material")]
    assert any("no field 'not_a_field'" in p for p in lint_with(monkeypatch, rows))


def test_lint_catches_type_mismatch(monkeypatch):
    rows = [replace(r, type="text", field_type="") if r.name == "diameter_mm" else r for r in fs.ROWS]
    assert any("diameter_mm: form type" in p for p in lint_with(monkeypatch, rows))


def test_lint_catches_missing_js_function(monkeypatch):
    rows = [replace(r, calculation=r.calculation.replace("conditionScore", "noSuchFn")) if r.name == "condition_score" else r
            for r in fs.ROWS]
    assert any("noSuchFn not found" in p for p in lint_with(monkeypatch, rows))


def test_lint_catches_unbalanced_groups(monkeypatch):
    rows = [r for r in fs.ROWS if r.name != "grp_visit_end"]
    assert any("closes a" in p or "unclosed" in p for p in lint_with(monkeypatch, rows))
