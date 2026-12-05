"""Shared storage and document API.

All /api/* routes need the API token. GET /s/{token} is the public share link.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from proven.api.auth import require_token
from proven.docs import generate
from proven.storage import files

router = APIRouter()
auth = [Depends(require_token)]

MAX_UPLOAD_BYTES = 25 * 1024 * 1024


def _public(row: dict[str, Any]) -> dict[str, Any]:
    """Never expose the absolute disk path."""
    return {k: v for k, v in row.items() if k != "path"}


def _download(row: dict[str, Any], inline: bool = False) -> Response:
    try:
        data = files.read_file(row["id"])
    except (FileNotFoundError, files.StorageError):
        raise HTTPException(404, "file not found")
    disp = "inline" if inline else "attachment"
    headers = {"Content-Disposition": f"{disp}; filename*=UTF-8''{quote(row['name'])}", "X-Content-SHA256": row["sha256"]}
    return Response(content=data, media_type=row.get("mime") or "application/octet-stream", headers=headers)


@router.get("/api/files", dependencies=auth)
def list_files(org_id: str = "", client: str = ""):
    return [_public(r) for r in files.list_files(org_id, client)]


@router.post("/api/files", dependencies=auth)
async def upload_file(
    org_id: str = Form(...),
    folder: str = Form(""),
    client: str = Form(""),
    file: UploadFile = File(...),
):
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "file too large")
    try:
        row = files.save_file(org_id, file.filename or "upload", data, created_by="upload", client=client, folder=folder)
    except files.StorageError as e:
        raise HTTPException(400, str(e))
    return _public(row)


@router.get("/api/files/{file_id}/download", dependencies=auth)
def download_file(file_id: str):
    row = files.get_file(file_id)
    if not row:
        raise HTTPException(404, "file not found")
    return _download(row)


class ShareBody(BaseModel):
    hours: float = 168


@router.post("/api/files/{file_id}/share", dependencies=auth)
def share_file(file_id: str, body: ShareBody | None = None):
    hours = body.hours if body else 168
    try:
        return {"share_url": files.share_url(file_id, hours=hours)}  # type: ignore[arg-type]
    except FileNotFoundError:
        raise HTTPException(404, "file not found")


class ShareOrgBody(BaseModel):
    note: str = ""


@router.post("/api/files/{file_id}/share-with-org", dependencies=auth)
async def share_file_with_org(file_id: str, body: ShareOrgBody | None = None):
    try:
        sent = await files.share_with_org(file_id, note=body.note if body else "")
    except FileNotFoundError:
        raise HTTPException(404, "file not found")
    return {"sent_to": sent}


class DocumentBody(BaseModel):
    org_id: str
    client: str = ""
    kind: str = "pdf"
    folder: str = ""
    spec: dict[str, Any] = Field(default_factory=dict)


@router.post("/api/documents", dependencies=auth)
def create_document(body: DocumentBody):
    try:
        spec = generate.spec_from_dict(body.spec)
        row = generate.create_and_store(body.org_id, body.kind, spec, client=body.client, folder=body.folder)
    except (ValueError, files.StorageError) as e:
        raise HTTPException(400, str(e))
    return _public(row)


@router.get("/s/{token}")
def public_share(token: str):
    row = files.resolve_share(token)
    if not row:
        raise HTTPException(404, "link not found or expired")
    inline = (row.get("mime") or "").startswith(("application/pdf", "text/", "image/"))
    return _download(row, inline=inline)
