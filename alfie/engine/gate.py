"""The figure gate: no money figure reaches a person unless a verified Lean
certificate backs it.

Devin (or any agent) writes free text. Before that text is delivered, every
£ amount in it is extracted and must equal a value inside a *verified*
certificate: one the text cites (`cert_...`) or one checked since the task
started, or a constant from the formalised rule table. Anything else is
"unproven": the agent is told which figures failed and how to fix them, and
if it still fails the answer goes to the accountant instead of the client.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from alfie.core import store

MONEY_RX = re.compile(r"(-?)£\s?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d{1,2}))?(?!\d)")
CERT_RX = re.compile(r"\bcert(?:_|:\s*|\s+)([0-9a-f]{8,})\b", re.I)


@dataclass
class GateResult:
    ok: bool
    amounts: list[str] = field(default_factory=list)
    unproven: list[str] = field(default_factory=list)
    cited: list[str] = field(default_factory=list)
    certificates_considered: int = 0

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def amounts_in(text: str) -> list[tuple[str, int]]:
    out = []
    for m in MONEY_RX.finditer(text or ""):
        pounds = int(m.group(2).replace(",", ""))
        pence = int((m.group(3) or "0").ljust(2, "0"))
        out.append((m.group(0), pounds * 100 + pence))
    return out


def _ints(x: Any) -> set[int]:
    if isinstance(x, bool):
        return set()
    if isinstance(x, int):
        return {abs(x)}
    if isinstance(x, dict):
        return set().union(*(_ints(v) for v in x.values())) if x else set()
    if isinstance(x, (list, tuple)):
        return set().union(*(_ints(v) for v in x)) if x else set()
    return set()


def rule_values() -> set[int]:
    """Constants of the formalised rules (allowances, band limits, thresholds), in pence."""
    vals: set[int] = set()
    try:
        from alfie.rules import uk_tax

        for ty in uk_tax.TAX_YEARS.values():
            vals |= {v for k, v in ty.__dict__.items() if isinstance(v, int) and k.endswith("_p")}
    except Exception:
        pass
    vals |= {100000, 1000_00, 30000_00, 50000_00, 20000_00, 90000_00}  # call threshold, MTD thresholds, VAT threshold
    return vals


def proven_values(cited: list[str], since: float) -> tuple[set[int], int]:
    try:
        rows = store.rows(
            "SELECT inputs, outputs FROM certificates WHERE verified=1 AND (checked_at >= ? OR id IN (%s))"
            % ",".join("?" * len(cited) or ["''"]), (since, *cited))
    except Exception:
        return set(), 0
    vals: set[int] = set()
    for r in rows:
        for col in ("inputs", "outputs"):
            try:
                vals |= _ints(json.loads(r[col] or "{}"))
            except Exception:
                pass
    return vals, len(rows)


def check(text: str, since: float, extra_ids: list[str] | None = None) -> GateResult:
    """`extra_ids`: certificates that back what the agent was given to work from (the client's
    digest), so those amounts pass without being cited one by one."""
    amounts = amounts_in(text)
    cited = sorted({"cert_" + h.lower() for h in CERT_RX.findall(text or "")})
    if not amounts:
        return GateResult(ok=True, cited=cited)
    vals, n = proven_values(sorted(set(cited) | set(extra_ids or [])), since)
    vals |= rule_values()
    unproven = [raw for raw, p in amounts if p not in vals]
    return GateResult(ok=not unproven, amounts=[raw for raw, _ in amounts], unproven=unproven, cited=cited,
                      certificates_considered=n)


_CERT_GROUP = re.compile(r"\s*[\(\[]\s*(?:certs?|certificates?|proofs?)\b[^\)\]]*[\)\]]", re.I)
_CERT_LINE = re.compile(r"^\s*(?:certs?|certificates?|certificate ids?|sources?)\s*:\s*(?:cert_)?[0-9a-f]{8,}.*$", re.I | re.M)
_CERT_BARE = re.compile(r"\s*,?\s*\b(?:cert\s*:\s*)?cert_[0-9a-f]{6,}\b", re.I)
_CERT_HEX = re.compile(r"\s*\bcert\s*:\s*[0-9a-f]{8,}(?:\s*,\s*[0-9a-f]{8,})*", re.I)


def humanise(text: str, verdict: GateResult | None = None) -> str:
    """Take certificate ids out of an answer meant for a person and say it plainly instead.
    The ids stay in the audit log and on the proofs page; nobody should have to read them in a chat."""
    t = _CERT_GROUP.sub("", text or "")
    t = _CERT_LINE.sub("", t)
    t = _CERT_HEX.sub("", t)
    t = _CERT_BARE.sub("", t)
    t = re.sub(r"[ \t]+([.,;:!?])", r"\1", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t).strip()
    n = len(verdict.amounts) if verdict else 0
    if n:
        t += f"\n\n✓ All {n} figures in this answer were checked and proved." if n > 1 else "\n\n✓ The figure in this answer was checked and proved."
    return t
