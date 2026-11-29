"""Delete demo sandbox records: public demo submissions and defects, and the sandbox WorkOrders and Inspections tables.
Never touches the crew layer or App 2. Demo data only.

    python scripts/purge_sandbox.py                      # show counts, ask before deleting everything
    python scripts/purge_sandbox.py --older-than-days 7  # keep the last 7 days
    python scripts/purge_sandbox.py --yes                # no prompt (for a scheduled task)

Deletes are permanent (hosted feature layers have no recycle bin for rows). Attachments go with their records.
"""
from __future__ import annotations

import argparse
import sys
import time

import _common as c

SANDBOX = (("inspectionsDemo", 1), ("inspectionsDemo", 0), ("workTablesDemo", 0), ("workTablesDemo", 1))  # children first


def where_for(days: int | None, now_ms: int | None = None) -> str:
    if not days:
        return "1=1"
    cutoff = (now_ms or int(time.time() * 1000)) - days * 86_400_000
    t = time.gmtime(cutoff / 1000)
    return f"CreationDate < TIMESTAMP '{time.strftime('%Y-%m-%d %H:%M:%S', t)}'"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_auth_args(ap)
    ap.add_argument("--older-than-days", type=int, default=None)
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    manifest = c.require_manifest(args.manifest, "inspectionsDemo", "workTablesDemo")
    gis = c.connect(args.auth, args.portal)
    from arcgis.features import FeatureLayer

    where = where_for(args.older_than_days)
    targets = []
    for key, lid in SANDBOX:
        lyr = FeatureLayer(c.layer_url(manifest, key, lid), gis=gis)
        n = lyr.query(where=where, return_count_only=True)
        targets.append((lyr, n))
        print(f"  {manifest['items'][key]['title']} / {lyr.properties.name}: {n} record(s) match {where}")
    total = sum(n for _, n in targets)
    if total == 0:
        print("Nothing to purge.")
        return 0
    if not args.yes and input(f"Permanently delete {total} sandbox record(s)? Type 'purge': ").strip() != "purge":
        print("Cancelled.")
        return 1
    for lyr, n in targets:
        if n:
            res = lyr.delete_features(where=where)
            ok = sum(1 for r in res.get("deleteResults", []) if r.get("success"))
            print(f"  {lyr.properties.name}: deleted {ok}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
