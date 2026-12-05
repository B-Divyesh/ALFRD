"""Quick understanding: small talk, 'I don't understand' -> a video on the last topic, and direct answers from proved facts."""
from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(not (ROOT / "data" / "pack" / "clients" / "carter").exists(), reason="pack not downloaded")


@pytest.fixture()
def helen(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(ROOT / "data" / "pack"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("ALFIE_SYNC_BACKGROUND", "1")
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401
    import alfie.agent.intake  # noqa: F401
    import alfie.agent.understand  # noqa: F401
    import alfie.engine.filing  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.agent import orchestrator
    from alfie.core import store

    orchestrator.clear_cache()
    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K&K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, preferred_channel, created) VALUES ('h','o','Helen Carter','client','carter','web',1)")


def ask(text):
    from alfie.core import dispatch
    from alfie.core.models import InboundMessage

    return asyncio.run(dispatch.handle_inbound(InboundMessage("web", "h", text)))


def test_classification():
    from alfie.agent import understand as u

    assert u.topic_of("why was october lower than september?")[0] == "payout_oct"
    assert u.topic_of("what's going on with marcus's deposit")[0] == "deposit"
    assert u.CONFUSED.search("sorry, I don't really understand that") and u.CONFUSED.search("explain") and u.CONFUSED.search("huh?")
    assert not u.CONFUSED.search("how much should I put aside for tax?")
    assert u.ask_type("why is it so much") == "why" and u.ask_type("when is it due") == "when"
    assert "advance payments" in u.glossary_answer("what is a payment on account?")


def test_small_talk_never_starts_a_research_task(helen):
    from alfie.core import store

    assert "welcome" in ask("thanks!").lower()
    assert "I'm Alfie" in ask("who are you?")
    assert store.one("SELECT count(*) AS n FROM tasks WHERE kind='devin'")["n"] == 0


def test_why_question_is_answered_at_once_from_proved_facts(helen):
    from alfie.core import store

    reply = ask("Why was my October payout so much lower than September?")
    assert "£3,874.57" in reply and "£1,333.23 lower" in reply and "boiler" in reply and "give me a minute" not in reply.lower()
    assert store.one("SELECT count(*) AS n FROM tasks WHERE kind='devin'")["n"] == 0
    assert "payment on account" in ask("what is a payment on account?").lower() or "advance payments" in ask("what is a payment on account?")
    assert "Daniel Okafor" in ask("who are my tenants?")
    assert "20%" in ask("how does the mortgage interest work?")


def test_not_understanding_sends_a_video_about_the_last_topic(helen, monkeypatch):
    from alfie.agent import demo, understand

    sent = []

    async def fake_send_video(kind, user, msg, quiet=False):
        sent.append((kind, quiet))
        return f"video:{kind}"

    monkeypatch.setattr(demo, "send_video", fake_send_video)
    ask("why is my tax bill so high?")
    assert understand.last_topic("h") == "tax_due"
    assert ask("I don't understand") == "video:tax_bill" and sent[-1] == ("tax_bill", True)
    assert ask("I'm confused about the deposit") == "video:deposit_explained"
    ask("how does the mortgage interest work?")
    assert ask("explain") == "video:mortgage_explained"


def test_new_explainers_pass_the_proof_gate():
    """The three topic explainers only say amounts that Lean has just proved (no rendering here)."""
    import time

    from alfie.engine import gate
    from alfie.engine.proofs import Proofs
    from alfie.media import explainers
    from alfie.verify import lean_bridge

    if not lean_bridge.lean_available():
        pytest.skip("lean not installed")
    for kind in ("deposit_explained", "architect_explained", "mortgage_explained"):
        t0 = time.time() - 1
        proofs = Proofs()
        spec = explainers.BUILDERS[kind](proofs)
        proofs.run()
        assert proofs.all_verified(), (kind, proofs.summary())
        verdict = gate.check(spec["script"], t0)
        assert verdict.ok, (kind, verdict.unproven)
        assert len(spec["script"]) <= 650


def test_analytical_questions_are_left_for_the_agent(helen):
    """A comparison is not a topic lookup: one stray keyword must not produce a canned answer."""
    from alfie.agent import understand as u
    from alfie.core import store

    q = "Compare my three flats: which one earns me the most after its costs since October, and why?"
    assert u.COMPLEX.search(q)
    reply = ask(q)
    assert "£1,333.23 lower" not in reply, "must not answer with the October explanation"
    assert store.one("SELECT count(*) AS n FROM tasks WHERE kind='devin'")["n"] == 1
