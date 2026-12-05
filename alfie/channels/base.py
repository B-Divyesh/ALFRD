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

from alfie import config
from alfie.core import store
from alfie.core.models import CallBrief, Link, SendResult

log = logging.getLogger("alfie.channels")

CHANNELS = ("telegram", "whatsapp", "imessage", "email", "web")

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


def _bare(addr: str) -> str:
    return (addr or "").replace("whatsapp:", "").strip()


def live_send_blocked(channel: str, to: str) -> str:
    """Credit guard for live sends: '' when allowed, else the reason.

    LIVE_ALLOWLIST (comma-separated E.164) limits live sends to those numbers;
    TWILIO_MAX_SENDS_PER_HOUR (default 40) caps live sends per channel per hour."""
    if _transport is not None and os.environ.get("ALFIE_GUARD_WITH_MOCK") != "1":
        return ""  # a mock transport spends nothing
    allow = [_bare(a) for a in os.environ.get("LIVE_ALLOWLIST", "").split(",") if a.strip()]
    if allow and channel in ("whatsapp", "voice", "imessage") and _bare(to) not in allow:
        # Someone who has messaged Alfie first has opted in: they may be answered (and called) live.
        wrote_first = store.one("SELECT 1 AS x FROM inbox WHERE sender IN (?, ?) LIMIT 1", (_bare(to), "whatsapp:" + _bare(to)))
        if not wrote_first:
            return "not in LIVE_ALLOWLIST"
    # Hourly caps protect paid credit: Twilio channels (WhatsApp, calls) are tight; iMessage has its own generous cap.
    if channel == "imessage":
        cap = int(os.environ.get("IMESSAGE_MAX_SENDS_PER_HOUR", "600") or 600)
    elif channel in ("whatsapp", "voice"):
        cap = int(os.environ.get("TWILIO_MAX_SENDS_PER_HOUR", "40") or 40)
    else:
        return ""
    row = store.one("SELECT COUNT(*) AS n FROM outbox WHERE channel=? AND dry_run=0 AND ok=1 AND created > ?",
                    (channel, store.now() - 3600))
    if row and row["n"] >= cap:
        return "hourly limit reached"
    return ""


def configured(channel: str) -> bool:
    s = config.settings
    if channel == "telegram":
        return bool(s.telegram_bot_token)
    if channel == "whatsapp":
        return bool(s.twilio_account_sid and s.twilio_auth_token and s.twilio_whatsapp_from)
    if channel == "imessage":
        return bool(s.linq_api_key)
    if channel == "email":  # Resend or SMTP, read from the environment (see alfie/channels/email.py)
        from alfie.channels import email as _email

        return _email.configured()
    if channel == "elevenlabs_call":
        return bool(s.elevenlabs_api_key and s.elevenlabs_agent_id and s.elevenlabs_phone_number_id)
    if channel == "twilio_call":
        return bool(s.twilio_account_sid and s.twilio_auth_token and (s.twilio_voice_from or s.twilio_whatsapp_from))
    if channel == "elevenlabs_twilio":  # ElevenLabs agent on a plain Twilio call (no number import needed)
        return bool(s.elevenlabs_api_key and s.elevenlabs_agent_id and s.twilio_account_sid and s.twilio_auth_token
                    and (s.twilio_voice_from or s.twilio_whatsapp_from))
    return False


def _email_held(channel: str) -> str:
    """Protect the email quota: EMAIL_PAUSED=1 stops live email; EMAIL_MAX_PER_DAY (default 20) caps it per 24 hours."""
    if channel != "email":
        return ""
    if os.environ.get("EMAIL_PAUSED", "").strip() == "1":
        return "email paused"
    cap = int(os.environ.get("EMAIL_MAX_PER_DAY", "20") or 20)
    row = store.one("SELECT COUNT(*) AS n FROM outbox WHERE channel='email' AND dry_run=0 AND ok=1 AND created > ?", (store.now() - 86400,))
    return "email daily limit reached" if row and row["n"] >= cap else ""


def _user_for_copy(channel: str, to: str, text: str) -> dict | None:
    """Who a message is for, so their inbox can get a copy. On a shared number the 'For Fiona (accountant):'
    prefix says which persona it is; otherwise it is the client."""
    try:
        if channel == "web":
            return store.one("SELECT id, role, email FROM users WHERE id=?", (to,))
        addr = _bare(to)
        rows = store.rows("SELECT id, role, email FROM users WHERE imessage=? OR whatsapp=? OR telegram_chat_id=? OR phone=? ORDER BY created",
                          (addr, addr, addr, addr))
    except Exception:
        return None  # no email column yet
    if not rows:
        return None
    for_accountant = text.lstrip().lower().startswith("for ") and "(accountant)" in text[:60].lower()
    wanted = "accountant" if for_accountant else "client"
    return next((r for r in rows if r["role"] == wanted), rows[0])


async def _email_copy(channel: str, to: str, text: str, links: list, attachments: list, buttons: list, event_id: str) -> None:
    """A person who gave an email also gets the things that matter in their inbox: anything with a
    document, a video, a link, an approval or an alert. Short chat replies stay in the chat."""
    if channel == "email" or os.environ.get("EMAIL_COPIES", "0").strip() != "1":
        return  # copies to the inbox are off unless EMAIL_COPIES=1 (each one counts against the email quota)
    if not (links or attachments or buttons or event_id):
        return
    if force_dry_run() or not configured("email"):
        return
    user = _user_for_copy(channel, to, text)
    email = (user or {}).get("email") or ""
    if not email:
        return
    extra = ""
    try:
        from alfie.agent import onboarding

        extra = f"\n\nOpen your Alfie chat to reply or approve: {onboarding.chat_url(user['id'])}"
    except Exception:
        pass
    try:
        await send("email", email, text + extra, links=links, attachments=attachments, event_id=event_id)
    except Exception as e:  # a copy must never break the main message
        log.warning("email copy failed: %s", e)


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
    # Keep public URLs as strings (Path() would collapse "https://" to "https:/").
    attachments = [a if isinstance(a, str) and a.startswith(("http://", "https://")) else Path(a) for a in (attachments or [])]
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
        if channel == "web":
            await _email_copy(channel, to, text, links, attachments, buttons, event_id)
        return SendResult(ok=True, channel=channel, to=to, dry_run=True)
    held = live_send_blocked(channel, to) or _email_held(channel)
    if held:
        record(channel, to, body, payload, dry_run=True, ok=True, error=held, event_id=event_id)
        return SendResult(ok=True, channel=channel, to=to, dry_run=True, error=held)

    try:
        if channel == "telegram":
            from alfie.channels import telegram

            provider_id, extra = await telegram.send_live(to, text, links, buttons, attachments)
        elif channel == "whatsapp":
            from alfie.channels import whatsapp

            provider_id, extra = await whatsapp.send_live(to, body, attachments)
        elif channel == "email":
            from alfie.channels import email as email_channel

            provider_id, extra = await email_channel.send_live(to, email_channel.subject_from(text), body, attachments)
        else:  # imessage
            from alfie.channels import imessage

            provider_id, extra = await imessage.send_live(to, body, attachments)
        payload["provider"] = extra
        record(channel, to, body, payload, dry_run=False, ok=True, provider_id=provider_id, event_id=event_id)
        await _email_copy(channel, to, text, links, attachments, buttons, event_id)
        return SendResult(ok=True, channel=channel, to=to, provider_id=provider_id)
    except Exception as e:  # never raise to the caller
        err = f"{type(e).__name__}: {e}"
        log.warning("send via %s to %s failed: %s", channel, to, err)
        record(channel, to, body, payload, dry_run=False, ok=False, error=err[:1000], event_id=event_id)
        await _email_copy(channel, to, text, links, attachments, buttons, event_id)  # the inbox still gets it
        return SendResult(ok=False, channel=channel, to=to, error=err)


async def place_call(brief: CallBrief) -> SendResult:
    from alfie.channels import voice

    script = voice.call_script(brief)
    payload: dict[str, Any] = {"brief": brief.__dict__, "dynamic_variables": voice.dynamic_variables(brief)}
    to = brief.to_number
    if not to:
        err = "no phone number for recipient"
        record("voice", to, script, payload, dry_run=False, ok=False, error=err, event_id=brief.event_id)
        return SendResult(ok=False, channel="voice", to=to, error=err)
    if force_dry_run() or not (configured("elevenlabs_call") or configured("elevenlabs_twilio") or configured("twilio_call")):
        record("voice", to, script, payload, dry_run=True, ok=True, event_id=brief.event_id)
        return SendResult(ok=True, channel="voice", to=to, dry_run=True)
    held = live_send_blocked("voice", to)
    if held:
        record("voice", to, script, payload, dry_run=True, ok=True, error=held, event_id=brief.event_id)
        return SendResult(ok=True, channel="voice", to=to, dry_run=True, error=held)
    try:
        if configured("elevenlabs_call"):
            provider_id, extra = await voice.call_elevenlabs(brief)
            payload["provider"] = {"via": "elevenlabs", **extra}
        elif configured("elevenlabs_twilio") and os.environ.get("VOICE_MODE", "gather") == "stream":
            provider_id, extra = await voice.call_elevenlabs_twilio(brief)
            payload["provider"] = {"via": "elevenlabs+twilio", **extra}
        else:
            provider_id, extra = await voice.call_twilio(brief)
            payload["provider"] = {"via": "twilio", **extra}
        record("voice", to, script, payload, dry_run=False, ok=True, provider_id=provider_id, event_id=brief.event_id)
        return SendResult(ok=True, channel="voice", to=to, provider_id=provider_id)
    except Exception as e:
        err = f"{type(e).__name__}: {e}"
        log.warning("call to %s failed: %s", to, err)
        record("voice", to, script, payload, dry_run=False, ok=False, error=err[:1000], event_id=brief.event_id)
        return SendResult(ok=False, channel="voice", to=to, error=err)
