"""Inbound webhooks and voice tools, end to end through the FastAPI router."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import sys
import time
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from alfie import config
from alfie.core import store

SYNC = {"X-Alfie-Sync": "1"}
AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("API_TOKEN", "test-token")
    for v in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET", "TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN",
              "TWILIO_WHATSAPP_FROM", "TWILIO_VOICE_FROM", "ELEVENLABS_API_KEY", "ELEVENLABS_AGENT_ID",
              "ELEVENLABS_PHONE_NUMBER_ID", "LINQ_API_KEY", "LINQ_WEBHOOK_SECRET", "ELEVENLABS_WEBHOOK_SECRET", "DRY_RUN"):
        monkeypatch.setenv(v, "")
    config.reload_settings()
    store.init_db()

    # Stub the agent layer so these tests only exercise the webhook -> dispatch path.
    calls: list = []
    stub = types.ModuleType("alfie.agent.orchestrator")

    async def answer(user, msg):
        calls.append((user["id"], msg.channel, msg.text, msg.media))
        return "stub reply"

    stub.answer = answer
    monkeypatch.setitem(sys.modules, "alfie.agent.orchestrator", stub)
    import alfie.agent as agent_pkg

    monkeypatch.setattr(agent_pkg, "orchestrator", stub, raising=False)

    from alfie.api import webhooks

    app = FastAPI()
    app.include_router(webhooks.router)
    c = TestClient(app)
    c.calls = calls
    yield c
    config.reload_settings()


def add_user(**kw):
    row = dict(id="usr_helen", org_id="org_1", name="Helen Carter", role="client", client="carter",
               phone="+447700900318", telegram_chat_id="", whatsapp="+447700900318", imessage="+447700900318",
               preferred_channel="telegram", connect_code="ABC123", created=time.time())
    row.update(kw)
    cols = ", ".join(row)
    with store.db() as conn:
        conn.execute(f"INSERT INTO users ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    return row


def add_pending_task(user_id="usr_helen", task_id="tsk_aaaaaaaaaaaa", event_id="evt_1", exposure=248077):
    payload = {"id": event_id, "title": "Deposit not protected", "body": "facts", "evidence": [
        {"file": "this-week/carter/transcripts/x.txt", "locator": "line 1", "excerpt": "", "amount_p": None}],
        "data": {"spoken_question": "Shall I tell Fiona?"}, "certificate_ids": ["cert_1"], "proposed_action": "Tell Fiona"}
    with store.db() as conn:
        conn.execute(
            "INSERT INTO events (id, created, user_id, kind, severity, title, body, client, exposure_p, payload, status)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (event_id, time.time(), user_id, "anomaly", "critical", "Deposit not protected", "facts", "carter",
             exposure, json.dumps(payload), "notified"),
        )
        conn.execute(
            "INSERT INTO tasks (id, created, user_id, event_id, kind, status, request, payload, updated) VALUES (?,?,?,?,?,?,?,?,?)",
            (task_id, time.time(), user_id, event_id, "", "awaiting_confirmation", "Tell Fiona", "{}", time.time()),
        )
    return task_id


def tg_message(chat_id, text):
    return {"update_id": 1, "message": {"message_id": 1, "chat": {"id": int(chat_id)}, "from": {"id": int(chat_id)}, "text": text}}


# ----------------------------------------------------------------------------- telegram


def test_telegram_start_links_chat(client):
    add_user()
    r = client.post("/webhooks/telegram", json=tg_message("555", "/start ABC123"), headers=SYNC)
    assert r.status_code == 200
    assert store.one("SELECT telegram_chat_id FROM users WHERE id='usr_helen'")["telegram_chat_id"] == "555"
    welcome = store.one("SELECT * FROM outbox WHERE to_addr='555'")
    assert welcome and "connected" in welcome["body"]


def test_telegram_start_unknown_code(client):
    add_user()
    client.post("/webhooks/telegram", json=tg_message("556", "/start NOPE"), headers=SYNC)
    assert store.one("SELECT telegram_chat_id FROM users WHERE id='usr_helen'")["telegram_chat_id"] == ""
    assert "connect page" in store.one("SELECT body FROM outbox WHERE to_addr='556'")["body"]


def test_telegram_text_goes_to_agent(client):
    add_user(telegram_chat_id="555")
    client.post("/webhooks/telegram", json=tg_message("555", "How much should I put aside for tax?"), headers=SYNC)
    assert client.calls == [("usr_helen", "telegram", "How much should I put aside for tax?", [])]
    assert store.one("SELECT * FROM inbox")["text"] == "How much should I put aside for tax?"


def test_telegram_unknown_sender_is_signed_up_and_welcomed(client):
    client.post("/webhooks/telegram", json=tg_message("999", "hello"), headers=SYNC)
    assert client.calls == []
    body = store.one("SELECT body FROM outbox WHERE to_addr='999'")["body"]
    assert "Welcome to Alfie" in body and "Three things to try first" in body
    assert store.one("SELECT count(*) AS n FROM users WHERE telegram_chat_id='999'")["n"] == 2  # client + reviewer personas


def test_telegram_callback_confirm_resolves_task(client):
    add_user(telegram_chat_id="555")
    tid = add_pending_task()
    upd = {"update_id": 2, "callback_query": {"id": "cb1", "data": f"confirm:{tid}", "from": {"id": 555},
                                               "message": {"message_id": 3, "chat": {"id": 555}}}}
    client.post("/webhooks/telegram", json=upd, headers=SYNC)
    assert store.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "done"
    assert store.one("SELECT status FROM events WHERE id='evt_1'")["status"] == "confirmed"
    assert store.one("SELECT body FROM outbox WHERE to_addr='555'")["body"].startswith("Done.")


def test_telegram_callback_decline(client):
    add_user(telegram_chat_id="555")
    tid = add_pending_task()
    upd = {"update_id": 3, "callback_query": {"id": "cb2", "data": f"decline:{tid}", "message": {"chat": {"id": 555}}}}
    client.post("/webhooks/telegram", json=upd, headers=SYNC)
    assert store.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "declined"


def test_telegram_yes_code_reply_resolves_task(client):
    add_user(telegram_chat_id="555")
    tid = add_pending_task()
    code = tid.split("_")[-1][:6].upper()
    client.post("/webhooks/telegram", json=tg_message("555", f"yes {code}"), headers=SYNC)
    assert store.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "done"
    assert client.calls == []


def test_telegram_secret_enforced(client, monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "s3cret")
    config.reload_settings()
    assert client.post("/webhooks/telegram", json=tg_message("1", "hi")).status_code == 401
    ok = client.post("/webhooks/telegram", json=tg_message("1", "hi"),
                     headers={**SYNC, "X-Telegram-Bot-Api-Secret-Token": "s3cret"})
    assert ok.status_code == 200


# ----------------------------------------------------------------------------- whatsapp


def test_whatsapp_inbound(client):
    add_user()
    r = client.post("/webhooks/twilio/whatsapp", data={"From": "whatsapp:+447700900318", "Body": "What's my tax?",
                                                       "NumMedia": "0"}, headers=SYNC)
    assert r.status_code == 200 and "<Response/>" in r.text
    assert client.calls == [("usr_helen", "whatsapp", "What's my tax?", [])]


def test_whatsapp_signature(client, monkeypatch):
    add_user()
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twauth")
    config.reload_settings()
    params = {"From": "whatsapp:+447700900318", "Body": "hi", "NumMedia": "0"}
    bad = client.post("/webhooks/twilio/whatsapp", data=params, headers={**SYNC, "X-Twilio-Signature": "nope"})
    assert bad.status_code == 403
    from twilio.request_validator import RequestValidator

    sig = RequestValidator("twauth").compute_signature("https://alfie.example/webhooks/twilio/whatsapp", params)
    good = client.post("/webhooks/twilio/whatsapp", data=params, headers={**SYNC, "X-Twilio-Signature": sig})
    assert good.status_code == 200 and len(client.calls) == 1


# ----------------------------------------------------------------------------- linq


def linq_event(text="Hello", handle="+447700900318", etype="message.received"):
    return {"api_version": "v3", "webhook_version": "2026-02-03", "event_type": etype, "event_id": "e1",
            "data": {"chat": {"id": "c1"}, "direction": "inbound", "sender_handle": {"handle": handle},
                     "parts": [{"type": "text", "value": text}]}}


def test_linq_inbound(client):
    add_user()
    r = client.post("/webhooks/linq", json=linq_event("Is my return done?"), headers=SYNC)
    assert r.status_code == 200
    assert client.calls == [("usr_helen", "imessage", "Is my return done?", [])]


def test_linq_ignores_other_events(client):
    r = client.post("/webhooks/linq", json=linq_event(etype="message.delivered"), headers=SYNC)
    assert r.json()["ignored"] == "message.delivered" and client.calls == []


def test_linq_signature(client, monkeypatch):
    add_user()
    secret = "whsec_" + base64.b64encode(b"linq-secret-key").decode()
    monkeypatch.setenv("LINQ_WEBHOOK_SECRET", secret)
    body = json.dumps(linq_event("hi")).encode()
    ts = str(int(time.time()))
    sig = base64.b64encode(hmac.new(b"linq-secret-key", f"wh1.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    hdr = {"webhook-id": "wh1", "webhook-timestamp": ts, "content-type": "application/json", **SYNC}
    assert client.post("/webhooks/linq", content=body, headers={**hdr, "webhook-signature": "v1,AAAA"}).status_code == 401
    assert client.post("/webhooks/linq", content=body, headers={**hdr, "webhook-signature": f"v1,{sig}"}).status_code == 200
    assert len(client.calls) == 1


# ----------------------------------------------------------------------------- elevenlabs


def post_call_payload(event_id="evt_1", decision="approve", amount="2480.77"):
    return {"type": "post_call_transcription", "event_timestamp": int(time.time()), "data": {
        "conversation_id": "conv_1",
        "transcript": [{"role": "agent", "message": "Shall I tell Fiona?"}, {"role": "user", "message": "Yes please"}],
        "analysis": {"data_collection_results": {"decision": {"value": decision},
                                                 "confirmed_amount_gbp": {"value": amount}, "note": {"value": "ok"}},
                     "transcript_summary": "Helen agreed."},
        "conversation_initiation_client_data": {"dynamic_variables": {"event_id": event_id, "system__time": "x"}}}}


def test_elevenlabs_post_call_confirms(client):
    add_user()
    tid = add_pending_task()
    r = client.post("/webhooks/elevenlabs/post-call", json=post_call_payload(), headers=SYNC)
    assert r.status_code == 200
    assert store.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "done"
    audit = store.one("SELECT detail FROM audit WHERE action='call_result'")
    assert '"confirmed_amount_p": 248077' in audit["detail"] and "Yes please" in audit["detail"]


def test_elevenlabs_signature(client, monkeypatch):
    add_user()
    add_pending_task()
    monkeypatch.setenv("ELEVENLABS_WEBHOOK_SECRET", "elsecret")
    body = json.dumps(post_call_payload()).encode()
    ts = str(int(time.time()))
    good = hmac.new(b"elsecret", f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    hdr = {"content-type": "application/json", **SYNC}
    assert client.post("/webhooks/elevenlabs/post-call", content=body,
                       headers={**hdr, "ElevenLabs-Signature": f"t={ts},v0=bad"}).status_code == 401
    assert client.post("/webhooks/elevenlabs/post-call", content=body,
                       headers={**hdr, "ElevenLabs-Signature": f"t={ts},v0={good}"}).status_code == 200


def test_voice_tools_need_token(client):
    add_user()
    add_pending_task()
    assert client.post("/api/voice/tools/get_case", json={"event_id": "evt_1"}).status_code == 401
    r = client.post("/api/voice/tools/get_case", json={"event_id": "evt_1"}, headers=AUTH)
    assert r.status_code == 200
    body = r.json()
    assert body["amount_digits"] == "£2,480.77" and body["certificate_ids"] == ["cert_1"]
    assert body["amount"].startswith("two thousand four hundred and eighty pounds")
    assert client.post("/api/voice/tools/get_case", json={"event_id": "nope"}, headers=AUTH).status_code == 404


def test_voice_record_decision(client):
    add_user()
    tid = add_pending_task()
    assert client.post("/api/voice/tools/record_decision", json={"event_id": "evt_1", "decision": "maybe"},
                       headers=AUTH).status_code == 422
    r = client.post("/api/voice/tools/record_decision",
                    json={"event_id": "evt_1", "decision": "decline", "confirmed_amount_gbp": "2,480.77"}, headers=AUTH)
    assert r.status_code == 200 and r.json()["recorded"]["confirmed_amount_p"] == 248077
    assert store.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "declined"


def test_twilio_voice_gather(client):
    add_user()
    tid = add_pending_task()
    r = client.post("/webhooks/twilio/voice-gather?event_id=evt_1", data={"SpeechResult": "yes go ahead"}, headers=SYNC)
    assert r.status_code == 200 and "<Say" in r.text
    assert store.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "done"


def test_outbox_endpoint(client):
    add_user()
    client.post("/webhooks/telegram", json=tg_message("777", "/start ABC123"), headers=SYNC)
    assert client.get("/api/outbox").status_code == 401
    rows = client.get("/api/outbox?limit=5", headers=AUTH).json()
    assert rows and rows[0]["to_addr"] == "777" and isinstance(rows[0]["payload"], dict)
