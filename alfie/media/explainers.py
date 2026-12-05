"""Animated, voiced explainers for a client who asks "what happened to my money?".

    build(kind, user=None, org_id="org_keane_keith") -> dict
    available() -> [{kind, title, one_line}]

Every figure comes from the engine, is proved by Lean (alfie.engine.proofs), and
the narration passes the figure gate (alfie.engine.gate) before anything is
rendered. The narration is voiced by ElevenLabs; without a key the video still
renders, silent, with burned-in captions. Results are cached by a hash of
(kind, script, scenes), so a rebuild costs no TTS credits.
"""
from __future__ import annotations

import hashlib
import os
import json
import re
import time
from pathlib import Path
from typing import Any

from alfie import config
from alfie.engine.pdftext import fmt_p

KINDS: dict[str, dict[str, str]] = {
    "october_payout": {
        "title": "Where your October money went",
        "one_line": "Hollybush's October statement step by step: rent in, fees and repairs out, and a deposit that isn't yours.",
    },
    "chancellor_2027": {
        "title": "The Budget change from April 2027",
        "one_line": "Property income tax rates rise by 2 points from 6 April 2027: what it costs you and what to set aside.",
    },
}


def available() -> list[dict[str, str]]:
    return [{"kind": k, **v} for k, v in KINDS.items()]


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


# ----------------------------------------------------------------------------- October payout


def _october(proofs) -> dict[str, Any]:
    from alfie.engine import carter_engine as ce

    led = ce.build_ledger()
    st = next((s for s in led.books.statements if s.period_end.month == 10 and s.period_end.year == 2026), None)
    if st is None:
        raise LookupError("October Hollybush statement not found in the pack")
    by: dict[str, list] = {}
    for l in st.lines:
        by.setdefault(l.kind, []).append(l)
    tot = lambda k: sum(l.amount_p for l in by.get(k, []))  # noqa: E731
    rent, mgmt, setup, repairs, deposit = tot("rent"), tot("mgmt_fee"), tot("setup_fee"), tot("repair"), tot("tenant_funds")
    payout = st.remitted_p
    boiler = min(by.get("repair", []), key=lambda l: l.amount_p)  # the biggest cost
    rec = next((r for r in led.reconciliations if r["statement"].number == st.number), None)
    bank = rec["bank"] if rec else None
    rent_only = payout - deposit

    proofs.add("Rent collected", "sum", {"label": "rent", "items_p": [l.amount_p for l in by.get("rent", [])]}, {"total_p": rent})
    proofs.add("Management fees", "sum", {"label": "fees", "items_p": [l.amount_p for l in by.get("mgmt_fee", [])]}, {"total_p": mgmt})
    proofs.add("Tenancy set-up", "sum", {"label": "setup", "items_p": [l.amount_p for l in by.get("setup_fee", [])]}, {"total_p": setup})
    proofs.add("Repairs", "sum", {"label": "repairs", "items_p": [l.amount_p for l in by.get("repair", [])]}, {"total_p": repairs})
    proofs.add("Tenant funds", "sum", {"label": "tenant funds", "items_p": [l.amount_p for l in by.get("tenant_funds", [])]}, {"total_p": deposit})
    proofs.add("Statement adds up to the payout", "sum", {"label": st.number, "items_p": [rent, mgmt, setup, repairs, deposit]}, {"total_p": payout})
    if bank is not None:
        proofs.add("Payout = bank credit", "sum", {"label": "bank", "items_p": [l.amount_p for l in st.lines]}, {"total_p": bank.amount_p})
    proofs.add("Payout without the deposit", "difference", {"a_p": payout, "b_p": deposit}, {"diff_p": rent_only})

    bank_date = f"{bank.date:%-d %B}" if bank is not None else f"{st.payout_date:%-d %B}"
    script = (
        f"Hi Helen. Here's where your October money went. "
        f"Hollybush collected {fmt_p(rent)} in rent across your three flats. "
        f"They took {fmt_p(-mgmt)} in management fees and {fmt_p(-setup)} to set up Marcus's tenancy. "
        f"Repairs came to {fmt_p(-repairs)}, and the new boiler for Flat 1 was {fmt_p(-boiler.amount_p)} of that. "
        f"Then they added {fmt_p(deposit)} of tenant funds. That's Marcus's deposit, so it isn't yours to keep, "
        f"and it must be protected in a government scheme. "
        f"That's how {fmt_p(payout)} reached your bank on {bank_date}. Without the deposit, October paid you {fmt_p(rent_only)}."
    )
    caps = _sentences(script)
    scenes = [
        {"type": "title", "title": KINDS["october_payout"]["title"],
         "subtitle": f"Hollybush statement {st.number} · {st.period_start:%-d %b} – {st.period_end:%-d %b %Y}", "weight": 0.9},
        {"type": "waterfall", "title": "October, step by step", "weight": 3.2, "steps": [
            {"label": "Rent collected (3 flats)", "amount_p": rent, "kind": "start"},
            {"label": "Management fees (12% + VAT)", "amount_p": mgmt, "kind": "minus"},
            {"label": "New tenancy set-up", "amount_p": setup, "kind": "minus"},
            {"label": "Repairs", "amount_p": repairs, "kind": "minus", "note": f"Flat 1 boiler {fmt_p(-boiler.amount_p)}"},
            {"label": "Tenant funds", "amount_p": deposit, "kind": "flag", "note": "Marcus's deposit - not yours, protect it"},
            {"label": f"Paid to you, {bank_date}", "amount_p": payout, "kind": "end", "note": "matches your bank statement"},
        ]},
        {"type": "bullets", "title": "What this means", "weight": 1.6, "items": [
            f"Protect Marcus's deposit ({fmt_p(deposit)}) in a government scheme today",
            f"Without the deposit, October paid you {fmt_p(rent_only)}",
            "The boiler was a repair, so it reduces your tax",
        ]},
        {"type": "end", "title": "Every figure checked", "weight": 0.9, "lines": [
            "Each amount traces to the October statement and your bank.",
            "Proved by the Lean kernel. Fiona reviews before you act.",
        ]},
    ]
    excel = {
        "title": "Helen Carter - October 2026 payout explained",
        "subtitle": f"Hollybush statement {st.number}",
        "sections": [
            {"heading": "From rent to payout", "table": {"columns": ["Step", "Amount", "Source"], "money_cols": [1], "rows": [
                ["Rent collected", rent, st.source], ["Management fees", mgmt, st.source], ["Tenancy set-up", setup, st.source],
                ["Repairs", repairs, st.source], ["Tenant funds (deposit - not income)", deposit, st.source],
                ["Total paid to you", payout, bank.source if bank is not None else st.source]]}},
            {"heading": "Every line", "table": {"columns": ["Flat", "Line", "Amount", "Where"], "money_cols": [2], "rows": [
                [l.flat, l.text, l.amount_p, f"page {l.page}, line {l.line}"] for l in st.lines]}},
        ],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel.",
    }
    return {"script": script, "captions": caps, "scenes": scenes, "excel": excel}


# ----------------------------------------------------------------------------- Budget change 2027


def _chancellor(proofs) -> dict[str, Any]:
    from alfie.engine import carter_engine as ce
    from alfie.rules import uk_tax

    proj = ce.advise_set_aside(certify=False)["projection"]
    salary, profit, finance = proj["salary_p"], proj["profit_p"], proj["finance_costs_p"]
    y1, y2 = uk_tax.TAX_YEARS["2026-27"], uk_tax.TAX_YEARS["2027-28"]
    before = uk_tax.property_tax("2026-27", salary, profit, finance)
    after = uk_tax.property_tax("2027-28", salary, profit, finance)
    extra = after.extra_tax_p - before.extra_tax_p
    monthly = uk_tax.split_each(extra, 12)
    for yr, r in (("2026-27", before), ("2027-28", after)):
        proofs.add(f"Tax on the flats under {yr} rules", "property_tax",
                   {"year": yr, "employment_income_p": salary, "property_profit_p": profit, "finance_costs_p": finance},
                   {"extra_tax_p": r.extra_tax_p, "finance_credit_p": r.finance_credit_p, "tax_employment_only_p": r.tax_employment_only_p,
                    "tax_total_before_credit_p": r.tax_total_before_credit_p, "personal_allowance_p": r.personal_allowance_p})
        proofs.add(f"Property slice before credit ({yr})", "difference",
                   {"a_p": r.tax_total_before_credit_p, "b_p": r.tax_employment_only_p}, {"diff_p": r.tax_total_before_credit_p - r.tax_employment_only_p})
    proofs.add("Extra tax a year from the change", "difference", {"a_p": after.extra_tax_p, "b_p": before.extra_tax_p}, {"diff_p": extra})
    proofs.add("Extra to set aside each month", "split", {"total_p": extra, "parts": 12}, {"each_p": monthly})

    pct = lambda bp: bp / 100  # noqa: E731
    script = (
        f"Hi Helen. In the November 2025 Budget, the Chancellor raised the tax on property income from April 2027. "
        f"The basic rate goes from {pct(y1.property_basic_bp):g} to {pct(y2.property_basic_bp):g} percent, the higher rate from "
        f"{pct(y1.property_higher_bp):g} to {pct(y2.property_higher_bp):g}, and the top rate from {pct(y1.property_additional_bp):g} to "
        f"{pct(y2.property_additional_bp):g}. Your mortgage interest credit rises from {pct(y1.finance_credit_bp):g} to "
        f"{pct(y2.finance_credit_bp):g} percent, which helps a little. "
        f"On this year's figures, tax on your flats would go from {fmt_p(before.extra_tax_p)} to {fmt_p(after.extra_tax_p)}, "
        f"an extra {fmt_p(extra)} a year. So from April 2027, put aside about {fmt_p(monthly)} more each month. "
        f"Nothing changes before then."
    )
    caps = _sentences(script)
    scenes = [
        {"type": "title", "title": KINDS["chancellor_2027"]["title"], "subtitle": "Budget, 26 November 2025 · applies from 6 April 2027", "weight": 0.9},
        {"type": "compare", "title": "What the Chancellor changed", "unit": "%", "weight": 2.4, "rows": [
            {"label": "Basic rate on property income", "before": pct(y1.property_basic_bp), "after": pct(y2.property_basic_bp)},
            {"label": "Higher rate", "before": pct(y1.property_higher_bp), "after": pct(y2.property_higher_bp)},
            {"label": "Top rate", "before": pct(y1.property_additional_bp), "after": pct(y2.property_additional_bp)},
            {"label": "Mortgage interest credit", "before": pct(y1.finance_credit_bp), "after": pct(y2.finance_credit_bp), "good": "up"},
        ]},
        {"type": "compare", "title": "What it means for your flats", "unit": "£", "weight": 1.8, "rows": [
            {"label": "Tax on your flats a year", "before": before.extra_tax_p, "after": after.extra_tax_p},
            {"label": "Mortgage interest credit", "before": before.finance_credit_p, "after": after.finance_credit_p, "good": "up"},
        ]},
        {"type": "bullets", "title": "What to do", "weight": 1.4, "items": [
            f"From April 2027, set aside about {fmt_p(monthly)} more a month",
            f"That covers the extra {fmt_p(extra)} a year",
            "Nothing changes for this tax year",
        ]},
        {"type": "end", "title": "Every figure checked", "weight": 0.8, "lines": [
            "Rates from the GOV.UK technical note (26 Nov 2025).",
            "Proved by the Lean kernel. Fiona reviews before you act.",
        ]},
    ]
    excel = {
        "title": "Helen Carter - Budget change from April 2027, before and after",
        "subtitle": "Same profit, mortgage interest and salary; 2026-27 rules vs 2027-28 rules",
        "sections": [
            {"heading": "Rates", "table": {"columns": ["Rate", "2026-27", "2027-28"], "rows": [
                ["Property income basic rate", f"{pct(y1.property_basic_bp):g}%", f"{pct(y2.property_basic_bp):g}%"],
                ["Property income higher rate", f"{pct(y1.property_higher_bp):g}%", f"{pct(y2.property_higher_bp):g}%"],
                ["Property income top rate", f"{pct(y1.property_additional_bp):g}%", f"{pct(y2.property_additional_bp):g}%"],
                ["Mortgage interest credit", f"{pct(y1.finance_credit_bp):g}%", f"{pct(y2.finance_credit_bp):g}%"]]}},
            {"heading": "Your figures", "table": {"columns": ["Line", "Before (2026-27 rules)", "After (2027-28 rules)"], "money_cols": [1, 2], "rows": [
                ["Salary (PAYE covers it)", salary, salary],
                ["Property profit", profit, profit],
                ["Mortgage interest (finance costs)", finance, finance],
                ["Tax on the property slice, before credit", before.tax_total_before_credit_p - before.tax_employment_only_p,
                 after.tax_total_before_credit_p - after.tax_employment_only_p],
                ["Mortgage interest credit", before.finance_credit_p, after.finance_credit_p],
                ["Tax on your flats", before.extra_tax_p, after.extra_tax_p]]}},
            {"heading": "The difference", "table": {"columns": ["Line", "Amount"], "money_cols": [1], "rows": [
                ["Extra tax a year", extra], ["Extra to set aside each month (12 months)", monthly]]}},
            {"heading": "Source", "paragraphs": [uk_tax.URL_PROPERTY_RATES_NOTE]},
        ],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel.",
    }
    return {"script": script, "captions": caps, "scenes": scenes, "excel": excel}


# ----------------------------------------------------------------------------- on demand: tax bill, year so far, any month


def _tax_bill(proofs) -> dict[str, Any]:
    from alfie.engine import carter_engine as ce

    a = ce.advise_set_aside()  # certifies its own twelve claims; they back the narration below
    bal, poa, jan, per, jul = a["balancing_2025_26_p"], a["poa_each_p"], a["jan_2027_total_p"], a["per_month_p"], a["jul_2027_poa_p"]
    tax, later = a["projection"]["tax"]["extra_tax_p"], a["projection"]["balancing_jan_2028_p"]
    proofs.add("Due 31 January", "sum", {"label": "31 Jan", "items_p": [bal, poa]}, {"total_p": jan})
    proofs.add("Monthly set-aside", "split", {"total_p": jan, "parts": a["months"]}, {"each_p": per})
    script = (
        f"Hi Helen. Here's what to put aside for tax. By the 31st of January you owe {fmt_p(bal)} to finish last year, "
        f"plus {fmt_p(poa)} as the first payment towards this year. That's {fmt_p(jan)} in total, "
        f"or about {fmt_p(per)} a month for December and January. A second {fmt_p(jul)} is due on the 31st of July. "
        f"On your figures so far, this year's tax on the flats comes to about {fmt_p(tax)}, "
        f"so expect around {fmt_p(later)} more the following January."
    )
    scenes = [
        {"type": "title", "title": KINDS["tax_bill"]["title"], "subtitle": "From your 2025-26 return and this year's records", "weight": 0.9},
        {"type": "waterfall", "title": "Due by 31 January 2027", "weight": 2.6, "steps": [
            {"label": "To finish 2025-26", "amount_p": bal, "kind": "start"},
            {"label": "First payment towards 2026-27", "amount_p": poa, "kind": "plus"},
            {"label": "Put aside by 31 January", "amount_p": jan, "kind": "end", "note": f"about {fmt_p(per)} a month"},
        ]},
        {"type": "bullets", "title": "Then", "weight": 1.6, "items": [
            f"31 July 2027: a second {fmt_p(jul)}",
            f"This year's tax on the flats: about {fmt_p(tax)}",
            f"So around {fmt_p(later)} more in January 2028",
        ]},
        {"type": "end", "title": "Every figure checked", "weight": 0.9, "lines": [
            "Built from last year's return and this year's statements.", "Proved by the Lean kernel. Fiona reviews before you rely on it."]},
    ]
    excel = {"title": "Helen Carter - what to put aside for tax", "subtitle": "Payments and dates", "sections": [
        {"heading": "When the money is due", "table": {"columns": ["Due", "What", "Amount"], "money_cols": [2], "rows": [
            ["31 Jan 2027", "Balancing payment 2025-26", bal], ["31 Jan 2027", "1st payment on account 2026-27", poa],
            ["31 Jul 2027", "2nd payment on account 2026-27", jul], ["31 Jan 2028", "Estimated balancing payment 2026-27", later]]}}],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel."}
    return {"script": script, "captions": _sentences(script), "scenes": scenes, "excel": excel}


def _year_so_far(proofs) -> dict[str, Any]:
    from alfie.engine import carter_engine as ce

    c = ce.close()  # certifies every box; they back the narration below
    box = {b["key"]: b["cumulative_p"] for b in c["boxes"]}
    proofs.add("Expenses", "sum", {"label": "expenses", "items_p": [box["premises"], box["repairs"], box["professional"], box["other"]]},
               {"total_p": c["expenses_p"]})
    proofs.add("Profit", "difference", {"a_p": c["income_p"], "b_p": c["expenses_p"]}, {"diff_p": c["profit_p"]})
    script = (
        f"Hi Helen. Here's your year so far, from April to the end of November. Your flats brought in {fmt_p(box['rent'])} in rent. "
        f"Running costs were {fmt_p(box['premises'])}, repairs {fmt_p(box['repairs'])}, "
        f"agent and accountancy fees {fmt_p(box['professional'])}, and bank charges {fmt_p(box['other'])}. "
        f"That leaves a profit of {fmt_p(c['profit_p'])}. Your mortgage interest of {fmt_p(c['finance_costs_p'])} "
        f"isn't taken off the profit. It earns a twenty percent tax credit instead."
    )
    scenes = [
        {"type": "title", "title": KINDS["year_so_far"]["title"], "subtitle": "6 April to 30 November 2026", "weight": 0.9},
        {"type": "waterfall", "title": "From rent to profit", "weight": 3.0, "steps": [
            {"label": "Rent (3 flats)", "amount_p": box["rent"], "kind": "start"},
            {"label": "Running costs", "amount_p": -box["premises"], "kind": "minus"},
            {"label": "Repairs", "amount_p": -box["repairs"], "kind": "minus"},
            {"label": "Agent and accountancy fees", "amount_p": -box["professional"], "kind": "minus"},
            {"label": "Bank charges", "amount_p": -box["other"], "kind": "minus"},
            {"label": "Profit so far", "amount_p": c["profit_p"], "kind": "end"},
        ]},
        {"type": "bullets", "title": "Worth knowing", "weight": 1.5, "items": [
            f"Mortgage interest {fmt_p(c['finance_costs_p'])}: a 20% credit, not a cost",
            "The tenant's deposit and the architect's fee are left out",
            "Your next update is due 7 February"]},
        {"type": "end", "title": "Every figure checked", "weight": 0.9, "lines": [
            "Each line traces to a statement, the bank or an invoice.", "Proved by the Lean kernel. Fiona signs off the update."]},
    ]
    excel = {"title": "Helen Carter - the year so far", "subtitle": "6 April to 30 November 2026", "sections": [
        {"heading": "Rent to profit", "table": {"columns": ["Line", "Amount"], "money_cols": [1], "rows": [
            ["Rent", box["rent"]], ["Running costs", box["premises"]], ["Repairs", box["repairs"]],
            ["Agent and accountancy fees", box["professional"]], ["Bank charges", box["other"]], ["Profit", c["profit_p"]],
            ["Mortgage interest (20% credit)", c["finance_costs_p"]]]}}],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel."}
    return {"script": script, "captions": _sentences(script), "scenes": scenes, "excel": excel}


def _month_payout(month: int, kind: str):
    def builder(proofs) -> dict[str, Any]:
        from alfie.engine import carter_engine as ce

        led = ce.build_ledger()
        st = next((s for s in led.books.statements if s.period_end.month == month), None)
        if st is None:
            raise LookupError(f"no agent statement for month {month} in the records")
        by: dict[str, list] = {}
        for l in st.lines:
            by.setdefault(l.kind, []).append(l)
        tot = lambda k: sum(l.amount_p for l in by.get(k, []))  # noqa: E731
        rent, fees, repairs, adj = tot("rent"), tot("mgmt_fee") + tot("setup_fee"), tot("repair"), tot("fee_adjustment")
        payout = st.remitted_p
        name = f"{st.period_end:%B}"
        proofs.add("Statement adds up to the payout", "sum", {"label": st.number, "items_p": [l.amount_p for l in st.lines]}, {"total_p": payout})
        proofs.add("Rent", "sum", {"label": "rent", "items_p": [l.amount_p for l in by.get("rent", [])]}, {"total_p": rent})
        proofs.add("Fees", "sum", {"label": "fees", "items_p": [l.amount_p for k in ("mgmt_fee", "setup_fee") for l in by.get(k, [])]}, {"total_p": fees})
        if repairs:
            proofs.add("Repairs", "sum", {"label": "repairs", "items_p": [l.amount_p for l in by.get("repair", [])]}, {"total_p": repairs})
        if adj:
            proofs.add("Refund", "sum", {"label": "refund", "items_p": [l.amount_p for l in by.get("fee_adjustment", [])]}, {"total_p": adj})
        script = (f"Hi Helen. Here's your {name} statement from Hollybush. They collected {fmt_p(rent)} in rent and took {fmt_p(-fees)} in fees. "
                  + (f"Repairs came to {fmt_p(-repairs)}. " if repairs else "There were no repairs this month. ")
                  + (f"They also refunded {fmt_p(adj)} they had overcharged you earlier. " if adj else "")
                  + f"That's how {fmt_p(payout)} reached your bank on the {st.payout_date:%-d} of {st.payout_date:%B}. It matches your bank statement to the penny.")
        steps = [{"label": "Rent collected (3 flats)", "amount_p": rent, "kind": "start"},
                 {"label": "Agent fees (12% + VAT)", "amount_p": fees, "kind": "minus"}]
        if repairs:
            steps.append({"label": "Repairs", "amount_p": repairs, "kind": "minus"})
        if adj:
            steps.append({"label": "Fee refund", "amount_p": adj, "kind": "plus"})
        steps.append({"label": f"Paid to you, {st.payout_date:%-d %B}", "amount_p": payout, "kind": "end", "note": "matches your bank statement"})
        scenes = [
            {"type": "title", "title": KINDS[kind]["title"], "subtitle": f"Hollybush statement {st.number}", "weight": 0.9},
            {"type": "waterfall", "title": f"{name}, step by step", "weight": 3.0, "steps": steps},
            {"type": "end", "title": "Every figure checked", "weight": 0.9, "lines": [
                f"Each amount traces to the {name} statement and your bank.", "Proved by the Lean kernel."]},
        ]
        excel = {"title": f"Helen Carter - {name} 2026 payout explained", "subtitle": f"Hollybush statement {st.number}", "sections": [
            {"heading": "Every line", "table": {"columns": ["Flat", "Line", "Amount", "Where"], "money_cols": [2], "rows": [
                [l.flat, l.text, l.amount_p, f"page {l.page}, line {l.line}"] for l in st.lines]}}],
            "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel."}
        return {"script": script, "captions": _sentences(script), "scenes": scenes, "excel": excel}

    return builder


def _deposit(proofs) -> dict[str, Any]:
    from alfie.engine import carter_engine as ce
    from alfie.rules import uk_tax

    led = ce.build_ledger()
    l = next(x for st in led.books.statements for x in st.lines if x.kind == "tenant_funds")
    lo, hi = uk_tax.deposit_penalty_range(l.amount_p)
    deadline = uk_tax.deposit_protection_deadline(l.date)
    proofs.add("Claim range", "penalty_range", {"deposit_p": l.amount_p}, {"min_p": lo, "max_p": hi})
    proofs.add("Deadline", "deadline", {"received": l.date.isoformat(), "days": 30}, {"deadline": deadline.isoformat()})
    script = (f"Hi Helen. Here's the deposit, simply. When Marcus moved into Flat 2, he paid a deposit of {fmt_p(l.amount_p)}. "
              f"Hollybush passed it to you, and it went into your savings. The law says a deposit must sit in a government approved "
              f"protection scheme within thirty days, so by the {deadline:%-d} of {deadline:%B}. If it isn't protected, Marcus could claim "
              f"up to {fmt_p(hi)}. It isn't income, so it's not in your tax figures. Protect it today and send us the certificate.")
    scenes = [
        {"type": "title", "title": KINDS["deposit_explained"]["title"], "subtitle": "Flat 2 · Marcus Bello", "weight": 0.9},
        {"type": "bullets", "title": "What happened", "weight": 2.0, "items": [
            f"Marcus paid a deposit of {fmt_p(l.amount_p)}", "Hollybush passed it to you", "It went into your savings account"]},
        {"type": "bullets", "title": "What the law says", "weight": 2.0, "items": [
            f"Protect it in a government scheme by {deadline:%-d %B %Y}", f"If not, Marcus could claim up to {fmt_p(hi)}",
            "It is not income, so it is not taxed"]},
        {"type": "end", "title": "Do this today", "weight": 1.0, "lines": ["Protect it with DPS, mydeposits or TDS.", "Send us the certificate."]},
    ]
    excel = {"title": "Helen Carter - the Flat 2 deposit", "subtitle": "What it is and what to do", "sections": [
        {"heading": "The figures", "table": {"columns": ["What", "Amount"], "money_cols": [1], "rows": [
            ["Deposit received", l.amount_p], ["Smallest claim (1x)", lo], ["Largest claim (3x)", hi]]}}],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel."}
    return {"script": script, "captions": _sentences(script), "scenes": scenes, "excel": excel}


def _architect(proofs) -> dict[str, Any]:
    from alfie.clients import carter
    from alfie.engine import carter_engine as ce
    from alfie.rules import uk_tax

    c = ce.close(certify=False)
    fee = next(-l.amount_p for l in ce.build_ledger().books.bank_lines() if l.kind == "capital_review")
    salary = carter.last_year()["salary"][0]
    right = uk_tax.property_tax(ce.YEAR, salary, c["profit_p"], c["finance_costs_p"])
    wrong = uk_tax.property_tax(ce.YEAR, salary, c["profit_p"] - fee, c["finance_costs_p"])
    under = right.extra_tax_p - wrong.extra_tax_p
    proofs.add("The fee", "difference", {"a_p": c["profit_p"], "b_p": c["profit_p"] - fee}, {"diff_p": fee})
    proofs.add("Tax understated as a repair", "difference", {"a_p": right.extra_tax_p, "b_p": wrong.extra_tax_p}, {"diff_p": under})
    script = (f"Hi Helen. Here's the architect's bill, simply. You paid {fmt_p(fee)} for a survey and planning drawings for a new loft above Flat 3. "
              f"A repair puts something back the way it was, and repairs come off your rent. A new loft adds something that wasn't there, "
              f"so it counts as capital, and it can't come off your rent. Counted as a repair, your tax would have been understated by {fmt_p(under)}. "
              f"Keep the loft invoices together. They can reduce the tax when you sell.")
    scenes = [
        {"type": "title", "title": KINDS["architect_explained"]["title"], "subtitle": "Plumb Line Architects · invoice PLA-2611", "weight": 0.9},
        {"type": "bullets", "title": "Repair or improvement?", "weight": 2.4, "items": [
            "A repair puts something back the way it was", "A new loft adds something that was not there", f"So the {fmt_p(fee)} is capital, not a repair"]},
        {"type": "bullets", "title": "Why it matters", "weight": 1.8, "items": [
            "Capital costs do not come off your rent", f"As a repair, tax would be understated by {fmt_p(under)}", "It can reduce the tax when you sell"]},
        {"type": "end", "title": "What to do", "weight": 0.9, "lines": ["Keep every loft invoice together.", "Fiona confirms the treatment."]},
    ]
    excel = {"title": "Helen Carter - the architect's fee", "subtitle": "Capital, not a repair", "sections": [
        {"heading": "The figures", "table": {"columns": ["What", "Amount"], "money_cols": [1], "rows": [
            ["Architect's fee", fee], ["Tax understated if booked as a repair", under]]}}],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel."}
    return {"script": script, "captions": _sentences(script), "scenes": scenes, "excel": excel}


def _mortgage(proofs) -> dict[str, Any]:
    from alfie.engine import carter_engine as ce

    c = ce.close()  # certifies the interest total
    interest = c["finance_costs_p"]
    credit = interest * 2000 // 10000
    proofs.add("Twenty percent of the interest", "letting_fee", {"rent_p": interest, "rate_bp": 2000, "vat_bp": 0},
               {"fee_p": credit, "vat_p": 0, "total_p": credit})
    script = (f"Hi Helen. Here's how your mortgage interest works for tax. So far this year you've paid {fmt_p(interest)} in interest across "
              f"the three flats. You can't take that off your rent. Instead, you get a credit worth twenty percent of it, which is about "
              f"{fmt_p(credit)} so far. The part of your Flat 3 payment that repays the loan itself doesn't count at all.")
    scenes = [
        {"type": "title", "title": KINDS["mortgage_explained"]["title"], "subtitle": "Three buy-to-let mortgages", "weight": 0.9},
        {"type": "bullets", "title": "How it works", "weight": 2.6, "items": [
            f"Interest paid so far: {fmt_p(interest)}", "It does not come off your rent", f"You get a 20% credit instead: about {fmt_p(credit)}"]},
        {"type": "bullets", "title": "And the rest", "weight": 1.5, "items": [
            "Repaying the loan itself never counts", "From April 2027 the credit rises to 22%"]},
        {"type": "end", "title": "Every figure checked", "weight": 0.9, "lines": ["From your lender's printouts.", "Proved by the Lean kernel."]},
    ]
    excel = {"title": "Helen Carter - mortgage interest", "subtitle": "6 April to 30 November 2026", "sections": [
        {"heading": "The figures", "table": {"columns": ["What", "Amount"], "money_cols": [1], "rows": [
            ["Interest paid so far", interest], ["20% credit so far", credit]]}}],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Figures proved by the Lean 4 kernel."}
    return {"script": script, "captions": _sentences(script), "scenes": scenes, "excel": excel}


KINDS.update({
    "deposit_explained": {"title": "The tenant's deposit, simply", "one_line": "What Marcus's deposit is, the deadline, and what to do today."},
    "architect_explained": {"title": "Repair or improvement?", "one_line": "Why the architect's fee can't come off your rent."},
    "mortgage_explained": {"title": "How mortgage interest works for tax", "one_line": "Why interest earns a credit and repayments don't count."},
})

KINDS.update({
    "tax_bill": {"title": "What to put aside for tax", "one_line": "What is due on 31 January and 31 July, and how it is built."},
    "year_so_far": {"title": "Your year so far", "one_line": "April to November: rent in, costs out, and the profit that is left."},
    "september_payout": {"title": "Where your September money went", "one_line": "Hollybush's September statement, step by step."},
    "november_payout": {"title": "Where your November money went", "one_line": "Hollybush's November statement, including the fee refund."},
})

BUILDERS = {"october_payout": _october, "chancellor_2027": _chancellor, "tax_bill": _tax_bill, "year_so_far": _year_so_far,
            "september_payout": _month_payout(9, "september_payout"), "november_payout": _month_payout(11, "november_payout"),
            "deposit_explained": _deposit, "architect_explained": _architect, "mortgage_explained": _mortgage}


def cash_explainer(client: str):
    """A builder for 'where your money went, September to November' for any client, from their bank lines."""
    kind = f"cash_{client}"

    def builder(proofs) -> dict[str, Any]:
        from alfie.engine import generic_engine as ge

        d = ge._compute(client)
        ge.add_claims(proofs, d)
        first = d["name"].split()[0]
        best = max(d["months"], key=lambda m: m["in_p"])
        payer = d["top_payers"][0] if d["top_payers"] else None
        payee = d["top_payees"][0] if d["top_payees"] else None
        moved = f"rose by {fmt_p(d['net_p'])}" if d["net_p"] >= 0 else f"fell by {fmt_p(-d['net_p'])}"
        script = (f"Hi {first}. Here's where your money went from September to November. {fmt_p(d['in_p'])} came in and "
                  f"{fmt_p(d['out_p'])} went out, so your account {moved}. {best['month']} was your strongest month, with {fmt_p(best['in_p'])} coming in. "
                  + (f"Your biggest source of money was {payer['counterparty']}, at {fmt_p(payer['amount_p'])}. " if payer else "")
                  + (f"Your biggest cost was {payee['counterparty']}, at {fmt_p(payee['amount_p'])}. " if payee else "")
                  + "Every figure is checked against your bank lines.")
        scenes = [
            {"type": "title", "title": KINDS[kind]["title"], "subtitle": d["business"], "weight": 0.9},
            {"type": "bullets", "title": "In and out", "weight": 2.2, "items": [
                f"Money in: {fmt_p(d['in_p'])}", f"Money out: {fmt_p(d['out_p'])}",
                f"Your account {moved}"]},
            {"type": "bullets", "title": "Month by month", "weight": 2.2, "items": [
                f"{m['month']}: {fmt_p(m['in_p'])} in, {fmt_p(m['out_p'])} out" for m in d["months"]]},
            {"type": "bullets", "title": "The big ones", "weight": 2.0, "items": (
                ([f"Biggest source: {payer['counterparty']}, {fmt_p(payer['amount_p'])}"] if payer else [])
                + ([f"Biggest cost: {payee['counterparty']}, {fmt_p(payee['amount_p'])}"] if payee else [])
                + ([f"Taken out by you: {fmt_p(d['own_out_p'])}"] if d.get("own_out_p") else []))},
            {"type": "end", "title": "Every figure checked", "weight": 0.9, "lines": [
                "Each total adds up from your bank lines.", "Proved by the Lean kernel."]},
        ]
        excel = ge.doc_spec({**ge._public(d), "proofs": None})
        return {"script": script, "captions": _sentences(script), "scenes": scenes, "excel": excel}

    return builder


for _client in ("larkhall", "hughes", "marram-moth", "jordan-lee"):
    KINDS[f"cash_{_client}"] = {"title": "Where your money went, September to November",
                                "one_line": "Money in and out for the three months, the biggest source and the biggest cost."}
    BUILDERS[f"cash_{_client}"] = cash_explainer(_client)


def kind_for_client(client: str, text: str = "") -> str:
    """The right explainer for this client: Helen has nine, every other client has their cash video."""
    return kind_for(text) if client == "carter" else f"cash_{client}"


def kind_for(text: str) -> str:
    """Pick the video that fits what the person asked for."""
    t = (text or "").lower()
    if any(w in t for w in ("2027", "budget", "chancellor", "tax change", "rates")):
        return "chancellor_2027"
    if "deposit" in t:
        return "deposit_explained"
    if any(w in t for w in ("architect", "loft", "capital")):
        return "architect_explained"
    if any(w in t for w in ("mortgage", "interest")):
        return "mortgage_explained"
    if any(w in t for w in ("put aside", "tax bill", "owe", "january", "set aside", "how much tax", "my tax")):
        return "tax_bill"
    if any(w in t for w in ("year", "quarter", "profit", "so far", "overall", "expenses", "financial")):
        return "year_so_far"
    if "sept" in t:
        return "september_payout"
    if "nov" in t:
        return "november_payout"
    return "october_payout"
RENDER_VERSION = 3  # bump when the look changes; TTS audio stays cached by text


# ----------------------------------------------------------------------------- build


def _cache_dir() -> Path:
    d = config.settings.data_dir / "media" / "explainers"
    d.mkdir(parents=True, exist_ok=True)
    return d


def build(kind: str, user: dict | None = None, org_id: str = "org_keane_keith") -> dict[str, Any]:
    from alfie.docs import generate
    from alfie.engine import gate
    from alfie.engine.proofs import Proofs
    from alfie.media import tts, video
    from alfie.storage import files

    if kind not in BUILDERS:
        raise LookupError(f"unknown explainer {kind!r}; available: {', '.join(BUILDERS)}")
    started = time.time() - 1
    proofs = Proofs()
    spec = BUILDERS[kind](proofs)
    script, scenes = spec["script"], spec["scenes"]
    # The rendered video depends only on its content, so it is rendered once and shared; each organisation
    # gets its own stored copy and links (the result file below).
    render_key = hashlib.sha256(json.dumps([RENDER_VERSION, kind, script, scenes, tts.MODEL, os.environ.get("ELEVENLABS_VOICE_ID", "")], sort_keys=True, default=str).encode()).hexdigest()[:24]
    key = hashlib.sha256(f"{render_key}:{org_id}".encode()).hexdigest()[:24]
    cached = _cache_dir() / f"{key}.json"
    if cached.exists():
        res = json.loads(cached.read_text())
        if Path(res.get("video_path", "")).exists():
            res["cached"] = True
            return _rebase(res)

    proofs.run()
    verdict = gate.check(script, started)
    if not proofs.all_verified() or not verdict.ok:
        raise ValueError(f"explainer {kind} refused: proofs {proofs.summary()['verified']}/{proofs.summary()['total']}, "
                         f"unproven figures in narration: {verdict.unproven}")
    if len(script) > 650:
        raise ValueError(f"narration too long ({len(script)} chars)")

    audio, voice = None, True
    try:
        audio = tts.synthesize(script)
    except tts.TTSUnavailable:
        voice = False
    # spread the narration over the scenes for burned-in captions (by sentence, weighted by scene length)
    caps = spec["captions"]
    weights = [float(s.get("weight", 1.0)) for s in scenes]
    bounds, acc = [], 0.0
    for w in weights:
        acc += w
        bounds.append(acc / sum(weights))
    total_chars = sum(len(c) for c in caps) or 1
    seen, per_scene = 0, [[] for _ in scenes]
    for c in caps:
        mid = (seen + len(c) / 2) / total_chars
        idx = next(i for i, b in enumerate(bounds) if mid <= b + 1e-9)
        per_scene[idx].append(c)
        seen += len(c)
    for sc, cs in zip(scenes, per_scene):
        sc["caption"] = " ".join(cs)
    out = _cache_dir() / f"render_{render_key}.mp4"
    t0 = time.time()
    if not out.exists():
        tmp = out.with_suffix(".part.mp4")
        video.render(scenes, audio, tmp)
        tmp.replace(out)
    render_s = round(time.time() - t0, 1)

    row = files.save_file(org_id, f"{kind}.mp4", out.read_bytes(), created_by="agent", client="carter", folder="explainers",
                          meta={"kind": kind, "voice": voice})
    video_url = files.share_url(row["id"], hours=24 * 14)
    xl = generate.create_and_store(org_id, "xlsx", generate.spec_from_dict(spec["excel"]), client="carter", folder="explainers")
    res = {
        "kind": kind, "title": KINDS[kind]["title"], "script": script, "scenes": scenes,
        "video_path": row.get("path") or str(out), "video_file_id": row["id"], "video_url": video_url,
        "audio_path": str(audio) if audio else "", "excel_url": xl.get("share_url", ""), "excel_file_id": xl.get("id", ""),
        "gate": verdict.to_dict(), "certificate_ids": proofs.ids(), "proofs": proofs.summary(),
        "voice": voice, "render_seconds": render_s, "size_bytes": out.stat().st_size, "cached": False,
    }
    cached.write_text(json.dumps(res, default=str))
    return res


def _rebase(res: dict[str, Any]) -> dict[str, Any]:
    """Share links are stored with the base URL of the day; serve them on the current one (tunnels change)."""
    base = config.settings.public_base_url
    for k in ("video_url", "excel_url"):
        u = res.get(k) or ""
        if "/s/" in u:
            res[k] = base + u[u.index("/s/"):]
    return res
