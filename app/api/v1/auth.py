"""
Auth API endpoints.

POST /api/v1/auth/login   — verify credentials, create session, set httpOnly cookie
POST /api/v1/auth/logout  — delete session from Redis, clear cookie
GET  /api/v1/auth/me      — return current user identity from session

Session cookie design:
  - Name: opd_session (configurable via settings.SESSION_COOKIE_NAME)
  - httponly=True: JavaScript cannot read it — prevents XSS token theft.
    This is the primary reason to use a cookie rather than a response body
    token stored in localStorage.
  - samesite="lax": Protects against CSRF while allowing normal navigation.
    "strict" would break the QR-scan redirect flow (cross-site GET).
  - secure=settings.SESSION_COOKIE_SECURE: False in dev (HTTP), True in prod (HTTPS).
  - Domain: None — same-origin only, correct for a hospital intranet where
    backend and frontend share a domain or run on localhost.
  - Max-age = SESSION_TTL_SECONDS (12 hours default) — matches Redis TTL so
    the cookie and the server-side record expire in sync.
"""

import uuid

import redis
from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.auth_deps import SessionUser, get_current_user
from app.api.deps import get_db, get_redis
from app.core.config import settings
from app.schemas.auth import LoginRequest, LoginResponse, LogoutResponse, MeResponse
from app.services.auth_service import authenticate_user, create_session, delete_session

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str) -> None:
    """Write the session cookie on a response object."""
    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.SESSION_COOKIE_SECURE,
        max_age=settings.SESSION_TTL_SECONDS,
        domain=settings.SESSION_COOKIE_DOMAIN,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    """Expire the session cookie on a response object."""
    response.delete_cookie(
        key=settings.SESSION_COOKIE_NAME,
        httponly=True,
        samesite="lax",
        secure=settings.SESSION_COOKIE_SECURE,
        domain=settings.SESSION_COOKIE_DOMAIN,
        path="/",
    )


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Log in with username and password",
)
def login(
    payload: LoginRequest,
    response: Response,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
):
    """Authenticate a staff user.

    On success: creates a server-side session in Redis and sets an
    httpOnly session cookie. Returns user identity in the body so the
    frontend doesn't need a separate GET /me round-trip.

    On failure: always returns 401 with a generic message — no leaking
    whether the username exists.
    """
    user = authenticate_user(db, payload.username, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    token = create_session(redis_client, user)
    _set_session_cookie(response, token)

    me = MeResponse(
        user_id=user.id,
        username=user.username,
        role=user.role.value,
        doctor_id=user.doctor_id,
        display_name=user.display_name,
    )
    return LoginResponse(message="Login successful", user=me)


@router.post(
    "/logout",
    response_model=LogoutResponse,
    summary="Log out and invalidate session",
)
def logout(
    response: Response,
    opd_session: str | None = Cookie(default=None, alias=settings.SESSION_COOKIE_NAME),
    redis_client: redis.Redis = Depends(get_redis),
):
    """Invalidate the current session server-side and clear the cookie.

    This is a true logout: replaying the old cookie after this call
    returns 401 because the Redis key no longer exists.

    Safe to call even when not logged in — returns 200 regardless.
    """
    if opd_session:
        delete_session(redis_client, opd_session)
    _clear_session_cookie(response)
    return LogoutResponse(message="Logged out")


@router.get(
    "/me",
    response_model=MeResponse,
    summary="Get current user identity",
)
def get_me(
    current_user: SessionUser = Depends(get_current_user),
):
    """Return the identity of the currently authenticated user.

    Used by the frontend on load to know who is logged in and what
    role they have (to decide which page to redirect to).

    Returns 401 if no valid session exists.
    """
    return MeResponse(
        user_id=current_user.user_id,
        username=current_user.username,
        role=current_user.role,
        doctor_id=current_user.doctor_id,
        display_name=current_user.display_name,
    )
