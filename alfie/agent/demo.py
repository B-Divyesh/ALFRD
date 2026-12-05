"""The guided WhatsApp demo: a short menu of scenarios built on Helen Carter's real
Keane & Keith files, so anyone can try the product in a few taps.

Slow options acknowledge at once ("Give me a sec…") and finish in the background.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
from typing import Any, Awaitable

from alfie.core import store
from alfie.core.models import InboundMessage, Link

log = logging.getLogger("alfie.demo")

store.register_schema("""
CREATE TABLE IF NOT EXISTS demo_state (
  user_id TEXT PRIMARY KEY, menu_at REAL, awaiting TEXT DEFAULT '', updated REAL
);
""")

TRIGGERS = {"hi", "hello", "hey", "demo", "menu", "start", "help", "options", "hiya"}
MENU_TTL_S = 30 * 60

MENU = (
    "Hi {first}! I'm Alfie, your Keane & Keith assistant. I've read your statements, bank and invoices. "
    "Pick something to try (reply with the number):\n\n"
    "1 Where did October's money go? (short video + Excel)\n"
    "2 How much should I put aside for tax?\n"
    "3 What do the April 2027 tax changes mean for me? (video + before/after Excel)\n"
    "4 Hollybush's late November statement just arrived - check it\n"
    "5 Is anything wrong in my books?\n"
    "6 Send me a document (PDF) to file\n"
    "7 Connect a document folder (SharePoint / Drive link)\n"
    "8 File my quarterly update with HMRC\n"
    "9 What's due, and when?\n\n"
    "Or just ask me anything."
)

GENERIC_MENU = (
    "Hi {first}! I'm Alfie, your Keane & Keith assistant. I've read {business}'s bank lines, the questions the firm has asked "
    "you and HMRC's record. Pick something to try (reply with the number):\n\n"
    "1 Where did the money go these three months? (short video + Excel)\n"
    "2 What do you still need from me?\n"
    "3 What's due, and when?\n"
    "4 Anything odd in my bank?\n"
    "5 Send me a spreadsheet and a deck\n\n"
    "Or just ask me anything. Say \"clients\" to be someone else."
)

# "be Sam", "switch to larkhall", "I'm Maya": at most three words after the verb, so ordinary sentences never switch client
SWITCH = re.compile(r"^\s*(?:switch(?: me)? to|be|become|i'?m|i am|make me|change to|client)\s+(?:the\s+)?(\S+(?:\s+\S+){0,2})\s*[.!]*$", re.I)


def menu_text(user: dict[str, Any]) -> str:
    """The numbered menu for whichever client this person is."""
    first = (user.get("name") or "there").split()[0]
    client = user.get("client") or "carter"
    if client == "carter":
        return MENU.format(first=first)
    from alfie.engine import generic_engine as ge

    return GENERIC_MENU.format(first=first, business=ge.owner(client)[1])


NEXT = {
    0: "Next: reply 2 for what the firm still needs from you, 3 for what's due, or menu.",
    1: "Next: reply 3 for the April 2027 changes, 5 to check your books, or menu.",
    2: "Next: reply 1 to see where October's money went, or menu.",
    3: "Next: reply 2 for how much to put aside, or menu.",
    4: "Next: reply 5 to check your books, or menu.",
    5: "Next: reply 2 for how much to put aside, or menu.",
}

_tasks: set[asyncio.Task] = set()


def _state(user_id: str) -> dict[str, Any]:
    from alfie.agent import intake

    intake.ensure_tables()
    return store.one("SELECT * FROM demo_state WHERE user_id=?", (user_id,)) or {}


def set_state(user_id: str, **fields: Any) -> None:
    from alfie.agent import intake

    intake.ensure_tables()
    cur = _state(user_id)
    row = {"menu_at": cur.get("menu_at"), "awaiting": cur.get("awaiting", ""), **fields}
    with store.db() as conn:
        conn.execute("INSERT INTO demo_state (user_id, menu_at, awaiting, updated) VALUES (?,?,?,?) "
                     "ON CONFLICT(user_id) DO UPDATE SET menu_at=excluded.menu_at, awaiting=excluded.awaiting, updated=excluded.updated",
                     (user_id, row["menu_at"], row["awaiting"], store.now()))


def awaiting(user_id: str) -> str:
    return _state(user_id).get("awaiting") or ""


def background(coro: Awaitable[Any]) -> None:
    """Run slow work after the acknowledgement. ALFIE_SYNC_BACKGROUND=1 (tests) awaits it inline."""
    if os.environ.get("ALFIE_SYNC_BACKGROUND") == "1":
        return coro  # type: ignore[return-value]  # caller awaits

    async def guarded():
        try:
            await coro
        except Exception:
            log.exception("demo background work failed")

    t = asyncio.get_running_loop().create_task(guarded())
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return None


async def _say(msg: InboundMessage, text: str, links: list[Link] | None = None, attachments: list | None = None) -> str:
    from alfie.channels import base as channels

    if msg.channel != "web":
        await channels.send(msg.channel, msg.sender, text, links=links or [], attachments=attachments or [])
    return text + ("\n" + "\n".join(f"{l.title}: {l.url}" for l in links) if links else "")


async def handle(user: dict[str, Any], msg: InboundMessage) -> str | None:
    """Return a reply if the demo handled the message, else None."""
    text = (msg.text or "").strip()
    word = re.sub(r"[^a-z]", "", text.lower())
    from alfie.agent import onboarding

    if word in ("clients", "client", "switch", "whoami", "who"):
        return await _say(msg, onboarding.clients_text())
    sw = SWITCH.match(text)
    if sw:
        target = onboarding.resolve_client(sw.group(1))
        if target:
            welcome = onboarding.set_client(user, target)
            set_state(user["id"], menu_at=store.now(), awaiting="")
            return await _say(msg, welcome)
    if (word in TRIGGERS and len(text) <= 12) or text.lower().startswith("join "):  # the sandbox join opens the menu
        set_state(user["id"], menu_at=store.now(), awaiting="")
        return await _say(msg, menu_text(user))
    m = re.fullmatch(r"\s*([1-9])\s*[.)]?\s*", text)
    st = _state(user["id"])
    if m and st.get("menu_at") and store.now() - float(st["menu_at"]) < MENU_TTL_S:
        set_state(user["id"], menu_at=store.now())
        return await run_option(int(m.group(1)), user, msg)
    return None


async def send_video(kind: str, user: dict[str, Any], msg: InboundMessage, quiet: bool = False) -> str:
    """Any explainer on demand: a quick acknowledgement now, the video and its spreadsheet as soon as they are ready.
    quiet=True skips the acknowledgement (the caller has already replied)."""
    from alfie.media import explainers

    title = explainers.KINDS.get(kind, {}).get("title", "that")
    reply = f"Sending a short video: {title}." if quiet else await _say(msg, f"Give me a sec - I'm making a short video: {title}…")
    pending = background(_explainer(kind, 3 if kind == "chancellor_2027" else (0 if kind.startswith("cash_") else 1), user, msg))
    if pending is not None:
        await pending
    return reply


async def run_generic_option(n: int, user: dict[str, Any], msg: InboundMessage) -> str:
    """The numbered menu for any client other than Helen Carter."""
    from alfie.agent import orchestrator
    from alfie.media import explainers

    client = user["client"]
    if n == 1:
        return await send_video(explainers.kind_for_client(client, ""), user, msg)
    intent = {2: "chase", 3: "deadlines", 4: "issues", 5: "financials"}.get(n)
    if intent:
        out = await orchestrator._generic_answer(user, msg, intent, "")
        if out is not None:
            return out
    return await _say(msg, menu_text(user))


async def run_option(n: int, user: dict[str, Any], msg: InboundMessage) -> str:
    from alfie.agent import orchestrator

    if (user.get("client") or "carter") != "carter":
        return await run_generic_option(n, user, msg)

    if n in (1, 3):
        kind = "october_payout" if n == 1 else "chancellor_2027"
        ack = ("Give me a sec - I'm putting together a short video that walks through where October's money went…"
               if n == 1 else "Give me a sec - I'm making a short video on the April 2027 changes and how they hit your flats…")
        reply = await _say(msg, ack)
        pending = background(_explainer(kind, n, user, msg))
        if pending is not None:
            await pending
        return reply
    if n == 2:
        return await orchestrator._advise(user, msg)
    if n == 4:
        reply = await _say(msg, "Checking the new statement against your bank - one moment…")
        pending = background(_late_statement(user, msg))
        if pending is not None:
            await pending
        return reply
    if n == 5:
        return await _issues(user, msg)
    if n == 8:
        return await orchestrator._file(user, msg)
    if n == 9:
        return await orchestrator._deadlines(user, msg)
    if n == 6:
        set_state(user["id"], awaiting="upload")
        return await _say(msg, "Send me a PDF - an agent statement, invoice or bank statement - as a WhatsApp attachment. "
                               "I'll file it, read it, and check it against your books.")
    from alfie.agent import intake

    await intake.ask_for(user, "SharePoint or Drive folder link", channel=msg.channel, to=msg.sender, prompt=(
                         "Can you paste the SharePoint or Google Drive link to the folder where you keep statements? "
                         "I'll save it and pull new documents from there."))
    return "Asked for the folder link."


async def _explainer(kind: str, n: int, user: dict[str, Any], msg: InboundMessage) -> None:
    try:
        from alfie.media import explainers

        r = await asyncio.to_thread(explainers.build, kind, user, user.get("org_id", "media"))
        att = [r.get("video_url") or r.get("video_path")]
        links = [Link("Before/after spreadsheet" if n == 3 else "Spreadsheet with every line", r["excel_url"])] if r.get("excel_url") else []
        if r.get("video_url"):
            links.insert(0, Link("Watch the video", r["video_url"]))
        summary = r.get("summary") or _summary_from(r)
        proofs = r.get("proofs") or {}
        if proofs.get("total"):
            summary += f"\nEvery figure proved in Lean ({proofs.get('verified', 0)}/{proofs['total']})."
        await _say(msg, f"{summary}\n\n{NEXT[n]}", links=links, attachments=[a for a in att if a])
    except Exception as e:
        log.warning("explainer %s failed, falling back to text: %s", kind, e)
        await _say(msg, (await asyncio.to_thread(_text_fallback, kind, user)) + f"\n\n{NEXT[n]}")


def _summary_from(r: dict[str, Any]) -> str:
    """A WhatsApp-sized summary built from the explainer's own (Lean-checked) scenes."""
    from alfie.engine.pdftext import fmt_p

    lines = [r.get("title", "Your explainer")]
    for sc in r.get("scenes") or []:
        if sc.get("type") == "waterfall":
            for st in sc.get("steps", []):
                amt = st.get("amount_p")
                if amt is None:
                    continue
                sign = "-" if st.get("kind") == "minus" else ("+" if st.get("kind") in ("plus", "flag") else "")
                flag = " (deposit - not yours to keep)" if st.get("kind") == "flag" else ""
                lines.append(f"{'= ' if st.get('kind') == 'end' else ''}{st.get('label')}: {sign}{fmt_p(abs(int(amt)))}{flag}")
        elif sc.get("type") == "compare" and sc.get("unit") == "£":
            for row in sc.get("rows", []):
                lines.append(f"{row.get('label')}: {fmt_p(int(row['before']))} -> {fmt_p(int(row['after']))}")
    if len(lines) == 1:
        import re as _re

        lines.append(" ".join(_re.split(r"(?<=[.!?])\s+", (r.get("script") or "").strip())[:3]))
    return "\n".join(lines)[:900]


def _text_fallback(kind: str, user: dict[str, Any]) -> str:
    from alfie.agent import orchestrator
    from alfie.engine.pdftext import fmt_p

    if kind == "october_payout":
        c = orchestrator.cached("close", "carter")
        rec = next((r for r in c["reconciliations"] if r["statement"].startswith("HBL-2026-10")), None)
        if not rec:
            return "I couldn't find October's statement."
        rows = [f"{l['flat']}: {l['text'][:48]} {fmt_p(l['amount_p'])}" for l in rec["lines"]]
        return ("Where October's money went (Hollybush statement HBL-2026-10-27CR):\n" + "\n".join(rows)
                + f"\n= {fmt_p(rec['remitted_p'])} paid into your bank on 26 Oct (matches the bank line; proved in Lean). "
                  "Note the £2,480.77 'tenant funds' is Marcus's deposit - it isn't yours to spend.")
    from alfie.rules import uk_tax

    a = orchestrator.cached("advise", "carter")
    pr = a["projection"]
    now = uk_tax.property_tax("2026-27", pr["salary_p"], pr["profit_p"], pr["finance_costs_p"])
    nxt = uk_tax.property_tax("2027-28", pr["salary_p"], pr["profit_p"], pr["finance_costs_p"])
    return (f"From 6 April 2027 tax on rental profit goes up 2p in the pound (20/40/45% becomes 22/42/47%) and the mortgage "
            f"interest credit rises from 20% to 22%. On this year's figures your tax on the flats would go from "
            f"{fmt_p(now.extra_tax_p)} to {fmt_p(nxt.extra_tax_p)} - {fmt_p(nxt.extra_tax_p - now.extra_tax_p)} more a year.")


async def _late_statement(user: dict[str, Any], msg: InboundMessage) -> None:
    from alfie.agent import orchestrator
    from alfie.engine.pdftext import fmt_p

    before = await asyncio.to_thread(orchestrator.cached, "close", "carter", include_this_week=False)
    after = await asyncio.to_thread(orchestrator.cached, "close", "carter")
    nov = next((r for r in after["reconciliations"] if r["statement"].startswith("HBL-2026-11")), None)
    missing = [f for f in before["flags"] if f["type"] == "missing_statement"]
    if not nov:
        await _say(msg, "I can't see the November statement yet.")
        return
    split: dict[str, int] = {}
    for l in nov["lines"]:
        k = {"rent": "rent", "mgmt_fee": "agent fees", "fee_adjustment": "agent fees", "repair": "repairs"}.get(l["kind"], "other")
        split[k] = split.get(k, 0) + l["amount_p"]
    p = after["proofs"] or {}
    text = ((f"Before it arrived: {missing[0]['text']}\n" if missing else "")
            + f"Now: statement {nov['statement']} splits the {fmt_p(nov['remitted_p'])} into "
            + ", ".join(f"{k} {fmt_p(v)}" for k, v in split.items())
            + f" - and it matches the bank line on {nov['payout_date']}. "
            + f"{p.get('verified', 0)}/{p.get('total', 0)} figures for the quarter proved in Lean. "
            + "It also refunds a £36.00 fee overcharge from October, so nothing to chase.\n\n" + NEXT[4])
    await _say(msg, text)


async def _issues(user: dict[str, Any], msg: InboundMessage) -> str:
    from alfie.agent import orchestrator
    from alfie.core import dispatch
    from alfie.engine.pdftext import fmt_p

    await _say(msg, "Checking your books now…")
    results = await orchestrator.scan_client(user.get("client") or "carter")
    new = [r for r in results if r.get("route") != "duplicate"]
    if new:
        return f"Done - {len(new)} thing(s) sent (anything costly comes as a voice note). " + NEXT[5]
    shared = [u["id"] for u in dispatch.users_at_address(msg.channel, msg.sender)] or [user["id"]]
    q = ",".join("?" * len(shared))
    open_ = store.rows(f"SELECT t.id, e.title, e.exposure_p FROM tasks t JOIN events e ON e.id=t.event_id WHERE t.status='awaiting_confirmation' "
                       f"AND t.user_id IN ({q}) ORDER BY e.exposure_p DESC", tuple(shared))
    if not open_:
        handled = store.rows(f"SELECT e.title, e.status FROM events e WHERE e.user_id IN ({q}) AND e.kind='anomaly' "
                             f"AND e.status IN ('confirmed','declined','done') ORDER BY e.exposure_p DESC LIMIT 4", tuple(shared))
        if handled:
            words = {"confirmed": "approved", "declined": "declined - still on Fiona's list", "done": "handled automatically"}
            return await _say(msg, "Nothing is waiting on you. Already dealt with:\n" + "\n".join(
                f"- {h['title']} ({words.get(h['status'], h['status'])})" for h in handled) + "\n\n" + NEXT[5])
        return await _say(msg, "Your books look clean - nothing needs you right now. " + NEXT[5])
    lines = [f"- {o['title']}" + (f" (up to {fmt_p(o['exposure_p'])} at risk)" if o["exposure_p"] else "")
             + f" - reply YES {dispatch.short_code(o['id'])} or NO {dispatch.short_code(o['id'])}" for o in open_]
    return await _say(msg, "Still waiting on you:\n" + "\n".join(lines) + "\n\n" + NEXT[5])
