"""A transparent business ledger for any client, from the pack's common bank lines.

Each bank line of the open quarter (1 September to 30 November 2026) lands in exactly one bucket by a
named rule, and keeps its source (file and row). Lines the rules cannot place are listed as
`unclassified` and are NEVER guessed into profit. Totals are proved in Lean.

This is a cash view: it is what moved through the bank. It does not strip VAT, split a loan payment
into interest and capital, or see other accounts. The scenario layer says so wherever it matters.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any

from alfie import config
from alfie.core.models import Evidence

QUARTER = (date(2026, 9, 1), date(2026, 11, 30))
MONTHS = 3

# On an account used for both business and personal spending, only payees of these kinds count as business costs
# (they are the kinds of receipt the client keeps for the business: see the client's PROFILE.md).
MIXED_ACCOUNT_BUSINESS = ("COWORKING", "WORKSTATION", "RAIL", "HOTEL", "KEANE & KEITH", "MOBILE BUSINESS",
                          "WIRE INCOMING FEE", "PRINT DESK")
OWNER_WORDS = re.compile(r"DRAWINGS|DLA REPAY|DIRECTOR'?S? LOAN|DIVIDEND|PERSONAL", re.I)


@dataclass
class LedgerLine:
    id: str
    date: str
    text: str
    counterparty: str
    amount_p: int
    bucket: str   # income | cost | excluded | unclassified
    rule: str
    evidence: Evidence

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "date": self.date, "text": self.text, "counterparty": self.counterparty, "amount_p": self.amount_p,
                "bucket": self.bucket, "rule": self.rule, "evidence": self.evidence.to_dict()}


def pence(x: Any) -> int:
    """£ value from the data file -> integer pence, exactly (no float arithmetic)."""
    return int((Decimal(str(x)) * 100).to_integral_value())


@lru_cache(maxsize=4)
def _all_rows(pack: str) -> tuple[dict, ...]:
    path = Path(pack) / "starter" / "data" / "bank_lines.jsonl"
    return tuple(json.loads(l) for l in path.read_text().splitlines() if l.strip())


def rows_for(client: str) -> list[dict]:
    lo, hi = QUARTER
    out = []
    for r in _all_rows(str(config.settings.pack_dir)):
        if r.get("client") != client or not str(r["source"]["file"]).startswith("clients/"):
            continue
        d = date.fromisoformat(r["date"])
        if lo <= d <= hi:
            out.append(r)
    return out


def _owner_patterns(person: str) -> list[str]:
    parts = [p for p in re.sub(r"[^A-Za-z ]", " ", person or "").upper().split() if p]
    if len(parts) < 2:
        return []
    first, last = parts[0], parts[-1]
    return [f"{first} {last}", f"{first[0]} {last}", f"{last} {first[0]}"]


def _place(r: dict, person: str, mixed: bool) -> tuple[str, str]:
    """(bucket, rule) for one bank line. Order matters: the first rule that fits wins."""
    typ = (r.get("type") or "").lower()
    text = f"{r.get('description', '')} {r.get('counterparty', '')}".upper()
    amount = pence(r["amount_gbp"])
    if typ == "tax" or "HMRC" in text:
        return "excluded", "tax payments to HMRC are not a business cost"
    if typ == "loan":
        return "excluded", "loan or finance repayment (interest and capital are not split in the bank line)"
    if OWNER_WORDS.search(text) or any(re.search(rf"(^|[^A-Z]){re.escape(p)}([^A-Z]|$)", text) for p in _owner_patterns(person)):
        return "excluded", "the owner's own money (drawings, director's loan or a transfer from their own funds)"
    if typ == "transfer":
        return "excluded", "transfer between the client's own accounts"
    if text.startswith("PENDING"):
        return "unclassified", "pending card line (may not complete)"
    if typ == "card_payment":
        return "unclassified", "credit card settlement (the purchases behind it are not itemised in the bank file)"
    if typ == "cash" and amount < 0:
        return "unclassified", "cash withdrawal (purpose not shown)"
    if amount > 0:
        if typ in ("sale", "payout", "cash"):
            return "income", {"sale": "customer receipt", "payout": "platform payout", "cash": "cash takings banked"}[typ]
        return "unclassified", "money in that is not a recognised sale"
    if mixed:
        if any(k in text for k in MIXED_ACCOUNT_BUSINESS):
            return "cost", "business payee on a mixed account (a kind of cost the client keeps receipts for)"
        return "excluded", "personal or unclear spending on an account used for both"
    if typ in ("purchase", "rent", "insurance", "fee", "payout"):
        return "cost", {"purchase": "supplier or wages payment", "rent": "premises rent", "insurance": "business insurance",
                        "fee": "bank charge", "payout": "platform charge"}[typ]
    return "unclassified", f"type {typ or 'unknown'} not recognised"


def prove_total(proofs, label: str, items: list[int], total: int, chunk: int = 40) -> None:
    """Prove total = sum(items) in Lean, in chunks so each theorem stays small."""
    if proofs is None:
        return
    if len(items) <= chunk:
        proofs.add(label, "sum", {"label": label, "items_p": items}, {"total_p": total})
        return
    subtotals = []
    for i in range(0, len(items), chunk):
        part = items[i:i + chunk]
        subtotals.append(sum(part))
        proofs.add(f"{label} (lines {i + 1}-{i + len(part)})", "sum", {"label": label, "items_p": part}, {"total_p": subtotals[-1]})
    proofs.add(label, "sum", {"label": label, "items_p": subtotals}, {"total_p": total})


def categorise(client: str, person: str = "", mixed: bool = False, proofs=None) -> dict[str, Any]:
    lines: list[LedgerLine] = []
    for r in rows_for(client):
        bucket, rule = _place(r, person, mixed)
        src = r["source"]
        where = f"row {src['row']}" if "row" in src else f"page {src.get('page')}, line {src.get('line')}"
        amount = pence(r["amount_gbp"])
        lines.append(LedgerLine(r["id"], r["date"], r.get("description", ""), r.get("counterparty", "") or "", amount, bucket, rule,
                                Evidence(src["file"], where, r.get("description", ""), amount)))
    income = [l.amount_p for l in lines if l.bucket == "income"]
    costs = [-l.amount_p for l in lines if l.bucket == "cost"]
    income_p, costs_p = sum(income), sum(costs)
    prove_total(proofs, "Business income, Sep-Nov", income, income_p)
    prove_total(proofs, "Business costs, Sep-Nov", costs, costs_p)
    if proofs is not None:
        proofs.add("Profit on bank movements = income - costs", "difference", {"a_p": income_p, "b_p": costs_p}, {"diff_p": income_p - costs_p})
    by_rule: dict[str, dict[str, int]] = {}
    for l in lines:
        slot = by_rule.setdefault(f"{l.bucket}: {l.rule}", {"lines": 0, "total_p": 0})
        slot["lines"] += 1
        slot["total_p"] += l.amount_p
    return {"client": client, "period": "1 September to 30 November 2026", "months": MONTHS, "lines": len(lines),
            "income_p": income_p, "costs_p": costs_p, "profit_p": income_p - costs_p, "by_rule": by_rule,
            "unclassified": [l.to_dict() for l in lines if l.bucket == "unclassified"],
            "unclassified_p": sum(l.amount_p for l in lines if l.bucket == "unclassified"),
            "excluded_p": sum(l.amount_p for l in lines if l.bucket == "excluded"),
            "sample_evidence": [l.evidence.to_dict() for l in lines if l.bucket in ("income", "cost")][:6],
            "all_lines": [l.to_dict() for l in lines]}
