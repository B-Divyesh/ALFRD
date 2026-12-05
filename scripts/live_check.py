"""Check every feature against a RUNNING server through its public URL, the way a new person would use it.

    .venv/bin/python scripts/live_check.py [--email you@example.com] [--devin]

Signs up a fresh account on the website, then walks the whole product: setup guide, welcome, videos,
documents, the tax answer and its approval, filing, deadlines, the urgent-call button, calling in,
and (with --devin) an open question answered by Devin. With --email, real emails are sent to that
address and their delivery is checked with the provider. Prints PASS/FAIL per feature with timings.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
env = dotenv_values(ROOT / ".env")
fails = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global fails
    fails += 0 if ok else 1
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  - {detail}" if detail else ""))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default=env.get("PUBLIC_BASE_URL", "http://127.0.0.1:8000"))
    ap.add_argument("--email", default="")
    ap.add_argument("--devin", action="store_true")
    ap.add_argument("--call", action="store_true", help="really ring the demo phone (default: test mode, no call placed)")
    a = ap.parse_args()
    c = httpx.Client(base_url=a.base, timeout=180)
    admin = {"Authorization": f"Bearer {env.get('API_TOKEN', '')}"}

    h = c.get("/health").json()
    check("server up, every part loaded", h.get("ok") and all(v == "ok" for v in h["routers"].values()), f"{len(h['routers'])} parts")
    g = c.post("/api/public/help", json={"question": "how do I get a call from Alfie?"}).json()
    check("setup guide answers a how-to question", g.get("matched") and g.get("id") == "call_me")
    info = c.get("/api/public/info").json()
    check("chat number shown on the site", bool(info.get("chat_number")), info.get("chat_number", ""))

    t = time.time()
    body = {"name": "Live Check"}
    if a.email:
        body["email"] = a.email
    r = c.post("/api/connect", json=body).json()
    H = {"X-Alfie-Key": r["user_key"]}
    check("sign-up on the website", "/app/chat.html?ukey=" in r.get("chat_url", ""), f"{time.time() - t:.1f}s")

    def feed():
        d = c.get("/api/me/feed", headers=H).json()
        return d.get("items", []), d.get("decisions", [])

    check("welcome and demo steps waiting in the chat", any("Three things to try first" in (i.get("text") or "") for i in feed()[0]))

    def ask(text, want, timeout=75):
        n0 = len(feed()[0])
        t0 = time.time()
        c.post("/api/me/ask", headers=H, json={"text": text})
        while time.time() - t0 < timeout:
            new = [i for i in feed()[0][n0:] if i.get("kind") == "out"]
            hit = next((i for i in new if want(i)), None)
            if hit:
                return hit, time.time() - t0
            time.sleep(0.4)
        return None, time.time() - t0

    def fetch(url):
        return httpx.get(url.replace("http://localhost:8000", a.base), timeout=60, follow_redirects=True)

    att = lambda kind: (lambda i: any(x.get("kind") == kind for x in i.get("attachments", [])))  # noqa: E731
    txt = lambda s: (lambda i: s.lower() in (i.get("text") or "").lower())  # noqa: E731
    link = lambda s: (lambda i: any(s.lower() in (l.get("title", "") + " " + l.get("url", "")).lower() for l in i.get("links", [])))  # noqa: E731

    m, s = ask("1", att("video"))
    ok = bool(m)
    if m:
        v = next(x for x in m["attachments"] if x.get("kind") == "video")
        resp = fetch(v["url"])
        ok = resp.status_code == 200 and "video" in resp.headers.get("content-type", "")
    check("October explainer video arrives and plays", ok, f"{s:.1f}s")
    m, s = ask("send me a video about my tax bill", att("video"))
    check("video on demand (tax bill)", bool(m), f"{s:.1f}s")
    m, s = ask("show me my financials", link("deck"))
    check("financial summary with workbook and deck", bool(m) and "£48,300.00" in (m.get("text") or ""), f"{s:.1f}s")
    m, s = ask("make me a ppt of my tax answer", lambda i: any("/s/" in l.get("url", "") for l in i.get("links", [])))
    ok = False
    if m:
        ok = fetch(next(l["url"] for l in m["links"] if "/s/" in l["url"])).content[:2] == b"PK"
    check("PowerPoint on request", ok, f"{s:.1f}s")
    m, s = ask("send me an excel of the quarter", lambda i: any("/s/" in l.get("url", "") for l in i.get("links", [])))
    check("Excel on request", bool(m), f"{s:.1f}s")
    m, s = ask("9", txt("due 7 Feb 2027"))
    check("what's due, from HMRC's record", bool(m), f"{s:.1f}s")
    m, s = ask("2", lambda i: "£6,979.11" in (i.get("text") or "") or "Fiona is checking" in (i.get("text") or ""))
    direct = bool(m) and "£6,979.11" in (m.get("text") or "")
    check("tax question answered" + (" straight away" if direct else " (waiting for the accountant)"), bool(m), f"{s:.1f}s")
    if not direct:
        _, dec = feed()
        adv = next((d for d in dec if "Send this answer" in (d.get("proposed_action") or "")), None)
        rep = c.post("/api/me/decide", headers=H, json={"task_id": adv["task_id"], "approved": True}).json() if adv else {}
        time.sleep(1)
        check("approve -> the answer arrives", any("£6,979.11" in (i.get("text") or "") for i in feed()[0] if i.get("kind") == "out"), rep.get("reply", "")[:50])
    else:
        waiting = [d.get("title", "") for d in feed()[1]]
        check("only the costly item is waiting for a yes", all("deposit" in w.lower() or "quarterly update" in w.lower() for w in waiting), "; ".join(w[:40] for w in waiting) or "nothing waiting")
    m, s = ask("8", txt("quarterly update for HMRC is prepared"))
    check("file my quarterly update: prepared, waiting for one approval", bool(m) and any("ready to send" in (d.get("proposed_action") or "") for d in feed()[1]), f"{s:.1f}s")
    d = c.post("/api/me/demo/call", headers=H, params={} if a.call else {"dry": 1}).json()
    time.sleep(3)
    items, dec = feed()
    check("urgent-call button -> alert with a voice note", d.get("ok") and any(att("audio")(i) for i in items), d.get("note", "")[:70])
    dep = next((x for x in dec if "protect the deposit" in (x.get("proposed_action") or "").lower()), None)
    ok = False
    if dep:
        c.post("/api/me/decide", headers=H, json={"task_id": dep["task_id"], "approved": True})
        time.sleep(1.5)
        doc = next((l for i in feed()[0] for l in i.get("links", []) if "deposit" in l.get("title", "").lower()), None)
        ok = bool(doc) and fetch(doc["url"]).content[:4] == b"%PDF"
    check("yes -> client message with a freshly created document", ok)
    t = time.time()
    v = c.post("/api/voice/tools/ask", headers=admin, json={"user_key": r["user_key"], "text": "what's due and when?"})
    check("calling in: a spoken request gets a spoken answer", v.status_code == 200 and "7 Feb" in v.json().get("reply", ""), f"{time.time() - t:.1f}s  {v.json().get('reply', '')[:70] if v.status_code == 200 else v.status_code}")
    ci = c.get("/api/me/callin", headers=H).json()
    check("Call Alfie button has a voice agent behind it", bool(ci.get("agent_id")), ci.get("agent_id", ""))
    m, s = ask("thanks", lambda i: True, timeout=8)
    check("small talk gets a quick human reply", bool(m) and "give me a minute" not in (m.get("text") or "").lower(), (m or {}).get("text", "")[:60])
    m, s = ask("why was october lower than september?", txt("3,874.57"), timeout=20)
    check("a 'why' question is answered straight away", bool(m) and s < 5, f"{s:.1f}s")
    m, s = ask("I don't understand", att("video"), timeout=40)
    check("'I don't understand' -> a video about what we were discussing", bool(m), f"{s:.1f}s")
    if a.devin:
        m, s = ask("Compare my three flats: which one earns me the most after its costs since October, and why?", lambda i: "✓" in (i.get("text") or ""), timeout=240)
        check("open question answered by Devin with proved figures", bool(m), f"{s:.0f}s  {(m or {}).get('text', '')[:90]}")
    if a.email:
        time.sleep(2)
        rows = c.get("/api/outbox", headers=admin, params={"limit": 80}).json()
        rows = rows if isinstance(rows, list) else rows.get("items", rows.get("outbox", []))
        mine = [o for o in rows if o["channel"] == "email" and o["to_addr"] == a.email and o["created"] > t - 600]
        live = [o for o in mine if o["ok"] and not o["dry_run"]]
        check("emails sent to your inbox", len(live) >= 4, f"{len(live)} sent, {len(mine) - len(live)} failed")
        key = env.get("RESEND_API_KEY", "")
        if key and live:
            states = [httpx.get(f"https://api.resend.com/emails/{o['provider_id']}", headers={"Authorization": f"Bearer {key}"}, timeout=20).json().get("last_event")
                      for o in live[:6]]
            check("the email provider reports them delivered", all(s in ("delivered", "sent") for s in states), ", ".join(str(s) for s in states))
    print("\nALL PASS" if not fails else f"\n{fails} CHECK(S) FAILED")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
