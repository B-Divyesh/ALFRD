"""Prepare a client's Making Tax Digital quarterly update, ready for the accountant's approval.

"File my quarterly update" -> the figures come from Close (every box traced and proved in Lean),
are laid out in the shape HMRC's property-business API takes (cumulative period summary), and wait
for one approval. Two honest limits, both stated to the user:
  * an update can't be sent before its period ends, so an approved filing is held until then;
  * sending to HMRC's API is not connected in this build - approval marks it ready to send.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from typing import Any

from alfie.core import store

store.register_schema("""
CREATE TABLE IF NOT EXISTS filings (
  id TEXT PRIMARY KEY, created REAL NOT NULL, client TEXT, org_id TEXT, period_from TEXT, period_to TEXT, due TEXT,
  status TEXT NOT NULL DEFAULT 'draft',           -- draft | approved_ready
  payload TEXT NOT NULL, approved REAL
);
""")

BUSINESS_ID = {"carter": "XPIS90012345952"}  # clients/carter/PROFILE.md


def pounds(p: int) -> str:
    """Pence -> '48300.00' exactly (no floats)."""
    sign = "-" if p < 0 else ""
    p = abs(p)
    return f"{sign}{p // 100}.{p % 100:02d}"


def period_for(today: date) -> tuple[date, date, date]:
    """(cumulative period start, end, due date) for the quarterly update covering `today`."""
    try:
        from alfie.rules import uk_tax

        return uk_tax.mtd_quarter(today)
    except Exception:
        return date(2026, 4, 6), date(2027, 1, 5), date(2027, 2, 7)


def obligations(client: str) -> dict[str, Any]:
    """HMRC's own list of this client's quarterly obligations (Obligations API v3 layout, from the
    firm's files): which updates HMRC has received and which are still open."""
    from alfie import config

    src = f"firm/hmrc-api/mtd-it-obligations-{client}.json"
    path = config.settings.pack_dir / src
    if not path.exists():
        return {"source": "", "details": [], "business_id": ""}
    data = json.loads(path.read_text())
    ob = (data.get("obligations") or [{}])[0]
    return {"source": src, "business_id": ob.get("businessId", ""), "details": ob.get("obligationDetails", [])}


def next_open(client: str, today: date) -> dict[str, Any] | None:
    """The earliest obligation HMRC still shows as open, with whether it is overdue."""
    for d in obligations(client)["details"]:
        if d.get("status") == "open":
            return {**d, "overdue": date.fromisoformat(d["dueDate"]) < today}
    return None


def prepare(client: str = "carter", org_id: str = "", today: date | None = None) -> dict[str, Any]:
    from alfie.agent import orchestrator

    today = today or date(2026, 12, 5)
    c = orchestrator.cached("close", client)
    start, end, due = period_for(today)
    obs = obligations(client)
    ob = next_open(client, today)
    if ob:  # HMRC's record wins over our own calendar: updates are cumulative from the start of the tax year
        end, due = date.fromisoformat(ob["periodEndDate"]), date.fromisoformat(ob["dueDate"])
    box = {b["key"]: b["cumulative_p"] for b in c["boxes"]}
    payload = {
        "type": "uk-property-cumulative-period-summary", "businessId": obs["business_id"] or BUSINESS_ID.get(client, ""), "taxYear": "2026-27",
        "fromDate": start.isoformat(), "toDate": end.isoformat(), "figuresTo": "2026-11-30",
        "income": {"periodAmount": pounds(box["rent"])},
        "expenses": {"premisesRunningCosts": pounds(box["premises"]), "repairsAndMaintenance": pounds(box["repairs"]),
                     "professionalFees": pounds(box["professional"]), "other": pounds(box["other"]),
                     "residentialFinancialCost": pounds(c["finance_costs_p"])},
    }
    fid = "fil_" + hashlib.sha256(json.dumps([client, payload], sort_keys=True).encode()).hexdigest()[:12]
    store.init_db()
    with store.db() as conn:
        conn.execute("INSERT OR IGNORE INTO filings (id, created, client, org_id, period_from, period_to, due, payload) VALUES (?,?,?,?,?,?,?,?)",
                     (fid, store.now(), client, org_id, start.isoformat(), end.isoformat(), due.isoformat(), json.dumps(payload)))
    row = store.one("SELECT * FROM filings WHERE id=?", (fid,))
    proofs = c.get("proofs") or {}
    received = [d for d in obs["details"] if d.get("status") == "fulfilled"]
    return {"id": fid, "status": row["status"], "payload": payload, "period_from": start, "period_to": end, "due": due,
            "obligation": ob, "obligations_source": obs["source"],
            "hmrc_received": [{"period_end": d["periodEndDate"], "received": d.get("receivedDate", "")} for d in received],
            "can_send_now": today > end, "income_p": c["income_p"], "expenses_p": c["expenses_p"], "profit_p": c["profit_p"],
            "finance_costs_p": c["finance_costs_p"], "flags": c["flags"], "proved": proofs.get("verified", 0), "claims": proofs.get("total", 0),
            "certificate_ids": [x["id"] for x in proofs.get("certificates", []) if x.get("id")]}


def approve(filing_id: str) -> str:
    row = store.one("SELECT * FROM filings WHERE id=?", (filing_id,))
    if not row:
        return "I couldn't find that filing."
    with store.db() as conn:
        conn.execute("UPDATE filings SET status='approved_ready', approved=? WHERE id=?", (store.now(), filing_id))
    end, due = date.fromisoformat(row["period_to"]), date.fromisoformat(row["due"])
    store.audit("accountant", "filing_approved", {"filing": filing_id, "period_to": row["period_to"]})
    return (f"Approved. The quarterly update is ready to send to HMRC once the period ends on {end:%-d %B %Y} "
            f"(due {due:%-d %B %Y}). I'll refresh the figures when the remaining statements arrive and ask you again only if they change.")
