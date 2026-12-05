"""Cognition Devin as the main agent.

API versions (https://docs.devin.ai/api-reference/overview):
  * v3 (current): service-user key `cog_...` + organisation id.
      POST {base}/organizations/{org_id}/sessions            {"prompt", "title", "tags", "structured_output_schema", ...}
      GET  {base}/organizations/{org_id}/sessions/{id}         -> {"session_id", "url", "status", "status_detail", "structured_output", ...}
      POST {base}/organizations/{org_id}/sessions/{id}/messages {"message"}
      GET  {base}/organizations/{org_id}/sessions/{id}/messages -> {"items": [{"source": "devin"|"user", "message", ...}]}
    Used when DEVIN_ORG_ID is set. Base defaults to https://api.devin.ai/v3.
  * v1 (legacy): POST {base}/sessions, GET {base}/sessions/{id} (status_enum, structured_output, messages),
      POST {base}/sessions/{id}/message. Used when DEVIN_ORG_ID is not set (base DEVIN_API_BASE, default .../v1).
All calls send `Authorization: Bearer <DEVIN_API_KEY>`.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Any

from alfie import config
from alfie.channels.base import http_client
from alfie.core import store
from alfie.core.models import Link

log = logging.getLogger("alfie.devin")

SCHEMA = """
CREATE TABLE IF NOT EXISTS devin_sessions (
  task_id TEXT PRIMARY KEY, session_id TEXT, url TEXT, status TEXT,
  created REAL, updated REAL, last_payload TEXT
);
"""
store.register_schema(SCHEMA)

RESULT_SCHEMA = {
    "type": "object",
    "properties": {
        "text": {"type": "string", "description": "Plain-English answer for the user, at most 1200 characters."},
        "links": {
            "type": "array",
            "items": {"type": "object", "properties": {"title": {"type": "string"}, "url": {"type": "string"}}},
        },
        "certificate_ids": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["text"],
}

V3_TERMINAL_STATUS = {"exit", "error", "suspended"}
V3_TERMINAL_DETAIL = {"finished", "waiting_for_user", "waiting_for_approval", "error", "inactivity", "usage_limit_exceeded",
                      "out_of_credits", "out_of_quota", "no_quota_allocation", "payment_declined",
                      "org_usage_limit_exceeded", "user_usage_limit_exceeded", "total_session_limit_exceeded",
                      "contract_expired", "user_request"}
V1_TERMINAL = {"finished", "blocked", "expired", "suspend_requested", "suspend_requested_frontend"}

_pollers: dict[str, asyncio.Task] = {}


def _ensure_schema() -> None:
    with store.db() as conn:
        conn.executescript(SCHEMA)


def org_id() -> str:
    return os.environ.get("DEVIN_ORG_ID", "").strip()


class DevinClient:
    def __init__(self, api_key: str | None = None, base_url: str | None = None, org: str | None = None):
        self.api_key = api_key if api_key is not None else config.settings.devin_api_key
        self.org = org if org is not None else org_id()
        base = (base_url or config.settings.devin_api_base or "").rstrip("/")
        if self.org:
            self.version = "v3"
            self.base = base if base.endswith("/v3") else "https://api.devin.ai/v3"
        else:
            self.version = "v1"
            self.base = base or "https://api.devin.ai/v1"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _sessions(self) -> str:
        return f"{self.base}/organizations/{self.org}/sessions" if self.version == "v3" else f"{self.base}/sessions"

    async def _request(self, method: str, url: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        async with http_client(30) as client:
            r = await client.request(method, url, json=body, headers=self._headers())
        data = r.json() if r.content else {}
        if r.status_code >= 300:
            raise RuntimeError(f"devin {method} {url.split('/v')[-1]} -> {r.status_code}: {data.get('detail') or r.text[:300]}")
        return data

    async def create_session(
        self, prompt: str, title: str | None = None, tags: list[str] | None = None, idempotent: bool = False
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"prompt": prompt}
        if title:
            body["title"] = title
        if tags:
            body["tags"] = tags
        if self.version == "v3":
            body["structured_output_schema"] = RESULT_SCHEMA
        elif idempotent:
            body["idempotent"] = True
        data = await self._request("POST", self._sessions(), body)
        return {"session_id": data.get("session_id", ""), "url": data.get("url", ""), "raw": data}

    async def get_session(self, session_id: str) -> dict[str, Any]:
        return await self._request("GET", f"{self._sessions()}/{session_id}")

    async def send_message(self, session_id: str, text: str) -> dict[str, Any]:
        suffix = "messages" if self.version == "v3" else "message"
        return await self._request("POST", f"{self._sessions()}/{session_id}/{suffix}", {"message": text})

    async def list_messages(self, session_id: str) -> list[dict[str, Any]]:
        if self.version == "v3":
            data = await self._request("GET", f"{self._sessions()}/{session_id}/messages")
            return list(data.get("items") or [])
        return list((await self.get_session(session_id)).get("messages") or [])

    def is_terminal(self, session: dict[str, Any]) -> bool:
        if self.version == "v3":
            return session.get("status") in V3_TERMINAL_STATUS or session.get("status_detail") in V3_TERMINAL_DETAIL
        return (session.get("status_enum") or session.get("status")) in V1_TERMINAL

    def status_of(self, session: dict[str, Any]) -> str:
        if self.version == "v3":
            return f"{session.get('status', '')}/{session.get('status_detail') or ''}".rstrip("/")
        return str(session.get("status_enum") or session.get("status") or "")


def summarise(session: dict[str, Any], messages: list[dict[str, Any]]) -> tuple[str, list[Link]]:
    """Result text + links from structured_output, else the last thing Devin said."""
    links: list[Link] = []
    so = session.get("structured_output")
    if isinstance(so, str):
        try:
            so = json.loads(so)
        except json.JSONDecodeError:
            so = {"text": so}
    if isinstance(so, dict) and (so.get("text") or so.get("summary")):
        for l in so.get("links") or []:
            if isinstance(l, dict) and l.get("url"):
                links.append(Link(str(l.get("title") or "Link"), str(l["url"])))
        return str(so.get("text") or so.get("summary"))[:3500], links
    for m in reversed(messages):
        source = m.get("source") or m.get("origin") or m.get("type") or ""
        if source in ("devin", "devin_message") and m.get("message"):
            return str(m["message"])[:3500], links
    return "Devin finished the task but did not leave a written answer. Open the session for details.", links


def _save(task_id: str, **fields: Any) -> None:
    _ensure_schema()
    existing = store.one("SELECT task_id FROM devin_sessions WHERE task_id=?", (task_id,))
    with store.db() as conn:
        if existing:
            sets = ", ".join(f"{k}=?" for k in fields) + ", updated=?"
            conn.execute(f"UPDATE devin_sessions SET {sets} WHERE task_id=?", (*fields.values(), store.now(), task_id))
        else:
            cols = ["task_id", "created", "updated", *fields]
            conn.execute(
                f"INSERT INTO devin_sessions ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                (task_id, store.now(), store.now(), *fields.values()),
            )


def _task_done(task_id: str) -> bool:
    task = store.one("SELECT status FROM tasks WHERE id=?", (task_id,))
    return bool(task and task["status"] in ("done", "failed", "declined"))


async def poll(task_id: str, session_id: str, url: str, client: DevinClient | None = None,
               interval_s: float | None = None, max_s: float = 30 * 60) -> str:
    """Poll until the session is terminal, then deliver the result unless Devin already posted it."""
    from alfie.core import dispatch

    client = client or DevinClient()
    interval = interval_s if interval_s is not None else float(os.environ.get("DEVIN_POLL_SECONDS", "15"))
    waited = 0.0
    session: dict[str, Any] = {}
    while waited <= max_s:
        try:
            session = await client.get_session(session_id)
            _save(task_id, status=client.status_of(session), last_payload=store.dumps(session)[:20000])
            if client.is_terminal(session):
                break
        except Exception as e:
            log.warning("devin poll %s failed: %s", session_id, e)
        await asyncio.sleep(interval)
        waited += interval
    else:
        _save(task_id, status="timeout")
        if not _task_done(task_id):
            await dispatch.handle_task_result(
                task_id, "This is taking longer than expected. I'll keep it open and message you when it's done.",
                links=[],
            )
        return "timeout"

    if _task_done(task_id):  # Devin already POSTed /api/agent/tasks/{id}/result
        return "already_delivered"
    try:
        messages = await client.list_messages(session_id)
    except Exception:
        messages = list(session.get("messages") or [])
    text, links = summarise(session, messages)
    await dispatch.handle_task_result(task_id, text, links=links)  # the session link stays in the audit log, not in the chat
    return "delivered"


PROGRESS_LINES = ("Still on it - reading your records…", "Checking the figures with Lean…", "Putting the answer together…",
                  "Nearly there - double-checking the evidence…")


async def progress_pings(task_id: str, describe=None) -> None:
    """While a task runs, tell the person what is happening every DEVIN_PROGRESS_SECONDS (default 20),
    at most six times. `describe()` may return a live status line; otherwise a stock line is used."""
    from alfie.channels import base as channels
    from alfie.core import dispatch

    every = float(os.environ.get("DEVIN_PROGRESS_SECONDS", "20"))
    if every <= 0:
        return
    for i in range(6):
        await asyncio.sleep(every)
        if _task_done(task_id):
            return
        task = store.one("SELECT user_id FROM tasks WHERE id=?", (task_id,))
        user = dispatch.get_user(task["user_id"]) if task else None
        if not user:
            return
        line = ""
        try:
            line = (await describe()) if describe else ""
        except Exception:
            line = ""
        ch, addr = dispatch.address_for(user)
        await channels.send(ch, addr, "… " + (line or PROGRESS_LINES[min(i, len(PROGRESS_LINES) - 1)]))


def _start_pings(task_id: str, describe=None) -> None:
    t = asyncio.create_task(progress_pings(task_id, describe))
    _pollers[f"ping:{task_id}"] = t
    t.add_done_callback(lambda _t: _pollers.pop(f"ping:{task_id}", None))


def cli_path() -> str:
    """The Devin CLI (`curl -fsSL https://cli.devin.ai/install.sh | bash`), if installed and not disabled."""
    import shutil

    if os.environ.get("DEVIN_BACKEND", "").lower() in ("api", "off"):
        return ""
    return shutil.which("devin") or (os.path.expanduser("~/.local/bin/devin") if os.path.exists(os.path.expanduser("~/.local/bin/devin")) else "")


async def run_cli(task_id: str, prompt: str) -> str:
    """Run one headless Devin session with the CLI login (`devin -p`), in its own empty working
    folder. Devin reaches our tool API on localhost, so no public URL is needed. If it finishes
    without POSTing /api/agent/tasks/{id}/result, its final reply is delivered instead."""
    from alfie.core import dispatch

    local_base = os.environ.get("DEVIN_LOCAL_BASE", f"http://127.0.0.1:{os.environ.get('PORT', '8000')}").rstrip("/")
    prompt = prompt.replace(config.settings.public_base_url, local_base)
    work = config.settings.data_dir / "devin_work" / task_id
    work.mkdir(parents=True, exist_ok=True)
    (work / "PROMPT.md").write_text(prompt)
    mode = os.environ.get("DEVIN_CLI_PERMISSION_MODE", "smart")
    timeout = float(os.environ.get("DEVIN_CLI_TIMEOUT", "900"))
    args = [cli_path(), "-p", "--prompt-file", str(work / "PROMPT.md"), "--permission-mode", mode,
            "--respect-workspace-trust", "false", "--export", str(work / "conversation.md")]
    _save(task_id, session_id=f"cli-{task_id}", url="", status="running", last_payload="")
    store.audit("devin", "cli_session_started", {"task": task_id, "mode": mode})
    try:
        proc = await asyncio.create_subprocess_exec(*args, cwd=str(work), stdin=asyncio.subprocess.DEVNULL,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        text = out.decode(errors="replace").strip()
        status = "finished" if proc.returncode == 0 else f"exit_{proc.returncode}"
    except asyncio.TimeoutError:
        proc.kill()
        text, status = "", "timeout"
    except Exception as e:  # CLI missing or not logged in
        text, status = str(e), "error"
    _save(task_id, status=status, last_payload=text[-20000:])
    store.audit("devin", "cli_session_ended", {"task": task_id, "status": status})
    if not _task_done(task_id):
        reply = text[-3500:] if status == "finished" and text else (
            "Devin couldn't finish this one (" + status + "). It stays open in your queue.")
        await dispatch.handle_task_result(task_id, reply)
    return status


async def start_task(task_id: str, user: dict, prompt: str, title: str = "") -> dict:
    """Start a Devin session for this task: the REST API when DEVIN_API_KEY is set, otherwise the
    logged-in Devin CLI if installed. With neither, returns {"dry_run": True}."""
    backend = os.environ.get("DEVIN_BACKEND", "").lower()
    local_only = any(h in config.settings.public_base_url for h in ("localhost", "127.0.0.1", "0.0.0.0"))
    # Cloud sessions must reach our tool API: with no public URL yet, use the local CLI login instead.
    use_cli = backend == "cli" or (backend != "api" and (not config.settings.devin_api_key or local_only))
    if use_cli or not config.settings.devin_api_key:
        if use_cli and cli_path() and (os.environ.get("DRY_RUN") != "1" or backend == "cli"):
            t = asyncio.create_task(run_cli(task_id, prompt))
            _pollers[task_id] = t
            t.add_done_callback(lambda _t: _pollers.pop(task_id, None))
            _start_pings(task_id)
            return {"session_id": f"cli-{task_id}", "url": "", "version": "cli"}
        return {"dry_run": True}
    client = DevinClient()
    try:
        created = await client.create_session(
            prompt, title=title or f"Alfie task {task_id}", tags=["alfie", f"task:{task_id}", f"user:{user.get('id', '')}"]
        )
    except Exception as e:
        log.warning("devin create_session failed: %s", e)
        _save(task_id, status="create_failed", last_payload=str(e)[:2000])
        return {"error": str(e)}
    session_id, url = created["session_id"], created["url"]
    _save(task_id, session_id=session_id, url=url, status="created", last_payload=store.dumps(created["raw"])[:20000])
    with store.db() as conn:
        conn.execute("UPDATE tasks SET status='running', updated=? WHERE id=? AND status='pending'", (store.now(), task_id))
    store.audit("devin", "session_started", {"task": task_id, "session": session_id, "url": url})
    t = asyncio.create_task(poll(task_id, session_id, url, client))
    _pollers[task_id] = t
    t.add_done_callback(lambda _t: _pollers.pop(task_id, None))

    async def describe() -> str:  # the last thing Devin said it was doing, trimmed to one line
        msgs = await client.list_messages(session_id)
        for m in reversed(msgs or []):
            text = str(m.get("message") or "").strip()
            if text and (m.get("type") or m.get("source") or "") in ("devin_message", "devin"):
                return text.splitlines()[0][:140]
        return ""

    _start_pings(task_id, describe)
    return {"session_id": session_id, "url": url, "version": client.version}


def list_sessions() -> list[dict]:
    _ensure_schema()
    out = store.rows("SELECT * FROM devin_sessions ORDER BY created DESC")
    for r in out:
        r.pop("last_payload", None)
    return out
