"""Helen Carter: Close, Chase and Advise on her raw files.

Money is int pence throughout. Every figure carries Evidence (file + page/line)
and every calculation that reaches a person is sent to Lean as a claim; the
answer says how many claims the Lean kernel accepted.

Treatment rules applied (UK, individual landlord, cash basis, 2026-27):
  * Rent counts when received by the agent; statements are posted by payout date
    (the convention Keane & Keith used for the filed Q1+Q2 update).
  * A tenant's deposit is not rent. It is held for the tenant and must be
    protected in a government-approved scheme within 30 days of receipt
    (Housing Act 2004 s213); otherwise the tenant can claim 1-3x the deposit.
  * Agent fees, setup fees and repairs are allowable; Helen is not VAT-registered,
    so VAT on them is part of the cost.
  * Improvement / extension costs (a new loft conversion, incl. architect's
    survey and planning drawings) are capital: not deductible from rent.
  * Mortgage interest is a finance cost relieved by the 20% tax credit (s24);
    capital repayments are never deductible.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from alfie import config
from alfie.clients import carter
from alfie.core.models import Event, Evidence, Link, Severity
from alfie.engine.pdftext import fmt_p, pages
from alfie.engine.proofs import Proofs

YEAR = "2026-27"
YEAR_START = date(2026, 4, 6)
Q2_END = date(2026, 10, 5)
YEAR_END = date(2027, 4, 5)

CATEGORIES = {
    "rent": "Rent income (gross)",
    "premises": "Premises running costs",
    "repairs": "Repairs and maintenance",
    "professional": "Professional fees (letting agent & accountancy)",
    "other": "Other allowable expenses (bank charges)",
}


@dataclass
class Item:
    category: str  # rent | premises | repairs | professional | other | finance | excluded
    amount_p: int  # positive number: income for rent, cost for expenses
    label: str
    evidence: list[Evidence]
    note: str = ""


@dataclass
class Ledger:
    books: carter.CarterBooks
    q3_items: list[Item] = field(default_factory=list)
    excluded: list[Item] = field(default_factory=list)
    reconciliations: list[dict[str, Any]] = field(default_factory=list)
    unexplained_credits: list[carter.Line] = field(default_factory=list)


def _statement_category(kind: str) -> str:
    return {"rent": "rent", "mgmt_fee": "professional", "setup_fee": "professional", "fee_adjustment": "professional",
            "repair": "repairs"}.get(kind, "excluded")


def build_ledger(include_this_week: bool = True, pack: Path | None = None) -> Ledger:
    books = carter.load(pack, include_this_week=include_this_week)
    led = Ledger(books)
    # Agent payouts in Q3 (payout after 5 Oct): decompose each statement line.
    for st in books.statements:
        if st.payout_date <= Q2_END:
            continue
        for l in st.lines:
            cat = _statement_category(l.kind)
            amount = l.amount_p if cat == "rent" else -l.amount_p  # costs as positive numbers
            if cat == "excluded":
                amount = abs(l.amount_p)
            item = Item(cat, amount, f"{l.flat}: {l.text}", [l.evidence()])
            if cat == "excluded":
                item.note = "tenant deposit - held for the tenant, not rent" if l.kind == "tenant_funds" else "not income"
                led.excluded.append(item)
            else:
                led.q3_items.append(item)
    # Bank lines in Q3.
    for l in books.bank_lines():
        if l.date <= Q2_END:
            continue
        if l.kind == "agent_payout":
            st = books.statement_for_payout(l.amount_p, l.date)
            if st:
                led.reconciliations.append({"bank": l, "statement": st})
            else:
                led.unexplained_credits.append(l)
            continue
        if l.kind in ("premises", "repairs", "professional", "bank_charges"):
            cat = "other" if l.kind == "bank_charges" else l.kind
            led.q3_items.append(Item(cat, -l.amount_p, l.text, [l.evidence()]))
        elif l.kind == "capital_review":
            led.excluded.append(Item("excluded", -l.amount_p, l.text, [l.evidence()],
                                     "capital: architect's survey and planning drawings for a new loft conversion"))
        elif l.kind in ("personal", "to_savings", "tax_pot"):
            led.excluded.append(Item("excluded", -l.amount_p, l.text, [l.evidence()], "not a property income or expense"))
        elif l.kind == "mortgage":
            pass  # finance costs come from the lender's printouts (interest only)
    for m in books.mortgages:
        if m.date > Q2_END:
            ev = Evidence(m.source, f"page {m.page}, line {m.line}", f"{m.date:%d/%m/%Y} payment {fmt_p(m.payment_p)} = interest {fmt_p(m.interest_p)} + capital {fmt_p(m.capital_p)}", m.interest_p)
            led.q3_items.append(Item("finance", m.interest_p, f"{m.flat} mortgage interest ({m.account})", [ev]))
            if m.capital_p:
                led.excluded.append(Item("excluded", m.capital_p, f"{m.flat} mortgage capital repaid ({m.account})", [ev],
                                         "capital repayment - never deductible"))
    return led


def _sum(items: list[Item], cat: str) -> int:
    return sum(i.amount_p for i in items if i.category == cat)


# ----------------------------------------------------------------------------- Close


def close(include_this_week: bool = True, certify: bool = True) -> dict[str, Any]:
    """Draft cumulative MTD update 6 Apr - 5 Jan (Q3), figures to date, every box traced."""
    led = build_ledger(include_this_week)
    filed = carter.filed_q2()
    proofs = Proofs()
    boxes = []
    for cat, title in CATEGORIES.items():
        filed_p, filed_ev = filed[cat]
        items = [i for i in led.q3_items if i.category == cat]
        q3 = sum(i.amount_p for i in items)
        total = filed_p + q3
        cert = proofs.add(f"{title}: filed Q1+Q2 + Q3 lines", "sum", {"label": title, "items_p": [filed_p] + [i.amount_p for i in items]}, {"total_p": total})
        boxes.append({"key": cat, "title": title, "filed_q1_q2_p": filed_p, "q3_to_date_p": q3, "cumulative_p": total,
                      "filed_evidence": filed_ev.to_dict(), "lines": [_item_dict(i) for i in items], "proof_index": cert})
    income = next(b for b in boxes if b["key"] == "rent")["cumulative_p"]
    expenses = sum(b["cumulative_p"] for b in boxes if b["key"] != "rent")
    profit = income - expenses
    proofs.add("Total allowable expenses", "sum", {"label": "expenses", "items_p": [b["cumulative_p"] for b in boxes if b["key"] != "rent"]}, {"total_p": expenses})
    proofs.add("Property profit = rent - expenses", "difference", {"a_p": income, "b_p": expenses}, {"diff_p": profit})
    fin_filed, fin_ev = filed["finance"]
    fin_items = [i for i in led.q3_items if i.category == "finance"]
    finance = fin_filed + sum(i.amount_p for i in fin_items)
    proofs.add("Finance costs (interest only)", "sum", {"label": "finance", "items_p": [fin_filed] + [i.amount_p for i in fin_items]}, {"total_p": finance})
    recs = []
    for r in led.reconciliations:
        st, bank = r["statement"], r["bank"]
        idx = proofs.add(f"Payout {st.number} lines = bank credit", "sum", {"label": st.number, "items_p": [l.amount_p for l in st.lines]}, {"total_p": bank.amount_p})
        recs.append({"statement": st.number, "statement_file": st.source, "payout_date": st.payout_date.isoformat(),
                     "bank": bank.evidence().to_dict(), "remitted_p": st.remitted_p, "lines_total_p": st.lines_total_p,
                     "matches": st.lines_total_p == bank.amount_p == st.remitted_p, "received_via": st.received_via,
                     "lines": [{"flat": l.flat, "text": l.text, "amount_p": l.amount_p, "kind": l.kind, "evidence": l.evidence().to_dict()} for l in st.lines],
                     "proof_index": idx})
    if certify:
        proofs.run()
    flags = []
    for c in led.unexplained_credits:
        flags.append({"type": "missing_statement", "text": f"{fmt_p(c.amount_p)} from Hollybush on {c.date:%d %b %Y} has no statement yet, so it can't be split into rent and fees.", "evidence": c.evidence().to_dict()})
    for x in led.excluded:
        if x.note.startswith(("tenant deposit", "capital:")):
            flags.append({"type": "excluded", "text": f"Left out {fmt_p(x.amount_p)} - {x.label}: {x.note}.", "evidence": x.evidence[0].to_dict()})
    breaks = [b for s in led.books.bank for b in s.balance_breaks]
    return {
        "client": "carter", "route": "close", "period": "6 Apr 2026 - 5 Jan 2027 (to 30 Nov 2026)", "due": "7 Feb 2027",
        "boxes": boxes, "income_p": income, "expenses_p": expenses, "profit_p": profit, "finance_costs_p": finance,
        "finance_lines": [_item_dict(i) for i in fin_items], "reconciliations": recs, "flags": flags,
        "excluded": [_item_dict(i) for i in led.excluded], "bank_integrity": {"balance_breaks": breaks, "ok": not breaks},
        "files_read": led.books.files_seen, "proofs": proofs.summary() if certify else None,
    }


def _item_dict(i: Item) -> dict[str, Any]:
    return {"category": i.category, "amount_p": i.amount_p, "label": i.label, "note": i.note, "evidence": [e.to_dict() for e in i.evidence]}


# ----------------------------------------------------------------------------- Advise


def _typical_month(led: Ledger, proofs: Proofs) -> dict[str, Any]:
    """A normal month from the latest records: contractual rents, the agent's 12%+VAT fee
    (computed, not copied), and the recurring bank costs seen in the latest bank month."""
    books = led.books
    latest = books.statements[-1]
    rents = [l for l in latest.lines if l.kind == "rent"]
    rent = sum(l.amount_p for l in rents)
    fees = []
    for l in rents:
        from alfie.rules import uk_tax  # Python mirror of the Lean rules
        fee, vat, total = uk_tax.letting_fee(l.amount_p)
        proofs.add(f"{l.flat} agent fee on {fmt_p(l.amount_p)}", "letting_fee", {"rent_p": l.amount_p, "rate_bp": 1200, "vat_bp": 2000},
                   {"fee_p": fee, "vat_p": vat, "total_p": total})
        fees.append(total)
    last_bank = books.bank[-1]
    recurring = [l for l in last_bank.lines if l.kind in ("premises", "professional", "bank_charges")
                 or (l.kind == "repairs" and "COMMUNAL" in l.text.upper())]
    recurring_p = sum(-l.amount_p for l in recurring)
    latest_interest = {}
    for m in books.mortgages:
        latest_interest[m.account] = m
    interest = sum(m.interest_p for m in latest_interest.values())
    profit = rent - sum(fees) - recurring_p
    proofs.add("Typical month profit", "sum", {"label": "typical month", "items_p": [rent] + [-f for f in fees] + [l.amount_p for l in recurring]}, {"total_p": profit})
    return {"rent_p": rent, "agent_fees_p": sum(fees), "recurring_costs_p": recurring_p, "profit_p": profit,
            "interest_p": interest, "rent_evidence": [l.evidence().to_dict() for l in rents],
            "recurring_evidence": [l.evidence().to_dict() for l in recurring],
            "interest_evidence": [Evidence(m.source, f"page {m.page}, line {m.line}", f"{m.flat} interest {fmt_p(m.interest_p)}", m.interest_p).to_dict() for m in latest_interest.values()]}


def advise_set_aside(today: date | None = None, certify: bool = True, include_this_week: bool = True) -> dict[str, Any]:
    """Helen: 'how much should I put aside for tax this year?'"""
    from alfie.rules import uk_tax

    today = today or date(2026, 12, 4)
    proofs = Proofs()
    ly = carter.last_year()
    liability, liab_ev = ly["liability"]
    paye = abs(ly["paye"][0])
    balancing, bal_ev = ly["balancing"]
    poa1, poa1_ev = ly["poa1"]
    poa2, poa2_ev = ly["poa2"]
    required, each = uk_tax.payments_on_account(liability, paye)
    proofs.add("2026-27 payments on account from 2025-26 liability", "payments_on_account",
               {"prev_liability_p": liability, "prev_at_source_p": paye}, {"required": required, "each_p": each})
    jan_total = balancing + poa1
    proofs.add("Due 31 Jan 2027 = balancing payment + 1st payment on account", "sum", {"label": "31 Jan 2027", "items_p": [balancing, poa1]}, {"total_p": jan_total})
    months_left = max(1, (2027 - today.year) * 12 + (1 - today.month) + 1)  # Dec and Jan when asked in Dec 2026
    per_month = -(-jan_total // months_left)
    proofs.add(f"Monthly set-aside over {months_left} months", "split", {"total_p": jan_total, "parts": months_left}, {"each_p": per_month})

    # Tax pot already moved (we can see transfers, not the pot's balance)
    led = build_ledger(include_this_week)
    pot_lines = [l for l in led.books.bank_lines() if l.kind == "tax_pot"]
    pot_moved = sum(-l.amount_p for l in pot_lines)
    if pot_lines:
        proofs.add("Moved to the tax pot (visible transfers)", "sum", {"label": "tax pot", "items_p": [-l.amount_p for l in pot_lines]}, {"total_p": pot_moved})

    # 2026-27 projection: filed Q1+Q2 + Q3 to date + typical months to 5 April.
    cl = close(include_this_week, certify=False)
    tm = _typical_month(led, proofs)
    latest_payout = led.books.statements[-1].payout_date
    statements_left = sum(1 for m in range(latest_payout.month + 1, latest_payout.month + 1 + 12)
                          if date(2026 + (m - 1) // 12, (m - 1) % 12 + 1, 26) <= YEAR_END)
    mortgage_left = sum(1 for m in range(1, 13)
                        if led.books.mortgages[-1].date < date(2026 + (led.books.mortgages[-1].date.month + m - 1) // 12, (led.books.mortgages[-1].date.month + m - 1) % 12 + 1, 1) <= YEAR_END)
    proj_profit = cl["profit_p"] + statements_left * tm["profit_p"]
    proofs.add("Projected 2026-27 property profit", "sum", {"label": "projected profit", "items_p": [cl["profit_p"]] + [tm["profit_p"]] * statements_left}, {"total_p": proj_profit})
    proj_finance = cl["finance_costs_p"] + mortgage_left * tm["interest_p"]
    proofs.add("Projected 2026-27 finance costs", "sum", {"label": "projected finance", "items_p": [cl["finance_costs_p"]] + [tm["interest_p"]] * mortgage_left}, {"total_p": proj_finance})
    salary = ly["salary"][0]
    pt = uk_tax.property_tax(YEAR, salary, proj_profit, proj_finance)
    proofs.add("2026-27 tax on the flats", "property_tax",
               {"year": YEAR, "employment_income_p": salary, "property_profit_p": proj_profit, "finance_costs_p": proj_finance},
               {"extra_tax_p": pt.extra_tax_p, "finance_credit_p": pt.finance_credit_p, "tax_employment_only_p": pt.tax_employment_only_p,
                "tax_total_before_credit_p": pt.tax_total_before_credit_p, "personal_allowance_p": pt.personal_allowance_p})
    balancing_2028 = pt.extra_tax_p - 2 * each
    proofs.add("Balancing payment 31 Jan 2028 = 2026-27 tax - payments on account", "difference", {"a_p": pt.extra_tax_p, "b_p": 2 * each}, {"diff_p": balancing_2028})
    if certify:
        proofs.run()
    answer = (
        f"Helen, put aside {fmt_p(jan_total)} by 31 January 2027 - about {fmt_p(per_month)} a month for "
        f"{'December and January' if months_left == 2 else f'the next {months_left} months'}.\n"
        f"That is {fmt_p(balancing)} still owed for 2025-26 plus {fmt_p(poa1)}, the first payment towards this year. "
        f"A second {fmt_p(poa2)} is due on 31 July 2027.\n"
        f"On your figures so far, this year's tax on the flats comes to about {fmt_p(pt.extra_tax_p)}, so expect roughly "
        f"{fmt_p(balancing_2028)} more on 31 January 2028.\n"
        f"I can see {fmt_p(pot_moved)} moved to your tax pot since September, but not the pot's balance."
    )
    return {
        "client": "carter", "route": "advise", "question": "How much should I put aside for tax this year?",
        "answer": answer, "jan_2027_total_p": jan_total, "per_month_p": per_month, "months": months_left,
        "jul_2027_poa_p": poa2, "balancing_2025_26_p": balancing, "poa_each_p": each,
        "projection": {"profit_p": proj_profit, "finance_costs_p": proj_finance, "salary_p": salary, "tax": pt.__dict__,
                       "balancing_jan_2028_p": balancing_2028, "statements_left": statements_left, "mortgage_payments_left": mortgage_left,
                       "typical_month": tm, "to_date_profit_p": cl["profit_p"], "to_date_finance_p": cl["finance_costs_p"]},
        "assumptions": [
            f"Salary stays at {fmt_p(salary)} with PAYE covering it (2025-26 P60: tax code 1257L).",
            f"December to March look like November: rents {fmt_p(tm['rent_p'])}, agent fees {fmt_p(tm['agent_fees_p'])} (12% + VAT, computed), recurring costs {fmt_p(tm['recurring_costs_p'])}; no further one-off repairs.",
            "The £2,480.77 Flat 2 deposit is not rent and is left out.",
            "The £1,800 architect's invoice for the loft conversion is capital and is left out.",
            "Only mortgage interest counts (20% tax credit); Flat 3's capital repayments don't.",
        ],
        "cannot_tell": [
            "Any other income you have this year (savings interest, a pay rise, a bonus) - it changes the rate on the flats.",
            "How much is already in your tax pot.",
            "Whether Marcus Bello's deposit has been protected - Fiona needs to check this first.",
        ],
        "evidence": [liab_ev.to_dict(), bal_ev.to_dict(), poa1_ev.to_dict(), poa2_ev.to_dict(), *[l.evidence().to_dict() for l in pot_lines]],
        "review": "Fiona checks this before you rely on it.",
        "proofs": proofs.summary() if certify else None,
        "certificate_ids": proofs.ids(),
    }


# ----------------------------------------------------------------------------- issues (Advise L3)


def _strict() -> bool:
    """APPROVALS=strict makes every proposed action wait for a yes. The default asks only when something is
    costly or leaves the firm; internal treatments and notes to the firm's own client are done and reported."""
    import os

    return os.environ.get("APPROVALS", "minimal") == "strict"


def _transcript(pack: Path) -> tuple[str, Evidence] | None:
    p = pack / "this-week/carter/transcripts/00000001-AUDIO-2026-12-03-19-12-00.txt"
    if not p.exists():
        return None
    t = p.read_text().strip()
    return t, Evidence(str(p.relative_to(pack)), "voice note 03/12/2026 19:12 (transcript)", t)


def find_issues(include_this_week: bool = True, certify: bool = True) -> list[Event]:
    from alfie.rules import uk_tax

    pack = config.settings.pack_dir
    led = build_ledger(include_this_week)
    events: list[Event] = []

    # 1. Tenant deposit held by Helen
    for st in led.books.statements:
        for l in st.lines:
            if l.kind != "tenant_funds":
                continue
            proofs = Proofs()
            flat_rent = next((x.amount_p for x in st.lines if x.flat == l.flat and x.kind == "rent"), 0)
            five_weeks = (flat_rent * 12 * 5 * 2 + 52) // (52 * 2)  # round half up
            proofs.add("Equals five weeks' rent (the deposit cap)", "weeks_rent", {"monthly_rent_p": flat_rent, "weeks": 5}, {"amount_p": five_weeks})
            deadline = uk_tax.deposit_protection_deadline(l.date)
            proofs.add("Protection deadline = received + 30 days", "deadline", {"received": l.date.isoformat(), "days": 30}, {"deadline": deadline.isoformat()})
            lo, hi = uk_tax.deposit_penalty_range(l.amount_p)
            proofs.add("Claim range 1x-3x the deposit", "penalty_range", {"deposit_p": l.amount_p}, {"min_p": lo, "max_p": hi})
            if certify:
                proofs.run()
            ev = [l.evidence()]
            savings = [b for b in led.books.bank_lines() if b.kind == "to_savings" and b.date > l.date and -b.amount_p >= l.amount_p]
            ev += [b.evidence() for b in savings[:1]]
            tr = _transcript(pack) if include_this_week else None
            if tr:
                ev.append(tr[1])
            ev.append(Evidence("clients/carter/tenancy/Flat2_Tenancy_Summary_2026-10-03.pdf", "page 1", "scanned image - no text layer, could not be read"))
            matches = five_weeks == l.amount_p
            events.append(Event(
                kind="anomaly", client="carter", audience="accountant", severity=Severity.CRITICAL, exposure_p=hi,
                title=f"Helen may be holding an unprotected deposit ({fmt_p(l.amount_p)}, {l.flat})",
                body=(f"Hollybush paid Helen {fmt_p(l.amount_p)} of 'tenant funds' for {l.flat} on {l.date:%d %b %Y}"
                      + (f" - exactly five weeks' rent on {fmt_p(flat_rent)} a month, the legal cap for a deposit" if matches else "")
                      + ". Helen says it is Marcus Bello's deposit and she moved it to her savings"
                      + (f" ({fmt_p(-savings[0].amount_p)} on {savings[0].date:%d %b})" if savings else "") + ".\n"
                      f"A deposit must be protected in a government-approved scheme within 30 days, so by {deadline:%d %b %Y}. "
                      f"I can't find a protection certificate, and the signed tenancy summary is a scan I can't read. "
                      f"If it isn't protected, Marcus could claim {fmt_p(lo)} to {fmt_p(hi)}.\n"
                      f"It is also not rent, so I've left it out of her income and her tax estimate."),
                evidence=ev, requires_confirmation=True,
                proposed_action="Message Helen today asking her to protect the deposit now and send us the certificate.",
                certificate_ids=proofs.ids(),
                data={"dedupe_key": f"carter-deposit-{l.date.isoformat()}", "action": "send_client_message",
                      "client_message": (f"Hi Helen, it's Keane & Keith. The {fmt_p(l.amount_p)} you moved to savings is Marcus's deposit. "
                                         f"It needed protecting in a government-approved scheme by {deadline:%d %B}; if it isn't, please protect it today "
                                         f"(DPS, mydeposits or TDS) and send us the certificate. It isn't income, so it's not in your tax figures."),
                      "document": {
                          "title": "Protecting Marcus's deposit - what to do today",
                          "subtitle": "Keane & Keith · prepared by Alfie · every figure proved in Lean",
                          "sections": [
                              {"heading": "What we found", "paragraphs": [
                                  f"Hollybush paid you {fmt_p(l.amount_p)} of tenant funds for {l.flat} on {l.date:%d %B %Y}. "
                                  f"It is Marcus Bello's deposit: exactly five weeks' rent on {fmt_p(flat_rent)} a month.",
                                  f"A deposit must be protected in a government-approved scheme within 30 days, so by {deadline:%d %B %Y}. "
                                  f"If it is not protected, the tenant can claim between {fmt_p(lo)} and {fmt_p(hi)}."]},
                              {"heading": "What to do today", "bullets": [
                                  "Pick a scheme: Deposit Protection Service (DPS), mydeposits or the Tenancy Deposit Scheme (TDS).",
                                  f"Protect the full {fmt_p(l.amount_p)} and note the certificate number.",
                                  "Give Marcus the prescribed information: the scheme, the amount and how it is returned.",
                                  "Send us the certificate so we can file it with your records."]},
                              {"heading": "The figures", "table": {"columns": ["What", "Amount"], "money_cols": [1], "rows": [
                                  ["Deposit received", l.amount_p], ["Smallest claim (1x)", lo], ["Largest claim (3x)", hi]]}},
                              {"heading": "Where this comes from", "table": {"columns": ["File", "Where"], "rows": [
                                  [e.file, e.locator] for e in ev[:4]]}},
                          ],
                          "footer": "It is not income, so it is not in your tax figures. Keane & Keith synthetic data, Alfrd (CC BY 4.0).",
                      },
                      "spoken_details": (f"Helen Carter is holding {fmt_p(l.amount_p)} for the new Flat 2 tenant. It should have been protected by {deadline:%d %B}. "
                                         f"If it wasn't, the tenant could claim up to {fmt_p(hi)}."),
                      "spoken_question": "Shall I message Helen now asking her to protect it today and send the certificate?",
                      "proofs": proofs.summary()},
            ))

    # 2. Capital spend booked as a repair
    for x in led.excluded:
        if not x.note.startswith("capital:"):
            continue
        proofs = Proofs()
        cl = close(include_this_week, certify=False)
        salary = carter.last_year()["salary"][0]
        right = uk_tax.property_tax(YEAR, salary, cl["profit_p"], cl["finance_costs_p"])
        wrong = uk_tax.property_tax(YEAR, salary, max(0, cl["profit_p"] - x.amount_p), cl["finance_costs_p"])
        for lbl, t, profit in (("correct", right, cl["profit_p"]), ("as a repair", wrong, max(0, cl["profit_p"] - x.amount_p))):
            proofs.add(f"Tax to date with the invoice {lbl}", "property_tax",
                       {"year": YEAR, "employment_income_p": salary, "property_profit_p": profit, "finance_costs_p": cl["finance_costs_p"]},
                       {"extra_tax_p": t.extra_tax_p, "finance_credit_p": t.finance_credit_p, "tax_employment_only_p": t.tax_employment_only_p,
                        "tax_total_before_credit_p": t.tax_total_before_credit_p, "personal_allowance_p": t.personal_allowance_p})
        under = right.extra_tax_p - wrong.extra_tax_p
        proofs.add("Tax understated if booked as a repair", "difference", {"a_p": right.extra_tax_p, "b_p": wrong.extra_tax_p}, {"diff_p": under})
        if certify:
            proofs.run()
        inv = pack / "clients/carter/repairs/PLA-2611_PlumbLineArchitects_2026-11-09.pdf"
        ev = list(x.evidence)
        if inv.exists():
            for pi, lines in enumerate(pages(inv), start=1):
                for li, t in enumerate(lines, start=1):
                    if re.search(r"loft conversion", t, re.I):
                        ev.append(Evidence(str(inv.relative_to(pack)), f"page {pi}, line {li}", t))
        reply = pack / "this-week/carter/email/2026-12-01_1015_helen_re_query_list.eml"
        if include_this_week and reply.exists():
            ev.append(Evidence(str(reply.relative_to(pack)), "email 01/12/2026 10:15, point 2", "I put it under repairs (measured survey and planning drawings for the Flat 3 loft conversion)"))
        events.append(Event(
            kind="anomaly", client="carter", audience="accountant", severity=Severity.NORMAL, exposure_p=under,
            title=f"{fmt_p(x.amount_p)} architect's fee is capital, not a repair",
            body=(f"Helen paid Plumb Line Architects {fmt_p(x.amount_p)} for a survey and planning drawings for a new loft conversion above Flat 3, "
                  f"and has put it under repairs. Building a new loft is an improvement, so this is capital: it can't be deducted from rent "
                  f"(it may count towards Capital Gains Tax later). Booked as a repair it would understate her tax by {fmt_p(under)}. "
                  f"I've kept it out of the figures."),
            evidence=ev, requires_confirmation=_strict(),
            proposed_action="Keep it out of her rental expenses and tell Helen why." if _strict() else "",
            certificate_ids=proofs.ids(),
            data={"dedupe_key": "carter-capital-PLA-2611", "action": "send_client_message",
                  "client_message": ("Hi Helen, quick one on the £1,800 to Plumb Line Architects: because it's for the new loft conversion it's "
                                     "an improvement, so it can't go under repairs against your rent. Keep every loft invoice together - it can count "
                                     "towards Capital Gains Tax when you sell."),
                  "proofs": proofs.summary()},
        ))

    # 3. Agent fee check: 12% + VAT on rent collected, per flat
    proofs = Proofs()
    overcharges = []
    for st in led.books.statements:
        rents = {l.flat: l.amount_p for l in st.lines if l.kind == "rent"}
        for l in st.lines:
            if l.kind != "mgmt_fee" or l.flat not in rents:
                continue
            fee, vat, total = uk_tax.letting_fee(rents[l.flat])
            proofs.add(f"{st.number} {l.flat} fee should be 12% + VAT of {fmt_p(rents[l.flat])}", "letting_fee",
                       {"rent_p": rents[l.flat], "rate_bp": 1200, "vat_bp": 2000}, {"fee_p": fee, "vat_p": vat, "total_p": total})
            if -l.amount_p != total:
                refund = next((r for s2 in led.books.statements for r in s2.lines if r.kind == "fee_adjustment" and r.flat == l.flat and s2.payout_date > st.payout_date), None)
                overcharges.append((st, l, total, refund))
    if certify:
        proofs.run()
    for st, l, total, refund in overcharges:
        over = -l.amount_p - total
        refunded = refund is not None and refund.amount_p == over
        ev = [l.evidence()] + ([refund.evidence()] if refund else [])
        events.append(Event(
            kind="anomaly", client="carter", audience="accountant", severity=Severity.LOW if refunded else Severity.NORMAL, exposure_p=0 if refunded else over,
            title=f"Hollybush overcharged {l.flat} by {fmt_p(over)} in {st.number}" + (" - refunded" if refunded else ""),
            body=(f"{l.flat}'s management fee was {fmt_p(-l.amount_p)}; 12% + VAT of the rent is {fmt_p(total)}. "
                  + (f"Hollybush refunded the {fmt_p(over)} on the next statement, so nothing to do." if refunded else f"Ask Hollybush to refund {fmt_p(over)}.")),
            evidence=ev, certificate_ids=proofs.ids(),
            requires_confirmation=not refunded, proposed_action="" if refunded else "Email Hollybush asking for the refund.",
            data={"dedupe_key": f"carter-fee-{st.number}-{l.flat}", "proofs": proofs.summary()},
        ))

    # 4. Payout with no statement (resolves itself when the statement arrives in this-week/)
    for c in led.unexplained_credits:
        events.append(Event(
            kind="chase", client="carter", audience="accountant", severity=Severity.NORMAL,
            title=f"No statement yet for Hollybush's {fmt_p(c.amount_p)} payout on {c.date:%d %b}",
            body="I can't split it into rent, fees and repairs until Hollybush sends the statement, so Q3 is incomplete.",
            evidence=[c.evidence()], requires_confirmation=_strict(),
            proposed_action="Ask Helen to chase Hollybush for the statement." if _strict() else "",
            data={"dedupe_key": f"carter-missing-statement-{c.date.isoformat()}", "action": "send_client_message",
                  "client_message": f"Hi Helen, could you ask Hollybush for the statement behind their {fmt_p(c.amount_p)} payment on {c.date:%d %B}? Thanks!"},
        ))
    return events


# ----------------------------------------------------------------------------- Chase


QUERY_SOURCE = "clients/carter/email/2026-11-30_1130_tom_query_list.eml"


def chase(include_this_week: bool = True) -> dict[str, Any]:
    """Tom's three questions, what Helen's replies cleared, and the one message still needed."""
    pack = config.settings.pack_dir
    led = build_ledger(include_this_week)
    tr = _transcript(pack) if include_this_week else None
    reply = pack / "this-week/carter/email/2026-12-01_1015_helen_re_query_list.eml"
    reply_ok = include_this_week and reply.exists()
    nov = next((s for s in led.books.statements if s.number == "HBL-2026-11-27CR"), None)
    items = [
        {"n": 1, "question": "Hollybush's October statement shows £2,480.77 on Flat 2 as 'Tenant funds released': what is it?",
         "status": "answered" if tr else "open",
         "answer": "Marcus Bello's deposit; Helen moved it to her savings (voice note 3 Dec)." if tr else "",
         "evidence": [tr[1].to_dict()] if tr else [],
         "follow_up": "Deposit not income - but it must be protected. Escalated to Fiona." if tr else ""},
        {"n": 2, "question": "£1,800 to PLUMB LINE ARCH on 12 November?",
         "status": "answered" if reply_ok else "open",
         "answer": "Architect's survey and planning drawings for the Flat 3 loft conversion; Helen put it under repairs (email 1 Dec)." if reply_ok else "",
         "evidence": [{"file": str(reply.relative_to(pack)), "locator": "email 01/12/2026, point 2", "excerpt": "the architect for the loft plans, I put it under repairs"}] if reply_ok else [],
         "follow_up": "Capital, not a repair. Sent to Fiona to confirm the treatment." if reply_ok else ""},
        {"n": 3, "question": "We haven't had November's statement: could you chase Hollybush?",
         "status": "cleared" if nov else ("answered" if reply_ok else "open"),
         "answer": (f"Statement {nov.number} arrived (issued {nov.issued:%d %b}) and reconciles to the {fmt_p(nov.remitted_p)} bank credit." if nov
                    else "Helen chased; Hollybush says it's coming this week." if reply_ok else ""),
         "evidence": ([{"file": nov.source, "locator": f"page {nov.remitted_loc[0]}, line {nov.remitted_loc[1]}", "excerpt": f"Net amount remitted {fmt_p(nov.remitted_p)}"}] if nov else []),
         "follow_up": ""},
    ]
    still_open = [
        {"question": "Which scheme is Marcus's deposit protected with? Please send the certificate.", "why": "Deposit protection deadline has passed; Fiona must confirm."},
        {"question": "How much is in your tax pot now?", "why": "So the set-aside figure accounts for what you've already saved."},
        {"question": "Any other income this year - a pay rise, bonus or savings interest?", "why": "It decides the rate on your rental profit."},
    ]
    message = ("Hi Helen, it's Keane & Keith. Thanks for the replies - November's statement is in and matches the bank. Three quick things:\n"
               + "\n".join(f"{i}. {q['question']}" for i, q in enumerate(still_open, 1))
               + "\nReply here or send a voice note, whichever's easier.")
    return {"client": "carter", "route": "chase", "source": QUERY_SOURCE, "items": items, "still_open": still_open,
            "draft_message": message, "cleared": sum(1 for i in items if i["status"] in ("answered", "cleared")), "total": len(items)}
