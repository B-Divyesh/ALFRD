"""The one place that decides how loudly to tell a person, and the entry point
for everything a person says back.

Severity policy (deterministic, no model involved):

  * exposure >= the user's call threshold, or the event is marked CRITICAL
        -> phone call through Twilio + ElevenLabs, then a follow-up message with the link
  * NORMAL, or anything that needs an answer / a confirmation
        -> message with a plain explanation and a link (preferred channel)
  * LOW and no confirmation needed
        -> the agent just does it; it is logged and visible in the dashboard

Anything whose `requires_confirmation` is True is never executed without an
explicit YES from the person (button, reply "YES <code>", or on the call).
"""
from __future__ import annotations

import asyncio
import logging
import re
from typing import Any, Awaitable, Callable

from proven import config
from proven.core import store
from proven.core.models import CallBrief, Event, InboundMessage, Link, Severity

log = logging.getLogger("proven.dispatch")

# Actions the agent may run after a YES. Registered by engine modules:
#   register_action("send_chase", fn)  where fn(event_payload: dict) -> Awaitable[str] | str
_ACTIONS: dict[str, Callable[[dict[str, Any]], Any]] = {}


def register_action(name: str, fn: Callable[[dict[str, Any]], Any]) -> None:
    _ACTIONS[name] = fn


# ----------------------------------------------------------------------------- users


def get_user(user_id: str) -> dict[str, Any] | None:
    return store.one("SELECT * FROM users WHERE id=?", (user_id,))


def find_user_by_address(channel: str, sender: str) -> dict[str, Any] | None:
    sender = (sender or "").strip()
    bare = sender.replace("whatsapp:", "")
    if channel == "telegram":
        return store.one("SELECT * FROM users WHERE telegram_chat_id=?", (sender,))
    if channel == "whatsapp":
        return store.one("SELECT * FROM users WHERE whatsapp=? OR phone=?", (bare, bare))
    if channel == "imessage":
        return store.one("SELECT * FROM users WHERE imessage=? OR phone=?", (bare, bare))
    if channel in ("voice", "web"):
        return store.one("SELECT * FROM users WHERE phone=? OR id=?", (bare, sender))
    return None


def users_for(client: str = "", audience: str = "", subscribed_rules: bool = False) -> list[dict[str, Any]]:
    sql, params = "SELECT * FROM users WHERE 1=1", []
    if client:
        sql += " AND (client=? OR role='accountant')"
        params.append(client)
    if audience:
        sql += " AND role=?"
        params.append(audience)
    if subscribed_rules:
        sql += " AND subscribed_rules=1"
    return store.rows(sql, tuple(params))


def address_for(user: dict[str, Any], channel: str | None = None) -> tuple[str, str]:
    """(channel, address) to message this user on; falls back across channels."""
    order = [channel or user.get("preferred_channel") or "telegram", "telegram", "whatsapp", "imessage"]
    fields = {"telegram": "telegram_chat_id", "whatsapp": "whatsapp", "imessage": "imessage"}
    for ch in order:
        addr = user.get(fields.get(ch, ""), "")
        if addr:
            return ch, addr
    return "web", user["id"]


# ----------------------------------------------------------------------------- severity


def classify(event: Event, user: dict[str, Any] | None = None) -> str:
    """Return 'call', 'message' or 'auto'. Pure function, unit-tested."""
    threshold = config.settings.call_threshold_p
    if user and user.get("call_threshold_p") is not None:
        threshold = int(user["call_threshold_p"])
    if event.severity == Severity.CRITICAL or (event.exposure_p and event.exposure_p >= threshold):
        return "call"
    if event.severity == Severity.NORMAL or event.requires_confirmation:
        return "message"
    return "auto"


def _dedupe_key(event: Event, user_id: str) -> str:
    return event.data.get("dedupe_key") and f"{user_id}:{event.data['dedupe_key']}" or ""


def save_event(event: Event, user_id: str = "") -> tuple[str, bool]:
    """Persist; returns (event_id, is_new). Events with the same dedupe_key are not repeated."""
    key = _dedupe_key(event, user_id) or None
    if key:
        existing = store.one("SELECT id FROM events WHERE dedupe_key=?", (key,))
        if existing:
            event.id = existing["id"]
            return existing["id"], False
    event.id = event.id or store.new_id("evt")
    with store.db() as conn:
        conn.execute(
            "INSERT INTO events (id, created, user_id, kind, severity, title, body, client, exposure_p, payload, dedupe_key)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (event.id, store.now(), user_id, event.kind, event.severity.value, event.title, event.body,
             event.client, event.exposure_p, store.dumps(event.to_dict()), key),
        )
    return event.id, True


def event_link(event_id: str) -> str:
    return f"{config.settings.public_base_url}/app/event.html?id={event_id}"


def _new_task(user_id: str, event: Event, kind: str, status: str = "awaiting_confirmation") -> str:
    task_id = store.new_id("tsk")
    with store.db() as conn:
        conn.execute(
            "INSERT INTO tasks (id, created, user_id, event_id, kind, status, request, payload, updated) VALUES (?,?,?,?,?,?,?,?,?)",
            (task_id, store.now(), user_id, event.id, kind, status, event.proposed_action, store.dumps(event.data), store.now()),
        )
    return task_id


def short_code(task_id: str) -> str:
    return task_id.split("_")[-1][:6].upper()


def _compose(event: Event, task_id: str = "") -> tuple[str, list[Link], list[tuple[str, str]]]:
    links = [Link("Open the details and evidence", event_link(event.id)), *event.links]
    text = f"{event.title}\n\n{event.body}"
    buttons: list[tuple[str, str]] = []
    if task_id:
        code = short_code(task_id)
        text += f"\n\nShall I go ahead? {event.proposed_action}\nReply YES {code} or NO {code}."
        buttons = [("Yes, go ahead", f"confirm:{task_id}"), ("No", f"decline:{task_id}")]
    return text, links, buttons


async def publish(event: Event, user_ids: list[str] | None = None) -> list[dict[str, Any]]:
    """Route one event to each recipient according to the severity policy."""
    from proven.channels import base as channels  # lazy: channels module is optional at import

    if user_ids is None:
        recipients = users_for(event.client, event.audience if event.audience != "any" else "")
    else:
        recipients = [u for u in (get_user(i) for i in user_ids) if u]
    results: list[dict[str, Any]] = []
    for user in recipients:
        ev = Event(**{**event.__dict__, "evidence": list(event.evidence), "links": list(event.links), "data": dict(event.data)})
        ev.id = ""
        event_id, is_new = save_event(ev, user["id"])
        if not is_new:
            results.append({"user": user["id"], "event": event_id, "route": "duplicate"})
            continue
        route = classify(ev, user)
        task_id = _new_task(user["id"], ev, ev.data.get("action", "")) if ev.requires_confirmation else ""
        entry: dict[str, Any] = {"user": user["id"], "event": event_id, "route": route, "task": task_id}
        if route == "auto":
            if ev.data.get("action") and not ev.requires_confirmation:
                entry["action_result"] = await run_action(ev.data["action"], ev.data)
            _set_event_status(event_id, "done")
            store.audit("agent", "auto", {"event": event_id, "title": ev.title})
            results.append(entry)
            continue
        text, links, buttons = _compose(ev, task_id)
        if route == "call" and config.settings.twilio_voice_operator:
            # Urgent means ring the operator (Lewis), never the client: he hears the case,
            # says yes or no, and the YES gate below is what lets anything else happen.
            brief = CallBrief(
                to_number=config.settings.twilio_voice_operator,
                person_name="Lewis",
                reason=f"something urgent for {user['name']}: {ev.title}",
                details=ev.data.get("spoken_details", ev.body),
                question=ev.data.get("spoken_question")
                or f"Shall I go ahead with this: {ev.proposed_action or 'review it'}?",
                amount_p=ev.exposure_p,
                event_id=event_id,
            )
            entry["call"] = (await channels.place_call(brief)).__dict__
        # Confirmations go out over iMessage (Linq) when the person has an iMessage address:
        # it is the channel a phone can answer with YES <code>, and WhatsApp stays inbound-only.
        ch, addr = address_for(user, "imessage" if task_id else None)
        entry["message"] = (await channels.send(ch, addr, text, links=links, buttons=buttons, event_id=event_id)).__dict__
        _set_event_status(event_id, "notified")
        results.append(entry)
    return results


def _set_event_status(event_id: str, status: str) -> None:
    with store.db() as conn:
        conn.execute("UPDATE events SET status=? WHERE id=?", (status, event_id))


async def run_action(name: str, payload: dict[str, Any]) -> str:
    fn = _ACTIONS.get(name)
    if not fn:
        return f"no action registered for {name!r}"
    out = fn(payload)
    if asyncio.iscoroutine(out):
        out = await out
    return str(out)


# ----------------------------------------------------------------------------- inbound

_YESNO = re.compile(r"^\s*(yes|y|no|n|confirm|decline)\b\s*([A-Za-z0-9]{6})?\s*$", re.I)


async def handle_confirmation(task_id: str, approved: bool, via: str = "") -> str:
    task = store.one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if not task:
        return "I couldn't find that request."
    if task["status"] != "awaiting_confirmation":
        return f"That request is already {task['status']}."
    event = store.one("SELECT * FROM events WHERE id=?", (task["event_id"],))
    payload = store.loads(event["payload"]) if event else {}
    if not approved:
        _finish_task(task_id, "declined", f"declined via {via}")
        _set_event_status(task["event_id"], "declined")
        store.audit(via or "user", "declined", task_id)
        return "OK, I won't do that. It stays open in your queue."
    result = await run_action(task["kind"], payload.get("data", {})) if task["kind"] else "confirmed"
    _finish_task(task_id, "done", result)
    _set_event_status(task["event_id"], "confirmed")
    store.audit(via or "user", "confirmed", {"task": task_id, "result": result})
    return f"Done. {result}"


def _finish_task(task_id: str, status: str, result: str) -> None:
    with store.db() as conn:
        conn.execute("UPDATE tasks SET status=?, result=?, updated=? WHERE id=?", (status, result, store.now(), task_id))


def _task_for_code(user_id: str, code: str | None) -> dict[str, Any] | None:
    pending = store.rows(
        "SELECT * FROM tasks WHERE user_id=? AND status='awaiting_confirmation' ORDER BY created DESC", (user_id,)
    )
    if code:
        pending = [t for t in pending if short_code(t["id"]) == code.upper()]
    return pending[0] if pending else None


async def handle_inbound(msg: InboundMessage) -> str:
    """Every channel calls this. Returns the reply text it also sent back."""
    from proven.channels import base as channels

    user = find_user_by_address(msg.channel, msg.sender)
    with store.db() as conn:
        conn.execute(
            "INSERT INTO inbox (id, created, channel, sender, text, user_id, payload) VALUES (?,?,?,?,?,?,?)",
            (store.new_id("in"), store.now(), msg.channel, msg.sender, msg.text, user["id"] if user else "", store.dumps(msg.raw)),
        )
    if not user:
        reply = (
            "Hi! I don't know this number yet. Open the connect page and link this chat: "
            f"{config.settings.public_base_url}/app/"
        )
        if msg.channel != "web":
            await channels.send(msg.channel, msg.sender, reply)
        return reply

    text = (msg.text or "").strip()
    if text.lower().startswith(("/start", "start ")) and msg.channel == "telegram":
        return ""  # handled by the connect flow in the telegram webhook

    m = _YESNO.match(text)
    if m:
        task = _task_for_code(user["id"], m.group(2))
        if task:
            reply = await handle_confirmation(task["id"], m.group(1).lower() in ("yes", "y", "confirm"), via=msg.channel)
            if msg.channel != "web":
                ch, addr = msg.channel, msg.sender
                await channels.send(ch, addr, reply)
            return reply

    from proven.agent import orchestrator  # agent layer decides how to answer

    return await orchestrator.answer(user, msg)


async def handle_task_result(task_id: str, text: str, links: list[Link] | None = None, data: dict | None = None) -> None:
    """Called when an agent task (Devin session or local agent) finishes."""
    from proven.channels import base as channels

    task = store.one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if not task:
        log.warning("result for unknown task %s", task_id)
        return
    _finish_task(task_id, "done", text)
    user = get_user(task["user_id"])
    if not user:
        return
    from proven.engine import gate

    verdict = gate.check(text, task["created"])
    store.audit("gate", "checked", {"task": task_id, **verdict.to_dict()})
    if not verdict.ok:
        # An agent answer with an unproven figure never reaches the client: the accountant reviews it.
        _finish_task(task_id, "awaiting_review", text)
        reviewer = store.one("SELECT * FROM users WHERE org_id=? AND role='accountant' ORDER BY created LIMIT 1", (user["org_id"],))
        if reviewer and reviewer["id"] != user["id"]:
            ev = Event(kind="task_result", client=user.get("client", ""), audience="accountant", severity=Severity.NORMAL,
                       title=f"Agent answer for {user['name']} has unproven figures: {', '.join(verdict.unproven[:5])}",
                       body=f"No Lean certificate backs {', '.join(verdict.unproven)}. Draft answer:\n\n{text[:2500]}",
                       links=links or [], requires_confirmation=True, proposed_action=f"Send it to {user['name']} anyway.",
                       data={"action": "send_client_message", "target_user_id": user["id"], "client_message": text,
                             "client_links": [{"title": l.title, "url": l.url} for l in (links or [])], "gate": verdict.to_dict()})
            await publish(ev, [reviewer["id"]])
        ch, addr = address_for(user)
        await channels.send(ch, addr, "I have an answer, but not every figure in it is proven yet, so "
                            + ("Fiona is checking it before I send it." if reviewer else "I'm holding it back. Please ask again."))
        return
    ch, addr = address_for(user)
    await channels.send(ch, addr, text, links=links or [])


async def handle_call_result(event_id: str, transcript: str, collected: dict[str, Any]) -> None:
    """Called by the ElevenLabs post-call webhook. `collected` may hold
    {"decision": "approve"|"decline"|"callback", "confirmed_amount_p": int, "note": str}."""
    event = store.one("SELECT * FROM events WHERE id=?", (event_id,))
    store.audit("voice", "call_result", {"event": event_id, "collected": collected, "transcript": transcript[:2000]})
    if not event:
        return
    task = store.one("SELECT * FROM tasks WHERE event_id=? AND status='awaiting_confirmation'", (event_id,))
    decision = str(collected.get("decision", "")).lower()
    if task and decision in ("approve", "decline"):
        await handle_confirmation(task["id"], decision == "approve", via="voice")
