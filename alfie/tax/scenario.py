"""Scenario: who this taxpayer is and what we know about them, read from their own files.

Nothing here is specific to one client. The profile says what kind of taxpayer they are (individual
landlord, sole trader, limited company), whether they are VAT-registered or under the Construction
Industry Scheme, and how they keep their books. Last year's computation (when the practice has one)
gives the payments already fixed. The ledger gives this quarter's business movements. Anything the
files do not establish goes into `unknowns`, never into a number.
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from alfie import config
from alfie.core.models import Evidence
from alfie.engine.pdftext import money_p, pages

TODAY = date(2026, 12, 4)
YEAR = "2026-27"
MONEY = r"(-?£?[\d,]+\.\d{2})"


@dataclass
class Scenario:
    client: str
    person: str
    business: str
    entity: str                      # individual_landlord | sole_trader | limited_company
    vat_registered: bool
    vat_quarter_ends: str
    cis_subcontractor_rate_bp: int | None
    accounting_basis: str
    mtd_itsa: bool
    other_income_p: int
    paye_at_source_p: int
    prev_liability_p: int | None
    period_months: int
    income_p: int
    expenses_p: int
    profit_p: int
    finance_costs_p: int
    cis_suffered_p: int
    evidence: list = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    # extra facts the rules use
    mixed_account: bool = False
    prev_at_source_p: int = 0
    prev_balancing_p: int | None = None
    prev_poa_each_p: int | None = None
    prev_turnover_p: int | None = None
    annual_income_p: int | None = None       # when the scenario already holds a full-year view
    year_end: str = ""                       # companies: e.g. "31 March"
    vat_next: dict | None = None             # {"start","end","due"} of the next open VAT return
    vat_last_liability_p: int | None = None
    cis_statements: list = field(default_factory=list)   # [{"liable_p","rate_bp","deducted_p","file"}]
    ledger: dict | None = None
    today: date = TODAY

    def facts(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("ledger", None)
        d["today"] = self.today.isoformat()
        d["evidence"] = [e if isinstance(e, dict) else e.to_dict() for e in self.evidence]
        return d


def _profile(client: str) -> str:
    path = config.settings.pack_dir / "clients" / client / "PROFILE.md"
    if not path.exists():
        raise LookupError(f"no client folder for {client!r}")
    return path.read_text()


def _person_and_business(client: str, text: str) -> tuple[str, str]:
    title = re.search(r"^#\s+(?:Client Profile:\s*)?(.+)$", text, re.M)
    business = title.group(1).strip() if title else client
    for pattern in (r"\*\*(?:Sole director & shareholder|Director & Sole Shareholder|Proprietor|Client Name|Client):\*\*\s*([A-Z][a-z]+ [A-Z][a-z]+)",):
        m = re.search(pattern, text)
        if m:
            return m.group(1), business
    return business, business


def _entity(text: str) -> str:
    """What the profile says the client is. Their own name and status decide it; a customer called '... Ltd'
    or a mention of the premises' landlord must not."""
    head = text[:1500]
    title = (re.search(r"^#\s+(.+)$", text, re.M) or [None, ""])[1]
    if re.search(r"\bLtd\b|\bLimited\b", title):
        return "limited_company"
    if re.search(r"sole trader", head, re.I):
        return "sole_trader"
    if re.search(r"(residential|individual)[^\n]{0,20}landlord", head, re.I):
        return "individual_landlord"
    if re.search(r"Company (No|Number)", head):
        return "limited_company"
    return "sole_trader"


def _find(lines: list[tuple[int, int, str]], pattern: str, src: str) -> tuple[int, Evidence] | None:
    for pi, li, text in lines:
        m = re.search(pattern, text, re.I)
        if m:
            amount = abs(money_p(m.group(1)))
            return amount, Evidence(src, f"page {pi}, line {li}", text, amount)
    return None


def _last_year(client: str, s: Scenario) -> None:
    """Last year's Self Assessment computation, when the practice holds one that reads as text."""
    folder = config.settings.pack_dir / "firm" / "last-year"
    key = client.split("-")[0].lower()
    doc = next((p for p in sorted(folder.glob("*.pdf")) if key in p.name.lower() and "sa" in p.name.lower() and "2025-26" in p.name), None)
    if not doc:
        s.unknowns.append("last year's tax computation (the practice's files hold none I can read for this client)")
        return
    src = str(doc.relative_to(config.settings.pack_dir))
    lines = [(pi, li, t) for pi, pg in enumerate(pages(doc), 1) for li, t in enumerate(pg, 1)]
    got = {
        "liability": _find(lines, r"^Total (?:2025-26 )?Income Tax (?:& Class 4 NI )?Liability(?: \(2025-26\))? " + MONEY + "$", src)
        or _find(lines, r"^Total Income Tax & Class 4 NI " + MONEY + "$", src),
        "at_source": _find(lines, r"(?:CIS Tax Deducted at Source|PAYE tax deducted at source)[^£\d-]*(?:\([^)]*\) )?" + MONEY + "$", src),
        "balancing": _find(lines, r"Balancing Payment[^£\d]*(?:\([^)]*\) )?" + MONEY + "$", src),
        "poa": _find(lines, r"(?:First|1st) Payment on Account[^£\d]*(?:\([^)]*\) )?" + MONEY + "$", src),
        "turnover": _find(lines, r"^(?:Total 2025-26 Cash-Basis Turnover|Gross Turnover[^£]*(?:\([^)]*\))?) " + MONEY + "$", src),
    }
    if got["liability"]:
        s.prev_liability_p = got["liability"][0]
        s.evidence.append(got["liability"][1])
    else:
        s.unknowns.append(f"last year's total liability (not found in {doc.name})")
    if got["at_source"]:
        s.prev_at_source_p = got["at_source"][0]
        s.evidence.append(got["at_source"][1])
    for name, attr in (("balancing", "prev_balancing_p"), ("poa", "prev_poa_each_p"), ("turnover", "prev_turnover_p")):
        if got[name]:
            setattr(s, attr, got[name][0])
            s.evidence.append(got[name][1])


def _vat(client: str, s: Scenario) -> None:
    api = config.settings.pack_dir / "firm" / "hmrc-api"
    ob = api / f"vat-obligations-{client}.json"
    if ob.exists():
        open_ = sorted((o for o in json.loads(ob.read_text()).get("obligations", []) if o.get("status") == "O"), key=lambda o: o["due"])
        if open_:
            s.vat_next = {k: open_[0][k] for k in ("start", "end", "due")}
            s.evidence.append(Evidence(str(ob.relative_to(config.settings.pack_dir)), f"period {open_[0].get('periodKey', '')}", f"VAT return {open_[0]['start']} to {open_[0]['end']} due {open_[0]['due']}"))
    li = api / f"vat-liabilities-{client}.json"
    if li.exists():
        items = json.loads(li.read_text()).get("liabilities", [])
        if items:
            from alfie.tax.ledger import pence

            last = sorted(items, key=lambda x: x["due"])[-1]
            s.vat_last_liability_p = pence(last["originalAmount"])
            s.evidence.append(Evidence(str(li.relative_to(config.settings.pack_dir)), f"period to {last['taxPeriod']['to']}",
                                       f"{last['type']} {last['originalAmount']}", s.vat_last_liability_p))


def _cis(client: str, s: Scenario) -> None:
    folder = config.settings.pack_dir / "clients" / client / "cis"
    if not folder.exists():
        return
    for pdf in sorted(folder.glob("*.pdf")):
        src = str(pdf.relative_to(config.settings.pack_dir))
        lines = [(pi, li, t) for pi, pg in enumerate(pages(pdf), 1) for li, t in enumerate(pg, 1)]
        total = next(((pi, li, t, re.match(r"^TOTAL £[\d,]+\.\d{2} £[\d,]+\.\d{2} £([\d,]+\.\d{2}) (\d+)% £([\d,]+\.\d{2}) £[\d,]+\.\d{2}$", t))
                      for pi, li, t in lines if t.startswith("TOTAL ")), None)
        if total and total[3]:
            liable, rate, deducted = money_p(total[3].group(1)), int(total[3].group(2)) * 100, money_p(total[3].group(3))
            s.cis_statements.append({"liable_p": liable, "rate_bp": rate, "deducted_p": deducted, "file": src})
            s.evidence.append(Evidence(src, f"page {total[0]}, line {total[1]}", total[2], deducted))
            continue
        liable = _find(lines, r"^Amount liable to CIS deduction " + MONEY + "$", src)
        deducted = _find(lines, r"^Amount of CIS tax deducted " + MONEY + "$", src)
        rate = next((int(m.group(1)) * 100 for _, _, t in lines for m in [re.match(r"^CIS deduction rate (\d+)%$", t)] if m), None)
        if liable and deducted and rate:
            s.cis_statements.append({"liable_p": liable[0], "rate_bp": rate, "deducted_p": deducted[0], "file": src})
            s.evidence.append(deducted[1])
        else:
            s.unknowns.append(f"the CIS deduction on {pdf.name} (layout not read)")
    s.cis_suffered_p = sum(c["deducted_p"] for c in s.cis_statements)


def _carter() -> Scenario:
    """Helen's scenario is exactly today's: the figures come from the engine that already reads her statements."""
    from alfie.clients import carter
    from alfie.engine import carter_engine as ce

    a = ce.advise_set_aside(certify=False)
    c = ce.close(certify=False)
    ly = carter.last_year()
    proj = a["projection"]
    annual_income = c["income_p"] + proj["statements_left"] * proj["typical_month"]["rent_p"]
    s = Scenario(client="carter", person="Helen Carter", business="Helen Carter (three flats at 27 Coppermill Road)",
                 entity="individual_landlord", vat_registered=False, vat_quarter_ends="", cis_subcontractor_rate_bp=None,
                 accounting_basis="cash", mtd_itsa=True, other_income_p=proj["salary_p"], paye_at_source_p=abs(ly["paye"][0]),
                 prev_liability_p=ly["liability"][0], period_months=12, income_p=annual_income, expenses_p=annual_income - proj["profit_p"],
                 profit_p=proj["profit_p"], finance_costs_p=proj["finance_costs_p"], cis_suffered_p=0,
                 evidence=[ly[k][1] for k in ("liability", "paye", "balancing", "poa1")],
                 assumptions=list(a["assumptions"]), unknowns=list(a["cannot_tell"]),
                 prev_at_source_p=abs(ly["paye"][0]), prev_balancing_p=ly["balancing"][0], prev_poa_each_p=ly["poa1"][0],
                 annual_income_p=annual_income)
    return s


def from_client(client: str, proofs=None) -> Scenario:
    if client == "carter":
        return _carter()
    from alfie.tax import ledger

    text = _profile(client)
    person, business = _person_and_business(client, text)
    entity = _entity(text)
    vat = bool(re.search(r"VAT [Rr]egistration[^\n]*GB\d{6,}", text)) and not re.search(r"Not registered for UK VAT|not VAT-registered", text, re.I)
    quarters = re.search(r"quarters ending ([A-Za-z, ]+?)(?:\)|$|\n)", text)
    cis = re.search(r"CIS\)?:\*\*[^\n]*?(\d+)% deductions", text) or re.search(r"Construction Industry Scheme[^\n]*?(\d+)% deductions", text)
    basis = "cash" if re.search(r"cash basis", text, re.I) else ("accruals" if re.search(r"accruals", text, re.I) else "unknown")
    mixed = bool(re.search(r"both business and personal", text, re.I))
    ye = re.search(r"year end(?::\*\*)? (\d{1,2} [A-Z][a-z]+)", text, re.I)
    led = ledger.categorise(client, person=person, mixed=mixed, proofs=proofs)
    s = Scenario(client=client, person=person, business=business, entity=entity, vat_registered=vat,
                 vat_quarter_ends=quarters.group(1).strip() if quarters else "", cis_subcontractor_rate_bp=int(cis.group(1)) * 100 if cis else None,
                 accounting_basis=basis, mtd_itsa=bool(re.search(r"Making Tax Digital[^\n]*Mandated from April 2026", text)),
                 other_income_p=0, paye_at_source_p=0, prev_liability_p=None, period_months=led["months"],
                 income_p=led["income_p"], expenses_p=led["costs_p"], profit_p=led["profit_p"], finance_costs_p=0, cis_suffered_p=0,
                 mixed_account=mixed, year_end=ye.group(1) if ye else "", ledger=led)
    s.evidence.extend(Evidence(**{k: e[k] for k in ("file", "locator", "excerpt", "amount_p")}) for e in led["sample_evidence"][:3])
    s.assumptions.append("Figures are what moved through the bank from 1 September to 30 November 2026, as a cash view.")
    if vat:
        s.assumptions.append("Bank amounts include VAT; I have not separated it, so profit on this view may be overstated.")
    if led["unclassified"]:
        from alfie.engine.pdftext import fmt_p

        s.unknowns.append(f"{len(led['unclassified'])} bank line(s) I could not place ({fmt_p(abs(led['unclassified_p']))} net), left out of profit")
    s.unknowns.append("any business income or costs that went through another account")
    if entity != "limited_company":
        s.unknowns.append("any other income this year (a job, savings interest), which changes the rate")
        _last_year(client, s)
    else:
        s.unknowns.append("accounting adjustments (stock, debtors, depreciation): Corporation Tax is charged on accounting profit, not bank movements")
    if vat:
        _vat(client, s)
    _cis(client, s)
    return s
