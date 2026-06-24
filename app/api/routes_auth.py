"""Layer 9: dev login. Supports a simple username/password form login and the
legacy identity-payload login. Both mint a local HS256 token and are disabled
when OIDC is configured."""
from __future__ import annotations

import hmac

from fastapi import APIRouter, HTTPException

from app.api.schemas import LoginRequest, PasswordLoginRequest, TokenResponse
from app.config import get_settings
from app.security.auth import issue_dev_token

router = APIRouter(prefix="/auth", tags=["auth"])

# Demo credentials for the simple username/password login. In production this is
# replaced by the configured OIDC provider.
_USERS: dict[str, dict] = {
    "alice": {"password": "alice123", "sub": "alice", "name": "Alice Nowak",
              "role": "employee", "external_id": "E1001"},
    "bob": {"password": "bob123", "sub": "bob", "name": "Bob Kowalski",
            "role": "employee", "external_id": "E1002"},
    "hr": {"password": "hr123", "sub": "hruser", "name": "HR Specialist",
           "role": "hr", "external_id": None},
}


def _guard_enabled() -> None:
    s = get_settings()
    if s.oidc_issuer or not s.dev_auth_enabled:
        raise HTTPException(403, "dev login disabled; use the configured OIDC provider")


@router.post("/login", response_model=TokenResponse)
def login(req: PasswordLoginRequest) -> TokenResponse:
    _guard_enabled()
    user = _USERS.get(req.username.strip().lower())
    if user is None or not hmac.compare_digest(req.password, user["password"]):
        raise HTTPException(401, "invalid username or password")
    token = issue_dev_token(user["sub"], user["name"], user["role"], user["external_id"])
    return TokenResponse(access_token=token, role=user["role"], external_id=user["external_id"])


@router.post("/dev-login", response_model=TokenResponse)
def dev_login(req: LoginRequest) -> TokenResponse:
    _guard_enabled()
    token = issue_dev_token(req.sub, req.name, req.role, req.external_id)
    return TokenResponse(access_token=token, role=req.role, external_id=req.external_id)
