"""Differential test: the Python mirror and the Lean rules must agree exactly.

Random inputs (plus every band edge, ±1p) go through the Python functions; the
results become Lean claims checked in ONE generated file and ONE Lean run. Any
disagreement means the two implementations drifted and is reported as a mismatch.
"""
from __future__ import annotations

import random
import time
import uuid

from proven import config
from proven.rules import uk_tax
from proven.verify import lean_bridge as lb

EDGES = sorted({
    0, 1, 99, 1_000_00 - 1, 1_000_00, 12_570_00 - 1, 12_570_00, 12_570_00 + 1,
    50_270_00 - 1, 50_270_00, 50_270_00 + 1, 100_000_00 - 1, 100_000_00, 100_000_00 + 1,
    125_140_00 - 1, 125_140_00, 125_140_00 + 1,
})


def _amount(rng: random.Random) -> int:
    r = rng.random()
    if r < 0.35:
        return rng.choice(EDGES)
    if r < 0.5:
        return max(0, rng.choice(EDGES) + rng.randint(-5000, 5000))
    return rng.randint(0, 300_000_00)


def _cases(n: int, seed: int) -> list[tuple[str, dict, dict]]:
    rng = random.Random(seed)
    years = sorted(uk_tax.TAX_YEARS)
    out: list[tuple[str, dict, dict]] = []
    for i in range(n):
        k = i % 8
        if k in (0, 1):
            year = rng.choice(years)
            e, p, f = _amount(rng), _amount(rng), _amount(rng) // rng.choice([1, 2, 5])
            r = uk_tax.property_tax(year, e, p, f)
            out.append(("property_tax",
                        {"year": year, "employment_income_p": e, "property_profit_p": p, "finance_costs_p": f},
                        {"extra_tax_p": r.extra_tax_p, "finance_credit_p": r.finance_credit_p,
                         "tax_employment_only_p": r.tax_employment_only_p,
                         "tax_total_before_credit_p": r.tax_total_before_credit_p,
                         "personal_allowance_p": r.personal_allowance_p,
                         "bands": [list(b) for b in r.bands]}))
        elif k == 2:
            year = rng.choice(years)
            x = _amount(rng)
            out.append(("income_tax", {"year": year, "total_income_p": x}, {"tax_p": uk_tax.income_tax(year, x)}))
        elif k == 3:
            liab = _amount(rng)
            src = rng.randint(0, liab) if rng.random() < 0.8 else _amount(rng)
            req, each = uk_tax.payments_on_account(liab, src)
            out.append(("payments_on_account", {"prev_liability_p": liab, "prev_at_source_p": src},
                        {"required": req, "each_p": each}))
        elif k == 5:
            # calendar: Lean's day-number arithmetic vs Python's datetime
            from datetime import date, timedelta
            d = date(rng.randint(1900, 2100), rng.randint(1, 12), rng.randint(1, 28))
            n_days = rng.choice([0, 1, 14, 28, 29, 30, 31, 59, 60, 365, 366]) if rng.random() < 0.5 else rng.randint(0, 2000)
            out.append(("deadline", {"received": d.isoformat(), "days": n_days},
                        {"deadline": (d + timedelta(days=n_days)).isoformat()}))
        elif k == 6:
            t, parts = _amount(rng), rng.randint(1, 12)
            out.append(("split", {"total_p": t, "parts": parts}, {"each_p": uk_tax.split_each(t, parts)}))
        elif k == 7:
            m, w = rng.randint(0, 10_000_00), rng.randint(0, 8)
            out.append(("weeks_rent", {"monthly_rent_p": m, "weeks": w}, {"amount_p": uk_tax.weeks_rent(m, w)}))
        else:
            rent = rng.randint(0, 5_000_00)
            fee, vat, tot = uk_tax.letting_fee(rent)
            out.append(("letting_fee", {"rent_p": rent, "rate_bp": 1200, "vat_bp": 2000},
                        {"fee_p": fee, "vat_p": vat, "total_p": tot}))
    return out


def run_differential(n: int = 200, seed: int | None = None) -> dict:
    seed = int(time.time()) if seed is None else seed
    cases = _cases(n, seed)
    items: list[lb._Item] = []
    by_name: dict[str, tuple[str, dict, dict]] = {}
    for kind, inputs, outputs in cases:
        name = "diff_" + uuid.uuid4().hex[:10]
        claim, years, _ = lb.build_claim(kind, inputs, outputs)
        items.append(lb._Item(name=name, claim=claim, years=years))
        by_name[name] = (kind, inputs, outputs)
    path = config.settings.certs_dir / "differential" / f"seed-{seed}-n{n}.lean"
    t0 = time.monotonic()
    results, ms, _ = lb._check_file(items, path)
    mismatches = [
        {"kind": by_name[name][0], "inputs": by_name[name][1], "python": by_name[name][2], "lean_log": log[:500]}
        for name, (ok, _, log) in results.items() if not ok
    ]
    return {
        "seed": seed,
        "n": n,
        "checked": len(items),
        "agreed": len(items) - len(mismatches),
        "mismatches": mismatches,
        "lean_available": lb.lean_available(),
        "lean_ms": ms,
        "duration_ms": int((time.monotonic() - t0) * 1000),
        "file": str(path),
        "rules_version": uk_tax.RULES_VERSION,
    }
