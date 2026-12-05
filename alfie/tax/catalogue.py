"""The rule catalogue: every tax rule Alfie can apply, each one a small function over a Scenario.

A rule says when it applies, runs the arithmetic through the Python mirror of the Lean definitions
(alfie/rules/uk_tax.py <-> lean/Alfie/Basic.lean), and returns the figures together with the claims
that the planner sends to the Lean kernel. No rule knows a client by name: the scenario decides which
rules fire. Adding a rule here (and its definition in Lean) is all it takes to cover a new situation.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable

from alfie.engine.pdftext import fmt_p
from alfie.rules import uk_tax
from alfie.tax.scenario import YEAR, Scenario

Claim = tuple[str, str, dict[str, Any], dict[str, Any]]  # (label, kind, inputs, outputs)

JAN_2027, JUL_2027, JAN_2028 = date(2027, 1, 31), date(2027, 7, 31), date(2028, 1, 31)


@dataclass
class RuleResult:
    figures: dict[str, Any] = field(default_factory=dict)
    claims: list[Claim] = field(default_factory=list)
    explanation: str = ""
    due: list[tuple[date, str, int]] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    source_url: str = ""
    headline_tax_p: int | None = None   # this year's estimated tax from this rule (what-ifs compare it)
    summary: str = ""                   # one short sentence for the answer (the explanation is used when empty)


@dataclass
class Rule:
    id: str
    title: str
    who: str
    inputs: list[str]
    source_url: str
    applies: Callable[[Scenario], bool]
    run: Callable[[Scenario], RuleResult]


def _payments_on_account(s: Scenario, r: RuleResult) -> int | None:
    """Last year's bill fixes this year's payments on account. Returns each instalment, or None if unknown."""
    if s.prev_liability_p is None:
        r.unknowns.append("the payments on account for this year (they depend on last year's bill, which I don't have)")
        return None
    required, each = uk_tax.payments_on_account(s.prev_liability_p, s.prev_at_source_p)
    r.claims.append(("Payments on account from last year's bill", "payments_on_account",
                     {"prev_liability_p": s.prev_liability_p, "prev_at_source_p": s.prev_at_source_p}, {"required": required, "each_p": each}))
    r.figures.update(payments_on_account_required=required, payment_on_account_each_p=each)
    if s.prev_poa_each_p is not None and required and s.prev_poa_each_p != each:
        r.unknowns.append(f"last year's computation shows {fmt_p(s.prev_poa_each_p)} for each payment on account but the rule gives {fmt_p(each)}: Fiona should check")
    if s.prev_balancing_p:
        r.due.append((JAN_2027, "Balancing payment for 2025-26", s.prev_balancing_p))
        r.figures["balancing_2025_26_p"] = s.prev_balancing_p
    if required:
        r.due.append((JAN_2027, "First payment on account for 2026-27", each))
        r.due.append((JUL_2027, "Second payment on account for 2026-27", each))
    return each if required else 0


# ----------------------------------------------------------------------------- individual landlord


def _landlord(s: Scenario) -> RuleResult:
    r = RuleResult(source_url=uk_tax.URL_FINANCE_COSTS)
    pt = uk_tax.property_tax(YEAR, s.other_income_p, max(0, s.profit_p), s.finance_costs_p)
    r.claims.append(("This year's tax on the rental profit", "property_tax",
                     {"year": YEAR, "employment_income_p": s.other_income_p, "property_profit_p": max(0, s.profit_p), "finance_costs_p": s.finance_costs_p},
                     {"extra_tax_p": pt.extra_tax_p, "finance_credit_p": pt.finance_credit_p, "tax_employment_only_p": pt.tax_employment_only_p,
                      "tax_total_before_credit_p": pt.tax_total_before_credit_p, "personal_allowance_p": pt.personal_allowance_p}))
    r.figures.update(rental_profit_p=max(0, s.profit_p), other_income_p=s.other_income_p, finance_costs_p=s.finance_costs_p,
                     finance_credit_p=pt.finance_credit_p, tax_on_rental_profit_p=pt.extra_tax_p)
    r.headline_tax_p = pt.extra_tax_p
    each = _payments_on_account(s, r)
    if each:
        later = pt.extra_tax_p - 2 * each
        r.claims.append(("Balancing payment next January = this year's tax - payments on account", "difference",
                         {"a_p": pt.extra_tax_p, "b_p": 2 * each}, {"diff_p": later}))
        r.figures["estimated_balancing_jan_2028_p"] = later
        if later > 0:
            r.due.append((JAN_2028, "Estimated balancing payment for 2026-27", later))
    r.explanation = (f"Rental profit of {fmt_p(max(0, s.profit_p))} sits on top of {fmt_p(s.other_income_p)} of other income. Mortgage interest of "
                     f"{fmt_p(s.finance_costs_p)} does not come off the profit; it earns a credit of {fmt_p(pt.finance_credit_p)}. "
                     f"That makes about {fmt_p(pt.extra_tax_p)} of tax on the rental profit this year.")
    return r


# ----------------------------------------------------------------------------- sole trader


def _sole_trader(s: Scenario) -> RuleResult:
    r = RuleResult(source_url=uk_tax.URL_CLASS4)
    profit = max(0, s.profit_p)
    annual = uk_tax.annualise(profit, s.period_months)
    r.claims.append((f"A year at this rate ({s.period_months} months of profit x 12 / {s.period_months})", "annualise",
                     {"amount_p": profit, "months": s.period_months}, {"annual_p": annual}))
    with_, without = uk_tax.income_tax(YEAR, s.other_income_p + annual), uk_tax.income_tax(YEAR, s.other_income_p)
    r.claims.append(("Income Tax with the trading profit", "income_tax", {"year": YEAR, "total_income_p": s.other_income_p + annual}, {"tax_p": with_}))
    r.claims.append(("Income Tax without it", "income_tax", {"year": YEAR, "total_income_p": s.other_income_p}, {"tax_p": without}))
    income_tax = with_ - without
    r.claims.append(("Income Tax caused by the trading profit", "difference", {"a_p": with_, "b_p": without}, {"diff_p": income_tax}))
    nic = uk_tax.class4_nic(YEAR, annual)
    r.claims.append(("Class 4 National Insurance on the profit", "class4_nic", {"year": YEAR, "profit_p": annual}, {"nic_p": nic}))
    total = income_tax + nic
    r.claims.append(("Income Tax + Class 4 National Insurance", "sum", {"label": "tax and NI", "items_p": [income_tax, nic]}, {"total_p": total}))
    r.figures.update(profit_this_period_p=profit, annual_profit_at_this_rate_p=annual, income_tax_p=income_tax, class4_nic_p=nic,
                     tax_and_ni_this_year_p=total)
    r.headline_tax_p = total
    cis_note = ""
    if s.cis_statements:
        for c in s.cis_statements:
            expect = uk_tax.cis_deduction(c["liable_p"], c["rate_bp"])
            r.claims.append((f"CIS deduction on {c['file'].rsplit('/', 1)[-1]}", "cis_deduction",
                             {"labour_p": c["liable_p"], "rate_bp": c["rate_bp"]}, {"deduction_p": expect}))
            if expect != c["deducted_p"]:
                r.unknowns.append(f"the contractor deducted {fmt_p(c['deducted_p'])} on {c['file'].rsplit('/', 1)[-1]} but the rule gives {fmt_p(expect)}")
        r.claims.append(("CIS already deducted (statements held)", "sum", {"label": "CIS", "items_p": [c["deducted_p"] for c in s.cis_statements]},
                         {"total_p": s.cis_suffered_p}))
        left = total - s.cis_suffered_p
        r.claims.append(("Left to pay after the CIS already deducted", "difference", {"a_p": total, "b_p": s.cis_suffered_p}, {"diff_p": left}))
        r.figures.update(cis_already_deducted_p=s.cis_suffered_p, left_after_cis_p=left)
        r.unknowns.append(f"CIS deducted outside the {len(s.cis_statements)} statement(s) I hold: every deduction this year comes off the bill")
        r.assumptions.append("Money from contractors is counted as it reached the bank, after their CIS deduction; I have not added the deduction back to profit.")
        cis_note = (f" Contractors have already taken {fmt_p(s.cis_suffered_p)} off under the Construction Industry Scheme on the statements I hold, "
                    f"which leaves {fmt_p(left)}.")
    _payments_on_account(s, r)
    r.assumptions.append(f"The rest of the year looks like these {s.period_months} months (profit of {fmt_p(profit)} becomes {fmt_p(annual)} a year).")
    r.explanation = (f"Profit of {fmt_p(profit)} in {s.period_months} months is {fmt_p(annual)} a year at this rate. On that, Income Tax is about "
                     f"{fmt_p(income_tax)} and Class 4 National Insurance about {fmt_p(nic)}: {fmt_p(total)} for the year.{cis_note}")
    return r


# ----------------------------------------------------------------------------- limited company


def _year_end_dates(year_end: str, today: date) -> tuple[date, date] | None:
    m = re.match(r"(\d{1,2}) ([A-Za-z]+)", year_end or "")
    if not m:
        return None
    month = list(calendar.month_name).index(m.group(2).capitalize()) if m.group(2).capitalize() in calendar.month_name else 0
    if not month:
        return None
    ye = date(today.year, month, int(m.group(1)))
    if ye < today:
        ye = date(today.year + 1, month, int(m.group(1)))
    y, mo = ye.year + (ye.month + 9 - 1) // 12, (ye.month + 9 - 1) % 12 + 1
    day = min(ye.day, calendar.monthrange(y, mo)[1])
    nine_months = date(y, mo, day)
    due = date.fromordinal(nine_months.toordinal() + 1)   # nine months and one day after the year end
    return ye, due


def _company(s: Scenario) -> RuleResult:
    r = RuleResult(source_url=uk_tax.URL_CORPORATION_TAX)
    profit = max(0, s.profit_p)
    annual = uk_tax.annualise(profit, s.period_months)
    r.claims.append((f"A year at this rate ({s.period_months} months x 12 / {s.period_months})", "annualise",
                     {"amount_p": profit, "months": s.period_months}, {"annual_p": annual}))
    ct = uk_tax.corporation_tax(annual)
    r.claims.append(("Corporation Tax on a year at this rate", "corporation_tax", {"profit_p": annual}, {"tax_p": ct}))
    r.figures.update(profit_this_period_p=s.profit_p, annual_profit_at_this_rate_p=annual, corporation_tax_p=ct)
    r.headline_tax_p = ct
    dates = _year_end_dates(s.year_end, s.today)
    when = ""
    if dates and ct > 0:
        r.due.append((dates[1], f"Corporation Tax for the year to {dates[0]:%-d %B %Y} (estimate)", ct))
        when = f", due {dates[1]:%-d %B %Y}"
        r.figures["year_end"] = dates[0].isoformat()
    elif not dates:
        r.unknowns.append("the company's year end, so I can't give the Corporation Tax due date")
    r.assumptions.append(f"The rest of the year looks like these {s.period_months} months, and bank movements stand in for accounting profit.")
    if s.profit_p <= 0:
        r.explanation = ("On what moved through the bank in these three months the company did not make a profit, so there is no Corporation Tax to "
                         "estimate on this view. The accounts may still show a profit.")
    else:
        r.explanation = (f"On bank movements, {fmt_p(profit)} of profit in {s.period_months} months is {fmt_p(annual)} a year. Corporation Tax on that is about "
                         f"{fmt_p(ct)}{when}. This is an estimate from bank movements, not the accounting profit the tax is really charged on.")
    return r


# ----------------------------------------------------------------------------- VAT


def _vat_quarter(s: Scenario) -> RuleResult:
    r = RuleResult(source_url="https://www.gov.uk/guidance/how-to-fill-in-and-submit-your-vat-return-vat-notice-70012")
    nxt = s.vat_next or {}
    due = date.fromisoformat(nxt["due"])
    start, end = date.fromisoformat(nxt["start"]), date.fromisoformat(nxt["end"])
    r.figures.update(vat_period=f"{start:%-d %B %Y} to {end:%-d %B %Y}", vat_due_date=due.isoformat())
    guide = ""
    if s.vat_last_liability_p:
        r.figures["last_vat_bill_p"] = s.vat_last_liability_p
        r.due.append((due, "VAT return (guide: last quarter's bill)", s.vat_last_liability_p))
        r.assumptions.append(f"This quarter's VAT is about the same as last quarter's {fmt_p(s.vat_last_liability_p)} (HMRC's record). It is a guide, not a calculation.")
        guide = f" Last quarter's bill was {fmt_p(s.vat_last_liability_p)}, which I use as a guide."
    r.unknowns.append("this quarter's actual VAT: it needs the sales and purchase invoices (and, for building work, which jobs are reverse charge); the bank lines alone can't support it")
    r.explanation = f"The VAT return for {start:%-d %B} to {end:%-d %B %Y} is due by {due:%-d %B %Y}.{guide}"
    return r


def _vat_watch(s: Scenario) -> RuleResult:
    r = RuleResult(source_url=uk_tax.URL_VAT_REGISTER)
    parts = []
    if s.prev_turnover_p is not None:
        over, room = uk_tax.vat_threshold(s.prev_turnover_p)
        r.claims.append(("Last year's turnover against the £90,000 threshold", "vat_threshold", {"turnover_p": s.prev_turnover_p}, {"over": over, "headroom_p": room}))
        r.figures.update(turnover_last_year_p=s.prev_turnover_p, headroom_last_year_p=room)
        parts.append(f"Last year's turnover was {fmt_p(s.prev_turnover_p)}, {fmt_p(room)} under the £90,000 VAT threshold." if not over
                     else f"Last year's turnover was {fmt_p(s.prev_turnover_p)}, already over the £90,000 VAT threshold.")
    run_rate = uk_tax.annualise(s.income_p, s.period_months)
    r.claims.append((f"Sales at this rate for a year ({s.period_months} months x 12 / {s.period_months})", "annualise",
                     {"amount_p": s.income_p, "months": s.period_months}, {"annual_p": run_rate}))
    over2, room2 = uk_tax.vat_threshold(run_rate)
    r.claims.append(("A year at this rate against the £90,000 threshold", "vat_threshold", {"turnover_p": run_rate}, {"over": over2, "headroom_p": room2}))
    r.figures.update(sales_this_period_p=s.income_p, sales_at_this_rate_p=run_rate, over_threshold_at_this_rate=over2, headroom_at_this_rate_p=room2)
    parts.append(f"Sales banked in these {s.period_months} months were {fmt_p(s.income_p)}, which is {fmt_p(run_rate)} a year at this rate: "
                 + ("over the threshold, so registration is likely to be needed soon." if over2 else f"{fmt_p(room2)} under the threshold."))
    r.unknowns.append("the rolling 12-month turnover month by month (the test HMRC applies): I have last year's total and this quarter only")
    r.explanation = " ".join(parts) + " You must register within 30 days of the end of the month in which the rolling 12 months pass £90,000."
    r.summary = (f"Sales are running at {fmt_p(run_rate)} a year, over the VAT registration threshold, so you may need to register soon." if over2
                 else f"Sales are running at {fmt_p(run_rate)} a year, {fmt_p(room2)} under the VAT registration threshold.")
    return r


RULES: list[Rule] = [
    Rule("landlord_income_tax", "Income Tax on rental profit, with the mortgage-interest credit and payments on account",
         "An individual landlord", ["other income", "rental profit", "finance costs", "last year's liability and tax at source"],
         uk_tax.URL_FINANCE_COSTS, lambda s: s.entity == "individual_landlord", _landlord),
    Rule("sole_trader_income_tax", "Income Tax and Class 4 National Insurance on trading profit, CIS already deducted, payments on account",
         "A sole trader", ["trading profit for the period", "months in the period", "other income", "CIS statements", "last year's liability"],
         uk_tax.URL_CLASS4, lambda s: s.entity == "sole_trader", _sole_trader),
    Rule("company_corporation_tax", "Corporation Tax estimate with marginal relief, and when it is due",
         "A limited company", ["profit for the period", "months in the period", "year end"],
         uk_tax.URL_CORPORATION_TAX, lambda s: s.entity == "limited_company", _company),
    Rule("vat_quarter", "The next VAT return: period, due date and a guide amount",
         "Anyone registered for VAT", ["HMRC's VAT obligations", "last quarter's liability"],
         uk_tax.URL_VAT_RATES, lambda s: s.vat_registered and bool(s.vat_next), _vat_quarter),
    Rule("vat_registration_watch", "How close turnover is to the £90,000 VAT registration threshold",
         "A sole trader who is not registered for VAT", ["last year's turnover", "sales this period"],
         uk_tax.URL_VAT_REGISTER, lambda s: s.entity == "sole_trader" and not s.vat_registered, _vat_watch),
]


def catalogue() -> list[dict[str, Any]]:
    out = [{"id": r.id, "title": r.title, "applies_to": r.who, "inputs": r.inputs, "source_url": r.source_url} for r in RULES]
    out.append({"id": "set_aside", "title": "What to put aside each month for the payments coming up", "applies_to": "Everyone with a payment due",
                "inputs": ["every amount with a due date from the rules above"], "source_url": uk_tax.URL_PAYMENTS_ON_ACCOUNT})
    return out
