"""Text Alfie from a new number: an account is created and the demo steps arrive."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "pack" / "clients" / "carter").exists(), reason="pack not downloaded")


@pytest.fixture()
def fresh(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(ROOT / "data" / "pack"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("ALFIE_SYNC_BACKGROUND", "1")
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401
    import alfie.agent.intake  # noqa: F401
    import alfie.engine.filing  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.agent import orchestrator
    from alfie.core import store

    orchestrator.clear_cache()
    store.init_db()


def _out():
    from alfie.core import store

    return [(r["channel"], r["to_addr"], r["body"]) for r in store.rows("SELECT channel, to_addr, body FROM outbox ORDER BY created")]


def test_first_text_creates_account_and_sends_demo_steps(fresh):
    from alfie.agent import onboarding
    from alfie.core import dispatch, store
    from alfie.core.models import InboundMessage

    asyncio.run(dispatch.handle_inbound(InboundMessage("imessage", "+447700900555", "hi")))
    users = store.rows("SELECT * FROM users ORDER BY created")
    assert [(u["role"], u["imessage"], u["client"]) for u in users] == [("client", "+447700900555", "carter"), ("accountant", "+447700900555", "")]
    assert users[0]["org_id"] == users[1]["org_id"] and users[0]["phone"] == "+447700900555"
    ch, to, body = _out()[-1]
    assert (ch, to) == ("imessage", "+447700900555")
    assert "Welcome to Alfie" in body and "Three things to try first" in body and "8 File my quarterly update" in body
    # the menu is already open: a bare number picks an option straight away
    asyncio.run(dispatch.handle_inbound(InboundMessage("imessage", "+447700900555", "9")))
    assert "open, due 7 Feb 2027" in _out()[-1][2]
    asyncio.run(dispatch.handle_inbound(InboundMessage("imessage", "+447700900555", "8")))
    bodies = [b for _, _, b in _out()]
    assert any("quarterly update for HMRC is prepared" in b for b in bodies)
    assert any(b.startswith("For Fiona (accountant):") and "ready for your approval" in b for b in bodies)
    # the second message from the same number does not create another account
    assert store.one("SELECT count(*) AS n FROM users")["n"] == 2
    key = onboarding.user_key(users[0]["id"])
    assert onboarding.user_for_key(key)["id"] == users[0]["id"] and onboarding.user_for_key("nope") is None


def test_people_who_text_first_can_be_answered_live(fresh, monkeypatch):
    from alfie.channels import base
    from alfie.core import store

    monkeypatch.setenv("LIVE_ALLOWLIST", "+447700900001")
    monkeypatch.setenv("ALFIE_GUARD_WITH_MOCK", "1")
    assert base.live_send_blocked("imessage", "+447700900777") == "not in LIVE_ALLOWLIST"
    with store.db() as conn:
        conn.execute("INSERT INTO inbox (id, created, channel, sender, text, user_id, payload) VALUES ('i1',0,'imessage','+447700900777','hi','','{}')")
    assert base.live_send_blocked("imessage", "+447700900777") == ""


def test_demo_call_button_runs_the_whole_flow(fresh, monkeypatch):
    """One click: a fresh critical case, the call (dry run here), yes -> client message with a new document."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from alfie.agent import onboarding
    from alfie.api import demo_routes
    from alfie.core import dispatch, store
    from alfie.core.models import InboundMessage

    asyncio.run(dispatch.handle_inbound(InboundMessage("imessage", "+447700900555", "hi")))
    helen = store.one("SELECT * FROM users WHERE role='client'")
    app = FastAPI(); app.include_router(demo_routes.router)
    c = TestClient(app)
    assert c.post("/api/me/demo/call").status_code == 401
    assert c.get("/api/public/info").json()["product"] == "Alfie"
    r = c.post("/api/me/demo/call", headers={"X-Alfie-Key": onboarding.user_key(helen["id"])}).json()
    assert r["ok"] and r["route"] == "call" and r["task"]
    voice = store.one("SELECT body FROM outbox WHERE channel='voice' ORDER BY created DESC LIMIT 1")["body"]
    assert voice.startswith("Hi Fiona, it's Alfie.") and len(voice) < 200, "the demo call is short"
    again = c.post("/api/me/demo/call", headers={"X-Alfie-Key": onboarding.user_key(helen["id"])}).json()
    assert again["task"] and again["task"] != r["task"], "the button works every time"
    asyncio.run(dispatch.handle_call_result(again["event"], "user: go ahead", {"decision": "approve", "call_id": "CA1"}))
    bodies = [b for _, _, b in _out()]
    to_helen = next(b for b in bodies if b.startswith("Hi Helen, it's Keane & Keith. The £2,480.77"))
    assert "Protecting Marcus's deposit - what to do today: https://alfie.example/s/" in to_helen
    wrap = next(b for b in bodies if "Thanks for taking the call" in b)
    assert "You said yes" in wrap and "with the document" in wrap
    assert store.one("SELECT count(*) AS n FROM files WHERE name LIKE '%deposit%'")["n"] == 1
    # reset clears this account's demo and re-sends the welcome
    out = c.post("/api/me/demo/reset", headers={"X-Alfie-Key": onboarding.user_key(helen["id"])}).json()
    assert out["ok"] and store.one("SELECT count(*) AS n FROM tasks")["n"] == 0


def test_demo_call_rings_the_demo_line_and_follow_ups_reach_it(fresh, monkeypatch):
    """With a demo line set, the button rings it whatever phone the account has, test mode places no call,
    and after a yes the phone that answered also gets the message and the wrap-up."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from alfie.agent import onboarding
    from alfie.api import demo_routes
    from alfie.core import dispatch, store
    from alfie.core.models import InboundMessage

    monkeypatch.setenv("DEMO_CALL_NUMBER", "+447700900999")
    asyncio.run(dispatch.handle_inbound(InboundMessage("email", "judge@example.org", "hi")))
    helen = store.one("SELECT * FROM users WHERE role='client'")
    app = FastAPI(); app.include_router(demo_routes.router)
    c = TestClient(app)
    H = {"X-Alfie-Key": onboarding.user_key(helen["id"])}
    dry = c.post("/api/me/demo/call", headers=H, params={"dry": 1}).json()
    assert dry["ok"] and not dry["called"] and "no call placed" in dry["note"].lower()
    assert store.one("SELECT count(*) AS n FROM outbox WHERE channel='voice'")["n"] == 0
    r = c.post("/api/me/demo/call", headers=H).json()
    assert store.one("SELECT to_addr FROM outbox WHERE channel='voice' ORDER BY created DESC LIMIT 1")["to_addr"] == "+447700900999"
    asyncio.run(dispatch.handle_call_result(r["event"], "user: yes", {"decision": "approve", "call_id": "CA9"}))
    to_phone = [b for ch, to, b in _out() if ch == "imessage" and to == "+447700900999"]
    assert any("Protecting Marcus's deposit" in b and "Hi Helen" in b for b in to_phone), "the phone that answered gets the message and document"
    assert any("Thanks for taking the call" in b and "You said yes" in b for b in to_phone), "and the wrap-up"
    assert onboarding.normalise_phone("+4407467315772") == "+447467315772"
