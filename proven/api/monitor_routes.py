"""Rule-change monitor and continuous verification status."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from proven.api.auth import require_token
from proven.monitor import rules_watch, scheduler

router = APIRouter(dependencies=[Depends(require_token)], tags=["monitor"])


@router.get("/api/monitor/status")
def monitor_status() -> dict[str, Any]:
    return scheduler.status()


@router.post("/api/monitor/run")
async def monitor_run(payload: dict = Body(default={})) -> dict[str, Any]:
    n = int(payload.get("differential_n", 60))
    return await scheduler.run_once(differential_n=min(max(n, 1), 2000))


@router.post("/api/monitor/reviewed")
def monitor_reviewed(payload: dict = Body(...)) -> dict[str, Any]:
    url = payload.get("url")
    if not isinstance(url, str) or not rules_watch.mark_reviewed(url, by=str(payload.get("by", "user"))):
        raise HTTPException(404, "unknown source url")
    return {"ok": True, "needs_review": rules_watch.sources_needing_review()}
