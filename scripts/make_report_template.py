"""Generate the Survey123 feature report template reports/inspection-certificate.docx. Demo data.

    python scripts/make_report_template.py           # write the .docx
    python scripts/make_report_template.py --check   # CI: committed .docx text matches what this script writes

Placeholder syntax from doc.esri.com "Feature report templates" and "Feature report expressions":
${question}, ${question | format:"..."}, ${#repeat} ... ${/}, ${if expr} ... ${/}, ${$file | size:w:h} inside an image
question's section, ${$date}. Esri's own check runs before upload (build_reports.py: Survey.check_template_syntax).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "reports" / "inspection-certificate.docx"
NAVY = (0x1F, 0x3A, 0x5F)

# Machine-drafted Arabic (docs/I18N.md): "Water asset inspection certificate" and "Demo data".
AR_TITLE = "شهادة فحص أصل شبكة المياه"
AR_DEMO = "بيانات تجريبية - ليست شهادة حقيقية"


def paragraphs_text(doc) -> list[str]:
    out = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for row in t.rows:
            for cell in row.cells:
                out += [p.text for p in cell.paragraphs]
    return out


def build():
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.core_properties.author = "Field Inspection System"
    doc.core_properties.title = "Inspection certificate (demo data)"
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(10.5)

    def para(text: str = "", bold: bool = False, size: float | None = None, color=None, align=None, rtl: bool = False):
        p = doc.add_paragraph()
        if align is not None:
            p.alignment = align
        if rtl:
            ppr = p._p.get_or_add_pPr()
            ppr.append(OxmlElement("w:bidi"))
        r = p.add_run(text)
        r.bold = bold
        if size:
            r.font.size = Pt(size)
        if color:
            r.font.color.rgb = RGBColor(*color)
        if rtl:
            rpr = r._r.get_or_add_rPr()
            rpr.append(OxmlElement("w:rtl"))
            r.font.name = "Arial"
            rpr.get_or_add_rFonts().set(qn("w:cs"), "Arial")
        return p

    def table(rows: list[tuple[str, str]]):
        t = doc.add_table(rows=0, cols=2)
        t.style = "Light Grid Accent 1"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for k, v in rows:
            cells = t.add_row().cells
            cells[0].text = k
            cells[0].paragraphs[0].runs[0].bold = True
            cells[1].text = v
        return t

    # Header: bilingual title, reference number, demo notice
    para("Water Asset Inspection Certificate", bold=True, size=18, color=NAVY)
    para(AR_TITLE, bold=True, size=16, color=NAVY, align=WD_ALIGN_PARAGRAPH.RIGHT, rtl=True)
    para("Reference: ${inspection_id}", bold=True, size=11)
    para("DEMO DATA. Synthetic water network for demonstration. This is not a real certificate.", bold=True, size=9, color=(0xB3, 0x26, 0x1E))
    para(AR_DEMO, size=9, color=(0xB3, 0x26, 0x1E), align=WD_ALIGN_PARAGRAPH.RIGHT, rtl=True)

    para("Asset", bold=True, size=13, color=NAVY)
    table([
        ("Asset ID", "${asset_id}"),
        ("Asset type", "${asset_type}"),
        ("Material / type", "${material}${asset_subtype}"),
        ("Diameter (mm)", "${diameter_mm}"),
        ("Install year", "${install_year}"),
        ("Pressure zone", "${pressure_zone}"),
    ])

    para("Inspection", bold=True, size=13, color=NAVY)
    table([
        ("Inspected on", '${inspected_on | format:"DD MMM YYYY HH:mm"}'),
        ("Visit type", "${visit_type}"),
        ("Inspector", "${inspector}"),
        ("Condition score", "${condition_score} of 5"),
        ("Result", "${result}"),
        ("Location accuracy (m)", '${location_accuracy_m | format:"#0.0"}'),
    ])
    para("${if result==\"PASS\"}This asset passed inspection on the date above.${/}", size=10.5)
    para("${if result==\"FAIL\"}This asset did not pass. A work order (${app2_workorder_id}) was raised automatically.${/}", size=10.5)

    para("Defects", bold=True, size=13, color=NAVY)
    para("${if defect_count==0}No defects recorded.${/}")
    para("${#defects}")
    para("${defect_type} on ${defect_component}, severity ${severity}. ${defect_note}", bold=False)
    para("${#defect_photo}${$file | size:320:0}${/}")
    para("${/}")

    para("Sign-off", bold=True, size=13, color=NAVY)
    para("Signed off by: ${sign_off_name}")
    para("${#signature}${$file | size:200:0}${/}")

    para("Notes", bold=True, size=13, color=NAVY)
    para("${notes}")

    para('Generated ${$date | format:"DD MMM YYYY"} by the Field Inspection System (Survey123 feature report). Demo data.', size=8,
         color=(0x5F, 0x6B, 0x73))
    return doc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    doc = build()
    if args.check:
        from docx import Document

        if not OUT.exists() or paragraphs_text(Document(str(OUT))) != paragraphs_text(doc):
            print(f"{OUT.relative_to(ROOT)} is stale; run python scripts/make_report_template.py", file=sys.stderr)
            return 1
        print("report template fresh")
        return 0
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(OUT))
    print(f"Wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
