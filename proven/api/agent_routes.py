"""Tool API for the main agent (Devin) and the dashboard. All routes need the API token.

Devin works only through these endpoints: it can read verified figures, ask for
new Lean certificates, create documents, notify people (routed by severity) and
post its final result. It cannot change money figures.
"""
from __future__ import annotations

import asyncio
import mimetypes
from dataclasses import asdict, is_dataclass
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from proven import config
from proven.agent import orchestrator
from proven.api.auth import require_token
from proven.core import dispatch, store
from proven.core.models import Event, Link, Severity
from proven.engine.proofs import certify_batch

router = APIRouter(dependencies=[Depends(require_token)])


def _jsonable(x: Any) -> Any:
    if is_dataclass(x):
        return _jsonable(asdict(x))
    if isinstance(x, dict):
        return {k: _jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, date):
        return x.isoformat()
    if isinstance(x, Severity):
        return x.value
    return x


async def _route(route: str, client: str, **kw) -> Any:
    try:
        return _jsonable(await asyncio.to_thread(orchestrator.cached, route, client, **kw))
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.get("/api/agent/clients")
def clients() -> dict[str, Any]:
    base = config.settings.pack_dir / "clients"
    return {"clients": sorted(p.name for p in base.iterdir() if p.is_dir()) if base.exists() else [],
            "fully_supported": sorted(orchestrator.SUPPORTED)}


@router.get("/api/agent/clients/{client}/profile")
def profile(client: str) -> dict[str, Any]:
    folder = config.settings.pack_dir / "clients" / client
    prof = folder / "PROFILE.md"
    if not prof.exists():
        raise HTTPException(404, "unknown client")
    files = [str(p.relative_to(config.settings.pack_dir)) for p in sorted(folder.rglob("*")) if p.is_file()]
    tw = config.settings.pack_dir / "this-week" / client
    files += [str(p.relative_to(config.settings.pack_dir)) for p in sorted(tw.rglob("*")) if p.is_file()] if tw.exists() else []
    return {"client": client, "profile": prof.read_text(), "files": files}


@router.get("/api/agent/clients/{client}/advice")
async def advice(client: str, question: str = "") -> Any:
    return await _route("advise", client)


@router.get("/api/agent/clients/{client}/close")
async def close(client: str, include_this_week: bool = True) -> Any:
    return await _route("close", client, include_this_week=include_this_week)


@router.get("/api/agent/clients/{client}/chase")
async def chase(client: str, include_this_week: bool = True) -> Any:
    return await _route("chase", client, include_this_week=include_this_week)


@router.get("/api/agent/clients/{client}/issues")
async def issues(client: str, include_this_week: bool = True) -> Any:
    evs = await _route("issues", client, include_this_week=include_this_week)
    return {"client": client, "issues": evs}


@router.post("/api/agent/clients/{client}/scan")
async def scan(client: str) -> Any:
    return {"routed": _jsonable(await orchestrator.scan_client(client))}


@router.get("/api/agent/clients/{client}/pipeline")
async def pipeline(client: str, include_this_week: bool = True) -> Any:
    from proven.engine import pipeline as pl

    try:
        return _jsonable(await asyncio.to_thread(pl.run, client, include_this_week))
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.get("/api/agent/rules")
def rules() -> Any:
    from proven.rules import uk_tax

    return {"rules_version": getattr(uk_tax, "RULES_VERSION", ""), "tax_years": _jsonable(uk_tax.TAX_YEARS),
            "upcoming_changes": _jsonable(uk_tax.upcoming_rule_changes(date.today()))}


class VerifyIn(BaseModel):
    kind: str
    inputs: dict[str, Any]
    outputs: dict[str, Any]


@router.post("/api/agent/verify")
def verify(body: VerifyIn) -> Any:
    return certify_batch([(body.kind, body.inputs, body.outputs)])[0]


class DocIn(BaseModel):
    client: str = "carter"
    kind: str = "pdf"
    title: str
    subtitle: str = ""
    sections: list[dict[str, Any]] = Field(default_factory=list)
    footer: str = ""
    org_id: str = ""


@router.post("/api/agent/documents")
def documents(body: DocIn) -> Any:
    from proven.docs import generate

    org_id = body.org_id or (store.one("SELECT org_id FROM users WHERE client=? ORDER BY created LIMIT 1", (body.client,)) or {}).get("org_id", "default")
    spec = generate.spec_from_dict({"title": body.title, "subtitle": body.subtitle, "sections": body.sections, "footer": body.footer})
    return generate.create_and_store(org_id, body.kind, spec, client=body.client, folder="agent")


class NotifyIn(BaseModel):
    user_id: str
    title: str
    body: str
    severity: str = "normal"
    links: list[dict[str, str]] = Field(default_factory=list)
    requires_confirmation: bool = False
    proposed_action: str = ""
    exposure_gbp: float = 0
    certificate_ids: list[str] = Field(default_factory=list)


@router.post("/api/agent/notify")
async def notify(body: NotifyIn) -> Any:
    if not dispatch.get_user(body.user_id):
        raise HTTPException(404, "unknown user")
    ev = Event(kind="task_result", title=body.title, body=body.body, severity=Severity(body.severity),
               links=[Link(**l) for l in body.links], requires_confirmation=body.requires_confirmation,
               proposed_action=body.proposed_action, exposure_p=int(round(body.exposure_gbp * 100)),
               certificate_ids=body.certificate_ids, data={"source": "devin"})
    return {"routed": _jsonable(await dispatch.publish(ev, [body.user_id]))}


class ResultIn(BaseModel):
    text: str
    links: list[dict[str, str]] = Field(default_factory=list)


@router.post("/api/agent/tasks/{task_id}/result")
async def task_result(task_id: str, body: ResultIn) -> Any:
    task = store.one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if not task:
        raise HTTPException(404, "unknown task")
    from proven.engine import gate

    verdict = gate.check(body.text, task["created"])
    attempts = len(store.rows("SELECT id FROM audit WHERE action='gate_rejected' AND detail LIKE ?", (f'%"{task_id}"%',)))
    if not verdict.ok and attempts < 2:
        store.audit("gate", "gate_rejected", {"task": task_id, "unproven": verdict.unproven})
        raise HTTPException(422, {"error": "unproven figures", "unproven": verdict.unproven,
                                  "how_to_fix": "Every £ figure must come from a verified certificate. For each figure listed, "
                                                "POST /api/agent/verify with the calculation that produces it (or quote the endpoint "
                                                "figure exactly), cite the certificate ids in the text, then POST the result again.",
                                  "attempts_left": 1 - attempts})
    await dispatch.handle_task_result(task_id, body.text[:4000], [Link(**l) for l in body.links])
    return {"ok": True, "gate": verdict.to_dict()}


@router.get("/api/evidence")
def evidence(file: str = Query(...)) -> FileResponse:
    """Open the original pack file behind a figure (path-safe)."""
    base = config.settings.pack_dir.resolve()
    target = (base / file).resolve()
    if base not in target.parents or not target.is_file():
        raise HTTPException(404, "not found")
    media = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if target.suffix in (".txt", ".md", ".eml", ".csv", ".json"):
        media = "text/plain; charset=utf-8"
    return FileResponse(target, media_type=media, headers={"Content-Disposition": f'inline; filename="{target.name}"'})
