"""The agent's fast path: one-shot context, batched proofs and documents, and a one-call finish."""
from __future__ import annotations

import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "pack" / "clients" / "carter").exists(), reason="pack not downloaded")

AUTH = {"Authorization": "Bearer speed-token"}


@pytest.fixture(scope="module")
def api(tmp_path_factory):
    """One data dir for the module, so the engine results and their certificates are computed once."""
    mp = pytest.MonkeyPatch()
    data = tmp_path_factory.mktemp("speed")
    for k, v in {"DATA_DIR": str(data), "PACK_DIR": str(ROOT / "data" / "pack"), "DRY_RUN": "1", "API_TOKEN": "speed-token",
                 "PUBLIC_BASE_URL": "https://alfie.example", "DEVIN_BACKEND": "off", "DEVIN_PROGRESS_SECONDS": "0",
                 "RESEND_API_KEY": "", "EMAIL_FROM": "", "PREWARM_DISABLED": "1"}.items():
        mp.setenv(k, v)
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401  (tables)
    import alfie.agent.intake  # noqa: F401
    import alfie.engine.filing  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.agent import context, orchestrator
    from alfie.core import store
    from alfie.verify import lean_bridge

    if not lean_bridge.lean_available():
        mp.undo()
        pytest.skip("lean not installed")
    orchestrator.clear_cache()
    context.clear_cache()
    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K&K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, preferred_channel, created) "
                     "VALUES ('h','o','Helen Carter','client','carter','web',0)")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from alfie.api import agent_routes

    app = FastAPI()
    app.include_router(agent_routes.router)
    with TestClient(app) as c:
        c.headers.update(AUTH)
        yield c
    orchestrator.clear_cache()
    context.clear_cache()
    mp.undo()
    config.reload_settings()


@pytest.fixture(autouse=True)
def _module_env(api, monkeypatch):
    """conftest's per-test fixtures may blank or reset env; re-assert what this module needs."""
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("API_TOKEN", "speed-token")


def _task() -> str:
    from alfie.core import store

    tid = store.new_id("tsk")
    with store.db() as conn:
        conn.execute("INSERT INTO tasks (id, created, user_id, kind, status, request, updated) VALUES (?,?,?,?,?,?,?)",
                     (tid, time.time(), "h", "devin", "running", "q", time.time()))
    return tid


def _last_message() -> str:
    from alfie.core import store

    return store.one("SELECT body FROM outbox WHERE to_addr='h' ORDER BY created DESC LIMIT 1")["body"]


def test_context_is_one_call_with_everything(api):
    r = api.get("/api/agent/clients/carter/context")
    assert r.status_code == 200, r.text
    d = r.json()
    assert {"digest", "close", "advise", "issues", "chase", "pipeline", "obligations", "profile"} <= set(d)
    assert d["digest"]["tax"]["due_31_jan_2027"] == "£6,979.11"
    october = next(s for s in d["digest"]["statements"] if s["number"].startswith("HBL-2026-10"))
    assert october["payout"] == "£3,874.57" and any(l["amount"] == "-£3,150.00" for l in october["lines"])
    assert d["pipeline"]["clean"] and d["pipeline"]["proved"] == d["pipeline"]["claims"]
    assert "Helen Carter" in d["profile"] and d["obligations"]["details"]
    assert api.get("/api/agent/clients/nobody/context").status_code == 404
    assert api.get("/api/agent/clients/carter/context", headers={"Authorization": ""}).status_code == 401


def test_digest_text_fits_the_prompt(api):
    from alfie.agent import context, devin_prompt

    text = context.digest_text("carter")
    assert len(text) <= 5500
    assert "£5,207.80" in text and "£3,874.57" in text and "£1,333.23 lower" in text and "£6,979.11" in text
    p = devin_prompt.build_prompt({"id": "h", "name": "Helen Carter", "role": "client", "client": "carter"}, "Why was October lower?", "carter", "tsk_9")
    assert "AGENT STATEMENTS" in p and "£3,874.57" in p, "the digest is in the prompt"
    assert "> c.json & curl" in p and "& wait" in p, "the parallel example is in the prompt"
    assert "ONE CALL" in p and "within 60 seconds" in p and "/api/agent/tasks/tsk_9/result" in p
    assert "Never compute" in p and "requires_confirmation=true" in p


def test_batch_proves_and_builds_together(api):
    doc = {"kind": "pdf", "title": "Breakdown A", "sections": [{"heading": "H", "paragraphs": ["p"],
                                                               "table": {"columns": ["What", "Amount"], "rows": [["Rent", 630000]], "money_cols": [1]}}]}
    r = api.post("/api/agent/batch", json={"client": "carter", "org_id": "o", "verify": [
        {"kind": "difference", "inputs": {"a_p": 520780, "b_p": 387457}, "outputs": {"diff_p": 133323}},
        {"kind": "sum", "inputs": {"label": "x", "items_p": [100, 250]}, "outputs": {"total_p": 350}},
        {"kind": "sum", "inputs": {"label": "wrong", "items_p": [100, 250]}, "outputs": {"total_p": 999}},
    ], "documents": [doc, {**doc, "kind": "xlsx", "title": "Breakdown B"}]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert [c["verified"] for c in d["certificates"]] == [True, True, False]
    assert [x["kind"] for x in d["documents"]] == ["pdf", "xlsx"] and all("/s/" in x["share_url"] for x in d["documents"])
    assert d["seconds"] < 30


def test_client_figures_need_no_citation(api):
    tid = _task()
    r = api.post(f"/api/agent/tasks/{tid}/result", json={
        "text": "Your October payout was £3,874.57 against £5,207.80 in September, so £1,333.23 lower. The boiler cost £3,150.00."})
    assert r.status_code == 200, r.text
    assert r.json()["gate"]["ok"] and r.json()["gate"]["cited"] == []
    body = _last_message()
    assert "£1,333.23 lower" in body and "cert" not in body


def test_new_figure_passes_only_with_its_proof(api):
    tid = _task()
    text = "November's payout was £53.00 higher than September's."
    bad = api.post(f"/api/agent/tasks/{tid}/result", json={"text": text})
    assert bad.status_code == 422 and bad.json()["detail"]["unproven"] == ["£53.00"]
    wrong = api.post(f"/api/agent/tasks/{tid}/result", json={"text": text, "verify": [
        {"kind": "difference", "inputs": {"a_p": 526080, "b_p": 520780}, "outputs": {"diff_p": 5400}}]})
    assert wrong.status_code == 422 and wrong.json()["detail"]["failed_claims"][0]["kind"] == "difference"
    tid2 = _task()
    ok = api.post(f"/api/agent/tasks/{tid2}/result", json={"text": text, "verify": [
        {"kind": "difference", "inputs": {"a_p": 526080, "b_p": 520780}, "outputs": {"diff_p": 5300}}]})
    assert ok.status_code == 200, ok.text
    assert ok.json()["certificates"][0]["verified"] and "£53.00 higher" in _last_message()
    # a figure nothing proves is still stopped
    tid3 = _task()
    assert api.post(f"/api/agent/tasks/{tid3}/result", json={"text": "You owe £99,999.99."}).status_code == 422


def test_documents_in_the_final_call_are_attached(api):
    tid = _task()
    r = api.post(f"/api/agent/tasks/{tid}/result", json={
        "text": "October paid you £3,874.57. I've put the breakdown in a document.",
        "documents": [{"kind": "pdf", "title": "October breakdown", "sections": [{"heading": "Lines", "bullets": ["Rent", "Fees"]}]}]})
    assert r.status_code == 200, r.text
    url = r.json()["documents"][0]["share_url"]
    assert url.startswith("https://alfie.example/s/")
    assert f"October breakdown: {url}" in _last_message()


def test_inputs_written_at_the_top_level_are_understood(api):
    r = api.post("/api/agent/batch", json={"client": "carter", "org_id": "o", "verify": [
        {"kind": "sum", "label": "changeover", "items_p": [28800, 16500, 36000], "outputs": {"total_p": 81300}}]})
    assert r.status_code == 200 and r.json()["certificates"][0]["verified"]
