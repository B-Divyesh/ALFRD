"""After a call ends, the person gets one wrap-up message and the agreed action is carried out."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest


@pytest.fixture()
def world(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parent.parent
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(root / "data" / "pack"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://proven.example")
    from proven import config

    config.reload_settings()
    import proven.agent.demo  # noqa: F401
    import proven.agent.intake  # noqa: F401
    import proven.agent.orchestrator  # noqa: F401  (registers send_client_message)
    import proven.storage.files  # noqa: F401
    from proven.core import dispatch, store
    from proven.core.models import Event, Severity

    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K&K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, phone, whatsapp, preferred_channel, created) "
                     "VALUES ('f','o','Fiona Keane','accountant','','+447700900111','+447700900111','whatsapp',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, phone, whatsapp, preferred_channel, created) "
                     "VALUES ('h','o','Helen Carter','client','carter','+447700900318','+447700900318','whatsapp',1)")
    ev = Event(kind="anomaly", client="carter", audience="accountant", severity=Severity.CRITICAL, exposure_p=744231,
               title="Unprotected deposit", body="Facts.", requires_confirmation=True, proposed_action="Message Helen.",
               data={"action": "send_client_message", "client_message": "Hi Helen, please protect the deposit today.", "dedupe_key": "d1"})
    routed = asyncio.run(dispatch.publish(ev, ["f"]))
    return routed[0]["event"], routed[0]["task"]


def _bodies():
    from proven.core import store

    return [(r["to_addr"], r["body"]) for r in store.rows("SELECT to_addr, body FROM outbox WHERE channel='whatsapp' ORDER BY created")]


def test_yes_on_the_call_sends_everything_once(world):
    from proven.core import dispatch, store

    event_id, task_id = world
    before = len(_bodies())
    asyncio.run(dispatch.handle_call_result(event_id, "agent: shall I? user: yes", {"decision": "approve", "note": "do it today"}))
    new = _bodies()[before:]
    assert any("+447700900318" in to and "protect the deposit today" in body for to, body in new), "Helen gets the agreed message"
    wrap = [body for to, body in new if "+447700900111" in to and "Thanks for taking the call" in body]
    assert len(wrap) == 1 and "You said yes" in wrap[0] and "Sent to Helen" in wrap[0] and "/app/event.html?id=" in wrap[0]
    assert "Noted: do it today" in wrap[0]
    assert store.one("SELECT status FROM tasks WHERE id=?", (task_id,))["status"] == "done"
    n = len(_bodies())
    asyncio.run(dispatch.handle_call_result(event_id, "same call, post-call webhook", {"decision": "approve"}))
    assert len(_bodies()) == n, "the second notification for the same call sends nothing more"


def test_no_decision_leaves_it_open_with_a_code(world):
    from proven.core import dispatch, store

    event_id, task_id = world
    before = len(_bodies())
    asyncio.run(dispatch.handle_call_result(event_id, "they hung up", {}))
    new = _bodies()[before:]
    assert len(new) == 1 and f"YES {dispatch.short_code(task_id)}" in new[0][1] and "didn't catch a decision" in new[0][1]
    assert store.one("SELECT status FROM tasks WHERE id=?", (task_id,))["status"] == "awaiting_confirmation"
