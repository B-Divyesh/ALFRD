"""Sign-up and the guided demo.

Two ways in, same result:
  * text (or email) Alfie from any address it has not seen: an account is created on the spot;
  * sign up on the website: the same account, plus a private chat page.

Every new account is a demo on Helen Carter's books (the Keane & Keith pack). The person plays
Helen, and her accountant Fiona too, so approvals and urgent alerts reach them as well: the
reviewer persona is created at the same addresses.
"""
from __future__ import annotations

import re
import secrets
from typing import Any

from alfie import config
from alfie.core import store

DEMO_CLIENT = "carter"
ADDRESS_FIELD = {"imessage": "imessage", "whatsapp": "whatsapp", "telegram": "telegram_chat_id", "email": "email"}


def ensure_columns() -> None:
    store.init_db()
    for col in ("user_key TEXT DEFAULT ''", "email TEXT DEFAULT ''"):
        try:
            with store.db() as conn:
                conn.execute(f"ALTER TABLE users ADD COLUMN {col}")
        except Exception:
            pass  # already there


def bare(addr: str) -> str:
    return normalise_phone((addr or "").replace("whatsapp:", "").strip())


def normalise_phone(number: str) -> str:
    """'+44 07700 900772', '07700900772' and '00447700900772' are all +447700900772. Non-numbers pass through."""
    raw = (number or "").strip()
    if not raw or "@" in raw or not re.fullmatch(r"[+\d\s().-]+", raw):
        return raw
    digits = re.sub(r"[^\d+]", "", raw)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if digits.startswith("+440"):
        digits = "+44" + digits[4:]
    if digits.startswith("0") and len(digits) == 11:
        digits = "+44" + digits[1:]
    return digits


def user_key(user_id: str) -> str:
    """A private key for one person's web chat (created on first use)."""
    ensure_columns()
    row = store.one("SELECT user_key FROM users WHERE id=?", (user_id,))
    if not row:
        return ""
    if row["user_key"]:
        return row["user_key"]
    key = secrets.token_urlsafe(24)
    with store.db() as conn:
        conn.execute("UPDATE users SET user_key=? WHERE id=?", (key, user_id))
    return key


def user_for_key(key: str) -> dict[str, Any] | None:
    ensure_columns()
    return store.one("SELECT * FROM users WHERE user_key=? AND user_key != ''", ((key or "").strip(),)) if key else None


def chat_url(user_id: str) -> str:
    return f"{config.settings.public_base_url}/app/chat.html?ukey={user_key(user_id)}"


def chat_number() -> str:
    return config.settings.linq_from_number


def ensure_reviewer(user: dict[str, Any]) -> dict[str, Any]:
    """The accountant persona for this account's organisation, created at the same addresses if missing."""
    ensure_columns()
    existing = store.one("SELECT * FROM users WHERE org_id=? AND role='accountant' ORDER BY created LIMIT 1", (user["org_id"],))
    if existing:
        return existing
    rid = store.new_id("usr")
    with store.db() as conn:
        conn.execute(
            "INSERT INTO users (id, org_id, name, role, client, phone, telegram_chat_id, whatsapp, imessage, email, preferred_channel, created)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (rid, user["org_id"], "Fiona Keane", "accountant", "", user.get("phone", ""), user.get("telegram_chat_id", ""),
             user.get("whatsapp", ""), user.get("imessage", ""), user.get("email", ""), user.get("preferred_channel", "web"), store.now()))
    return store.one("SELECT * FROM users WHERE id=?", (rid,))


def signup_from_message(channel: str, sender: str) -> dict[str, Any]:
    """Create a demo account for an address Alfie has not seen before."""
    ensure_columns()
    addr = bare(sender)
    org_id, uid = store.new_id("org"), store.new_id("usr")
    fields = {"phone": addr if channel in ("imessage", "whatsapp") and addr.startswith("+") else "",
              "telegram_chat_id": "", "whatsapp": "", "imessage": "", "email": ""}
    fields[ADDRESS_FIELD.get(channel, "imessage")] = addr.lower() if channel == "email" else addr
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES (?,?,?)", (org_id, f"Alfie demo {addr[-4:]}", store.now()))
        conn.execute(
            "INSERT INTO users (id, org_id, name, role, client, phone, telegram_chat_id, whatsapp, imessage, email, preferred_channel, created)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid, org_id, "Helen Carter", "client", DEMO_CLIENT, fields["phone"], fields["telegram_chat_id"], fields["whatsapp"],
             fields["imessage"], fields["email"], channel, store.now()))
    user = store.one("SELECT * FROM users WHERE id=?", (uid,))
    ensure_reviewer(user)
    store.audit("signup", "account_created", {"user": uid, "channel": channel})
    return user


WELCOME = (
    "Welcome to Alfie - your finance team, in a message.\n\n"
    "You're trying it on a demo client's books: Helen Carter, a landlord with three flats. "
    "You play Helen, and her accountant Fiona too, so approvals and urgent alerts come to you as well.\n\n"
    "Three things to try first:\n"
    "- Reply 1 and I'll send a short video on where October's money went.\n"
    "- Reply 2 to ask how much to put aside for tax, then approve the answer with the YES code.\n"
    "- Reply 5 and I'll check the books and flag anything costly.\n"
)


CLIENT_WORDS = {
    "carter": ("carter", "helen", "landlord", "flats"),
    "larkhall": ("larkhall", "maya", "fernandes", "coffee", "roaster", "roasters"),
    "hughes": ("hughes", "sam", "builder", "build"),
    "marram-moth": ("marram", "moth", "ellie", "marsh", "prints", "homeware"),
    "jordan-lee": ("jordan", "lee", "designer", "freelancer", "freelance"),
}


def resolve_client(text: str) -> str:
    """'larkhall', 'be Sam', 'the coffee roaster' -> a client id, or '' if it names none of them."""
    words = set(re.findall(r"[a-z]+", (text or "").lower()))
    hits = [cid for cid, keys in CLIENT_WORDS.items() if words & set(keys)]
    return hits[0] if len(hits) == 1 else ""


def clients_text() -> str:
    from alfie.engine import generic_engine as ge

    rows = [f"- {spec['person']} ({cid}): {spec['line']}" for cid, spec in ge.CLIENTS.items()]
    return ("You can be any of Keane & Keith's five clients. Say \"be Sam\" or \"switch to larkhall\":\n" + "\n".join(rows))


def welcome_text(user: dict[str, Any]) -> str:
    from alfie.agent import demo

    client = user.get("client") or DEMO_CLIENT
    if client == DEMO_CLIENT:
        return WELCOME + "\n" + demo.menu_text(user)
    from alfie.engine import generic_engine as ge

    person, business = ge.owner(client)
    return (f"Welcome to Alfie - your finance team, in a message.\n\n"
            f"You're now {person} of {business}. {ge.CLIENTS[client]['line']} "
            "You play the accountant, Fiona, too, so anything she should see comes to you as well.\n\n" + demo.menu_text(user))


def set_client(user: dict[str, Any], client: str) -> str:
    """Become another of the firm's clients: the client persona takes that client's name and books. Returns the welcome."""
    from alfie.agent import demo
    from alfie.engine import generic_engine as ge

    if not ge.known(client):
        raise LookupError(f"I don't have a client called {client!r}. " + clients_text())
    ensure_columns()
    persona = store.one("SELECT * FROM users WHERE org_id=? AND role='client' ORDER BY created LIMIT 1", (user["org_id"],)) or user
    with store.db() as conn:
        conn.execute("UPDATE users SET client=?, name=? WHERE id=?", (client, ge.owner(client)[0], persona["id"]))
    persona = store.one("SELECT * FROM users WHERE id=?", (persona["id"],))
    ensure_reviewer(persona)
    demo.set_state(persona["id"], menu_at=store.now(), awaiting="")
    store.audit("signup", "client_switched", {"user": persona["id"], "client": client})
    return welcome_text(persona)


async def welcome(user: dict[str, Any], channel: str, to: str) -> str:
    """Send the welcome and the demo menu, and open the menu so a bare number picks an option."""
    from alfie.agent import demo
    from alfie.channels import base as channels

    text = welcome_text(user)
    demo.set_state(user["id"], menu_at=store.now(), awaiting="")
    await channels.send(channel, to, text)
    return text
