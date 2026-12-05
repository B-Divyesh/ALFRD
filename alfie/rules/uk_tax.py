"""UK tax rules, in integer pence, mirroring `lean/Alfie/Basic.lean` exactly.

Conventions (identical in Lean and Python, checked by the differential test):

* money is `int` pence; rates are basis points (1 bp = 0.01%);
* `bp(amount, rate) = amount * rate // 10000` - floor, i.e. round down to the
  penny, applied once per band;
* `nsub(a, b) = max(0, a - b)` - Lean's saturating `Nat` subtraction;
* payments on account are `liability // 2` each (an odd penny goes to the
  balancing payment).

The rule table cites GOV.UK; the source of record in this project is the
Keane & Keith pack `reference/rates.md`.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import date, timedelta

# ----------------------------------------------------------------------------- helpers


def bp(amount: int, rate: int) -> int:
    return (amount * rate) // 10000


def nsub(a: int, b: int) -> int:
    return a - b if a > b else 0


def overlap(lo: int, hi: int, a: int, b: int) -> int:
    return nsub(min(hi, b), max(lo, a))


# ----------------------------------------------------------------------------- rule table

URL_INCOME_TAX_RATES = "https://www.gov.uk/income-tax-rates"
URL_RATES_ALLOWANCES = (
    "https://www.gov.uk/government/publications/rates-and-allowances-income-tax/"
    "income-tax-rates-and-allowances-current-and-past"
)
URL_PROPERTY_RATES_NOTE = (
    "https://www.gov.uk/government/publications/changes-to-tax-rates-for-property-savings-and-dividend-income/"
    "change-to-tax-rates-for-property-savings-and-dividend-income-technical-note"
)
URL_FINANCE_COSTS = (
    "https://www.gov.uk/government/publications/restricting-finance-cost-relief-for-individual-landlords/"
    "restricting-finance-cost-relief-for-individual-landlords"
)
URL_MTD_QUARTERLY = "https://www.gov.uk/guidance/use-making-tax-digital-for-income-tax/send-quarterly-updates"
URL_PAYMENTS_ON_ACCOUNT = "https://www.gov.uk/understand-self-assessment-bill/payments-on-account"
URL_DEPOSIT_PROTECTION = "https://www.gov.uk/tenancy-deposit-protection"

#: Pages the rule-change monitor watches (GOV.UK Content API).
WATCHED_SOURCES: tuple[str, ...] = (
    URL_INCOME_TAX_RATES,
    URL_RATES_ALLOWANCES,
    URL_PROPERTY_RATES_NOTE,
    URL_FINANCE_COSTS,
    URL_MTD_QUARTERLY,
    URL_PAYMENTS_ON_ACCOUNT,
    URL_DEPOSIT_PROTECTION,
)


@dataclass(frozen=True)
class TaxYear:
    name: str
    effective_from: date
    effective_to: date
    personal_allowance_p: int
    pa_taper_threshold_p: int
    basic_band_p: int
    additional_threshold_p: int
    basic_bp: int
    higher_bp: int
    additional_bp: int
    property_basic_bp: int
    property_higher_bp: int
    property_additional_bp: int
    finance_credit_bp: int
    lean_name: str
    source_urls: tuple[str, ...]

    def lean_literal(self) -> str:
        """The Lean structure literal for this table (used to prove Lean's table equals ours)."""
        return (
            "{ pa := %d, taperThreshold := %d, basicBand := %d, additionalThreshold := %d, "
            "basicBp := %d, higherBp := %d, additionalBp := %d, "
            "propBasicBp := %d, propHigherBp := %d, propAdditionalBp := %d, creditBp := %d }"
            % (
                self.personal_allowance_p, self.pa_taper_threshold_p, self.basic_band_p,
                self.additional_threshold_p, self.basic_bp, self.higher_bp, self.additional_bp,
                self.property_basic_bp, self.property_higher_bp, self.property_additional_bp,
                self.finance_credit_bp,
            )
        )


_COMMON = dict(
    personal_allowance_p=12_570_00,
    pa_taper_threshold_p=100_000_00,
    basic_band_p=37_700_00,
    additional_threshold_p=125_140_00,
    basic_bp=2000,
    higher_bp=4000,
    additional_bp=4500,
)

TAX_YEARS: dict[str, TaxYear] = {
    "2026-27": TaxYear(
        name="2026-27", effective_from=date(2026, 4, 6), effective_to=date(2027, 4, 5),
        property_basic_bp=2000, property_higher_bp=4000, property_additional_bp=4500,
        finance_credit_bp=2000, lean_name="y2026_27",
        source_urls=(URL_INCOME_TAX_RATES, URL_RATES_ALLOWANCES, URL_FINANCE_COSTS),
        **_COMMON,
    ),
    "2027-28": TaxYear(
        name="2027-28", effective_from=date(2027, 4, 6), effective_to=date(2028, 4, 5),
        property_basic_bp=2200, property_higher_bp=4200, property_additional_bp=4700,
        finance_credit_bp=2200, lean_name="y2027_28",
        source_urls=(URL_PROPERTY_RATES_NOTE, URL_FINANCE_COSTS),
        **_COMMON,
    ),
}


def _table_json() -> str:
    def enc(o):
        if isinstance(o, date):
            return o.isoformat()
        raise TypeError(o)

    return json.dumps({k: asdict(v) for k, v in sorted(TAX_YEARS.items())}, default=enc, sort_keys=True)


RULES_VERSION: str = hashlib.sha256(_table_json().encode()).hexdigest()[:16]


def tax_year_for(d: date) -> str:
    start = d.year if (d.month, d.day) >= (4, 6) else d.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def _ty(year: str) -> TaxYear:
    try:
        return TAX_YEARS[year]
    except KeyError:
        raise ValueError(f"no rule table for tax year {year!r}; known: {sorted(TAX_YEARS)}") from None


# ----------------------------------------------------------------------------- income tax


def personal_allowance(year: str, adjusted_net_income_p: int) -> int:
    ty = _ty(year)
    return nsub(ty.personal_allowance_p, nsub(adjusted_net_income_p, ty.pa_taper_threshold_p) // 2)


def _slice(ty: TaxYear, rb: int, rh: int, ra: int, lo: int, hi: int) -> tuple[int, int, int, int, int, int]:
    b = overlap(lo, hi, 0, ty.basic_band_p)
    h = overlap(lo, hi, ty.basic_band_p, ty.additional_threshold_p)
    a = nsub(hi, max(lo, ty.additional_threshold_p))
    return b, bp(b, rb), h, bp(h, rh), a, bp(a, ra)


def _slice_total(s: tuple[int, int, int, int, int, int]) -> int:
    return s[1] + s[3] + s[5]


def income_tax(year: str, total_income_p: int) -> int:
    """Income Tax on non-savings, non-property income (e.g. employment)."""
    ty = _ty(year)
    _check_nat(total_income_p=total_income_p)
    pa = personal_allowance(year, total_income_p)
    return _slice_total(_slice(ty, ty.basic_bp, ty.higher_bp, ty.additional_bp, 0, nsub(total_income_p, pa)))


@dataclass(frozen=True)
class PropertyTax:
    year: str
    employment_income_p: int
    property_profit_p: int
    finance_costs_p: int
    personal_allowance_p: int
    tax_employment_only_p: int
    tax_total_before_credit_p: int
    finance_credit_p: int
    extra_tax_p: int
    bands: tuple[tuple[str, int, int], ...]  # (band, slice of property profit in pence, tax in pence)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["bands"] = [list(b) for b in self.bands]
        return d


def finance_credit(year: str, employment_income_p: int, property_profit_p: int, finance_costs_p: int) -> int:
    ty = _ty(year)
    total = employment_income_p + property_profit_p
    base = min(finance_costs_p, min(property_profit_p, nsub(total, personal_allowance(year, total))))
    return bp(base, ty.finance_credit_bp)


def property_tax(year: str, employment_income_p: int, property_profit_p: int, finance_costs_p: int) -> PropertyTax:
    """Extra Income Tax caused by property profit stacked on employment income,
    after the Section 24 finance-cost credit (never below zero)."""
    _check_nat(employment_income_p=employment_income_p, property_profit_p=property_profit_p,
               finance_costs_p=finance_costs_p)
    ty = _ty(year)
    emp, prop = employment_income_p, property_profit_p
    pa = personal_allowance(year, emp + prop)
    emp_taxable = nsub(emp, pa)
    prop_taxable = nsub(prop, nsub(pa, emp))
    emp_slice = _slice(ty, ty.basic_bp, ty.higher_bp, ty.additional_bp, 0, emp_taxable)
    prop_slice = _slice(ty, ty.property_basic_bp, ty.property_higher_bp, ty.property_additional_bp,
                        emp_taxable, emp_taxable + prop_taxable)
    before = _slice_total(emp_slice) + _slice_total(prop_slice)
    emp_only = income_tax(year, emp)
    credit = finance_credit(year, emp, prop, finance_costs_p)
    extra = nsub(nsub(before, credit), emp_only)
    return PropertyTax(
        year=year,
        employment_income_p=emp,
        property_profit_p=prop,
        finance_costs_p=finance_costs_p,
        personal_allowance_p=pa,
        tax_employment_only_p=emp_only,
        tax_total_before_credit_p=before,
        finance_credit_p=credit,
        extra_tax_p=extra,
        bands=(
            ("basic", prop_slice[0], prop_slice[1]),
            ("higher", prop_slice[2], prop_slice[3]),
            ("additional", prop_slice[4], prop_slice[5]),
        ),
    )


# ----------------------------------------------------------------------------- other rules


def payments_on_account(prev_liability_p: int, prev_at_source_p: int) -> tuple[bool, int]:
    """(required, each instalment) for next year's payments on account.

    `prev_liability_p` is last year's TOTAL Income Tax liability and
    `prev_at_source_p` the tax deducted at source (PAYE). The Self Assessment
    amount is liability - at source. None are due if that amount is under £1,000
    or more than 80% of the liability was collected at source; otherwise each
    instalment is half the Self Assessment amount, floored to the penny (an odd
    penny goes to the balancing payment). Lean: paymentsOnAccount."""
    _check_nat(prev_liability_p=prev_liability_p, prev_at_source_p=prev_at_source_p)
    sa = nsub(prev_liability_p, prev_at_source_p)
    if sa < 1_000_00:
        return False, 0
    if prev_at_source_p * 100 > prev_liability_p * 80:
        return False, 0
    return True, sa // 2


def letting_fee(rent_p: int, rate_bp: int = 1200, vat_bp: int = 2000) -> tuple[int, int, int]:
    """(fee, VAT on the fee, total), each rounded down to the penny."""
    _check_nat(rent_p=rent_p, rate_bp=rate_bp, vat_bp=vat_bp)
    fee = bp(rent_p, rate_bp)
    vat = bp(fee, vat_bp)
    return fee, vat, fee + vat


DEPOSIT_PROTECTION_DAYS = 30


def deposit_protection_deadline(received: date) -> date:
    return received + timedelta(days=DEPOSIT_PROTECTION_DAYS)


def deposit_penalty_range(deposit_p: int) -> tuple[int, int]:
    _check_nat(deposit_p=deposit_p)
    return deposit_p, 3 * deposit_p


def mtd_quarter(d: date) -> tuple[date, date, date]:
    """(cumulative period start, period end, due date) of the MTD for Income Tax
    standard quarterly update period containing `d` (rates.md section 7)."""
    start_year = int(tax_year_for(d)[:4])
    start = date(start_year, 4, 6)
    periods = [
        (date(start_year, 7, 5), date(start_year, 8, 7)),
        (date(start_year, 10, 5), date(start_year, 11, 7)),
        (date(start_year + 1, 1, 5), date(start_year + 1, 2, 7)),
        (date(start_year + 1, 4, 5), date(start_year + 1, 5, 7)),
    ]
    for end, due in periods:
        if d <= end:
            return start, end, due
    raise AssertionError("unreachable")  # pragma: no cover


RULE_CHANGES: tuple[dict, ...] = (
    {
        "id": "property-rates-2027-28",
        "effective": "2027-04-06",
        "title": "Property income tax rates rise from 6 April 2027",
        "summary": (
            "Property income will be taxed at 22% (basic), 42% (higher) and 47% (additional) "
            "instead of 20%, 40% and 45%."
        ),
        "affects": ["propertyTax", "sliceTax (property rates)"],
        "lean_rules": ["Alfie.y2027_28.propBasicBp", "Alfie.y2027_28.propHigherBp",
                       "Alfie.y2027_28.propAdditionalBp"],
        "encoded_in_lean": True,
        "source_url": URL_PROPERTY_RATES_NOTE,
    },
    {
        "id": "finance-credit-2027-28",
        "effective": "2027-04-06",
        "title": "Mortgage interest credit rises to 22% from 6 April 2027",
        "summary": (
            "The tax credit landlords get for mortgage interest and other finance costs "
            "(Section 24) rises from 20% to 22%, matching the new property basic rate."
        ),
        "affects": ["financeCredit", "propertyTax"],
        "lean_rules": ["Alfie.y2027_28.creditBp"],
        "encoded_in_lean": True,
        "source_url": URL_PROPERTY_RATES_NOTE,
    },
    {
        "id": "mtd-threshold-2027",
        "effective": "2027-04-06",
        "title": "Making Tax Digital threshold drops to £30,000 from April 2027",
        "summary": (
            "Sole traders and landlords with qualifying income over £30,000 (on their 2025-26 return) "
            "must send quarterly updates from April 2027."
        ),
        "affects": ["mtd_mandation"],
        "lean_rules": [],
        "encoded_in_lean": False,
        "source_url": URL_MTD_QUARTERLY,
    },
)


def upcoming_rule_changes(today: date) -> list[dict]:
    """Enacted rule changes that take effect after `today`, soonest first."""
    out = [dict(c) for c in RULE_CHANGES if date.fromisoformat(c["effective"]) > today]
    out.sort(key=lambda c: c["effective"])
    return out


def _check_nat(**kw: int) -> None:
    for k, v in kw.items():
        if not isinstance(v, int) or isinstance(v, bool) or v < 0:
            raise ValueError(f"{k} must be a non-negative integer number of pence/bp, got {v!r}")


def split_each(total_p: int, parts: int) -> int:
    """Equal instalments rounded UP to the penny, so they always cover the total."""
    _check_nat(total_p=total_p, parts=parts)
    if parts == 0:
        raise ValueError("parts must be positive")
    return (total_p + parts - 1) // parts


def weeks_rent(monthly_rent_p: int, weeks: int) -> int:
    """monthly × 12 × weeks / 52, rounded half up to the penny (Lean: weeksRent)."""
    _check_nat(monthly_rent_p=monthly_rent_p, weeks=weeks)
    return (monthly_rent_p * 12 * weeks * 2 + 52) // 104


# ----------------------------------------------------------------------------- business taxes (reference/rates.md sections 2, 3, 4, 6)

URL_CLASS4 = "https://www.gov.uk/self-employed-national-insurance-rates"
URL_CORPORATION_TAX = "https://www.gov.uk/corporation-tax-rates"
URL_VAT_RATES = "https://www.gov.uk/vat-rates"
URL_VAT_REGISTER = "https://www.gov.uk/register-for-vat"
URL_CIS = "https://www.gov.uk/what-you-must-do-as-a-cis-contractor/make-deductions-and-pay-subcontractors"

# Class 4 National Insurance, per tax year: (lower profits limit, upper profits limit, main rate bp, additional rate bp)
CLASS4: dict[str, tuple[int, int, int, int]] = {"2026-27": (12_570_00, 50_270_00, 600, 200)}

CT_SMALL_LIMIT_P = 50_000_00      # profits up to here: small profits rate
CT_MAIN_LIMIT_P = 250_000_00      # profits from here: main rate
CT_SMALL_BP = 1900
CT_MAIN_BP = 2500                 # marginal relief fraction is 3/200

VAT_THRESHOLD_P = 90_000_00       # rolling 12-month taxable turnover


def class4_nic(year: str, profit_p: int) -> int:
    """Class 4 NI on a year's self-employed profit: the main rate between the lower and upper profits limits,
    the additional rate above. Each band is floored to the penny once. Lean: class4Nic."""
    _check_nat(profit_p=profit_p)
    if year not in CLASS4:
        raise ValueError(f"no Class 4 table for {year!r}; known: {', '.join(CLASS4)}")
    lower, upper, main, extra = CLASS4[year]
    return bp(nsub(min(profit_p, upper), lower), main) + bp(nsub(profit_p, upper), extra)


def corporation_tax(profit_p: int) -> int:
    """Corporation Tax for one company and a 12-month period (financial year 2026): 19% up to £50,000, 25% from
    £250,000, and in between 25% less marginal relief of 3/200 x (£250,000 - profit). One floor per term.
    Lean: corporationTax."""
    _check_nat(profit_p=profit_p)
    if profit_p <= CT_SMALL_LIMIT_P:
        return bp(profit_p, CT_SMALL_BP)
    if profit_p >= CT_MAIN_LIMIT_P:
        return bp(profit_p, CT_MAIN_BP)
    return nsub(bp(profit_p, CT_MAIN_BP), (3 * (CT_MAIN_LIMIT_P - profit_p)) // 200)


def vat_from_gross(gross_p: int, rate_bp: int = 2000) -> int:
    """The VAT inside a VAT-inclusive amount: gross x rate / (100% + rate), floored (20% is the 1/6 fraction).
    Lean: vatFromGross."""
    _check_nat(gross_p=gross_p, rate_bp=rate_bp)
    return (gross_p * rate_bp) // (10000 + rate_bp)


def vat_due(output_vat_p: int, input_vat_p: int) -> int:
    """VAT to pay for a period: output VAT less input VAT. Negative means a repayment. Lean: vatDue."""
    _check_nat(output_vat_p=output_vat_p, input_vat_p=input_vat_p)
    return output_vat_p - input_vat_p


def cis_deduction(labour_p: int, rate_bp: int = 2000) -> int:
    """Tax a contractor takes off a subcontractor's labour (20% registered, 30% not), floored. Lean: cisDeduction."""
    _check_nat(labour_p=labour_p, rate_bp=rate_bp)
    return bp(labour_p, rate_bp)


def vat_threshold(turnover_p: int) -> tuple[bool, int]:
    """(over the £90,000 registration threshold?, headroom left in pence; 0 when over). Lean: vatThreshold."""
    _check_nat(turnover_p=turnover_p)
    return turnover_p > VAT_THRESHOLD_P, nsub(VAT_THRESHOLD_P, turnover_p)


def annualise(amount_p: int, months: int) -> int:
    """Scale an amount seen over `months` months to a year: amount x 12 / months, floored. Lean: annualise."""
    _check_nat(amount_p=amount_p, months=months)
    if months == 0:
        raise ValueError("months must be positive")
    return (amount_p * 12) // months
