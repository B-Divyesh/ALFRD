"""Background loop that keeps the deterministic layer honest.

Every MONITOR_INTERVAL_MIN minutes (default 60):
  1. rules_watch: GOV.UK sources + upcoming enacted changes -> news to subscribers
  2. lean_bridge.reverify_all: every stored certificate re-checked by the Lean kernel
  3. differential: a fresh random batch, Python mirror vs Lean, must agree exactly

MONITOR_DISABLED=1 turns it off (tests). It never raises into the app: errors
are recorded in the status.
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

from proven.core import store
from proven.monitor import rules_watch
from proven.verify import differential, lean_bridge

log = logging.getLogger("proven.monitor")

store.register_schema(
    """
CREATE TABLE IF NOT EXISTS monitor_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL, finished REAL, ok INTEGER, summary TEXT
);
"""
)

_status: dict[str, Any] = {"enabled": False, "started_at": None, "running": False, "runs": 0,
                           "last_run": None, "last_error": None, "interval_min": None}
_task: asyncio.Task | None = None
_run_lock = asyncio.Lock()


def _interval_min() -> float:
    try:
        return max(1.0, float(os.environ.get("MONITOR_INTERVAL_MIN", "60")))
    except ValueError:
        return 60.0


async def run_once(differential_n: int = 60, fetch=None) -> dict[str, Any]:
    """One full monitoring pass. Safe to call from a request handler."""
    async with _run_lock:
        _status["running"] = True
        started = time.time()
        summary: dict[str, Any] = {"started": started}
        ok = True
        try:
            try:
                summary["watch"] = await rules_watch.run_watch(fetch=fetch)
            except Exception as e:
                ok = False
                summary["watch"] = {"error": str(e)[:500]}
            try:
                summary["reverify"] = await asyncio.to_thread(lean_bridge.reverify_all)
                ok = ok and not summary["reverify"].get("failed")
            except Exception as e:
                ok = False
                summary["reverify"] = {"error": str(e)[:500]}
            try:
                d = await asyncio.to_thread(differential.run_differential, differential_n)
                summary["differential"] = {k: v for k, v in d.items() if k != "mismatches"} | {
                    "mismatches": d["mismatches"][:5], "mismatch_count": len(d["mismatches"])}
                ok = ok and not d["mismatches"] and d["lean_available"]
            except Exception as e:
                ok = False
                summary["differential"] = {"error": str(e)[:500]}
        finally:
            _status["running"] = False
        summary["finished"] = time.time()
        summary["ok"] = ok
        _status["runs"] += 1
        _status["last_run"] = summary
        _status["last_error"] = None if ok else "see last_run"
        with store.db() as conn:
            conn.execute("INSERT INTO monitor_runs (started, finished, ok, summary) VALUES (?,?,?,?)",
                         (started, summary["finished"], int(ok), store.dumps(summary)))
        return summary


async def _loop() -> None:
    await asyncio.sleep(5)
    while True:
        try:
            await run_once()
        except Exception as e:  # pragma: no cover - belt and braces
            _status["last_error"] = str(e)[:500]
            log.exception("monitor run failed")
        await asyncio.sleep(_interval_min() * 60)


def start() -> bool:
    """Start the background loop (call from inside the running event loop)."""
    global _task
    if os.environ.get("MONITOR_DISABLED", "").strip() in ("1", "true", "yes"):
        _status["enabled"] = False
        return False
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return False
    if _task and not _task.done():
        return True
    _status.update(enabled=True, started_at=time.time(), interval_min=_interval_min())
    _task = loop.create_task(_loop())
    return True


def status() -> dict[str, Any]:
    recent = store.rows("SELECT id, started, finished, ok FROM monitor_runs ORDER BY id DESC LIMIT 10")
    last = store.one("SELECT summary FROM monitor_runs ORDER BY id DESC LIMIT 1")
    return {
        **{k: v for k, v in _status.items() if k != "last_run"},
        "last_run": _status["last_run"] or (store.loads(last["summary"]) if last else None),
        "recent_runs": recent,
        "certificates": lean_bridge.stats(),
        "sources": rules_watch.review_status(),
        "needs_review": rules_watch.sources_needing_review(),
    }
