"""Pydantic schemas for Doctor API requests and responses."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.doctor import DoctorStatus


class DoctorCreate(BaseModel):
    """Request schema for creating a doctor."""

    name: str = Field(..., min_length=1, max_length=255)
    department: str = Field(..., min_length=1, max_length=255)
    avg_consultation_minutes: float = Field(default=15.0, gt=0)
    status: DoctorStatus = DoctorStatus.available


class DoctorStatusUpdate(BaseModel):
    """Request schema for updating a doctor's status."""

    status: DoctorStatus


class DoctorResponse(BaseModel):
    """Response schema for a doctor."""

    id: uuid.UUID
    name: str
    department: str
    avg_consultation_minutes: float
    status: DoctorStatus
    created_at: datetime

    model_config = {"from_attributes": True}
