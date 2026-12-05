"""Inbound webhooks from every provider, plus the ElevenLabs voice-agent tools.

Handlers return quickly and do the work in a background task. Send the header
`X-Proven-Sync: 1` to make a handler finish the work before responding (tests,
and manual curl checks).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import time

import httpx
from decimal import Decimal, InvalidOperation
from typing import Any, Awaitable

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from proven import config
from proven.api.auth import require_token
from proven.channels import base as channels
from proven.channels import imessage, telegram, voice, whatsapp
from proven.core import dispatch, store
from proven.core.models import CallBrief, InboundMessage

log = logging.getLogger("proven.webhooks")
router = APIRouter()

_background: set[asyncio.Task] = set()
EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response/>'


async def _run(request: Request, coro: Awaitable[Any]) -> None:
    """Await when X-Proven-Sync: 1, else run in the background (and keep a reference)."""
    if request.headers.get("x-proven-sync") == "1":
        await coro
        return

    async def guarded():
        try:
            await coro
        except Exception:
            log.exception("background webhook work failed")

    task = asyncio.create_task(guarded())
    _background.add(task)
    task.add_done_callback(_background.discard)


def _public_url(request: Request) -> str:
    """The URL the provider signed: public base + path (+ query)."""
    url = config.settings.public_base_url + request.url.path
    if request.url.query:
        url += "?" + request.url.query
    return url


# ----------------------------------------------------------------------------- Telegram


async def handle_telegram_update(update: dict[str, Any]) -> None:
    """Shared by the webhook and the long-polling runner."""
    if "callback_query" in update:
        cq = update["callback_query"]
        data = str(cq.get("data", ""))
        chat_id = str(((cq.get("message") or {}).get("chat") or {}).get("id") or (cq.get("from") or {}).get("id", ""))
        action, _, task_id = data.partition(":")
        if action in ("confirm", "decline") and task_id:
            reply = await dispatch.handle_confirmation(task_id, action == "confirm", via="telegram")
        else:
            reply = "Sorry, I didn't understand that button."
        try:
            await telegram.answer_callback_query(str(cq.get("id", "")), reply[:180])
        except Exception as e:
            log.warning("answerCallbackQuery failed: %s", e)
        if chat_id:
            await channels.send("telegram", chat_id, reply)
        return

    msg = update.get("message") or update.get("edited_message")
    if not msg:
        return
    chat_id = str((msg.get("chat") or {}).get("id", ""))
    text = msg.get("text") or msg.get("caption") or ""

    if text.startswith("/start"):
        code = text.split(maxsplit=1)[1].strip() if len(text.split(maxsplit=1)) > 1 else ""
        await link_telegram(chat_id, code, msg)
        return

    media: list[str] = []
    file_obj = msg.get("voice") or msg.get("audio") or msg.get("document") or (msg.get("photo") or [None])[-1]
    if file_obj and file_obj.get("file_id"):
        try:
            path = await telegram.download_file(file_obj["file_id"], config.settings.data_dir / "inbox_media")
            if path:
                media.append(str(path))
        except Exception as e:
            log.warning("telegram file download failed: %s", e)
    if not text and media:
        text = "(voice note)" if (msg.get("voice") or msg.get("audio")) else "(file)"
    await dispatch.handle_inbound(InboundMessage("telegram", chat_id, text, media=media, raw=update))


async def link_telegram(chat_id: str, code: str, msg: dict[str, Any]) -> None:
    user = store.one("SELECT * FROM users WHERE connect_code=? AND connect_code!=''", (code,)) if code else None
    if not user:
        await channels.send(
            "telegram", chat_id,
            "Hi! To connect this chat, open the connect page and tap the Telegram button: "
            f"{config.settings.public_base_url}/app/",
        )
        return
    with store.db() as conn:
        conn.execute("UPDATE users SET telegram_chat_id=? WHERE id=?", (chat_id, user["id"]))
    store.audit("telegram", "linked", {"user": user["id"], "chat_id": chat_id})
    first = (user.get("name") or "there").split(" ")[0]
    await channels.send(
        "telegram", chat_id,
        f"Hi {first}, you're connected. I'll message you here when something needs you, "
        "call you only if it's urgent and costly, and handle the small stuff myself. "
        "Ask me anything about your books, e.g. \"How much should I put aside for tax?\"",
    )


@router.post("/webhooks/telegram")
async def telegram_webhook(request: Request):
    secret = config.settings.telegram_webhook_secret
    if secret and not hmac.compare_digest(request.headers.get("x-telegram-bot-api-secret-token", ""), secret):
        raise HTTPException(status_code=401, detail="bad telegram secret token")
    update = await request.json()
    await _run(request, handle_telegram_update(update))
    return {"ok": True}


# ----------------------------------------------------------------------------- WhatsApp (Twilio)


async def _form_dict(request: Request) -> dict[str, str]:
    form = await request.form()
    return {k: str(v) for k, v in form.items()}


def _call_is_ours(call_sid: str) -> bool:
    """Fallback check when the HMAC does not match (proxied URLs break it):
    the SID must be a real call on this account, still running, to the operator."""
    s = config.settings
    if not (call_sid.startswith("CA") and s.twilio_account_sid and s.twilio_auth_token):
        return False
    try:
        r = httpx.get(
            f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}/Calls/{call_sid}.json",
            auth=(s.twilio_account_sid, s.twilio_auth_token), timeout=10,
        )
        if r.status_code >= 300:
            return False
        call = r.json()
    except Exception as e:
        log.warning("call lookup for %s failed: %s", call_sid, e)
        return False
    ends = {"queued", "ringing", "in-progress"}
    operator = "".join(ch for ch in (s.twilio_voice_operator or "") if ch.isdigit())
    to = "".join(ch for ch in str(call.get("to") or "") if ch.isdigit())
    return str(call.get("status")) in ends and (not operator or to == operator)


def _check_twilio(request: Request, params: dict[str, str]) -> None:
    if not config.settings.twilio_auth_token:
        return
    sig = request.headers.get("x-twilio-signature", "")
    if whatsapp.validate_signature(_public_url(request), params, sig):
        return
    # Tunnels and proxies sometimes drop an empty query before signing; accept the bare path too.
    bare = config.settings.public_base_url + request.url.path
    if bare != _public_url(request) and whatsapp.validate_signature(bare, params, sig):
        return
    call_sid = params.get("CallSid", "")
    if call_sid and _call_is_ours(call_sid):
        log.info("twilio signature did not match %s; accepted on live call %s", _public_url(request), call_sid)
        return
    raise HTTPException(status_code=403, detail="bad twilio signature")


@router.post("/webhooks/twilio/whatsapp")
@router.post("/webhooks/twilio-whatsapp")
async def twilio_whatsapp(request: Request):
    params = await _form_dict(request)
    _check_twilio(request, params)
    sender = params.get("From", "")
    text = params.get("Body", "")
    media = [params[f"MediaUrl{i}"] for i in range(int(params.get("NumMedia", "0") or 0)) if params.get(f"MediaUrl{i}")]
    await _run(request, dispatch.handle_inbound(InboundMessage("whatsapp", sender, text, media=media, raw=params)))
    return Response(content=EMPTY_TWIML, media_type="application/xml")


# ----------------------------------------------------------------------------- iMessage (Linq)


@router.post("/webhooks/linq")
async def linq_webhook(request: Request):
    body = await request.body()
    secret = os.environ.get("LINQ_WEBHOOK_SECRET", "").strip()
    if secret and not imessage.verify_signature(secret, body, {k.lower(): v for k, v in request.headers.items()}):
        raise HTTPException(status_code=401, detail="bad linq signature")
    try:
        event = json.loads(body or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="invalid json")
    parsed = imessage.parse_inbound(event)
    if not parsed:
        return {"ok": True, "ignored": event.get("event_type", "")}
    sender, text, media = parsed
    await _run(request, dispatch.handle_inbound(InboundMessage("imessage", sender, text, media=media, raw=event)))
    return {"ok": True}


# ----------------------------------------------------------------------------- ElevenLabs post-call


def verify_elevenlabs_signature(secret: str, body: bytes, header: str, tolerance_s: int = 30 * 60) -> bool:
    """`ElevenLabs-Signature: t=<unix>,v0=<hex hmac-sha256 of "<t>.<body>">` (format used by the official SDKs)."""
    try:
        parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
        ts, sig = parts["t"], parts["v0"]
        if abs(time.time() - int(ts)) > tolerance_s:
            return False
    except Exception:
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sig)


def _to_pence(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int((Decimal(str(value).replace("£", "").replace(",", "").strip()) * 100).quantize(Decimal("1")))
    except (InvalidOperation, ValueError):
        return None


def normalise_collected(results: dict[str, Any], summary: str = "") -> dict[str, Any]:
    """data_collection_results {field: {"value": ...}} -> {"decision", "confirmed_amount_p", "note"}."""

    def val(key: str) -> Any:
        v = results.get(key)
        return v.get("value") if isinstance(v, dict) else v

    decision = str(val("decision") or "").strip().lower()
    if decision in ("yes", "approved", "confirm", "confirmed"):
        decision = "approve"
    elif decision in ("no", "declined", "reject", "rejected"):
        decision = "decline"
    amount = val("confirmed_amount_gbp")
    out: dict[str, Any] = {"decision": decision, "confirmed_amount_p": _to_pence(amount), "note": str(val("note") or summary or "")}
    return out


@router.post("/webhooks/elevenlabs/post-call")
async def elevenlabs_post_call(request: Request):
    body = await request.body()
    secret = os.environ.get("ELEVENLABS_WEBHOOK_SECRET", "").strip()
    if secret and not verify_elevenlabs_signature(secret, body, request.headers.get("elevenlabs-signature", "")):
        raise HTTPException(status_code=401, detail="bad elevenlabs signature")
    event = json.loads(body or b"{}")
    if event.get("type") != "post_call_transcription":
        return {"ok": True, "ignored": event.get("type", "")}
    data = event.get("data") or {}
    dyn = ((data.get("conversation_initiation_client_data") or {}).get("dynamic_variables")) or {}
    event_id = str(dyn.get("event_id") or "")
    transcript = "\n".join(f"{t.get('role', '?')}: {t.get('message') or ''}" for t in data.get("transcript") or [])
    analysis = data.get("analysis") or {}
    collected = normalise_collected(analysis.get("data_collection_results") or {}, analysis.get("transcript_summary") or "")
    collected["conversation_id"] = data.get("conversation_id", "")
    if not event_id:
        store.audit("voice", "post_call_without_event", {"conversation_id": data.get("conversation_id")})
        return {"ok": True, "ignored": "no event_id"}
    await _run(request, dispatch.handle_call_result(event_id, transcript, collected))
    return {"ok": True}


# ----------------------------------------------------------------------------- voice agent tools


def _event_payload(event_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    event = store.one("SELECT * FROM events WHERE id=?", (event_id,))
    if not event:
        raise HTTPException(status_code=404, detail="unknown event")
    return event, store.loads(event["payload"])


@router.post("/api/voice/tools/get_case", dependencies=[Depends(require_token)])
async def voice_get_case(request: Request):
    body = await request.json()
    event, payload = _event_payload(str(body.get("event_id", "")))
    exposure = int(event.get("exposure_p") or 0)
    return {
        "event_id": event["id"],
        "title": event["title"],
        "facts": event["body"],
        "question": (payload.get("data") or {}).get("spoken_question") or payload.get("proposed_action") or "",
        "amount": voice.amount_words(exposure) if exposure else "",
        "amount_digits": voice.amount_digits(exposure) if exposure else "",
        "evidence": [f"{e.get('file')} ({e.get('locator')})" for e in payload.get("evidence") or []],
        "certificate_ids": payload.get("certificate_ids") or [],
        "status": event["status"],
        "rule": "Only state figures listed here. If the person gives a different amount, record it as confirmed_amount_gbp and say Fiona will check it.",
    }


@router.post("/api/voice/tools/record_decision", dependencies=[Depends(require_token)])
async def voice_record_decision(request: Request):
    body = await request.json()
    event_id = str(body.get("event_id", ""))
    _event_payload(event_id)
    decision = str(body.get("decision", "")).strip().lower()
    if decision not in ("approve", "decline", "callback"):
        raise HTTPException(status_code=422, detail="decision must be approve, decline or callback")
    collected = {
        "decision": decision,
        "confirmed_amount_p": _to_pence(body.get("confirmed_amount_gbp")),
        "note": str(body.get("note", "")),
    }
    await dispatch.handle_call_result(event_id, "(recorded during the call by the voice agent)", collected)
    return {"ok": True, "recorded": collected}


# ----------------------------------------------------------------------------- Twilio voice fallback


def _call_brief(event_id: str) -> CallBrief:
    """What a call says. An event id gives the real case; no id gives the test script."""
    if not event_id:
        return CallBrief(
            to_number="",
            person_name="Lewis",
            reason="this is a test of the agent's outbound calling",
            details="You should hear a short greeting, then this message.",
            question="If you can hear this, say yes and the line is working.",
        )
    event = store.one("SELECT * FROM events WHERE id=?", (event_id,))
    if not event:
        return CallBrief(
            to_number="",
            person_name="Lewis",
            reason="a case I can no longer find",
            details="I could not load the details of the case I am calling about.",
            question="Say no and I will send the details by message instead.",
        )
    payload = store.loads(event["payload"]) or {}
    data = payload.get("data") or {}
    user = store.one("SELECT * FROM users WHERE id=?", (event.get("user_id") or "",)) or {}
    who = user.get("name") or "the client"
    return CallBrief(
        to_number=config.settings.twilio_voice_operator,
        person_name="Lewis",
        reason=f"something urgent for {who}: {event.get('title') or ''}",
        details=voice.clip_sentences(data.get("spoken_details") or event.get("body") or "", 2000),
        question=data.get("spoken_question") or payload.get("proposed_action") or "Can I go ahead?",
        amount_p=int(event.get("exposure_p") or 0),
        event_id=event_id,
    )


@router.api_route("/webhooks/twilio/voice/twiml", methods=["GET", "POST"])
async def twilio_voice_twiml(event_id: str = Query(default="")):
    """The Url= Twilio fetches when a call connects: greeting mp3, the case, then yes/no."""
    brief = _call_brief(event_id)
    store.audit("voice", "twiml_served", {"event": event_id, "audio": voice.greeting_audio_url()})
    return Response(content=voice.twiml(brief), media_type="application/xml")


@router.post("/webhooks/twilio/voice-gather")
async def twilio_voice_gather(request: Request, event_id: str = Query(default="")):
    params = await _form_dict(request)
    _check_twilio(request, params)
    speech = params.get("SpeechResult", "")
    decision = voice.decision_from_speech(speech)
    if event_id:
        await _run(request, dispatch.handle_call_result(event_id, f"user: {speech}", {"decision": decision, "note": speech}))
    reply = {
        "approve": "Thank you. I'll go ahead and send you the details by message.",
        "decline": "No problem. I'll leave it for Fiona to review and message you the details.",
        "callback": "Thanks. I'll send you the details by message so you can look when you're ready.",
    }[decision]
    twiml = f'<?xml version="1.0" encoding="UTF-8"?><Response><Say voice="Polly.Amy-Neural" language="en-GB">{reply}</Say></Response>'
    return Response(content=twiml, media_type="application/xml")


@router.post("/webhooks/twilio/voice-status")
async def twilio_voice_status(request: Request):
    params = await _form_dict(request)
    _check_twilio(request, params)
    store.audit("twilio", "call_status", {k: params.get(k) for k in ("CallSid", "CallStatus", "To", "Duration")})
    return Response(content=EMPTY_TWIML, media_type="application/xml")


# ----------------------------------------------------------------------------- outbox


@router.get("/api/inbox", dependencies=[Depends(require_token)])
def list_inbox(limit: int = Query(default=50, ge=1, le=500), channel: str = Query(default="")):
    sql, params = "SELECT * FROM inbox", []
    if channel:
        sql += " WHERE channel=?"
        params.append(channel)
    sql += " ORDER BY created DESC LIMIT ?"
    params.append(limit)
    out = store.rows(sql, tuple(params))
    for r in out:
        r["payload"] = store.loads(r.get("payload"))
    return JSONResponse(out)


@router.get("/api/outbox", dependencies=[Depends(require_token)])
def list_outbox(limit: int = Query(default=50, ge=1, le=500), channel: str = Query(default="")):
    sql, params = "SELECT * FROM outbox", []
    if channel:
        sql += " WHERE channel=?"
        params.append(channel)
    sql += " ORDER BY created DESC LIMIT ?"
    params.append(limit)
    out = store.rows(sql, tuple(params))
    for r in out:
        r["payload"] = store.loads(r.get("payload"))
    return JSONResponse(out)
