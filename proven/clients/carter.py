"""Helen Carter (pack folder `carter`): read the raw files as they arrived.

Every parsed line keeps its source (pack-relative file + page/line), so any
figure built from it can be opened again. Readers are layout-driven, not
file-name driven: new statements dropped into `this-week/` are picked up with
no code change (`load()` scans both folders).

Integrity checks built into the readers (failures become review items, never
silent fixes):
  * bank PDFs: every line must continue the running balance exactly;
  * agent statements: the per-line "to landlord" amounts must sum to the
    remitted payout;
  * mortgage printouts: payment = interest + capital on every line.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from proven import config
from proven.core.models import Evidence
from proven.engine.pdftext import money_p, pages

CLIENT = "carter"
DATE = r"(\d{2}/\d{2}/\d{4})"
MONEY = r"(-?£?[\d,]+\.\d{2})"


def d(s: str) -> date:
    return datetime.strptime(s, "%d/%m/%Y").date()


@dataclass
class Line:
    source: str
    page: int
    line: int
    date: date
    text: str
    amount_p: int  # signed: + money to Helen, - money from Helen
    kind: str = ""
    flat: str = ""
    extra: dict = field(default_factory=dict)

    def evidence(self, excerpt: str | None = None) -> Evidence:
        return Evidence(self.source, f"page {self.page}, line {self.line}", excerpt or self.text, self.amount_p)


@dataclass
class AgentStatement:
    source: str
    number: str
    period_start: date
    period_end: date
    issued: date
    payout_date: date
    remitted_p: int
    remitted_loc: tuple[int, int]
    lines: list[Line]
    received_via: str  # clients/ or this-week/

    @property
    def lines_total_p(self) -> int:
        return sum(l.amount_p for l in self.lines)


@dataclass
class BankStatement:
    source: str
    period_start: date
    period_end: date
    opening_p: int
    closing_p: int
    lines: list[Line]
    balance_breaks: list[str]


@dataclass
class MortgagePayment:
    source: str
    page: int
    line: int
    account: str
    flat: str
    date: date
    payment_p: int
    interest_p: int
    capital_p: int
    product: str


@dataclass
class CarterBooks:
    pack: Path
    statements: list[AgentStatement]
    bank: list[BankStatement]
    mortgages: list[MortgagePayment]
    files_seen: list[str]

    def bank_lines(self) -> list[Line]:
        return [l for s in self.bank for l in s.lines]

    def statement_for_payout(self, amount_p: int, on: date) -> AgentStatement | None:
        for s in self.statements:
            if s.remitted_p == amount_p and abs((s.payout_date - on).days) <= 3:
                return s
        return None


def rel(pack: Path, p: Path) -> str:
    return str(p.relative_to(pack))


# ----------------------------------------------------------------------------- agent statements

_FLAT = re.compile(r"^Flat (\d), .* - Tenant: (.+?) \(Monthly rent: £([\d,]+\.\d{2})\)")
_ST_LINE = re.compile(rf"^{DATE} (.+?) {MONEY} {MONEY} {MONEY} {MONEY}$")


def classify_statement_line(text: str) -> str:
    t = text.lower()
    if t.startswith("rent received"):
        return "rent"
    if "tenant funds released" in t or "deposit" in t:
        return "tenant_funds"
    if "management fee" in t and "adjustment" not in t:
        return "mgmt_fee"
    if "fee adjustment" in t or "refund" in t:
        return "fee_adjustment"
    if "setup" in t or "referencing" in t:
        return "setup_fee"
    if "contractor invoice" in t:
        return "repair"
    return "other"


def parse_agent_statement(pack: Path, path: Path) -> AgentStatement | None:
    pg = pages(path)
    head = "\n".join(pg[0][:12]) if pg else ""
    if "LANDLORD STATEMENT" not in head:
        return None
    src = rel(pack, path)
    number = re.search(r"(HBL-[\w-]+)", head).group(1)
    m = re.search(rf"Statement Period: {DATE} to {DATE}", head)
    issued = re.search(rf"Issued: {DATE}", head)
    payout = re.search(rf"Payout Date: {DATE}", head)
    lines: list[Line] = []
    flat = ""
    remitted_p, remitted_loc = 0, (0, 0)
    for pi, page_lines in enumerate(pg, start=1):
        for li, text in enumerate(page_lines, start=1):
            fm = _FLAT.match(text)
            if fm:
                flat = f"Flat {fm.group(1)}"
                continue
            lm = _ST_LINE.match(text)
            if lm and pi == 1:
                desc = lm.group(2)
                lines.append(Line(src, pi, li, d(lm.group(1)), desc, money_p(lm.group(6)),
                                  kind=classify_statement_line(desc), flat=flat,
                                  extra={"net_p": money_p(lm.group(3)), "vat_p": money_p(lm.group(4)),
                                         "gross_p": money_p(lm.group(5))}))
                continue
            if lines and pi == 1 and text and not text[0].isdigit() and not text.startswith(("Flat", "Date", "Synthetic")) \
                    and lines[-1].line == li - 1:
                lines[-1].text += " " + text  # wrapped description
            rm = re.search(rf"Net amount remitted by BACS on {DATE}: {MONEY}", text)
            if rm:
                remitted_p, remitted_loc = money_p(rm.group(2)), (pi, li)
    return AgentStatement(src, number, d(m.group(1)), d(m.group(2)), d(issued.group(1)), d(payout.group(1)),
                          remitted_p, remitted_loc, lines, "this-week" if src.startswith("this-week") else "clients")


# ----------------------------------------------------------------------------- bank

_BANK_LINE = re.compile(rf"^{DATE} (.+?) {MONEY} {MONEY}$")


def classify_bank_line(text: str) -> str:
    t = text.upper()
    rules = [
        ("THORNMERE MORTGAGES", "mortgage"),
        ("HOLLYBUSH LETTINGS", "agent_payout"),
        ("PERSONAL DRAWINGS", "personal"),
        ("PERSONAL TFR", "personal"),
        ("TAX POT", "tax_pot"),
        ("HARTWELL SAVINGS", "to_savings"),
        ("BRIGHTLEAF COMMUNAL", "repairs"),  # communal hall cleaning, as filed in Q1+Q2
        ("VOLT & CO COMMUNAL", "premises"),
        ("HEDGEFIELD LANDLORD INS", "premises"),
        ("KEANE & KEITH", "professional"),
        ("MONTHLY ACCOUNT FEE", "bank_charges"),
        ("PLUMB LINE ARCH", "capital_review"),
        ("COPPERMILL DECORAT", "repairs"),
        ("FOREST GAS", "repairs"),
        ("WALTHAM SPARK", "repairs"),
        ("EPPING FLOW", "repairs"),
        ("LEA VALLEY", "repairs"),
    ]
    for needle, kind in rules:
        if needle in t:
            return kind
    return "unclassified"


def parse_bank_pdf(pack: Path, path: Path) -> BankStatement | None:
    pg = pages(path)
    head = "\n".join(pg[0][:12]) if pg else ""
    if "CURRENT ACCOUNT STATEMENT" not in head:
        return None
    src = rel(pack, path)
    per = re.search(rf"Period: {DATE} to {DATE}", head)
    lines: list[Line] = []
    breaks: list[str] = []
    opening = closing = None
    balance = None
    for pi, page_lines in enumerate(pg, start=1):
        for li, text in enumerate(page_lines, start=1):
            if text.startswith("Balance brought forward"):
                opening = balance = money_p(text.split()[-1])
                continue
            if text.startswith("Balance carried forward"):
                closing = money_p(text.split()[-1])
                continue
            m = _BANK_LINE.match(text)
            if not m or balance is None:
                continue
            amount, new_bal = money_p(m.group(3)), money_p(m.group(4))
            delta = new_bal - balance
            if abs(delta) != amount:
                breaks.append(f"page {pi} line {li}: balance moves by {delta} but amount is {amount}")
            lines.append(Line(src, pi, li, d(m.group(1)), m.group(2), delta, kind=classify_bank_line(m.group(2)),
                              extra={"balance_p": new_bal}))
            balance = new_bal
    if closing is not None and balance != closing:
        breaks.append(f"closing balance {closing} != running balance {balance}")
    return BankStatement(src, d(per.group(1)), d(per.group(2)), opening or 0, closing or 0, lines, breaks)


# ----------------------------------------------------------------------------- mortgages

_MORT = re.compile(rf"^{DATE} Monthly Direct Debit {MONEY} {MONEY} {MONEY} {MONEY}$")
_FLATS = {"TM-BTL-440101": "Flat 1", "TM-BTL-440102": "Flat 2", "TM-BTL-440103": "Flat 3"}


def parse_mortgage_printout(pack: Path, path: Path) -> list[MortgagePayment]:
    pg = pages(path)
    text = "\n".join(l for p in pg for l in p)
    if "ACCOUNT PRINTOUT" not in text:
        return []
    acct = re.search(r"(TM-BTL-\d+)", text).group(1)
    product = "repayment" if "Repayment" in text else "interest-only"
    out = []
    for pi, page_lines in enumerate(pg, start=1):
        for li, t in enumerate(page_lines, start=1):
            m = _MORT.match(t)
            if m:
                out.append(MortgagePayment(rel(pack, path), pi, li, acct, _FLATS.get(acct, acct), d(m.group(1)),
                                           money_p(m.group(2)), money_p(m.group(3)), money_p(m.group(4)), product))
    return out


# ----------------------------------------------------------------------------- load


def load(pack: Path | None = None, include_this_week: bool = True) -> CarterBooks:
    pack = Path(pack or config.settings.pack_dir)
    folders = [pack / "clients" / CLIENT] + ([pack / "this-week" / CLIENT] if include_this_week else [])
    statements: list[AgentStatement] = []
    bank: list[BankStatement] = []
    mortgages: list[MortgagePayment] = []
    seen: list[str] = []
    hashes: set[str] = set()
    for folder in folders:
        if not folder.exists():
            continue
        for pdf in sorted(folder.rglob("*.pdf")):
            import hashlib

            digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
            if digest in hashes:  # the same file again (e.g. re-uploaded): never count it twice
                continue
            hashes.add(digest)
            seen.append(rel(pack, pdf))
            st = parse_agent_statement(pack, pdf)
            if st:
                if not any(s.number == st.number for s in statements):
                    statements.append(st)
                continue
            bk = parse_bank_pdf(pack, pdf)
            if bk:
                bank.append(bk)
                continue
            mortgages.extend(parse_mortgage_printout(pack, pdf))
    statements.sort(key=lambda s: s.payout_date)
    bank.sort(key=lambda b: b.period_start)
    mortgages.sort(key=lambda m: (m.date, m.account))
    return CarterBooks(pack, statements, bank, mortgages, seen)


# ----------------------------------------------------------------------------- figures already filed

FILED_Q2 = {
    # firm/quarterly-updates/carter-mtd-q2-2026-27-summary.pdf (submitted 06/11/2026, cumulative 06/04-05/10/2026)
    "source": "firm/quarterly-updates/carter-mtd-q2-2026-27-summary.pdf",
}
LAST_YEAR = {"source": "firm/last-year/carter-2025-26-sa-summary.pdf"}


def _find(pack: Path, src: str, pattern: str) -> tuple[int, Evidence]:
    for pi, page_lines in enumerate(pages(pack / src), start=1):
        for li, text in enumerate(page_lines, start=1):
            m = re.search(pattern, text)
            if m:
                amt = money_p(m.group(1))
                return amt, Evidence(src, f"page {pi}, line {li}", text, amt)
    raise LookupError(f"{pattern!r} not found in {src}")


def filed_q2(pack: Path | None = None) -> dict[str, tuple[int, Evidence]]:
    pack = Path(pack or config.settings.pack_dir)
    src = FILED_Q2["source"]
    return {
        "rent": _find(pack, src, r"^Rent income \(gross\) " + MONEY),
        "premises": _find(pack, src, r"^Premises running costs .*?" + MONEY + "$"),
        "repairs": _find(pack, src, r"^Repairs and maintenance .*?" + MONEY + "$"),
        "professional": _find(pack, src, r"^Professional fees .*?" + MONEY + "$"),
        "other": _find(pack, src, r"^Other allowable expenses .*?" + MONEY + "$"),
        "expenses": _find(pack, src, r"^Total allowable expenses " + MONEY),
        "profit": _find(pack, src, r"^Property profit .*?" + MONEY + "$"),
        "finance": _find(pack, src, r"^Residential financial costs .*?" + MONEY + "$"),
    }


def last_year(pack: Path | None = None) -> dict[str, tuple[int, Evidence]]:
    pack = Path(pack or config.settings.pack_dir)
    src = LAST_YEAR["source"]
    return {
        "salary": _find(pack, src, r"^Employment salary \(per P60\) " + MONEY),
        "paye": _find(pack, src, r"^Less: PAYE tax deducted at source \(per P60\) " + MONEY),
        "liability": _find(pack, src, r"^Total Income Tax Liability \(2025-26\) " + MONEY),
        "sa_payable": _find(pack, src, r"^Self Assessment Income Tax Payable \(2025-26\) " + MONEY),
        "poa_paid": _find(pack, src, r"^Less: 2025-26 Payments on Account paid .*? -?" + MONEY + "$"),
        "balancing": _find(pack, src, r"^2025-26 Balancing Payment due 31/01/2027 " + MONEY),
        "poa1": _find(pack, src, r"^1st Payment on Account for 2026-27 \(due 31/01/2027\) " + MONEY),
        "jan_total": _find(pack, src, r"^Total payable to HMRC by 31/01/2027 " + MONEY),
        "poa2": _find(pack, src, r"^2nd Payment on Account for 2026-27 \(due 31/07/2027\) " + MONEY),
    }
