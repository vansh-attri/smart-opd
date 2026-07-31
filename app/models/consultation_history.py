"""
Consultation history model.

Records the duration of each completed consultation along with temporal
metadata (day of week, hour of day). This table is the training data
source for future wait-time prediction models.

Populated automatically whenever a visit is marked completed.
"""

import uuid

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ConsultationHistory(Base):
    """Historical record of a completed consultation.

    Each completed visit produces exactly one row here. The day_of_week
    and hour_of_day fields are denormalized from the consultation start
    time to make ML training queries fast without joins or date extraction.
    """

    __tablename__ = "consultation_history"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctors.id"), nullable=False
    )
    visit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("visits.id"), nullable=False, unique=True
    )
    duration_minutes: Mapped[float] = mapped_column(Float, nullable=False)
    day_of_week: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="0=Monday, 6=Sunday"
    )
    hour_of_day: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="0-23, IST"
    )
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    doctor = relationship("Doctor", back_populates="consultation_history")
    visit = relationship("Visit", back_populates="consultation_history")

    __table_args__ = (
        Index(
            "ix_consultation_doctor_day_hour",
            "doctor_id", "day_of_week", "hour_of_day",
        ),
    )
