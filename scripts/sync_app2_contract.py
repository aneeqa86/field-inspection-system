"""Refresh config/app2-schema.json from App 2's public repository (read-only; never writes to App 2).

    python scripts/sync_app2_contract.py            # download and show the version change
    python scripts/sync_app2_contract.py --check    # exit 1 if the local copy differs from App 2's main branch
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request

from _common import APP2_SCHEMA_PATH

SOURCE = "https://raw.githubusercontent.com/aneeqa86/water-network-asset-risk-platform/main/data/schema/schema.json"


def fetch() -> str:
    with urllib.request.urlopen(SOURCE, timeout=30) as r:  # noqa: S310 (fixed https URL)
        return r.read().decode("utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    remote = fetch()
    local = APP2_SCHEMA_PATH.read_text(encoding="utf-8") if APP2_SCHEMA_PATH.exists() else ""
    same = local and json.loads(local) == json.loads(remote)
    old_v = json.loads(local)["schemaVersion"] if local else "none"
    new_v = json.loads(remote)["schemaVersion"]
    if args.check:
        print(f"App 2 schema: local {old_v}, remote {new_v}, {'identical' if same else 'DIFFERENT'}")
        return 0 if same else 1
    if same:
        print(f"Already up to date ({new_v}).")
        return 0
    APP2_SCHEMA_PATH.write_text(remote, encoding="utf-8")
    print(f"Updated {APP2_SCHEMA_PATH.name}: {old_v} -> {new_v}. Update app2SchemaVersion in config/app3-schema.json and run the tests.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
