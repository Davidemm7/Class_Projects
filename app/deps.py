"""Cross-cutting FastAPI dependencies (auth + DB session)."""
from __future__ import annotations

from collections.abc import Iterator

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.data.db import get_session
from app.security.auth import AuthError, principal_from_token
from app.security.rbac import Principal, can


def db_session() -> Iterator[Session]:
    yield from get_session()


def current_principal(authorization: str | None = Header(default=None)) -> Principal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    token = authorization.split(" ", 1)[1]
    try:
        return principal_from_token(token)
    except AuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"invalid token: {exc}") from exc


def require_capability(capability: str):
    def _dep(principal: Principal = Depends(current_principal)) -> Principal:
        if not can(principal.role, capability):
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"role '{principal.role.value}' lacks '{capability}'")
        return principal

    return _dep
