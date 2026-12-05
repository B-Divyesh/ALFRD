"""The default approval policy: ask only when something is costly or leaves the firm."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "pack" / "clients" / "carter").exists(), reason="pack not downloaded")


@pytest.fixture()
def account(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(ROOT / "data" / "pack"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("ALFIE_SYNC_BACKGROUND", "1")
    monkeypatch.setenv("ADVICE_REVIEW", "0")
    monkeypatch.setenv("APPROVALS", "minimal")
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401
    import alfie.agent.intake  # noqa: F401
    import alfie.engine.filing  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.agent import orchestrator
    from alfie.core import dispatch, store
    from alfie.core.models import InboundMessage

    orchestrator.clear_cache()
    store.init_db()
    asyncio.run(dispatch.handle_inbound(InboundMessage("imessage", "+447700900555", "hi")))  # signs up client + reviewer
    yield
    orchestrator.clear_cache()


def ask(text):
    from alfie.core import dispatch
    from alfie.core.models import InboundMessage

    return asyncio.run(dispatch.handle_inbound(InboundMessage("imessage", "+447700900555", text)))


def test_tax_answer_needs_no_permission(account):
    from alfie.core import store

    reply = ask("How much should I put aside for tax this year?")
    assert "£6,979.11" in reply and "Fiona is checking" not in reply
    kinds = [(t["kind"], t["status"]) for t in store.rows("SELECT kind, status FROM tasks")]
    titles = [e["title"] for e in store.rows("SELECT title FROM events e JOIN tasks t ON t.event_id = e.id WHERE t.status='awaiting_confirmation'")]
    assert all("deposit" in t.lower() for t in titles), f"only the costly deposit may wait for a yes: {titles} {kinds}"


def test_internal_treatment_is_done_and_reported_not_asked(account):
    from alfie.core import store

    ask("is anything wrong in my books? check for issues")
    capital = store.one("SELECT e.id, e.status FROM events e WHERE e.title LIKE '%architect%'")
    assert capital, "the architect's fee case is raised"
    assert not store.one("SELECT id FROM tasks WHERE event_id=?", (capital["id"],)), "and it does not wait for an approval"
    bodies = [r["body"] for r in store.rows("SELECT body FROM outbox ORDER BY created")]
    assert any("I've dealt with it" in b and "architect" in b.lower() for b in bodies), "the accountant is told what was done"
    assert any("can't go under repairs" in b or "improvement" in b for b in bodies), "and the client got the explanation"


def test_costly_and_outside_actions_still_need_a_yes(account):
    from alfie.core import store

    ask("check my books for issues")
    ask("file my quarterly update")
    waiting = [r["kind"] for r in store.rows("SELECT kind FROM tasks WHERE status='awaiting_confirmation'")]
    assert "approve_filing" in waiting, "sending to HMRC waits for the one approval"
    assert "send_client_message" in waiting, "the costly deposit case waits for a yes"
