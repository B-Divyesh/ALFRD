"""Calling Alfie.

A call is the urgent lane: whatever the caller asks is handled straight away, answered by voice
in a sentence or two, and the full answer (links, videos, documents, approval requests) goes to
their messages as usual. The same core serves a real phone call (Twilio) and a call from the
browser (ElevenLabs agent), so both behave identically.
"""
from __future__ import annotations

import re
from typing import Any

from alfie.core import dispatch, store
from alfie.core.models import InboundMessage

MENU_SPOKEN = "I can explain a statement, work out your tax, check your books or file your update. What do you need?"
SPOKEN_LIMIT = 320

_URL = re.compile(r"https?://\S+")
_LINK_LINE = re.compile(r"^[^\n]{0,90}:\s*https?://\S+\s*$")
_YES_NO = re.compile(r"\s*-?\s*[Rr]eply YES [A-Z0-9]{4,8} or NO [A-Z0-9]{4,8}(?: here)?(?: whenever you're ready)?\.?")


def bare(phone: str) -> str:
    return re.sub(r"[^\d+]", "", (phone or "").replace("whatsapp:", ""))


def caller_user(phone: str) -> dict[str, Any]:
    """The person behind a phone number (their client persona first). A number Alfie has never
    seen gets a demo account on the spot, exactly as if they had texted."""
    number = bare(phone)
    rows = store.rows("SELECT * FROM users WHERE phone=? OR imessage=? OR whatsapp=? ORDER BY (role='client') DESC, created",
                      (number, number, number)) if number else []
    if rows:
        return rows[0]
    from alfie.agent import onboarding

    return onboarding.signup_from_message("imessage", number or "unknown")


def spoken_version(reply: str) -> tuple[str, bool]:
    """What to say out loud for a written reply, and whether more was left for their messages.
    Links, approval codes and 'next step' hints are for reading, not for hearing."""
    text = reply or ""
    if "Pick something to try" in text:
        return MENU_SPOKEN, False
    more = False
    kept = []
    for line in text.splitlines():
        if re.match(r"^\s*Next:", line):
            continue
        if _LINK_LINE.match(line):
            more = True
            continue
        kept.append(re.sub(r"^\s*[-•]\s+", "", line))
    # each written line becomes its own sentence, so a list doesn't run together when spoken
    text = " ".join(l if re.search(r"[.!?:;,…]$", l) else l + "." for l in (k.strip() for k in kept) if l)
    if _URL.search(text):
        more = True
        text = _URL.sub("", text)
    approval = bool(_YES_NO.search(text))
    text = _YES_NO.sub("", text)
    text = re.sub(r"Shall I go ahead\?\s*", "", text)
    text = re.sub(r"\b(\d+)/\1 (?:figures|calculations|checks)[^.]*\.", "Every figure is proved.", text)  # "22/22 figures proved in Lean."
    text = re.sub(r"\b(\d+)/(\d+)\b", r"\1 of \2", text)
    text = text.replace("item(s)", "items")
    if text.rstrip().endswith("…"):  # "Give me a sec - I'm making…": on a call, say where it will arrive
        text = text.rstrip().rstrip("…").rstrip() + ". I'll send it to your messages."
    text = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s{2,}", " ", text)).strip()
    if approval:
        more = True
        text = (text + " I've sent you the approval request.").strip()
    if len(text) > SPOKEN_LIMIT:
        more = True
        out = ""
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            if len(out) + len(sentence) + 1 > SPOKEN_LIMIT:
                break
            out = (out + " " + sentence).strip()
        text = out or text[:SPOKEN_LIMIT].rsplit(" ", 1)[0] + "."
    return text, more


def _pending(org_id: str) -> list[dict[str, Any]]:
    return store.rows(
        "SELECT t.id, t.user_id, COALESCE(e.title, t.request, 'a request') AS title FROM tasks t LEFT JOIN events e ON e.id=t.event_id "
        "WHERE t.status='awaiting_confirmation' AND t.user_id IN (SELECT id FROM users WHERE org_id=?) ORDER BY t.created DESC", (org_id,))


async def voice_request(user: dict[str, Any], text: str, call_id: str = "", source: str = "phone") -> dict[str, str]:
    """Handle one spoken request now. Returns what to say, the full written reply, and the kind of outcome."""
    from alfie.channels import base as channels
    from alfie.channels import voice

    text = (text or "").strip()
    store.audit("call-in", "request", {"user": user["id"], "text": text[:500], "source": source, "priority": "urgent", "call_id": call_id})
    words = text.split()
    decision = voice.decision_from_speech(text) if 0 < len(words) <= 6 else "callback"
    if decision in ("approve", "decline"):
        waiting = _pending(user["org_id"])
        if len(waiting) == 1:
            result = await dispatch.handle_confirmation(waiting[0]["id"], decision == "approve", via="call")
            spoken, _ = spoken_version(result)
            return {"spoken": spoken, "reply": result, "kind": "decision"}
        if len(waiting) > 1:
            lines = [f"- {t['title']} - reply YES {dispatch.short_code(t['id'])} or NO {dispatch.short_code(t['id'])}" for t in waiting]
            ch, addr = dispatch.address_for(user)
            listing = "Waiting on you:\n" + "\n".join(lines)
            await channels.send(ch, addr, listing)
            spoken = (f"You have {len(waiting)} things waiting. " + " ".join(f"{t['title'].rstrip('.')}." for t in waiting[:2])
                      + " I've sent the list to your messages.")
            return {"spoken": spoken, "reply": listing, "kind": "pending_list"}
        if len(words) <= 3:  # a bare yes or no with nothing to approve is not a request
            spoken = "Nothing is waiting for your approval right now. What do you need?"
            return {"spoken": spoken, "reply": spoken, "kind": "nothing_pending"}
    ch, addr = dispatch.address_for(user)
    reply = await dispatch.handle_inbound(InboundMessage(ch, addr, text, raw={"priority": "urgent", "via": "call", "call_id": call_id}))
    spoken, more = spoken_version(reply or "")
    if not spoken:
        spoken = "I'm on it."
        more = True
    if more and "messag" not in spoken.lower():  # say it once
        spoken += " I've sent the details to your messages."
    return {"spoken": spoken, "reply": reply or "", "kind": "request"}
