"""
Visit model.

Represents a single OPD visit — a patient seeing a specific doctor on a
specific day. Tracks the full lifecycle: registration → check-in → consultation
→ completion (or no-show/cancellation).

The 'waiting' status was intentionally excluded. The original design had both
'checked_in' and 'waiting' but nothing ever set a visit to 'waiting', making it
a ghost state. The queue engine queries for visits with status='checked_in' to
build the active queue.

State machine:
  registered → checked_in → in_consultation → completed
                                             → no_show (at any point after check-in)
  registered → cancelled (at any point)
"""

import enum
import uuid

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class VisitSource(str, enum.Enum):
    """How the visit was initiated."""

    booked = "booked"
    walk_in = "walk_in"


class VisitStatus(str, enum.Enum):
    """Current status of a visit in its lifecycle."""

    registered = "registered"
    checked_in = "checked_in"
    in_consultation = "in_consultation"
    completed = "completed"
    no_show = "no_show"
    cancelled = "cancelled"


class Visit(Base):
    """A single OPD visit linking a patient to a doctor.

    token_number is assigned at check-in, sequential per doctor per day,
    starting at 1. The visit_date column is set at check-in to the IST
    date and is used for scoping token uniqueness.

    queue_position is the mutable current position in the live queue,
    recalculated by the queue engine whenever the queue state changes.
    """

    __tablename__ = "visits"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patients.id"), nullable=False
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("doctors.id"), nullable=False
    )
    source: Mapped[VisitSource] = mapped_column(
        Enum(VisitSource, name="visit_source", create_type=False),
        nullable=False,
    )
    status: Mapped[VisitStatus] = mapped_column(
        Enum(VisitStatus, name="visit_status", create_type=False),
        nullable=False,
        default=VisitStatus.registered,
    )
    booked_slot_time = mapped_column(DateTime(timezone=True), nullable=True)
    check_in_time = mapped_column(DateTime(timezone=True), nullable=True)
    consultation_start_time = mapped_column(DateTime(timezone=True), nullable=True)
    consultation_end_time = mapped_column(DateTime(timezone=True), nullable=True)
    token_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    queue_position: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    visit_date = mapped_column(Date, nullable=True)
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    patient = relationship("Patient", back_populates="visits")
    doctor = relationship("Doctor", back_populates="visits")
    consultation_history = relationship(
        "ConsultationHistory", back_populates="visit", uselist=False
    )

    __table_args__ = (
        UniqueConstraint(
            "doctor_id", "visit_date", "token_number",
            name="uq_visit_doctor_date_token",
        ),
        Index("ix_visits_doctor_date_status", "doctor_id", "visit_date", "status"),
        Index(
            "ix_visits_doctor_date_token",
            "doctor_id", "visit_date", "token_number",
        ),
    )
