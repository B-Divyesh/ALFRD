"""List the general theorems proved in lean/Proven/Theorems.lean (for the dashboard and README)."""
from __future__ import annotations

import re

from proven import config

_THM = re.compile(r"/--\s*(?P<doc>.*?)\s*-/\s*theorem\s+(?P<name>[A-Za-z0-9_'.]+)(?P<stmt>.*?):=\s*by", re.S)


def list_theorems() -> list[dict]:
    path = config.settings.lean_project / "Proven" / "Theorems.lean"
    try:
        src = path.read_text()
    except OSError:
        return []
    out = []
    for m in _THM.finditer(src):
        stmt = re.sub(r"\s+", " ", m.group("stmt")).strip()
        out.append({"name": f"Proven.{m.group('name')}", "doc": re.sub(r"\s+", " ", m.group("doc")),
                    "statement": stmt, "file": "lean/Proven/Theorems.lean"})
    return out
