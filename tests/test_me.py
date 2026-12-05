"""Website sign-up and the private chat: the welcome is waiting, the demo runs in the thread,
approvals have buttons, and one person's key never reaches another person's account."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "pack" / "clients" / "carter").exists(), reason="pack not downloaded")


@pytest.fixture()
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(ROOT / "data" / "pack"))
    monkeypatch.setenv("API_TOKEN", "test-token")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("SCANNER_DISABLED", "1")
    monkeypatch.setenv("MONITOR_DISABLED", "1")
    monkeypatch.setenv("ALFIE_SYNC_BACKGROUND", "1")
    monkeypatch.setenv("LINQ_FROM_NUMBER", "+16282908766")
    for k in ("TELEGRAM_BOT_TOKEN", "TWILIO_ACCOUNT_SID", "ELEVENLABS_API_KEY", "LINQ_API_KEY", "DEVIN_API_KEY"):
        monkeypatch.setenv(k, "")
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401  (register tables)
    import alfie.agent.intake  # noqa: F401
    import alfie.engine.filing  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.agent import orchestrator
    from alfie.api import connect_routes, files_routes, me_routes
    from alfie.core import store

    orchestrator.clear_cache()
    store.init_db()
    app = FastAPI()
    for r in (connect_routes.router, me_routes.router, files_routes.router):
        app.include_router(r)
    yield TestClient(app)
    config.reload_settings()


def signup(c, name="Alex Tester", **extra):
    r = c.post("/api/connect", json={"name": name, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def key(out):
    return {"X-Alfie-Key": out["user_key"]}


def texts(c, out):
    return [i["text"] for i in c.get("/api/me/feed", headers=key(out)).json()["items"]]


def test_signup_gives_a_private_chat_with_the_welcome(site):
    out = signup(site)
    assert out["user_key"] and out["chat_url"] == f"https://alfie.example/app/chat.html?ukey={out['user_key']}"
    assert out["chat_number"] == "+16282908766" and out["welcome_sent"] == ["web"]
    who = site.get("/api/me", headers=key(out)).json()
    assert who["user"]["client"] == "carter" and {p["role"] for p in who["personas"]} == {"client", "accountant"}
    feed = site.get("/api/me/feed", headers=key(out)).json()
    assert any("Three things to try first" in i["text"] for i in feed["items"]) and feed["decisions"] == []
    assert site.get(f"/api/me/feed?ukey={out['user_key']}").status_code == 200  # the link form works too


def test_key_is_required(site):
    signup(site)
    for path in ("/api/me", "/api/me/feed", "/api/me/files"):
        assert site.get(path).status_code == 401
        assert site.get(path, headers={"X-Alfie-Key": "not-a-key"}).status_code == 401
    assert site.post("/api/me/ask", json={"text": "hi"}).status_code == 401
    assert site.post("/api/me/decide", json={"task_id": "x", "approved": True}, headers={"X-Alfie-Key": "nope"}).status_code == 401


def test_menu_and_late_statement_show_in_the_thread(site):
    out = signup(site)
    before = len(texts(site, out))
    r = site.post("/api/me/ask", json={"text": "menu"}, headers=key(out))
    assert r.status_code == 200 and "Pick something to try" in r.json()["reply"]
    r = site.post("/api/me/ask", json={"text": "4"}, headers=key(out))
    assert r.status_code == 200
    feed = site.get("/api/me/feed", headers=key(out)).json()["items"]
    assert len(feed) >= before + 5  # two questions, the menu, the acknowledgement and the result
    assert [i["text"] for i in feed if i["kind"] == "in"] == ["menu", "4"]
    joined = "\n".join(i["text"] for i in feed if i["kind"] == "out")
    assert "£5,260.80" in joined and "matches the bank" in joined  # the background result is in the thread
    assert joined.count("Pick something to try") == 2  # welcome + menu, each once: no double recording


def test_tax_question_then_approve_from_the_chat(site):
    out = signup(site)
    r = site.post("/api/me/ask", json={"text": "2"}, headers=key(out))
    assert "Fiona is checking" in r.json()["reply"]
    feed = site.get("/api/me/feed", headers=key(out)).json()
    advice = [d for d in feed["decisions"] if d["proposed_action"].startswith("Send this answer")]
    assert len(advice) == 1 and advice[0]["for_role"] == "accountant" and len(advice[0]["code"]) == 6
    assert any(i["kind"] == "out" and i["for_role"] == "accountant" and "Draft answer" in i["text"] for i in feed["items"])

    other = signup(site, name="Someone Else")
    stolen = site.post("/api/me/decide", json={"task_id": advice[0]["task_id"], "approved": True}, headers=key(other))
    assert stolen.status_code == 404
    assert not any("£6,979.11" in t for t in texts(site, other))

    ok = site.post("/api/me/decide", json={"task_id": advice[0]["task_id"], "approved": True}, headers=key(out))
    assert ok.status_code == 200 and "Sent to" in ok.json()["reply"]
    feed = site.get("/api/me/feed", headers=key(out)).json()
    assert any(i["kind"] == "out" and i["for_role"] == "client" and "£6,979.11" in i["text"] for i in feed["items"])
    assert not [d for d in feed["decisions"] if d["task_id"] == advice[0]["task_id"]]


def test_typed_yes_approves_and_documents_are_listed(site):
    out = signup(site)
    site.post("/api/me/ask", json={"text": "Can you file my quarterly update?"}, headers=key(out))
    feed = site.get("/api/me/feed", headers=key(out)).json()
    filing = next(d for d in feed["decisions"] if "Approve it" in d["proposed_action"])
    r = site.post("/api/me/ask", json={"text": f"YES {filing['code']}"}, headers=key(out))
    assert "ready to send to HMRC once the period ends" in r.json()["reply"]
    assert site.post("/api/me/ask", json={"text": "yes"}, headers=key(out)).json()["reply"].startswith("Nothing is waiting")
    docs = site.get("/api/me/files", headers=key(out)).json()
    assert docs and all(d["share_url"].startswith("https://alfie.example/s/") for d in docs)
    token = docs[0]["share_url"].rsplit("/s/", 1)[1]
    assert site.get(f"/s/{token}").status_code == 200
