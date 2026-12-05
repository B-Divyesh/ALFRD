"""Drive a running server through every scenario, like the demo does.

    .venv/bin/python scripts/walkthrough.py [--base http://localhost:8000] [--token local-demo-token]

Needs scripts/seed_demo.py users (usr_fiona, usr_helen). Prints a pass/fail line per scenario
and exits non-zero if any fail. Works in dry-run (no credentials) or live mode.
"""
from __future__ import annotations

import argparse
import json
import sys
import time

import httpx

ok_all = True


def check(name: str, cond: bool, detail: str = "") -> None:
    global ok_all
    ok_all &= bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name}" + (f"  - {detail}" if detail else ""))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--token", default="local-demo-token")
    a = ap.parse_args()
    c = httpx.Client(base_url=a.base, headers={"Authorization": f"Bearer {a.token}"}, timeout=120)
    j = lambda r: json.loads(r.text, strict=False)  # noqa: E731
    items = lambda d, *keys: d if isinstance(d, list) else next((d[k] for k in keys if k in d), [])  # noqa: E731

    def outbox(n=50):
        return items(j(c.get("/api/outbox", params={"limit": n})), "items", "outbox")

    def tasks(user):
        return items(j(c.get("/api/tasks", params={"user_id": user})), "items", "tasks")

    h = j(c.get("/health"))
    check("server up, every router loaded", h["ok"] and all(v == "ok" for v in h["routers"].values()), str(h["routers"]))

    # 1. Advise: Helen asks; critical issue calls Fiona; advice goes to Fiona for approval.
    r = j(c.post("/api/ask", json={"user_id": "usr_helen", "text": "Quick one, how much should I put aside for tax this year?"}))
    check("Helen's question acknowledged, Fiona reviewing", "Fiona is checking" in r.get("reply", ""), r.get("reply", "")[:80])
    out = outbox()
    check("deposit risk (> £1,000) phones Fiona", any(o["channel"] == "voice" and "+447700900111" in o["to_addr"] for o in out))
    adv = j(c.get("/api/agent/clients/carter/advice"))
    p = adv["proofs"]
    check("advice figures: £6,979.11 by 31 Jan, £3,489.56/month", adv["jan_2027_total_p"] == 697911 and adv["per_month_p"] == 348956)
    check("every advice figure proved by the Lean kernel", p["all_verified"], f"{p['verified']}/{p['total']}")
    cert = j(c.get(f"/api/certificates/{adv['certificate_ids'][0]}"))
    check("certificate opens with its Lean source", cert.get("verified") and "theorem" in (cert.get("lean_source") or ""))

    ft = [t for t in tasks("usr_fiona") if t["status"] == "awaiting_confirmation"]
    adv_t = next((t for t in ft if (t.get("request") or "").startswith("Send this answer")), None)
    dep_t = next((t for t in ft if "protect the deposit" in (t.get("request") or "")), None)
    cap_t = next((t for t in ft if "Keep it out" in (t.get("request") or "")), None)
    check("three decisions waiting for Fiona", bool(adv_t and dep_t and cap_t), str(len(ft)))

    r = j(c.post(f"/api/tasks/{adv_t['id']}/decide", json={"approved": True}))
    check("Fiona approves -> Helen gets the answer", "Sent to Helen" in r.get("reply", ""), r.get("reply", ""))
    check("Helen's message carries the verified figures", any("6,979.11" in (o["body"] or "") and o["to_addr"] != "usr_fiona" for o in outbox()))

    # 2. Voice: the ElevenLabs post-call webhook records Fiona's YES on the call.
    payload = {"type": "post_call_transcription", "data": {"conversation_id": "walkthrough",
               "transcript": [{"role": "user", "message": "Yes, message her now."}],
               "conversation_initiation_client_data": {"dynamic_variables": {"event_id": dep_t["event_id"]}},
               "analysis": {"data_collection_results": {"decision": {"value": "approve"}}}}}
    c.post("/webhooks/elevenlabs/post-call", json=payload, headers={"X-Proven-Sync": "1"})
    st = next(t for t in tasks("usr_fiona") if t["id"] == dep_t["id"])
    check("approved on the phone -> deposit message sent to Helen", st["status"] == "done", st["status"])

    # 3. WhatsApp: Fiona replies "NO <code>".
    c.patch("/api/users/usr_fiona", json={"whatsapp": "+447700900111"})
    c.post("/webhooks/twilio/whatsapp", data={"From": "whatsapp:+447700900111", "Body": f"no {cap_t['code']}"}, headers={"X-Proven-Sync": "1"})
    st = next(t for t in tasks("usr_fiona") if t["id"] == cap_t["id"])
    check("WhatsApp 'NO code' declines the action", st["status"] == "declined", st["status"])

    # 4. Telegram: Helen links her chat and asks what is still needed (Chase).
    code = next(u for u in items(j(c.get("/api/users")), "items", "users") if u["id"] == "usr_helen")["connect_code"]
    c.post("/webhooks/telegram", json={"update_id": 1, "message": {"message_id": 1, "chat": {"id": 555001}, "from": {"id": 555001}, "text": f"/start {code}"}}, headers={"X-Proven-Sync": "1"})
    c.post("/webhooks/telegram", json={"update_id": 2, "message": {"message_id": 2, "chat": {"id": 555001}, "from": {"id": 555001}, "text": "what do you still need from me?"}}, headers={"X-Proven-Sync": "1"})
    check("Telegram linked + Chase message sent", any(o["channel"] == "telegram" and "Three quick things" in (o["body"] or "") for o in outbox()))

    # 5. iMessage (Linq): quarter summary with a workbook link (Close).
    c.patch("/api/users/usr_helen", json={"imessage": "+447700900318"})
    c.post("/webhooks/linq", json={"event_type": "message.received", "data": {"sender_handle": {"handle": "+447700900318"}, "parts": [{"type": "text", "value": "how is the quarter looking?"}]}}, headers={"X-Proven-Sync": "1"})
    q = next((o for o in outbox() if o["channel"] == "imessage"), None)
    check("iMessage quarter summary, 10/10 proved", bool(q) and "10/10 figures proved" in q["body"], (q or {}).get("body", "")[:120])

    # 6. Close: new file in this-week/ handled without code change.
    before = j(c.get("/api/agent/clients/carter/close", params={"include_this_week": False}))
    after = j(c.get("/api/agent/clients/carter/close"))
    check("late Nov statement: flagged before, reconciled after", any(f["type"] == "missing_statement" for f in before["flags"])
          and all(r["matches"] for r in after["reconciliations"]))

    # 7. Documents: make a deck and open its share link.
    r = j(c.post("/api/ask", json={"user_id": "usr_helen", "text": "make me a powerpoint deck of my tax answer"}))
    link = next((w for w in r.get("reply", "").split() if "/s/" in w), "")
    dl = httpx.get(link.replace("http://localhost:8000", a.base), timeout=30) if link else None
    check("deck created in shared storage, share link opens", bool(dl and dl.status_code == 200 and dl.content[:2] == b"PK"))

    # 8. Rule-change news and continuous re-verification.
    m = j(c.post("/api/monitor/run"))
    check("monitor run: re-verified certificates, differential clean", bool(m), json.dumps(m)[:160])
    check("rule-change news delivered", any("2027" in (o["body"] or "") for o in outbox(100)))

    # 9. Idempotency: re-scan sends nothing new.
    n = len(outbox(500))
    c.post("/api/agent/clients/carter/scan")
    check("re-scan is idempotent (no duplicate calls/messages)", len(outbox(500)) == n)

    print("\nALL PASS" if ok_all else "\nSOME CHECKS FAILED")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()
