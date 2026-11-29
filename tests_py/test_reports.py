"""Feature report template: placeholders exist in the form, tags balance, demo notice and Arabic heading present."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "surveys"))

import build_reports as br  # noqa: E402
import form_source as fs  # noqa: E402
import make_report_template as mrt  # noqa: E402

docx = pytest.importorskip("docx")
TEXT = "\n".join(mrt.paragraphs_text(docx.Document(str(mrt.OUT))))
CREW_NAMES = {r.name for r in fs.rows_for("crew")}
LAYER_ONLY = {"app2_workorder_id"}  # written by the function, present in the layer


def test_template_is_fresh():
    assert mrt.paragraphs_text(docx.Document(str(mrt.OUT))) == mrt.paragraphs_text(mrt.build())


def test_every_placeholder_is_a_form_question_or_keyword():
    tokens = re.findall(r"\$\{([^}]*)\}", TEXT)
    for tok in tokens:
        tok = tok.strip()
        if tok == "/" or tok.startswith("$"):
            continue
        if tok.startswith("#"):
            name = tok[1:].strip()
        elif tok.startswith("if "):
            name = re.match(r"if\s+(\w+)", tok).group(1)
        else:
            name = tok.split("|")[0].strip()
        assert name in CREW_NAMES | LAYER_ONLY, f"unknown question {name!r} in report template"


def test_sections_balance():
    opens = len(re.findall(r"\$\{(#|if )", TEXT))
    closes = len(re.findall(r"\$\{/\}", TEXT))
    assert opens == closes


def test_demo_notice_reference_and_bilingual_heading():
    assert "DEMO DATA" in TEXT and "${inspection_id}" in TEXT
    assert mrt.AR_TITLE in TEXT and any("؀" <= ch <= "ۿ" for ch in mrt.AR_TITLE)
    assert "Inspection Certificate" in TEXT


def test_generation_only_for_passed_requested_records():
    assert br.generation_where([12], False) == "objectid IN (12) AND result = 'PASS' AND report_requested = 'yes'"
    assert br.generation_where([3, 3, 1], True) == "objectid IN (1,3) AND result = 'PASS'"
    with pytest.raises(ValueError):
        br.generation_where([], False)
    with pytest.raises(ValueError):
        br.generation_where([0], False)


def test_daily_cap_tracking():
    m: dict = {}
    t = 1_800_000_000
    assert br.remaining_today(m, 5, t) == 5
    br.record_usage(m, 2, t)
    assert br.remaining_today(m, 5, t) == 3
    assert br.remaining_today(m, 5, t + 86_400) == 5
