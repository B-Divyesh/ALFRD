"""Serves call TwiML to Twilio by single-use token (trial accounts can't pass TwiML inline)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

from proven.core import store

store.register_schema("""
CREATE TABLE IF NOT EXISTS twiml_docs (token TEXT PRIMARY KEY, twiml TEXT NOT NULL, created REAL NOT NULL, fetched INTEGER NOT NULL DEFAULT 0);
""")

router = APIRouter()


def save(twiml: str) -> str:
    import secrets

    token = secrets.token_urlsafe(24)
    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT INTO twiml_docs (token, twiml, created) VALUES (?,?,?)", (token, twiml, store.now()))
    return token


@router.api_route("/webhooks/twilio/twiml/{token}", methods=["GET", "POST"])
def twiml(token: str) -> Response:
    row = store.one("SELECT * FROM twiml_docs WHERE token=?", (token,))
    if not row or store.now() - row["created"] > 600:
        raise HTTPException(404, "unknown or expired")
    with store.db() as conn:
        conn.execute("UPDATE twiml_docs SET fetched=fetched+1 WHERE token=?", (token,))
    return Response(row["twiml"], media_type="application/xml")
