"""Pydantic schemas for Visit API requests and responses."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.visit import VisitSource, VisitStatus


class VisitCreate(BaseModel):
    """Request schema for registering a new visit.

    For booked visits, booked_slot_time is required.
    For walk-in visits, booked_slot_time should be null.
    """

    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    source: VisitSource
    booked_slot_time: datetime | None = None


class VisitResponse(BaseModel):
    """Response schema for a visit."""

    id: uuid.UUID
    patient_id: uuid.UUID
    doctor_id: uuid.UUID
    source: VisitSource
    status: VisitStatus
    booked_slot_time: datetime | None
    check_in_time: datetime | None
    consultation_start_time: datetime | None
    consultation_end_time: datetime | None
    token_number: int | None
    queue_position: int | None
    priority_flag: bool
    visit_date: date | None
    created_at: datetime

    model_config = {"from_attributes": True}


class SetPriorityRequest(BaseModel):
    """Request schema for setting/clearing the priority flag."""

    priority: bool = Field(..., description="True to set priority, false to clear it")
