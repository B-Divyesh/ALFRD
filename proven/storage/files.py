"""Shared file storage for an organisation.

Files live on disk under ``settings.storage_dir/<org_id>/<folder>/<id>_<safe name>``
and are indexed in the ``files`` table. Share links are random tokens in the
``shares`` table that expire; anyone holding a live token can download that one
file through ``GET /s/{token}``.
"""
from __future__ import annotations

import hashlib
import mimetypes
import re
import secrets
from pathlib import Path
from typing import Any

from proven import config
from proven.core import store

store.register_schema(
    """
CREATE TABLE IF NOT EXISTS files (
  id TEXT PRIMARY KEY, org_id TEXT NOT NULL, client TEXT DEFAULT '', folder TEXT DEFAULT '',
  name TEXT NOT NULL, mime TEXT, size INTEGER, sha256 TEXT, path TEXT NOT NULL,
  created REAL NOT NULL, created_by TEXT, meta TEXT
);
CREATE TABLE IF NOT EXISTS shares (
  token TEXT PRIMARY KEY, file_id TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL, created_by TEXT
);
"""
)

_SAFE = re.compile(r"[^A-Za-z0-9._ -]+")

MIME_OVERRIDES = {
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".pdf": "application/pdf",
    ".md": "text/markdown",
    ".lean": "text/plain",
}


class StorageError(ValueError):
    pass


def safe_name(name: str) -> str:
    """Reduce a user-supplied file name to a single safe path component."""
    base = Path(str(name).replace("\\", "/")).name
    base = _SAFE.sub("_", base).strip(" .")
    if not base or base in (".", ".."):
        raise StorageError("invalid file name")
    return base[:120]


def safe_folder(folder: str) -> str:
    """Folders may nest (a/b) but every part must be a safe component; no traversal."""
    folder = (folder or "").replace("\\", "/").strip("/")
    if not folder:
        return ""
    parts = []
    for part in folder.split("/"):
        if part in ("", ".", ".."):
            raise StorageError("invalid folder")
        cleaned = _SAFE.sub("_", part).strip(" .")
        if not cleaned:
            raise StorageError("invalid folder")
        parts.append(cleaned[:60])
    return "/".join(parts)


def _safe_id(value: str, what: str) -> str:
    v = str(value or "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", v):
        raise StorageError(f"invalid {what}")
    return v


def _row(r: dict[str, Any] | None) -> dict[str, Any] | None:
    if r is None:
        return None
    r = dict(r)
    r["meta"] = store.loads(r.get("meta"))
    return r


def save_file(
    org_id: str,
    name: str,
    data: bytes,
    created_by: str = "agent",
    client: str = "",
    folder: str = "",
    meta: dict | None = None,
) -> dict:
    org_id = _safe_id(org_id, "org id")
    fname = safe_name(name)
    folder = safe_folder(folder)
    file_id = store.new_id("file")
    root = config.settings.storage_dir.resolve()
    target_dir = (root / org_id / folder) if folder else (root / org_id)
    target = (target_dir / f"{file_id}_{fname}").resolve()
    if root not in target.parents:
        raise StorageError("path escapes storage root")
    target_dir.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    ext = Path(fname).suffix.lower()
    mime = MIME_OVERRIDES.get(ext) or mimetypes.guess_type(fname)[0] or "application/octet-stream"
    row = {
        "id": file_id,
        "org_id": org_id,
        "client": client or "",
        "folder": folder,
        "name": fname,
        "mime": mime,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "path": str(target),
        "created": store.now(),
        "created_by": created_by,
        "meta": store.dumps(meta or {}),
    }
    with store.db() as conn:
        conn.execute(
            "INSERT INTO files (id, org_id, client, folder, name, mime, size, sha256, path, created, created_by, meta)"
            " VALUES (:id,:org_id,:client,:folder,:name,:mime,:size,:sha256,:path,:created,:created_by,:meta)",
            row,
        )
    store.audit(created_by, "file_saved", {"file": file_id, "org": org_id, "name": fname})
    return _row(row)  # type: ignore[return-value]


def get_file(file_id: str) -> dict | None:
    return _row(store.one("SELECT * FROM files WHERE id=?", (file_id,)))


def read_file(file_id: str) -> bytes:
    f = get_file(file_id)
    if not f:
        raise FileNotFoundError(file_id)
    path = Path(f["path"]).resolve()
    if config.settings.storage_dir.resolve() not in path.parents:
        raise StorageError("stored path outside storage root")
    return path.read_bytes()


def list_files(org_id: str = "", client: str = "") -> list[dict]:
    sql, params = "SELECT * FROM files WHERE 1=1", []
    if org_id:
        sql += " AND org_id=?"
        params.append(org_id)
    if client:
        sql += " AND client=?"
        params.append(client)
    sql += " ORDER BY created DESC"
    return [_row(r) for r in store.rows(sql, tuple(params))]  # type: ignore[misc]


def share_url(file_id: str, hours: int = 168) -> str:
    if not get_file(file_id):
        raise FileNotFoundError(file_id)
    token = secrets.token_urlsafe(24)
    created = store.now()
    with store.db() as conn:
        conn.execute(
            "INSERT INTO shares (token, file_id, created, expires, created_by) VALUES (?,?,?,?,?)",
            (token, file_id, created, created + max(0.0, float(hours)) * 3600, "agent"),
        )
    return f"{config.settings.public_base_url}/s/{token}"


def resolve_share(token: str) -> dict | None:
    """The file row for a live share token, or None if unknown or expired."""
    if not token or len(token) > 100:
        return None
    share = store.one("SELECT * FROM shares WHERE token=?", (token,))
    if not share or share["expires"] < store.now():
        return None
    return get_file(share["file_id"])


async def share_with_org(file_id: str, note: str = "") -> list[str]:
    """Message every member of the file's organisation with a share link."""
    from proven.channels import base as channels  # built in parallel; imported lazily
    from proven.core import dispatch
    from proven.core.models import Link

    f = get_file(file_id)
    if not f:
        raise FileNotFoundError(file_id)
    url = share_url(file_id)
    members = store.rows("SELECT * FROM users WHERE org_id=?", (f["org_id"],))
    text = f"New document shared with your team: {f['name']}"
    if note:
        text += f"\n\n{note}"
    sent: list[str] = []
    for user in members:
        ch, addr = dispatch.address_for(user)
        await channels.send(ch, addr, text, links=[Link(f["name"], url)])
        sent.append(user["id"])
    store.audit("agent", "file_shared_with_org", {"file": file_id, "users": sent})
    return sent
