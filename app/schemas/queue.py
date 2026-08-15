"""Pydantic schemas for queue-specific API responses."""

import uuid
from datetime import datetime
from typing import Literal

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


class WaitEstimateSchema(BaseModel):
    """Serializable form of a WaitEstimate from prediction_service.

    Embedded in VisitStatusResponse for checked-in patients only.
    Null in the parent response for all other statuses.

    Confidence levels:
      "low"    — fewer than COLD_START_THRESHOLD completed consultations;
                 wide fallback range used instead of statistics.
      "medium" — between COLD_START_THRESHOLD and MEDIUM_CONFIDENCE_THRESHOLD rows.
      "high"   — >= MEDIUM_CONFIDENCE_THRESHOLD rows; mean+std_dev used.

    doctor_inactive_warning:
      Present (non-null) when doctor.status is on_break or off_duty.
      The estimate is computed normally but may be understated — the doctor
      is not currently seeing patients and the break duration is unknown.
    """

    patients_ahead: int
    lower_bound_minutes: float
    upper_bound_minutes: float
    confidence: Literal["low", "medium", "high"]
    estimated_ready_time: str = Field(
        ..., description="ISO-8601 datetime in IST: now + upper_bound_minutes"
    )
    doctor_inactive_warning: str | None = Field(
        None,
        description="Non-null when doctor is on_break or off_duty",
    )


class VisitStatusResponse(BaseModel):
    """Patient-facing status response for the waiting-room phone screen.

    Polled by the patient's browser every 15-30 seconds after check-in.
    `your_turn` is True only when THIS visit is in_consultation, which
    lets the frontend show "please proceed to the room" distinctly.

    wait_estimate is populated only when status=checked_in. It is None
    for registered, in_consultation, completed, no_show, and cancelled.
    For in_consultation, use your_turn=True instead.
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
    wait_estimate: WaitEstimateSchema | None = Field(
        None,
        description="Wait time estimate. Only present when status=checked_in.",
    )


class QueueSummaryResponse(BaseModel):
    """Lightweight queue summary for waiting-room displays and reception overview.

    Intentionally small — meant to be polled frequently without the
    overhead of returning every patient's details.

    in_consultation_patient_name and in_consultation_start_time are added
    for the doctor screen's current-patient panel and live timer. Both come
    from the same in-consultation Visit row already fetched for the token/id
    fields, so they cost no additional DB queries.
    """

    doctor_id: uuid.UUID
    date: str
    total_waiting: int = Field(
        ..., description="Patients currently checked_in and waiting"
    )
    in_consultation_token: int | None = Field(
        None, description="Token number of the patient currently in consultation"
    )
    in_consultation_visit_id: uuid.UUID | None = Field(
        None, description="visit_id of the patient currently in consultation"
    )
    in_consultation_patient_name: str | None = Field(
        None, description="Patient name of the visit currently in consultation"
    )
    in_consultation_start_time: str | None = Field(
        None,
        description=(
            "ISO-8601 datetime (IST) when the current consultation started. "
            "Parse with Date.parse() for timezone-safe elapsed-time arithmetic."
        ),
    )
    last_completed_token: int | None = Field(
        None, description="Token number of the most recently completed visit"
    )
