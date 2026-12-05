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

from typing import Any
from xml.sax.saxutils import escape, quoteattr

import httpx

from alfie import config
from alfie.channels.base import http_client
from alfie.core.models import CallBrief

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


def call_script(brief: CallBrief) -> str:
    """What a non-agent call says (Twilio fallback) and what the outbox shows for every call."""
    if brief.script:
        return brief.script
    name = brief.person_name.split(" ")[0] if brief.person_name else "there"
    lines = [
        f"Hello {name}, this is the Keane and Keith assistant calling about something that needs you today.",
        brief.reason.rstrip(".") + ".",
        brief.details,
    ]
    if brief.amount_p:
        lines.append(f"The amount involved is {amount_words(brief.amount_p)}.")
    lines.append(brief.question)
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


def gather_twiml(brief: CallBrief) -> str:
    s = config.settings
    action = f"{s.public_base_url}/webhooks/twilio/voice-gather?event_id={brief.event_id}"
    return (
        "<Response>"
        f'<Say voice="Polly.Amy-Neural" language="en-GB">{escape(call_script(brief))}</Say>'
        f'<Gather input="speech" language="en-GB" speechTimeout="auto" action={quoteattr(action)} method="POST">'
        '<Say voice="Polly.Amy-Neural" language="en-GB">Say yes to go ahead, or no to leave it for Fiona to review.</Say>'
        "</Gather>"
        '<Say voice="Polly.Amy-Neural" language="en-GB">I did not catch that. I will send you the details by message. Goodbye.</Say>'
        "</Response>"
    )


def voice_from() -> str:
    s = config.settings
    return s.twilio_voice_from or s.twilio_whatsapp_from.replace("whatsapp:", "")


async def call_elevenlabs_twilio(brief: CallBrief) -> tuple[str, dict[str, Any]]:
    """The ElevenLabs agent on an ordinary Twilio call: ElevenLabs' register-call returns TwiML that
    streams the call to the agent (which does its own speech-to-text and voice), and Twilio places the
    call fetching that TwiML from a single-use URL on our public base (trial accounts can't send TwiML inline)."""
    s = config.settings
    frm = voice_from()
    async with http_client(30) as client:
        r = await client.post("https://api.elevenlabs.io/v1/convai/twilio/register-call",
                              headers={"xi-api-key": s.elevenlabs_api_key},
                              json={"agent_id": s.elevenlabs_agent_id, "from_number": frm, "to_number": brief.to_number,
                                    "direction": "outbound",
                                    "conversation_initiation_client_data": {"dynamic_variables": dynamic_variables(brief)}})
        if r.status_code >= 300:
            raise RuntimeError(f"elevenlabs register-call {r.status_code}: {r.text[:200]}")
        twiml = r.text if r.text.lstrip().startswith("<") else (r.json().get("twiml") or r.text)
        url = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Calls.json"
        from alfie.api import twiml_routes

        token = twiml_routes.save(twiml)
        form = {"To": brief.to_number, "From": frm, "Url": f"{s.public_base_url}/webhooks/twilio/twiml/{token}"}
        t = await client.post(url, data=form,
                              auth=httpx.BasicAuth(s.twilio_account_sid, s.twilio_auth_token))
    data = t.json() if t.content else {}
    if t.status_code >= 300:
        raise RuntimeError(f"twilio {t.status_code}: {data.get('message', t.text[:200])}")
    return data.get("sid", ""), {"sid": data.get("sid"), "status": data.get("status"), "from": frm}


def _play_or_say(text: str) -> str:
    """ElevenLabs voice as <Play> (cached mp3 behind a public share link); Twilio's own voice if that fails."""
    try:
        from alfie.media import tts
        from alfie.storage import files

        mp3 = tts.synthesize(text)
        row = files.save_file("voice", mp3.name, mp3.read_bytes(), folder="calls")
        return f"<Play>{escape(files.share_url(row['id']))}</Play>"
    except Exception:
        return f'<Say voice="Polly.Amy-Neural" language="en-GB">{escape(text)}</Say>'


def gather_key(event_id: str) -> str:
    """Unguessable key for one call's answer URL (HMAC of the event id with our API token)."""
    import hashlib
    import hmac

    return hmac.new(config.settings.api_token.encode(), f"gather:{event_id}".encode(), hashlib.sha256).hexdigest()[:32]


def gather_twiml_voiced(brief: CallBrief) -> str:
    """Trial-friendly call: ElevenLabs audio, then one yes/no answered by speech or keypad."""
    s = config.settings
    action = f"{s.public_base_url}/webhooks/twilio/voice-gather?event_id={brief.event_id}&k={gather_key(brief.event_id)}"
    ask = "Press 1 or say yes to go ahead. Press 2 or say no to leave it."
    return (
        '<?xml version="1.0" encoding="UTF-8"?><Response>'
        + _play_or_say(call_script(brief))
        + f'<Gather input="speech dtmf" numDigits="1" language="en-GB" speechTimeout="auto" timeout="6" action={quoteattr(action)} method="POST">'
        + _play_or_say(ask)
        + "</Gather>"
        + f'<Redirect method="POST">{escape(action + "&noinput=1")}</Redirect>'  # no answer: still send the follow-up
        + "</Response>"
    )


async def call_twilio(brief: CallBrief) -> tuple[str, dict[str, Any]]:
    """Twilio call whose TwiML is fetched from a single-use URL on our public base
    (trial accounts reject inline TwiML and extra parameters)."""
    import asyncio

    from alfie.api import twiml_routes

    s = config.settings
    frm = voice_from()
    twiml = await asyncio.to_thread(gather_twiml_voiced, brief)
    token = twiml_routes.save(twiml)
    url = f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Calls.json"
    form = {"To": brief.to_number, "From": frm, "Url": f"{s.public_base_url}/webhooks/twilio/twiml/{token}"}
    async with http_client(30) as client:
        r = await client.post(url, data=form, auth=httpx.BasicAuth(s.twilio_account_sid, s.twilio_auth_token))
    data = r.json() if r.content else {}
    if r.status_code >= 300:
        raise RuntimeError(f"twilio {r.status_code}: {data.get('message', r.text[:200])}")
    return data.get("sid", ""), {"sid": data.get("sid"), "status": data.get("status"), "from": frm}


def decision_from_speech(speech: str) -> str:
    """Map a spoken answer to approve | decline | callback (used by the Twilio fallback)."""
    import re

    t = " " + re.sub(r"[^a-z']+", " ", (speech or "").lower()).strip() + " "  # "Go ahead." -> " go ahead "
    if any(w in t for w in (" not sure ", " call me back ", " call back ", " later ", " let me think ", " don't know ", " maybe ",
                            " need to check ", " speak to ", " talk to ")):
        return "callback"  # hesitation is never taken as a yes
    if any(w in t for w in (" no ", " don't ", " do not ", " stop ", " leave it ", " not now ", " nope ", " decline ", " cancel ")):
        return "decline"
    if any(w in t for w in (" yes ", " yeah ", " yep ", " yup ", " go ahead ", " please do ", " do it ", " send it ", " okay ", " ok ",
                            " sure ", " confirm ", " approve ", " approved ", " absolutely ", " correct ", " go for it ")):
        return "approve"
    return "callback"
