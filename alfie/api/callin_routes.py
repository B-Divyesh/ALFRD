"""Calling Alfie: the phone webhook (Twilio) and the browser call (ElevenLabs agent).

  POST /webhooks/twilio/voice-inbound        someone rings Alfie's number: greet, listen
  POST /webhooks/twilio/voice-inbound/ask    their words -> handled now, answered by voice, up to 3 turns
  POST /api/voice/tools/ask                  the browser agent's one tool: same core, same answers
  GET  /api/me/callin                        what the chat page needs to show a "Call Alfie" button

Every call is treated as urgent (see alfie/agent/callin.py). Twilio requests are accepted with a
valid signature or the per-deployment key in the URL that scripts/setup_phone.py configures.
"""
from __future__ import annotations

import asyncio
import hmac
import os
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel

from alfie import config
from alfie.agent import callin, onboarding
from alfie.api.auth import require_token
from alfie.channels import voice, whatsapp

router = APIRouter()
_background: set[asyncio.Task] = set()

ANSWER_BUDGET_S = 9.0  # Twilio waits about 15 s for TwiML; past this we promise the answer by message
MAX_TURNS = 3


async def _form(request: Request) -> dict[str, str]:
    form = await request.form()
    return {k: str(v) for k, v in form.items()}


def _public_url(request: Request) -> str:
    url = config.settings.public_base_url + request.url.path
    return url + ("?" + request.url.query if request.url.query else "")


def _check_twilio(request: Request, params: dict[str, str], k: str) -> None:
    if not config.settings.twilio_auth_token:
        return
    if k and hmac.compare_digest(k, voice.gather_key("inbound")):
        return
    if whatsapp.validate_signature(_public_url(request), params, request.headers.get("x-twilio-signature", "")):
        return
    raise HTTPException(status_code=403, detail="not a call from our phone line")


def _url(path: str, **query: Any) -> str:
    q = "&".join(f"{k}={v}" for k, v in {"k": voice.gather_key("inbound"), **query}.items())
    return f"{config.settings.public_base_url}{path}?{q}"


async def _say(text: str) -> str:
    return await asyncio.to_thread(voice._play_or_say, text)


def _gather(action: str, inner: str) -> str:
    return (f'<Gather input="speech" language="en-GB" speechTimeout="auto" timeout="6" action={quoteattr(action)} method="POST">'
            f"{inner}</Gather>")


def _twiml(body: str) -> Response:
    return Response(content=f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>', media_type="application/xml")


@router.post("/webhooks/twilio/voice-inbound")
async def voice_inbound(request: Request, k: str = Query(default=""), retry: int = Query(default=0)) -> Response:
    params = await _form(request)
    _check_twilio(request, params, k)
    user = await asyncio.to_thread(callin.caller_user, params.get("From", ""))
    first = (user.get("name") or "there").split()[0]
    body = _gather(_url("/webhooks/twilio/voice-inbound/ask", turn=1), await _say(f"Hi {first}, it's Alfie. What do you need?"))
    if not retry:  # silence: ask once more, then say goodbye
        body += f'<Redirect method="POST">{escape(_url("/webhooks/twilio/voice-inbound", retry=1))}</Redirect>'
    else:
        body += await _say("I couldn't hear you. Text me instead and I'll get straight on it. Goodbye.")
    return _twiml(body)


@router.post("/webhooks/twilio/voice-inbound/ask")
async def voice_inbound_ask(request: Request, k: str = Query(default=""), turn: int = Query(default=1),
                            miss: int = Query(default=0)) -> Response:
    params = await _form(request)
    _check_twilio(request, params, k)
    speech = (params.get("SpeechResult") or "").strip()
    if not speech:
        if miss >= 2:
            return _twiml(await _say("I couldn't hear you. Text me instead and I'll get straight on it. Goodbye."))
        return _twiml(_gather(_url("/webhooks/twilio/voice-inbound/ask", turn=turn, miss=miss + 1),
                              await _say("I didn't catch that. What do you need?")))
    user = await asyncio.to_thread(callin.caller_user, params.get("From", ""))
    task = asyncio.create_task(callin.voice_request(user, speech, call_id=params.get("CallSid", "")))
    _background.add(task)
    task.add_done_callback(_background.discard)
    try:
        spoken = (await asyncio.wait_for(asyncio.shield(task), ANSWER_BUDGET_S))["spoken"]
    except asyncio.TimeoutError:
        spoken = "I'm on it - I'll message you the answer in a moment."
    except Exception:
        spoken = "Something went wrong on my side. I've noted your request and will message you."
    body = await _say(spoken)
    if turn < MAX_TURNS:
        body += _gather(_url("/webhooks/twilio/voice-inbound/ask", turn=turn + 1), await _say("Anything else?"))
    body += await _say("Thanks for calling. Goodbye.")
    return _twiml(body)


class AskIn(BaseModel):
    user_key: str = ""
    text: str = ""
    conversation_id: str = ""


@router.post("/api/voice/tools/ask", dependencies=[Depends(require_token)])
async def voice_tool_ask(body: AskIn) -> dict[str, str]:
    user = onboarding.user_for_key(body.user_key)
    if not user:
        raise HTTPException(status_code=404, detail="unknown caller")
    out = await callin.voice_request(user, body.text, call_id=body.conversation_id or "", source="browser")
    return {"reply": out["spoken"], "kind": out["kind"]}


@router.get("/api/me/callin")
def me_callin(x_alfie_key: str = Header(default=""), ukey: str = Query(default="")) -> dict[str, str]:
    if not onboarding.user_for_key(x_alfie_key or ukey):
        raise HTTPException(status_code=401, detail="missing or wrong key")
    return {"agent_id": os.environ.get("ELEVENLABS_CALLIN_AGENT_ID", "").strip(), "phone_number": config.settings.twilio_voice_from}
