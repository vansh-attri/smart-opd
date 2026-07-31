"""Pydantic schemas for registration endpoints and responses."""

import re
import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.doctor import DoctorStatus
from app.models.visit import VisitSource, VisitStatus


# ── Request schemas ──────────────────────────────────────────────


class _PatientFields(BaseModel):
    """Shared patient fields for both registration flows."""

    name: str = Field(..., min_length=1, max_length=255)
    phone: str = Field(
        ...,
        min_length=10,
        max_length=15,
        description="Phone number (digits only, 10-15 chars)",
    )
    email: EmailStr | None = None

    @field_validator("phone")
    @classmethod
    def phone_must_be_digits(cls, v: str) -> str:
        cleaned = re.sub(r"[\s\-\(\)\+]", "", v)
        if not cleaned.isdigit() or len(cleaned) < 10:
            raise ValueError(
                "Phone must contain at least 10 digits "
                "(spaces, hyphens, parentheses, and + are stripped)"
            )
        return cleaned


class BookedRegistrationRequest(_PatientFields):
    """Request schema for booked appointment registration."""

    doctor_id: uuid.UUID
    booked_slot_time: datetime = Field(
        ..., description="Appointment slot time (must be in the future)"
    )


class WalkinRegistrationRequest(_PatientFields):
    """Request schema for walk-in registration."""

    doctor_id: uuid.UUID


# ── Response schemas ─────────────────────────────────────────────


class PatientSummary(BaseModel):
    """Compact patient info embedded in the registration response."""

    id: uuid.UUID
    name: str
    phone: str
    email: str | None

    model_config = {"from_attributes": True}


class DoctorSummary(BaseModel):
    """Compact doctor info embedded in the registration response."""

    id: uuid.UUID
    name: str
    department: str
    status: DoctorStatus

    model_config = {"from_attributes": True}


class RegistrationResponse(BaseModel):
    """Response returned by both booked and walk-in registration endpoints.

    Includes the visit details, patient/doctor summaries, and the
    QR code as a base64-encoded PNG string ready for frontend rendering.
    """

    visit_id: uuid.UUID
    source: VisitSource
    status: VisitStatus
    booked_slot_time: datetime | None
    created_at: datetime
    patient: PatientSummary
    doctor: DoctorSummary
    qr_code_base64: str = Field(
        ...,
        description="Base64-encoded PNG QR code containing the check-in URL",
    )
