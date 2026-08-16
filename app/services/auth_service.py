"""
Authentication service — password hashing and session management.

Sessions are stored in Redis with a TTL equal to SESSION_TTL_SECONDS.
The session key pattern is: session:{token}
The value is a JSON blob with user identity fields (no password, ever).

Passwords are hashed with bcrypt via passlib. The hashed_password column
stores the full bcrypt string including salt and cost factor — passlib
handles verification transparently.

Why Redis for sessions (not a sessions DB table):
  - Already in the stack, zero extra infrastructure.
  - TTL is a first-class Redis feature — expired sessions auto-delete,
    no background cleanup job needed.
  - Logout is a single DEL — truly invalidates the session, not just
    a client-side forget.
  - Admin-forced revocation is also a single DEL by session token.
"""

import json
import logging
import secrets
import uuid
from typing import Any

import redis
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user import User

# passlib 1.7.4 calls log.warning("(trapped) error reading bcrypt version")
# when it can't find bcrypt.__about__.__version__ (removed in bcrypt 4.x).
# The hashing works correctly despite this.  Silence that specific logger
# rather than all of passlib so genuine passlib warnings remain visible.
logging.getLogger("passlib.handlers.bcrypt").setLevel(logging.ERROR)

# bcrypt cost factor via passlib — 12 rounds, adequate for a hospital
# intranet where login throughput is low.
_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

SESSION_PREFIX = "session:"


# ── Password helpers ──────────────────────────────────────────────


def hash_password(plain: str) -> str:
    """Hash a plaintext password. NEVER log or return the input."""
    return _pwd_context.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    """Return True if plain matches hashed. Constant-time comparison."""
    return _pwd_context.verify(plain, hashed)


# ── Session helpers ───────────────────────────────────────────────


def _session_key(token: str) -> str:
    return f"{SESSION_PREFIX}{token}"


def create_session(redis_client: redis.Redis, user: User) -> str:
    """Create a new server-side session for user. Returns the session token.

    The token is a 32-byte cryptographically random URL-safe string.
    Stored in Redis as JSON with TTL = SESSION_TTL_SECONDS.

    The stored payload contains only identity fields — hashed_password
    is explicitly excluded and must NEVER appear in a session payload.
    """
    token = secrets.token_urlsafe(32)
    payload = {
        "user_id": str(user.id),
        "username": user.username,
        "role": user.role.value,
        "doctor_id": str(user.doctor_id) if user.doctor_id else None,
        "display_name": user.display_name,
        "is_active": user.is_active,
    }
    redis_client.set(
        _session_key(token),
        json.dumps(payload),
        ex=settings.SESSION_TTL_SECONDS,
    )
    return token


def get_session(redis_client: redis.Redis, token: str) -> dict[str, Any] | None:
    """Look up a session by token. Returns the payload dict or None if missing/expired."""
    raw = redis_client.get(_session_key(token))
    if raw is None:
        return None
    return json.loads(raw)


def delete_session(redis_client: redis.Redis, token: str) -> None:
    """Invalidate a session immediately. After this, the token is rejected."""
    redis_client.delete(_session_key(token))


# ── Login flow ────────────────────────────────────────────────────


def authenticate_user(db: Session, username: str, password: str) -> User | None:
    """Look up user by username and verify password.

    Returns the User if credentials are valid and account is active.
    Returns None for any failure (user not found, wrong password, inactive).
    Deliberately returns the same None for all failure modes to avoid
    username enumeration.
    """
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        # Run a dummy verify to avoid timing-based username enumeration
        _pwd_context.dummy_verify()
        return None
    if not user.is_active:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user
