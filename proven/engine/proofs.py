"""Thin wrapper over the Lean bridge so engines never depend on it being present.

`certify_batch` sends every claim of one answer to Lean in ONE run and returns
plain dicts. If Lean or the bridge is missing, claims come back
verified=False with the reason — never silently "verified".
"""
from __future__ import annotations

from typing import Any

Claim = tuple[str, dict[str, Any], dict[str, Any]]
_schema_ready: set[str] = set()


def certify_batch(claims: list[Claim]) -> list[dict[str, Any]]:
    if not claims:
        return []
    try:
        from proven.verify import lean_bridge
    except Exception as e:  # pragma: no cover - only before the bridge exists
        return [{"id": "", "kind": k, "inputs": i, "outputs": o, "verified": False, "log": f"lean bridge unavailable: {e}"}
                for k, i, o in claims]
    from proven import config
    from proven.core import store

    db_key = str(config.settings.db_path)
    if db_key not in _schema_ready:  # the bridge registers its tables at import time
        store.init_db()
        _schema_ready.add(db_key)
    try:
        certs = lean_bridge.certify_many(claims)
    except Exception as e:
        return [{"id": "", "kind": k, "inputs": i, "outputs": o, "verified": False, "log": f"lean run failed: {e}"}
                for k, i, o in claims]
    out = []
    for c in certs:
        d = c.__dict__ if hasattr(c, "__dict__") else dict(c)
        out.append({k: d.get(k) for k in ("id", "kind", "claim", "inputs", "outputs", "verified", "lean_file", "axioms", "duration_ms", "log")})
    return out


class Proofs:
    """Collects claims while an answer is built, then certifies them together."""

    def __init__(self) -> None:
        self.claims: list[Claim] = []
        self.labels: list[str] = []
        self.results: list[dict[str, Any]] = []

    def add(self, label: str, kind: str, inputs: dict[str, Any], outputs: dict[str, Any]) -> int:
        self.claims.append((kind, inputs, outputs))
        self.labels.append(label)
        return len(self.claims) - 1

    def run(self) -> list[dict[str, Any]]:
        self.results = certify_batch(self.claims)
        for label, r in zip(self.labels, self.results):
            r["label"] = label
        return self.results

    def ids(self) -> list[str]:
        return [r["id"] for r in self.results if r.get("id")]

    def all_verified(self) -> bool:
        return bool(self.results) and all(r.get("verified") for r in self.results)

    def summary(self) -> dict[str, Any]:
        return {
            "total": len(self.results),
            "verified": sum(1 for r in self.results if r.get("verified")),
            "all_verified": self.all_verified(),
            "certificates": [{"label": r.get("label"), "id": r.get("id"), "kind": r.get("kind"), "verified": r.get("verified"),
                              "log": (r.get("log") or "")[:300] if not r.get("verified") else ""} for r in self.results],
        }
