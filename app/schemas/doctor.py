"""Pydantic schemas for Doctor API requests and responses."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

from app.models.doctor import DoctorStatus

# Valid days: 0=Mon … 6=Sun
_VALID_DAYS = set(range(7))


class ScheduleMixin(BaseModel):
    """Shared schedule fields for create/update/response."""

    working_days: list[int] | None = Field(
        default=None,
        description="Days the doctor works: 0=Mon, 1=Tue, … 6=Sun",
    )
    slot_start_time: str | None = Field(
        default=None,
        description="First slot start time, 24h format HH:MM e.g. '09:00'",
    )
    slot_end_time: str | None = Field(
        default=None,
        description="Last slot end time, 24h format HH:MM e.g. '13:00'",
    )
    slot_duration_minutes: int | None = Field(
        default=None,
        gt=0,
        description="Duration of each appointment slot in minutes",
    )

    @field_validator("working_days")
    @classmethod
    def valid_days(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        invalid = [d for d in v if d not in _VALID_DAYS]
        if invalid:
            raise ValueError(f"Invalid day values: {invalid}. Must be 0–6.")
        return sorted(set(v))

    @field_validator("slot_start_time", "slot_end_time")
    @classmethod
    def valid_time_format(cls, v: str | None) -> str | None:
        if v is None:
            return v
        parts = v.split(":")
        if len(parts) != 2:
            raise ValueError("Time must be HH:MM format")
        h, m = parts
        if not (h.isdigit() and m.isdigit() and 0 <= int(h) <= 23 and int(m) in (0, 15, 30, 45)):
            raise ValueError("Time must be HH:MM with minutes in 00/15/30/45")
        return v


class DoctorCreate(ScheduleMixin):
    """Request schema for creating a doctor."""

    name: str = Field(..., min_length=1, max_length=255)
    department: str = Field(..., min_length=1, max_length=255)
    avg_consultation_minutes: float = Field(default=15.0, gt=0)
    status: DoctorStatus = DoctorStatus.available


class DoctorScheduleUpdate(ScheduleMixin):
    """Request schema for updating a doctor's schedule (all fields optional)."""
    pass


class DoctorStatusUpdate(BaseModel):
    """Request schema for updating a doctor's status."""

    status: DoctorStatus


class DoctorResponse(ScheduleMixin):
    """Response schema for a doctor."""

    id: uuid.UUID
    name: str
    department: str
    avg_consultation_minutes: float
    status: DoctorStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class SlotResponse(BaseModel):
    """A single available appointment slot."""

    # ISO-8601 datetime string in local time — what gets sent to booked_slot_time
    slot_datetime: str
    # Human-readable time label, e.g. "09:00 AM"
    label: str
    # True if this slot already has a booking
    booked: bool
