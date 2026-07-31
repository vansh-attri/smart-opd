"""
Patient model.

Represents a patient who visits the OPD. Patients can have multiple
visits over time. Phone is indexed for quick lookup at registration.
"""

import uuid

from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Patient(Base):
    """A patient in the OPD system.

    Patients register once and can have many visits. The phone number
    is the primary lookup key at the reception desk.
    """

    __tablename__ = "patients"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(String(20), nullable=False)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Relationships
    visits = relationship("Visit", back_populates="patient", lazy="dynamic")

    __table_args__ = (
        Index("ix_patients_phone", "phone"),
    )
