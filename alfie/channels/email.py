"""Email channel: SMTP out, JSON webhook in.

Outbound uses SMTP with STARTTLS (works with Gmail: smtp.gmail.com + an app password):

    SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD,
    EMAIL_FROM (default SMTP_USER), EMAIL_FROM_NAME (default "Alfie at Keane & Keith")

Inbound is a JSON POST to /webhooks/email - the shape an n8n, Mailgun or SendGrid inbound
hook can produce:

    {"from": "Helen Carter <helen@example.com>", "subject": "...", "text": "...",
     "attachments": [{"filename": "statement.pdf", "content_base64": "..."} | {"filename": "...", "url": "https://..."}]}

Replies go back by email because every handler answers on the channel a message came in on.
"""
from __future__ import annotations

import asyncio
import base64
import mimetypes
import os
import re
import secrets
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr
from pathlib import Path
from typing import Any

from alfie import config
from alfie.core import store

MAX_ATTACH_BYTES = 20 * 1024 * 1024
ATTACH_EXT = {".pdf", ".xlsx", ".pptx", ".docx", ".mp4", ".ogg", ".mp3", ".csv", ".md", ".png", ".jpg", ".jpeg"}

_column_ready: set[str] = set()


def ensure_column() -> None:
    """Add users.email once per database (idempotent; the base schema is left alone)."""
    key = str(config.settings.db_path)
    if key in _column_ready:
        return
    store.init_db()
    try:
        with store.db() as conn:
            conn.execute("ALTER TABLE users ADD COLUMN email TEXT DEFAULT ''")
    except Exception:
        pass  # the column is already there
    _column_ready.add(key)


# ----------------------------------------------------------------------------- outbound


def smtp_settings() -> dict[str, Any]:
    e = os.environ
    user = e.get("SMTP_USER", "").strip()
    return {
        "host": e.get("SMTP_HOST", "").strip(),
        "port": int(e.get("SMTP_PORT", "").strip() or 587),
        "user": user,
        "password": e.get("SMTP_PASSWORD", ""),
        "from": e.get("EMAIL_FROM", "").strip() or user,
        "from_name": e.get("EMAIL_FROM_NAME", "").strip() or "Alfie at Keane & Keith",
    }


def resend_key() -> str:
    return os.environ.get("RESEND_API_KEY", "").strip()


def configured() -> bool:
    """Resend (RESEND_API_KEY + EMAIL_FROM on a verified domain) or plain SMTP."""
    s = smtp_settings()
    return bool((resend_key() and s["from"]) or (s["host"] and s["user"] and s["password"]))


def subject_from(text: str, limit: int = 90) -> str:
    """The first non-empty line of the message, trimmed to a subject's length."""
    first = next((line.strip() for line in (text or "").splitlines() if line.strip()), "")
    first = first or "A message from Keane & Keith"
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


def build_message(to: str, subject: str, body: str, attachments: list | None = None) -> tuple[EmailMessage, dict[str, Any]]:
    """A plain-text email. Local files are attached up to 20 MB in total; anything bigger (or a
    type we don't attach) is replaced by its share link, and URL attachments become links."""
    s = smtp_settings()
    text = (body or "").rstrip()
    to_attach: list[Path] = []
    link_lines: list[str] = []
    total = 0
    for item in attachments or []:
        if isinstance(item, str) and item.startswith(("http://", "https://")):
            name = item.rstrip("/").rsplit("/", 1)[-1]
            link_lines.append(f"{'Attachment' if '.' not in name else name}: {item}")
            continue
        path = Path(item)
        if not path.is_file():
            continue
        size = path.stat().st_size
        if path.suffix.lower() in ATTACH_EXT and total + size <= MAX_ATTACH_BYTES:
            to_attach.append(path)
            total += size
            continue
        try:  # too big for email: send the share link instead
            from alfie.channels import whatsapp

            url, caption = whatsapp.media_url_for(path)
            link_lines.append(f"{caption.capitalize()} ({path.name}): {url}")
        except Exception:
            link_lines.append(f"{path.name}: too large to attach - ask me for a link.")
    if link_lines:
        text += "\n\n" + "\n".join(link_lines)
    msg = EmailMessage()
    msg["From"] = formataddr((s["from_name"], s["from"]))
    msg["To"] = to
    msg["Subject"] = subject or subject_from(body)
    msg["Message-ID"] = make_msgid(domain=(s["from"].split("@")[-1] or "localhost"))
    msg.set_content(text + "\n")
    for path in to_attach:
        ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        maintype, _, subtype = ctype.partition("/")
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype or "octet-stream", filename=path.name)
    return msg, {"subject": msg["Subject"], "attached": [p.name for p in to_attach], "links": link_lines}


def _smtp_send(msg: EmailMessage) -> None:
    s = smtp_settings()
    with smtplib.SMTP(s["host"], s["port"], timeout=30) as smtp:
        smtp.ehlo()
        smtp.starttls()
        smtp.ehlo()
        smtp.login(s["user"], s["password"])
        smtp.send_message(msg)


async def _resend_send(msg: EmailMessage) -> str:
    """Send through Resend's HTTP API (https://resend.com/docs/api-reference/emails/send-email)."""
    import base64

    from alfie.channels.base import http_client

    payload: dict[str, Any] = {"from": str(msg["From"]), "to": [str(msg["To"])], "subject": str(msg["Subject"]),
                               "text": msg.get_body(preferencelist=("plain",)).get_content()}
    files = [{"filename": a.get_filename(), "content": base64.b64encode(a.get_payload(decode=True)).decode()}
             for a in msg.iter_attachments()]
    if files:
        payload["attachments"] = files
    async with http_client(60) as client:
        r = await client.post("https://api.resend.com/emails", json=payload, headers={"Authorization": f"Bearer {resend_key()}"})
    if r.status_code >= 300:
        raise RuntimeError(f"resend {r.status_code}: {r.text[:200]}")
    return str(r.json().get("id", ""))


async def send_live(to: str, subject: str, body: str, attachments: list | None = None) -> tuple[str, dict[str, Any]]:
    msg, extra = build_message(to, subject, body, attachments)
    if resend_key():
        return await _resend_send(msg), {**extra, "via": "resend"}
    await asyncio.to_thread(_smtp_send, msg)
    return str(msg["Message-ID"]), {**extra, "via": "smtp"}


# ----------------------------------------------------------------------------- inbound

_QUOTE_START = re.compile(r"^\s*(On .{5,300}wrote:|-{2,}\s*Original Message\s*-{2,}|_{10,}|From: .+)\s*$", re.I)


def bare_address(value: str) -> str:
    return parseaddr(value or "")[1].strip().lower()


def strip_quoted(text: str) -> str:
    """Only what the person wrote this time: drop quoted lines and everything after the reply header."""
    out: list[str] = []
    for line in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if _QUOTE_START.match(line):
            break
        if line.lstrip().startswith(">"):
            continue
        out.append(line)
    return "\n".join(out).strip()


def _safe_name(name: str) -> str:
    base = re.sub(r"[^A-Za-z0-9._-]", "_", Path(name or "attachment").name)[-80:]
    return base.lstrip(".") or "attachment"


def save_attachments(items: list[dict[str, Any]] | None) -> tuple[list[str], dict[str, str]]:
    """(media, content types). Base64 content is saved under data_dir/inbox_media; URLs pass through."""
    media: list[str] = []
    types: dict[str, str] = {}
    folder = config.settings.data_dir / "inbox_media"
    for item in items or []:
        if not isinstance(item, dict):
            continue
        name = _safe_name(str(item.get("filename") or item.get("name") or "attachment"))
        ctype = str(item.get("content_type") or item.get("type") or mimetypes.guess_type(name)[0] or "")
        ref = ""
        if item.get("content_base64") or item.get("content"):
            try:
                data = base64.b64decode(str(item.get("content_base64") or item.get("content")), validate=False)
            except Exception:
                continue
            if not data or len(data) > 25 * 1024 * 1024:
                continue
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{secrets.token_hex(6)}_{name}"
            path.write_bytes(data)
            ref = str(path)
        elif str(item.get("url", "")).startswith(("http://", "https://")):
            ref = str(item["url"])
        if ref:
            if ctype:
                types[f"MediaContentType{len(media)}"] = ctype
            media.append(ref)
    return media, types


def parse_inbound(event: dict[str, Any]) -> tuple[str, str, list[str], dict[str, Any]] | None:
    """(sender address, text, media, raw) for one inbound email, else None when there is no sender."""
    sender = bare_address(str(event.get("from") or event.get("sender") or event.get("From") or ""))
    if "@" not in sender:
        return None
    subject = str(event.get("subject") or event.get("Subject") or "").strip()
    body = str(event.get("text") or event.get("body-plain") or event.get("stripped-text") or event.get("body") or "")
    text = strip_quoted(body) or re.sub(r"^\s*((re|fw|fwd)\s*:\s*)+", "", subject, flags=re.I).strip()
    media, types = save_attachments(event.get("attachments"))
    raw = {"from": sender, "subject": subject, "MessageSid": f"email{secrets.token_hex(4)}", **types}
    return sender, text, media, raw
