"""WhatsApp through Twilio Programmable Messaging.

Send: POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Messages.json
      form fields From=whatsapp:+..., To=whatsapp:+..., Body=..., MediaUrl=... (public URLs only)
Inbound: Twilio POSTs application/x-www-form-urlencoded to /webhooks/twilio/whatsapp with
      From, To, Body, NumMedia, MediaUrl0, MediaContentType0, MessageSid, ProfileName ...
      signed with X-Twilio-Signature (validated with twilio.request_validator.RequestValidator).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from proven import config
from proven.channels.base import http_client

MAX_BODY = 1600  # Twilio's limit for a WhatsApp message body


def as_whatsapp(addr: str) -> str:
    addr = (addr or "").strip()
    return addr if addr.startswith("whatsapp:") else f"whatsapp:{addr}"


def messages_url() -> str:
    return f"https://api.twilio.com/2010-04-01/Accounts/{config.settings.twilio_account_sid}/Messages.json"


async def send_live(to: str, body: str, attachments: list[Path] | None = None) -> tuple[str, dict[str, Any]]:
    s = config.settings
    if len(body) > MAX_BODY:
        body = body[: MAX_BODY - 1] + "…"
    form: dict[str, str | list[str]] = {"From": as_whatsapp(s.twilio_whatsapp_from), "To": as_whatsapp(to), "Body": body}
    # Twilio fetches media itself, so only public http(s) URLs can be attached.
    media = [str(a) for a in attachments or [] if str(a).startswith(("http://", "https://"))]
    if media:
        form["MediaUrl"] = media
    async with http_client() as client:
        r = await client.post(messages_url(), data=form, auth=httpx.BasicAuth(s.twilio_account_sid, s.twilio_auth_token))
    data = r.json() if r.content else {}
    if r.status_code >= 300:
        raise RuntimeError(f"twilio {r.status_code}: {data.get('message', r.text[:200])}")
    return data.get("sid", ""), {"sid": data.get("sid"), "status": data.get("status")}


def validate_signature(url: str, params: dict[str, str], signature: str) -> bool:
    from twilio.request_validator import RequestValidator

    return RequestValidator(config.settings.twilio_auth_token).validate(url, params, signature or "")
