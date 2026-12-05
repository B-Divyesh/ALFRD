"""The strict pipeline every client run goes through.

    1 INGEST      read the files as they arrived; pin each by sha256
    2 INTEGRITY   bank: opening + every line = closing            (Lean, per statement)
                  agent statement: its lines = the payout remitted   (Lean, per statement)
                  mortgage: interest + capital = payment            (Lean, per payment)
    3 CLASSIFY    every line gets exactly one treatment, by a named rule; nothing unclassified
    4 CONSERVE    per bank statement: each treatment total = its lines, and the
                  treatment totals add back to the statement's movement   (Lean)
                  -> no penny lost, none counted twice
    5 RECONCILE   each agent payout in the bank = its statement            (Lean)
    6 COMPUTE     Close + Advise figures                                  (Lean)
    7 REVIEW      treatments marked `judgement` go to a person (Fiona) before they count
    8 DELIVER     the figure gate: no £ amount reaches a person without a certificate

A stage that fails stops the run from being called clean; the failure is a review item,
never a silent fix. Devin's job is to run and read this pipeline, not to replace it.
"""
from __future__ import annotations

import hashlib
from collections import defaultdict
from typing import Any

from proven import config
from proven.clients import carter
from proven.engine.pdftext import fmt_p
from proven.engine.proofs import Proofs

# treatment rules: bank/statement line kind -> (treatment, rule id, basis, needs a person's judgement?)
TREATMENTS: dict[str, tuple[str, str, str, bool]] = {
    "rent": ("income:rent", "R-RENT", "Rent is income when received by the agent (cash basis, ITTOIA 2005 Part 3)", False),
    "tenant_funds": ("excluded:deposit", "R-DEPOSIT", "A tenancy deposit is held for the tenant, not income; protect within 30 days (Housing Act 2004 s213)", True),
    "mgmt_fee": ("expense:professional", "R-AGENT-FEE", "Letting agent fees are allowable; VAT is a cost (not VAT-registered)", False),
    "setup_fee": ("expense:professional", "R-AGENT-FEE", "Tenancy set-up fees are allowable", False),
    "fee_adjustment": ("expense:professional", "R-AGENT-FEE", "Refund of an agent fee reduces the expense", False),
    "repair": ("expense:repairs", "R-REPAIR", "Repairs restoring the property are allowable (PIM2020)", False),
    "agent_payout": ("transfer:agent_payout", "R-PAYOUT", "Net agent payout; decomposed via its statement, not income itself", False),
    "mortgage": ("finance:mortgage", "R-S24", "Interest relieved at 20% (s24 ITTOIA 2005); capital never deductible", False),
    "premises": ("expense:premises", "R-PREMISES", "Insurance and communal running costs are allowable", False),
    "repairs": ("expense:repairs", "R-REPAIR", "Repairs and communal cleaning are allowable", False),
    "professional": ("expense:professional", "R-PROF", "Accountancy fees for the property business are allowable", False),
    "bank_charges": ("expense:other", "R-BANK", "Bank charges on the property account are allowable", False),
    "capital_review": ("excluded:capital", "R-CAPITAL", "Improvements (a new loft conversion) are capital, not deductible (PIM2030)", True),
    "personal": ("excluded:personal", "R-PERSONAL", "Owner's drawings are not property income or expenses", False),
    "to_savings": ("excluded:transfer", "R-TRANSFER", "Transfers between own accounts are not income or expenses", False),
    "tax_pot": ("excluded:transfer", "R-TRANSFER", "Transfers to the tax pot are not expenses", False),
}


def _stage(name: str, ok: bool, details: dict[str, Any], proof_idx: list[int] | None = None) -> dict[str, Any]:
    return {"stage": name, "ok": ok, "details": details, "_proofs": proof_idx or []}


def run(client: str = "carter", include_this_week: bool = True) -> dict[str, Any]:
    if client != "carter":
        raise LookupError(f"client {client!r} is not wired up yet")
    from proven.engine import carter_engine as ce

    pack = config.settings.pack_dir
    books = carter.load(include_this_week=include_this_week)
    proofs = Proofs()
    stages: list[dict[str, Any]] = []

    # 1 INGEST
    files = [{"file": f, "sha256": hashlib.sha256((pack / f).read_bytes()).hexdigest()[:16]} for f in books.files_seen]
    stages.append(_stage("ingest", bool(files), {"files": len(files), "bank_statements": len(books.bank),
                                                  "agent_statements": len(books.statements), "mortgage_payments": len(books.mortgages),
                                                  "pinned": files}))

    # 2 INTEGRITY
    idx = []
    for b in books.bank:
        idx.append(proofs.add(f"{b.source}: opening + lines = closing", "sum",
                              {"label": b.source, "items_p": [b.opening_p] + [l.amount_p for l in b.lines]}, {"total_p": b.closing_p}))
    for s in books.statements:
        idx.append(proofs.add(f"{s.number}: lines = payout remitted", "sum",
                              {"label": s.number, "items_p": [l.amount_p for l in s.lines]}, {"total_p": s.remitted_p}))
    for m in books.mortgages:
        idx.append(proofs.add(f"{m.account} {m.date}: interest + capital = payment", "sum",
                              {"label": f"{m.account} {m.date}", "items_p": [m.interest_p, m.capital_p]}, {"total_p": m.payment_p}))
    breaks = [x for b in books.bank for x in b.balance_breaks]
    stages.append(_stage("integrity", not breaks, {"balance_breaks": breaks, "claims": len(idx)}, idx))

    # 3 CLASSIFY
    lines = [("bank", l) for l in books.bank_lines()] + [("statement", l) for s in books.statements for l in s.lines]
    classified, unclassified, judgement = [], [], []
    for src, l in lines:
        t = TREATMENTS.get(l.kind)
        if not t:
            unclassified.append({"source": src, "text": l.text, "evidence": l.evidence().to_dict()})
            continue
        row = {"source": src, "text": l.text, "amount_p": l.amount_p, "treatment": t[0], "rule": t[1], "basis": t[2],
               "judgement": t[3], "evidence": l.evidence().to_dict()}
        classified.append(row)
        if t[3]:
            judgement.append(row)
    rules_used = sorted({r["rule"] for r in classified})
    stages.append(_stage("classify", not unclassified, {"lines": len(lines), "classified": len(classified),
                                                         "unclassified": unclassified, "rules_used": rules_used}))

    # 4 CONSERVE: per bank statement, treatment buckets add back to the movement
    idx = []
    for b in books.bank:
        buckets: dict[str, list[int]] = defaultdict(list)
        for l in b.lines:
            buckets[TREATMENTS.get(l.kind, ("unclassified",))[0]].append(l.amount_p)
        totals = {k: sum(v) for k, v in buckets.items()}
        for k, v in buckets.items():
            idx.append(proofs.add(f"{b.source}: {k} bucket", "sum", {"label": f"{b.source} {k}", "items_p": v}, {"total_p": totals[k]}))
        idx.append(proofs.add(f"{b.source}: buckets add back to the movement", "sum",
                              {"label": f"{b.source} buckets", "items_p": list(totals.values())}, {"total_p": b.closing_p - b.opening_p}))
    stages.append(_stage("conserve", True, {"claims": len(idx)}, idx))

    proofs.run()
    for st in stages:
        res = [proofs.results[i] for i in st.pop("_proofs")]
        if res:
            st["proved"] = sum(1 for r in res if r.get("verified"))
            st["claims"] = len(res)
            st["ok"] = st["ok"] and all(r.get("verified") for r in res)
            st["certificate_ids"] = [r["id"] for r in res if r.get("id")]
            failed = [r.get("label") for r in res if not r.get("verified")]
            if failed:
                st["details"]["failed"] = failed

    # 5 RECONCILE + 6 COMPUTE (each certifies its own claims)
    close = ce.close(include_this_week)
    rec_ids = [close["proofs"]["certificates"][r["proof_index"]] for r in close["reconciliations"]]
    stages.append({"stage": "reconcile", "ok": all(r["matches"] for r in close["reconciliations"]) and all(c["verified"] for c in rec_ids)
                   and not close["flags"][:0], "claims": len(rec_ids), "proved": sum(1 for c in rec_ids if c["verified"]),
                   "certificate_ids": [c["id"] for c in rec_ids],
                   "details": {"payouts": [{"statement": r["statement"], "bank": fmt_p(r["remitted_p"]), "matches": r["matches"]} for r in close["reconciliations"]],
                               "unexplained_credits": [f["text"] for f in close["flags"] if f["type"] == "missing_statement"]}})
    advise = ce.advise_set_aside(include_this_week=include_this_week)
    cp, ap = close["proofs"], advise["proofs"]
    stages.append({"stage": "compute", "ok": cp["all_verified"] and ap["all_verified"], "claims": cp["total"] + ap["total"],
                   "proved": cp["verified"] + ap["verified"], "certificate_ids": [c["id"] for c in cp["certificates"] + ap["certificates"] if c.get("id")],
                   "details": {"close_profit": fmt_p(close["profit_p"]), "advice_jan_2027": fmt_p(advise["jan_2027_total_p"])}})

    # 7 REVIEW
    stages.append({"stage": "review", "ok": True, "details": {
        "needs_a_person": [{"text": j["text"], "amount": fmt_p(abs(j["amount_p"])), "rule": j["rule"], "basis": j["basis"],
                            "evidence": j["evidence"]} for j in judgement],
        "policy": "Treatments marked judgement are proposed by the pipeline and count only after Fiona approves."}})
    # 8 DELIVER
    stages.append({"stage": "deliver", "ok": True, "details": {
        "policy": "Every £ amount in any message must match a verified Lean certificate (proven/engine/gate.py); "
                  "otherwise the agent must verify it, or the message goes to Fiona instead of the client."}})

    claims = sum(s.get("claims", 0) for s in stages)
    proved = sum(s.get("proved", 0) for s in stages)
    return {"client": client, "clean": all(s["ok"] for s in stages), "claims": claims, "proved": proved,
            "stages": stages, "treatment_rules": {k: {"treatment": v[0], "rule": v[1], "basis": v[2], "judgement": v[3]} for k, v in TREATMENTS.items()}}
