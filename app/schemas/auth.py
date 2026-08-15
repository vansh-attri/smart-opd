"""
Auth API schemas.

All fields here map directly to what the frontend receives.
hashed_password NEVER appears in any response schema.
"""

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    """POST /api/v1/auth/login request body."""

    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1)


class MeResponse(BaseModel):
    """GET /api/v1/auth/me response — the current user's identity.

    This is the primary way the frontend discovers who is logged in.
    A doctor-role user will have doctor_id set; others will have None.
    """

    user_id: uuid.UUID
    username: str
    role: Literal["reception", "doctor", "admin"]
    doctor_id: uuid.UUID | None
    display_name: str


class LoginResponse(BaseModel):
    """POST /api/v1/auth/login success response.

    The session token is set as an httpOnly cookie by the endpoint —
    this body is informational (lets the frontend know the login succeeded
    and who they are without a second GET /me round-trip).
    """

    message: str = "Login successful"
    user: MeResponse


class LogoutResponse(BaseModel):
    """POST /api/v1/auth/logout success response."""

    message: str = "Logged out"
