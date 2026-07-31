"""Pydantic schemas for Patient API requests and responses."""

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class PatientCreate(BaseModel):
    """Request schema for creating a patient."""

    name: str = Field(..., min_length=1, max_length=255)
    phone: str = Field(..., min_length=1, max_length=20)
    email: EmailStr | None = None


class PatientResponse(BaseModel):
    """Response schema for a patient."""

    id: uuid.UUID
    name: str
    phone: str
    email: str | None
    created_at: datetime

    model_config = {"from_attributes": True}
