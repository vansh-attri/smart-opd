"""Pydantic schemas for queue-specific API responses."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.doctor import DoctorStatus
from app.models.visit import VisitSource, VisitStatus


class QueueEntry(BaseModel):
    """A single entry in the live queue response."""

    visit_id: uuid.UUID
    patient_id: uuid.UUID
    patient_name: str
    token_number: int | None
    queue_position: int
    source: VisitSource
    status: VisitStatus
    priority_flag: bool
    check_in_time: datetime | None
    booked_slot_time: datetime | None


class LiveQueueResponse(BaseModel):
    """Response schema for GET /queue/{doctor_id} (staff/reception view)."""

    doctor_id: uuid.UUID
    date: str
    queue: list[QueueEntry]
    total_waiting: int


class CheckinResponse(BaseModel):
    """Response returned when a patient scans their QR and checks in.

    Provides everything the confirmation screen needs: their token,
    their current position, and a plain count of how many people are
    ahead of them. No time estimates — those come in a later step.
    """

    visit_id: uuid.UUID
    token_number: int
    queue_position: int
    patients_ahead: int = Field(
        ...,
        description="Number of patients with a queue_position lower than this visit's",
    )
    doctor_name: str


class VisitStatusResponse(BaseModel):
    """Patient-facing status response for the waiting-room phone screen.

    Polled by the patient's browser every 15-30 seconds after check-in.
    `your_turn` is True only when THIS visit is in_consultation, which
    lets the frontend show "please proceed to the room" distinctly.
    """

    visit_id: uuid.UUID
    status: VisitStatus
    token_number: int | None
    queue_position: int | None
    patients_ahead: int | None = Field(
        None,
        description="None if not yet checked in; 0 means next to be called",
    )
    doctor_name: str
    doctor_status: DoctorStatus
    your_turn: bool = Field(
        False,
        description="True when this visit is currently in_consultation",
    )


class QueueSummaryResponse(BaseModel):
    """Lightweight queue summary for waiting-room displays and reception overview.

    Intentionally small — meant to be polled frequently without the
    overhead of returning every patient's details.
    """

    doctor_id: uuid.UUID
    date: str
    total_waiting: int = Field(
        ..., description="Patients currently checked_in and waiting"
    )
    in_consultation_token: int | None = Field(
        None, description="Token number of the patient currently in consultation"
    )
    last_completed_token: int | None = Field(
        None, description="Token number of the most recently completed visit"
    )
