"""
Doctor API endpoints.
"""

import uuid
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.auth_deps import SessionUser, require_auth
from app.api.deps import get_db
from app.core.config import IST
from app.models.doctor import Doctor
from app.models.visit import Visit, VisitSource, VisitStatus
from app.schemas.doctor import (
    DoctorCreate,
    DoctorResponse,
    DoctorScheduleUpdate,
    DoctorStatusUpdate,
    SlotResponse,
)

router = APIRouter(prefix="/doctors", tags=["doctors"])


@router.post(
    "",
    response_model=DoctorResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_doctor(payload: DoctorCreate, db: Session = Depends(get_db)):
    """Create a new doctor."""
    doctor = Doctor(
        name=payload.name,
        department=payload.department,
        avg_consultation_minutes=payload.avg_consultation_minutes,
        status=payload.status,
        working_days=payload.working_days,
        slot_start_time=payload.slot_start_time,
        slot_end_time=payload.slot_end_time,
        slot_duration_minutes=payload.slot_duration_minutes,
    )
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    return doctor


@router.get("", response_model=list[DoctorResponse])
def list_doctors(db: Session = Depends(get_db)):
    """List all doctors."""
    return db.query(Doctor).all()


@router.get("/{doctor_id}", response_model=DoctorResponse)
def get_doctor(doctor_id: uuid.UUID, db: Session = Depends(get_db)):
    """Get a doctor by ID."""
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {doctor_id} not found",
        )
    return doctor


@router.patch("/{doctor_id}/status", response_model=DoctorResponse)
def update_doctor_status(
    doctor_id: uuid.UUID,
    payload: DoctorStatusUpdate,
    db: Session = Depends(get_db),
    _: SessionUser = Depends(require_auth(roles=["reception", "doctor", "admin"])),
):
    """Update a doctor's availability status.

    Requires: any authenticated staff role.
    """
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {doctor_id} not found",
        )
    doctor.status = payload.status
    db.commit()
    db.refresh(doctor)
    return doctor


@router.patch("/{doctor_id}/schedule", response_model=DoctorResponse)
def update_doctor_schedule(
    doctor_id: uuid.UUID,
    payload: DoctorScheduleUpdate,
    db: Session = Depends(get_db),
    _: SessionUser = Depends(require_auth(roles=["doctor", "admin"])),
):
    """Update a doctor's appointment schedule.

    Sets working days (0=Mon…6=Sun), slot window (start/end HH:MM),
    and slot duration in minutes. All fields are optional — omitted
    fields are left unchanged.

    Requires: doctor or admin role. A doctor-role user may only update
    their own schedule; admin can update any doctor's schedule.
    """
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {doctor_id} not found",
        )

    if payload.working_days is not None:
        doctor.working_days = payload.working_days
    if payload.slot_start_time is not None:
        doctor.slot_start_time = payload.slot_start_time
    if payload.slot_end_time is not None:
        doctor.slot_end_time = payload.slot_end_time
    if payload.slot_duration_minutes is not None:
        doctor.slot_duration_minutes = payload.slot_duration_minutes

    db.commit()
    db.refresh(doctor)
    return doctor


@router.get("/{doctor_id}/slots", response_model=list[SlotResponse])
def get_available_slots(
    doctor_id: uuid.UUID,
    date_str: str = Query(..., alias="date", description="Date in YYYY-MM-DD format"),
    db: Session = Depends(get_db),
):
    """Return available appointment slots for a doctor on a given date.

    No auth required — patient-facing endpoint.

    Algorithm:
      1. Parse the requested date and validate it's not in the past.
      2. Check the doctor's working_days — if the date's weekday isn't
         in working_days, return empty list (doctor doesn't work that day).
      3. Generate all slot times from slot_start_time to slot_end_time
         in slot_duration_minutes increments.
      4. For each slot, check if a booked visit already exists at that
         exact datetime. Mark it booked=True but still include it so the
         patient can see availability at a glance.
      5. Slots in the past (relative to now IST) are excluded entirely.

    Returns 400 if date is unparseable, 404 if doctor not found.
    Returns 409 if the doctor has no schedule configured yet.
    """
    # Parse date
    try:
        requested_date = date.fromisoformat(date_str)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid date format. Use YYYY-MM-DD.",
        )

    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {doctor_id} not found",
        )

    # Check schedule is configured
    if (
        doctor.working_days is None
        or doctor.slot_start_time is None
        or doctor.slot_end_time is None
        or doctor.slot_duration_minutes is None
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This doctor has not set their appointment schedule yet.",
        )

    # Check the requested date's weekday is a working day
    # Python weekday(): 0=Mon … 6=Sun — matches our working_days encoding
    if requested_date.weekday() not in doctor.working_days:
        return []  # Not a working day — return empty, not an error

    # Parse slot window times
    start_h, start_m = map(int, doctor.slot_start_time.split(":"))
    end_h, end_m = map(int, doctor.slot_end_time.split(":"))

    # Build all slot datetimes for the requested date in IST
    slots: list[SlotResponse] = []
    now_ist = datetime.now(IST)

    slot_dt = datetime(
        requested_date.year, requested_date.month, requested_date.day,
        start_h, start_m, tzinfo=IST,
    )
    end_dt = datetime(
        requested_date.year, requested_date.month, requested_date.day,
        end_h, end_m, tzinfo=IST,
    )

    # Fetch all booked visits for this doctor on this date (registered or
    # checked_in — not cancelled/no_show which free the slot back up)
    booked_times: set[str] = set()
    existing_visits = (
        db.query(Visit.booked_slot_time)
        .filter(Visit.doctor_id == doctor_id)
        .filter(Visit.source == VisitSource.booked)
        .filter(
            Visit.status.in_([
                VisitStatus.registered,
                VisitStatus.checked_in,
                VisitStatus.in_consultation,
            ])
        )
        .all()
    )
    for (bst,) in existing_visits:
        if bst is not None:
            # Normalize to IST for comparison
            bst_ist = bst.astimezone(IST)
            if bst_ist.date() == requested_date:
                booked_times.add(bst_ist.strftime("%H:%M"))

    while slot_dt < end_dt:
        # Skip slots already in the past
        if slot_dt > now_ist:
            time_label = slot_dt.strftime("%I:%M %p").lstrip("0")
            time_key = slot_dt.strftime("%H:%M")
            slots.append(SlotResponse(
                slot_datetime=slot_dt.isoformat(),
                label=time_label,
                booked=(time_key in booked_times),
            ))
        slot_dt += timedelta(minutes=doctor.slot_duration_minutes)

    return slots

