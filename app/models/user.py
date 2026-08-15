"""
User model — staff accounts for the Smart OPD system.

Patients are NEVER authenticated. This model is exclusively for staff:
reception, doctors, and admin. Accounts are created via seed script,
not self-service registration.

doctor_id is nullable and is ONLY set when role=doctor. It links a
doctor's login identity to their existing Doctor row so the frontend
can know "who am I" from GET /auth/me and navigate to the right screen
without relying on URL params (that's Step 7 — for now it's informational).

is_active allows disabling an account without deleting it. Inactive
accounts cannot log in and their sessions are rejected on every request.
"""

import enum
import uuid

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class UserRole(str, enum.Enum):
    """Roles for staff accounts."""

    reception = "reception"
    doctor = "doctor"
    admin = "admin"


class User(Base):
    """A staff user account."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    username: Mapped[str] = mapped_column(
        String(100), nullable=False, unique=True, index=True
    )
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(UserRole, name="user_role", create_type=False),
        nullable=False,
    )
    # Only set when role == UserRole.doctor. Links to the Doctor row so
    # GET /auth/me can return doctor_id for the frontend to use.
    doctor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("doctors.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationship back to Doctor (optional, informational)
    doctor = relationship("Doctor", foreign_keys=[doctor_id])
