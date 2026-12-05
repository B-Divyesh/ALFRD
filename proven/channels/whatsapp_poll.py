"""Poll Twilio for inbound WhatsApp messages - the fallback when the sandbox's
"When a message comes in" webhook isn't pointed at this server.

    .venv/bin/python -m proven.channels.whatsapp_poll [--interval 3]

Reads GET /2010-04-01/Accounts/{SID}/Messages.json?To=<TWILIO_WHATSAPP_FROM> (free, read-only),
feeds each unseen inbound message received after start-up into the same handler as the webhook.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

import httpx

from proven import config
from proven.channels.base import http_client
from proven.channels.whatsapp import as_whatsapp
from proven.core import dispatch, store
from proven.core.models import InboundMessage

log = logging.getLogger("proven.whatsapp_poll")

store.register_schema("CREATE TABLE IF NOT EXISTS whatsapp_seen (sid TEXT PRIMARY KEY, seen REAL NOT NULL);")


def _seen(sid: str) -> bool:
    return store.one("SELECT sid FROM whatsapp_seen WHERE sid=?", (sid,)) is not None


def _mark(sid: str) -> None:
    with store.db() as conn:
        conn.execute("INSERT OR IGNORE INTO whatsapp_seen (sid, seen) VALUES (?,?)", (sid, store.now()))


def to_inbound(m: dict[str, Any]) -> InboundMessage:
    raw = {"From": m.get("from", ""), "To": m.get("to", ""), "Body": m.get("body", ""), "MessageSid": m.get("sid", ""),
           "NumMedia": str(m.get("num_media", "0"))}
    media: list[str] = []
    # Media for polled messages lives under subresource_uris.media; fetched lazily by intake when present.
    if int(m.get("num_media") or 0) and m.get("subresource_uris", {}).get("media"):
        raw["MediaListUri"] = "https://api.twilio.com" + m["subresource_uris"]["media"]
    return InboundMessage("whatsapp", m.get("from", ""), m.get("body", ""), media=media, raw=raw)


async def _media_urls(list_uri: str) -> tuple[list[str], list[str]]:
    s = config.settings
    async with http_client() as client:
        r = await client.get(list_uri, auth=httpx.BasicAuth(s.twilio_account_sid, s.twilio_auth_token))
    items = (r.json() if r.status_code == 200 else {}).get("media_list", [])
    urls = ["https://api.twilio.com" + i["uri"].replace(".json", "") for i in items]
    return urls, [i.get("content_type", "") for i in items]


async def poll_once(since: datetime) -> int:
    s = config.settings
    url = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Messages.json"
    async with http_client() as client:
        r = await client.get(url, params={"To": as_whatsapp(s.twilio_whatsapp_from), "PageSize": 20},
                             auth=httpx.BasicAuth(s.twilio_account_sid, s.twilio_auth_token))
    r.raise_for_status()
    handled = 0
    for m in reversed(r.json().get("messages", [])):  # oldest first
        if m.get("direction") != "inbound" or _seen(m["sid"]):
            continue
        try:
            sent = parsedate_to_datetime(m.get("date_created") or m.get("date_sent"))
        except Exception:
            sent = since
        _mark(m["sid"])
        if sent < since:
            continue
        msg = to_inbound(m)
        if msg.raw.get("MediaListUri"):
            urls, types = await _media_urls(msg.raw["MediaListUri"])
            msg.media = urls
            msg.raw.update({f"MediaContentType{i}": t for i, t in enumerate(types)})
        await dispatch.handle_inbound(msg)
        handled += 1
    return handled


async def main(interval: float) -> None:
    store.init_db()
    since = datetime.now(timezone.utc)
    log.info("polling Twilio for WhatsApp messages to %s every %.0fs", config.settings.twilio_whatsapp_from, interval)
    while True:
        try:
            n = await poll_once(since)
            if n:
                log.info("handled %d message(s)", n)
        except Exception as e:
            log.warning("poll failed: %s", e)
        await asyncio.sleep(interval)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", type=float, default=3.0)
    asyncio.run(main(ap.parse_args().interval))
