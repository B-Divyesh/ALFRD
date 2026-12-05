"""The planner: scenario -> the rules that apply -> one Lean batch -> a plain answer.

    plan("hughes")                      # what Sam should put aside, and why
    plan("carter", {"other_income_p": 45_000_00})   # the same plan under a what-if

Every figure in the answer comes out of a rule in the catalogue and is proved in the same Lean run.
The planner knows no client: it reads the scenario, asks each rule whether it applies, and adds up
what is due.
"""
from __future__ import annotations

from datetime import date
from typing import Any

from alfie.engine.pdftext import fmt_p
from alfie.engine.proofs import Proofs
from alfie.rules import uk_tax
from alfie.tax import catalogue, scenario as scenario_mod
from alfie.tax.scenario import Scenario

WINDOW_DAYS = 60   # payments within this many days of the first one are saved for together


def apply_overrides(s: Scenario, o: dict[str, Any] | None) -> list[str]:
    """Change the scenario for a what-if. Returns a plain description of each change."""
    notes: list[str] = []
    if not o:
        return notes

    def scale(amount: int, bp: int) -> int:
        return (abs(amount) * abs(bp) // 10000) * (1 if bp >= 0 else -1) * (1 if amount >= 0 else -1)

    if "other_income_p" in o:
        s.other_income_p = max(0, int(o["other_income_p"]))
        notes.append(f"other income of {fmt_p(s.other_income_p)} a year")
    if "other_income_delta_p" in o:
        s.other_income_p = max(0, s.other_income_p + int(o["other_income_delta_p"]))
        notes.append(f"other income changed by {fmt_p(int(o['other_income_delta_p']))} to {fmt_p(s.other_income_p)}")
    if "income_delta_bp" in o:
        d = scale(s.income_p, int(o["income_delta_bp"]))
        s.income_p += d
        s.profit_p += d
        notes.append(f"income changed by {int(o['income_delta_bp']) / 100:g}% ({fmt_p(d)})")
    if "expenses_delta_bp" in o:
        d = scale(s.expenses_p, int(o["expenses_delta_bp"]))
        s.expenses_p += d
        s.profit_p -= d
        notes.append(f"costs changed by {int(o['expenses_delta_bp']) / 100:g}% ({fmt_p(d)})")
    if "profit_delta_bp" in o:
        d = scale(s.profit_p, int(o["profit_delta_bp"]))
        s.profit_p += d
        notes.append(f"profit changed by {int(o['profit_delta_bp']) / 100:g}% ({fmt_p(d)})")
    if "finance_delta_bp" in o:
        d = scale(s.finance_costs_p, int(o["finance_delta_bp"]))
        s.finance_costs_p += d
        notes.append(f"finance costs changed by {int(o['finance_delta_bp']) / 100:g}% ({fmt_p(d)})")
    if "profit_p" in o:
        s.profit_p = int(o["profit_p"])
        notes.append(f"profit of {fmt_p(s.profit_p)}")
    return notes


def _lower(label: str) -> str:
    """'First payment on account' -> 'first payment on account'; 'VAT return' stays as it is."""
    return label if label[:2].isupper() else label[0].lower() + label[1:]


def _months_until(today: date, by: date) -> int:
    return max(1, (by.year - today.year) * 12 + (by.month - today.month) + 1)


def plan(client: str, overrides: dict[str, Any] | None = None, certify: bool = True) -> dict[str, Any]:
    proofs = Proofs()
    s = scenario_mod.from_client(client, proofs=proofs)
    changes = apply_overrides(s, overrides)
    applied, due, assumptions, unknowns = [], [], list(s.assumptions), list(s.unknowns)
    headline: dict[str, Any] | None = None
    for rule in catalogue.RULES:
        if not rule.applies(s):
            continue
        res = rule.run(s)
        for label, kind, inputs, outputs in res.claims:
            proofs.add(f"{rule.id}: {label}", kind, inputs, outputs)
        applied.append({"id": rule.id, "title": rule.title, "explanation": res.explanation, "summary": res.summary or res.explanation,
                        "figures": res.figures, "source_url": res.source_url})
        due.extend(res.due)
        assumptions.extend(a for a in res.assumptions if a not in assumptions)
        unknowns.extend(u for u in res.unknowns if u not in unknowns)
        if res.headline_tax_p is not None and headline is None:
            headline = {"rule": rule.id, "label": "this year's estimated tax", "amount_p": res.headline_tax_p}
    due.sort(key=lambda d: (d[0], d[1]))
    upcoming = [d for d in due if d[0] >= s.today]
    set_aside: dict[str, Any] = {"total_p": 0, "per_month_p": 0, "months": 0, "by": "", "items": []}
    if upcoming:
        first = upcoming[0][0]
        window = [d for d in upcoming if (d[0] - first).days <= WINDOW_DAYS]
        by = window[-1][0]
        total = sum(d[2] for d in window)
        months = _months_until(s.today, by)
        per_month = uk_tax.split_each(total, months)
        proofs.add("set_aside: total of the payments coming up", "sum", {"label": "set aside", "items_p": [d[2] for d in window]}, {"total_p": total})
        proofs.add(f"set_aside: a month for {months} month(s)", "split", {"total_p": total, "parts": months}, {"each_p": per_month})
        set_aside = {"total_p": total, "per_month_p": per_month, "months": months, "by": by.isoformat(),
                     "items": [{"date": d[0].isoformat(), "label": d[1], "amount_p": d[2]} for d in window]}
    if certify:
        proofs.run()
    first_name = s.person.split()[0]
    sentences: list[str] = []
    if set_aside["total_p"]:
        by = date.fromisoformat(set_aside["by"])
        n = set_aside["months"]
        sentences.append(f"{first_name}, put aside {fmt_p(set_aside['total_p'])} by {by:%-d %B %Y} - about {fmt_p(set_aside['per_month_p'])} a month for the next "
                         f"{'month' if n == 1 else f'{n} months'}.")
        parts = [f"{fmt_p(i['amount_p'])} for the {_lower(i['label'])}" for i in set_aside["items"]]
        sentences.append("That is " + (parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]) + ".")
    else:
        sentences.append(f"{first_name}, nothing I can see falls due in the next few months.")
    for a in applied:
        if a["id"] in ("landlord_income_tax", "sole_trader_income_tax", "company_corporation_tax", "vat_registration_watch"):
            sentences.append(a["summary"])
    later = [d for d in upcoming if set_aside["by"] and d[0] > date.fromisoformat(set_aside["by"])]
    if later and f"{later[0][0]:%-d %B %Y}" not in " ".join(sentences):   # not when a rule has already said it
        sentences.append(f"After that, {fmt_p(later[0][2])} for the {_lower(later[0][1])} is due on {later[0][0]:%-d %B %Y}.")
    if changes:
        sentences.insert(0, "With " + " and ".join(changes) + ":")
    return {
        "client": client, "person": s.person, "business": s.business, "entity": s.entity, "scenario": s.facts(),
        "what_if": changes, "rules_applied": applied, "headline": headline,
        "due": [{"date": d[0].isoformat(), "label": d[1], "amount_p": d[2]} for d in due],
        "set_aside": set_aside, "answer": " ".join(sentences), "assumptions": assumptions, "cannot_tell": unknowns,
        "ledger": ({k: s.ledger[k] for k in ("period", "lines", "income_p", "costs_p", "profit_p", "by_rule", "unclassified_p")} if s.ledger else None),
        "proofs": proofs.summary() if certify else None, "certificate_ids": proofs.ids() if certify else [],
        "review": "Fiona checks estimates before you rely on them.",
    }
