"""'File my quarterly update': prepared end to end, one approval, never sent before the period ends."""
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
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K&K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, whatsapp, preferred_channel, created) "
                     "VALUES ('f','o','Fiona Keane','accountant','','+447700900111','whatsapp',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, whatsapp, preferred_channel, created) "
                     "VALUES ('h','o','Helen Carter','client','carter','+447700900318','whatsapp',1)")


def test_intent():
    from alfie.agent.orchestrator import detect_intent

    assert detect_intent("can you file my quarterly update?") == "file"
    assert detect_intent("submit my MTD return please") == "file"
    assert detect_intent("how's the quarter looking?") == "close"


def test_prepared_then_one_approval(world):
    from alfie.core import dispatch, store
    from alfie.core.models import InboundMessage
    from alfie.engine import filing

    reply = asyncio.run(dispatch.handle_inbound(InboundMessage("web", "h", "Can you file my quarterly update?")))
    assert "prepared" in reply and "£48,300.00" in reply and "5 January" in reply and "Fiona just needs to approve" in reply
    row = store.one("SELECT * FROM filings")
    assert row["status"] == "draft" and '"periodAmount": "48300.00"' in row["payload"] and row["period_to"] == "2027-01-05"
    task = store.one("SELECT * FROM tasks WHERE user_id='f' AND kind='approve_filing'")
    assert task and task["status"] == "awaiting_confirmation"
    out = asyncio.run(dispatch.handle_confirmation(task["id"], True, via="web"))
    assert "ready to send to HMRC once the period ends on 5 January 2027" in out
    assert store.one("SELECT status FROM filings")["status"] == "approved_ready"
    assert filing.pounds(-1240) == "-12.40" and filing.pounds(5) == "0.05"
    # asking again with the same figures does not create a second filing or a second approval request
    asyncio.run(dispatch.handle_inbound(InboundMessage("web", "h", "file my quarterly update")))
    assert store.one("SELECT count(*) AS n FROM filings")["n"] == 1
    assert store.one("SELECT count(*) AS n FROM tasks WHERE kind='approve_filing'")["n"] == 1


def test_filing_follows_hmrc_obligations_and_lists_deadlines(world):
    from datetime import date

    from alfie.core import dispatch
    from alfie.core.models import InboundMessage
    from alfie.engine import filing

    ob = filing.next_open("carter", date(2026, 12, 5))
    assert ob["periodEndDate"] == "2027-01-05" and ob["dueDate"] == "2027-02-07" and not ob["overdue"]
    f = filing.prepare("carter", "o")
    assert f["payload"]["businessId"] == "XPIS90012345952" and f["obligations_source"].endswith("mtd-it-obligations-carter.json")
    assert f["hmrc_received"][-1] == {"period_end": "2026-10-05", "received": "2026-11-06"}
    reply = asyncio.run(dispatch.handle_inbound(InboundMessage("web", "h", "what deadlines do I have coming up?")))
    assert "received by HMRC on 6 Nov 2026" in reply and "open, due 7 Feb 2027" in reply and "£6,979.11 due 31 Jan 2027" in reply
