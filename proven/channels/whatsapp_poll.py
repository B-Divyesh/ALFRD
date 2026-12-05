"""Inbound WhatsApp without a webhook URL.

Twilio's Sandbox page ("When a message comes in") is behind the paid Upgrade
gate on a trial account, so the app can pull instead of being pushed: this loop
reads the account's recent inbound WhatsApp messages from the Messages API and
hands each new one to `dispatch.handle_inbound` - the same entry point the
Linq iMessage webhook and the Twilio webhook route use, so severity, the
confirm gate and the outbox all behave identically.

Enabled when Twilio credentials are present and WHATSAPP_INBOUND is not
"webhook". Seen message SIDs are kept in data/whatsapp_seen.json so a restart
never answers the same message twice.
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

import httpx

from proven import config
from proven.channels import whatsapp
from proven.channels.base import http_client
from proven.core.models import InboundMessage

log = logging.getLogger("proven.whatsapp_poll")

MAX_SEEN = 1000


def _seen_path() -> Path:
    return config.settings.data_dir / "whatsapp_seen.json"


def _load_seen() -> list[str]:
    try:
        return json.loads(_seen_path().read_text())[-MAX_SEEN:]
    except Exception:
        return []


def _save_seen(sids: list[str]) -> None:
    try:
        _seen_path().parent.mkdir(parents=True, exist_ok=True)
        _seen_path().write_text(json.dumps(sids[-MAX_SEEN:]))
    except Exception as e:  # pragma: no cover
        log.warning("could not save whatsapp seen list: %s", e)


async def _recent_inbound(limit: int = 50) -> list[dict]:
    # No `To` filter: a trial account gets a different sandbox number per recipient,
    # so we take every inbound WhatsApp message and route each by its own `From`.
    params = {"PageSize": str(limit)}
    async with http_client() as client:
        r = await client.get(
            whatsapp.messages_url(),
            params=params,
            auth=httpx.BasicAuth(config.settings.twilio_account_sid, config.settings.twilio_auth_token),
        )
    if r.status_code >= 300:
        raise RuntimeError(f"twilio {r.status_code}: {r.text[:200]}")
    out = []
    for m in (r.json() or {}).get("messages") or []:
        if (m.get("direction") or "").lower() != "inbound":
            continue
        if not str(m.get("from") or "").startswith("whatsapp:"):
            continue
        out.append(m)
    return out


async def poll_once(seen: list[str]) -> int:
    """Hand every unseen inbound message to the shared handler. Returns how many."""
    handled = 0
    for m in sorted(await _recent_inbound(), key=lambda x: x.get("date_created") or ""):
        sid = str(m.get("sid") or "")
        if not sid or sid in seen:
            continue
        seen.append(sid)
        n = int(m.get("num_media") or 0)
        media = [m.get(f"media_url{i}") for i in range(n) if m.get(f"media_url{i}")]
        msg = InboundMessage("whatsapp", str(m.get("from") or ""), str(m.get("body") or ""), media=media, raw=m)
        try:
            from proven.core import dispatch

            await dispatch.handle_inbound(msg)
            handled += 1
        except Exception:
            log.exception("whatsapp inbound %s failed", sid)
    _save_seen(seen)
    return handled


async def run(stop: asyncio.Event | None = None) -> None:
    seen = _load_seen()
    every = max(2, int(config.settings.whatsapp_poll_seconds))
    log.info("whatsapp poller started (every %ss, %s seen)", every, len(seen))
    while not (stop and stop.is_set()):
        try:
            n = await poll_once(seen)
            if n:
                log.info("whatsapp poller handled %s message(s)", n)
        except Exception as e:
            log.warning("whatsapp poll failed: %s", e)
        await asyncio.sleep(every)
