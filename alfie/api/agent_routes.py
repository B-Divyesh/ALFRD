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

from alfie import config
from alfie.agent import orchestrator
from alfie.api.auth import require_token
from alfie.core import dispatch, store
from alfie.core.models import Event, Link, Severity
from alfie.engine.proofs import certify_batch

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
    from alfie.engine import pipeline as pl

    try:
        return _jsonable(await asyncio.to_thread(pl.run, client, include_this_week))
    except LookupError as e:
        raise HTTPException(404, str(e))


@router.get("/api/agent/clients/{client}/context")
async def client_context(client: str) -> Any:
    """Everything about a client in ONE response; the parts are gathered concurrently."""
    from alfie.agent import context
    from alfie.engine import filing

    def profile_text() -> str:
        prof = config.settings.pack_dir / "clients" / client / "PROFILE.md"
        return prof.read_text() if prof.exists() else ""

    if client != "carter":
        try:
            overview_, issues_, chase_, due_, pipe, prof = await asyncio.gather(
                asyncio.to_thread(orchestrator.cached, "overview", client), asyncio.to_thread(orchestrator.cached, "issues", client),
                asyncio.to_thread(orchestrator.cached, "chase", client), asyncio.to_thread(orchestrator.cached, "deadlines", client),
                asyncio.to_thread(context.pipeline_summary, client), asyncio.to_thread(profile_text))
            digest = await asyncio.to_thread(context.digest, client)
        except LookupError as e:
            raise HTTPException(404, str(e))
        return _jsonable({"digest": digest, "overview": overview_, "issues": issues_, "chase": chase_, "deadlines": due_,
                          "pipeline": pipe, "profile": prof})
    try:
        close_, advise_, issues_, chase_, pipe, prof = await asyncio.gather(
            asyncio.to_thread(orchestrator.cached, "close", client), asyncio.to_thread(orchestrator.cached, "advise", client),
            asyncio.to_thread(orchestrator.cached, "issues", client), asyncio.to_thread(orchestrator.cached, "chase", client),
            asyncio.to_thread(context.pipeline_summary, client), asyncio.to_thread(profile_text))
        digest = await asyncio.to_thread(context.digest, client)
    except LookupError as e:
        raise HTTPException(404, str(e))
    return _jsonable({"digest": digest, "close": close_, "advise": advise_, "issues": issues_, "chase": chase_, "pipeline": pipe,
                      "obligations": filing.obligations(client), "profile": prof})


@router.get("/api/agent/rules")
def rules() -> Any:
    from alfie.rules import uk_tax

    return {"rules_version": getattr(uk_tax, "RULES_VERSION", ""), "tax_years": _jsonable(uk_tax.TAX_YEARS),
            "upcoming_changes": _jsonable(uk_tax.upcoming_rule_changes(date.today()))}


# ----------------------------------------------------------------------------- the tax layer (alfie/tax)


class TaxPlanIn(BaseModel):
    client: str
    overrides: dict[str, Any] | None = None


class TaxWhatIfIn(BaseModel):
    client: str
    text: str = ""
    overrides: dict[str, Any] | None = None


@router.get("/api/agent/tax/rules")
def tax_rules() -> Any:
    """The rule catalogue: every tax rule the planner can apply, who it applies to and its source."""
    from alfie.tax import catalogue

    return {"rules": catalogue.catalogue()}


@router.post("/api/agent/tax/plan")
async def tax_plan(body: TaxPlanIn) -> Any:
    """Scenario -> applicable rules -> every step proved -> the answer, for any client."""
    from alfie.tax import planner

    try:
        return _jsonable(await asyncio.to_thread(planner.plan, body.client, body.overrides))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@router.post("/api/agent/tax/whatif")
async def tax_whatif(body: TaxWhatIfIn) -> Any:
    """'What if my salary goes up to £45,000?' - the plan now against the plan under the change, difference proved."""
    from alfie.tax import whatif

    overrides = body.overrides or whatif.parse(body.text)
    if not overrides:
        raise HTTPException(422, "I could not read a what-if from that. Try: 'what if my salary goes up to £45,000', "
                                 "'if rent rises 5%', 'what if profit is 10% lower'.")
    try:
        return _jsonable(await asyncio.to_thread(whatif.compare, body.client, overrides))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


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
    from alfie.docs import generate

    org_id = body.org_id or (store.one("SELECT org_id FROM users WHERE client=? ORDER BY created LIMIT 1", (body.client,)) or {}).get("org_id", "default")
    spec = generate.spec_from_dict({"title": body.title, "subtitle": body.subtitle, "sections": body.sections, "footer": body.footer})
    return generate.create_and_store(org_id, body.kind, spec, client=body.client, folder="agent")


def _org_for(client: str, org_id: str = "") -> str:
    return org_id or (store.one("SELECT org_id FROM users WHERE client=? ORDER BY created LIMIT 1", (client,)) or {}).get("org_id", "default")


async def prove_and_build(verify: list[dict[str, Any]], documents: list[dict[str, Any]], client: str, org_id: str) -> tuple[list[dict], list[dict]]:
    """One Lean run for every claim, and every document rendered, all at the same time."""
    from alfie.docs import generate

    def one_doc(d: dict[str, Any]) -> dict[str, Any]:
        spec = generate.spec_from_dict({"title": d.get("title", "Document"), "subtitle": d.get("subtitle", ""),
                                        "sections": d.get("sections", []), "footer": d.get("footer", "")})
        row = generate.create_and_store(org_id, d.get("kind", "pdf"), spec, client=client, folder="agent")
        return {"title": d.get("title", "Document"), "kind": d.get("kind", "pdf"), "share_url": row["share_url"], "id": row["id"]}

    def claim(v: dict[str, Any]) -> tuple[str, dict, dict]:
        # tolerate inputs written at the top level: {"kind": "sum", "items_p": [...], "outputs": {...}}
        inputs = v.get("inputs") or {k: x for k, x in v.items() if k not in ("kind", "inputs", "outputs")}
        return v.get("kind", ""), inputs, v.get("outputs") or {}

    claims = [claim(v) for v in verify]
    jobs = [asyncio.to_thread(certify_batch, claims)] + [asyncio.to_thread(one_doc, d) for d in documents]
    done = await asyncio.gather(*jobs, return_exceptions=True)
    certs = done[0] if not isinstance(done[0], Exception) else [
        {"id": "", "kind": k, "verified": False, "log": f"verification failed: {done[0]}"} for k, _, _ in claims]
    docs = []
    for d, r in zip(documents, done[1:]):
        docs.append(r if not isinstance(r, Exception) else {"title": d.get("title", "Document"), "kind": d.get("kind", "pdf"),
                                                            "share_url": "", "id": "", "error": str(r)[:200]})
    return [{"id": c.get("id", ""), "kind": c.get("kind", ""), "verified": bool(c.get("verified")), "log": (c.get("log") or "")[:300]}
            for c in certs], docs


class BatchIn(BaseModel):
    client: str = "carter"
    org_id: str = ""
    verify: list[dict[str, Any]] = Field(default_factory=list)
    documents: list[dict[str, Any]] = Field(default_factory=list)


@router.post("/api/agent/batch")
async def batch(body: BatchIn) -> Any:
    """Prove several figures (one Lean run) and create several documents in one request, concurrently."""
    import time

    t0 = time.time()
    certs, docs = await prove_and_build(body.verify, body.documents, body.client, _org_for(body.client, body.org_id))
    return {"certificates": certs, "documents": docs, "seconds": round(time.time() - t0, 2)}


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
    verify: list[dict[str, Any]] = Field(default_factory=list)      # new figures to prove before the answer is checked
    documents: list[dict[str, Any]] = Field(default_factory=list)   # documents to create and attach


HOW_TO_FIX = ("Every £ figure must be one you were given (quote it exactly) or one you prove in this same call: add a "
              "\"verify\" item for it (kind sum | difference | split | letting_fee | property_tax, with inputs and outputs in pence) "
              "and POST the result again. Do not put certificate ids in the text.")


@router.post("/api/agent/tasks/{task_id}/result")
async def task_result(task_id: str, body: ResultIn) -> Any:
    """The agent's final answer. One call can also prove new figures and create documents: both run
    concurrently, then the figure gate checks the text and the answer is delivered."""
    task = store.one("SELECT * FROM tasks WHERE id=?", (task_id,))
    if not task:
        raise HTTPException(404, "unknown task")
    from alfie.agent import context
    from alfie.engine import gate

    owner = dispatch.get_user(task["user_id"]) or {}
    client = owner.get("client") or "carter"
    attempts = len(store.rows("SELECT id FROM audit WHERE action='gate_rejected' AND detail LIKE ?", (f'%"{task_id}"%',)))
    certs, docs = await prove_and_build(body.verify, body.documents, client, owner.get("org_id") or _org_for(client))
    failed = [{"kind": v.get("kind"), "inputs": v.get("inputs"), "outputs": v.get("outputs"), "log": c["log"]}
              for v, c in zip(body.verify, certs) if not c["verified"]]
    if failed and attempts < 2:
        store.audit("gate", "gate_rejected", {"task": task_id, "failed_claims": [f["kind"] for f in failed]})
        raise HTTPException(422, {"error": "a claim could not be proved", "failed_claims": failed, "how_to_fix": HOW_TO_FIX,
                                  "attempts_left": 1 - attempts})
    try:
        extra = await asyncio.to_thread(context.client_certificate_ids, client)
    except Exception:
        extra = []
    verdict = gate.check(body.text, task["created"], extra_ids=extra)
    if not verdict.ok and attempts < 2:
        store.audit("gate", "gate_rejected", {"task": task_id, "unproven": verdict.unproven})
        raise HTTPException(422, {"error": "unproven figures", "unproven": verdict.unproven, "how_to_fix": HOW_TO_FIX,
                                  "attempts_left": 1 - attempts})
    links = [Link(**l) for l in body.links] + [Link(d["title"], d["share_url"]) for d in docs if d.get("share_url")]
    await dispatch.handle_task_result(task_id, body.text[:4000], links)
    return {"ok": True, "gate": verdict.to_dict(), "certificates": certs, "documents": docs}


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
