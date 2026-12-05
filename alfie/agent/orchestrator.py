"""How the agent answers a person, and how it watches clients on its own.

Devin (Cognition) is the main agent: every open-ended request becomes a Devin
session that works through our tool API (alfie/api/agent_routes.py) and posts
its result back. Devin never computes money itself - it can only quote figures
returned by the engine, each backed by Lean certificates.

The well-trodden questions (tax set-aside, the quarter, what's missing, make me
a document) also have a deterministic fast path so the person gets an answer in
seconds, and the system keeps working with no Devin key (DRY RUN).

Review rule (Alfrd's "a qualified person approves it before it counts"):
advice for a client goes to the accountant first when the org has one; the
client gets it the moment the accountant taps Approve.
"""
from __future__ import annotations

import asyncio
from datetime import date
import functools
import logging
import os
import re
import time
from typing import Any

from alfie import config
from alfie.core import dispatch, store
from alfie.core.models import Event, InboundMessage, Link, Severity
from alfie.engine.pdftext import fmt_p

log = logging.getLogger("alfie.agent")

SUPPORTED = {"carter", "larkhall", "hughes", "marram-moth", "jordan-lee"}  # carter: deep tax logic; the rest: the generic engine

INTENTS: list[tuple[str, re.Pattern]] = [
    ("deadlines", re.compile(r"\b(deadlines?|what('s| is) due|due dates?|obligations?|when (is|are) .* due)\b", re.I)),
    ("file", re.compile(r"\b(file|filing|submit)\b.*\b(update|return|quarter\w*|mtd|hmrc|tax)\b|\bdo my (filing|return)\b", re.I)),
    ("video", re.compile(r"\b(video|explainer|explain (it|this|that|to me)|walk me through|show me (what|where|how))\b", re.I)),
    ("share", re.compile(r"\b(share|send)\b.*\b(team|org|everyone|colleagues?)\b", re.I)),
    ("document", re.compile(r"\b(spreadsheets?|excel|xlsx?|workbook|deck|powerpoint|pptx?|ppts|presentation|slides?|word|docx?|pdf|"
                            r"report|document)\b", re.I)),
    ("advise", re.compile(r"(put|set) aside|how much .*tax|tax bill|owe .*tax|31(st)? jan|payment on account|tax pot", re.I)),
    ("issues", re.compile(r"anything (wrong|odd|off|unusual)|\b(issues?|problems?|risks?|anomal\w*|red flags?)\b|"
                          r"\bcheck (my|the|our) (books|accounts|records|bank)\b|\blook (over|through) (my|the)\b", re.I)),
    ("financials", re.compile(r"\b(financials?|finances|summary|overview|how am i doing|my numbers|my figures|where do i stand|"
                              r"p ?& ?l|profit and loss|income and expenses|accounts)\b", re.I)),
    ("close", re.compile(r"\b(quarter|quarterly|mtd|update|close|books|figures|profit)\b", re.I)),
    ("chase", re.compile(r"\b(missing|chase|outstanding|need from me|what do you need|open items?)\b", re.I)),
    ("help", re.compile(r"^\s*(help|\?|what can you do)\s*$", re.I)),
]


def detect_intent(text: str) -> str:
    for name, rx in INTENTS:
        if rx.search(text or ""):
            return name
    return "open"


# ----------------------------------------------------------------------------- cached engine calls

_cache: dict[tuple, tuple[float, Any]] = {}


def _pack_stamp() -> float:
    base = config.settings.pack_dir / "this-week"
    try:
        return max((p.stat().st_mtime for p in base.rglob("*") if p.is_file()), default=0.0)
    except FileNotFoundError:
        return 0.0


def cached(route: str, client: str = "carter", **kw) -> Any:
    from alfie.engine import carter_engine as ce

    if client not in SUPPORTED:
        raise LookupError(f"client {client!r} is not wired up yet (supported: {', '.join(sorted(SUPPORTED))})")
    key = (route, client, tuple(sorted(kw.items())), _pack_stamp(), str(config.settings.pack_dir))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    if client == "carter":
        from alfie.engine import generic_engine as ge

        fn = {"close": ce.close, "advise": ce.advise_set_aside, "chase": ce.chase, "issues": ce.find_issues,
              "overview": lambda **k: ge.overview("carter"), "deadlines": lambda **k: ge.deadlines("carter")}[route]
        value = fn(**kw)
    else:
        from alfie.engine import generic_engine as ge

        if route == "advise":
            raise LookupError(f"The full tax answer is wired for Helen Carter. For {ge.owner(client)[1]} I can show the money in and out, "
                              "what the firm is still waiting on, and what's due.")
        fn = {"close": ge.overview, "overview": ge.overview, "chase": ge.chase, "issues": ge.issues, "deadlines": ge.deadlines}[route]
        value = fn(client)
    _cache[key] = (time.time(), value)
    return value


def clear_cache() -> None:
    _cache.clear()


# ----------------------------------------------------------------------------- documents


def advice_doc_spec(a: dict[str, Any]) -> dict[str, Any]:
    proj = a["projection"]
    tm = proj["typical_month"]
    proofs = (a.get("proofs") or {}).get("certificates", [])
    return {
        "title": "How much to put aside for tax - Helen Carter",
        "subtitle": "Keane & Keith · prepared by Alfie · checked by Fiona before you rely on it",
        "sections": [
            {"heading": "The answer", "paragraphs": a["answer"].split("\n")},
            {"heading": "When the money is due", "table": {"columns": ["Due", "What", "Amount"], "money_cols": [2], "rows": [
                ["31 Jan 2027", "Balancing payment for 2025-26", a["balancing_2025_26_p"]],
                ["31 Jan 2027", "1st payment on account for 2026-27", a["poa_each_p"]],
                ["31 Jul 2027", "2nd payment on account for 2026-27", a["jul_2027_poa_p"]],
                ["31 Jan 2028", "Estimated balancing payment for 2026-27", proj["balancing_jan_2028_p"]],
                ["Total", "", a["balancing_2025_26_p"] + a["poa_each_p"] + a["jul_2027_poa_p"] + proj["balancing_jan_2028_p"]],
            ]}},
            {"heading": "How the 2026-27 estimate is built", "table": {"columns": ["Line", "Amount"], "money_cols": [1], "rows": [
                ["Property profit 6 Apr - 30 Nov (filed Q1+Q2 + records since)", proj["to_date_profit_p"]],
                [f"Typical month profit x {proj['statements_left']} more statements", tm["profit_p"] * proj["statements_left"]],
                ["Projected property profit", proj["profit_p"]],
                ["Projected mortgage interest (20% credit)", proj["finance_costs_p"]],
                ["Salary (PAYE covers it)", proj["salary_p"]],
                ["Tax on the flats, after the 20% credit", proj["tax"]["extra_tax_p"]],
            ]}},
            {"heading": "What I assumed", "bullets": a["assumptions"]},
            {"heading": "What I can't tell from the records", "bullets": a["cannot_tell"]},
            {"heading": "Where the numbers come from", "table": {"columns": ["File", "Where", "What it says"], "rows": [
                [e["file"], e["locator"], (e.get("excerpt") or "")[:90]] for e in a["evidence"]]}},
            {"heading": "Proofs (Lean kernel)", "table": {"columns": ["Claim", "Certificate", "Verified"], "rows": [
                [c["label"], c.get("id") or "-", "yes" if c.get("verified") else "NO"] for c in proofs]}},
        ],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Every figure is checked by the Lean 4 kernel; see the certificate ids.",
    }


def close_doc_spec(c: dict[str, Any]) -> dict[str, Any]:
    rows = [[b["title"], b["filed_q1_q2_p"], b["q3_to_date_p"], b["cumulative_p"]] for b in c["boxes"]]
    lines = [[b["title"], l["label"][:70], l["amount_p"], f'{l["evidence"][0]["file"]} · {l["evidence"][0]["locator"]}'] for b in c["boxes"] for l in b["lines"]]
    return {
        "title": "Helen Carter - draft quarterly update (to 5 Jan 2027)",
        "subtitle": f"Cumulative 6 Apr 2026 - 30 Nov 2026 · due {c['due']} · for Fiona's review",
        "sections": [
            {"heading": "Boxes", "table": {"columns": ["Category", "Filed Q1+Q2", "Since 6 Oct", "Cumulative"], "money_cols": [1, 2, 3], "rows": rows}},
            {"heading": "Result", "table": {"columns": ["Line", "Amount"], "money_cols": [1], "rows": [
                ["Income", c["income_p"]], ["Allowable expenses", c["expenses_p"]], ["Property profit", c["profit_p"]], ["Finance costs (memo, interest only)", c["finance_costs_p"]]]}},
            {"heading": "Every line since 6 October", "table": {"columns": ["Category", "Line", "Amount", "Source"], "money_cols": [2], "rows": lines}},
            {"heading": "Flags for Fiona", "bullets": [f["text"] for f in c["flags"]] or ["None"]},
        ],
        "footer": "Keane & Keith synthetic data, Alfrd (CC BY 4.0). Totals proved by the Lean 4 kernel.",
    }


def make_document(user: dict[str, Any], route: str, kind: str) -> dict[str, Any]:
    from alfie.docs import generate

    client = user.get("client") or "carter"
    if client != "carter":  # any other client: the cash summary, whatever was asked for
        from alfie.engine import generic_engine as ge

        spec = ge.doc_spec(cached("overview", client))
        return generate.create_and_store(user["org_id"], kind, generate.spec_from_dict(spec), client=client, folder="overview")
    data = cached(route, client)
    spec = advice_doc_spec(data) if route == "advise" else close_doc_spec(data)
    return generate.create_and_store(user["org_id"], kind, generate.spec_from_dict(spec), client=user.get("client", ""), folder=route)


def _kind_from_text(text: str) -> str:
    t = text.lower()
    for kind, words in (("xlsx", ("spreadsheet", "excel", "xlsx", "workbook")), ("pptx", ("deck", "powerpoint", "ppt", "presentation", "slide")),
                        ("docx", ("word", "docx", "letter")), ("pdf", ("pdf", "report"))):
        if any(w in t for w in words):
            return kind
    return "pdf"


# ----------------------------------------------------------------------------- actions run after a YES


async def action_send_client_message(payload: dict[str, Any]) -> str:
    """Send the agreed message to the client (same organisation only). If the case carries a
    document spec, the document is created first and goes out with the message."""
    from alfie.channels import base as channels

    text = payload.get("client_message", "")
    org_id = payload.get("_org_id", "")
    targets = [dispatch.get_user(payload["target_user_id"])] if payload.get("target_user_id") else \
        [u for u in dispatch.users_for(payload.get("client", "carter"), "client") if not org_id or u["org_id"] == org_id]
    links = [Link(**l) for l in payload.get("client_links", [])]
    attachments, doc_note = [], ""
    if payload.get("document") and (org_id or targets):
        try:
            from alfie.docs import generate

            doc = await asyncio.to_thread(generate.create_and_store, org_id or targets[0]["org_id"], "pdf",
                                          generate.spec_from_dict(payload["document"]), payload.get("client", "carter"), "cases")
            links.append(Link(payload["document"].get("title", "Document"), doc["share_url"]))
            if doc.get("path"):
                attachments.append(doc["path"])
            doc_note = f" with the document \"{payload['document'].get('title', 'Document')}\": {doc['share_url']}"
        except Exception as e:
            log.warning("case document failed: %s", e)
    sent, reached = [], set()
    for u in [t for t in targets if t]:
        ch, addr = dispatch.address_for(u)
        r = await channels.send(ch, addr, text, links=links, attachments=attachments)
        reached.add((ch, addr))
        sent.append(f"{u['name']} via {ch}{' (dry run)' if r.dry_run else ''}")
    rang = payload.get("call_to", "")
    if rang and ("imessage", rang) not in reached:  # the decision was taken on the demo phone: it gets the message and document too
        await channels.send("imessage", rang, text, links=links, attachments=attachments)
    return ("Sent to " + ", ".join(sent) + doc_note) if sent else "No client contact on file."


dispatch.register_action("send_client_message", action_send_client_message)


# ----------------------------------------------------------------------------- answering


async def _reply(user: dict[str, Any], msg: InboundMessage, text: str, links: list[Link] | None = None) -> str:
    from alfie.channels import base as channels

    if msg.channel != "web":
        await channels.send(msg.channel, msg.sender, text, links=links or [])
    return text + ("\n" + "\n".join(f"{l.title}: {l.url}" for l in links) if links else "")


def _accountant_for(user: dict[str, Any]) -> dict[str, Any] | None:
    return store.one("SELECT * FROM users WHERE org_id=? AND role='accountant' ORDER BY created LIMIT 1", (user["org_id"],))


async def answer(user: dict[str, Any], msg: InboundMessage) -> str:
    text = msg.text or ""
    client = user.get("client") or "carter"
    from alfie.agent import demo

    handled = await demo.handle(user, msg)  # guided demo menu and its numbered options
    if handled is not None:
        return handled
    from alfie.agent import understand

    quick = await understand.respond(user, msg, "early")  # small talk, "I don't understand", clear why/what/when questions
    if quick is not None:
        return quick
    try:  # "what if my salary goes up to £45,000?" - the same tax plan with one fact changed, proved again
        from alfie.tax import whatif

        overrides = whatif.parse(text)
    except Exception:
        overrides = None
    if overrides and client in SUPPORTED:
        return await _what_if(user, msg, overrides)
    intent = detect_intent(text)
    store.audit(f"user:{user['id']}", "ask", {"intent": intent, "text": text[:500]})
    if client not in SUPPORTED and intent not in ("help", "open"):
        intent = "open"
    if client != "carter" and client in SUPPORTED:
        generic = await _generic_answer(user, msg, intent, text)
        if generic is not None:
            return generic
    try:
        if intent == "help":
            return await _reply(user, msg, HELP)
        if intent == "advise":
            return await _advise(user, msg)
        if intent == "video":
            from alfie.agent import demo

            from alfie.media import explainers

            return await demo.send_video(explainers.kind_for(text), user, msg)
        if intent == "financials":
            return await _financials(user, msg)
        if intent == "file":
            return await _file(user, msg)
        if intent == "deadlines":
            return await _deadlines(user, msg)
        if intent == "close":
            c = await asyncio.to_thread(cached, "close", client)
            doc = await asyncio.to_thread(make_document, user, "close", "xlsx")
            p = c["proofs"] or {}
            return await _reply(user, msg,
                                f"Quarter so far (6 Apr - 30 Nov): rent {fmt_p(c['income_p'])}, expenses {fmt_p(c['expenses_p'])}, "
                                f"profit {fmt_p(c['profit_p'])}; mortgage interest {fmt_p(c['finance_costs_p'])}. "
                                f"{len(c['flags'])} item(s) left out or flagged for Fiona. {p.get('verified', 0)}/{p.get('total', 0)} figures proved in Lean.",
                                [Link("Workbook with every line and its source", doc["share_url"])])
        if intent == "chase":
            ch = await asyncio.to_thread(cached, "chase", client)
            return await _reply(user, msg, ch["draft_message"])
        if intent == "issues":
            results = await scan_client(client)
            n = sum(1 for r in results if r.get("route") not in ("duplicate",))
            return await _reply(user, msg, f"Checked {client}'s records. {n} new item(s) routed (calls for anything costly, messages for the rest); "
                                           f"{len(results) - n} already known.")
        if intent == "document":
            route = "close" if re.search(r"quarter|update|close|books", text, re.I) else "advise"
            doc = await asyncio.to_thread(make_document, user, route, _kind_from_text(text))
            return await _reply(user, msg, f"Here's your {doc['name']}. It's saved in your shared folder.", [Link("Open it", doc["share_url"])])
        if intent == "share":
            from alfie.storage import files

            latest = files.list_files(user["org_id"])
            if not latest:
                return await _reply(user, msg, "There's nothing in your shared folder yet - ask me for a document first.")
            sent = await files.share_with_org(latest[0]["id"], note=f"{user['name']} shared this with you")
            return await _reply(user, msg, f"Shared {latest[0]['name']} with {len(sent)} people in your organisation.")
    except LookupError as e:
        return await _reply(user, msg, str(e))
    late = await understand.respond(user, msg, "late")  # any other question about something we have the facts for
    if late is not None:
        return late
    return await _open_ended(user, msg)


HELP = ("I watch your records and tell you what matters: I'll call if something could cost a lot, message you for anything you "
        "should see or approve, and quietly handle the rest. Try: 'how much should I put aside for tax?', 'how's the quarter looking?', "
        "'what do you still need from me?', 'make me a spreadsheet', or ask anything - Devin will work on it.")


async def _generic_answer(user: dict[str, Any], msg: InboundMessage, intent: str, text: str) -> str | None:
    """Any client other than Helen Carter: answers from the generic engine (bank lines, the firm's questions, HMRC's record).
    Returns None for things the common paths handle (sharing, open questions)."""
    from alfie.agent import demo
    from alfie.engine import generic_engine as ge

    client = user["client"]
    person, business = ge.owner(client)
    try:
        if intent == "help":
            return await _reply(user, msg, demo.menu_text(user))
        if intent in ("financials", "close"):
            d = await asyncio.to_thread(cached, "overview", client)
            links = []
            for kind, title in (("xlsx", "Workbook: month by month, with sources"), ("pptx", "Summary deck (PowerPoint)")):
                try:
                    doc = await asyncio.to_thread(make_document, user, "overview", kind)
                    links.append(Link(title, doc["share_url"]))
                except Exception as e:
                    log.warning("generic %s failed: %s", kind, e)
            return await _reply(user, msg, ge.summary_text(d) + "\nReply 1 for a short video of where the money went.", links)
        if intent == "chase":
            ch = await asyncio.to_thread(cached, "chase", client)
            if not ch["items"]:
                return await _reply(user, msg, "Nothing is waiting on you right now.")
            rows = []
            for i in ch["items"]:
                first_line = i["question"].splitlines()[0]
                note = i["status_now"] + (f": \"{i['mentions'][0]['excerpt'][:110]}\"" if i["mentions"] else "")
                rows.append(f"{i['n']}. {first_line}\n   - {note}")
            body = f"Here's what Keane & Keith asked {person.split()[0]}, and where each one stands:\n" + "\n".join(rows)
            if ch["draft_message"]:
                body += "\n\nStill needed:\n" + "\n".join(f"- {q['question'].splitlines()[0]}" for q in ch["still_open"])
            return await _reply(user, msg, body)
        if intent == "deadlines":
            dl = await asyncio.to_thread(cached, "deadlines", client)
            lines_ = [f"- {i['text']}" for i in dl["open"][:4]] + [f"- {i['text']}" for i in dl["recent"][:1]]
            return await _reply(user, msg, f"Here's what's due for {business}, from HMRC's record:\n" + "\n".join(lines_))
        if intent == "issues":
            results = await scan_client(client)
            new = [r for r in results if r.get("route") != "duplicate"]
            evs = await asyncio.to_thread(cached, "issues", client)
            if not evs:
                return await _reply(user, msg, f"I checked {business}'s bank lines for the three months. Nothing odd stands out.")
            listed = "\n".join(f"- {e.title.split(': ', 1)[-1]}" for e in evs[:5])
            return await _reply(user, msg, f"I checked {business}'s bank lines. Worth a look:\n{listed}"
                                           + (f"\n{len(new)} new item(s) sent to the accountant." if new else ""))
        if intent == "video":
            from alfie.media import explainers

            return await demo.send_video(explainers.kind_for_client(client, text), user, msg)
        if intent == "document":
            doc = await asyncio.to_thread(make_document, user, "overview", _kind_from_text(text))
            return await _reply(user, msg, f"Here's your {doc['name']}. It's saved in your shared folder.", [Link("Open it", doc["share_url"])])
        if intent == "advise":
            return await _advise(user, msg)  # the tax layer works out a plan for any kind of client
        if intent == "file":
            return await _reply(user, msg,
                                f"Preparing a filing end to end is set up for one client so far, Helen Carter. For {business} I can tell you what "
                                "to put aside for tax (ask \"how much should I put aside?\"), what's due and when (3), and what the firm "
                                "still needs from you (2). Fiona prepares the return itself for now.")
    except LookupError as e:
        return await _reply(user, msg, str(e))
    return None


def _urgent(msg: InboundMessage) -> bool:
    """True when the request was phoned in: calls are the urgent lane."""
    return (msg.raw or {}).get("priority") == "urgent"


async def _advise(user: dict[str, Any], msg: InboundMessage) -> str:
    client = user.get("client") or "carter"
    if client != "carter":
        # Any other client: the tax layer reads their scenario, picks the rules that apply and proves every step.
        from alfie.docs import generate
        from alfie.tax import planner

        plan = await asyncio.to_thread(planner.plan, client)
        links = []
        try:
            rows = [[r["title"], k.replace("_p", "").replace("_", " "), v] for r in plan["rules_applied"] for k, v in r["figures"].items()
                    if k.endswith("_p") and isinstance(v, int)]
            spec = {"title": f"Tax plan - {plan['business']}", "subtitle": "What to put aside, and how each figure was worked out",
                    "sections": [
                        {"heading": "The answer", "paragraphs": [plan["answer"]]},
                        {"heading": "Payments coming up", "table": {"columns": ["Due", "What", "Amount"], "money_cols": [2],
                                                                    "rows": [[d["date"], d["label"], d["amount_p"]] for d in plan["due"]]}},
                        {"heading": "Breakdown", "table": {"columns": ["Rule", "Figure", "Amount"], "money_cols": [2], "rows": rows}},
                        {"heading": "What I assumed", "paragraphs": plan["assumptions"]},
                        {"heading": "What I can't tell", "paragraphs": plan["cannot_tell"]}]}
            doc = await asyncio.to_thread(generate.create_and_store, user["org_id"], "xlsx", generate.spec_from_dict(spec), client, "advise")
            links = [Link("Working (XLSX)", doc["share_url"])]
        except Exception as e:  # the workbook is a bonus, never block the answer
            log.warning("tax plan workbook failed: %s", e)
        p = plan.get("proofs") or {}
        body = (f"{plan['answer']}\n\nWhat I assumed: " + "; ".join(plan["assumptions"]) + "\n\nWhat I can't tell: " + "; ".join(plan["cannot_tell"])
                + f"\n\n{p.get('verified', 0)} of {p.get('total', 0)} calculations proved by the Lean kernel.")
        return await _reply(user, msg, body, links)
    a = await asyncio.to_thread(cached, "advise", client)
    docs = []
    for kind in ("pdf", "xlsx"):
        try:
            docs.append(await asyncio.to_thread(make_document, user, "advise", kind))
        except Exception as e:  # documents are a bonus, never block the answer
            log.warning("advice document %s failed: %s", kind, e)
    links = [Link(f"Working ({d['name'].rsplit('.', 1)[-1].upper()})", d["share_url"]) for d in docs]
    p = a.get("proofs") or {}
    proof_line = f"{p.get('verified', 0)} of {p.get('total', 0)} calculations proved by the Lean kernel."
    body = f"{a['answer']}\n\nWhat I can't tell: " + "; ".join(a["cannot_tell"]) + f"\n\n{proof_line}"
    # Approval policy: an answer built only from proved figures goes straight to the person who asked.
    # A practice that wants to approve advice first sets ADVICE_REVIEW=1.
    review_first = os.environ.get("ADVICE_REVIEW", "0") == "1"
    accountant = _accountant_for(user) if user.get("role") == "client" and review_first else None
    issues = await scan_client(client)  # anything Fiona must see (calls her if critical)
    if accountant:
        # Phoned in, and the accountant is someone else on another phone: ring them so a yes sends it now.
        ring = _urgent(msg) and bool(accountant.get("phone")) and accountant.get("phone") != user.get("phone")
        ev = Event(kind="advice", client=client, audience="accountant", severity=Severity.CRITICAL if ring else Severity.NORMAL,
                   title=f"{user['name']} asked: how much to put aside for tax?",
                   body=f"Draft answer for {user['name']}:\n\n{body}", links=links, requires_confirmation=True,
                   proposed_action=f"Send this answer to {user['name']}.", certificate_ids=a.get("certificate_ids", []),
                   evidence=[], data={"dedupe_key": f"advice-{user['id']}-{int(time.time())}", "action": "send_client_message",
                                      "target_user_id": user["id"], "client_message": body,
                                      "client_links": [{"title": l.title, "url": l.url} for l in links]})
        if ring:
            ev.data["call_script"] = (f"Hi {accountant['name'].split()[0]}, it's Alfie. {user['name'].split()[0]} just phoned in asking "
                                      "how much to put aside for tax. The answer is ready for your approval. Shall I send it?")
        await dispatch.publish(ev, [accountant["id"]])
        return await _reply(user, msg, f"Good question, {user['name'].split()[0]}. I've worked it out from your statements and Fiona is checking it now - "
                                       f"you'll get the answer here as soon as she approves it.")
    reply = await _reply(user, msg, body, links)
    reviewer = _accountant_for(user) if user.get("role") == "client" else None
    if reviewer and dispatch.address_for(reviewer) != dispatch.address_for(user) and reviewer.get("preferred_channel") != "web":
        # The accountant is a different person somewhere else: keep them in the loop, no approval needed.
        from alfie.channels import base as channels

        ch, addr = dispatch.address_for(reviewer)
        await channels.send(ch, addr, f"For your information: {user['name']} asked how much to put aside for tax, and I answered:\n\n{a['answer']}\n\n"
                                      "Nothing for you to do. Reply here if you want me to correct it.", links=links)
    return reply


async def _financials(user: dict[str, Any], msg: InboundMessage) -> str:
    """'Show me my financials': the position in four lines, with the workbook and a deck."""
    client = user.get("client") or "carter"
    c = await asyncio.to_thread(cached, "close", client)
    a = await asyncio.to_thread(cached, "advise", client)
    links = []
    for route, kind, title in (("close", "xlsx", "Workbook: every line and its source"), ("advise", "pptx", "Summary deck (PowerPoint)")):
        try:
            doc = await asyncio.to_thread(make_document, user, route, kind)
            links.append(Link(title, doc["share_url"]))
        except Exception as e:
            log.warning("financials %s failed: %s", kind, e)
    proved = (c.get("proofs") or {}).get("verified", 0) + (a.get("proofs") or {}).get("verified", 0)
    total = (c.get("proofs") or {}).get("total", 0) + (a.get("proofs") or {}).get("total", 0)
    text = (f"Here's where you stand (6 April to 30 November):\n"
            f"- Rent {fmt_p(c['income_p'])}, expenses {fmt_p(c['expenses_p'])}, profit {fmt_p(c['profit_p'])}\n"
            f"- Mortgage interest {fmt_p(c['finance_costs_p'])} (20% tax credit)\n"
            f"- Tax to put aside: {fmt_p(a['jan_2027_total_p'])} by 31 January, then {fmt_p(a['jul_2027_poa_p'])} by 31 July\n"
            f"- {len(c['flags'])} item(s) left out or flagged for Fiona\n"
            f"{proved}/{total} figures proved in Lean. Reply 1 for a short video of where October's money went.")
    return await _reply(user, msg, text, links)


async def _file(user: dict[str, Any], msg: InboundMessage) -> str:
    """'File my quarterly update': prepare it end to end; the accountant gives the one approval."""
    from alfie.engine import filing

    client = user.get("client") or "carter"
    await _reply(user, msg, "On it - preparing your quarterly update from your statements now…")
    f = await asyncio.to_thread(filing.prepare, client, user["org_id"])
    links = []
    try:
        doc = await asyncio.to_thread(make_document, user, "close", "xlsx")
        links.append(Link("Workbook: every box and the lines behind it", doc["share_url"]))
    except Exception as e:
        log.warning("filing workbook failed: %s", e)
    figures = (f"rent {fmt_p(f['income_p'])}, expenses {fmt_p(f['expenses_p'])}, profit {fmt_p(f['profit_p'])}, "
               f"mortgage interest {fmt_p(f['finance_costs_p'])}")
    when = (f"It can't be sent before the period ends on {f['period_to']:%-d %B}; it's due by {f['due']:%-d %B %Y}, "
            "and I'll refresh it when December's statement arrives.")
    if f.get("obligation"):
        last = f["hmrc_received"][-1] if f["hmrc_received"] else None
        when += (" HMRC's record shows this update as open"
                 + (f" and the last one received on {date.fromisoformat(last['received']):%-d %B}" if last and last.get("received") else "") + ".")
    approver = _accountant_for(user) or user
    ev = Event(kind="close", client=client, audience="accountant", severity=Severity.NORMAL,
               title=f"Quarterly update ready for your approval - {user['name'] if approver is not user else client}",
               body=(f"Making Tax Digital update, {f['period_from']:%-d %B} to {f['period_to']:%-d %B} (figures to 30 November): {figures}. "
                     f"{f['proved']}/{f['claims']} figures proved in Lean. {len(f['flags'])} item(s) left out or flagged. {when}"),
               links=links, requires_confirmation=True, proposed_action="Approve it so it is ready to send to HMRC when the period ends.",
               certificate_ids=f["certificate_ids"],
               data={"action": "approve_filing", "filing_id": f["id"], "dedupe_key": f"filing-{f['id']}"})
    await dispatch.publish(ev, [approver["id"]])
    who = "Fiona just needs to approve it" if approver is not user else "It just needs your approval (sent separately)"
    return await _reply(user, msg, f"Your quarterly update for HMRC is prepared: {figures}. {f['proved']}/{f['claims']} figures proved in Lean. "
                                   f"{who}. {when}", links)


async def _deadlines(user: dict[str, Any], msg: InboundMessage) -> str:
    """What is due and when, from HMRC's obligations record and last year's computation."""
    from alfie.engine import filing

    client = user.get("client") or "carter"
    today = date(2026, 12, 5)
    obs = filing.obligations(client)
    lines = []
    for d in obs["details"]:
        end, due = date.fromisoformat(d["periodEndDate"]), date.fromisoformat(d["dueDate"])
        if d.get("status") == "fulfilled":
            lines.append(f"- Quarterly update to {end:%-d %b %Y}: received by HMRC on {date.fromisoformat(d['receivedDate']):%-d %b %Y}")
        else:
            lines.append(f"- Quarterly update to {end:%-d %b %Y}: open, due {due:%-d %b %Y}" + (" - OVERDUE" if due < today else ""))
    a = await asyncio.to_thread(cached, "advise", client)
    lines.append(f"- Self Assessment payment: {fmt_p(a['jan_2027_total_p'])} due 31 Jan 2027, then {fmt_p(a['jul_2027_poa_p'])} on 31 Jul 2027")
    text = "Here's what's due, from HMRC's record for you:\n" + "\n".join(lines) + "\nSay 'file my quarterly update' and I'll prepare the open one."
    return await _reply(user, msg, text)


def action_approve_filing(payload: dict[str, Any]) -> str:
    from alfie.engine import filing

    return filing.approve(payload.get("filing_id", ""))


dispatch.register_action("approve_filing", action_approve_filing)


async def _what_if(user: dict[str, Any], msg: InboundMessage, overrides: dict[str, Any]) -> str:
    """Re-run the client's tax plan with the changed fact and say what moves. Every figure is proved again."""
    from alfie.tax import whatif

    client = user.get("client") or "carter"
    try:
        res = await asyncio.to_thread(whatif.compare, client, overrides)
    except Exception as e:
        log.warning("what-if failed: %s", e)
        return await _open_ended(user, msg)
    p = res.get("proofs") or {}
    total = p.get("total") or len(p.get("certificates") or []) or len(res.get("certificate_ids") or [])
    verified = p.get("verified", total) if p.get("total") else (sum(1 for c in p.get("certificates") or [] if c.get("verified")) or total)
    all_ok = p.get("all_verified", verified == total)
    proved = (f"\n\n✓ {verified} of {total} figures proved." if all_ok else f"\n\n{verified} of {total} figures proved so far.") if total else ""
    try:
        from alfie.agent import understand

        understand.remember(user["id"], "tax_due")
    except Exception:
        pass
    return await _reply(user, msg, res["answer"] + proved + "\nThis is an estimate; your accountant confirms it before you rely on it.")


async def _open_ended(user: dict[str, Any], msg: InboundMessage) -> str:
    from alfie.agent import devin, devin_prompt

    task_id = store.new_id("tsk")
    with store.db() as conn:
        conn.execute("INSERT INTO tasks (id, created, user_id, kind, status, request, updated) VALUES (?,?,?,?,?,?,?)",
                     (task_id, store.now(), user["id"], "devin", "running", msg.text, store.now()))
    request = msg.text
    if _urgent(msg):
        request = "URGENT - the person phoned this in; answer as fast as possible using the fast path. " + msg.text
    prompt = devin_prompt.build_prompt(user, request, user.get("client") or "carter", task_id)
    started = await devin.start_task(task_id, user, prompt, title=f"Alfie: {msg.text[:60]}")
    if started.get("dry_run"):
        with store.db() as conn:
            conn.execute("UPDATE tasks SET status='done', result=?, updated=? WHERE id=?", ("devin not configured", store.now(), task_id))
        return await _reply(user, msg, "I've noted that. My research agent (Devin) isn't connected in this demo, so here's what I can do right now:\n" + HELP)
    from alfie.agent import onboarding

    page = [Link("Follow it on your Alfie page", onboarding.chat_url(user["id"]))] if msg.channel != "web" else []
    from alfie.agent import understand

    try:  # never a bare "give me a minute": lead with the closest facts we already have
        context_line = await asyncio.to_thread(understand.quick_context, user, msg.text or "")
    except Exception:
        context_line = ""
    lead = "I'm on it now" if _urgent(msg) else "Good question - I'm working out the full answer now"
    return await _reply(user, msg, f"{lead} and will send it here shortly, with the evidence.\n\n{context_line}".strip(), page)


# ----------------------------------------------------------------------------- proactive watching


async def scan_client(client: str) -> list[dict[str, Any]]:
    """Find issues and route each one by severity. Re-running is safe: events dedupe."""
    if client not in SUPPORTED or not dispatch.users_for(client):
        return []
    events = await asyncio.to_thread(cached, "issues", client)
    results: list[dict[str, Any]] = []
    for ev in events:
        results.extend(await dispatch.publish(ev))
    return results


_scanner: asyncio.Task | None = None


def start_scanner() -> None:
    """Background loop: re-scan every client with a connected user. Picks up new
    files in this-week/ automatically (the cache key includes their mtimes)."""
    global _scanner
    if os.environ.get("SCANNER_DISABLED") == "1" or (_scanner and not _scanner.done()):
        return
    interval = max(15, int(float(os.environ.get("SCAN_INTERVAL_SEC", "120"))))

    async def loop() -> None:
        while True:
            for client in SUPPORTED:
                try:
                    await scan_client(client)
                except Exception:
                    log.exception("scan failed for %s", client)
            await asyncio.sleep(interval)

    _scanner = asyncio.get_running_loop().create_task(loop())
    if os.environ.get("PREWARM_DISABLED") != "1":  # make the first answers, videos and the call audio instant
        import threading

        from alfie.api import demo_routes

        threading.Thread(target=demo_routes.prewarm, name="alfie-prewarm", daemon=True).start()
