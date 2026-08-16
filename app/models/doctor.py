"""
Doctor model.

Represents a doctor in the OPD system. Each doctor has an independent
queue and token sequence. The avg_consultation_minutes field is a rolling
average updated each time a consultation is completed — this will later
be used for wait-time prediction.

Schedule fields (added in Step 6b):
  working_days          — JSON array of ints, 0=Monday … 6=Sunday
  slot_start_time       — TIME string "HH:MM", when the first slot begins
  slot_end_time         — TIME string "HH:MM", when the last slot ends
  slot_duration_minutes — length of each slot in minutes

These are nullable so that existing doctors (created before scheduling
was added) don't break. A NULL schedule means the doctor hasn't set
their availability yet; the frontend shows an appropriate message.
"""

import enum
import uuid

from sqlalchemy import DateTime, Enum, Float, Index, Integer, String, func
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class DoctorStatus(str, enum.Enum):
    """Possible statuses for a doctor."""

    available = "available"
    in_consultation = "in_consultation"
    on_break = "on_break"
    off_duty = "off_duty"


class Doctor(Base):
    """A doctor who sees patients in the OPD.

    Each doctor has their own queue, token sequence, and consultation
    average. The status field reflects their current availability.
    """

    __tablename__ = "doctors"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    department: Mapped[str] = mapped_column(String(255), nullable=False)
    avg_consultation_minutes: Mapped[float] = mapped_column(
        Float, nullable=False, default=15.0
    )
    status: Mapped[DoctorStatus] = mapped_column(
        Enum(DoctorStatus, name="doctor_status", create_type=False),
        nullable=False,
        default=DoctorStatus.available,
    )
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # ── Schedule fields ────────────────────────────────────────────
    # working_days: list of ints, 0=Monday … 6=Sunday
    # e.g. [0,1,2,3,4] = Mon–Fri
    working_days: Mapped[list[int] | None] = mapped_column(
        ARRAY(Integer), nullable=True, default=None
    )
    # "HH:MM" 24-hour strings, e.g. "09:00" / "13:00"
    slot_start_time: Mapped[str | None] = mapped_column(
        String(5), nullable=True, default=None
    )
    slot_end_time: Mapped[str | None] = mapped_column(
        String(5), nullable=True, default=None
    )
    slot_duration_minutes: Mapped[int | None] = mapped_column(
        Integer, nullable=True, default=None
    )

    # Relationships
    visits = relationship("Visit", back_populates="doctor", lazy="dynamic")
    consultation_history = relationship(
        "ConsultationHistory", back_populates="doctor", lazy="dynamic"
    )

    __table_args__ = (
        Index("ix_doctors_department", "department"),
    )
