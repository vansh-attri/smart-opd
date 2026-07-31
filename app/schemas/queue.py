"""Pydantic schemas for queue-specific API responses."""

import uuid
from datetime import datetime

from pydantic import BaseModel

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
    """Response schema for get_live_queue endpoint."""

    doctor_id: uuid.UUID
    date: str
    queue: list[QueueEntry]
    total_waiting: int
