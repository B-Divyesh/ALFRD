"""End to end on the real Keane & Keith pack: connect -> ask -> severity routing ->
accountant approval -> client receives the verified answer. Every outbound
message/call goes to the outbox in dry-run mode, so this needs no credentials.

Requires the pack in data/pack (scripts/fetch_pack.sh) and Lean (~/.elan).
"""
from __future__ import annotations

import importlib
import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "data" / "pack"

pytestmark = pytest.mark.skipif(not (PACK / "clients" / "carter").exists(), reason="pack not downloaded")


@pytest.fixture()
def app_client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(PACK))
    monkeypatch.setenv("API_TOKEN", "test-token")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://proven.example")
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("SCANNER_DISABLED", "1")
    monkeypatch.setenv("MONITOR_DISABLED", "1")
    for k in ("TELEGRAM_BOT_TOKEN", "TWILIO_ACCOUNT_SID", "ELEVENLABS_API_KEY", "LINQ_API_KEY", "DEVIN_API_KEY"):
        monkeypatch.setenv(k, "")
    from proven import config

    config.reload_settings()
    from proven.core import store

    store.init_db()
    from proven.agent import orchestrator

    orchestrator.clear_cache()
    import proven.app as appmod

    appmod = importlib.reload(appmod)
    from fastapi.testclient import TestClient

    with TestClient(appmod.app) as c:
        c.headers.update({"Authorization": "Bearer test-token"})
        yield c


def _outbox(c):
    r = c.get("/api/outbox", params={"limit": 200})
    assert r.status_code == 200, r.text
    data = r.json()
    return data if isinstance(data, list) else data.get("items") or data.get("outbox") or []


def _connect(c, **kw):
    r = c.post("/api/connect", json=kw)
    assert r.status_code == 200, r.text
    return r.json()


def test_health_all_routers_loaded(app_client):
    h = app_client.get("/health").json()
    assert h["ok"]
    broken = {k: v for k, v in h["routers"].items() if v != "ok"}
    assert not broken, broken


def test_full_advise_flow(app_client):
    c = app_client
    fiona = _connect(c, org_name="Keane & Keith", name="Fiona Keane", role="accountant", client="carter",
                     phone="+447700900111", preferred_channel="telegram")
    helen = _connect(c, org_name="Keane & Keith", name="Helen Carter", role="client", client="carter",
                     phone="+447700900318", whatsapp="+447700900318", preferred_channel="whatsapp")
    assert fiona["org_id"] == helen["org_id"]

    r = c.post("/api/ask", json={"user_id": helen["user_id"], "text": "Quick one, how much should I put aside for tax this year?"})
    assert r.status_code == 200, r.text
    assert "Fiona is checking" in r.json()["reply"]

    out = _outbox(c)
    calls = [o for o in out if o["channel"] == "voice"]
    assert calls, "critical deposit issue must trigger a phone call to Fiona"
    assert "+447700900111" in calls[0]["to_addr"]
    assert all(o["dry_run"] for o in out)

    events = c.get("/api/events", params={"user_id": fiona["user_id"]}).json()
    events = events if isinstance(events, list) else events.get("items", events.get("events", []))
    by_kind = {e["kind"] + ":" + e["severity"] for e in events}
    assert "anomaly:critical" in by_kind and "anomaly:normal" in by_kind and "advice:normal" in by_kind
    low = [e for e in events if e["severity"] == "low"]
    assert low and all(e["status"] == "done" for e in low), "refunded fee overcharge is handled silently"

    tasks = c.get("/api/tasks", params={"user_id": fiona["user_id"]}).json()
    tasks = tasks if isinstance(tasks, list) else tasks.get("items", tasks.get("tasks", []))
    pending = [t for t in tasks if t["status"] == "awaiting_confirmation"]
    assert len(pending) >= 3
    advice_task = next(t for t in pending if t["kind"] == "send_client_message" and any(
        e["id"] == t["event_id"] and e["kind"] == "advice" for e in events))

    before = len(_outbox(c))
    r = c.post(f"/api/tasks/{advice_task['id']}/decide", json={"approved": True})
    assert r.status_code == 200, r.text
    out = _outbox(c)
    new = out[: len(out) - before] if out and out[0]["created"] >= out[-1]["created"] else out[before:]
    to_helen = [o for o in out if "+447700900318" in (o["to_addr"] or "") and "6,979.11" in (o["body"] or "")]
    assert to_helen, "Helen receives the approved answer"
    assert "3,489.56" in to_helen[0]["body"]


def test_advice_numbers_are_lean_verified(app_client):
    from proven.verify import lean_bridge

    if not lean_bridge.lean_available():
        pytest.skip("lean not installed")
    a = app_client.get("/api/agent/clients/carter/advice").json()
    assert a["jan_2027_total_p"] == 697911 and a["per_month_p"] == 348956
    assert a["proofs"]["all_verified"], a["proofs"]
    cid = a["certificate_ids"][0]
    cert = app_client.get(f"/api/certificates/{cid}").json()
    assert cert["verified"]


def test_close_new_file_without_code_change(app_client):
    c = app_client
    before = c.get("/api/agent/clients/carter/close", params={"include_this_week": False}).json()
    after = c.get("/api/agent/clients/carter/close").json()
    assert any(f["type"] == "missing_statement" for f in before["flags"])
    assert not any(f["type"] == "missing_statement" for f in after["flags"])
    assert all(r["matches"] for r in after["reconciliations"])
    assert any(r["received_via"] == "this-week" for r in after["reconciliations"])
    assert after["bank_integrity"]["ok"]
    rent = next(b for b in after["boxes"] if b["key"] == "rent")
    assert rent["cumulative_p"] == 4830000  # deposit excluded from rent


def test_chase_reads_replies(app_client):
    ch = app_client.get("/api/agent/clients/carter/chase").json()
    assert [i["status"] for i in ch["items"]] == ["answered", "answered", "cleared"]
    before = app_client.get("/api/agent/clients/carter/chase", params={"include_this_week": False}).json()
    assert [i["status"] for i in before["items"]] == ["open", "open", "open"]


def test_rescan_is_idempotent(app_client):
    c = app_client
    _connect(c, org_name="Keane & Keith", name="Fiona Keane", role="accountant", client="carter", phone="+447700900111")
    _connect(c, org_name="Keane & Keith", name="Helen Carter", role="client", client="carter", phone="+447700900318")
    first = c.post("/api/agent/clients/carter/scan").json()["routed"]
    n_out = len(_outbox(c))
    second = c.post("/api/agent/clients/carter/scan").json()["routed"]
    assert first and all(r["route"] == "duplicate" for r in second)
    assert len(_outbox(c)) == n_out


def test_documents_and_share_links(app_client):
    c = app_client
    helen = _connect(c, org_name="Keane & Keith", name="Helen Carter", role="client", client="carter", phone="+447700900318")
    r = c.post("/api/ask", json={"user_id": helen["user_id"], "text": "make me a spreadsheet of the quarter"})
    assert r.status_code == 200
    m = re.search(r"https://proven\.example(/s/[\w-]+)", r.json()["reply"])
    assert m, r.json()["reply"]
    dl = c.get(m.group(1))
    assert dl.status_code == 200 and dl.content[:2] == b"PK"


def test_evidence_endpoint_is_path_safe(app_client):
    ok = app_client.get("/api/evidence", params={"file": "clients/carter/PROFILE.md"})
    assert ok.status_code == 200 and "Helen Carter" in ok.text
    bad = app_client.get("/api/evidence", params={"file": "../../.env"})
    assert bad.status_code == 404


def test_token_required(app_client):
    r = app_client.get("/api/agent/clients/carter/advice", headers={"Authorization": ""})
    assert r.status_code == 401


def test_pipeline_is_clean_and_fully_proved(app_client):
    from proven.verify import lean_bridge

    if not lean_bridge.lean_available():
        pytest.skip("lean not installed")
    r = app_client.get("/api/agent/clients/carter/pipeline").json()
    assert r["clean"] and r["proved"] == r["claims"] and r["claims"] >= 60
    stages = {s["stage"]: s for s in r["stages"]}
    assert stages["classify"]["details"]["unclassified"] == []
    rules = {j["rule"] for j in stages["review"]["details"]["needs_a_person"]}
    assert rules == {"R-DEPOSIT", "R-CAPITAL"}


def test_gate_rejects_unproven_figures_from_the_agent(app_client):
    c = app_client
    helen = _connect(c, org_name="Keane & Keith", name="Helen Carter", role="client", client="carter", phone="+447700900318")
    fiona = _connect(c, org_name="Keane & Keith", name="Fiona Keane", role="accountant", client="carter", phone="+447700900111")
    from proven.core import store

    tid = store.new_id("tsk")
    with store.db() as conn:
        conn.execute("INSERT INTO tasks (id, created, user_id, kind, status, request, updated) VALUES (?,?,?,?,?,?,?)",
                     (tid, store.now(), helen["user_id"], "devin", "running", "q", store.now()))
    adv = c.get("/api/agent/clients/carter/advice").json()  # certifies £6,979.11 etc.
    bad = c.post(f"/api/agent/tasks/{tid}/result", json={"text": "Put aside £6,979.11, plus £1,234.00 for luck."})
    assert bad.status_code == 422 and "£1,234.00" in bad.json()["detail"]["unproven"]
    good = c.post(f"/api/agent/tasks/{tid}/result", json={"text": f"Put aside £6,979.11 by 31 January (cert: {adv['certificate_ids'][1]})."})
    assert good.status_code == 200 and good.json()["gate"]["ok"]
    out = _outbox(c)
    assert any("6,979.11" in (o["body"] or "") for o in out)
    # third time with an unproven figure: delivered to Fiona for review, not to Helen
    tid2 = store.new_id("tsk")
    with store.db() as conn:
        conn.execute("INSERT INTO tasks (id, created, user_id, kind, status, request, updated) VALUES (?,?,?,?,?,?,?)",
                     (tid2, store.now(), helen["user_id"], "devin", "running", "q", store.now()))
    for _ in range(2):
        assert c.post(f"/api/agent/tasks/{tid2}/result", json={"text": "You owe £99,999.99."}).status_code == 422
    r = c.post(f"/api/agent/tasks/{tid2}/result", json={"text": "You owe £99,999.99."})
    assert r.status_code == 200 and not r.json()["gate"]["ok"]
    t = store.one("SELECT status FROM tasks WHERE id=?", (tid2,))
    assert t["status"] == "awaiting_review"
    assert not any("99,999.99" in (o["body"] or "") and o["to_addr"] != fiona["user_id"] and "unproven" not in (o["body"] or "") for o in _outbox(c))
