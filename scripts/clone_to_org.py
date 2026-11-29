"""Move the Field Inspection System to another ArcGIS Online org. Demo data.

Two strategies:

  rebuild (default, recommended, tested in the source org)
      Every item is built by an idempotent script from committed templates, so moving = running the same scripts against
      the target org with a new manifest. Nothing org-specific is copied.
          python scripts/clone_to_org.py --auth env --portal https://<target>.maps.arcgis.com
      runs, in order: publish_content -> build_forms --publish -> build_fieldmaps -> build_quickcapture -> build_reports
      --upload -> register_webhooks (if FUNCTION_BASE_URL is set) -> smoke_test_org, all with --manifest
      content-manifest.<target>.json. Data is not copied (demo records stay behind).

  clone (experimental, untested: only one org was available)
      Uses ContentManager.clone_items (ArcGIS API for Python 2.4.2) for the forms, web map and QuickCapture project, which
      follows their dependencies (feature layers). Its clone code knows QuickCapture projects (qc.project.json) and Survey123
      forms. Writes clone-report.<target>.json (git-ignored). Afterwards run the rebuild strategy anyway: it reuses what was
      cloned (found by title) and fixes everything clone_items does not (webhooks, sharing to groups, Survey123
      submission_url, the web map's pop-up links, the demo view's add-only capabilities). What did and did not clone is
      recorded in docs/MOVE-TO-ANOTHER-ORG.md once tested.

App 2 must exist in the target org first (move it with App 2's own clone_to_org.py). Credentials: ARCGIS_* (target) and,
for --strategy clone, SRC_* (source) environment variables, ArcGIS Pro sign-in, or a prompt. Never written to disk.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import _common as c

STEPS = [
    ("publish_content.py", []),
    ("build_forms.py", ["--publish"]),
    ("build_fieldmaps.py", []),
    ("build_quickcapture.py", []),
    ("build_reports.py", ["--upload"]),
    ("register_webhooks.py", []),
    ("smoke_test_org.py", []),
]
CLONE_KEYS = ("crewSurvey", "demoSurvey", "fieldWebMap", "quickCaptureProject")


def org_slug(portal: str) -> str:
    m = re.match(r"https?://([^./]+)", portal or "")
    return m.group(1).lower() if m else "target"


def target_manifest(portal: str) -> Path:
    return c.ROOT / f"content-manifest.{org_slug(portal)}.json"


def plan(portal: str, auth: str, have_function: bool) -> list[list[str]]:
    manifest = str(target_manifest(portal))
    cmds = []
    for script, extra in STEPS:
        if script == "register_webhooks.py" and not have_function:
            continue
        cmds.append([sys.executable, str(c.ROOT / "scripts" / script), "--auth", auth, "--portal", portal, "--manifest", manifest, *extra])
    return cmds


def rebuild(args) -> int:
    env = c.load_env()
    have_function = bool(env.get("FUNCTION_BASE_URL")) and "your-project" not in env.get("FUNCTION_BASE_URL", "")
    cmds = plan(args.portal, args.auth, have_function)
    for cmd in cmds:
        print("\n$ " + " ".join(Path(x).name if i < 2 else x for i, x in enumerate(cmd)))
        if args.dry_run:
            continue
        if subprocess.call(cmd) != 0:
            print(f"Stopped: {Path(cmd[1]).name} failed. Fix it and re-run; every step is idempotent.")
            return 1
    if not have_function:
        print("\nWebhooks skipped: deploy the function for the target org (docs/DEPLOY.md), set FUNCTION_BASE_URL, then run "
              "register_webhooks.py with the same --manifest.")
    return 0


def clone(args) -> int:
    src_manifest = c.require_manifest(c.MANIFEST_PATH, *CLONE_KEYS)
    src = c.connect(args.source_auth, None, prefix="SRC")
    tgt = c.connect(args.auth, args.portal)
    items = [src.content.get(src_manifest["items"][k]["id"]) for k in CLONE_KEYS]
    print(f"Cloning {len(items)} items and their dependencies into {tgt.url}")
    report: dict = {"source": src.url, "target": tgt.url, "cloned": [], "errors": []}
    try:
        cloned = tgt.content.clone_items(items=items, folder=c.FOLDER, copy_data=False, search_existing_items=True)
        report["cloned"] = [{"title": i.title, "type": i.type, "id": i.id} for i in cloned]
    except Exception as e:  # clone_items raises on the first failure; keep the message for the report
        report["errors"].append(str(e))
    out = c.ROOT / f"clone-report.{org_slug(tgt.url)}.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {out.name} (git-ignored): {len(report['cloned'])} cloned, {len(report['errors'])} error(s)")
    print("Now run the rebuild strategy against the target to finish (webhooks, sharing, links):")
    print(f"  python scripts/clone_to_org.py --auth {args.auth} --portal {args.portal}")
    return 1 if report["errors"] else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--auth", choices=["pro", "env", "prompt"], default="env", help="target org sign-in")
    ap.add_argument("--portal", required=True, help="target org URL, e.g. https://<target-org>.maps.arcgis.com")
    ap.add_argument("--strategy", choices=["rebuild", "clone"], default="rebuild")
    ap.add_argument("--source-auth", choices=["pro", "env", "prompt"], default="pro", help="source org sign-in (clone only)")
    ap.add_argument("--dry-run", action="store_true", help="rebuild: print the commands only")
    args = ap.parse_args()
    return clone(args) if args.strategy == "clone" else rebuild(args)


if __name__ == "__main__":
    sys.exit(main())
