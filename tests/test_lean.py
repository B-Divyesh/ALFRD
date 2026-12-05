"""The Lean bridge: true claims verify, false ones don't, nothing can be faked."""
from __future__ import annotations

import dataclasses

import pytest

from proven import config
from proven.core import store
from proven.rules import uk_tax
from proven.verify import differential, lean_bridge as lb

pytestmark = pytest.mark.skipif(not lb.lean_available(), reason="Lean toolchain not installed")

PT_IN = {"year": "2026-27", "employment_income_p": 36_000_00, "property_profit_p": 20_000_00,
         "finance_costs_p": 15_000_00}
PT_OUT = {"extra_tax_p": 2_146_00, "finance_credit_p": 3_000_00, "tax_employment_only_p": 4_686_00,
          "tax_total_before_credit_p": 9_832_00, "personal_allowance_p": 12_570_00}


@pytest.fixture(autouse=True)
def tmp_data(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MONITOR_DISABLED", "1")
    monkeypatch.setenv("API_TOKEN", "test-token")
    config.reload_settings()
    store.init_db()
    yield
    config.reload_settings()


def test_true_claim_verified():
    c = lb.certify("property_tax", PT_IN, PT_OUT)
    assert c.verified, c.log
    assert set(c.axioms) <= lb.ALLOWED_AXIOMS
    assert sorted(c.checked_keys) == sorted(PT_OUT)
    assert c.rules_version == uk_tax.RULES_VERSION
    stored = lb.get_certificate(c.id)
    assert stored and stored["verified"] and stored["outputs"] == PT_OUT
    assert f"theorem {c.id}" in lb.lean_source(stored)


def test_false_claim_rejected_with_lean_error():
    c = lb.certify("property_tax", PT_IN, {**PT_OUT, "extra_tax_p": 2_146_01})
    assert not c.verified
    assert "false" in c.log or "sorryAx" in c.log


def test_every_coordinator_kind_in_one_batch():
    items = [
        ("property_tax", PT_IN, PT_OUT),
        ("income_tax", {"year": "2026-27", "total_income_p": 200_000_00}, {"tax_p": 76_203_00}),
        ("payments_on_account", {"prev_liability_p": 1_693_874, "prev_at_source_p": 468_600},
         {"required": True, "each_p": 612_637}),
        ("letting_fee", {"rent_p": 2_150_00, "rate_bp": 1200, "vat_bp": 2000},
         {"fee_p": 258_00, "vat_p": 51_60, "total_p": 309_60}),
        ("sum", {"label": "payout", "items_p": [1_920_00, -45_00, -36_40]}, {"total_p": 1_838_60}),
        ("difference", {"a_p": 1_800_00, "b_p": 2_480_77}, {"diff_p": -680_77}),
        ("deadline", {"received": "2026-10-03", "days": 30}, {"deadline": "2026-11-02"}),
        ("deadline", {"received": "2028-02-15", "days": 30}, {"deadline": "2028-03-16"}),  # leap year
        ("penalty_range", {"deposit_p": 2_480_77}, {"min_p": 2_480_77, "max_p": 7_442_31}),
        ("split", {"total_p": 1_225_274, "parts": 2}, {"each_p": 612_637}),
        ("weeks_rent", {"monthly_rent_p": 2_150_00, "weeks": 5}, {"amount_p": 2_480_77}),
    ]
    certs = lb.certify_many(items)
    assert [c.verified for c in certs] == [True] * len(items), [c.log for c in certs if not c.verified]
    assert len({c.lean_file for c in certs}) == 1  # one file, one Lean run
    assert len(lb.list_certificates()) == len(items)


def test_rejected_claims_never_reach_lean():
    bad = lb.certify_many([
        ("bogus", {}, {}),
        ("property_tax", PT_IN, {"unrelated": 1}),  # nothing checkable
        ("property_tax", {**PT_IN, "employment_income_p": "1 := by sorry"}, PT_OUT),  # injection attempt
        ("property_tax", {**PT_IN, "year": "2026-27 ∨ True"}, PT_OUT),
        ("split", {"total_p": 5, "parts": 0}, {"each_p": 5}),
        ("deadline", {"received": "not-a-date"}, {"deadline": "2026-01-01"}),
    ])
    assert not any(c.verified for c in bad)
    assert all(c.log.startswith("claim rejected") for c in bad)


def test_forbidden_tactics_refused(tmp_path):
    res, _, msg = lb._check_file([lb._Item(name="x", claim="1 = 1 ∨ sorry", years=set())], tmp_path / "x.lean")
    assert res["x"][0] is False and "forbidden" in msg


def test_table_mismatch_fails_certificate(monkeypatch):
    tampered = dataclasses.replace(uk_tax.TAX_YEARS["2026-27"], personal_allowance_p=12_571_00)
    monkeypatch.setitem(uk_tax.TAX_YEARS, "2026-27", tampered)
    c = lb.certify("income_tax", {"year": "2026-27", "total_income_p": 0}, {"tax_p": 0})
    assert not c.verified and "does not match" in c.log


def test_reverify_all():
    lb.certify("letting_fee", {"rent_p": 2_050_00, "rate_bp": 1200, "vat_bp": 2000}, {"total_p": 295_20})
    lb.certify("penalty_range", {"deposit_p": 100}, {"max_p": 300})
    s = lb.reverify_all()
    assert s["total"] == 2 and s["ok"] == 2 and not s["failed"]
    assert lb.stats()["reverify_failed"] == 0


def test_differential_python_matches_lean():
    r = differential.run_differential(160, seed=11)
    assert r["checked"] == 160 and r["mismatches"] == [], r["mismatches"][:3]


def test_api_routes():
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from proven.api import monitor_routes, verify_routes

    app = FastAPI()
    app.include_router(verify_routes.router)
    app.include_router(monitor_routes.router)
    client = TestClient(app)
    assert client.get("/api/certificates").status_code == 401
    h = {"Authorization": "Bearer test-token"}
    r = client.post("/api/verify", json={"kind": "property_tax", "inputs": PT_IN, "outputs": PT_OUT}, headers=h)
    assert r.status_code == 200 and r.json()["verified"] is True
    cid = r.json()["id"]
    detail = client.get(f"/api/certificates/{cid}", headers=h).json()
    assert detail["verified"] and f"theorem {cid}" in detail["lean_source"]
    assert client.get("/api/certificates/nope", headers=h).status_code == 404
    lst = client.get("/api/certificates", headers=h).json()
    assert lst["stats"]["total"] == 1
    thms = client.get("/api/verify/theorems", headers=h).json()["theorems"]
    assert any(t["name"] == "Proven.incomeTax_mono" for t in thms)
    rules = client.get("/api/verify/rules", headers=h).json()
    assert rules["rules_version"] == uk_tax.RULES_VERSION and "2027-28" in rules["tax_years"]
    d = client.post("/api/verify/differential", json={"n": 40, "seed": 2}, headers=h).json()
    assert d["agreed"] == 40
