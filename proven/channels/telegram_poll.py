"""Long-polling runner for Telegram: the safest local test mode (no public URL needed).

    .venv/bin/python -m proven.channels.telegram_poll

Deletes any webhook first (Telegram refuses getUpdates while one is set), then
feeds every update to the same handler the webhook uses.
"""
from __future__ import annotations

import asyncio
import logging

from proven import config
from proven.channels import telegram
from proven.core import store

log = logging.getLogger("proven.telegram_poll")


async def run(stop_after: int | None = None) -> None:
    from proven.api.webhooks import handle_telegram_update  # same code path as the webhook

    if not config.settings.telegram_bot_token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set (.env)")
    store.init_db()
    me = await telegram.get_me()
    log.info("polling as @%s", me.get("username"))
    print(f"Polling Telegram as @{me.get('username')} - Ctrl+C to stop")
    await telegram.delete_webhook()
    offset: int | None = None
    handled = 0
    while stop_after is None or handled < stop_after:
        try:
            updates = await telegram.get_updates(offset=offset, timeout=30)
        except Exception as e:
            log.warning("getUpdates failed: %s; retrying in 3s", e)
            await asyncio.sleep(3)
            continue
        for update in updates:
            offset = int(update["update_id"]) + 1
            try:
                await handle_telegram_update(update)
            except Exception:
                log.exception("update %s failed", update.get("update_id"))
            handled += 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
