"""Demo controls: one click triggers the urgent-call flow; another resets the account's demo.

Auth: a person's own chat key (`X-Alfie-Key` header or `?ukey=`), or the operator API token
with `?user_id=`. The flow is the real one, not a mock: a fresh copy of the engine's critical
case (the unprotected deposit) is published to the account's accountant persona, which places
the call (or a voice note when the phone can't be called), and a yes sends the client the
message with a newly created document.
"""
from __future__ import annotations

import asyncio
import copy
import hmac
import time
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query

from alfie import config
from alfie.agent import onboarding, orchestrator
from alfie.core import dispatch, store
from alfie.core.models import Event, Severity

router = APIRouter()

CALL_SCRIPT = ("Hi {first}, it's Alfie. Helen is holding a two thousand four hundred and eighty pound tenant deposit, "
               "and it isn't protected. Shall I send her the steps now?")


def _person(x_alfie_key: str, ukey: str, authorization: str, token: str, user_id: str) -> dict[str, Any]:
    user = onboarding.user_for_key(x_alfie_key or ukey)
    if user:
        return user
    supplied = token or (authorization[7:] if authorization.lower().startswith("bearer ") else "")
    if supplied and hmac.compare_digest(supplied, config.settings.api_token) and user_id:
        user = dispatch.get_user(user_id)
        if user:
            return user
    raise HTTPException(401, "missing or wrong key")


@router.get("/api/public/info")
def public_info() -> dict[str, Any]:
    import os

    return {"product": "Alfie", "chat_number": onboarding.chat_number(), "email_from": os.environ.get("EMAIL_FROM", ""),
            "repo": "https://github.com/B-Divyesh/ALFRD"}


def _critical_case() -> Event | None:
    events = orchestrator.cached("issues", onboarding.DEMO_CLIENT)
    return next((e for e in events if e.severity == Severity.CRITICAL), None)


@router.post("/api/me/demo/call")
async def demo_call(x_alfie_key: str = Header(default=""), ukey: str = Query(default=""), authorization: str = Header(default=""),
                    token: str = Query(default=""), user_id: str = Query(default=""), dry: int = Query(default=0)) -> dict[str, Any]:
    person = _person(x_alfie_key, ukey, authorization, token, user_id)
    reviewer = onboarding.ensure_reviewer(person) if person["role"] != "accountant" else person
    base = await asyncio.to_thread(_critical_case)
    if not base:
        raise HTTPException(409, "no critical case in the demo books")
    ev = copy.deepcopy(base)
    ev.id = ""
    import os

    demo_line = os.environ.get("DEMO_CALL_NUMBER", "").strip()  # the one phone the trial line may ring
    ev.data = {**ev.data, "dedupe_key": f"demo-call-{time.time_ns()}", "call_to": "" if dry else demo_line, "no_call": bool(dry),
               "call_script": CALL_SCRIPT.format(first=(reviewer.get("name") or "there").split()[0])}
    routed = await dispatch.publish(ev, [reviewer["id"]])
    r = routed[0] if routed else {}
    call = r.get("call") or {}
    phone = "" if dry else (demo_line or reviewer.get("phone", ""))
    if call.get("ok") and not call.get("dry_run"):
        note = f"Calling {phone} now - press 1 or say yes to approve."
    elif phone:
        note = f"Couldn't place a live call to {phone} (the phone line only reaches verified numbers), so the alert was sent as a message with a voice note."
    elif dry:
        note = "Test mode: no call placed. The alert was sent as a message with a voice note."
    else:
        note = "No phone number on this account, so the alert was sent as a message with a voice note."
    try:  # say in the chat what is happening and what to do next
        from alfie.channels import base as channels

        client = store.one("SELECT id FROM users WHERE org_id=? AND role='client' ORDER BY created LIMIT 1", (person["org_id"],)) or person
        steps = ("What happens next: answer the call, say yes or press 1, and I'll send the client the message with a new document. "
                 "You'll see it here, and on the phone that answered.") if (call.get("ok") and not call.get("dry_run")) else \
                "What happens next: play the voice note, then tap Approve on the card. I'll send the client the message with a new document."
        await channels.send("web", client["id"], f"{note}\n{steps}")
    except Exception:
        pass
    return {"ok": True, "route": r.get("route"), "event": r.get("event"), "task": r.get("task"), "to": phone,
            "called": bool(call.get("ok") and not call.get("dry_run")), "note": note}


@router.post("/api/me/demo/reset")
async def demo_reset(x_alfie_key: str = Header(default=""), ukey: str = Query(default=""), authorization: str = Header(default=""),
                     token: str = Query(default=""), user_id: str = Query(default="")) -> dict[str, Any]:
    person = _person(x_alfie_key, ukey, authorization, token, user_id)
    ids = [u["id"] for u in store.rows("SELECT id FROM users WHERE org_id=?", (person["org_id"],))]
    q = ",".join("?" * len(ids))
    with store.db() as conn:
        conn.execute(f"DELETE FROM tasks WHERE user_id IN ({q})", ids)
        conn.execute(f"DELETE FROM events WHERE user_id IN ({q})", ids)
        conn.execute(f"DELETE FROM outbox WHERE channel='web' AND to_addr IN ({q})", ids)
        conn.execute(f"DELETE FROM inbox WHERE channel='web' AND sender IN ({q})", ids)
        for table in ("demo_state", "info_requests"):
            try:
                conn.execute(f"DELETE FROM {table} WHERE user_id IN ({q})", ids)
            except Exception:
                pass
    client = next((u for u in (dispatch.get_user(i) for i in ids) if u and u["role"] == "client"), person)
    ch, addr = dispatch.address_for(client)
    await onboarding.welcome(client, ch, addr)
    if ch != "web":
        await onboarding.welcome(client, "web", client["id"])
    store.audit("demo", "reset", {"org": person["org_id"]})
    return {"ok": True, "note": "Demo reset. The welcome and demo steps have been sent again."}


def prewarm() -> None:
    """Make the demo instant: compute and cache the answers, proofs, explainer videos and call audio once.
    The videos render two at a time in the background while the engine results are computed here."""
    import logging
    from concurrent.futures import ThreadPoolExecutor

    log = logging.getLogger("alfie.prewarm")
    t0 = time.time()
    try:
        orchestrator.cached("close", onboarding.DEMO_CLIENT)  # also builds the Lean library once, before anything runs in parallel
    except Exception as e:
        log.warning("engine prewarm failed: %s", e)
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="alfie-video")  # two renders at a time (memory)
    videos = []
    try:
        from alfie.media import explainers

        videos = [pool.submit(explainers.build, item["kind"]) for item in explainers.available()]
    except Exception as e:
        log.warning("video prewarm skipped: %s", e)
    try:
        for route in ("advise", "issues", "chase"):
            orchestrator.cached(route, onboarding.DEMO_CLIENT)
        from alfie.agent import context

        context.digest_text(onboarding.DEMO_CLIENT)           # what the agent is given up front
        context.client_certificate_ids(onboarding.DEMO_CLIENT)  # includes the pipeline run
    except Exception as e:
        log.warning("engine prewarm failed: %s", e)
    try:
        from alfie.media import tts

        for text in (CALL_SCRIPT.format(first="Fiona"), "Press 1 or say yes to go ahead. Press 2 or say no to leave it."):
            tts.synthesize(text)
    except Exception as e:
        log.warning("call audio prewarm skipped: %s", e)
    for f in videos:
        try:
            f.result()
        except Exception as e:
            log.warning("video prewarm failed: %s", e)
    pool.shutdown(wait=False)
    try:  # the other clients' summaries, questions and deadlines, so switching client is instant too
        for other in sorted(orchestrator.SUPPORTED - {onboarding.DEMO_CLIENT}):
            for route in ("overview", "chase", "deadlines"):
                try:
                    orchestrator.cached(route, other)
                except Exception as e:
                    log.warning("prewarm %s/%s skipped: %s", other, route, e)
    except Exception as e:
        log.warning("client prewarm skipped: %s", e)
    log.info("prewarm done in %.1fs", time.time() - t0)
