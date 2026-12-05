"""What-ifs: 'what if my salary goes up to £45,000?', 'if rent rises 5%', 'what if profit is 10% lower'.

`parse` turns the sentence into overrides for the scenario; `compare` runs the planner twice (as things
are, and under the what-if), proves the difference in Lean and says it plainly.
"""
from __future__ import annotations

import re
from typing import Any

from alfie.engine.pdftext import fmt_p
from alfie.engine.proofs import Proofs

AMOUNT = r"£?\s?(\d[\d,]*(?:\.\d{1,2})?)\s?(k|thousand|m|million)?"
UP = r"rises?|rose|goes? up|go up|up|increase[sd]?|grows?|higher|more"
DOWN = r"falls?|fell|drops?|goes? down|go down|down|decrease[sd]?|shrinks?|lower|less|cut"


def _pence(number: str, unit: str | None) -> int:
    value = float(number.replace(",", ""))
    mult = {"k": 1_000, "thousand": 1_000, "m": 1_000_000, "million": 1_000_000}.get((unit or "").lower(), 1)
    return int(round(value * mult * 100))


def parse(text: str) -> dict[str, Any] | None:
    t = (text or "").lower()
    if not re.search(r"\bwhat if\b|\bif\b|\bsuppose\b|\bwhat happens\b|\bwould\b", t):
        return None
    o: dict[str, Any] = {}
    m = re.search(rf"(salary|pay|wage|job|earnings?)[^.?]*?(?:goes? up to|rises? to|increases? to|becomes?|is|was|of|to)\s+{AMOUNT}", t)
    if m and not re.search(r"more|extra|rise of|raise of", t[m.start():m.end() + 8]):
        o["other_income_p"] = _pence(m.group(2), m.group(3))
    if "other_income_p" not in o:
        m = re.search(rf"(?:earn|paid|get|salary|pay rise|payrise|raise|bonus)[^.?%]*?{AMOUNT}\s+(?:more|extra|a year more)", t) \
            or re.search(rf"(?:pay rise|payrise|raise|bonus) of {AMOUNT}", t)
        if m:
            o["other_income_delta_p"] = _pence(m.group(1), m.group(2))
    m = re.search(rf"(rent|income|sales|turnover|revenue|takings)[^.?]*?\b(doubles?|halves?)\b", t)
    if m:
        o["income_delta_bp"] = 10000 if m.group(2).startswith("double") else -5000
    else:
        m = re.search(rf"(rent|income|sales|turnover|revenue|takings)[^.?]*?\b({UP}|{DOWN})\b[^.?\d]*(\d+(?:\.\d+)?)\s?%", t) \
            or re.search(rf"(rent|income|sales|turnover|revenue|takings)[^.?]*?(\d+(?:\.\d+)?)\s?%\s*({UP}|{DOWN})\b", t)
        if m:
            word, pct = (m.group(2), m.group(3)) if re.fullmatch(rf"{UP}|{DOWN}", m.group(2)) else (m.group(3), m.group(2))
            o["income_delta_bp"] = int(round(float(pct) * 100)) * (-1 if re.fullmatch(DOWN, word) else 1)
    m = re.search(rf"profits?[^.?]*?(\d+(?:\.\d+)?)\s?%\s*({UP}|{DOWN})\b", t) or re.search(rf"profits?[^.?]*?\b({UP}|{DOWN})\b[^.?\d]*(\d+(?:\.\d+)?)\s?%", t)
    if m:
        pct, word = (m.group(1), m.group(2)) if m.group(1)[0].isdigit() else (m.group(2), m.group(1))
        o["profit_delta_bp"] = int(round(float(pct) * 100)) * (-1 if re.fullmatch(DOWN, word) else 1)
    m = re.search(rf"(costs?|expenses|spending|bills)[^.?]*?\b({UP}|{DOWN})\b[^.?\d]*(\d+(?:\.\d+)?)\s?%", t) \
        or re.search(rf"(costs?|expenses|spending|bills)[^.?]*?(\d+(?:\.\d+)?)\s?%\s*({UP}|{DOWN})\b", t)
    if m:
        word, pct = (m.group(2), m.group(3)) if re.fullmatch(rf"{UP}|{DOWN}", m.group(2)) else (m.group(3), m.group(2))
        o["expenses_delta_bp"] = int(round(float(pct) * 100)) * (-1 if re.fullmatch(DOWN, word) else 1)
    return o or None


def compare(client: str, overrides: dict[str, Any]) -> dict[str, Any]:
    from alfie.tax import planner

    now = planner.plan(client)
    then = planner.plan(client, overrides)
    a = (now.get("headline") or {}).get("amount_p")
    b = (then.get("headline") or {}).get("amount_p")
    proofs = Proofs()
    if a is None or b is None:
        return {"client": client, "overrides": overrides, "now": now, "what_if": then,
                "answer": "I can't compare those: no rule gives a tax figure for this client yet.", "proofs": None, "certificate_ids": []}
    diff = b - a
    proofs.add("Change in this year's estimated tax", "difference", {"a_p": b, "b_p": a}, {"diff_p": diff})
    proofs.run()
    first = now["person"].split()[0]
    change = " and ".join(then["what_if"]) or "that change"
    if diff == 0:
        body = f"{first}, with {change}, this year's estimated tax stays at {fmt_p(a)}."
    else:
        body = (f"{first}, with {change}, this year's estimated tax goes from {fmt_p(a)} to {fmt_p(b)}: "
                f"{fmt_p(abs(diff))} {'more' if diff > 0 else 'less'}.")
    sa_now, sa_then = now["set_aside"], then["set_aside"]
    if sa_now["total_p"] == sa_then["total_p"] and sa_now["total_p"]:
        from datetime import date

        body += (f" What you need by {date.fromisoformat(sa_now['by']):%-d %B %Y} does not change ({fmt_p(sa_now['total_p'])}): "
                 "those payments are already fixed. The difference shows up in the bill after that.")
    elif sa_then["total_p"]:
        body += f" The amount to put aside becomes {fmt_p(sa_then['total_p'])} (from {fmt_p(sa_now['total_p'])})."
    ids = (now.get("certificate_ids") or []) + (then.get("certificate_ids") or []) + proofs.ids()
    all_ok = bool(now["proofs"] and then["proofs"] and now["proofs"]["all_verified"] and then["proofs"]["all_verified"] and proofs.all_verified())
    return {"client": client, "overrides": overrides, "tax_now_p": a, "tax_what_if_p": b, "difference_p": diff, "answer": body,
            "now": now, "what_if": then, "proofs": {"all_verified": all_ok, "difference": proofs.summary()}, "certificate_ids": ids}
