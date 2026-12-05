"""Alfie works for any of the five Keane & Keith clients, and you can choose which one you are."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "pack" / "starter" / "data" / "bank_lines.jsonl").exists(), reason="pack not downloaded")
OTHERS = ["larkhall", "hughes", "marram-moth", "jordan-lee"]


@pytest.fixture()
def world(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(ROOT / "data" / "pack"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("ALFIE_SYNC_BACKGROUND", "1")
    monkeypatch.setenv("API_TOKEN", "t")
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401
    import alfie.agent.intake  # noqa: F401
    import alfie.agent.understand  # noqa: F401
    import alfie.engine.filing  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.agent import context, onboarding, orchestrator
    from alfie.core import store

    orchestrator.clear_cache()
    context.clear_cache()
    store.init_db()
    onboarding.ensure_columns()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K&K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, preferred_channel, created) VALUES ('h','o','Helen Carter','client','carter','web',1)")


def ask(text):
    from alfie.core import dispatch
    from alfie.core.models import InboundMessage

    return asyncio.run(dispatch.handle_inbound(InboundMessage("web", "h", text)))


@pytest.mark.parametrize("client", OTHERS)
def test_overview_is_proved_for_every_client(world, client):
    from alfie.engine import generic_engine as ge
    from alfie.verify import lean_bridge

    d = ge.overview(client, certify=lean_bridge.lean_available())
    assert [m["month"] for m in d["months"]] == ["September", "October", "November"]
    assert all(isinstance(m[k], int) for m in d["months"] for k in ("in_p", "out_p", "net_p"))
    assert d["in_p"] == sum(m["in_p"] for m in d["months"]) and d["net_p"] == d["in_p"] - d["out_p"] and d["lines"] > 100
    assert d["top_payers"] and d["top_payees"] and d["biggest_in"][0]["evidence"]["file"].startswith("clients/")
    if lean_bridge.lean_available():
        assert d["proofs"]["all_verified"], d["proofs"]


def test_owner_names_come_from_the_profiles(world):
    from alfie.engine import generic_engine as ge

    assert ge.owner("larkhall")[0] == "Maya Fernandes" and ge.owner("hughes")[0] == "Sam Hughes"
    assert ge.owner("marram-moth")[0] == "Ellie Marsh" and ge.owner("jordan-lee")[0] == "Jordan Lee" and ge.owner("carter")[0] == "Helen Carter"


def test_chase_reads_the_firms_questions_and_this_weeks_replies(world):
    from alfie.engine import generic_engine as ge

    h = ge.chase("hughes")
    assert len(h["items"]) == 3 and "Brixmoor" in h["items"][0]["question"]
    assert h["items"][0]["mentions"] and h["items"][0]["mentions"][0]["kind"] == "voice note"   # Sam's voice note
    assert h["items"][1]["mentions"] and not h["items"][2]["mentions"]                           # he ignored the CIS statement
    assert "Calloway" in h["draft_message"] and "Brixmoor" not in h["draft_message"]
    j = ge.chase("jordan-lee")
    assert j["items"][0]["status_now"].startswith("two replies"), "Jordan and his assistant both answered the £3,000 question"
    lk = ge.chase("larkhall")
    assert [bool(i["mentions"]) for i in lk["items"]] == [True, False, False], "a forwarded email is not an answer"


@pytest.mark.parametrize("client", ["larkhall", "hughes", "marram-moth"])
def test_deadlines_from_hmrc_records(world, client):
    from alfie.engine import generic_engine as ge

    dl = ge.deadlines(client)
    assert dl["open"] and "VAT return for the period to 30 November 2026: open, due 7 January 2027" in dl["open"][0]["text"]


def test_issues_are_modest_and_never_critical(world):
    from alfie.core.models import Severity
    from alfie.engine import generic_engine as ge

    for client in OTHERS:
        for e in ge.issues(client):
            assert e.severity == Severity.NORMAL and not e.requires_confirmation and e.data.get("dedupe_key") and not e.data.get("action")
    assert any("£212.40" in e.title for e in ge.issues("hughes"))


def test_switching_client_in_the_chat(world):
    from alfie.core import store

    assert "five clients" in ask("clients")
    welcome = ask("be Sam")
    assert "You're now Sam Hughes of Hughes Build & Renovate" in welcome and "1 Where did the money go" in welcome
    u = store.one("SELECT name, client FROM users WHERE id='h'")
    assert (u["name"], u["client"]) == ("Sam Hughes", "hughes")
    fin = ask("show me my financials")
    assert "Hughes Build & Renovate" in fin and "£23,324.00 came in" in fin and "/s/" in fin
    assert "Brixmoor" in ask("2") or "Brixmoor" in ask("what do you still need from me?")
    assert "7 January 2027" in ask("what's due?")
    tax = ask("how much should I put aside for tax?")  # the tax layer plans for any kind of client, not only Helen
    assert tax.startswith("Sam, put aside") and "£6,979.11" not in tax and "wired for one client" not in tax
    filing = ask("file my quarterly update")
    assert "Helen Carter" in filing, "filing end to end is still Helen-only, and Alfie says so"
    assert "You're now Maya Fernandes" in ask("switch to larkhall")
    assert "Larkhall Coffee Roasters" in ask("show me my financials")
    # ordinary sentences never switch client
    ask("be honest about the coffee order")
    ask("I'm confused")
    assert store.one("SELECT client FROM users WHERE id='h'")["client"] == "larkhall"
    # and back to Helen: her answers are unchanged
    assert "Welcome to Alfie" in ask("I'm Helen")
    assert store.one("SELECT name, client FROM users WHERE id='h'") == {"name": "Helen Carter", "client": "carter"}
    reply = ask("how much should I put aside for tax this year?")
    assert "£6,979.11" in reply or "Fiona is checking" in reply


def test_carter_figures_unchanged(world):
    from alfie.agent import orchestrator

    assert orchestrator.cached("advise", "carter")["jan_2027_total_p"] == 697911
    with pytest.raises(LookupError):
        orchestrator.cached("advise", "larkhall")


def test_web_routes_list_and_switch_clients(world):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from alfie.agent import onboarding
    from alfie.api import me_routes
    from alfie.core import store

    app = FastAPI(); app.include_router(me_routes.router)
    c = TestClient(app)
    H = {"X-Alfie-Key": onboarding.user_key("h")}
    listed = c.get("/api/me/clients", headers=H).json()
    assert listed["current"] == "carter" and {x["id"] for x in listed["clients"]} == {"carter", "larkhall", "hughes", "marram-moth", "jordan-lee"}
    r = c.post("/api/me/client", headers=H, json={"client": "marram-moth"}).json()
    assert r["ok"] and r["client"] == "marram-moth" and r["name"] == "Ellie Marsh"
    assert store.one("SELECT client FROM users WHERE id='h'")["client"] == "marram-moth"
    feed = c.get("/api/me/feed", headers=H).json()["items"]
    assert any("You're now Ellie Marsh" in (i.get("text") or "") for i in feed)
    assert c.post("/api/me/client", headers=H, json={"client": "nobody"}).status_code == 404
    assert c.get("/api/me/clients").status_code == 401


def test_cash_explainers_pass_the_proof_gate(world):
    """Every amount the cash video says has just been proved (no rendering here)."""
    import time

    from alfie.engine import gate
    from alfie.engine.proofs import Proofs
    from alfie.media import explainers
    from alfie.verify import lean_bridge

    if not lean_bridge.lean_available():
        pytest.skip("lean not installed")
    assert explainers.kind_for_client("hughes", "") == "cash_hughes" and explainers.kind_for_client("carter", "my tax bill") == "tax_bill"
    for client in OTHERS:
        t0 = time.time() - 1
        proofs = Proofs()
        spec = explainers.BUILDERS[f"cash_{client}"](proofs)
        proofs.run()
        assert proofs.all_verified(), (client, proofs.summary())
        verdict = gate.check(spec["script"], t0)
        assert verdict.ok, (client, verdict.unproven)
        assert len(spec["script"]) <= 600 and spec["script"].startswith("Hi ")
