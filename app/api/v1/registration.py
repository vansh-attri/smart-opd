"""
Registration API endpoints.

Two flows — booked and walk-in — that create a patient (or reuse one
by phone lookup) and a visit in status=registered. Both return a QR
code for the check-in step (Step 2b).

These endpoints do NOT touch the queue engine — they only create rows
in the patients and visits tables.

Concurrency (booked registration):
  POST /register/booked acquires a pg_advisory_xact_lock keyed on
  (doctor_id, slot_datetime truncated to the minute) before checking for
  an existing booking at that slot. This serializes concurrent registrations
  for the same doctor+slot, preventing double-booking even under simultaneous
  requests. The lock is transaction-scoped and auto-released on commit/rollback.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.config import get_ist_now
from app.models.doctor import Doctor
from app.models.visit import Visit, VisitSource, VisitStatus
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

    Concurrency: acquires pg_advisory_xact_lock(hashtext(doctor_id+slot_key))
    before checking for an existing booking and inserting. Two simultaneous
    requests for the same doctor+slot serialize here — exactly one proceeds,
    the other sees the inserted row and gets 409.
    """
    # Validate doctor
    doctor = _validate_doctor(db, payload.doctor_id)

    # Validate slot time is in the future
    now = get_ist_now()
    slot_ist = payload.booked_slot_time.astimezone(now.tzinfo)
    if slot_ist <= now:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="booked_slot_time must be in the future",
        )

    # Truncate to the minute — two bookings 10 seconds apart at the same
    # HH:MM are the same slot and should conflict.
    slot_key = slot_ist.strftime("%Y-%m-%dT%H:%M")

    # Acquire a transaction-scoped advisory lock keyed on doctor + slot minute.
    # This serializes ALL concurrent registrations for the same doctor+slot.
    # Released automatically on commit or rollback.
    lock_key = f"{payload.doctor_id}booking{slot_key}"
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": lock_key},
    )

    # Inside the lock: check for an existing active booking at this slot.
    # no_show and cancelled visits free the slot back up; registered/
    # checked_in/in_consultation/completed hold it.
    existing = (
        db.query(Visit.id)
        .filter(Visit.doctor_id == payload.doctor_id)
        .filter(Visit.source == VisitSource.booked)
        .filter(
            Visit.status.in_([
                VisitStatus.registered,
                VisitStatus.checked_in,
                VisitStatus.in_consultation,
                VisitStatus.completed,
            ])
        )
        .filter(
            text(
                "date_trunc('minute', booked_slot_time AT TIME ZONE 'Asia/Kolkata')"
                " = date_trunc('minute', CAST(:slot AS timestamptz) AT TIME ZONE 'Asia/Kolkata')"
            ).bindparams(slot=slot_ist.isoformat())
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"This time slot ({slot_key}) is already booked for this doctor. "
                "Please choose a different slot."
            ),
        )

    # Slot is free — find or create patient and insert the visit
    patient, _ = find_or_create_by_phone(
        db, phone=payload.phone, name=payload.name, email=payload.email,
    )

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
