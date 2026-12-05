"""Create the demo organisation: Fiona (accountant) and Helen Carter (client).

    .venv/bin/python scripts/seed_demo.py [--fiona-phone +44...] [--fiona-telegram CHAT_ID]
                                          [--helen-phone +44...] [--helen-telegram CHAT_ID] [--channel telegram]

Prints each person's connect code: send `/start CODE` to the Telegram bot to link a chat.
Safe to re-run: existing demo users are updated, not duplicated.
"""
from __future__ import annotations

import argparse
import secrets
import string
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from proven.core import store  # noqa: E402

ORG_ID = "org_keane_keith"


def code() -> str:
    return "".join(secrets.choice(string.ascii_uppercase) for _ in range(6))


def upsert(uid: str, name: str, role: str, client: str, phone: str, telegram: str, whatsapp: str, imessage: str, channel: str) -> dict:
    existing = store.one("SELECT * FROM users WHERE id=?", (uid,))
    with store.db() as conn:
        if existing:
            conn.execute(
                "UPDATE users SET phone=COALESCE(NULLIF(?,''),phone), telegram_chat_id=COALESCE(NULLIF(?,''),telegram_chat_id),"
                " whatsapp=COALESCE(NULLIF(?,''),whatsapp), imessage=COALESCE(NULLIF(?,''),imessage), preferred_channel=? WHERE id=?",
                (phone, telegram, whatsapp, imessage, channel, uid))
        else:
            conn.execute(
                "INSERT INTO users (id, org_id, name, role, client, phone, telegram_chat_id, whatsapp, imessage, preferred_channel, connect_code, created)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (uid, ORG_ID, name, role, client, phone, telegram, whatsapp, imessage, channel, code(), store.now()))
    return store.one("SELECT * FROM users WHERE id=?", (uid,))


def main() -> None:
    ap = argparse.ArgumentParser()
    for who in ("fiona", "helen"):
        for f in ("phone", "telegram", "whatsapp", "imessage"):
            ap.add_argument(f"--{who}-{f}", default="")
    ap.add_argument("--channel", default="telegram")
    a = ap.parse_args()
    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT OR IGNORE INTO orgs (id, name, created) VALUES (?,?,?)", (ORG_ID, "Keane & Keith", store.now()))
    fiona = upsert("usr_fiona", "Fiona Keane", "accountant", "", a.fiona_phone, a.fiona_telegram, a.fiona_whatsapp, a.fiona_imessage, a.channel)
    helen = upsert("usr_helen", "Helen Carter", "client", "carter", a.helen_phone, a.helen_telegram, a.helen_whatsapp, a.helen_imessage, a.channel)
    for u in (fiona, helen):
        print(f"{u['name']:<14} id={u['id']}  role={u['role']:<10} connect code: {u['connect_code']}  "
              f"telegram={u['telegram_chat_id'] or '-'} phone={u['phone'] or '-'}")


if __name__ == "__main__":
    main()
