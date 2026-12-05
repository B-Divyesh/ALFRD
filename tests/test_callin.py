"""Calling Alfie: a call is the urgent lane - handled now, answered by voice, details in their messages."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "pack" / "clients" / "carter").exists(), reason="pack not downloaded")


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(ROOT / "data" / "pack"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("API_TOKEN", "test-token")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-secret")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC1")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "")  # calls are spoken with <Say> in tests: no live voice synthesis
    monkeypatch.setenv("ELEVENLABS_CALLIN_AGENT_ID", "agent_test")
    monkeypatch.setenv("ALFIE_SYNC_BACKGROUND", "1")
    for k in ("DEVIN_API_KEY", "LINQ_API_KEY", "TELEGRAM_BOT_TOKEN"):
        monkeypatch.setenv(k, "")
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401
    import alfie.agent.intake  # noqa: F401
    import alfie.engine.filing  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.agent import onboarding, orchestrator
    from alfie.core import store

    orchestrator.clear_cache()
    store.init_db()
    onboarding.ensure_columns()
    yield
    config.reload_settings()


def _add_user(uid, org, name, role, phone, client=""):
    from alfie.core import store

    with store.db() as conn:
        conn.execute("INSERT OR IGNORE INTO orgs (id, name, created) VALUES (?,?,0)", (org, org))
        conn.execute("INSERT INTO users (id, org_id, name, role, client, phone, imessage, preferred_channel, created) VALUES (?,?,?,?,?,?,?,?,?)",
                     (uid, org, name, role, client, phone, phone, "imessage", store.now()))
    return store.one("SELECT * FROM users WHERE id=?", (uid,))


def _outbox(channel=None):
    from alfie.core import store

    rows = store.rows("SELECT channel, to_addr, body FROM outbox ORDER BY created")
    return [(r["channel"], r["to_addr"], r["body"]) for r in rows if channel is None or r["channel"] == channel]


def test_spoken_version_keeps_what_is_worth_hearing(world):
    from alfie.agent import callin

    spoken, more = callin.spoken_version("Your quarter is prepared: rent £48,300.00.\nWorkbook: https://alfie.example/s/abc\nNext: reply 5 to check your books, or menu.")
    assert spoken == "Your quarter is prepared: rent £48,300.00." and more
    spoken, more = callin.spoken_version("Unprotected deposit\n\nShall I go ahead? Message Helen.\nReply YES 7F2K9A or NO 7F2K9A.")
    assert "7F2K9A" not in spoken and spoken.endswith("I've sent you the approval request.") and more
    menu = "Hi Helen! I'm Alfie. Pick something to try (reply with the number):\n1 Where did October's money go?"
    assert callin.spoken_version(menu) == (callin.MENU_SPOKEN, False)
    long = " ".join(f"Sentence number {i} is here." for i in range(40))
    spoken, more = callin.spoken_version(long)
    assert len(spoken) <= callin.SPOKEN_LIMIT and spoken.endswith(".") and more
    assert callin.spoken_version("All good.") == ("All good.", False)
    listed, _ = callin.spoken_version("Here's where you stand:\n- Rent £48,300.00\n- 2 item(s) flagged\n22/22 figures proved in Lean. Reply 1 for a video.")
    assert listed == "Here's where you stand: Rent £48,300.00. 2 items flagged. Every figure is proved. Reply 1 for a video."
    assert callin.spoken_version("Give me a sec - I'm making a short video: Your year so far…")[0].endswith("so far. I'll send it to your messages.")


def test_known_caller_asks_about_tax_and_is_answered_now(world):
    from alfie.agent import callin
    from alfie.core import dispatch, store
    from alfie.core.models import InboundMessage

    asyncio.run(dispatch.handle_inbound(InboundMessage("imessage", "+447700900555", "hi")))  # signs up client + reviewer at one phone
    user = callin.caller_user("+44 7700 900555")
    assert user["role"] == "client" and user["phone"] == "+447700900555"
    out = asyncio.run(callin.voice_request(user, "How much should I put aside for tax this year?", call_id="CA1"))
    assert out["kind"] == "request" and "Fiona is checking" in out["spoken"]
    assert any(ch == "imessage" and "Fiona is checking" in body for ch, _, body in _outbox())
    advice = store.one("SELECT severity FROM events WHERE kind='advice'")
    assert advice["severity"] == "normal", "same phone for client and reviewer: no extra call"
    audit = store.one("SELECT detail FROM audit WHERE actor='call-in' ORDER BY id DESC LIMIT 1")["detail"]
    assert '"priority": "urgent"' in audit and '"source": "phone"' in audit


def test_urgent_advice_rings_a_reviewer_on_another_phone(world):
    from alfie.agent import callin
    from alfie.core import store

    helen = _add_user("h", "o1", "Helen Carter", "client", "+447700900111", client="carter")
    _add_user("f", "o1", "Fiona Keane", "accountant", "+447700900222")
    asyncio.run(callin.voice_request(helen, "how much should I put aside for tax this year", call_id="CA2"))
    ev = store.one("SELECT severity, payload FROM events WHERE kind='advice' AND user_id='f'")
    assert ev["severity"] == "critical"
    assert "Helen just phoned in asking how much to put aside for tax" in ev["payload"]
    calls = [body for ch, to, body in _outbox("voice") if to == "+447700900222"]
    assert any(body.startswith("Hi Fiona, it's Alfie. Helen just phoned in") for body in calls)


def test_yes_on_a_call_approves_the_one_thing_waiting(world):
    from alfie.agent import callin
    from alfie.core import dispatch, store
    from alfie.core.models import Event, Severity

    user = _add_user("u", "o2", "Sam Lone", "client", "+447700900333", client="carter")
    assert asyncio.run(callin.voice_request(user, "yes"))["kind"] == "nothing_pending"
    ev = Event(kind="info", title="Send the letter", body="Ready.", severity=Severity.NORMAL, requires_confirmation=True,
               proposed_action="Send it.", data={"dedupe_key": "one"})
    task = asyncio.run(dispatch.publish(ev, ["u"]))[0]["task"]
    out = asyncio.run(callin.voice_request(user, "Yes, go ahead."))
    assert out["kind"] == "decision" and out["spoken"].startswith("Done")
    assert store.one("SELECT status FROM tasks WHERE id=?", (task,))["status"] == "done"
    for key in ("two", "three"):
        asyncio.run(dispatch.publish(Event(kind="info", title=f"Thing {key}", body="b", severity=Severity.NORMAL, requires_confirmation=True,
                                           proposed_action="Do it.", data={"dedupe_key": key}), ["u"]))
    many = asyncio.run(callin.voice_request(user, "yes"))
    assert many["kind"] == "pending_list" and many["spoken"].startswith("You have 2 things waiting") and "YES" in many["reply"]
    assert store.one("SELECT count(*) AS n FROM tasks WHERE status='awaiting_confirmation'")["n"] == 2


@pytest.fixture()
def client(world):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from alfie.api import callin_routes

    app = FastAPI()
    app.include_router(callin_routes.router)
    return TestClient(app)


def test_phone_webhook_greets_then_answers_by_voice(client):
    from alfie.channels import voice
    from alfie.core import store

    k = voice.gather_key("inbound")
    form = {"From": "+447700900777", "To": "+441234567890", "CallSid": "CA9"}
    assert client.post("/webhooks/twilio/voice-inbound?k=wrong", data=form).status_code == 403
    r = client.post(f"/webhooks/twilio/voice-inbound?k={k}", data=form)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert "<Gather" in r.text and "voice-inbound/ask" in r.text and "turn=1" in r.text and "it&apos;s Alfie" in r.text.replace("'", "&apos;")
    assert "<Redirect" in r.text
    assert store.one("SELECT count(*) AS n FROM users WHERE phone='+447700900777'")["n"] == 2, "a new caller gets an account"

    r = client.post(f"/webhooks/twilio/voice-inbound/ask?k={k}&turn=1", data={**form, "SpeechResult": "What's due and when?", "Confidence": "0.9"})
    assert r.status_code == 200
    assert "what&apos;s due" in r.text.replace("'", "&apos;").lower() and "turn=2" in r.text and "Anything else?" in r.text
    assert any(ch == "imessage" and to == "+447700900777" and "open, due 7 Feb 2027" in body for ch, to, body in _outbox())

    silent = client.post(f"/webhooks/twilio/voice-inbound/ask?k={k}&turn=1", data=form)
    assert "didn&apos;t catch that" in silent.text.replace("'", "&apos;") and "miss=1" in silent.text
    last = client.post(f"/webhooks/twilio/voice-inbound/ask?k={k}&turn=3", data={**form, "SpeechResult": "menu"})
    assert "<Gather" not in last.text and "Goodbye" in last.text


def test_browser_agent_tool_and_call_button_info(client):
    from alfie.agent import callin, onboarding

    user = callin.caller_user("+447700900888")
    key = onboarding.user_key(user["id"])
    assert client.post("/api/voice/tools/ask", json={"user_key": key, "text": "what's due?"}).status_code == 401
    auth = {"Authorization": "Bearer test-token"}
    assert client.post("/api/voice/tools/ask", json={"user_key": "nope", "text": "hi"}, headers=auth).status_code == 404
    r = client.post("/api/voice/tools/ask", json={"user_key": key, "text": "what's due?", "conversation_id": "conv_1"}, headers=auth)
    assert r.status_code == 200 and r.json()["kind"] == "request" and "due" in r.json()["reply"].lower()
    assert client.get("/api/me/callin").status_code == 401
    info = client.get("/api/me/callin", headers={"X-Alfie-Key": key}).json()
    assert info["agent_id"] == "agent_test" and "phone_number" in info
