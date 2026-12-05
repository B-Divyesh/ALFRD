"""Onboarding and the management API behind the dashboard.

POST /api/connect is open (it is how a person signs up). Everything else needs
the API token.
"""
from __future__ import annotations

import logging
import os
import re
import secrets
import string
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from alfie.api.auth import require_token
from alfie.core import dispatch, store
from alfie.core.models import InboundMessage

router = APIRouter()
auth = [Depends(require_token)]
log = logging.getLogger("alfie.connect")

CLIENTS = ("carter", "hughes", "larkhall", "marram-moth", "jordan-lee")
ROLES = ("client", "accountant")
CHANNELS = ("telegram", "whatsapp", "imessage", "email", "web")


def _phone(value: str) -> str:
    """Light normalisation to E.164: keep + and digits; UK 07... -> +447..."""
    v = re.sub(r"[^\d+]", "", (value or "").replace("whatsapp:", ""))
    if v.startswith("00"):
        v = "+" + v[2:]
    elif v.startswith("0") and len(v) == 11:
        v = "+44" + v[1:]
    return v


def _contact(value: str) -> str:
    v = (value or "").strip()
    return v.lower() if "@" in v else _phone(v)


def _connect_code() -> str:
    alphabet = string.ascii_uppercase.replace("O", "").replace("I", "")
    for _ in range(20):
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if not store.one("SELECT id FROM users WHERE connect_code=?", (code,)):
            return code
    raise HTTPException(500, "could not allocate a connect code")


class ConnectBody(BaseModel):
    org_name: str = ""                 # blank: a fresh demo organisation just for this person
    name: str
    role: str = "client"
    client: str | None = None          # omitted: the demo client (Helen Carter's books)
    phone: str = ""
    whatsapp: str = ""
    imessage: str = ""
    email: str = ""
    preferred_channel: str = "web"     # the private chat page, unless they pick a chat app
    call_threshold_gbp: float | None = None


@router.post("/api/connect")
async def connect(body: ConnectBody):
    """Sign up. A client account is a demo on the chosen client's books: the accountant persona is
    created alongside it, and the welcome with the demo steps is waiting in the person's chat."""
    from alfie.agent import onboarding

    org_name, name = body.org_name.strip(), body.name.strip()
    if not name:
        raise HTTPException(400, "name is required")
    if body.role not in ROLES:
        raise HTTPException(400, f"role must be one of {ROLES}")
    if body.client is None:
        body.client = onboarding.DEMO_CLIENT if body.role == "client" else ""
    if body.client and body.client not in CLIENTS:
        raise HTTPException(400, f"client must be one of {CLIENTS}")
    if body.role == "client" and not body.client:
        raise HTTPException(400, "a client user needs a client folder")
    if body.preferred_channel not in CHANNELS:
        raise HTTPException(400, f"preferred_channel must be one of {CHANNELS}")
    threshold_p = None
    if body.call_threshold_gbp is not None:
        if body.call_threshold_gbp < 0:
            raise HTTPException(400, "call threshold must be zero or more")
        threshold_p = int(round(body.call_threshold_gbp * 100))

    onboarding.ensure_columns()
    if not org_name:  # every self-serve sign-up gets its own organisation, so chats never mix
        org_name = f"{name} - demo {secrets.token_hex(3)}"
    org = store.one("SELECT * FROM orgs WHERE lower(name)=lower(?)", (org_name,))
    with store.db() as conn:
        if not org:
            org = {"id": store.new_id("org"), "name": org_name}
            conn.execute("INSERT INTO orgs (id, name, created) VALUES (?,?,?)", (org["id"], org_name, store.now()))
    code = _connect_code()
    user_id = store.new_id("usr")
    phone = _phone(body.phone)
    email = body.email.strip().lower()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise HTTPException(400, "email doesn't look like an email address")
    from alfie.channels import email as email_channel

    email_channel.ensure_column()
    with store.db() as conn:
        conn.execute(
            "INSERT INTO users (id, org_id, name, role, client, phone, whatsapp, imessage, email, preferred_channel,"
            " call_threshold_p, connect_code, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                user_id, org["id"], name, body.role, body.client, phone,
                _phone(body.whatsapp) or "", _contact(body.imessage), email, body.preferred_channel,
                threshold_p, code, store.now(),
            ),
        )
    store.audit("web", "connect", {"user": user_id, "org": org["id"], "role": body.role, "client": body.client})
    bot = os.environ.get("TELEGRAM_BOT_USERNAME", "").strip().lstrip("@")
    telegram_link = (
        f"https://t.me/{bot}?start={code}" if bot else f"Open the Telegram bot and send: /start {code}"
    )
    welcome_sent: list[str] = []
    if body.role == "client":
        user = dispatch.get_user(user_id)
        try:
            onboarding.ensure_reviewer(user)
            await onboarding.welcome(user, "web", user_id)
            welcome_sent.append("web")
            from alfie.channels import base as channels

            if email and channels.configured("email"):
                sent = await channels.send("email", email, onboarding.welcome_text(user)
                                           + "\n\nYour private chat page: " + onboarding.chat_url(user_id))
                if sent.ok and not sent.dry_run:
                    welcome_sent.append("email")
        except Exception as e:  # the account exists; a failed welcome must not fail the sign-up
            log.warning("welcome after sign-up failed: %s", e)
    return {
        "user_id": user_id,
        "org_id": org["id"],
        "connect_code": code,
        "telegram_link": telegram_link,
        "api_token_hint": "ask the operator",
        "user_key": onboarding.user_key(user_id),
        "chat_url": onboarding.chat_url(user_id),
        "chat_number": onboarding.chat_number(),
        "welcome_sent": welcome_sent,
    }


# ----------------------------------------------------------------------------- users


@router.get("/api/users", dependencies=auth)
def list_users(org_id: str = ""):
    if org_id:
        return store.rows("SELECT * FROM users WHERE org_id=? ORDER BY created", (org_id,))
    return store.rows("SELECT * FROM users ORDER BY created")


class UserPatch(BaseModel):
    name: str | None = None
    phone: str | None = None
    telegram_chat_id: str | None = None
    whatsapp: str | None = None
    imessage: str | None = None
    email: str | None = None
    preferred_channel: str | None = None
    call_threshold_gbp: float | None = None
    subscribed_rules: bool | None = None
    client: str | None = None


@router.patch("/api/users/{user_id}", dependencies=auth)
def patch_user(user_id: str, body: UserPatch):
    if not dispatch.get_user(user_id):
        raise HTTPException(404, "user not found")
    updates: dict[str, Any] = {}
    data = body.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is None:
            continue
        if key == "preferred_channel" and value not in CHANNELS:
            raise HTTPException(400, f"preferred_channel must be one of {CHANNELS}")
        if key == "client" and value and value not in CLIENTS:
            raise HTTPException(400, f"client must be one of {CLIENTS}")
        if key == "call_threshold_gbp":
            updates["call_threshold_p"] = int(round(float(value) * 100))
        elif key in ("phone", "whatsapp"):
            updates[key] = _phone(value)
        elif key == "imessage":
            updates[key] = _contact(value)
        elif key == "email":
            from alfie.channels import email as email_channel

            email_channel.ensure_column()
            updates[key] = str(value).strip().lower()
        elif key == "subscribed_rules":
            updates[key] = 1 if value else 0
        else:
            updates[key] = str(value)
    if updates:
        cols = ", ".join(f"{k}=?" for k in updates)
        with store.db() as conn:
            conn.execute(f"UPDATE users SET {cols} WHERE id=?", (*updates.values(), user_id))
        store.audit("web", "user_updated", {"user": user_id, "fields": sorted(updates)})
    return dispatch.get_user(user_id)


# ----------------------------------------------------------------------------- events & tasks


def _event(row: dict[str, Any]) -> dict[str, Any]:
    row = dict(row)
    row["payload"] = store.loads(row.get("payload"))
    return row


@router.get("/api/events", dependencies=auth)
def list_events(user_id: str = "", limit: int = 100):
    limit = max(1, min(int(limit), 500))
    if user_id:
        rows = store.rows("SELECT * FROM events WHERE user_id=? ORDER BY created DESC LIMIT ?", (user_id, limit))
    else:
        rows = store.rows("SELECT * FROM events ORDER BY created DESC LIMIT ?", (limit,))
    return [_event(r) for r in rows]


@router.get("/api/events/{event_id}", dependencies=auth)
def get_event(event_id: str):
    row = store.one("SELECT * FROM events WHERE id=?", (event_id,))
    if not row:
        raise HTTPException(404, "event not found")
    ev = _event(row)
    ev["tasks"] = store.rows("SELECT * FROM tasks WHERE event_id=? ORDER BY created DESC", (event_id,))
    return ev


@router.get("/api/tasks", dependencies=auth)
def list_tasks(user_id: str = "", status: str = "", limit: int = 100):
    sql, params = "SELECT * FROM tasks WHERE 1=1", []
    if user_id:
        sql += " AND user_id=?"
        params.append(user_id)
    if status:
        sql += " AND status=?"
        params.append(status)
    sql += " ORDER BY created DESC LIMIT ?"
    params.append(max(1, min(int(limit), 500)))
    rows = store.rows(sql, tuple(params))
    for r in rows:
        r["payload"] = store.loads(r.get("payload"))
        r["code"] = dispatch.short_code(r["id"])
    return rows


class DecideBody(BaseModel):
    approved: bool


@router.post("/api/tasks/{task_id}/decide", dependencies=auth)
async def decide(task_id: str, body: DecideBody):
    reply = await dispatch.handle_confirmation(task_id, body.approved, via="web")
    return {"reply": reply}


class AskBody(BaseModel):
    user_id: str
    text: str


@router.post("/api/ask", dependencies=auth)
async def ask(body: AskBody):
    if not body.text.strip():
        raise HTTPException(400, "text is required")
    reply = await dispatch.handle_inbound(InboundMessage(channel="web", sender=body.user_id, text=body.text))
    return {"reply": reply}


@router.get("/api/audit", dependencies=auth)
def audit(limit: int = 100):
    return store.rows("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 500)),))
