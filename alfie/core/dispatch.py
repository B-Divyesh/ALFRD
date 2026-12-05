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

from alfie import config
from alfie.core import store
from alfie.core.models import CallBrief, Event, InboundMessage, Link, Severity

log = logging.getLogger("alfie.dispatch")

# Actions the agent may run after a YES. Registered by engine modules:
#   register_action("send_chase", fn)  where fn(event_payload: dict) -> Awaitable[str] | str
_ACTIONS: dict[str, Callable[[dict[str, Any]], Any]] = {}


def register_action(name: str, fn: Callable[[dict[str, Any]], Any]) -> None:
    _ACTIONS[name] = fn


# ----------------------------------------------------------------------------- users


def get_user(user_id: str) -> dict[str, Any] | None:
    return store.one("SELECT * FROM users WHERE id=?", (user_id,))


def users_at_address(channel: str, sender: str) -> list[dict[str, Any]]:
    """Every user reachable at this address (one phone can be several personas, e.g. Helen and Fiona
    in a demo). Clients first, then by creation."""
    sender = (sender or "").strip()
    bare = sender.replace("whatsapp:", "")
    order = " ORDER BY (role='client') DESC, created"
    if channel == "telegram":
        return store.rows("SELECT * FROM users WHERE telegram_chat_id=?" + order, (sender,))
    if channel == "whatsapp":
        return store.rows("SELECT * FROM users WHERE whatsapp=? OR phone=?" + order, (bare, bare))
    if channel == "imessage":
        return store.rows("SELECT * FROM users WHERE imessage=? OR phone=?" + order, (bare, bare))
    if channel in ("voice", "web"):
        return store.rows("SELECT * FROM users WHERE phone=? OR id=?" + order, (bare, sender))
    if channel == "email":
        from alfie.channels import email as email_channel

        email_channel.ensure_column()
        return store.rows("SELECT * FROM users WHERE email<>'' AND lower(email)=lower(?)" + order, (sender,))
    return []


def find_user_by_address(channel: str, sender: str) -> dict[str, Any] | None:
    """Plain messages come from the client persona at a shared address (else the first user)."""
    found = users_at_address(channel, sender)
    return found[0] if found else None


def persona_prefix(user: dict[str, Any], channel: str, addr: str) -> str:
    """'For Fiona (accountant):' when this address is shared and the recipient isn't the client."""
    if user.get("role") == "client" or channel == "web":
        return ""
    if len(users_at_address(channel, addr)) < 2:
        return ""
    return f"For {(user.get('name') or 'you').split()[0]} ({user.get('role')}):\n"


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
    first = channel or user.get("preferred_channel") or "telegram"
    if first == "web":  # they chose the website chat: keep the conversation there
        return "web", user["id"]
    order = [first, "telegram", "whatsapp", "imessage", "email"]
    fields = {"telegram": "telegram_chat_id", "whatsapp": "whatsapp", "imessage": "imessage", "email": "email"}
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
    from alfie.channels import base as channels  # lazy: channels module is optional at import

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
        if ev.data.get("action") and not ev.requires_confirmation:
            # Nothing costly and nothing leaves the firm: Alfie does it and reports, it does not ask.
            done = await run_action(ev.data["action"], {**ev.data, "_org_id": user.get("org_id", ""), "_user_id": user["id"]})
            entry["action_result"] = done
            text += f"\n\nI've dealt with it: {done}"
            store.audit("agent", "auto_action", {"event": event_id, "action": ev.data["action"], "result": done})
        ch, addr = address_for(user)
        attachments: list[Any] = []
        if route == "call":
            brief = CallBrief(
                to_number="" if ev.data.get("no_call") else (ev.data.get("call_to") or user.get("phone") or ""),
                person_name=user["name"],
                reason=ev.title,
                details=ev.data.get("spoken_details", ev.body),
                question=ev.data.get("spoken_question", ev.proposed_action or "Can you look at this today?"),
                amount_p=ev.exposure_p,
                event_id=event_id,
                script=ev.data.get("call_script", ""),
            )
            call = await channels.place_call(brief) if brief.to_number else None
            if call is not None:
                entry["call"] = call.__dict__
            if call is None or call.dry_run or not call.ok:
                note = await _voice_note(brief, ch)  # no voice line: say it in a WhatsApp voice note instead
                if note:
                    attachments.append(note)
                    entry["voice_note"] = str(note)
        text = persona_prefix(user, ch, addr) + text
        entry["message"] = (await channels.send(ch, addr, text, links=links, buttons=buttons, attachments=attachments,
                                                event_id=event_id)).__dict__
        _set_event_status(event_id, "notified")
        results.append(entry)
    return results


async def _voice_note(brief: CallBrief, channel: str) -> Any:
    """ElevenLabs voice note of the call script, for chats that can carry audio. None if unavailable."""
    from alfie.channels import base as channels

    if channels.force_dry_run() or not (channel == "web" or channels.configured(channel)):
        return None
    try:
        from alfie.channels import voice
        from alfie.media import tts

        # WhatsApp shows ogg/opus as a voice-note bubble; iPhones, browsers and email play mp3
        make = tts.voice_note if channel == "whatsapp" else tts.synthesize
        return await asyncio.to_thread(make, voice.call_script(brief))
    except Exception as e:
        log.warning("voice note unavailable: %s", e)
        return None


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
    owner = get_user(task["user_id"]) or {}
    data = {**payload.get("data", {}), "_org_id": owner.get("org_id", ""), "_user_id": owner.get("id", "")}
    result = await run_action(task["kind"], data) if task["kind"] else "confirmed"
    _finish_task(task_id, "done", result)
    _set_event_status(task["event_id"], "confirmed")
    store.audit(via or "user", "confirmed", {"task": task_id, "result": result})
    return f"Done. {result}"


def _finish_task(task_id: str, status: str, result: str) -> None:
    with store.db() as conn:
        conn.execute("UPDATE tasks SET status=?, result=?, updated=? WHERE id=?", (status, result, store.now(), task_id))


def _task_for_code(user_id: str | list[str], code: str | None) -> dict[str, Any] | None:
    ids = [user_id] if isinstance(user_id, str) else list(user_id)
    q = ",".join("?" * len(ids))
    pending = store.rows(
        f"SELECT * FROM tasks WHERE user_id IN ({q}) AND status='awaiting_confirmation' ORDER BY created DESC", tuple(ids)
    )
    if code:
        pending = [t for t in pending if short_code(t["id"]) == code.upper()]
    return pending[0] if pending else None


async def handle_inbound(msg: InboundMessage) -> str:
    """Every channel calls this. Returns the reply text it also sent back."""
    from alfie.channels import base as channels

    from alfie.agent import intake

    personas = users_at_address(msg.channel, msg.sender)
    user = personas[0] if personas else None
    safe_text = intake.redact(msg.text or "")
    safe_raw = {k: (intake.redact(v) if isinstance(v, str) else v) for k, v in (msg.raw or {}).items()}
    with store.db() as conn:
        conn.execute(
            "INSERT INTO inbox (id, created, channel, sender, text, user_id, payload) VALUES (?,?,?,?,?,?,?)",
            (store.new_id("in"), store.now(), msg.channel, msg.sender, safe_text, user["id"] if user else "", store.dumps(safe_raw)),
        )
    if not user:
        if msg.channel == "web":
            return f"I don't know this account yet. Sign up here: {config.settings.public_base_url}/app/"
        # First message from a new address: create their demo account and send the welcome and demo steps.
        from alfie.agent import onboarding

        user = onboarding.signup_from_message(msg.channel, msg.sender)
        return await onboarding.welcome(user, msg.channel, msg.sender)

    text = (msg.text or "").strip()
    if text.lower().startswith(("/start", "start ")) and msg.channel == "telegram":
        return ""  # handled by the connect flow in the telegram webhook

    async def say(reply: str) -> str:
        if msg.channel != "web" and reply:
            await channels.send(msg.channel, msg.sender, reply)
        return reply

    m = _YESNO.match(text)
    if m:
        task = _task_for_code([p["id"] for p in personas], m.group(2))
        if task:
            return await say(await handle_confirmation(task["id"], m.group(1).lower() in ("yes", "y", "confirm"), via=msg.channel))

    if msg.media and all(_is_audio_media(msg, i, m) for i, m in enumerate(msg.media)):
        heard = await intake.transcribe_media(user, msg.media, msg.raw or {})
        if heard:
            await say(f"I heard: \"{heard[:400]}\"")
            msg = InboundMessage(msg.channel, msg.sender, heard, [], {**(msg.raw or {}), "transcribed": True})
            text = heard
        else:
            return await say("I couldn't make out that voice note - could you say it again or type it?")

    creds_reply = await intake.handle_credentials(user, msg.sender, text)
    if creds_reply:
        return await say(creds_reply)

    if msg.media:
        from alfie.agent import demo

        demo.set_state(user["id"], awaiting="")
        await say("Got it - filing and reading your document now…")
        return await say(await intake.handle_upload(user, msg.media, msg.raw or {}))

    req = intake.open_request([p["id"] for p in personas])
    if req and text and not re.fullmatch(r"\s*[1-9]\s*", text) and not text.startswith("/") \
            and text.lower() not in ("menu", "hi", "hello", "demo", "help", "start"):
        return await say(intake.answer_request(req, text))

    from alfie.agent import orchestrator  # agent layer decides how to answer

    return await orchestrator.answer(user, msg)


async def handle_task_result(task_id: str, text: str, links: list[Link] | None = None, data: dict | None = None) -> None:
    """Called when an agent task (Devin session or local agent) finishes."""
    from alfie.channels import base as channels

    task = store.one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if not task:
        log.warning("result for unknown task %s", task_id)
        return
    _finish_task(task_id, "done", text)
    user = get_user(task["user_id"])
    if not user:
        return
    from alfie.engine import gate

    verdict = gate.check(text, task["created"])
    if not verdict.ok:  # amounts taken from the client's own proved figures need no citation
        try:
            from alfie.agent import context

            extra = await asyncio.to_thread(context.client_certificate_ids, user.get("client") or "carter")
            verdict = gate.check(text, task["created"], extra_ids=extra)
        except Exception as e:
            log.debug("no client certificates for the gate: %s", e)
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
    await channels.send(ch, addr, gate.humanise(text, verdict), links=links or [])


async def handle_call_result(event_id: str, transcript: str, collected: dict[str, Any]) -> None:
    """Called when a call ends or the voice agent records a decision (ElevenLabs tool or post-call
    webhook; both may fire). `collected` may hold {"decision": "approve"|"decline"|"callback",
    "confirmed_amount_p": int, "note": str}. Runs the decision once, then sends the person ONE
    wrap-up message: what they decided, what was done, and the link to the details and evidence."""
    from alfie.channels import base as channels
    from alfie.engine.pdftext import fmt_p

    event = store.one("SELECT * FROM events WHERE id=?", (event_id,))
    store.audit("voice", "call_result", {"event": event_id, "collected": collected, "transcript": transcript[:2000]})
    if not event:
        return
    decision = str(collected.get("decision", "")).lower()
    task = store.one("SELECT * FROM tasks WHERE event_id=? ORDER BY created DESC LIMIT 1", (event_id,))
    outcome = ""
    if task and task["status"] == "awaiting_confirmation" and decision in ("approve", "decline"):
        outcome = await handle_confirmation(task["id"], decision == "approve", via="voice")
    wrap_key = f"{event_id}:{collected.get('call_id', '')}"  # one wrap-up per call, however many times it is reported
    wrapped = store.one("SELECT id FROM audit WHERE action='call_wrapup' AND detail=?", (wrap_key,))
    if wrapped and not outcome:
        return  # the second notification for the same call: nothing new to say
    user = get_user(event["user_id"])
    if not user:
        return
    lines = [f"Thanks for taking the call about: {event['title']}"]
    if outcome:
        lines.append(("You said yes. " if decision == "approve" else "You said no. ") + outcome)
    elif task and task["status"] == "awaiting_confirmation":
        code = short_code(task["id"])
        lines.append(("No problem - it stays open. " if decision == "callback" else "I didn't catch a decision on the call. ")
                     + f"Reply YES {code} or NO {code} here whenever you're ready.")
    amount = collected.get("confirmed_amount_p")
    if isinstance(amount, int) and amount and event["exposure_p"] and amount != event["exposure_p"]:
        lines.append(f"You gave the amount as {fmt_p(amount)}; I'll have that checked against the records before anything is booked.")
    if collected.get("note"):
        lines.append(f"Noted: {str(collected['note'])[:300]}")
    ch, addr = address_for(user)
    wrap = "\n".join(lines)
    await channels.send(ch, addr, persona_prefix(user, ch, addr) + wrap,
                        links=[Link("Details and evidence", event_link(event_id))], event_id=event_id)
    rang = (store.loads(event["payload"]).get("data") or {}).get("call_to", "")
    if rang and (ch, addr) != ("imessage", rang):  # the call rang another phone (the demo line): tell that phone too
        await channels.send("imessage", rang, wrap, links=[Link("Details and evidence", event_link(event_id))], event_id=event_id)
    store.audit("voice", "call_wrapup", wrap_key)


def _is_audio_media(msg: InboundMessage, i: int, media: str) -> bool:
    from alfie.media import stt

    return stt.is_audio(str(media), str((msg.raw or {}).get(f"MediaContentType{i}", "")))
