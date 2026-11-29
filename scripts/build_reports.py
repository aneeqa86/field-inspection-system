"""Upload, check and (carefully) run the Survey123 feature report template (inspection certificate). Demo data.

    python scripts/build_reports.py --check-syntax            # Esri's server-side template check (free)
    python scripts/build_reports.py --upload                  # add or update the template on the crew survey (free)
    python scripts/build_reports.py --sample 12               # watermarked sample PDF for objectid 12 (free, per Esri docs)
    python scripts/build_reports.py --generate 12 --yes-spend-credits   # real PDF certificate for one passed inspection

Credits (doc.esri.com, "Print survey results"): feature reports are a premium service, 0.5 credits per record, minimum
0.5 per request; sample reports are free and watermarked. So generation here is:
  * only for PASSED inspections (result = 'PASS'), and only when the crew asked for it (report_requested = 'yes')
    unless --ignore-request is given;
  * at most --max records per run (default 1) and REPORTS_DAILY_CAP per UTC day (default 5, tracked in the manifest);
  * preceded by Survey.estimate(), and refused without --yes-spend-credits.
API (arcgis 2.4.2, verified by introspection): Survey.check_template_syntax, upload_report_template, update_report_template,
report_templates, estimate, create_sample_report, generate_report.
"""
from __future__ import annotations

import argparse
import sys
import time

import _common as c

TEMPLATE = c.ROOT / "reports" / "inspection-certificate.docx"
TEMPLATE_NAME = "Inspection certificate"
OUT = c.ROOT / "reports" / "build"


def generation_where(object_ids: list[int], ignore_request: bool) -> str:
    if not object_ids or not all(isinstance(i, int) and i > 0 for i in object_ids):
        raise ValueError("give one or more positive object IDs")
    clause = f"objectid IN ({','.join(str(i) for i in sorted(set(object_ids)))}) AND result = 'PASS'"
    return clause if ignore_request else f"{clause} AND report_requested = 'yes'"


def today_key(now: float | None = None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(now or time.time()))


def remaining_today(manifest: dict, cap: int, now: float | None = None) -> int:
    used = manifest.get("reports", {}).get(today_key(now), 0)
    return max(0, cap - used)


def record_usage(manifest: dict, n: int, now: float | None = None) -> None:
    day = today_key(now)
    reports = manifest.setdefault("reports", {})
    reports[day] = reports.get(day, 0) + n


def template_item(survey):
    for t in survey.report_templates:
        if t.title == TEMPLATE_NAME:
            return t
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_auth_args(ap)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check-syntax", action="store_true")
    mode.add_argument("--upload", action="store_true")
    mode.add_argument("--sample", type=int, nargs="+", metavar="OBJECTID")
    mode.add_argument("--generate", type=int, nargs="+", metavar="OBJECTID")
    ap.add_argument("--max", type=int, default=1, help="max records per run (default 1)")
    ap.add_argument("--ignore-request", action="store_true", help="do not require report_requested = 'yes'")
    ap.add_argument("--yes-spend-credits", action="store_true")
    args = ap.parse_args()
    manifest = c.require_manifest(args.manifest, "crewSurvey")
    gis = c.connect(args.auth, args.portal)
    from arcgis.apps.survey123 import SurveyManager

    survey = SurveyManager(gis).get(manifest["items"]["crewSurvey"]["id"])
    if args.check_syntax:
        print(survey.check_template_syntax(str(TEMPLATE)))
        return 0
    if args.upload:
        check = survey.check_template_syntax(str(TEMPLATE))
        print(f"syntax check: {check}")
        existing = template_item(survey)
        no_data = not check.get("success") and "no data" in str(check.get("details", "")).lower()
        if not check.get("success") and not no_data:
            sys.exit("Template syntax check failed; fix reports/inspection-certificate.docx (scripts/make_report_template.py).")
        if existing is not None:
            existing.update(data=str(TEMPLATE))
            print("  updated the existing template file")
        elif check.get("success"):
            print(f"  API response: {survey.upload_report_template(str(TEMPLATE), template_name=TEMPLATE_NAME)}")
        else:
            # Survey.upload_report_template (2.4.2) only uploads after a successful syntax check, which Esri skips while the
            # layer is empty. Do what it does after a successful check (same item properties, Survey2Data relationship);
            # re-run --check-syntax after the first submission.
            print("  layer has no records yet: uploading without the server-side check (re-run --check-syntax later)")
            folder = gis.content.folders.get(folder=survey._si.ownerFolder)
            new_item = folder.add(item_properties={
                "title": TEMPLATE_NAME, "type": "Microsoft Word", "tags": "Survey123,Print Template,Feature Report Template",
                "typeKeywords": "Survey123,Survey123 Hub,Print Template,Feature Report Template", "snippet": "Report template",
            }, file=str(TEMPLATE)).result()
            survey._si.add_relationship(new_item, "Survey2Data")
        item = template_item(survey)
        if item is None:
            sys.exit("Template not found on the survey after upload.")
        item.update(item_properties={"tags": f"{c.APP_TAG},survey123,feature report,demo data",
                                     "snippet": "Inspection certificate template (Survey123 feature report). Demo data."})
        manifest["items"]["reportTemplate"] = c.item_ref(item)
        c.write_manifest(manifest, args.manifest)
        print(f"Template '{TEMPLATE_NAME}' {'uploaded' if existing is None else 'updated'}")
        return 0

    tmpl = template_item(survey)
    if tmpl is None:
        sys.exit("Upload the template first: --upload")
    OUT.mkdir(parents=True, exist_ok=True)
    ids = args.sample or args.generate
    where = generation_where(ids, args.ignore_request or bool(args.sample))
    if args.sample:
        path = survey.create_sample_report(report_template=tmpl, where=where, report_title="Inspection certificate sample (demo data)",
                                           save_folder=str(OUT))
        print(f"Sample (watermarked, no credits): {path}")
        return 0

    cap = int(c.load_env().get("REPORTS_DAILY_CAP", "5"))
    left = remaining_today(manifest, cap)
    if len(set(ids)) > min(args.max, left):
        sys.exit(f"Refusing: {len(set(ids))} record(s) requested, limit is {min(args.max, left)} (--max {args.max}, {left} left today of {cap}).")
    estimate = survey.estimate(report_template=tmpl, where=where)
    print(f"Esri estimate for {where}: {estimate}")
    if not args.yes_spend_credits:
        print("Not generated. Re-run with --yes-spend-credits to confirm the cost (0.5 credits per record).")
        return 1
    path = survey.generate_report(report_template=tmpl, where=where, report_title="Inspection certificate ${inspection_id}",
                                  output_format="pdf", save_folder=str(OUT))
    record_usage(manifest, len(set(ids)))
    c.write_manifest(manifest, args.manifest)
    print(f"Certificate: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
