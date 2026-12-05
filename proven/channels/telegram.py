"""Telegram Bot API (https://core.telegram.org/bots/api).

Used for: sendMessage (with inline_keyboard confirm/decline buttons),
sendDocument, answerCallbackQuery, getFile + file download, setWebhook /
deleteWebhook (with secret_token), getUpdates (long polling) and getMe.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from proven import config
from proven.channels.base import http_client
from proven.core.models import Link

MAX_TEXT = 4096


def api_url(method: str) -> str:
    return f"https://api.telegram.org/bot{config.settings.telegram_bot_token}/{method}"


def file_url(file_path: str) -> str:
    return f"https://api.telegram.org/file/bot{config.settings.telegram_bot_token}/{file_path}"


async def call(method: str, payload: dict[str, Any] | None = None, files: dict | None = None, timeout: float = 20) -> Any:
    async with http_client(timeout) as client:
        if files:
            r = await client.post(api_url(method), data=payload or {}, files=files)
        else:
            r = await client.post(api_url(method), json=payload or {})
    data = r.json()
    if not data.get("ok"):
        raise RuntimeError(f"telegram {method}: {data.get('description', r.status_code)}")
    return data.get("result")


def _public_http(url: str) -> bool:
    """Telegram rejects inline URL buttons pointing at localhost or non-http URLs."""
    p = urlparse(url)
    return p.scheme in ("http", "https") and p.hostname not in (None, "localhost", "127.0.0.1", "0.0.0.0")


def build_keyboard(links: list[Link], buttons: list[tuple[str, str]]) -> dict[str, Any] | None:
    rows: list[list[dict[str, str]]] = []
    if buttons:
        rows.append([{"text": label, "callback_data": data[:64]} for label, data in buttons])
    for link in links[:3]:
        if _public_http(link.url):
            rows.append([{"text": link.title[:60], "url": link.url}])
    return {"inline_keyboard": rows} if rows else None


def build_text(text: str, links: list[Link]) -> str:
    body = (text or "").rstrip()
    if links:
        body += "\n\n" + "\n".join(f"{l.title}: {l.url}" for l in links)
    if len(body) > MAX_TEXT:
        body = body[: MAX_TEXT - 1] + "…"
    return body


async def send_live(
    chat_id: str, text: str, links: list[Link], buttons: list[tuple[str, str]], attachments: list[Path]
) -> tuple[str, dict[str, Any]]:
    payload: dict[str, Any] = {
        "chat_id": chat_id,
        "text": build_text(text, links),
        "disable_web_page_preview": True,
    }
    keyboard = build_keyboard(links, buttons)
    if keyboard:
        payload["reply_markup"] = keyboard
    msg = await call("sendMessage", payload)
    sent_docs = []
    for path in attachments:
        with open(path, "rb") as fh:
            doc = await call("sendDocument", {"chat_id": chat_id}, files={"document": (path.name, fh.read())}, timeout=60)
        sent_docs.append(doc.get("message_id"))
    return str(msg.get("message_id", "")), {"message_id": msg.get("message_id"), "documents": sent_docs}


async def answer_callback_query(callback_query_id: str, text: str = "") -> None:
    if not config.settings.telegram_bot_token:
        return
    await call("answerCallbackQuery", {"callback_query_id": callback_query_id, "text": text[:200]})


async def download_file(file_id: str, dest_dir: Path) -> Path | None:
    """Download a voice note / document sent to the bot. Returns the local path."""
    if not config.settings.telegram_bot_token:
        return None
    info = await call("getFile", {"file_id": file_id})
    remote = info.get("file_path", "")
    if not remote:
        return None
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{info.get('file_unique_id', file_id)}{Path(remote).suffix}"
    async with http_client(60) as client:
        r = await client.get(file_url(remote))
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


async def set_webhook(url: str, secret: str = "") -> Any:
    payload: dict[str, Any] = {"url": url, "allowed_updates": ["message", "callback_query"], "drop_pending_updates": False}
    if secret:
        payload["secret_token"] = secret
    return await call("setWebhook", payload)


async def delete_webhook() -> Any:
    return await call("deleteWebhook", {"drop_pending_updates": False})


async def get_updates(offset: int | None = None, timeout: int = 30) -> list[dict[str, Any]]:
    payload: dict[str, Any] = {"timeout": timeout, "allowed_updates": ["message", "callback_query"]}
    if offset is not None:
        payload["offset"] = offset
    return await call("getUpdates", payload, timeout=timeout + 10) or []


async def get_me() -> dict[str, Any]:
    return await call("getMe", {})
