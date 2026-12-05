"""Outbound phone calls.

Primary: ElevenLabs Agents outbound call through its Twilio integration
    POST https://api.elevenlabs.io/v1/convai/twilio/outbound-call   (header xi-api-key)
    {"agent_id", "agent_phone_number_id", "to_number",
     "conversation_initiation_client_data": {"dynamic_variables": {...}}}
    -> {"success", "message", "conversation_id", "callSid"}
    The agent (see scripts/setup_elevenlabs_agent.py) uses the dynamic variables
    person_name, reason, details, question, amount, amount_digits, event_id and two server tools
    (get_case, record_decision) that call back into /api/voice/tools/*.

Fallback (ElevenLabs not configured, Twilio is): Twilio Programmable Voice call
    POST https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json  with inline Twiml:
    <Say> the same script, then <Gather input="speech"> posting to /webhooks/twilio/voice-gather.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

import httpx

from proven import config
from proven.channels.base import http_client
from proven.core.models import CallBrief

ELEVENLABS_OUTBOUND_URL = "https://api.elevenlabs.io/v1/convai/twilio/outbound-call"

_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _under_thousand(n: int) -> str:
    parts = []
    hundreds, rest = divmod(n, 100)
    if hundreds:
        parts.append(f"{_ONES[hundreds]} hundred")
    if rest:
        if hundreds:
            parts.append("and")
        if rest < 20:
            parts.append(_ONES[rest])
        else:
            tens, ones = divmod(rest, 10)
            parts.append(_TENS[tens] + (f"-{_ONES[ones]}" if ones else ""))
    return " ".join(parts)


def number_words(n: int) -> str:
    """British English words for a non-negative integer (to the billions)."""
    if n == 0:
        return "zero"
    chunks = []
    for value, name in ((1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand")):
        if n >= value:
            chunks.append(f"{_under_thousand(n // value)} {name}")
            n %= value
    if n:
        if chunks and n < 100:
            chunks.append("and")
        chunks.append(_under_thousand(n))
    return " ".join(chunks)


def amount_digits(pence: int) -> str:
    sign = "-" if pence < 0 else ""
    pounds, p = divmod(abs(int(pence)), 100)
    return f"{sign}£{pounds:,}.{p:02d}"


def amount_words(pence: int) -> str:
    """e.g. 248077 -> 'two thousand four hundred and eighty pounds and seventy-seven pence'."""
    pence = int(pence)
    sign = "minus " if pence < 0 else ""
    pounds, p = divmod(abs(pence), 100)
    words = f"{number_words(pounds)} pound{'s' if pounds != 1 else ''}"
    if p:
        words += f" and {number_words(p)} pence"
    return sign + words


def dynamic_variables(brief: CallBrief) -> dict[str, str]:
    return {
        "person_name": brief.person_name or "there",
        "reason": brief.reason,
        "details": brief.details,
        "question": brief.question,
        "amount": f"{amount_words(brief.amount_p)} ({amount_digits(brief.amount_p)})" if brief.amount_p else "",
        "amount_digits": amount_digits(brief.amount_p) if brief.amount_p else "",
        "event_id": brief.event_id,
    }


def clip_sentences(text: str, limit: int = 2000) -> str:
    """Trim long text at a sentence end so a spoken script never stops mid-sentence."""
    t = (text or "").strip()
    if len(t) <= limit:
        return t
    window = t[:limit]
    end = max(window.rfind(". "), window.rfind("! "), window.rfind("? "))
    if end > limit // 2:
        return window[: end + 1]
    return window.rstrip() + "."


def call_script(brief: CallBrief) -> str:
    """What a non-agent call says (Twilio fallback) and what the outbox shows for every call."""
    def sentence(text: str) -> str:
        t = (text or "").strip()
        if not t:
            return ""
        return t[0].upper() + t[1:]

    name = brief.person_name.split(" ")[0] if brief.person_name else "there"
    lines = [
        f"Hello {name}, this is the Keane and Keith assistant calling about something that needs you today.",
        sentence(brief.reason).rstrip(".") + ".",
        sentence(brief.details),
    ]
    if brief.amount_p:
        lines.append(f"The amount involved is {amount_words(brief.amount_p)}.")
    lines.append(sentence(brief.question))
    return " ".join(l.strip() for l in lines if l and l.strip())


async def call_elevenlabs(brief: CallBrief) -> tuple[str, dict[str, Any]]:
    s = config.settings
    body = {
        "agent_id": s.elevenlabs_agent_id,
        "agent_phone_number_id": s.elevenlabs_phone_number_id,
        "to_number": brief.to_number,
        "conversation_initiation_client_data": {"dynamic_variables": dynamic_variables(brief)},
    }
    async with http_client(30) as client:
        r = await client.post(ELEVENLABS_OUTBOUND_URL, json=body, headers={"xi-api-key": s.elevenlabs_api_key})
    data = r.json() if r.content else {}
    if r.status_code >= 300 or data.get("success") is False:
        raise RuntimeError(f"elevenlabs {r.status_code}: {data.get('message') or data.get('detail') or r.text[:200]}")
    return str(data.get("conversation_id") or data.get("callSid") or ""), {
        "conversation_id": data.get("conversation_id"),
        "callSid": data.get("callSid"),
    }


def greeting_audio_url() -> str:
    """Public URL for the ElevenLabs greeting played at the start of a call.

    TWILIO_VOICE_AUDIO can be an absolute path, a repo-relative path or an http(s)
    URL. With nothing set we use assets/voice/urgent_greeting.mp3 when it exists;
    if there is no audio at all the call falls back to <Say> only.
    """
    s = config.settings
    override = (s.twilio_voice_audio or "").strip()
    if override.startswith("http"):
        return override
    path = Path(override) if override else Path("assets/voice/urgent_greeting.mp3")
    if not path.is_absolute():
        path = config.ROOT / path
    if not path.exists():
        return ""
    return f"{s.public_base_url}/{path.relative_to(config.ROOT).as_posix()}"


def twiml(brief: CallBrief) -> str:
    """What the callee hears: optional mp3 greeting, the script, then a spoken yes/no."""
    s = config.settings
    action = f"{s.public_base_url}/webhooks/twilio/voice-gather"
    if brief.event_id:
        # Omit an empty ?event_id=: Twilio signs the URL, and a dangling empty
        # parameter breaks the signature check on the speech callback.
        action += f"?event_id={brief.event_id}"
    parts = ["<Response>"]
    audio = greeting_audio_url()
    if audio:
        parts.append(f"<Play>{escape(audio)}</Play>")
    parts.append(f'<Say voice="Polly.Amy-Neural" language="en-GB">{escape(call_script(brief))}</Say>')
    parts.append(
        f'<Gather input="speech" language="en-GB" speechTimeout="auto" action={quoteattr(action)} method="POST">'
        '<Say voice="Polly.Amy-Neural" language="en-GB">Say yes to go ahead, or no to leave it for Fiona to review.</Say>'
        "</Gather>"
    )
    parts.append(
        '<Say voice="Polly.Amy-Neural" language="en-GB">I did not catch that. I will send you the details by '
        "message. Goodbye.</Say>"
    )
    parts.append("</Response>")
    return "".join(parts)


def gather_twiml(brief: CallBrief) -> str:
    """Kept for callers that inline TwiML; identical to what /webhooks/twilio/voice/twiml serves."""
    return twiml(brief)


async def call_twilio(brief: CallBrief) -> tuple[str, dict[str, Any]]:
    """Place the call with the TwiML served from our own endpoint (Url=, not inline Twiml=)."""
    s = config.settings
    url = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Calls.json"
    twiml_url = f"{s.public_base_url}/webhooks/twilio/voice/twiml?event_id={brief.event_id}"
    # A trial account rejects any parameter beyond To, From and Url
    # ("trial accounts have limited parameter access"), so the request stays this small.
    form = {
        "To": brief.to_number,
        "From": s.twilio_voice_from,
        "Url": twiml_url,
    }
    async with http_client(30) as client:
        r = await client.post(url, data=form, auth=httpx.BasicAuth(s.twilio_account_sid, s.twilio_auth_token))
    data = r.json() if r.content else {}
    if r.status_code >= 300:
        raise RuntimeError(f"twilio {r.status_code}: {data.get('message', r.text[:200])}")
    return data.get("sid", ""), {"sid": data.get("sid"), "status": data.get("status"), "url": twiml_url}


import re

_AFFIRM = (
    "yes", "yeah", "yep", "yup", "go ahead", "please do", "okay", "ok", "sure", "confirm", "do it",
    "that's right", "thats right", "correct", "absolutely", "definitely", "of course",
)
_DENY = (
    "no", "nope", "don't", "dont", "do not", "stop", "leave it", "not now", "cancel", "negative",
    "hold off", "wait",
)


def decision_from_speech(speech: str) -> str:
    """Map a spoken answer to approve | decline | callback (used by the Twilio fallback).

    Speech arrives with punctuation ("Yes, go ahead."), so strip it and match whole words:
    " yes, go ahead. " used to fall through to callback and the call never confirmed anything.
    """
    words = re.sub(r"[^a-z0-9']+", " ", (speech or "").lower()).strip()
    t = f" {words} "
    if any(f" {w} " in t for w in _DENY):
        return "decline"
    if any(f" {w} " in t for w in _AFFIRM):
        return "approve"
    return "callback"
