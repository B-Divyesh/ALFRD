"""Devin client (v3 + legacy v1), task lifecycle and the playbook prompt. No network."""
from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from alfie import config
from alfie.agent import devin, devin_prompt
from alfie.channels import base as channels
from alfie.core import store


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("API_TOKEN", "test-token")
    for v in ("DEVIN_API_KEY", "DEVIN_ORG_ID", "DEVIN_API_BASE", "TELEGRAM_BOT_TOKEN", "DRY_RUN"):
        monkeypatch.setenv(v, "")
    config.reload_settings()
    store.init_db()
    yield monkeypatch
    channels.set_transport(None)
    config.reload_settings()


def add_user_and_task(task_id="tsk_dev000000001"):
    with store.db() as conn:
        conn.execute("INSERT INTO users (id, org_id, name, role, client, telegram_chat_id, preferred_channel, created)"
                     " VALUES ('usr_1','org_1','Helen Carter','client','carter','555','telegram',?)", (time.time(),))
        conn.execute("INSERT INTO tasks (id, created, user_id, kind, status, request, updated)"
                     " VALUES (?,?,?,?,?,?,?)", (task_id, time.time(), "usr_1", "agent", "pending", "q", time.time()))
    return {"id": "usr_1", "name": "Helen Carter", "role": "client", "client": "carter"}, task_id


def test_start_task_dry_run_without_key(env):
    user, tid = add_user_and_task()
    assert asyncio.run(devin.start_task(tid, user, "prompt")) == {"dry_run": True}


def test_v3_create_get_message_shapes(env):
    env.setenv("DEVIN_API_KEY", "cog_x")
    env.setenv("DEVIN_ORG_ID", "org-123")
    config.reload_settings()
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        if req.method == "POST" and req.url.path.endswith("/sessions"):
            return httpx.Response(200, json={"session_id": "devin-abc", "url": "https://app.devin.ai/sessions/abc",
                                             "status": "new", "tags": [], "org_id": "org-123"})
        if req.method == "GET" and req.url.path.endswith("/messages"):
            return httpx.Response(200, json={"items": [{"event_id": "1", "source": "devin", "message": "All done"}]})
        if req.method == "GET":
            return httpx.Response(200, json={"session_id": "devin-abc", "status": "running", "status_detail": "finished"})
        return httpx.Response(200, json={"session_id": "devin-abc", "status": "running"})

    channels.set_transport(httpx.MockTransport(handler))
    c = devin.DevinClient()
    assert c.version == "v3"
    created = asyncio.run(c.create_session("hello", title="t", tags=["alfie"]))
    assert created["session_id"] == "devin-abc"
    req = seen[0]
    assert str(req.url) == "https://api.devin.ai/v3/organizations/org-123/sessions"
    assert req.headers["authorization"] == "Bearer cog_x"
    body = json.loads(req.content)
    assert body["prompt"] == "hello" and body["title"] == "t" and body["structured_output_schema"]["required"] == ["text"]
    sess = asyncio.run(c.get_session("devin-abc"))
    assert c.is_terminal(sess)
    asyncio.run(c.send_message("devin-abc", "more"))
    assert str(seen[-1].url).endswith("/sessions/devin-abc/messages") and json.loads(seen[-1].content) == {"message": "more"}


def test_v1_legacy_paths(env):
    env.setenv("DEVIN_API_KEY", "apk_x")
    config.reload_settings()
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(200, json={"session_id": "s1", "url": "u", "status_enum": "blocked"})

    channels.set_transport(httpx.MockTransport(handler))
    c = devin.DevinClient()
    assert c.version == "v1"
    asyncio.run(c.create_session("p", idempotent=True))
    assert str(seen[0].url) == "https://api.devin.ai/v1/sessions" and json.loads(seen[0].content)["idempotent"] is True
    assert c.is_terminal(asyncio.run(c.get_session("s1")))
    assert str(seen[1].url) == "https://api.devin.ai/v1/sessions/s1"
    asyncio.run(c.send_message("s1", "x"))
    assert str(seen[2].url) == "https://api.devin.ai/v1/sessions/s1/message"


def test_start_task_polls_and_delivers_structured_output(env):
    env.setenv("DEVIN_API_KEY", "cog_x")
    env.setenv("DEVIN_ORG_ID", "org-123")
    env.setenv("DEVIN_POLL_SECONDS", "0")
    config.reload_settings()
    user, tid = add_user_and_task()
    gets = {"n": 0}

    def handler(req):
        if req.method == "POST":
            return httpx.Response(200, json={"session_id": "devin-1", "url": "https://app.devin.ai/sessions/1"})
        if req.url.path.endswith("/messages"):
            return httpx.Response(200, json={"items": []})
        gets["n"] += 1
        if gets["n"] < 2:
            return httpx.Response(200, json={"session_id": "devin-1", "status": "running", "status_detail": "working"})
        return httpx.Response(200, json={"session_id": "devin-1", "status": "running", "status_detail": "finished",
                                         "structured_output": {"text": "Put aside £X (cert: c1)",
                                                               "links": [{"title": "Workbook", "url": "https://p/s/t"}]}})

    channels.set_transport(httpx.MockTransport(handler))

    async def go():
        out = await devin.start_task(tid, user, "prompt")
        assert out["session_id"] == "devin-1" and out["version"] == "v3"
        assert store.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "running"
        await asyncio.wait_for(asyncio.gather(*list(devin._pollers.values())), 5)

    asyncio.run(go())
    assert store.one("SELECT status, result FROM tasks WHERE id=?", (tid,))["status"] == "done"
    msg = store.one("SELECT * FROM outbox WHERE to_addr='555'")
    assert "Put aside £X" in msg["body"] and "cert" not in msg["body"] and "Workbook: https://p/s/t" in msg["body"]
    assert "app.devin.ai" not in msg["body"], "the person is never sent to Devin's site"
    rows = devin.list_sessions()
    assert rows[0]["session_id"] == "devin-1" and rows[0]["status"] == "running/finished"


def test_poll_skips_delivery_if_result_already_posted(env):
    env.setenv("DEVIN_API_KEY", "cog_x")
    env.setenv("DEVIN_ORG_ID", "org-123")
    config.reload_settings()
    user, tid = add_user_and_task()
    with store.db() as conn:
        conn.execute("UPDATE tasks SET status='done' WHERE id=?", (tid,))
    channels.set_transport(httpx.MockTransport(
        lambda r: httpx.Response(200, json={"session_id": "d", "status": "exit", "status_detail": "finished"})))
    res = asyncio.run(devin.poll(tid, "d", "u", devin.DevinClient(), interval_s=0))
    assert res == "already_delivered"
    assert store.rows("SELECT * FROM outbox") == []


def test_summarise_falls_back_to_last_devin_message():
    text, links = devin.summarise({}, [{"source": "user", "message": "q"}, {"source": "devin", "message": "answer"}])
    assert text == "answer" and links == []


def test_prompt_contains_rules_and_endpoints(env):
    p = devin_prompt.build_prompt({"id": "usr_1", "name": "Helen Carter", "role": "client", "client": "carter"},
                                  "How much should I put aside for tax?", "carter", "tsk_1")
    assert "https://alfie.example/api/agent/clients/{client}/advice" in p
    assert "/api/agent/tasks/tsk_1/result" in p
    assert "Never compute" in p and "requires_confirmation=true" in p
    assert "How much should I put aside for tax?" in p


def test_progress_pings_while_a_task_runs(tmp_path, monkeypatch):
    """Every few seconds the person hears what is happening, and the pings stop when the task is done."""
    import asyncio

    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("DEVIN_PROGRESS_SECONDS", "0.05")
    from alfie import config

    config.reload_settings()
    from alfie.agent import devin
    from alfie.core import store

    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, preferred_channel, created) VALUES ('u','o','Helen','client','carter','web',0)")
        conn.execute("INSERT INTO tasks (id, created, user_id, kind, status, request, updated) VALUES ('t1',0,'u','devin','running','q',0)")

    async def run():
        ping = asyncio.create_task(devin.progress_pings("t1"))
        await asyncio.sleep(0.13)
        with store.db() as conn:
            conn.execute("UPDATE tasks SET status='done' WHERE id='t1'")
        await asyncio.wait_for(ping, 2)

    asyncio.run(run())
    bodies = [r["body"] for r in store.rows("SELECT body FROM outbox ORDER BY created")]
    assert 1 <= len(bodies) <= 3 and bodies[0].startswith("… Still on it")
