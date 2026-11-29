"""Register (or update) the feature-layer webhooks that call the function. Idempotent: matched by name per service.

    python scripts/register_webhooks.py            # create or update both webhooks
    python scripts/register_webhooks.py --list     # show the registered webhooks (hook URL masked)
    python scripts/register_webhooks.py --disable  # set them inactive (kill switch for the automation)

Needs in the environment (or .env, git-ignored): FUNCTION_BASE_URL, WEBHOOK_URL_TOKEN, WEBHOOK_SIGNATURE_KEY.
The hook URL contains the secret token, so it is never printed in full.

Why a feature-layer webhook (not a Survey123 webhook): it is signed (HMAC-SHA256 in x-esriHook-Signature), fires for
every client that edits the layer (Survey123 field and web apps, Field Maps, scripts), and carries only a pointer to the
changes, which suits "never trust the payload". Verified API: FeatureLayerCollection.manager.webhook_manager.create(
name, hook_url, change_types, signature_key, active, schedule_info, payload_format, content_type) in arcgis 2.4.2.
Requires the ChangeTracking capability, which publish_content.py enables on both submission services.
"""
from __future__ import annotations

import argparse
import sys

import _common as c

SERVICES = ("inspections", "inspectionsDemo")
CHANGE_TYPES = "FeaturesCreated,FeaturesUpdated"


def schedule_info(name: str, now_ms: int | None = None) -> dict:
    """Polling schedule for the webhook, in the shape of Esri's example (name, startAt, state, recurrenceInfo).
    Found 2026-11-29: without a name and startAt the server stored an empty schedule and never attempted a delivery.
    30 seconds is the documented minimum interval."""
    import time

    return {"name": f"{name}-every-30s", "startAt": now_ms or int(time.time() * 1000), "state": "enabled",
            "recurrenceInfo": {"frequency": "second", "interval": 30}}


def hook_name(key: str) -> str:
    return f"field-inspection-{'demo' if key == 'inspectionsDemo' else 'crew'}"


def hook_url(env: dict) -> str:
    base, token = env.get("FUNCTION_BASE_URL", "").rstrip("/"), env.get("WEBHOOK_URL_TOKEN", "")
    if not base.startswith("https://") or "your-project" in base:
        sys.exit("Set FUNCTION_BASE_URL to the deployed function (https://...) in .env or the environment.")
    if len(token) < 32 or len(env.get("WEBHOOK_SIGNATURE_KEY", "")) < 32:
        sys.exit("Set WEBHOOK_URL_TOKEN and WEBHOOK_SIGNATURE_KEY (32+ characters; python scripts/generate_secrets.py).")
    return f"{base}/api/webhook/{token}"


def mask(url: str) -> str:
    head, _, _tok = url.rpartition("/")
    return f"{head}/***"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_auth_args(ap)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--list", action="store_true")
    g.add_argument("--disable", action="store_true")
    args = ap.parse_args()
    manifest = c.require_manifest(args.manifest, *SERVICES)
    env = c.load_env()
    gis = c.connect(args.auth, args.portal)
    from arcgis.features import FeatureLayerCollection

    for key in SERVICES:
        item = gis.content.get(manifest["items"][key]["id"])
        wm = FeatureLayerCollection.fromitem(item).manager.webhook_manager
        hooks = {h.properties["name"]: h for h in wm.list}
        name = hook_name(key)
        if args.list:
            for n, h in hooks.items():
                p = h.properties
                print(f"{item.title}: {n} active={p.get('active')} changeTypes={p.get('changeTypes')} hook={mask(p.get('hookUrl', ''))}")
            continue
        if args.disable:
            if name in hooks:
                hooks[name].edit(active=False)
                print(f"{item.title}: {name} disabled")
            continue
        url = hook_url(env)
        if name in hooks:
            hooks[name].edit(hook_url=url, change_types=CHANGE_TYPES, signature_key=env["WEBHOOK_SIGNATURE_KEY"], active=True, payload_format="json",
                              schedule_info=schedule_info(name))
            print(f"{item.title}: updated {name} -> {mask(url)}")
        else:
            hook = wm.create(name=name, hook_url=url, change_types=CHANGE_TYPES, signature_key=env["WEBHOOK_SIGNATURE_KEY"], active=True,
                             schedule_info=schedule_info(name), payload_format="json", content_type="application/json")
            # Found 2026-11-29: create() left the webhook inactive despite active=True (arcgis 2.4.2), so activate explicitly.
            hook.edit(active=True)
            print(f"{item.title}: created and activated {name} -> {mask(url)}")
        manifest.setdefault("webhooks", {})[key] = {"name": name, "changeTypes": CHANGE_TYPES}
    if not args.list:
        c.write_manifest(manifest, args.manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
