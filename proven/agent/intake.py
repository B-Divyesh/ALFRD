"""Getting things *from* people with as little friction as is safe.

* Info requests: the agent (in a chat or mid-call) asks for one thing - a link, a
  username, an email - and the person just pastes it. The next plain message
  answers the oldest open request; it is kept in the org vault and echoed masked.
* Pasted credentials: KEY=value lines or recognisable keys from an ADMIN number
  are written to .env, applied live, and each service gets a read-only login check.
  Anyone else gets a polite refusal. Secrets are redacted before anything is logged.
* Uploads: a file sent on WhatsApp is filed in shared storage; a PDF is also dropped
  into the client's this-week folder and the strict pipeline re-runs on it.
"""
from __future__ import annotations

import asyncio
import hashlib
import mimetypes
import os
import re
from pathlib import Path
from typing import Any

from proven import config
from proven.core import store
import logging

log = logging.getLogger("proven.intake")

store.register_schema("""
CREATE TABLE IF NOT EXISTS info_requests (
  id TEXT PRIMARY KEY, created REAL NOT NULL, user_id TEXT, org_id TEXT, field TEXT, prompt TEXT,
  status TEXT NOT NULL DEFAULT 'open', answered_at REAL, event_id TEXT, secret_id TEXT
);
CREATE TABLE IF NOT EXISTS org_secrets (
  id TEXT PRIMARY KEY, org_id TEXT, name TEXT, value TEXT, created REAL NOT NULL, source TEXT
);
""")

_ready: set[str] = set()


def ensure_tables() -> None:
    """Tables registered at import may post-date init_db (tests, reloads): create them once per DB."""
    key = str(config.settings.db_path)
    if key not in _ready:
        from proven.agent import demo  # noqa: F401  (registers demo_state)

        store.init_db()
        _ready.add(key)


# name -> pattern for keys recognised without a NAME= prefix
KEY_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("TWILIO_ACCOUNT_SID", re.compile(r"\bAC[0-9a-f]{32}\b")),
    ("TWILIO_API_KEY_SID", re.compile(r"\bSK[0-9a-f]{32}\b")),
    ("ELEVENLABS_API_KEY", re.compile(r"\bsk_[0-9a-f]{40,}\b")),
    ("DEVIN_API_KEY", re.compile(r"\bcog_[0-9a-z]{30,}\b")),
    ("DEVIN_ORG_ID", re.compile(r"\borg-[0-9a-f]{32}\b")),
    ("TELEGRAM_BOT_TOKEN", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
]
LABELLED = re.compile(r"(?i)\b(auth[ _-]?token|api[ _-]?key[ _-]?secret|secret)\s*[:=]\s*([A-Za-z0-9_\-]{16,})")
ASSIGN = re.compile(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]{2,})\s*=\s*['\"]?([^'\"\s]+)['\"]?\s*$", re.M)
KNOWN_PREFIXES = ("TWILIO_", "ELEVENLABS_", "DEVIN_", "TELEGRAM_", "LINQ_")


def env_path() -> Path:
    return Path(os.environ.get("PROVEN_ENV_FILE") or (config.ROOT / ".env"))


def mask(value: str) -> str:
    v = value or ""
    if v.startswith(("http://", "https://")):
        host = re.sub(r"^https?://([^/]+).*$", r"\1", v)
        return f"{host}/…"
    return f"{v[:4]}…{v[-2:]}" if len(v) > 8 else "…"


def detect_credentials(text: str) -> list[tuple[str, str]]:
    found: dict[str, str] = {}
    for name, value in ASSIGN.findall(text or ""):
        if name.startswith(KNOWN_PREFIXES) or re.search(r"KEY|TOKEN|SECRET|SID|PASSWORD|PASS|API|_ID$|URL$", name):
            found[name] = value
    for label, value in LABELLED.findall(text or ""):
        l = label.lower().replace(" ", "_").replace("-", "_")
        name = "TWILIO_AUTH_TOKEN" if "auth" in l else "TWILIO_API_KEY_SECRET" if "api" in l else "SECRET"
        found.setdefault(name, value)
    for name, rx in KEY_PATTERNS:
        for value in rx.findall(text or ""):
            if value not in found.values():
                found.setdefault(name, value)
    return list(found.items())


def redact(text: str) -> str:
    out = text or ""
    for _, value in detect_credentials(out):
        if len(value) >= 8:
            out = out.replace(value, mask(value))
    return out


def is_admin(sender: str) -> bool:
    bare = (sender or "").replace("whatsapp:", "").strip()
    admins = [a.strip() for a in os.environ.get("ADMIN_NUMBERS", "").split(",") if a.strip()]
    return bool(bare) and bare in admins


def write_env(updates: dict[str, str]) -> Path:
    """Update .env in place (keep comments/order), append new keys, chmod 600, apply live."""
    path = env_path()
    lines = path.read_text().splitlines() if path.exists() else []
    done = set()
    for i, line in enumerate(lines):
        m = re.match(r"^\s*([A-Z][A-Z0-9_]*)\s*=", line)
        if m and m.group(1) in updates:
            lines[i] = f"{m.group(1)}={updates[m.group(1)]}"
            done.add(m.group(1))
    lines += [f"{k}={v}" for k, v in updates.items() if k not in done]
    path.write_text("\n".join(lines) + "\n")
    os.chmod(path, 0o600)
    os.environ.update(updates)
    config.reload_settings()
    return path


async def login_checks(names: list[str]) -> list[str]:
    """Read-only checks for the services whose keys just changed."""
    from proven.channels.base import http_client

    s = config.settings
    results = []
    services = {n.split("_")[0] for n in names}
    async with http_client(timeout=15) as client:
        if "TWILIO" in services and s.twilio_account_sid and s.twilio_auth_token:
            try:
                r = await client.get(f"https://api.twilio.com/2010-04-01/Accounts/{s.twilio_account_sid}.json",
                                     auth=(s.twilio_account_sid, s.twilio_auth_token))
                results.append(f"Twilio login {'OK' if r.status_code == 200 else f'failed ({r.status_code})'}")
            except Exception as e:
                results.append(f"Twilio check failed ({type(e).__name__})")
        if "ELEVENLABS" in services and s.elevenlabs_api_key:
            try:
                r = await client.get("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": s.elevenlabs_api_key})
                results.append(f"ElevenLabs login {'OK' if r.status_code == 200 else f'failed ({r.status_code})'}")
            except Exception as e:
                results.append(f"ElevenLabs check failed ({type(e).__name__})")
        if "DEVIN" in services and s.devin_api_key:
            try:
                r = await client.get("https://api.devin.ai/v3/self", headers={"Authorization": f"Bearer {s.devin_api_key}"})
                results.append(f"Devin login {'OK' if r.status_code == 200 else f'failed ({r.status_code})'}")
            except Exception as e:
                results.append(f"Devin check failed ({type(e).__name__})")
        if "TELEGRAM" in services and s.telegram_bot_token:
            try:
                r = await client.get(f"https://api.telegram.org/bot{s.telegram_bot_token}/getMe")
                results.append(f"Telegram login {'OK' if r.status_code == 200 else f'failed ({r.status_code})'}")
            except Exception as e:
                results.append(f"Telegram check failed ({type(e).__name__})")
    return results


def _vault_put(org_id: str, name: str, value: str, source: str) -> str:
    ensure_tables()
    sid = store.new_id("sec")
    with store.db() as conn:
        conn.execute("INSERT INTO org_secrets (id, org_id, name, value, created, source) VALUES (?,?,?,?,?,?)",
                     (sid, org_id, name, value, store.now(), source))
    return sid


def vault_get(org_id: str, name: str) -> str | None:
    r = store.one("SELECT value FROM org_secrets WHERE org_id=? AND name=? ORDER BY created DESC LIMIT 1", (org_id, name))
    return r["value"] if r else None


async def handle_credentials(user: dict[str, Any], sender: str, text: str) -> str | None:
    creds = detect_credentials(text)
    if not creds:
        return None
    if not is_admin(sender):
        store.audit(f"user:{user['id']}", "credentials_refused", {"names": [n for n, _ in creds]})
        return "I can only save keys from an admin number. Ask your admin to send them, or add them on the connect page."
    known = {n: v for n, v in creds if n.startswith(KNOWN_PREFIXES)}
    other = {n: v for n, v in creds if n not in known}
    lines = []
    if known:
        write_env(known)
        lines += [f"Saved {n} ({mask(v)})" for n, v in known.items()]
    for n, v in other.items():
        _vault_put(user["org_id"], n, v, "whatsapp")
        lines.append(f"Kept {n} ({mask(v)}) in your organisation's vault")
    store.audit(f"user:{user['id']}", "credentials_saved", {"names": list(known) + list(other)})
    checks = await login_checks(list(known)) if known else []
    return "\n".join(lines + ([" - ".join(checks)] if checks else []))


# ----------------------------------------------------------------------------- info requests


async def ask_for(user: dict[str, Any], field: str, prompt: str = "", event_id: str = "",
                  channel: str = "", to: str = "") -> str:
    """Ask for one piece of information. Replies on the channel the person is using (channel/to)
    when given, else on their preferred channel."""
    ensure_tables()
    from proven.channels import base as channels
    from proven.core import dispatch

    rid = store.new_id("ask")
    with store.db() as conn:
        conn.execute("INSERT INTO info_requests (id, created, user_id, org_id, field, prompt, event_id) VALUES (?,?,?,?,?,?,?)",
                     (rid, store.now(), user["id"], user["org_id"], field, prompt, event_id))
    text = prompt or f"Can you send me {field}? Just paste it here."
    ch, addr = (channel, to) if channel and to and channel != "web" else dispatch.address_for(user, "whatsapp" if user.get("whatsapp") else None)
    await channels.send(ch, addr, text)
    store.audit("agent", "info_requested", {"request": rid, "user": user["id"], "field": field})
    return rid


def open_request(user_ids: list[str]) -> dict[str, Any] | None:
    ensure_tables()
    if not user_ids:
        return None
    q = ",".join("?" * len(user_ids))
    return store.one(f"SELECT * FROM info_requests WHERE status='open' AND user_id IN ({q}) ORDER BY created LIMIT 1", tuple(user_ids))


def answer_request(req: dict[str, Any], value: str) -> str:
    ensure_tables()
    sid = _vault_put(req["org_id"], req["field"], value.strip(), "info_request")
    with store.db() as conn:
        conn.execute("UPDATE info_requests SET status='answered', answered_at=?, secret_id=? WHERE id=?", (store.now(), sid, req["id"]))
    store.audit("agent", "info_received", {"request": req["id"], "field": req["field"]})
    v = value.strip()
    tail = " I'll pull documents from there as soon as it's shared with us." if v.startswith(("http://", "https://")) else ""
    return f"Got it - saved your {req['field']} ({mask(v)}).{tail}"


# ----------------------------------------------------------------------------- uploads

EXT = {"audio/ogg": ".ogg", "audio/mpeg": ".mp3", "audio/amr": ".amr", "application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png", "text/csv": ".csv",
       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx"}


async def _download(url: str) -> bytes:
    from proven.channels.base import http_client

    s = config.settings
    auth = (s.twilio_account_sid, s.twilio_auth_token) if s.twilio_account_sid and "twilio" in url else None
    async with http_client(timeout=60) as client:
        r = await client.get(url, auth=auth, follow_redirects=True)
    r.raise_for_status()
    return r.content


def _recognise(pack: Path, path: Path) -> str:
    from proven.clients import carter
    from proven.engine.pdftext import fmt_p

    try:
        st = carter.parse_agent_statement(pack, path)
        if st:
            ok = st.lines_total_p == st.remitted_p
            return (f"That's Hollybush statement {st.number} ({st.period_start:%d %b} - {st.period_end:%d %b}), payout "
                    f"{fmt_p(st.remitted_p)} on {st.payout_date:%d %b}; its lines {'add up to' if ok else 'do NOT add up to'} the payout.")
        bk = carter.parse_bank_pdf(pack, path)
        if bk:
            return (f"That's a bank statement {bk.period_start:%d %b} - {bk.period_end:%d %b} with {len(bk.lines)} lines; "
                    + ("every line continues the running balance." if not bk.balance_breaks else f"{len(bk.balance_breaks)} balance break(s) to review."))
    except Exception:
        pass
    return "I've filed it. It isn't a layout I read automatically yet, so Fiona will look at it."


async def handle_upload(user: dict[str, Any], media: list[str], raw: dict[str, Any]) -> str:
    from proven.storage import files

    replies = []
    for i, url in enumerate(media):
        ctype = raw.get(f"MediaContentType{i}", "") or mimetypes.guess_type(url)[0] or ""
        try:
            data = Path(url).read_bytes() if not url.startswith(("http://", "https://")) and Path(url).is_file() else await _download(url)
        except Exception as e:
            replies.append(f"I couldn't download that file ({type(e).__name__}). Could you send it again?")
            continue
        sha = hashlib.sha256(data).hexdigest()
        name = f"{raw.get('MessageSid', 'upload')[:12]}_{i}{EXT.get(ctype.split(';')[0], Path(url).suffix or '.bin')}"
        row = files.save_file(user["org_id"], name, data, created_by=user["id"], client=user.get("client", ""), folder="uploads")
        link = files.share_url(row["id"])
        if ctype.startswith("audio/"):
            replies.append("Thanks for the voice note - I've saved it with your files. If it's an answer I'm waiting for, "
                           "a quick typed reply gets it to me fastest.")
            continue
        if not name.endswith(".pdf"):
            replies.append(f"Filed it in your shared folder: {link}")
            continue
        pack = config.settings.pack_dir
        target_dir = pack / "this-week" / (user.get("client") or "carter") / "uploads"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"{sha[:8]}_{name}"
        dup = any(hashlib.sha256(p.read_bytes()).hexdigest() == sha for p in pack.rglob("*.pdf") if p.stat().st_size == len(data))
        if not dup:
            target.write_bytes(data)
        recognised = _recognise(pack, target if not dup else next(p for p in pack.rglob("*.pdf")
                                                                   if p.stat().st_size == len(data) and hashlib.sha256(p.read_bytes()).hexdigest() == sha))
        from proven.agent import orchestrator

        orchestrator.clear_cache()
        pipe_line = ""
        if (user.get("client") or "carter") == "carter":
            try:
                from proven.engine import pipeline

                r = await asyncio.to_thread(pipeline.run, "carter")
                pipe_line = f"\nBooks re-checked: pipeline {'clean' if r['clean'] else 'NOT clean'}, {r['proved']}/{r['claims']} checks proved in Lean."
            except Exception as e:
                pipe_line = f"\n(Re-check failed: {type(e).__name__})"
        replies.append(("I already had this exact file, so nothing is double counted. " if dup else "Filed. ")
                       + recognised + pipe_line + f"\nYour copy: {link}")
    return "\n\n".join(replies) or "I didn't receive a file."


async def transcribe_media(user: dict[str, Any], media: list[str], raw: dict[str, Any]) -> str:
    """Download each voice note, keep a copy in the shared folder, return the transcript text."""
    import asyncio

    from proven.media import stt
    from proven.storage import files

    texts = []
    for i, url in enumerate(media):
        try:
            data = Path(url).read_bytes() if not str(url).startswith(("http://", "https://")) and Path(url).is_file() else await _download(url)
        except Exception as e:
            log.warning("voice note download failed: %s", e)
            continue
        ctype = raw.get(f"MediaContentType{i}", "") or mimetypes.guess_type(str(url))[0] or ""
        name = f"{str(raw.get('MessageSid', 'voice'))[:12]}_{i}{EXT.get(ctype.split(';')[0], Path(str(url).split('?')[0]).suffix or '.ogg')}"
        files.save_file(user["org_id"], name, data, created_by=user["id"], client=user.get("client", ""), folder="voice-notes")
        try:
            out = await asyncio.to_thread(stt.transcribe, data, name)
            texts.append(out["text"])
            store.audit(f"user:{user['id']}", "voice_note_transcribed", {"provider": out["provider"], "chars": len(out["text"])})
        except stt.STTUnavailable as e:
            log.warning("transcription failed: %s", e)
    return " ".join(t for t in texts if t).strip()
