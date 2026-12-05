#!/usr/bin/env python
"""Point the Telegram bot at this server.

    .venv/bin/python scripts/setup_telegram_webhook.py            # setWebhook -> PUBLIC_BASE_URL/webhooks/telegram
    .venv/bin/python scripts/setup_telegram_webhook.py --delete   # back to long polling (python -m proven.channels.telegram_poll)
    .venv/bin/python scripts/setup_telegram_webhook.py --info     # show getMe + getWebhookInfo

Needs TELEGRAM_BOT_TOKEN, PUBLIC_BASE_URL (an https URL, e.g. from ngrok) and ideally TELEGRAM_WEBHOOK_SECRET in .env.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from proven import config  # noqa: E402
from proven.channels import telegram  # noqa: E402


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--delete", action="store_true")
    ap.add_argument("--info", action="store_true")
    args = ap.parse_args()
    s = config.settings
    if not s.telegram_bot_token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN in .env first (from @BotFather).")
    me = await telegram.get_me()
    print(f"Bot: @{me.get('username')} (id {me.get('id')})  -> put TELEGRAM_BOT_USERNAME={me.get('username')} in .env")
    if args.info:
        print(await telegram.call("getWebhookInfo", {}))
        return
    if args.delete:
        print("deleteWebhook:", await telegram.delete_webhook())
        return
    if not s.public_base_url.startswith("https://"):
        raise SystemExit(f"PUBLIC_BASE_URL must be https for Telegram webhooks (got {s.public_base_url}). "
                         "Use ngrok, or run long polling: python -m proven.channels.telegram_poll")
    url = f"{s.public_base_url}/webhooks/telegram"
    print("setWebhook:", await telegram.set_webhook(url, s.telegram_webhook_secret), "->", url)
    if not s.telegram_webhook_secret:
        print("Warning: TELEGRAM_WEBHOOK_SECRET is empty; anyone who knows the URL can post fake updates.")


if __name__ == "__main__":
    asyncio.run(main())
