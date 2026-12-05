"""Email channel: SMTP out (faked), JSON webhook in, replies go back by email."""
from __future__ import annotations

import asyncio
import base64
import smtplib
import time
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
SYNC = {"X-Alfie-Sync": "1"}
AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(ROOT / "data" / "pack"))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("API_TOKEN", "test-token")
    for v in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "EMAIL_FROM", "EMAIL_FROM_NAME", "DRY_RUN",
              "TELEGRAM_BOT_TOKEN", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "LINQ_API_KEY", "ELEVENLABS_API_KEY",
              "DEVIN_API_KEY", "LIVE_ALLOWLIST"):
        monkeypatch.setenv(v, "")
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401  (register their tables before init_db)
    import alfie.agent.intake  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.channels import email as email_channel
    from alfie.core import store

    store.init_db()
    email_channel.ensure_column()
    email_channel.ensure_column()  # idempotent
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','Keane & Keith',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, email, preferred_channel, created) "
                     "VALUES ('h','o','Helen Carter','client','carter','helen.carter@mailbox.test','email',?)", (time.time(),))
    yield monkeypatch
    config.reload_settings()


class FakeSMTP:
    sent: list = []
    steps: list = []

    def __init__(self, host, port, timeout=None):
        FakeSMTP.steps.append(("connect", host, port))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo(self):
        FakeSMTP.steps.append(("ehlo",))

    def starttls(self):
        FakeSMTP.steps.append(("starttls",))

    def login(self, user, password):
        FakeSMTP.steps.append(("login", user))

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


def _outbox():
    from alfie.core import store

    return store.rows("SELECT * FROM outbox ORDER BY created")


def test_dry_run_send_records_outbox(env):
    from alfie.channels import base

    assert "email" in base.CHANNELS and not base.configured("email")
    r = asyncio.run(base.send("email", "helen.carter@mailbox.test", "Put aside £6,979.11 by 31 January.\nDetails below."))
    assert r.ok and r.dry_run and r.channel == "email"
    row = _outbox()[-1]
    assert row["channel"] == "email" and row["to_addr"] == "helen.carter@mailbox.test" and row["dry_run"] == 1


def test_configured_send_builds_mime_with_attachment(env, tmp_path):
    from alfie.channels import base

    env.setenv("SMTP_HOST", "smtp.example.test")
    env.setenv("SMTP_USER", "alfie@keaneandkeith.test")
    env.setenv("SMTP_PASSWORD", "app-password")
    FakeSMTP.sent, FakeSMTP.steps = [], []
    env.setattr(smtplib, "SMTP", FakeSMTP)
    pdf = tmp_path / "statement.pdf"
    pdf.write_bytes(b"%PDF-1.4 test")
    r = asyncio.run(base.send("email", "helen.carter@mailbox.test", "Your October statement\nIt reconciles to the bank.",
                              attachments=[pdf, "https://alfie.example/s/abc"]))
    assert r.ok and not r.dry_run and r.provider_id.startswith("<")
    assert ("connect", "smtp.example.test", 587) in FakeSMTP.steps and ("starttls",) in FakeSMTP.steps
    assert ("login", "alfie@keaneandkeith.test") in FakeSMTP.steps
    msg = FakeSMTP.sent[0]
    assert msg["To"] == "helen.carter@mailbox.test" and msg["Subject"] == "Your October statement"
    assert msg["From"] == "Alfie at Keane & Keith <alfie@keaneandkeith.test>"
    atts = list(msg.iter_attachments())
    assert len(atts) == 1 and atts[0].get_filename() == "statement.pdf" and atts[0].get_content_type() == "application/pdf"
    body = msg.get_body(preferencelist=("plain",)).get_content()
    assert "It reconciles to the bank." in body and "https://alfie.example/s/abc" in body
    row = _outbox()[-1]
    assert row["channel"] == "email" and row["ok"] == 1 and row["dry_run"] == 0


def test_send_failure_is_returned_not_raised(env):
    from alfie.channels import base

    env.setenv("SMTP_HOST", "smtp.example.test")
    env.setenv("SMTP_USER", "alfie@keaneandkeith.test")
    env.setenv("SMTP_PASSWORD", "wrong")

    class Refuses(FakeSMTP):
        def login(self, user, password):
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")

    env.setattr(smtplib, "SMTP", Refuses)
    r = asyncio.run(base.send("email", "helen.carter@mailbox.test", "hello"))
    assert not r.ok and "SMTPAuthenticationError" in r.error


def test_strip_quoted_and_subject():
    from alfie.channels import email as email_channel

    text = "YES 7F2K9A\n\nOn Sat, 5 Dec 2026 at 13:10, Alfie <alfie@kk.test> wrote:\n> Shall I go ahead?\n> Reply YES 7F2K9A"
    assert email_channel.strip_quoted(text) == "YES 7F2K9A"
    assert email_channel.strip_quoted("thanks\n> old line\nmore") == "thanks\nmore"
    assert email_channel.bare_address("Helen Carter <Helen.Carter@Mailbox.test>") == "helen.carter@mailbox.test"
    assert email_channel.subject_from("\n  First line here \nsecond") == "First line here"
    assert len(email_channel.subject_from("x" * 300)) == 90


def _app():
    from alfie.api import webhooks

    app = FastAPI()
    app.include_router(webhooks.router)
    return TestClient(app)


def test_inbound_hi_gets_the_menu_by_email(env):
    c = _app()
    r = c.post("/webhooks/email", headers={**AUTH, **SYNC}, json={
        "from": "Helen Carter <Helen.Carter@mailbox.test>", "subject": "Re: your books",
        "text": "hi\n\nOn Fri, 4 Dec 2026 at 09:00, Alfie <alfie@kk.test> wrote:\n> earlier message"})
    assert r.status_code == 200 and r.json()["ok"]
    rows = [o for o in _outbox() if o["channel"] == "email"]
    assert rows and rows[-1]["to_addr"] == "helen.carter@mailbox.test" and "Pick something to try" in rows[-1]["body"]
    from alfie.core import store

    inbox = store.rows("SELECT channel, sender, text, user_id FROM inbox")
    assert inbox[-1] == {"channel": "email", "sender": "helen.carter@mailbox.test", "text": "hi", "user_id": "h"}


def test_inbound_auth_and_attachments(env, tmp_path):
    c = _app()
    assert c.post("/webhooks/email", headers={"Authorization": "Bearer nope"}, json={"from": "a@b.test", "text": "hi"}).status_code == 401
    assert c.post("/webhooks/email", json={"from": "a@b.test", "text": "hi"}).status_code == 401
    assert c.post("/webhooks/email?token=test-token", headers=SYNC, json={"subject": "no sender"}).json().get("ignored")
    from alfie.channels import email as email_channel

    sender, text, media, raw = email_channel.parse_inbound({
        "from": "helen.carter@mailbox.test", "subject": "Fwd: November statement", "text": "",
        "attachments": [{"filename": "../../evil name.pdf", "content_base64": base64.b64encode(b"%PDF-1.4 x").decode()},
                        {"filename": "link.pdf", "url": "https://files.example/statement.pdf"}]})
    assert text == "November statement" and len(media) == 2 and media[1] == "https://files.example/statement.pdf"
    saved = Path(media[0])
    assert saved.is_file() and saved.parent == tmp_path / "inbox_media" and ".." not in saved.name and saved.read_bytes().startswith(b"%PDF")
    assert raw["MediaContentType0"] == "application/pdf"


def test_address_for_and_lookup(env):
    from alfie.core import dispatch

    user = dispatch.find_user_by_address("email", "HELEN.CARTER@mailbox.test")
    assert user and user["id"] == "h"
    assert dispatch.address_for(user) == ("email", "helen.carter@mailbox.test")
    assert dispatch.address_for({**user, "preferred_channel": "telegram"}) == ("email", "helen.carter@mailbox.test")
    assert dispatch.address_for({**user, "whatsapp": "+447700900318", "preferred_channel": "whatsapp"})[0] == "whatsapp"
    assert dispatch.find_user_by_address("email", "nobody@mailbox.test") is None


def test_connect_and_patch_accept_email(env):
    from alfie.api import connect_routes
    from alfie.core import dispatch

    app = FastAPI()
    app.include_router(connect_routes.router)
    c = TestClient(app)
    r = c.post("/api/connect", json={"org_name": "Keane & Keith", "name": "Fiona Keane", "role": "accountant",
                                     "email": " Fiona@KeaneKeith.test ", "preferred_channel": "email"})
    assert r.status_code == 200, r.text
    user = dispatch.get_user(r.json()["user_id"])
    assert user["email"] == "fiona@keanekeith.test" and dispatch.address_for(user) == ("email", "fiona@keanekeith.test")
    assert c.post("/api/connect", json={"org_name": "K", "name": "X", "role": "accountant", "email": "not-an-email"}).status_code == 400
    p = c.patch(f"/api/users/{user['id']}", headers=AUTH, json={"email": "Fiona.K@keanekeith.test"})
    assert p.status_code == 200 and p.json()["email"] == "fiona.k@keanekeith.test"


def test_resend_transport_builds_the_api_request(tmp_path, monkeypatch):
    import asyncio
    import base64
    import json

    import httpx

    from alfie.channels import base, email as email_channel

    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("EMAIL_FROM", "alfie@mail.example.org")
    monkeypatch.setenv("SMTP_HOST", "")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"id": "em_123"})

    base.set_transport(httpx.MockTransport(handler))
    try:
        pdf = tmp_path / "answer.pdf"
        pdf.write_bytes(b"%PDF-1.4 test")
        assert email_channel.configured()
        pid, extra = asyncio.run(email_channel.send_live("helen@example.org", "", "Your tax answer\nPut aside the amount shown.", [pdf]))
    finally:
        base.set_transport(None)
    assert pid == "em_123" and extra["via"] == "resend" and extra["attached"] == ["answer.pdf"]
    req = seen[0]
    assert str(req.url) == "https://api.resend.com/emails" and req.headers["authorization"] == "Bearer re_test"
    body = json.loads(req.content)
    assert body["to"] == ["helen@example.org"] and body["subject"] == "Your tax answer" and "alfie@mail.example.org" in body["from"]
    assert base64.b64decode(body["attachments"][0]["content"]) == b"%PDF-1.4 test"


def test_website_users_with_an_email_get_important_messages_by_email_too(tmp_path, monkeypatch):
    import asyncio

    import httpx

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("DRY_RUN", "")
    from alfie import config

    config.reload_settings()
    from alfie.agent import onboarding
    from alfie.channels import base
    from alfie.core import store
    from alfie.core.models import Link

    onboarding.ensure_columns()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, email, preferred_channel, created) "
                     "VALUES ('u','o','Helen','client','carter','helen@example.org','web',0)")
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    monkeypatch.setenv("EMAIL_FROM", "alfie@mail.example.org")
    monkeypatch.setenv("EMAIL_COPIES", "1")
    sent = []
    base.set_transport(httpx.MockTransport(lambda r: (sent.append(r), httpx.Response(200, json={"id": "em_1"}))[1]))
    try:
        asyncio.run(base.send("web", "u", "Give me a sec…"))  # a short chat reply: stays in the chat
        assert sent == []
        asyncio.run(base.send("web", "u", "Here is your workbook.", links=[Link("Workbook", "https://alfie.example/s/abc")]))
    finally:
        base.set_transport(None)
    assert len(sent) == 1
    import json

    body = json.loads(sent[0].content)
    assert body["to"] == ["helen@example.org"] and "Workbook: https://alfie.example/s/abc" in body["text"]
    assert "Open your Alfie chat to reply or approve: https://alfie.example/app/chat.html?ukey=" in body["text"]
    rows = store.rows("SELECT channel, ok, dry_run FROM outbox ORDER BY created")
    assert [r["channel"] for r in rows] == ["web", "web", "email"]
