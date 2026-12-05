"""Onboarding and dashboard API: connect creates a user, the rest needs the token and calls dispatch."""
from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from proven import config
from proven.core import store

TOKEN = "test-token"
H = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("API_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_BOT_USERNAME", "ProvenTestBot")
    config.reload_settings()
    store.init_db()
    from proven.api import connect_routes

    app = FastAPI()
    app.include_router(connect_routes.router)
    yield TestClient(app)
    config.reload_settings()


BODY = {
    "org_name": "Keane & Keith",
    "name": "Helen Carter",
    "role": "client",
    "client": "carter",
    "phone": "07700 900318",
    "whatsapp": "+44 7700 900318",
    "imessage": "Helen@Example.com",
    "preferred_channel": "whatsapp",
    "call_threshold_gbp": 750,
}


def test_connect_creates_org_and_user(client):
    r = client.post("/api/connect", json=BODY)
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(out["connect_code"]) == 6 and out["connect_code"].isupper()
    assert out["telegram_link"] == f"https://t.me/ProvenTestBot?start={out['connect_code']}"
    user = store.one("SELECT * FROM users WHERE id=?", (out["user_id"],))
    assert user["phone"] == "+447700900318"
    assert user["whatsapp"] == "+447700900318"
    assert user["imessage"] == "helen@example.com"
    assert user["call_threshold_p"] == 75000
    assert user["connect_code"] == out["connect_code"]
    # same org name reuses the org
    r2 = client.post("/api/connect", json={**BODY, "name": "Fiona Keane", "role": "accountant", "client": ""})
    assert r2.json()["org_id"] == out["org_id"]
    assert r2.json()["connect_code"] != out["connect_code"]


@pytest.mark.parametrize(
    "patch",
    [{"role": "boss"}, {"client": "nobody"}, {"preferred_channel": "fax"}, {"name": " "}, {"client": ""}, {"call_threshold_gbp": -1}],
)
def test_connect_validation(client, patch):
    assert client.post("/api/connect", json={**BODY, **patch}).status_code == 400


def test_management_routes_need_token(client):
    for path in ("/api/users", "/api/events", "/api/tasks", "/api/audit"):
        assert client.get(path).status_code == 401
        assert client.get(path, headers=H).status_code == 200
    assert client.post("/api/ask", json={"user_id": "x", "text": "hi"}).status_code == 401


def test_patch_user(client):
    uid = client.post("/api/connect", json=BODY).json()["user_id"]
    r = client.patch(f"/api/users/{uid}", headers=H, json={"telegram_chat_id": "424242", "call_threshold_gbp": 1000, "subscribed_rules": False})
    assert r.status_code == 200
    assert r.json()["telegram_chat_id"] == "424242"
    assert r.json()["call_threshold_p"] == 100000
    assert r.json()["subscribed_rules"] == 0
    assert client.patch(f"/api/users/{uid}", headers=H, json={"preferred_channel": "fax"}).status_code == 400
    assert client.patch("/api/users/usr_nope", headers=H, json={"name": "x"}).status_code == 404


def test_events_and_tasks_listing(client):
    uid = client.post("/api/connect", json=BODY).json()["user_id"]
    with store.db() as conn:
        conn.execute(
            "INSERT INTO events (id, created, user_id, kind, severity, title, body, client, exposure_p, payload)"
            " VALUES ('evt_1', 1, ?, 'anomaly', 'critical', 'Deposit', 'b', 'carter', 744231, ?)",
            (uid, store.dumps({"certificate_ids": ["cert_1"], "evidence": []})),
        )
        conn.execute(
            "INSERT INTO tasks (id, created, user_id, event_id, kind, status, request, payload, updated)"
            " VALUES ('tsk_abcdef123456', 1, ?, 'evt_1', 'send_chase', 'awaiting_confirmation', 'Send it', '{}', 1)",
            (uid,),
        )
    evs = client.get(f"/api/events?user_id={uid}", headers=H).json()
    assert evs[0]["payload"]["certificate_ids"] == ["cert_1"]
    ev = client.get("/api/events/evt_1", headers=H).json()
    assert ev["tasks"][0]["id"] == "tsk_abcdef123456"
    assert client.get("/api/events/evt_nope", headers=H).status_code == 404
    tasks = client.get(f"/api/tasks?user_id={uid}&status=awaiting_confirmation", headers=H).json()
    assert tasks[0]["code"] == "ABCDEF"


def test_decide_and_ask_call_dispatch(client, monkeypatch):
    from proven.core import dispatch

    calls = {}

    async def fake_confirm(task_id, approved, via=""):
        calls["confirm"] = (task_id, approved, via)
        return "Done. sent"

    async def fake_inbound(msg):
        calls["inbound"] = (msg.channel, msg.sender, msg.text)
        return "You should set aside £1,234.56"

    monkeypatch.setattr(dispatch, "handle_confirmation", fake_confirm)
    monkeypatch.setattr(dispatch, "handle_inbound", fake_inbound)
    r = client.post("/api/tasks/tsk_1/decide", headers=H, json={"approved": True})
    assert r.json() == {"reply": "Done. sent"}
    assert calls["confirm"] == ("tsk_1", True, "web")
    r = client.post("/api/ask", headers=H, json={"user_id": "usr_1", "text": "How much tax?"})
    assert r.json() == {"reply": "You should set aside £1,234.56"}
    assert calls["inbound"] == ("web", "usr_1", "How much tax?")
    assert client.post("/api/ask", headers=H, json={"user_id": "usr_1", "text": "  "}).status_code == 400
