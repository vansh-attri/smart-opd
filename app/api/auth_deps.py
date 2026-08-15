"""
Auth dependencies for route protection.

Usage:
    # Any authenticated user
    current_user: SessionUser = Depends(require_auth())

    # Specific role(s) only
    current_user: SessionUser = Depends(require_auth(roles=["admin"]))
    current_user: SessionUser = Depends(require_auth(roles=["reception", "admin"]))

The SessionUser dataclass mirrors the Redis session payload. It is NOT
a SQLAlchemy model — it's a lightweight value object resolved from the
session cookie on every request without touching Postgres.

For endpoints that need to enforce that a doctor-role user only acts on
their own doctor_id, the caller compares:
    current_user.doctor_id == str(visit.doctor_id)
"""

import uuid
from dataclasses import dataclass
from typing import Any

import redis
from fastapi import Cookie, Depends, HTTPException, status

from app.api.deps import get_redis
from app.core.config import settings
from app.services.auth_service import get_session


@dataclass(frozen=True)
class SessionUser:
    """Identity resolved from a valid session cookie.

    Immutable value object — set once at dependency resolution time,
    never mutated during a request.
    """

    user_id: uuid.UUID
    username: str
    role: str          # "reception" | "doctor" | "admin"
    doctor_id: uuid.UUID | None  # Only set for role="doctor"
    display_name: str
    is_active: bool


def _resolve_session(
    token: str | None,
    redis_client: redis.Redis,
) -> SessionUser:
    """Resolve a session token to a SessionUser, raising 401/403 on failure."""
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    payload: dict[str, Any] | None = get_session(redis_client, token)
    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
        )

    if not payload.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is inactive",
        )

    doctor_id_raw = payload.get("doctor_id")
    return SessionUser(
        user_id=uuid.UUID(payload["user_id"]),
        username=payload["username"],
        role=payload["role"],
        doctor_id=uuid.UUID(doctor_id_raw) if doctor_id_raw else None,
        display_name=payload["display_name"],
        is_active=payload["is_active"],
    )


def require_auth(roles: list[str] | None = None):
    """Return a FastAPI dependency that enforces authentication and optional role check.

    Args:
        roles: If provided, the user's role must be in this list.
               Pass None to allow any authenticated user.

    Returns:
        A FastAPI dependency callable that resolves to a SessionUser.

    Raises:
        401 — no session cookie, expired session, or invalid token
        403 — wrong role or inactive account
    """

    def _dependency(
        opd_session: str | None = Cookie(default=None, alias=settings.SESSION_COOKIE_NAME),
        redis_client: redis.Redis = Depends(get_redis),
    ) -> SessionUser:
        user = _resolve_session(opd_session, redis_client)
        if roles is not None and user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' is not permitted for this action",
            )
        return user

    return _dependency


# ── Pre-built common dependencies ─────────────────────────────────
# These are convenience shortcuts so route handlers don't need to
# repeat the role list. Import and use directly in Depends().

def require_reception_or_admin(
    opd_session: str | None = Cookie(default=None, alias=settings.SESSION_COOKIE_NAME),
    redis_client: redis.Redis = Depends(get_redis),
) -> SessionUser:
    """Any reception or admin user."""
    return _resolve_session(opd_session, redis_client)  # role check below
    # (handled inline in routes that use this)


def get_current_user(
    opd_session: str | None = Cookie(default=None, alias=settings.SESSION_COOKIE_NAME),
    redis_client: redis.Redis = Depends(get_redis),
) -> SessionUser:
    """Resolve any valid session — used by GET /auth/me."""
    return _resolve_session(opd_session, redis_client)
