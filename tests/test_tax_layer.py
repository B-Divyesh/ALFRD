"""The tax layer: scenario (who is this taxpayer) -> rules (a catalogue, each formalised in Lean) -> planner.

Works for all five clients and for what-ifs; Helen's established answer must not move.
"""
from __future__ import annotations

import asyncio
import importlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "data" / "pack"
pytestmark = pytest.mark.skipif(not (PACK / "starter" / "data" / "bank_lines.jsonl").exists(), reason="pack not downloaded")
CLIENTS = ["carter", "larkhall", "hughes", "marram-moth", "jordan-lee"]

# (kind, inputs, true outputs, a false output)
NEW_KINDS = [
    ("class4_nic", {"year": "2026-27", "profit_p": 60_000_00}, {"nic_p": 2_456_60}, {"nic_p": 2_456_61}),
    ("corporation_tax", {"profit_p": 100_000_00}, {"tax_p": 22_750_00}, {"tax_p": 25_000_00}),
    ("vat_from_gross", {"gross_p": 12_000, "rate_bp": 2000}, {"vat_p": 2_000}, {"vat_p": 2_400}),
    ("vat_due", {"output_vat_p": 100, "input_vat_p": 250}, {"due_p": -150}, {"due_p": 150}),
    ("cis_deduction", {"labour_p": 100_000, "rate_bp": 2000}, {"deduction_p": 20_000}, {"deduction_p": 30_000}),
    ("vat_threshold", {"turnover_p": 80_000_00}, {"over": False, "headroom_p": 10_000_00}, {"over": True, "headroom_p": 10_000_00}),
    ("annualise", {"amount_p": 1_000, "months": 3}, {"annual_p": 4_000}, {"annual_p": 3_000}),
]


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(PACK))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("API_TOKEN", "test-token")
    from alfie import config

    config.reload_settings()
    import alfie.storage.files  # noqa: F401  (modules register their tables before the database is created)
    import alfie.verify.lean_bridge  # noqa: F401
    from alfie.core import store

    store.init_db()
    return tmp_path


def _lean():
    from alfie.verify import lean_bridge

    if not lean_bridge.lean_available():
        pytest.skip("Lean is not installed here")
    return lean_bridge


# ----------------------------------------------------------------------------- the rules, by hand


def test_class4_nic_hand_checked():
    from alfie.rules import uk_tax as t

    assert t.class4_nic("2026-27", 30_000_00) == 1_045_80          # 6% x (30,000 - 12,570)
    assert t.class4_nic("2026-27", 60_000_00) == 2_456_60          # 6% x 37,700 + 2% x 9,730
    assert t.class4_nic("2026-27", 12_570_00) == 0 and t.class4_nic("2026-27", 0) == 0
    assert t.class4_nic("2026-27", 50_270_00) == 2_262_00
    with pytest.raises(ValueError):
        t.class4_nic("1999-00", 1)


def test_corporation_tax_hand_checked():
    from alfie.rules import uk_tax as t

    assert t.corporation_tax(40_000_00) == 7_600_00                # 19%
    assert t.corporation_tax(100_000_00) == 22_750_00              # 25,000 - 3/200 x 150,000
    assert t.corporation_tax(300_000_00) == 75_000_00              # 25%
    assert t.corporation_tax(50_000_00) == 9_500_00 and t.corporation_tax(250_000_00) == 62_500_00
    assert t.corporation_tax(0) == 0
    # marginal relief joins the two rates without a jump
    assert abs(t.corporation_tax(50_000_01) - t.corporation_tax(50_000_00)) <= 1


def test_vat_cis_threshold_annualise_hand_checked():
    from alfie.rules import uk_tax as t

    assert t.vat_from_gross(12_000, 2000) == 2_000 and t.vat_from_gross(100, 2000) == 16 and t.vat_from_gross(500, 0) == 0
    assert t.vat_due(5_000, 1_200) == 3_800 and t.vat_due(100, 250) == -150
    assert t.cis_deduction(100_000, 2000) == 20_000 and t.cis_deduction(2_530_00, 2000) == 506_00 and t.cis_deduction(999, 3000) == 299
    assert t.vat_threshold(90_000_00) == (False, 0) and t.vat_threshold(90_000_01) == (True, 0) and t.vat_threshold(79_973_94) == (False, 10_026_06)
    assert t.annualise(1_000, 3) == 4_000 and t.annualise(100, 7) == 171 and t.annualise(5_000, 12) == 5_000
    with pytest.raises(ValueError):
        t.annualise(1, 0)


def test_lean_accepts_true_and_rejects_false_for_every_new_kind(env):
    lb = _lean()
    assert {k for k, *_ in NEW_KINDS} <= set(lb.KINDS)
    items = [(k, i, good) for k, i, good, _ in NEW_KINDS] + [(k, i, bad) for k, i, _, bad in NEW_KINDS]
    certs = lb.certify_many(items)
    n = len(NEW_KINDS)
    assert [c.verified for c in certs[:n]] == [True] * n, [(c.kind, c.verified) for c in certs[:n]]
    assert [c.verified for c in certs[n:]] == [False] * n, [(c.kind, c.verified) for c in certs[n:]]


def test_new_kinds_reject_bad_input():
    from alfie.verify import lean_bridge as lb

    with pytest.raises(lb.ClaimError):
        lb.build_claim("annualise", {"amount_p": 1, "months": 0}, {"annual_p": 12})
    with pytest.raises(lb.ClaimError):
        lb.build_claim("class4_nic", {"year": "2031-32", "profit_p": 1}, {"nic_p": 0})
    with pytest.raises(lb.ClaimError):
        lb.build_claim("corporation_tax", {"profit_p": -5}, {"tax_p": 0})


def test_differential_python_and_lean_agree(env):
    _lean()
    from alfie.verify import differential

    d = differential.run_differential(n=120, seed=11)
    assert not d["mismatches"] and d["agreed"] == d["checked"] == 120, d
    kinds = {c[0] for c in differential._cases(120, 11)}
    assert {k for k, *_ in NEW_KINDS} <= kinds


def test_theorems_have_no_escape_hatches():
    text = (ROOT / "lean" / "Alfie" / "Theorems.lean").read_text()
    for name in ("class4Nic_le", "class4Nic_zero", "corporationTax_le_main", "vatFromGross_le", "vatDue_nonneg", "cisDeduction_le",
                 "vatThreshold_over", "annualise_full_year"):
        assert f"theorem {name}" in text
    import re

    code = re.sub(r"/-.*?-/", "", text, flags=re.S)   # the comments say there is none; check the proofs themselves
    code = re.sub(r"--[^\n]*", "", code)
    assert not re.search(r"\b(sorry|admit|native_decide)\b", code)


# ----------------------------------------------------------------------------- scenario and ledger


def test_scenario_reads_who_each_client_is(env):
    from alfie.tax import scenario

    got = {c: scenario.from_client(c) for c in CLIENTS}
    assert {c: s.entity for c, s in got.items()} == {"carter": "individual_landlord", "hughes": "sole_trader", "jordan-lee": "sole_trader",
                                                      "larkhall": "limited_company", "marram-moth": "limited_company"}
    assert {c: s.vat_registered for c, s in got.items()} == {"carter": False, "hughes": True, "jordan-lee": False, "larkhall": True, "marram-moth": True}
    assert got["hughes"].cis_subcontractor_rate_bp == 2000 and all(got[c].cis_subcontractor_rate_bp is None for c in CLIENTS if c != "hughes")
    assert got["hughes"].cis_suffered_p == 1_346_00 and len(got["hughes"].cis_statements) == 3   # 270 + 570 + 506 on the three statements
    assert got["hughes"].prev_liability_p == 12_376_60 and got["hughes"].prev_at_source_p == 8_800_00
    assert got["jordan-lee"].prev_liability_p == 18_025_60 and got["jordan-lee"].mixed_account
    assert got["larkhall"].year_end == "31 March" and got["marram-moth"].year_end == "31 January"
    assert got["hughes"].vat_next == {"start": "2026-09-01", "end": "2026-11-30", "due": "2027-01-07"}
    assert got["carter"].other_income_p == 36_000_00 and got["carter"].prev_liability_p == 16_938_74
    for c in ("larkhall", "marram-moth"):
        assert got[c].prev_liability_p is None and any("accounting" in u for u in got[c].unknowns)
    with pytest.raises(LookupError):
        scenario.from_client("nobody")


def test_ledger_places_every_line_once_and_never_guesses(env):
    from alfie.tax import ledger

    for client, person, mixed in (("larkhall", "Maya Fernandes", False), ("hughes", "Sam Hughes", False), ("marram-moth", "Ellie Marsh", False),
                                  ("jordan-lee", "Jordan Lee", True)):
        led = ledger.categorise(client, person=person, mixed=mixed)
        lines = led["all_lines"]
        assert len(lines) == led["lines"] == len(ledger.rows_for(client)) > 100
        assert {l["bucket"] for l in lines} <= {"income", "cost", "excluded", "unclassified"}
        assert all(l["rule"] and l["evidence"]["file"].startswith("clients/") for l in lines)
        assert led["income_p"] == sum(l["amount_p"] for l in lines if l["bucket"] == "income")
        assert led["costs_p"] == -sum(l["amount_p"] for l in lines if l["bucket"] == "cost")
        assert led["profit_p"] == led["income_p"] - led["costs_p"]
        for l in lines:   # tax, drawings and loan repayments are never a business cost
            if "HMRC" in (l["text"] + l["counterparty"]).upper() or "DRAWINGS" in l["text"].upper():
                assert l["bucket"] == "excluded", l
    lark = ledger.categorise("larkhall", person="Maya Fernandes")
    assert any("card settlement" in l["rule"] for l in lark["unclassified"])   # not itemised: reported, not in profit
    jordan = ledger.categorise("jordan-lee", person="Jordan Lee", mixed=True)
    assert jordan["income_p"] == 28_150_00 and not any(l["bucket"] == "income" and l["amount_p"] < 0 for l in jordan["all_lines"])


# ----------------------------------------------------------------------------- catalogue and planner


def test_catalogue_lists_every_rule_with_a_source():
    from alfie.tax import catalogue

    cat = catalogue.catalogue()
    assert [r["id"] for r in cat] == ["landlord_income_tax", "sole_trader_income_tax", "company_corporation_tax", "vat_quarter",
                                      "vat_registration_watch", "set_aside"]
    assert all(r["title"] and r["applies_to"] and r["inputs"] and r["source_url"].startswith("https://www.gov.uk/") for r in cat)


@pytest.mark.parametrize("client", CLIENTS)
def test_planner_gives_a_fully_proved_plan_for_every_client(env, client):
    _lean()
    from alfie.tax import planner

    p = planner.plan(client)
    assert p["client"] == client and p["rules_applied"] and p["answer"] and p["cannot_tell"]
    assert p["proofs"]["all_verified"] and p["proofs"]["total"] == p["proofs"]["verified"] >= 5
    assert len(p["certificate_ids"]) == p["proofs"]["total"]
    assert p["set_aside"]["total_p"] > 0 and p["set_aside"]["per_month_p"] * p["set_aside"]["months"] >= p["set_aside"]["total_p"]
    assert p["set_aside"]["total_p"] == sum(i["amount_p"] for i in p["set_aside"]["items"])
    assert p["answer"].startswith(p["person"].split()[0]) and "£" in p["answer"]
    rules = {r["id"] for r in p["rules_applied"]}
    expect = {"carter": {"landlord_income_tax"}, "hughes": {"sole_trader_income_tax", "vat_quarter"},
              "jordan-lee": {"sole_trader_income_tax", "vat_registration_watch"},
              "larkhall": {"company_corporation_tax", "vat_quarter"}, "marram-moth": {"company_corporation_tax", "vat_quarter"}}[client]
    assert rules == expect


def test_helen_through_the_planner_is_unchanged(env):
    _lean()
    from alfie.engine import carter_engine as ce
    from alfie.tax import planner

    p = planner.plan("carter")
    old = ce.advise_set_aside(certify=False)
    due = {(d["date"], d["label"]): d["amount_p"] for d in p["due"]}
    assert p["set_aside"]["total_p"] == 697_911 == old["jan_2027_total_p"]
    assert p["set_aside"]["by"] == "2027-01-31" and p["set_aside"]["months"] == old["months"] and p["set_aside"]["per_month_p"] == old["per_month_p"]
    assert due[("2027-07-31", "Second payment on account for 2026-27")] == 612_637 == old["jul_2027_poa_p"]
    assert p["headline"]["amount_p"] == 1_265_875 == old["projection"]["tax"]["extra_tax_p"]
    assert due[("2028-01-31", "Estimated balancing payment for 2026-27")] == old["projection"]["balancing_jan_2028_p"]
    assert "£6,979.11" in p["answer"] and "31 January 2027" in p["answer"] and "£12,658.75" in p["answer"]
    assert p["proofs"]["all_verified"]


def test_sole_trader_and_company_figures_follow_the_rules(env):
    from alfie.rules import uk_tax as t
    from alfie.tax import planner

    h = planner.plan("hughes", certify=False)
    f = next(r for r in h["rules_applied"] if r["id"] == "sole_trader_income_tax")["figures"]
    annual = t.annualise(f["profit_this_period_p"], 3)
    assert f["annual_profit_at_this_rate_p"] == annual and f["class4_nic_p"] == t.class4_nic("2026-27", annual)
    assert f["income_tax_p"] == t.income_tax("2026-27", annual) and f["left_after_cis_p"] == f["tax_and_ni_this_year_p"] - 1_346_00
    assert f["payment_on_account_each_p"] == 1_788_30            # as last year's computation says
    assert {d["amount_p"] for d in h["due"] if d["date"] == "2027-01-31"} == {536_60, 1_788_30}
    m = planner.plan("marram-moth", certify=False)
    g = next(r for r in m["rules_applied"] if r["id"] == "company_corporation_tax")["figures"]
    assert g["corporation_tax_p"] == t.corporation_tax(t.annualise(g["profit_this_period_p"], 3))
    assert any(d["date"] == "2027-11-01" for d in m["due"])     # nine months and a day after 31 January 2027
    assert any("estimate" in s.lower() for s in [m["answer"]])
    j = planner.plan("jordan-lee", certify=False)
    w = next(r for r in j["rules_applied"] if r["id"] == "vat_registration_watch")["figures"]
    assert w["turnover_last_year_p"] == 79_973_94 and w["headroom_last_year_p"] == 10_026_06 and w["over_threshold_at_this_rate"] is True


# ----------------------------------------------------------------------------- what-ifs


def test_whatif_parse():
    from alfie.tax import whatif

    assert whatif.parse("what if my salary goes up to £45,000") == {"other_income_p": 45_000_00}
    assert whatif.parse("What if my salary goes up to £45k?") == {"other_income_p": 45_000_00}
    assert whatif.parse("if rent rises 5%") == {"income_delta_bp": 500}
    assert whatif.parse("what if profit is 10% lower") == {"profit_delta_bp": -1000}
    assert whatif.parse("if I earn £10k more") == {"other_income_delta_p": 10_000_00}
    assert whatif.parse("if turnover doubles") == {"income_delta_bp": 10000}
    assert whatif.parse("what if sales fall by 20%") == {"income_delta_bp": -2000}
    assert whatif.parse("what if costs go up 15%") == {"expenses_delta_bp": 1500}
    assert whatif.parse("how much should I put aside for tax") is None
    assert whatif.parse("") is None


def test_salary_rise_raises_helens_tax_and_the_difference_is_proved(env):
    _lean()
    from alfie.rules import uk_tax as t
    from alfie.tax import whatif

    r = whatif.compare("carter", whatif.parse("what if my salary goes up to £45,000"))
    assert r["tax_now_p"] == 1_265_875
    assert r["tax_what_if_p"] == t.property_tax("2026-27", 45_000_00, 5_067_410, 2_378_446).extra_tax_p > r["tax_now_p"]
    assert r["difference_p"] == r["tax_what_if_p"] - r["tax_now_p"] > 0
    assert r["proofs"]["all_verified"] and r["proofs"]["difference"]["all_verified"]
    assert r["now"]["set_aside"]["total_p"] == r["what_if"]["set_aside"]["total_p"] == 697_911   # January is fixed by last year
    assert "more" in r["answer"] and "£12,658.75" in r["answer"]


def test_whatif_moves_a_sole_trader_and_a_company(env):
    from alfie.tax import planner

    for client, overrides in (("jordan-lee", {"profit_delta_bp": -1000}), ("marram-moth", {"income_delta_bp": -1000})):
        now, then = planner.plan(client, certify=False), planner.plan(client, overrides, certify=False)
        assert then["headline"]["amount_p"] < now["headline"]["amount_p"] and then["what_if"]


# ----------------------------------------------------------------------------- API and the conversation


@pytest.fixture()
def api(env, monkeypatch):
    monkeypatch.setenv("SCANNER_DISABLED", "1")
    monkeypatch.setenv("MONITOR_DISABLED", "1")
    for k in ("TELEGRAM_BOT_TOKEN", "TWILIO_ACCOUNT_SID", "ELEVENLABS_API_KEY", "LINQ_API_KEY", "DEVIN_API_KEY"):
        monkeypatch.setenv(k, "")
    from alfie import config

    config.reload_settings()
    import alfie.app as appmod

    appmod = importlib.reload(appmod)
    from fastapi.testclient import TestClient

    with TestClient(appmod.app) as c:
        yield c


def test_tax_api_routes(api):
    _lean()
    assert api.get("/api/agent/tax/rules").status_code in (401, 403)      # token-protected like the rest of the agent API
    api.headers.update({"Authorization": "Bearer test-token"})
    rules = api.get("/api/agent/tax/rules").json()["rules"]
    assert {"sole_trader_income_tax", "company_corporation_tax", "vat_quarter", "set_aside"} <= {r["id"] for r in rules}
    p = api.post("/api/agent/tax/plan", json={"client": "hughes"}).json()
    assert p["entity"] == "sole_trader" and p["proofs"]["all_verified"] and p["set_aside"]["total_p"] > 0
    p2 = api.post("/api/agent/tax/plan", json={"client": "hughes", "overrides": {"profit_delta_bp": 2000}}).json()
    assert p2["headline"]["amount_p"] > p["headline"]["amount_p"]
    w = api.post("/api/agent/tax/whatif", json={"client": "carter", "text": "what if my salary goes up to £45,000"}).json()
    assert w["difference_p"] > 0 and w["proofs"]["all_verified"] and w["overrides"] == {"other_income_p": 45_000_00}
    assert api.post("/api/agent/tax/whatif", json={"client": "carter", "text": "hello"}).status_code == 422
    assert api.post("/api/agent/tax/plan", json={"client": "nobody"}).status_code == 404


def test_advise_for_another_client_answers_from_the_plan(env, monkeypatch):
    _lean()
    monkeypatch.setenv("ALFIE_SYNC_BACKGROUND", "1")
    from alfie.agent import onboarding, orchestrator
    from alfie.core import store
    from alfie.core.models import InboundMessage

    orchestrator.clear_cache()
    onboarding.ensure_columns()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K&K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, preferred_channel, created) VALUES ('s','o','Sam Hughes','client','hughes','web',1)")
    user = store.one("SELECT * FROM users WHERE id='s'")
    reply = asyncio.run(orchestrator._advise(user, InboundMessage("web", "s", "how much should I put aside for tax?")))
    assert "Sam, put aside £3,810.50 by 31 January 2027" in reply
    assert "What I assumed:" in reply and "What I can't tell:" in reply and "calculations proved by the Lean kernel" in reply
    files = store.query("SELECT name FROM files WHERE client='hughes'") if hasattr(store, "query") else []
    assert not files or any(f["name"].endswith(".xlsx") for f in files)


def test_what_if_in_chat_and_tax_answers_for_every_client(tmp_path, monkeypatch):
    """In the conversation: a what-if re-runs the plan with one fact changed, and every client gets a tax answer."""
    import asyncio
    from pathlib import Path

    from alfie.verify import lean_bridge

    if not lean_bridge.lean_available():
        pytest.skip("lean not installed")
    root = Path(__file__).resolve().parent.parent
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PACK_DIR", str(root / "data" / "pack"))
    monkeypatch.setenv("DRY_RUN", "1")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://alfie.example")
    monkeypatch.setenv("ADVICE_REVIEW", "0")
    monkeypatch.setenv("APPROVALS", "minimal")
    from alfie import config

    config.reload_settings()
    import alfie.agent.demo  # noqa: F401
    import alfie.agent.intake  # noqa: F401
    import alfie.storage.files  # noqa: F401
    from alfie.agent import onboarding, orchestrator
    from alfie.core import dispatch, store
    from alfie.core.models import InboundMessage

    orchestrator.clear_cache()
    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT INTO orgs (id, name, created) VALUES ('o','K&K',0)")
        conn.execute("INSERT INTO users (id, org_id, name, role, client, preferred_channel, created) VALUES ('h','o','Helen Carter','client','carter','web',1)")
    ask = lambda t: asyncio.run(dispatch.handle_inbound(InboundMessage("web", "h", t)))  # noqa: E731
    reply = ask("What if my salary goes up to £45,000?")
    assert "£12,658.75" in reply and "£14,458.75" in reply and "£1,800.00 more" in reply and "figures proved" in reply
    assert store.one("SELECT count(*) AS n FROM tasks WHERE kind='devin'")["n"] == 0
    for client, first in (("hughes", "Sam"), ("jordan-lee", "Jordan"), ("larkhall", "Maya"), ("marram-moth", "Ellie")):
        onboarding.set_client(dispatch.get_user("h"), client)
        orchestrator.clear_cache()
        tax = ask("How much should I put aside for tax?")
        assert first in tax and "put aside" in tax.lower() and "wired for one client" not in tax, (client, tax[:200])
    orchestrator.clear_cache()
