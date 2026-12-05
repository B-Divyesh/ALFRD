"""Shared-secret auth for the management API and for Devin's tool calls.

Send `Authorization: Bearer <API_TOKEN>` (or `?token=` for links opened in a browser).
Provider webhooks are authenticated by their own signatures instead; share links by their token.
"""
from __future__ import annotations

import hmac

from fastapi import Header, HTTPException, Query

from proven import config


def require_token(authorization: str = Header(default=""), token: str = Query(default="")) -> None:
    supplied = token or (authorization[7:] if authorization.lower().startswith("bearer ") else "")
    if not supplied or not hmac.compare_digest(supplied, config.settings.api_token):
        raise HTTPException(status_code=401, detail="missing or wrong API token")
