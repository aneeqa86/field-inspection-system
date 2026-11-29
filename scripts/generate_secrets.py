"""Print two new random secrets for the webhook: the URL token and the HMAC signing key.

    python scripts/generate_secrets.py

Paste both into Vercel (Settings > Environment Variables) and into your local .env (git-ignored), then run
scripts/register_webhooks.py. Nothing is written to disk by this script.
"""
import secrets

if __name__ == "__main__":
    print(f"WEBHOOK_URL_TOKEN={secrets.token_urlsafe(48)}")
    print(f"WEBHOOK_SIGNATURE_KEY={secrets.token_hex(32)}")
