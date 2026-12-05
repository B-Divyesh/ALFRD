"""List the general theorems proved in lean/Alfie/Theorems.lean (for the dashboard and README)."""
from __future__ import annotations

import re

from alfie import config

_THM = re.compile(r"/--\s*(?P<doc>.*?)\s*-/\s*theorem\s+(?P<name>[A-Za-z0-9_'.]+)(?P<stmt>.*?):=\s*by", re.S)


def list_theorems() -> list[dict]:
    path = config.settings.lean_project / "Alfie" / "Theorems.lean"
    try:
        src = path.read_text()
    except OSError:
        return []
    out = []
    for m in _THM.finditer(src):
        stmt = re.sub(r"\s+", " ", m.group("stmt")).strip()
        out.append({"name": f"Alfie.{m.group('name')}", "doc": re.sub(r"\s+", " ", m.group("doc")),
                    "statement": stmt, "file": "lean/Alfie/Theorems.lean"})
    return out
