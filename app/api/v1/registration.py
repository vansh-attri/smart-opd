"""
Registration API endpoints.

Two flows — booked and walk-in — that create a patient (or reuse one
by phone lookup) and a visit in status=registered. Both return a QR
code for the check-in step (Step 2b).

These endpoints do NOT touch the queue engine — they only create rows
in the patients and visits tables.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_ist_now
from app.models.doctor import Doctor
from app.models.visit import Visit, VisitSource
from app.schemas.registration import (
    BookedRegistrationRequest,
    DoctorSummary,
    PatientSummary,
    RegistrationResponse,
    WalkinRegistrationRequest,
)
from app.services.patient_service import find_or_create_by_phone
from app.services.qr_service import generate_qr_base64, generate_qr_png_bytes

router = APIRouter(prefix="/register", tags=["registration"])


def _validate_doctor(db: Session, doctor_id: uuid.UUID) -> Doctor:
    """Look up doctor by ID or raise 404."""
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {doctor_id} not found",
        )
    return doctor


def _build_response(visit: Visit) -> RegistrationResponse:
    """Construct a RegistrationResponse from a committed Visit."""
    return RegistrationResponse(
        visit_id=visit.id,
        source=visit.source,
        status=visit.status,
        booked_slot_time=visit.booked_slot_time,
        created_at=visit.created_at,
        patient=PatientSummary.model_validate(visit.patient),
        doctor=DoctorSummary.model_validate(visit.doctor),
        qr_code_base64=generate_qr_base64(visit.id),
    )


# ── Booked registration ─────────────────────────────────────────


@router.post(
    "/booked",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a booked appointment",
)
def register_booked(
    payload: BookedRegistrationRequest,
    db: Session = Depends(get_db),
):
    """Register a patient with a pre-booked appointment slot.

    If a patient with the given phone number already exists, the
    existing record is reused (no duplicate created).

    The booked_slot_time must be in the future.
    """
    # Validate doctor
    doctor = _validate_doctor(db, payload.doctor_id)

    # Validate slot time is in the future
    now = get_ist_now()
    if payload.booked_slot_time.astimezone(now.tzinfo) <= now:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="booked_slot_time must be in the future",
        )

    # Find or create patient
    patient, _ = find_or_create_by_phone(
        db, phone=payload.phone, name=payload.name, email=payload.email,
    )

    # Create visit
    visit = Visit(
        patient_id=patient.id,
        doctor_id=doctor.id,
        source=VisitSource.booked,
        booked_slot_time=payload.booked_slot_time,
    )
    db.add(visit)
    db.commit()
    db.refresh(visit)

    return _build_response(visit)


# ── Walk-in registration ─────────────────────────────────────────


@router.post(
    "/walkin",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a walk-in patient",
)
def register_walkin(
    payload: WalkinRegistrationRequest,
    db: Session = Depends(get_db),
):
    """Register a walk-in patient (no pre-booked slot).

    If a patient with the given phone number already exists, the
    existing record is reused (no duplicate created).
    """
    # Validate doctor
    doctor = _validate_doctor(db, payload.doctor_id)

    # Find or create patient
    patient, _ = find_or_create_by_phone(
        db, phone=payload.phone, name=payload.name, email=payload.email,
    )

    # Create visit
    visit = Visit(
        patient_id=patient.id,
        doctor_id=doctor.id,
        source=VisitSource.walk_in,
    )
    db.add(visit)
    db.commit()
    db.refresh(visit)

    return _build_response(visit)
