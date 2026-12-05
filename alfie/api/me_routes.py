"""A person's own web chat. Everything here is behind their private key (the `ukey` in their chat
link, sent as the `X-Alfie-Key` header), and only ever touches their own organisation: the client
persona they play and the accountant persona created with it.

The chat page reads one feed: what they asked, everything Alfie sent to either persona (web
messages, plus anything that went out by email, iMessage or phone), and the decisions waiting for
a yes or no.
"""
from __future__ import annotations

import hashlib
import logging
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel

from alfie import config
from alfie.agent import onboarding
from alfie.core import dispatch, store
from alfie.core.models import InboundMessage, Link

router = APIRouter()
log = logging.getLogger("alfie.me")

VIDEO_EXT = {".mp4", ".mov", ".webm", ".m4v"}
AUDIO_EXT = {".ogg", ".oga", ".opus", ".mp3", ".m4a", ".wav", ".aac"}
ADDRESS_FIELDS = ("email", "imessage", "whatsapp", "telegram_chat_id", "phone")
_YESNO = re.compile(r"^\s*(yes|y|no|n|confirm|decline|approve)\b[\s,.!]*([A-Za-z0-9]{6})?\s*[.!]?\s*$", re.I)

_share_cache: dict[str, str] = {}  # file id -> share url (one token per file per process)


# ----------------------------------------------------------------------------- who is asking


def me(x_alfie_key: str = Header(default=""), ukey: str = Query(default="")) -> dict[str, Any]:
    user = onboarding.user_for_key(x_alfie_key or ukey)
    if not user:
        raise HTTPException(status_code=401, detail="missing or unknown chat key")
    return user


def personas(user: dict[str, Any]) -> list[dict[str, Any]]:
    return store.rows("SELECT * FROM users WHERE org_id=? ORDER BY (role='client') DESC, created", (user["org_id"],))


def client_persona(user: dict[str, Any]) -> dict[str, Any]:
    mine = personas(user)
    return next((p for p in mine if p["role"] == "client"), user)


# ----------------------------------------------------------------------------- recording web replies


async def record_web(user_id: str, text: str, links: list | None = None, attachments: list | None = None,
                     since: float | None = None) -> None:
    """Put one of Alfie's replies into the person's web thread, unless it is already there."""
    from alfie.channels import base as channels

    text = (text or "").strip()
    if not text:
        return
    recent = store.rows("SELECT body FROM outbox WHERE channel='web' AND to_addr=? AND created >= ?",
                        (user_id, since if since is not None else store.now() - 5))
    squash = lambda t: " ".join((t or "").split())  # noqa: E731  (ignore spacing and blank lines)
    mine = squash(text)
    for r in recent:  # the same reply, with or without its link lines appended
        body = squash(r["body"])
        if body and (body == mine or mine.startswith(body[:400]) or body.startswith(mine[:400])):
            return
    await channels.send("web", user_id, text, links=list(links or []), attachments=list(attachments or []))


def install_web_recording() -> None:
    """The agent returns web replies to the caller instead of sending them, and drops the ones it
    produces in the background (the explainer video, the statement check). The chat page needs both
    in the thread, so wrap the two reply helpers once: anything said to a web sender is recorded."""
    from alfie.agent import demo, orchestrator

    if not getattr(demo._say, "_records_web", False):
        say = demo._say

        async def say_and_record(msg, text, links=None, attachments=None):
            out = await say(msg, text, links=links, attachments=attachments)
            if msg.channel == "web":
                await record_web(msg.sender, text, links, attachments)
            return out

        say_and_record._records_web = True  # type: ignore[attr-defined]
        demo._say = say_and_record

    if not getattr(orchestrator._reply, "_records_web", False):
        reply = orchestrator._reply

        async def reply_and_record(user, msg, text, links=None):
            out = await reply(user, msg, text, links)
            if msg.channel == "web":
                await record_web(msg.sender, text, links)
            return out

        reply_and_record._records_web = True  # type: ignore[attr-defined]
        orchestrator._reply = reply_and_record


def _log_inbound(user_id: str, text: str) -> None:
    with store.db() as conn:
        conn.execute("INSERT INTO inbox (id, created, channel, sender, text, user_id, payload) VALUES (?,?,?,?,?,?,?)",
                     (store.new_id("in"), store.now(), "web", user_id, text, user_id, "{}"))


# ----------------------------------------------------------------------------- attachments


def _kind(name: str, mime: str = "") -> str:
    ext = Path(name.split("?")[0]).suffix.lower()
    if ext in VIDEO_EXT or mime.startswith("video/"):
        return "video"
    if ext in AUDIO_EXT or mime.startswith("audio/"):
        return "audio"
    return "file"


def _share(file_id: str) -> str:
    from alfie.storage import files

    if file_id not in _share_cache:
        _share_cache[file_id] = files.share_url(file_id)
    return _share_cache[file_id]


def _describe_url(url: str) -> dict[str, str]:
    """Name and kind for a link; our own share links carry no extension, so look the file up."""
    from alfie.storage import files

    if "/s/" in url:
        row = files.resolve_share(url.rsplit("/s/", 1)[1].split("?")[0])
        if row:
            return {"url": url, "kind": _kind(row["name"], row.get("mime") or ""), "name": row["name"]}
    name = url.rstrip("/").rsplit("/", 1)[-1].split("?")[0] or "file"
    return {"url": url, "kind": _kind(name), "name": name}


def _attachment(org_id: str, item: Any) -> dict[str, str] | None:
    from alfie.storage import files

    s = str(item)
    if s.startswith(("http://", "https://")):
        return _describe_url(s)
    path = Path(s)
    if not path.is_file():
        return None
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    row = store.one("SELECT id, name, mime FROM files WHERE org_id=? AND folder='chat-media' AND sha256=?", (org_id, sha))
    if not row:
        row = files.save_file(org_id, path.name, data, created_by="alfie", folder="chat-media")
    return {"url": _share(row["id"]), "kind": _kind(row["name"], row.get("mime") or ""), "name": row["name"]}


def _out_item(row: dict[str, Any], org_id: str, by_id: dict[str, dict], shared_role: str = "") -> dict[str, Any]:
    payload = store.loads(row.get("payload")) or {}
    payload = payload if isinstance(payload, dict) else {}
    to = by_id.get(row["to_addr"])
    links = [{"title": str(l.get("title", "Link")), "url": str(l.get("url", ""))}
             for l in payload.get("links") or [] if isinstance(l, dict) and l.get("url")]
    # payload.text is the message without its link lines (those are shown as chips); calls only have a body
    text = payload["text"] if isinstance(payload.get("text"), str) and payload["text"].strip() else (row["body"] or "")
    role = to["role"] if to else (shared_role or "client")
    m = re.match(r"For (\w+) \((\w+)\):\n", text)
    if m:  # a shared phone or inbox: the dispatcher says which persona the message is for
        role, text = m.group(2), text[m.end():]
    attachments = [a for a in (_attachment(org_id, x) for x in payload.get("attachments") or []) if a]
    return {"kind": "out", "id": row["id"], "created": row["created"], "text": text.strip(), "channel": row["channel"],
            "for_role": role, "links": links, "attachments": attachments,
            "delivered": bool(row["ok"]) and not row["dry_run"], "error": (row.get("error") or "")[:160]}


# ----------------------------------------------------------------------------- routes


@router.get("/api/me")
def whoami(user: dict[str, Any] = Depends(me)) -> dict[str, Any]:
    mine = personas(user)
    c = client_persona(user)
    return {"user": {"id": c["id"], "name": c["name"], "role": c["role"], "client": c["client"]},
            "org_id": user["org_id"], "chat_number": onboarding.chat_number(),
            "personas": [{"id": p["id"], "name": p["name"], "role": p["role"]} for p in mine]}


@router.get("/api/me/clients")
def my_clients(user: dict[str, Any] = Depends(me)) -> dict[str, Any]:
    """The five Keane & Keith clients the demo can be run as, and which one this account is now."""
    from alfie.engine import generic_engine as ge

    return {"current": client_persona(user).get("client") or "carter",
            "clients": [{"id": cid, "person": spec["person"], "business": spec["business"], "line": spec["line"]}
                        for cid, spec in ge.CLIENTS.items() if ge.known(cid)]}


class ClientBody(BaseModel):
    client: str


@router.post("/api/me/client")
async def switch_client(body: ClientBody, user: dict[str, Any] = Depends(me)) -> dict[str, Any]:
    """Become another client: the account's client persona takes that client's name and books, and the welcome is sent."""
    try:
        welcome = onboarding.set_client(user, body.client.strip().lower())
    except LookupError as e:
        raise HTTPException(404, str(e))
    c = client_persona(user)
    await record_web(c["id"], welcome)
    return {"ok": True, "client": c["client"], "name": c["name"]}


@router.get("/api/me/feed")
def feed(since: float = 0.0, user: dict[str, Any] = Depends(me)) -> dict[str, Any]:
    mine = personas(user)
    ids = [p["id"] for p in mine]
    by_id = {p["id"]: p for p in mine}
    q = ",".join("?" * len(ids))
    started = min(p["created"] for p in mine)
    items: list[dict[str, Any]] = [
        {"kind": "in", "id": r["id"], "text": r["text"], "created": r["created"]}
        for r in store.rows(f"SELECT id, created, text FROM inbox WHERE channel='web' AND sender IN ({q}) AND created > ?", (*ids, since))
    ]
    for r in store.rows(f"SELECT * FROM outbox WHERE channel='web' AND to_addr IN ({q}) AND created > ?", (*ids, since)):
        items.append(_out_item(r, user["org_id"], by_id))
    # What went to the same person by email, iMessage, WhatsApp, Telegram or phone since they signed up.
    addresses = sorted({str(p[f]) for p in mine for f in ADDRESS_FIELDS if p.get(f)})
    if addresses:
        both = addresses + [f"whatsapp:{a}" for a in addresses]
        qa = ",".join("?" * len(both))
        for r in store.rows(f"SELECT * FROM outbox WHERE channel != 'web' AND to_addr IN ({qa}) AND created > ? AND created >= ?",
                            (*both, since, started)):
            items.append(_out_item(r, user["org_id"], by_id))
    items.sort(key=lambda i: i["created"])
    decisions = []
    for t in store.rows(f"SELECT t.*, e.title AS event_title, e.exposure_p AS exposure_p FROM tasks t LEFT JOIN events e ON e.id=t.event_id "
                        f"WHERE t.status='awaiting_confirmation' AND t.user_id IN ({q}) ORDER BY t.created", tuple(ids)):
        decisions.append({"kind": "decision", "task_id": t["id"], "code": dispatch.short_code(t["id"]),
                          "title": t.get("event_title") or t.get("request") or "A decision for you",
                          "proposed_action": t.get("request") or "", "exposure_p": t.get("exposure_p") or 0,
                          "for_role": by_id.get(t["user_id"], {}).get("role", ""), "created": t["created"]})
    return {"items": items[-200:], "decisions": decisions, "now": store.now()}


class AskBody(BaseModel):
    text: str


@router.post("/api/me/ask")
async def ask(body: AskBody, user: dict[str, Any] = Depends(me)) -> dict[str, Any]:
    text = body.text.strip()
    if not text:
        raise HTTPException(400, "text is required")
    if len(text) > 4000:
        raise HTTPException(400, "that message is too long")
    install_web_recording()
    c = client_persona(user)
    started = store.now()
    m = _YESNO.match(text)
    if m:  # a typed YES / NO answers a decision waiting for either persona
        ids = [p["id"] for p in personas(user)]
        task = dispatch._task_for_code(ids, m.group(2))
        if task:
            _log_inbound(c["id"], text)
            approved = m.group(1).lower() in ("yes", "y", "confirm", "approve")
            reply = await dispatch.handle_confirmation(task["id"], approved, via="web")
            await record_web(task["user_id"], reply, since=started)
            return {"reply": reply}
        _log_inbound(c["id"], text)
        reply = "Nothing is waiting for a yes or no right now. Reply menu to see what you can try."
        await record_web(c["id"], reply, since=started)
        return {"reply": reply}
    reply = await dispatch.handle_inbound(InboundMessage(channel="web", sender=c["id"], text=text))
    await record_web(c["id"], reply, since=started)
    return {"reply": reply}


class DecideBody(BaseModel):
    task_id: str
    approved: bool


@router.post("/api/me/decide")
async def decide(body: DecideBody, user: dict[str, Any] = Depends(me)) -> dict[str, Any]:
    ids = [p["id"] for p in personas(user)]
    task = store.one("SELECT * FROM tasks WHERE id=?", (body.task_id,))
    if not task or task["user_id"] not in ids:
        raise HTTPException(404, "no such decision on this account")
    install_web_recording()
    started = store.now()
    reply = await dispatch.handle_confirmation(body.task_id, body.approved, via="web")
    await record_web(task["user_id"], reply, since=started)
    return {"reply": reply}


@router.get("/api/me/files")
def my_files(user: dict[str, Any] = Depends(me)) -> list[dict[str, Any]]:
    from alfie.storage import files

    out = []
    for f in files.list_files(user["org_id"])[:100]:
        if f.get("folder") == "chat-media":
            continue
        out.append({"id": f["id"], "name": f["name"], "folder": f.get("folder", ""), "size": f["size"], "created": f["created"],
                    "kind": _kind(f["name"], f.get("mime") or ""), "share_url": _share(f["id"])})
    return out


install_web_recording()
