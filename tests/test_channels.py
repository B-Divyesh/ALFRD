"""Outbound channels: dry-run recording and the exact live HTTP requests (no network)."""
from __future__ import annotations

import asyncio
import json
import urllib.parse

import httpx
import pytest

from proven import config
from proven.channels import base as channels
from proven.channels import voice
from proven.core import store
from proven.core.models import CallBrief, Link

CRED_VARS = [
    "TELEGRAM_BOT_TOKEN", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_WHATSAPP_FROM", "TWILIO_VOICE_FROM",
    "ELEVENLABS_API_KEY", "ELEVENLABS_AGENT_ID", "ELEVENLABS_PHONE_NUMBER_ID", "LINQ_API_KEY", "LINQ_BASE_URL",
    "LINQ_FROM_NUMBER", "DEVIN_API_KEY", "DEVIN_ORG_ID", "DRY_RUN",
    "TWILIO_VOICE_OPERATOR", "TWILIO_VOICE_ALLOWED_TO", "TWILIO_VOICE_AUDIO",
]


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://proven.example")
    monkeypatch.setenv("API_TOKEN", "test-token")
    for v in CRED_VARS:
        monkeypatch.setenv(v, "")
    config.reload_settings()
    store.init_db()
    yield monkeypatch
    channels.set_transport(None)
    config.reload_settings()


def run(coro):
    return asyncio.run(coro)


def outbox():
    return store.rows("SELECT * FROM outbox ORDER BY created")


class Recorder:
    def __init__(self, responder):
        self.requests: list[httpx.Request] = []
        self.responder = responder

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responder(request)


def mock(responder) -> Recorder:
    rec = Recorder(responder)
    channels.set_transport(httpx.MockTransport(rec))
    return rec


# ----------------------------------------------------------------------------- dry run


@pytest.mark.parametrize("channel", ["telegram", "whatsapp", "imessage", "web"])
def test_dry_run_records_outbox_without_network(env, channel):
    rec = mock(lambda r: (_ for _ in ()).throw(AssertionError("network used in dry run")))
    res = run(channels.send(channel, "+447700900318", "Hello", links=[Link("Details", "https://x/e")], event_id="evt_1"))
    assert res.ok and res.dry_run
    rows = outbox()
    assert len(rows) == 1
    row = rows[0]
    assert row["channel"] == channel and row["dry_run"] == 1 and row["ok"] == 1 and row["event_id"] == "evt_1"
    assert "Details: https://x/e" in row["body"]
    assert rec.requests == []


def test_dry_run_env_forces_even_when_configured(env):
    env.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    env.setenv("DRY_RUN", "1")
    config.reload_settings()
    rec = mock(lambda r: httpx.Response(500))
    res = run(channels.send("telegram", "42", "hi"))
    assert res.ok and res.dry_run and rec.requests == []


def test_unknown_channel_and_missing_address_fail_without_raising(env):
    assert not run(channels.send("fax", "1", "hi")).ok
    assert not run(channels.send("telegram", "", "hi")).ok
    assert [r["ok"] for r in outbox()] == [0, 0]


def test_dry_run_call(env):
    env.setenv("TWILIO_VOICE_ALLOWED_TO", "+447700900318")
    config.reload_settings()
    brief = CallBrief("+447700900318", "Helen Carter", "Deposit not protected", "facts", "Can you check?", 248077, "evt_9")
    res = run(channels.place_call(brief))
    assert res.ok and res.dry_run
    row = outbox()[0]
    assert row["channel"] == "voice" and "two thousand four hundred and eighty pounds and seventy-seven pence" in row["body"]


def test_calls_are_limited_to_the_operator(env):
    """Lewis only: a client or accountant number is refused before any provider sees it."""
    env.setenv("TWILIO_ACCOUNT_SID", "AC123")
    env.setenv("TWILIO_AUTH_TOKEN", "secret")
    env.setenv("TWILIO_VOICE_FROM", "+441234567890")
    env.setenv("TWILIO_VOICE_OPERATOR", "+447485054351")
    env.setenv("TWILIO_VOICE_ALLOWED_TO", "")
    config.reload_settings()
    rec = mock(lambda r: httpx.Response(201, json={"sid": "CA9"}))
    res = run(channels.place_call(CallBrief("+447700900318", "Helen", "Rescue", "d", "q", 0, "evt_3")))
    assert not res.ok and "blocked" in res.error and "+447485054351" in res.error
    assert rec.requests == []
    assert outbox()[0]["error"].startswith("blocked")


# ----------------------------------------------------------------------------- live requests


def test_telegram_live_send_with_buttons(env):
    env.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    config.reload_settings()
    rec = mock(lambda r: httpx.Response(200, json={"ok": True, "result": {"message_id": 77}}))
    res = run(channels.send(
        "telegram", "4242", "Shall I send it?",
        links=[Link("Open", "https://proven.example/app/event.html?id=e1"), Link("Local", "http://localhost:8000/x")],
        buttons=[("Yes, go ahead", "confirm:tsk_abc"), ("No", "decline:tsk_abc")],
    ))
    assert res.ok and not res.dry_run and res.provider_id == "77"
    req = rec.requests[0]
    assert str(req.url) == "https://api.telegram.org/bot123:abc/sendMessage"
    body = json.loads(req.content)
    assert body["chat_id"] == "4242"
    kb = body["reply_markup"]["inline_keyboard"]
    assert kb[0] == [{"text": "Yes, go ahead", "callback_data": "confirm:tsk_abc"}, {"text": "No", "callback_data": "decline:tsk_abc"}]
    assert {"text": "Open", "url": "https://proven.example/app/event.html?id=e1"} in [b for row in kb for b in row]
    assert all("localhost" not in b.get("url", "") for row in kb for b in row)  # telegram rejects localhost URL buttons
    assert "Local: http://localhost:8000/x" in body["text"]


def test_telegram_send_document(env, tmp_path):
    env.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    config.reload_settings()
    doc = tmp_path / "advice.pdf"
    doc.write_bytes(b"%PDF-1.4 test")
    rec = mock(lambda r: httpx.Response(200, json={"ok": True, "result": {"message_id": 5}}))
    assert run(channels.send("telegram", "1", "Your pack", attachments=[doc])).ok
    assert [str(r.url).rsplit("/", 1)[1] for r in rec.requests] == ["sendMessage", "sendDocument"]
    assert b"advice.pdf" in rec.requests[1].content


def test_telegram_api_error_is_returned_not_raised(env):
    env.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    config.reload_settings()
    mock(lambda r: httpx.Response(400, json={"ok": False, "description": "Bad Request: chat not found"}))
    res = run(channels.send("telegram", "1", "hi"))
    assert not res.ok and "chat not found" in res.error
    assert outbox()[0]["ok"] == 0


def test_whatsapp_live_send(env):
    env.setenv("TWILIO_ACCOUNT_SID", "AC123")
    env.setenv("TWILIO_AUTH_TOKEN", "secret")
    env.setenv("TWILIO_WHATSAPP_FROM", "whatsapp:+14155238886")
    config.reload_settings()
    rec = mock(lambda r: httpx.Response(201, json={"sid": "SM1", "status": "queued"}))
    res = run(channels.send("whatsapp", "+447700900318", "Hi Helen", links=[Link("Details", "https://p/e")]))
    assert res.ok and res.provider_id == "SM1"
    req = rec.requests[0]
    assert str(req.url) == "https://api.twilio.com/2010-04-01/Accounts/AC123/Messages.json"
    assert req.headers["authorization"].startswith("Basic ")
    form = urllib.parse.parse_qs(req.content.decode())
    assert form["To"] == ["whatsapp:+447700900318"] and form["From"] == ["whatsapp:+14155238886"]
    assert form["Body"][0].endswith("Details: https://p/e")


def test_imessage_linq_live_send(env):
    env.setenv("LINQ_API_KEY", "linq-key")
    config.reload_settings()
    rec = mock(lambda r: httpx.Response(200, json={"chat_id": "c1", "from": "+12052535597", "message": {"id": "m1"}}))
    res = run(channels.send("imessage", "+447700900318", "Hello"))
    assert res.ok and res.provider_id == "m1"
    req = rec.requests[0]
    assert str(req.url) == "https://api.linqapp.com/api/partner/v3/messages"
    assert req.headers["authorization"] == "Bearer linq-key"
    assert json.loads(req.content) == {"to": ["+447700900318"], "message": {"parts": [{"type": "text", "value": "Hello"}]}}


def test_elevenlabs_outbound_call(env):
    env.setenv("ELEVENLABS_API_KEY", "xi")
    env.setenv("ELEVENLABS_AGENT_ID", "agent_1")
    env.setenv("ELEVENLABS_PHONE_NUMBER_ID", "phnum_1")
    env.setenv("TWILIO_VOICE_ALLOWED_TO", "+447700900318")
    config.reload_settings()
    rec = mock(lambda r: httpx.Response(200, json={"success": True, "message": "ok", "conversation_id": "conv_1", "callSid": "CA1"}))
    brief = CallBrief("+447700900318", "Helen Carter", "Deposit not protected", "The facts.", "Can you confirm?", 248077, "evt_7")
    res = run(channels.place_call(brief))
    assert res.ok and res.provider_id == "conv_1"
    req = rec.requests[0]
    assert str(req.url) == "https://api.elevenlabs.io/v1/convai/twilio/outbound-call"
    assert req.headers["xi-api-key"] == "xi"
    body = json.loads(req.content)
    assert body["agent_id"] == "agent_1" and body["agent_phone_number_id"] == "phnum_1" and body["to_number"] == "+447700900318"
    dv = body["conversation_initiation_client_data"]["dynamic_variables"]
    assert dv["event_id"] == "evt_7" and dv["amount_digits"] == "£2,480.77"
    assert dv["amount"].startswith("two thousand four hundred and eighty pounds and seventy-seven pence")


def test_twilio_voice_fallback(env):
    env.setenv("TWILIO_ACCOUNT_SID", "AC123")
    env.setenv("TWILIO_AUTH_TOKEN", "secret")
    env.setenv("TWILIO_VOICE_FROM", "+441234567890")
    env.setenv("TWILIO_VOICE_ALLOWED_TO", "+447700900318")
    config.reload_settings()
    rec = mock(lambda r: httpx.Response(201, json={"sid": "CA9", "status": "queued"}))
    brief = CallBrief("+447700900318", "Helen", "Reason", "Details & more", "Go ahead?", 1000, "evt_2")
    res = run(channels.place_call(brief))
    assert res.ok and res.provider_id == "CA9"
    form = urllib.parse.parse_qs(rec.requests[0].content.decode())
    # The call is placed with Url= pointing at our own TwiML endpoint, not inline Twiml.
    assert form["To"] == ["+447700900318"] and form["From"] == ["+441234567890"]
    assert form["Url"][0].endswith("/webhooks/twilio/voice/twiml?event_id=evt_2")
    assert set(form) == {"To", "From", "Url"}  # a trial account rejects any extra parameter
    twiml = voice.twiml(brief)
    assert "<Gather" in twiml and "voice-gather?event_id=evt_2" in twiml and "Details &amp; more" in twiml


def test_call_failure_returned(env):
    env.setenv("ELEVENLABS_API_KEY", "xi")
    env.setenv("ELEVENLABS_AGENT_ID", "a")
    env.setenv("ELEVENLABS_PHONE_NUMBER_ID", "p")
    env.setenv("TWILIO_VOICE_ALLOWED_TO", "+44")
    config.reload_settings()
    mock(lambda r: httpx.Response(422, json={"detail": "bad number"}))
    res = run(channels.place_call(CallBrief("+44", "H", "r", "d", "q", 0, "e")))
    assert not res.ok and "422" in res.error


# ----------------------------------------------------------------------------- spoken amounts


@pytest.mark.parametrize("pence,words", [
    (248077, "two thousand four hundred and eighty pounds and seventy-seven pence"),
    (100, "one pound"),
    (180000, "one thousand eight hundred pounds"),
    (744231, "seven thousand four hundred and forty-two pounds and thirty-one pence"),
    (100005, "one thousand pounds and five pence"),
    (5, "zero pounds and five pence"),
])
def test_amount_words(pence, words):
    assert voice.amount_words(pence) == words


def test_amount_digits():
    assert voice.amount_digits(248077) == "£2,480.77"
    assert voice.amount_digits(-4500) == "-£45.00"


def test_decision_from_speech():
    assert voice.decision_from_speech("Yes please go ahead") == "approve"
    assert voice.decision_from_speech("no, leave it") == "decline"
    assert voice.decision_from_speech("hmm what") == "callback"


# ----------------------------------------------------------------------------- spoken yes/no


@pytest.mark.parametrize("said,expected", [
    ("Yes, go ahead.", "approve"),
    ("yes", "approve"),
    ("Yeah!", "approve"),
    ("OK sure", "approve"),
    ("No, leave it.", "decline"),
    ("no thanks", "decline"),
    ("Don't do that", "decline"),
    ("hmm, what was that", "callback"),
    ("yesterday", "callback"),
])
def test_decision_from_speech_handles_punctuation(said, expected):
    assert voice.decision_from_speech(said) == expected
