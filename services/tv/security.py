"""API-key authentication and role-based authorisation (fail closed).

Roles: public (no key) < operator (may trigger refresh) < admin (also reads logs).
The cron secret authenticates the scheduler as an operator and nothing more.
Keys live in environment variables / a secrets manager and are compared in constant time.
"""
import hmac
import os
from dataclasses import dataclass

from fastapi import HTTPException, Request

from .config import Settings

RANK = {"public": 0, "operator": 1, "admin": 2}


@dataclass(frozen=True)
class Principal:
    role: str
    via: str


def _extract(request: Request) -> str:
    key = request.headers.get("x-api-key")
    if key:
        return key
    auth = request.headers.get("authorization", "")
    return auth[7:].strip() if auth.lower().startswith("bearer ") else ""


def _match(candidate: str, secret: str) -> bool:
    return bool(secret) and bool(candidate) and hmac.compare_digest(candidate.encode(), secret.encode())


def is_production() -> bool:
    return os.getenv("VERCEL_ENV") == "production" or bool(os.getenv("K_SERVICE")) or bool(os.getenv("AWS_LAMBDA_FUNCTION_NAME"))


def authenticate(request: Request, settings: Settings) -> Principal:
    key = _extract(request)
    if _match(key, settings.admin_api_key):
        return Principal("admin", "api-key")
    if _match(key, settings.operator_api_key):
        return Principal("operator", "api-key")
    if _match(key, settings.cron_secret):
        return Principal("operator", "cron")
    return Principal("public", "none")


def require(request: Request, settings: Settings, role: str) -> Principal:
    """Raise 401/403 unless the caller holds at least `role`."""
    if not settings.admin_auth_required and not is_production() and role != "public":
        return Principal("admin", "auth-disabled-dev")  # local development only
    if role == "public":
        if settings.dashboard_public:
            return authenticate(request, settings)
        role = "operator"  # private dashboard: any valid key may read
    principal = authenticate(request, settings)
    if principal.role == "public":
        raise HTTPException(401, "Authentication required", headers={"WWW-Authenticate": "Bearer"})
    if RANK[principal.role] < RANK[role]:
        raise HTTPException(403, "Insufficient role")
    return principal
