"""Any Keane & Keith client, from the files every client has.

The deep tax logic lives in `carter_engine` (Helen Carter). This module gives every client a real,
proved experience from what the pack provides for all of them:

  * the bank lines in the common shape (`starter/data/bank_lines.jsonl`, each with its source file + row);
  * the firm's own list of open questions (`firm/query-lists/…xlsx`) and this week's replies;
  * HMRC's obligations and VAT records for the client (`firm/hmrc-api/`).

Money is int pence (converted with Decimal, never float maths). Every total is restated as a Lean
claim through `Proofs`; long lists are proved in chunks whose totals are then proved to add up.
"""
from __future__ import annotations

import email
import functools
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from email import policy
from pathlib import Path
from typing import Any

from alfie import config
from alfie.core.models import Event, Evidence, Severity
from alfie.engine.pdftext import fmt_p
from alfie.engine.proofs import Proofs

QUARTER = (date(2026, 9, 1), date(2026, 11, 30))
MONTHS = [(2026, 9, "September"), (2026, 10, "October"), (2026, 11, "November")]
CHUNK = 40  # Lean proves a sum of this many items in one claim comfortably

CLIENTS: dict[str, dict[str, str]] = {
    "carter": {"person": "Helen Carter", "business": "Helen Carter (landlord, three flats)", "sheet": "Helen Carter",
               "line": "A landlord with three flats in Walthamstow. The full tax answer, filing and nine explainer videos."},
    "larkhall": {"person": "Maya Fernandes", "business": "Larkhall Coffee Roasters Ltd", "sheet": "Larkhall Coffee Roasters Ltd",
                 "line": "A coffee roaster in Stockwell: cafes, a market stall and online sales."},
    "hughes": {"person": "Sam Hughes", "business": "Hughes Build & Renovate", "sheet": "Hughes Build & Renovate",
               "line": "A builder in Croydon working for two contractors and for homeowners."},
    "marram-moth": {"person": "Ellie Marsh", "business": "Marram & Moth Ltd", "sheet": "Marram & Moth Ltd",
                    "line": "Prints and homeware from Margate, sold on Shopify and Etsy."},
    "jordan-lee": {"person": "Jordan Lee", "business": "Jordan Lee (freelance motion designer)", "sheet": "Jordan Lee",
                   "line": "A freelance motion designer in Manchester with UK and US clients."},
}


def known(client: str) -> bool:
    return client in CLIENTS and (config.settings.pack_dir / "clients" / client).exists()


def owner(client: str) -> tuple[str, str]:
    """(person's name, business name), read from the client's PROFILE.md with the known names as a fallback."""
    spec = CLIENTS.get(client, {"person": client, "business": client})
    person, business = spec["person"], spec["business"]
    prof = config.settings.pack_dir / "clients" / client / "PROFILE.md"
    if prof.exists():
        text = prof.read_text()
        m = re.search(r"\*\*(?:Proprietor|Sole director & shareholder|Director & Sole Shareholder|Client Name|Client):\*\*\s*([A-Z][\w'-]+(?: [A-Z][\w'-]+)+)", text)
        if m:
            person = m.group(1).strip()
    return person, business


def pence(x: Any) -> int:
    return int((Decimal(str(x)) * 100).to_integral_value())


@functools.lru_cache(maxsize=4)
def _all_lines(path: str, mtime: float) -> tuple[dict[str, Any], ...]:
    out = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            raw = raw.strip()
            if raw:
                out.append(json.loads(raw))
    return tuple(out)


def lines(client: str) -> list[dict[str, Any]]:
    """The client's bank lines for the open quarter (September to November 2026), oldest first."""
    path = config.settings.pack_dir / "starter" / "data" / "bank_lines.jsonl"
    if not path.exists():
        return []
    rows = []
    for r in _all_lines(str(path), path.stat().st_mtime):
        if r.get("client") != client or not str(r.get("source", {}).get("file", "")).startswith("clients/"):
            continue
        d = date.fromisoformat(r["date"])
        if QUARTER[0] <= d <= QUARTER[1]:
            rows.append({**r, "_date": d, "_p": pence(r.get("amount_gbp", r.get("amount", 0)))})
    rows.sort(key=lambda r: (r["_date"], r["id"]))
    return rows


def _where(r: dict[str, Any]) -> str:
    s = r.get("source", {})
    return f"row {s['row']}" if "row" in s else f"page {s.get('page')}, line {s.get('line')}"


def evidence(r: dict[str, Any]) -> Evidence:
    return Evidence(r["source"]["file"], _where(r), f"{r['_date']:%d/%m/%Y} {r['description']}", r["_p"])


def prove_sum(proofs: Proofs, label: str, items: list[int], total: int) -> None:
    """Prove items add up to total. Long lists are proved in chunks, then the chunk totals are proved to add up."""
    if len(items) <= CHUNK:
        proofs.add(label, "sum", {"label": label, "items_p": list(items)}, {"total_p": total})
        return
    parts = []
    for i in range(0, len(items), CHUNK):
        chunk = items[i:i + CHUNK]
        parts.append(sum(chunk))
        proofs.add(f"{label} (lines {i + 1}-{i + len(chunk)})", "sum", {"label": label, "items_p": chunk}, {"total_p": parts[-1]})
    proofs.add(label, "sum", {"label": label, "items_p": parts}, {"total_p": total})


def _compute(client: str) -> dict[str, Any]:
    rows = lines(client)
    person, business = owner(client)
    months = []
    for y, m, name in MONTHS:
        mine = [r for r in rows if (r["_date"].year, r["_date"].month) == (y, m)]
        ins = [r["_p"] for r in mine if r["_p"] > 0]
        outs = [r["_p"] for r in mine if r["_p"] < 0]
        files = sorted({r["source"]["file"] for r in mine})
        months.append({"month": name, "in_p": sum(ins), "out_p": -sum(outs), "net_p": sum(ins) + sum(outs), "lines": len(mine),
                       "files": files, "_ins": ins, "_outs": outs})
    by_in: dict[str, list[int]] = defaultdict(list)
    by_out: dict[str, list[int]] = defaultdict(list)
    own_out: list[int] = []
    for r in rows:
        if _is_self(r, person):  # the owner moving their own money is neither a customer nor a supplier
            if r["_p"] < 0:
                own_out.append(r["_p"])
            continue
        (by_in if r["_p"] > 0 else by_out)[r.get("counterparty") or r["description"]].append(r["_p"])
    payers = sorted(({"counterparty": k, "amount_p": sum(v), "count": len(v), "_items": v} for k, v in by_in.items()), key=lambda x: -x["amount_p"])[:3]
    payees = sorted(({"counterparty": k, "amount_p": -sum(v), "count": len(v), "_items": v} for k, v in by_out.items()), key=lambda x: -x["amount_p"])[:3]
    big_in = sorted((r for r in rows if r["_p"] > 0), key=lambda r: -r["_p"])[:3]
    big_out = sorted((r for r in rows if r["_p"] < 0), key=lambda r: r["_p"])[:3]
    total_in, total_out = sum(m["in_p"] for m in months), sum(m["out_p"] for m in months)
    return {"client": client, "name": person, "business": business, "period": "1 September to 30 November 2026",
            "months": months, "in_p": total_in, "out_p": total_out, "net_p": total_in - total_out, "lines": len(rows),
            "top_payers": payers, "top_payees": payees, "own_out_p": -sum(own_out), "_own_out": own_out,
            "biggest_in": [{"description": r["description"], "amount_p": r["_p"], "date": r["_date"].isoformat(), "evidence": evidence(r).to_dict()} for r in big_in],
            "biggest_out": [{"description": r["description"], "amount_p": -r["_p"], "date": r["_date"].isoformat(), "evidence": evidence(r).to_dict()} for r in big_out]}


def _is_self(r: dict[str, Any], person: str) -> bool:
    text = f"{r.get('counterparty', '')} {r.get('description', '')}".lower()
    first, last = person.lower().split()[0], person.lower().split()[-1]
    if "drawings" in text or "personal tfr" in text:
        return True
    return bool(re.search(rf"\b({re.escape(first)}|{re.escape(first[0])})\s+{re.escape(last)}\b", text))


def add_claims(proofs: Proofs, d: dict[str, Any]) -> None:
    """Every figure in an overview as Lean claims (shared by `overview` and the cash explainer)."""
    for m in d["months"]:
        prove_sum(proofs, f"{m['month']}: money in", m["_ins"], m["in_p"])
        prove_sum(proofs, f"{m['month']}: money out", m["_outs"], -m["out_p"])
        proofs.add(f"{m['month']}: net movement", "sum", {"label": "net", "items_p": [m["in_p"], -m["out_p"]]}, {"total_p": m["net_p"]})
    proofs.add("Money in, September to November", "sum", {"label": "in", "items_p": [m["in_p"] for m in d["months"]]}, {"total_p": d["in_p"]})
    proofs.add("Money out, September to November", "sum", {"label": "out", "items_p": [m["out_p"] for m in d["months"]]}, {"total_p": d["out_p"]})
    proofs.add("Net movement, September to November", "difference", {"a_p": d["in_p"], "b_p": d["out_p"]}, {"diff_p": d["net_p"]})
    for p in d["top_payers"]:
        prove_sum(proofs, f"Received from {p['counterparty']}", p["_items"], p["amount_p"])
    for p in d["top_payees"]:
        prove_sum(proofs, f"Paid to {p['counterparty']}", p["_items"], -p["amount_p"])
    if d.get("_own_out"):
        prove_sum(proofs, "Taken out by the owner", d["_own_out"], -d["own_out_p"])


def _public(d: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in d.items() if not k.startswith("_")}
    out["months"] = [{k: v for k, v in m.items() if not k.startswith("_")} for m in d["months"]]
    out["top_payers"] = [{k: v for k, v in p.items() if not k.startswith("_")} for p in d["top_payers"]]
    out["top_payees"] = [{k: v for k, v in p.items() if not k.startswith("_")} for p in d["top_payees"]]
    return out


def overview(client: str, certify: bool = True, **_: Any) -> dict[str, Any]:
    """Money in, out and net for the open quarter, the biggest payers and payees, each total proved."""
    if not known(client):
        raise LookupError(f"I don't have records for a client called {client!r}.")
    d = _compute(client)
    proofs = Proofs()
    add_claims(proofs, d)
    if certify:
        proofs.run()
    out = _public(d)
    out["proofs"] = proofs.summary() if certify else None
    out["certificate_ids"] = proofs.ids() if certify else []
    out["flags"] = []
    return out


# ----------------------------------------------------------------------------- the firm's questions and this week's replies

_STOP = {"london", "supply", "south", "print", "station", "petrol", "direct", "banner", "packaging", "brixton", "bank", "studio", "media",
         "could", "would", "these", "three", "there", "their", "which", "about", "after", "still", "showing", "though", "please",
         "online", "payment", "payments", "received", "receipt", "receipts", "business", "personal", "regular", "month", "statement",
         "invoice", "account", "october", "november", "september", "august", "matching", "reference", "missing"}


def questions(client: str) -> list[dict[str, Any]]:
    path = config.settings.pack_dir / "firm" / "query-lists" / "Query lists Nov 2026.xlsx"
    if not path.exists() or client not in CLIENTS:
        return []
    import openpyxl

    ws = openpyxl.load_workbook(path, data_only=True, read_only=True).active
    out = []
    for i, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if i == 1 or not row or str(row[1] or "").strip() != CLIENTS[client]["sheet"]:
            continue
        q = re.sub(r"^\s*\d+\.\s*", "", str(row[5] or "").strip())
        out.append({"n": int(row[4] or len(out) + 1), "question": q, "sent": str(row[0] or ""), "by": str(row[2] or ""),
                    "channel": str(row[3] or ""), "status": str(row[6] or ""),
                    "evidence": Evidence(str(path.relative_to(config.settings.pack_dir)), f"row {i}", q[:160]).to_dict()})
    return out


def replies(client: str) -> list[dict[str, Any]]:
    """What the client (or someone answering for them) sent this week: voice-note transcripts and emails."""
    base = config.settings.pack_dir / "this-week" / client
    out = []
    for p in sorted((base / "transcripts").glob("*.txt")) if (base / "transcripts").exists() else []:
        out.append({"kind": "voice note", "file": str(p.relative_to(config.settings.pack_dir)), "from": owner(client)[0], "text": p.read_text().strip()})
    for p in sorted((base / "email").glob("*.eml")) if (base / "email").exists() else []:
        msg = email.message_from_bytes(p.read_bytes(), policy=policy.default)
        body = msg.get_body(preferencelist=("plain",))
        text = (body.get_content() if body else "").strip()
        out.append({"kind": "email", "file": str(p.relative_to(config.settings.pack_dir)), "from": str(msg.get("From", "")), "subject": str(msg.get("Subject", "")),
                    "text": re.sub(r"\n{3,}", "\n\n", text)})
    return out


def _amount_variants(q: str) -> list[str]:
    from alfie.channels.voice import number_words

    out: list[str] = []
    for m in re.finditer(r"(?:£|GBP\s*|\$)\s?(\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d{2}))?", q):
        pounds, pp = int(m.group(1).replace(",", "")), int(m.group(2) or 0)
        words = number_words(pounds).replace("-", " ")
        out.append(words)  # how people say it in a voice note
        if pp:  # written with pence: only the exact figure counts ("68" alone could be anything)
            out += [f"{pounds:,}.{pp:02d}", f"{pounds}.{pp:02d}", f"{words} {number_words(pp).replace('-', ' ')}"]
        elif pounds >= 100:
            out += [f"{pounds:,}", str(pounds)]
        if pounds % 1000 == 0 and pounds:
            out.append(f"{number_words(pounds // 1000)} grand")
    return out


def _has_amount(variant: str, body: str) -> bool:
    v = variant.lower()
    if v[0].isdigit():
        return bool(re.search(rf"(?<![\d,.]){re.escape(v)}(?:\.\d\d)?(?![\d,])", body))
    return f" {v} " in body


def _names(q: str) -> list[str]:
    return [w.lower() for w in re.findall(r"\b[A-Z][A-Za-z]{4,}\b", q) if w.lower() not in _STOP]


def _norm(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9,. ]+", " ", text.lower().replace("-", " ")) + " "


def chase(client: str, **_: Any) -> dict[str, Any]:
    """The firm's open questions, which of them this week's replies mention, and one message for the rest."""
    if not known(client):
        raise LookupError(f"I don't have records for a client called {client!r}.")
    person, business = owner(client)
    qs, rs = questions(client), replies(client)
    items = []
    for q in qs:
        mentions = []
        names, amounts = _names(q["question"]), _amount_variants(q["question"])
        for r in rs:
            if re.match(r"\s*(fw|fwd)\b", r.get("subject", ""), re.I):
                continue  # a forwarded email is something new, not an answer to our questions
            body = _norm(r["text"])
            hit = next((n for n in names if len(n) >= 6 and re.search(rf"\b{re.escape(n)}", body)), None) \
                or next((a for a in amounts if _has_amount(a, body)), None)
            if not hit:
                continue
            sentence = next((s.strip() for s in re.split(r"(?<=[.!?])\s+", r["text"]) if (_has_amount(hit, _norm(s)) or hit in _norm(s))), r["text"][:200])
            mentions.append({"kind": r["kind"], "from": r["from"], "file": r["file"], "excerpt": sentence[:300]})
        status = "no reply yet" if not mentions else ("two replies mention this - compare them" if len(mentions) > 1 else "a reply appears to answer this")
        items.append({**q, "status_now": status, "mentions": mentions})
    still = [i for i in items if not i["mentions"]]
    first = person.split()[0]
    draft = ""
    if still:
        draft = (f"Hi {first}, it's Keane & Keith. Thanks for the replies so far. {len(still)} thing{'s' if len(still) != 1 else ''} still open:\n"
                 + "\n".join(f"{n}. {i['question'].splitlines()[0]}" for n, i in enumerate(still, 1))
                 + "\nReply here or send a voice note, whichever's easier.")
    return {"client": client, "name": person, "business": business, "route": "chase", "items": items, "replies": rs,
            "still_open": [{"question": i["question"]} for i in still], "draft_message": draft,
            "cleared": len(items) - len(still), "total": len(items)}


# ----------------------------------------------------------------------------- what HMRC expects, and when


def deadlines(client: str, today: date | None = None, **_: Any) -> dict[str, Any]:
    if not known(client):
        raise LookupError(f"I don't have records for a client called {client!r}.")
    today = today or date(2026, 12, 5)
    base = config.settings.pack_dir / "firm" / "hmrc-api"
    items: list[dict[str, Any]] = []

    def add(kind: str, start: str, end: str, due: str, status: str, received: str, src: str) -> None:
        open_ = status.lower() in ("o", "open")
        d_end, d_due = date.fromisoformat(end), date.fromisoformat(due)
        if open_:
            text = f"{kind} for the period to {d_end:%-d %B %Y}: open, due {d_due:%-d %B %Y}" + (" - OVERDUE" if d_due < today else "")
        else:
            text = f"{kind} for the period to {d_end:%-d %B %Y}: received by HMRC" + (f" on {date.fromisoformat(received):%-d %B %Y}" if received else "")
        items.append({"kind": kind, "period_start": start, "period_end": end, "due": due, "open": open_, "received": received, "text": text,
                      "evidence": Evidence(src, f"period ending {end}", text).to_dict()})

    vat = base / f"vat-obligations-{client}.json"
    if vat.exists():
        for o in json.loads(vat.read_text()).get("obligations", []):
            add("VAT return", o["start"], o["end"], o["due"], o.get("status", ""), o.get("received", ""), str(vat.relative_to(config.settings.pack_dir)))
    mtd = base / f"mtd-it-obligations-{client}.json"
    if mtd.exists():
        for ob in json.loads(mtd.read_text()).get("obligations", []):
            for o in ob.get("obligationDetails", []):
                add("Quarterly update (Making Tax Digital)", o["periodStartDate"], o["periodEndDate"], o["dueDate"], o.get("status", ""),
                    o.get("receivedDate", ""), str(mtd.relative_to(config.settings.pack_dir)))
    if not vat.exists():  # sole traders and landlords: the Self Assessment date applies whatever else is on file
        text = "Self Assessment for 2025-26: file and pay by 31 January 2027"
        items.append({"kind": "Self Assessment", "period_start": "2025-04-06", "period_end": "2026-04-05", "due": "2027-01-31", "open": True, "received": "",
                      "text": text, "evidence": Evidence("reference/rates.md", "section 7", "Self Assessment filing and balancing payment deadline: 31 January").to_dict()})
    opens = sorted((i for i in items if i["open"]), key=lambda i: i["due"])
    done = sorted((i for i in items if not i["open"]), key=lambda i: i["due"], reverse=True)[:2]
    return {"client": client, "name": owner(client)[0], "open": opens, "recent": done, "items": opens + done}


# ----------------------------------------------------------------------------- modest checks on the bank


def issues(client: str, **_: Any) -> list[Event]:
    """Low-false-positive checks only: possible duplicate payments, and bank lines the firm has already asked about."""
    if not known(client):
        raise LookupError(f"I don't have records for a client called {client!r}.")
    rows = lines(client)
    person, business = owner(client)
    events: list[Event] = []
    seen: set[tuple] = set()
    outs = [r for r in rows if r["_p"] <= -2000 and r.get("type") not in ("transfer", "cash")]
    for i, a in enumerate(outs):
        for b in outs[i + 1:]:
            if b["_date"] - a["_date"] > timedelta(days=3):
                break
            key = (a.get("counterparty"), a["_p"])
            if a.get("counterparty") and key == (b.get("counterparty"), b["_p"]) and a["id"] != b["id"] and key not in seen:
                seen.add(key)
                events.append(Event(
                    kind="anomaly", client=client, audience="accountant", severity=Severity.NORMAL, exposure_p=-a["_p"],
                    title=f"{business}: possible duplicate payment of {fmt_p(-a['_p'])} to {a['counterparty']}",
                    body=(f"{fmt_p(-a['_p'])} went to {a['counterparty']} on {a['_date']:%-d %B} and again on {b['_date']:%-d %B}. "
                          f"It may be two real purchases; worth one look before it's booked twice."),
                    evidence=[evidence(a), evidence(b)], requires_confirmation=False,
                    data={"dedupe_key": f"{client}-dup-{a['id']}-{b['id']}"}))
    for q in questions(client):
        amounts = [pence(m.group(1).replace(",", "") + "." + (m.group(2) or "00"))
                   for m in re.finditer(r"(?:£|GBP\s*)\s?(\d{1,3}(?:,\d{3})*|\d+)(?:\.(\d{2}))?", q["question"])]
        hits = [r for r in rows if abs(r["_p"]) in amounts]
        if len(hits) == 1 or (hits and len({abs(r["_p"]) for r in hits}) == len(hits)):
            ev = [evidence(r) for r in hits[:4]]
            events.append(Event(
                kind="chase", client=client, audience="accountant", severity=Severity.NORMAL,
                title=f"{business}: the firm is waiting on an answer about {fmt_p(abs(hits[0]['_p']))}",
                body=f"Asked on {q['sent']} by {q['by']}: {q['question'].splitlines()[0]} I found the bank line{'s' if len(hits) > 1 else ''} it refers to.",
                evidence=ev, requires_confirmation=False, data={"dedupe_key": f"{client}-query-{q['n']}"}))
    return events


# ----------------------------------------------------------------------------- words and documents


def summary_text(d: dict[str, Any]) -> str:
    first = d["name"].split()[0]
    rows = "\n".join(f"- {m['month']}: {fmt_p(m['in_p'])} in, {fmt_p(m['out_p'])} out" for m in d["months"])
    payer = d["top_payers"][0] if d["top_payers"] else None
    payee = d["top_payees"][0] if d["top_payees"] else None
    p = d.get("proofs") or {}
    move = f"up {fmt_p(d['net_p'])}" if d["net_p"] >= 0 else f"down {fmt_p(-d['net_p'])}"
    return (f"{first}, here's {d['business']} from 1 September to 30 November: {fmt_p(d['in_p'])} came in and {fmt_p(d['out_p'])} went out, "
            f"so the account is {move}.\n{rows}\n"
            + (f"- Biggest source: {payer['counterparty']}, {fmt_p(payer['amount_p'])}\n" if payer else "")
            + (f"- Biggest cost: {payee['counterparty']}, {fmt_p(payee['amount_p'])}\n" if payee else "")
            + (f"- Taken out by you: {fmt_p(d['own_out_p'])}\n" if d.get("own_out_p") else "")
            + (f"{p.get('verified', 0)}/{p.get('total', 0)} figures proved in Lean." if p else ""))


def doc_spec(d: dict[str, Any]) -> dict[str, Any]:
    proofs = (d.get("proofs") or {}).get("certificates", [])
    return {
        "title": f"{d['business']} - money in and out, September to November 2026",
        "subtitle": "Keane & Keith · prepared by Alfie · every total proved in Lean",
        "sections": [
            {"heading": "Month by month", "table": {"columns": ["Month", "Money in", "Money out", "Net", "Bank lines"], "money_cols": [1, 2, 3],
                                                     "rows": [[m["month"], m["in_p"], m["out_p"], m["net_p"], m["lines"]] for m in d["months"]]
                                                     + [["Total", d["in_p"], d["out_p"], d["net_p"], d["lines"]]]}},
            {"heading": "Where the money came from", "table": {"columns": ["From", "Amount", "Payments"], "money_cols": [1],
                                                                "rows": [[p["counterparty"], p["amount_p"], p["count"]] for p in d["top_payers"]]}},
            {"heading": "Where the money went", "table": {"columns": ["To", "Amount", "Payments"], "money_cols": [1],
                                                           "rows": [[p["counterparty"], p["amount_p"], p["count"]] for p in d["top_payees"]]}},
            {"heading": "Biggest single lines", "table": {"columns": ["Date", "Line", "Amount", "Source"], "money_cols": [2], "rows": [
                [b["date"], b["description"], b["amount_p"], f"{b['evidence']['file']} · {b['evidence']['locator']}"] for b in d["biggest_in"]]
                + [[b["date"], b["description"], -b["amount_p"], f"{b['evidence']['file']} · {b['evidence']['locator']}"] for b in d["biggest_out"]]}},
            {"heading": "Proofs (Lean kernel)", "table": {"columns": ["Claim", "Verified"], "rows": [
                [c["label"], "yes" if c.get("verified") else "NO"] for c in proofs[:40]]}},
        ],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Bank lines from the pack's common shape, each with its source file and row.",
    }
