"""FastAPI authentication dependencies enforcing JWT or scoped API key auth."""

from __future__ import annotations

from fastapi import Depends, Header
from sqlalchemy.orm import Session

from core.errors import AuthenticationError
from core.types import Principal
from execution.permissions.auth import authenticate_api_key, decode_access_token
from storage.database import get_db


def get_current_principal(
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    db: Session = Depends(get_db),
) -> Principal:
    """Authenticate caller via Bearer JWT or X-API-Key header."""
    if x_api_key and x_api_key.strip():
        return authenticate_api_key(db, x_api_key.strip())
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
        if not token:
            raise AuthenticationError("Empty bearer token.")
        return decode_access_token(token)
    raise AuthenticationError("Missing authentication credentials (Bearer JWT or X-API-Key).")
