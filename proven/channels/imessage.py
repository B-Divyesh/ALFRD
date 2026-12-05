"""iMessage through the Linq Partner API v3 (https://docs.linqapp.com/channel/imessage/).

Send: POST {base}/messages   Authorization: Bearer <LINQ_API_KEY>
      {"to": ["+44..."], "message": {"parts": [{"type": "text", "value": "..."}]}}
      (no "from": Linq picks the line; we only pin LINQ_FROM_NUMBER if it is set)
      response: {"chat_id", "from", "message": {"id", ...}, ...}
Inbound: webhook subscription to `message.received`; envelope
      {"event_type", "event_id", "webhook_version", "data": {"chat": {...}, "sender_handle": {"handle"}, "parts": [...]}}
      signed per Standard Webhooks: headers webhook-id / webhook-timestamp / webhook-signature ("v1,<base64>"),
      HMAC-SHA256 over "{id}.{timestamp}.{body}" with the base64-decoded secret (after stripping "whsec_").
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from typing import Any

from proven import config
from proven.channels.base import http_client

DEFAULT_BASE = "https://api.linqapp.com/api/partner/v3"


def base_url() -> str:
    return config.settings.linq_base_url or DEFAULT_BASE


async def send_live(to: str, body: str, attachments: list | None = None) -> tuple[str, dict[str, Any]]:
    """Text plus native media parts (video, voice note, PDF, Excel...) by public URL; Linq infers the type.
    Without a public base URL the share links are appended to the text instead."""
    from proven.channels import whatsapp

    s = config.settings
    parts: list[dict[str, Any]] = [{"type": "text", "value": body}]
    for item in attachments or []:
        url, caption = whatsapp.media_url_for(item)
        if whatsapp.is_public():
            parts.append({"type": "media", "url": url})
        else:
            parts[0]["value"] += f"\n{caption.capitalize()}: {url}"
    payload: dict[str, Any] = {"to": [to], "message": {"parts": parts}}
    if s.linq_from_number:
        payload["from"] = s.linq_from_number
    async with http_client() as client:
        r = await client.post(
            f"{base_url()}/messages",
            json=payload,
            headers={"Authorization": f"Bearer {s.linq_api_key}", "Content-Type": "application/json"},
        )
    data = r.json() if r.content else {}
    if r.status_code >= 300:
        raise RuntimeError(f"linq {r.status_code}: {data.get('detail') or data.get('message') or r.text[:200]}")
    msg = data.get("message") or {}
    return str(msg.get("id") or data.get("chat_id") or ""), {"chat_id": data.get("chat_id"), "from": data.get("from")}


def verify_signature(secret: str, body: bytes, headers: dict[str, str], tolerance_s: int = 300) -> bool:
    msg_id = headers.get("webhook-id", "")
    ts = headers.get("webhook-timestamp", "")
    sig_header = headers.get("webhook-signature", "")
    if not (msg_id and ts and sig_header):
        return False
    try:
        if abs(time.time() - int(ts)) > tolerance_s:
            return False
        key = base64.b64decode(secret.removeprefix("whsec_"))
    except Exception:
        return False
    signed = f"{msg_id}.{ts}.".encode() + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    return any(s.startswith("v1,") and hmac.compare_digest(expected, s[3:]) for s in sig_header.split(" "))


def parse_inbound(event: dict[str, Any]) -> tuple[str, str, list[str]] | None:
    """(sender, text, media_urls) for a message.received event, else None."""
    if event.get("event_type") != "message.received":
        return None
    data = event.get("data") or {}
    msg = data.get("message") if isinstance(data.get("message"), dict) else data  # 2025-01-01 nests under data.message
    if (msg.get("direction") or data.get("direction")) == "outbound":
        return None
    sender = (
        (msg.get("sender_handle") or data.get("sender_handle") or {}).get("handle")
        or msg.get("from")
        or data.get("from")
        or ""
    )
    texts, media = [], []
    for part in msg.get("parts") or data.get("parts") or []:
        if part.get("type") == "text":
            texts.append(str(part.get("value", "")))
        elif part.get("url"):
            media.append(str(part["url"]))
    return sender, "\n".join(texts).strip(), media
