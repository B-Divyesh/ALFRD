"""WhatsApp through Twilio Programmable Messaging.

Send: POST https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Messages.json
      form fields From=whatsapp:+..., To=whatsapp:+..., Body=..., MediaUrl=... (public URLs only)
Inbound: Twilio POSTs application/x-www-form-urlencoded to /webhooks/twilio/whatsapp with
      From, To, Body, NumMedia, MediaUrl0, MediaContentType0, MessageSid, ProfileName ...
      signed with X-Twilio-Signature (validated with twilio.request_validator.RequestValidator).

Media: local files are saved to shared storage and sent by their public share URL
(Twilio fetches the media itself). One media per message: the text goes first,
then each file as its own message with a short caption. With no public URL
(PUBLIC_BASE_URL on localhost) the share link is put in the text instead.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx

from proven import config
from proven.channels.base import http_client

MAX_BODY = 1600  # Twilio's limit for a WhatsApp message body
_tables_ready: set[str] = set()
MEDIA_KINDS = {".mp4": "video", ".ogg": "voice note", ".opus": "voice note", ".mp3": "audio", ".m4a": "audio",
               ".pdf": "PDF", ".xlsx": "spreadsheet", ".pptx": "slides", ".docx": "document",
               ".png": "image", ".jpg": "image", ".jpeg": "image"}


def as_whatsapp(addr: str) -> str:
    addr = (addr or "").strip()
    return addr if addr.startswith("whatsapp:") else f"whatsapp:{addr}"


def messages_url() -> str:
    return f"https://api.twilio.com/2010-04-01/Accounts/{config.settings.twilio_account_sid}/Messages.json"


def is_public() -> bool:
    base = config.settings.public_base_url
    return base.startswith("https://") and not any(h in base for h in ("localhost", "127.0.0.1", "0.0.0.0"))


def media_url_for(item: Path | str) -> tuple[str, str]:
    """(public url, caption) for an attachment: a URL string is used as is; a local file is put in
    shared storage under the `media` org and shared."""
    if isinstance(item, str) and item.startswith(("http://", "https://")):
        name = item.rstrip("/").rsplit("/", 1)[-1]
        return item, MEDIA_KINDS.get(Path(name).suffix.lower(), "file")
    path = Path(item)
    from proven.core import store
    from proven.storage import files

    key = str(config.settings.db_path)
    if key not in _tables_ready:  # storage tables may be registered after init_db ran
        store.init_db()
        _tables_ready.add(key)

    row = files.save_file("media", path.name, path.read_bytes(), created_by="whatsapp", folder="outbound")
    return files.share_url(row["id"]), MEDIA_KINDS.get(path.suffix.lower(), "file")


async def _post(form: dict[str, Any]) -> dict[str, Any]:
    s = config.settings
    async with http_client() as client:
        r = await client.post(messages_url(), data=form, auth=httpx.BasicAuth(s.twilio_account_sid, s.twilio_auth_token))
    data = r.json() if r.content else {}
    if r.status_code >= 300:
        raise RuntimeError(f"twilio {r.status_code}: {data.get('message', r.text[:200])}")
    return data


async def send_live(to: str, body: str, attachments: list[Path | str] | None = None) -> tuple[str, dict[str, Any]]:
    s = config.settings
    media: list[tuple[str, str]] = []
    for a in attachments or []:
        try:
            media.append(media_url_for(a))
        except Exception as e:  # a missing file never blocks the text
            body += f"\n(attachment unavailable: {Path(str(a)).name}: {e})"
    if media and not is_public():
        body += "\n\n" + "\n".join(f"{cap.capitalize()}: {url}" for url, cap in media)
        media = []
    if len(body) > MAX_BODY:
        body = body[: MAX_BODY - 1] + "…"
    base = {"From": as_whatsapp(s.twilio_whatsapp_from), "To": as_whatsapp(to)}
    first = await _post({**base, "Body": body})
    sids = [first.get("sid", "")]
    for url, caption in media:
        data = await _post({**base, "Body": caption.capitalize(), "MediaUrl": url})
        sids.append(data.get("sid", ""))
    return sids[0], {"sid": sids[0], "status": first.get("status"), "media_sids": sids[1:], "media": [u for u, _ in media]}


def validate_signature(url: str, params: dict[str, str], signature: str) -> bool:
    from twilio.request_validator import RequestValidator

    return RequestValidator(config.settings.twilio_auth_token).validate(url, params, signature or "")
