"""Lean certificate API: list, inspect, check new claims, run the differential test."""
from __future__ import annotations

from dataclasses import asdict
from datetime import date
from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException

from proven.api.auth import require_token
from proven.rules import uk_tax
from proven.verify import differential, lean_bridge, theorems

router = APIRouter(dependencies=[Depends(require_token)], tags=["verify"])


@router.get("/api/certificates")
def certificates(limit: int = 100) -> dict[str, Any]:
    return {"stats": lean_bridge.stats(), "certificates": lean_bridge.list_certificates(min(max(limit, 1), 1000))}


@router.get("/api/certificates/{cert_id}")
def certificate(cert_id: str) -> dict[str, Any]:
    c = lean_bridge.get_certificate(cert_id)
    if not c:
        raise HTTPException(404, "no such certificate")
    return c | {"lean_source": lean_bridge.lean_source(c)}


@router.post("/api/verify")
def verify(payload: dict = Body(...)) -> dict[str, Any]:
    kind = payload.get("kind")
    if not isinstance(kind, str):
        raise HTTPException(400, "kind is required")
    cert = lean_bridge.certify(kind, payload.get("inputs") or {}, payload.get("outputs") or {})
    return cert.to_dict()


@router.post("/api/verify/differential")
def run_diff(payload: dict = Body(default={})) -> dict[str, Any]:
    n = int(payload.get("n", 200))
    seed = payload.get("seed")
    return differential.run_differential(min(max(n, 1), 2000), int(seed) if seed is not None else None)


@router.get("/api/verify/theorems")
def proved_theorems() -> dict[str, Any]:
    return {"theorems": theorems.list_theorems()}


@router.get("/api/verify/rules")
def rules() -> dict[str, Any]:
    def enc(ty: uk_tax.TaxYear) -> dict:
        d = asdict(ty)
        d["effective_from"] = ty.effective_from.isoformat()
        d["effective_to"] = ty.effective_to.isoformat()
        return d

    return {
        "rules_version": uk_tax.RULES_VERSION,
        "tax_years": {k: enc(v) for k, v in uk_tax.TAX_YEARS.items()},
        "upcoming_changes": uk_tax.upcoming_rule_changes(date.today()),
        "watched_sources": list(uk_tax.WATCHED_SOURCES),
    }
