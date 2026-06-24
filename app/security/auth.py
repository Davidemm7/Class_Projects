"""Layer 9 (Security & Governance): authentication.

Primary: validate an OIDC-issued JWT (RS256 via JWKS). Dev fallback: issue and
verify a locally-signed HS256 token so the app is usable without an IdP.
The resolved identity (sub, role, external_id) drives RBAC and record scoping.
"""
from __future__ import annotations

import time
from functools import lru_cache

from app.config import get_settings
from app.security.rbac import Principal, Role


class AuthError(Exception):
    pass


def issue_dev_token(sub: str, name: str, role: str, external_id: str | None = None) -> str:
    import jwt  # PyJWT, lazy

    s = get_settings()
    payload = {
        "sub": sub, "name": name, "role": role, "external_id": external_id,
        "iat": int(time.time()), "exp": int(time.time()) + 8 * 3600, "iss": "shh-dev",
    }
    return jwt.encode(payload, s.dev_jwt_secret, algorithm="HS256")


@lru_cache
def _jwks_client(jwks_url: str):  # pragma: no cover - needs network
    import jwt

    return jwt.PyJWKClient(jwks_url)


def _decode_oidc(token: str) -> dict:  # pragma: no cover - needs IdP
    import jwt

    s = get_settings()
    signing_key = _jwks_client(s.oidc_jwks_url).get_signing_key_from_jwt(token).key
    return jwt.decode(
        token, signing_key, algorithms=["RS256"],
        audience=s.oidc_audience, issuer=s.oidc_issuer,
    )


def _decode_dev(token: str) -> dict:
    import jwt

    s = get_settings()
    return jwt.decode(token, s.dev_jwt_secret, algorithms=["HS256"])


def principal_from_token(token: str) -> Principal:
    s = get_settings()
    try:
        claims = _decode_oidc(token) if s.oidc_issuer else _decode_dev(token)
    except Exception as exc:  # noqa: BLE001
        raise AuthError(str(exc)) from exc
    try:
        role = Role(claims.get("role", "employee"))
    except ValueError:
        role = Role.EMPLOYEE
    return Principal(
        sub=claims.get("sub", "unknown"),
        name=claims.get("name", "Unknown"),
        role=role,
        external_id=claims.get("external_id"),
    )
