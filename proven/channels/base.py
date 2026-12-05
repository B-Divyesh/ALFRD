"""Outbound messaging and calls. One entry point per action:

    await send(channel, to, text, links=..., buttons=..., attachments=..., event_id=...)
    await place_call(brief)

Every attempt writes one `outbox` row, sent or not. A provider runs in dry-run
mode (no network call, outbox row with dry_run=1, ok=1) when its credentials
are blank or when the env var DRY_RUN=1 is set. Errors never raise to the
caller: they come back as SendResult(ok=False, error=...).
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

import httpx

from proven import config
from proven.core import store
from proven.core.models import CallBrief, Link, SendResult

log = logging.getLogger("proven.channels")

CHANNELS = ("telegram", "whatsapp", "imessage", "web")

# Tests swap this for httpx.MockTransport so no request leaves the machine.
_transport: httpx.AsyncBaseTransport | None = None


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = transport


def http_client(timeout: float = 20.0) -> httpx.AsyncClient:
    if _transport is not None:
        return httpx.AsyncClient(transport=_transport, timeout=timeout)
    return httpx.AsyncClient(timeout=timeout)


def force_dry_run() -> bool:
    return os.environ.get("DRY_RUN", "").strip().lower() in ("1", "true", "yes")


def render_text(text: str, links: list[Link] | None = None) -> str:
    """Message body with each link on its own 'title: url' line."""
    body = (text or "").rstrip()
    if links:
        body += "\n\n" + "\n".join(f"{l.title}: {l.url}" for l in links)
    return body


def _normalise_number(value: str) -> str:
    """Compare numbers by digits only, so '+44 7485 054351' matches '+447485054351'."""
    return "".join(ch for ch in (value or "") if ch.isdigit())


def record(
    channel: str,
    to: str,
    body: str,
    payload: dict[str, Any] | None = None,
    *,
    dry_run: bool,
    ok: bool,
    provider_id: str = "",
    error: str = "",
    event_id: str = "",
) -> str:
    out_id = store.new_id("out")
    with store.db() as conn:
        conn.execute(
            "INSERT INTO outbox (id, created, channel, to_addr, body, payload, dry_run, ok, provider_id, error, event_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (out_id, store.now(), channel, to, body, store.dumps(payload or {}), int(dry_run), int(ok),
             provider_id, error, event_id),
        )
    return out_id


def configured(channel: str) -> bool:
    s = config.settings
    if channel == "telegram":
        return bool(s.telegram_bot_token)
    if channel == "whatsapp":
        return bool(s.twilio_account_sid and s.twilio_auth_token and s.twilio_whatsapp_from)
    if channel == "imessage":
        return bool(s.linq_api_key)
    if channel == "elevenlabs_call":
        return bool(s.elevenlabs_api_key and s.elevenlabs_agent_id and s.elevenlabs_phone_number_id)
    if channel == "twilio_call":
        return bool(s.twilio_account_sid and s.twilio_auth_token and s.twilio_voice_from)
    return False


async def send(
    channel: str,
    to: str,
    text: str,
    links: list[Link] | None = None,
    buttons: list[tuple[str, str]] | None = None,
    attachments: list[Path] | None = None,
    event_id: str = "",
) -> SendResult:
    links = list(links or [])
    buttons = list(buttons or [])
    attachments = [Path(a) for a in (attachments or [])]
    body = render_text(text, links)
    payload = {
        "text": text,
        "links": [l.__dict__ for l in links],
        "buttons": buttons,
        "attachments": [str(a) for a in attachments],
    }
    if channel not in CHANNELS:
        err = f"unknown channel {channel!r}"
        record(channel, to, body, payload, dry_run=False, ok=False, error=err, event_id=event_id)
        return SendResult(ok=False, channel=channel, to=to, error=err)
    if not to:
        err = "no address for recipient"
        record(channel, to, body, payload, dry_run=False, ok=False, error=err, event_id=event_id)
        return SendResult(ok=False, channel=channel, to=to, error=err)

    if channel == "web" or force_dry_run() or not configured(channel):
        record(channel, to, body, payload, dry_run=True, ok=True, event_id=event_id)
        return SendResult(ok=True, channel=channel, to=to, dry_run=True)

    try:
        if channel == "telegram":
            from proven.channels import telegram

            provider_id, extra = await telegram.send_live(to, text, links, buttons, attachments)
        elif channel == "whatsapp":
            from proven.channels import whatsapp

            provider_id, extra = await whatsapp.send_live(to, body, attachments)
        else:  # imessage
            from proven.channels import imessage

            provider_id, extra = await imessage.send_live(to, body)
        payload["provider"] = extra
        record(channel, to, body, payload, dry_run=False, ok=True, provider_id=provider_id, event_id=event_id)
        return SendResult(ok=True, channel=channel, to=to, provider_id=provider_id)
    except Exception as e:  # never raise to the caller
        err = f"{type(e).__name__}: {e}"
        log.warning("send via %s to %s failed: %s", channel, to, err)
        record(channel, to, body, payload, dry_run=False, ok=False, error=err[:1000], event_id=event_id)
        return SendResult(ok=False, channel=channel, to=to, error=err)


async def place_call(brief: CallBrief) -> SendResult:
    from proven.channels import voice

    script = voice.call_script(brief)
    payload: dict[str, Any] = {"brief": brief.__dict__, "dynamic_variables": voice.dynamic_variables(brief)}
    to = brief.to_number
    if not to:
        err = "no phone number for recipient"
        record("voice", to, script, payload, dry_run=False, ok=False, error=err, event_id=brief.event_id)
        return SendResult(ok=False, channel="voice", to=to, error=err)
    # Hard limit: only the operator's own numbers can ring. Widened only by setting
    # TWILIO_VOICE_ALLOWED_TO deliberately, so a client or accountant can never be dialled by accident.
    allowed = config.settings.voice_allowed_numbers
    if allowed and _normalise_number(to) not in {_normalise_number(a) for a in allowed}:
        err = (
            f"blocked: outbound calls are limited to {', '.join(sorted(allowed))}; "
            "set TWILIO_VOICE_ALLOWED_TO to dial anyone else"
        )
        log.warning("call blocked to %s: %s", to, err)
        record("voice", to, script, payload, dry_run=False, ok=False, error=err, event_id=brief.event_id)
        store.audit("voice", "call_blocked", {"to": to, "event": brief.event_id, "reason": err})
        return SendResult(ok=False, channel="voice", to=to, error=err)
    if force_dry_run() or not (configured("elevenlabs_call") or configured("twilio_call")):
        record("voice", to, script, payload, dry_run=True, ok=True, event_id=brief.event_id)
        return SendResult(ok=True, channel="voice", to=to, dry_run=True)
    try:
        if configured("elevenlabs_call"):
            provider_id, extra = await voice.call_elevenlabs(brief)
            payload["provider"] = {"via": "elevenlabs", **extra}
        else:
            provider_id, extra = await voice.call_twilio(brief)
            payload["provider"] = {"via": "twilio", **extra}
        record("voice", to, script, payload, dry_run=False, ok=True, provider_id=provider_id, event_id=brief.event_id)
        store.audit("voice", "call_placed", {"to": to, "event": brief.event_id, "provider_id": provider_id,
                                             "via": payload["provider"].get("via")})
        return SendResult(ok=True, channel="voice", to=to, provider_id=provider_id)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        log.warning("call to %s failed: %s", to, err)
        record("voice", to, script, payload, dry_run=False, ok=False, error=err[:1000], event_id=brief.event_id)
        store.audit("voice", "call_failed", {"to": to, "event": brief.event_id, "error": err[:500]})
        return SendResult(ok=False, channel="voice", to=to, error=err)
