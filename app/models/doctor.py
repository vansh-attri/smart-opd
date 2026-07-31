"""
Doctor model.

Represents a doctor in the OPD system. Each doctor has an independent
queue and token sequence. The avg_consultation_minutes field is a rolling
average updated each time a consultation is completed — this will later
be used for wait-time prediction.
"""

import enum
import uuid

from sqlalchemy import DateTime, Enum, Float, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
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

    # Relationships
    visits = relationship("Visit", back_populates="doctor", lazy="dynamic")
    consultation_history = relationship(
        "ConsultationHistory", back_populates="doctor", lazy="dynamic"
    )

    __table_args__ = (
        Index("ix_doctors_department", "department"),
    )
