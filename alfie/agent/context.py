"""Everything the agent needs about a client, gathered once.

Devin used to fetch the pipeline, the advice, the issues, the close and the chase one request
after another, then verify each new figure separately. This module builds one digest from the
already-proved engine results, so most questions need no fetch at all, and it knows which
certificates back that digest, so the figure gate can accept those amounts without a round-trip.

The digest only contains amounts that a verified Lean certificate holds: the engine's own
results, the pipeline's integrity checks (every statement line and payout), and a few ready-made
comparisons (how each payout differs from the one before) that are proved here.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from alfie import config
from alfie.engine.pdftext import fmt_p

_cache: dict[tuple, tuple[float, Any]] = {}
_lock = threading.RLock()
TTL_S = 600


def _key(name: str, client: str) -> tuple:
    from alfie.agent import orchestrator

    return (name, client, orchestrator._pack_stamp(), str(config.settings.pack_dir), str(config.settings.db_path))


def _memo(name: str, client: str, fn):
    key = _key(name, client)
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < TTL_S:
            return hit[1]
    value = fn()
    with _lock:
        _cache[key] = (time.time(), value)
    return value


def clear_cache() -> None:
    with _lock:
        _cache.clear()


# ----------------------------------------------------------------------------- pieces


def pipeline(client: str) -> dict[str, Any]:
    from alfie.engine import pipeline as pl

    return _memo("pipeline", client, lambda: pl.run(client))


def pipeline_summary(client: str) -> dict[str, Any]:
    if client != "carter":  # the eight-stage pipeline is Helen's; other clients have their proved cash summary
        from alfie.agent import orchestrator

        pr = orchestrator.cached("overview", client).get("proofs") or {}
        return {"clean": bool(pr.get("all_verified")), "proved": pr.get("verified", 0), "claims": pr.get("total", 0), "stages": []}
    p = pipeline(client)
    return {"clean": p["clean"], "proved": p["proved"], "claims": p["claims"],
            "stages": [{"stage": s["stage"], "ok": s["ok"], **({"proved": s["proved"], "claims": s["claims"]} if "claims" in s else {})}
                       for s in p["stages"]]}


def statements(client: str) -> list[dict[str, Any]]:
    def build() -> list[dict[str, Any]]:
        from alfie.engine import carter_engine as ce

        out = []
        for st in ce.build_ledger().books.statements:
            out.append({"number": st.number, "month": f"{st.period_end:%B %Y}",
                        "period": f"{st.period_start:%-d %b} - {st.period_end:%-d %b %Y}", "payout_date": f"{st.payout_date:%-d %b %Y}",
                        "payout_p": st.remitted_p, "payout": fmt_p(st.remitted_p), "source": st.source,
                        "lines": [{"flat": l.flat, "text": l.text, "amount_p": l.amount_p, "amount": fmt_p(l.amount_p), "kind": l.kind}
                                  for l in st.lines]})
        return out

    return _memo("statements", client, build)


def comparisons(client: str) -> dict[str, Any]:
    """How each agent payout differs from the one before it, proved in Lean (one run)."""
    def build() -> dict[str, Any]:
        from alfie.engine.proofs import Proofs

        sts = statements(client)
        proofs = Proofs()
        rows = []
        for prev, cur in zip(sts, sts[1:]):
            diff = cur["payout_p"] - prev["payout_p"]
            proofs.add(f"{cur['month']} payout minus {prev['month']} payout", "difference",
                       {"a_p": cur["payout_p"], "b_p": prev["payout_p"]}, {"diff_p": diff})
            rows.append((prev, cur, diff))
        results = proofs.run() if rows else []
        out = []
        for (prev, cur, diff), r in zip(rows, results):
            if not r.get("verified"):
                continue
            word = "lower" if diff < 0 else "higher"
            out.append({"text": f"The {cur['month'].split()[0]} payout ({cur['payout']}) was {fmt_p(abs(diff))} {word} than "
                                f"{prev['month'].split()[0]}'s ({prev['payout']}).", "diff_p": diff, "certificate_id": r.get("id", "")})
        return {"items": out, "certificate_ids": [r["id"] for r in results if r.get("id") and r.get("verified")]}

    return _memo("comparisons", client, build)


def _engine(client: str) -> dict[str, Any]:
    from alfie.agent import orchestrator

    return {route: orchestrator.cached(route, client) for route in ("close", "advise", "issues", "chase")}


# ----------------------------------------------------------------------------- digest


def generic_digest(client: str) -> dict[str, Any]:
    """The verified facts for a client other than Helen Carter: cash in and out, the firm's questions, HMRC's record."""
    from alfie.agent import orchestrator
    from alfie.engine import generic_engine as ge

    o, ch, dl = orchestrator.cached("overview", client), orchestrator.cached("chase", client), orchestrator.cached("deadlines", client)
    return {
        "client": client, "who": f"{o['name']} - {o['business']}; accountant Fiona Keane at Keane & Keith", "period": o["period"],
        "cash": {"money_in": fmt_p(o["in_p"]), "money_out": fmt_p(o["out_p"]), "net": fmt_p(o["net_p"]),
                 "taken_out_by_owner": fmt_p(o.get("own_out_p", 0)),
                 "months": [{"month": m["month"], "in": fmt_p(m["in_p"]), "out": fmt_p(m["out_p"]), "net": fmt_p(m["net_p"])} for m in o["months"]]},
        "top_payers": [{"who": p["counterparty"], "amount": fmt_p(p["amount_p"]), "payments": p["count"]} for p in o["top_payers"]],
        "top_payees": [{"who": p["counterparty"], "amount": fmt_p(p["amount_p"]), "payments": p["count"]} for p in o["top_payees"]],
        "firm_questions": [{"n": i["n"], "question": i["question"].splitlines()[0], "status": i["status_now"],
                            "reply": (i["mentions"][0]["excerpt"] if i["mentions"] else "")} for i in ch["items"]],
        "obligations": [i["text"] for i in dl["open"]] + [i["text"] for i in dl["recent"]],
        "cannot_tell": ["Tax owed: the tax calculation for this client is not wired yet (it is for Helen Carter); Fiona handles it.",
                        "What each bank line was for beyond its description and counterparty."],
        "certificate_ids": o.get("certificate_ids", []),
    }


def generic_digest_text(client: str) -> str:
    d = generic_digest(client)
    c = d["cash"]
    out = [f"CLIENT: {d['who']}.",
           f"CASH THROUGH THE BANK ({d['period']}): in {c['money_in']}; out {c['money_out']}; net {c['net']}; taken out by the owner {c['taken_out_by_owner']}.",
           "BY MONTH: " + "; ".join(f"{m['month']} in {m['in']}, out {m['out']}, net {m['net']}" for m in c["months"]),
           "BIGGEST SOURCES: " + "; ".join(f"{p['who']} {p['amount']} ({p['payments']} payments)" for p in d["top_payers"]),
           "BIGGEST COSTS: " + "; ".join(f"{p['who']} {p['amount']} ({p['payments']} payments)" for p in d["top_payees"]),
           "THE FIRM'S OPEN QUESTIONS:"]
    out += [f"- {q['n']}. {q['question']} [{q['status']}]" + (f" reply: \"{q['reply'][:140]}\"" if q["reply"] else "") for q in d["firm_questions"]]
    out.append("HMRC: " + "; ".join(d["obligations"]))
    out.append("THE RECORDS CAN'T TELL: " + " ".join(d["cannot_tell"]))
    return "\n".join(out)[:5400]


def digest(client: str) -> dict[str, Any]:
    if client != "carter":
        return _memo("generic_digest", client, lambda: generic_digest(client))
    from alfie.engine import filing

    e = _engine(client)
    c, a = e["close"], e["advise"]
    box = {b["key"]: b["cumulative_p"] for b in c["boxes"]}
    proj = a["projection"]
    obs = filing.obligations(client)
    return {
        "client": client,
        "who": "Helen Carter - landlord with three flats at 27 Coppermill Road, let through Hollybush Lettings; employed (salary through PAYE); "
               "accountant Fiona Keane at Keane & Keith",
        "period": c["period"],
        "position": {"rent": fmt_p(box["rent"]), "premises_running_costs": fmt_p(box["premises"]), "repairs": fmt_p(box["repairs"]),
                     "professional_fees": fmt_p(box["professional"]), "bank_charges": fmt_p(box["other"]),
                     "total_expenses": fmt_p(c["expenses_p"]), "profit": fmt_p(c["profit_p"]),
                     "mortgage_interest": fmt_p(c["finance_costs_p"])},
        "tax": {"due_31_jan_2027": fmt_p(a["jan_2027_total_p"]), "per_month": fmt_p(a["per_month_p"]), "months": a["months"],
                "balancing_payment_2025_26": fmt_p(a["balancing_2025_26_p"]), "payment_on_account_each": fmt_p(a["poa_each_p"]),
                "due_31_jul_2027": fmt_p(a["jul_2027_poa_p"]), "tax_on_flats_2026_27": fmt_p(proj["tax"]["extra_tax_p"]),
                "estimated_balancing_31_jan_2028": fmt_p(proj["balancing_jan_2028_p"])},
        "statements": [{k: v for k, v in s.items() if k not in ("payout_p",)} for s in statements(client)],
        "comparisons": [x["text"] for x in comparisons(client)["items"]],
        "issues": [{"title": ev.title, "severity": ev.severity.value, "at_risk": fmt_p(ev.exposure_p) if ev.exposure_p else "",
                    "proposed_action": ev.proposed_action} for ev in e["issues"]],
        "left_out": [f["text"] for f in c["flags"]],
        "obligations": [{"period_end": d["periodEndDate"], "due": d["dueDate"], "status": d["status"], "received": d.get("receivedDate", "")}
                        for d in obs["details"]],
        "assumptions": a["assumptions"],
        "cannot_tell": a["cannot_tell"],
        "open_questions_for_client": [q["question"] for q in e["chase"].get("still_open", [])],
    }


def digest_text(client: str) -> str:
    """The digest as plain text for the agent's prompt (about 4,500 characters)."""
    if client != "carter":
        return generic_digest_text(client)
    d = digest(client)
    p, t = d["position"], d["tax"]
    out = [
        f"CLIENT: {d['who']}.",
        f"POSITION ({d['period']}): rent {p['rent']}; running costs {p['premises_running_costs']}; repairs {p['repairs']}; "
        f"agent and accountancy fees {p['professional_fees']}; bank charges {p['bank_charges']}; total expenses {p['total_expenses']}; "
        f"profit {p['profit']}; mortgage interest {p['mortgage_interest']} (20% tax credit, not an expense).",
        f"TAX: put aside {t['due_31_jan_2027']} by 31 Jan 2027 (about {t['per_month']} a month for {t['months']} months) = "
        f"{t['balancing_payment_2025_26']} to finish 2025-26 + {t['payment_on_account_each']} first payment on account; "
        f"a second {t['due_31_jul_2027']} on 31 Jul 2027; this year's tax on the flats about {t['tax_on_flats_2026_27']}, "
        f"so about {t['estimated_balancing_31_jan_2028']} more on 31 Jan 2028.",
        "AGENT STATEMENTS (Hollybush; amount to landlord, costs negative):",
    ]
    for s in d["statements"]:
        out.append(f"- {s['number']} ({s['period']}), paid {s['payout_date']}: payout {s['payout']}")
        for l in s["lines"]:
            out.append(f"    {l['flat']}: {l['text'][:58]} {l['amount']}")
    if d["comparisons"]:
        out.append("COMPARISONS (already proved): " + " ".join(d["comparisons"]))
    out.append("ISSUES FOUND:")
    for i in d["issues"]:
        out.append(f"- [{i['severity']}] {i['title']}" + (f"; up to {i['at_risk']} at risk" if i["at_risk"] else "")
                   + (f"; proposed: {i['proposed_action']}" if i["proposed_action"] else ""))
    if d["left_out"]:
        out.append("LEFT OUT OF THE FIGURES: " + " ".join(d["left_out"]))
    out.append("HMRC QUARTERLY UPDATES: " + "; ".join(
        f"to {o['period_end']} " + (f"received {o['received']}" if o["status"] == "fulfilled" else f"open, due {o['due']}") for o in d["obligations"]))
    out.append("THE RECORDS CAN'T TELL: " + " ".join(d["cannot_tell"]))
    text = "\n".join(out)
    return text if len(text) <= 5400 else text[:5380].rsplit("\n", 1)[0] + "\n(more in GET /context)"


def client_certificate_ids(client: str) -> list[str]:
    """Ids of the verified certificates behind this client's digest."""
    if client != "carter":
        from alfie.agent import orchestrator

        return sorted(set(orchestrator.cached("overview", client).get("certificate_ids", [])))
    e = _engine(client)
    ids: list[str] = []
    for cert in ((e["close"].get("proofs") or {}).get("certificates") or []):
        if cert.get("id") and cert.get("verified"):
            ids.append(cert["id"])
    ids += [i for i in e["advise"].get("certificate_ids", []) if i]
    for ev in e["issues"]:
        ids += [i for i in (ev.certificate_ids or []) if i]
    for st in pipeline(client)["stages"]:
        ids += [i for i in st.get("certificate_ids", []) if i]
    ids += comparisons(client)["certificate_ids"]
    return sorted(set(ids))
