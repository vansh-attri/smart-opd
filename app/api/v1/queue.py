"""
Queue operation API endpoints.

These endpoints wrap the QueueService methods and handle HTTP-specific
concerns: status codes, error mapping (ValueError → 404/409), and
response serialization. All business logic lives in queue_service.py.

Endpoints added in Step 2b:
  POST /api/v1/checkin/{visit_id}       — QR scan check-in (patient-facing)
  GET  /api/v1/visits/{visit_id}/status — patient polling screen
  GET  /api/v1/queue/{doctor_id}/summary — lightweight waiting-room display

Step 3 additions:
  - GET /visits/{id}/status now includes wait_estimate when status=checked_in
  - GET /queue/{doctor_id}/summary now includes avg_wait_minutes_next (optional)
"""

import uuid
from datetime import timedelta

import redis
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.auth_deps import SessionUser, require_auth
from app.api.deps import get_db, get_redis
from app.core.config import get_ist_now, get_ist_today, settings
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.visit import Visit, VisitSource, VisitStatus
from app.schemas.queue import (
    CheckinResponse,
    LiveQueueResponse,
    QueueEntry,
    QueueSummaryResponse,
    VisitStatusResponse,
    WaitEstimateSchema,
)
from app.schemas.visit import SetPriorityRequest, VisitResponse
from app.services.prediction_service import estimate_wait_time
from app.services.queue_service import QueueService

router = APIRouter(tags=["queue"])


def _get_queue_service(
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
) -> QueueService:
    """Dependency that creates a QueueService instance per request."""
    return QueueService(db=db, redis_client=redis_client)


def _handle_value_error(e: ValueError) -> HTTPException:
    """Map service-layer ValueErrors to appropriate HTTP status codes.

    'not found' → 404, anything else (invalid state transition) → 409.
    """
    message = str(e)
    if "not found" in message.lower():
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=message
        )
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail=message
    )


# ── Staff / reception queue operations (Step 1) ──────────────────


@router.post("/queue/check-in/{visit_id}", response_model=VisitResponse)
def check_in(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
    _: SessionUser = Depends(require_auth(roles=["reception", "admin"])),
):
    """Check in a patient (staff/reception endpoint): assign token and enter queue.

    The visit must be in 'registered' status.
    Returns 404 if visit doesn't exist, 409 if already checked in.
    Requires: reception or admin role.
    """
    try:
        visit = service.mark_checked_in(visit_id)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.post("/queue/call-next/{visit_id}", response_model=VisitResponse)
def call_next(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
    db: Session = Depends(get_db),
    current_user: SessionUser = Depends(require_auth(roles=["doctor", "admin"])),
):
    """Move a patient from queue into consultation.

    The visit must be in 'checked_in' status.
    Returns 404 if visit doesn't exist, 409 if not in queue.
    Requires: doctor or admin role.
    Doctor-role users can only call-next for visits belonging to THEIR doctor_id.
    """
    # Doctor-scoped enforcement: a doctor can only act on their own queue
    if current_user.role == "doctor":
        visit_row = db.get(Visit, visit_id)
        if visit_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                                detail=f"Visit {visit_id} not found")
        if current_user.doctor_id is None or visit_row.doctor_id != current_user.doctor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not authorised to act on another doctor's queue",
            )
    try:
        visit = service.mark_in_consultation(visit_id)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.post("/queue/complete/{visit_id}", response_model=VisitResponse)
def complete(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
    db: Session = Depends(get_db),
    current_user: SessionUser = Depends(require_auth(roles=["doctor", "admin"])),
):
    """Mark a consultation as completed.

    Records consultation history and updates doctor's average.
    The visit must be in 'in_consultation' status.
    Returns 404 if visit doesn't exist, 409 if not in consultation.
    Requires: doctor or admin role.
    Doctor-role users can only complete visits belonging to THEIR doctor_id.
    """
    if current_user.role == "doctor":
        visit_row = db.get(Visit, visit_id)
        if visit_row is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                                detail=f"Visit {visit_id} not found")
        if current_user.doctor_id is None or visit_row.doctor_id != current_user.doctor_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not authorised to act on another doctor's queue",
            )
    try:
        visit = service.mark_completed(visit_id)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.post("/queue/no-show/{visit_id}", response_model=VisitResponse)
def no_show(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
    _: SessionUser = Depends(require_auth(roles=["reception", "admin"])),
):
    """Mark a patient as no-show.

    Removes them from the queue and recalculates positions.
    The visit must be in 'checked_in' status.
    Returns 404 if visit doesn't exist, 409 if not in queue.
    Requires: reception or admin role.
    """
    try:
        visit = service.mark_no_show(visit_id)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.patch("/queue/priority/{visit_id}", response_model=VisitResponse)
def set_priority(
    visit_id: uuid.UUID,
    payload: SetPriorityRequest,
    service: QueueService = Depends(_get_queue_service),
    _: SessionUser = Depends(require_auth(roles=["reception", "admin"])),
):
    """Set or clear the priority flag on a visit.

    Triggers queue recalculation if the visit is in the active queue.
    Returns 404 if visit doesn't exist.
    Requires: reception or admin role.
    """
    try:
        visit = service.set_priority(visit_id, payload.priority)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.get("/queue/{doctor_id}", response_model=LiveQueueResponse)
def get_live_queue(
    doctor_id: uuid.UUID,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
    _: SessionUser = Depends(require_auth(roles=["reception", "doctor", "admin"])),
):
    """Get the live queue for a doctor (staff/reception full view).

    Reads from Redis (fast path), falls back to DB on cache miss.
    Returns 404 if doctor doesn't exist.
    Requires: any authenticated staff role.
    """
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {doctor_id} not found",
        )

    service = QueueService(db=db, redis_client=redis_client)
    queue_data = service.get_live_queue(doctor_id)

    return LiveQueueResponse(
        doctor_id=doctor_id,
        date=get_ist_today().isoformat(),
        queue=[QueueEntry(**entry) for entry in queue_data],
        total_waiting=len(queue_data),
    )


# ── Patient-facing check-in via QR scan (Step 2b) ────────────────


@router.post(
    "/checkin/{visit_id}",
    response_model=CheckinResponse,
    status_code=status.HTTP_200_OK,
    summary="Check in by scanning QR code (patient-facing)",
)
def qr_checkin(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
    db: Session = Depends(get_db),
):
    """Fire when a patient scans their QR code.

    The QR encodes {FRONTEND_BASE_URL}/checkin/{visit_id}; the frontend
    calls this endpoint after the patient lands on that URL.

    Handled cases (none fall through to a generic 500):
      - Visit doesn't exist                          → 404
      - Status is not 'registered' (already used)   → 409 with current status
      - Booked visit scanned too early               → 409 with earliest time
      - Otherwise                                    → assigns token, returns
                                                       confirmation data

    Safe to call twice: the second call returns 409 (already checked_in),
    not a crash or a duplicate token.

    Concurrency: uses SELECT ... FOR UPDATE to lock the visit row before
    reading status. Two simultaneous scans of the same QR will serialize
    here — whichever acquires the lock first proceeds; the second blocks
    until the first commits, then reads the updated status and gets 409.

    This is separate from the advisory lock inside assign_token, which
    serializes token assignment across DIFFERENT visits checking in for
    the same doctor simultaneously. Both locks coexist:
      - Row lock (here)      → prevents double-processing of one visit
      - Advisory lock (assign_token) → prevents token collisions across visits
    """
    # Delegate all status checks, row locking, and early-check-in validation
    # to the queue service to ensure consistent concurrency (Row Lock -> Advisory Lock)
    try:
        visit = service.mark_checked_in(visit_id, allow_early=False)
    except ValueError as e:
        raise _handle_value_error(e)

    # Count patients ahead (checked_in with a lower queue_position today)
    today = get_ist_today()
    patients_ahead = (
        db.query(func.count(Visit.id))
        .filter(Visit.doctor_id == visit.doctor_id)
        .filter(Visit.visit_date == today)
        .filter(Visit.status == VisitStatus.checked_in)
        .filter(Visit.queue_position < visit.queue_position)
        .scalar()
    ) or 0

    doctor = db.get(Doctor, visit.doctor_id)

    return CheckinResponse(
        visit_id=visit.id,
        token_number=visit.token_number,
        queue_position=visit.queue_position,
        patients_ahead=patients_ahead,
        doctor_name=doctor.name if doctor else "Unknown",
    )


# ── Patient-facing polling endpoint (Step 2b) ─────────────────────


@router.get(
    "/visits/{visit_id}/status",
    response_model=VisitStatusResponse,
    summary="Get visit status (patient polling screen)",
)
def get_visit_status(
    visit_id: uuid.UUID,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
):
    """Patient-facing status endpoint for the waiting-room phone screen.

    Polled every 15-30 seconds after check-in. Reads the queue from
    Redis first (via get_live_queue) and falls back to Postgres on
    cache miss — consistent with the existing caching layer.

    `your_turn` is True only when this visit's status is in_consultation,
    letting the frontend show "please proceed to the room" distinctly.

    `wait_estimate` is populated only when status=checked_in:
      - registered:       not yet in queue → null
      - checked_in:       waiting → populated with bounds + confidence
      - in_consultation:  your_turn=True covers this; no estimate needed → null
      - completed/no_show/cancelled: terminal state → null
    """
    visit = db.get(Visit, visit_id)
    if not visit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visit {visit_id} not found",
        )

    doctor = db.get(Doctor, visit.doctor_id)
    doctor_name = doctor.name if doctor else "Unknown"
    doctor_status = doctor.status if doctor else None

    # patients_ahead: only meaningful once checked in
    patients_ahead: int | None = None
    if visit.status == VisitStatus.checked_in and visit.queue_position is not None:
        service = QueueService(db=db, redis_client=redis_client)
        queue_data = service.get_live_queue(visit.doctor_id)
        visit_pos = visit.queue_position
        patients_ahead = sum(
            1 for entry in queue_data if entry["queue_position"] < visit_pos
        )

    # wait_estimate: only for checked_in visits with a valid doctor
    wait_estimate: WaitEstimateSchema | None = None
    if visit.status == VisitStatus.checked_in and doctor is not None:
        est = estimate_wait_time(visit=visit, doctor=doctor, db=db)
        inactive_warning: str | None = None
        if est.doctor_inactive:
            inactive_warning = (
                f"Doctor is currently {doctor.status.value.replace('_', ' ')}. "
                f"Actual wait time may be longer than estimated."
            )
        wait_estimate = WaitEstimateSchema(
            patients_ahead=est.patients_ahead,
            lower_bound_minutes=est.lower_bound_minutes,
            upper_bound_minutes=est.upper_bound_minutes,
            confidence=est.confidence,
            estimated_ready_time=est.estimated_ready_time,
            doctor_inactive_warning=inactive_warning,
        )

    return VisitStatusResponse(
        visit_id=visit.id,
        status=visit.status,
        token_number=visit.token_number,
        queue_position=visit.queue_position,
        patients_ahead=patients_ahead,
        doctor_name=doctor_name,
        doctor_status=doctor_status,
        your_turn=(visit.status == VisitStatus.in_consultation),
        wait_estimate=wait_estimate,
    )


# ── Lightweight queue summary for displays (Step 2b) ──────────────


@router.get(
    "/queue/{doctor_id}/summary",
    response_model=QueueSummaryResponse,
    summary="Lightweight queue summary for waiting-room display",
)
def get_queue_summary(
    doctor_id: uuid.UUID,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
):
    """Lightweight summary for a waiting-room display or reception overview.

    Returns only: total waiting, current in-consultation token, last
    completed token. Designed to be polled frequently at low cost.

    Reads waiting count from Redis (via get_live_queue) and only hits
    Postgres for the two scalar queries (in-consultation and last-completed)
    that the Redis cache doesn't track.
    """
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {doctor_id} not found",
        )

    today = get_ist_today()

    # Waiting count: read from Redis-backed cache
    service = QueueService(db=db, redis_client=redis_client)
    queue_data = service.get_live_queue(doctor_id)
    total_waiting = len(queue_data)

    # Currently in consultation — scalar query, can't be cached in the
    # queue Redis key (which only tracks checked_in visits).
    # Fetch token_number, visit_id, patient name, and consultation_start_time
    # in one join so the doctor screen has everything it needs without a
    # second request. No extra DB queries vs. the previous version.
    in_consultation_row = (
        db.query(
            Visit.token_number,
            Visit.id,
            Patient.name,
            Visit.consultation_start_time,
        )
        .join(Patient, Patient.id == Visit.patient_id)
        .filter(Visit.doctor_id == doctor_id)
        .filter(Visit.visit_date == today)
        .filter(Visit.status == VisitStatus.in_consultation)
        .first()
    )
    in_consultation_token: int | None = (
        in_consultation_row[0] if in_consultation_row else None
    )
    in_consultation_visit_id = (
        in_consultation_row[1] if in_consultation_row else None
    )
    in_consultation_patient_name: str | None = (
        in_consultation_row[2] if in_consultation_row else None
    )
    # Serialize start_time as ISO-8601 string; frontend uses Date.parse()
    # for epoch-ms arithmetic — timezone of the parsing browser is irrelevant.
    _start_time = in_consultation_row[3] if in_consultation_row else None
    in_consultation_start_time: str | None = (
        _start_time.isoformat() if _start_time is not None else None
    )

    # Last completed — most recently ended visit by consultation_end_time
    last_completed_token: int | None = (
        db.query(Visit.token_number)
        .filter(Visit.doctor_id == doctor_id)
        .filter(Visit.visit_date == today)
        .filter(Visit.status == VisitStatus.completed)
        .order_by(Visit.consultation_end_time.desc())
        .limit(1)
        .scalar()
    )

    return QueueSummaryResponse(
        doctor_id=doctor_id,
        date=today.isoformat(),
        total_waiting=total_waiting,
        in_consultation_token=in_consultation_token,
        in_consultation_visit_id=in_consultation_visit_id,
        in_consultation_patient_name=in_consultation_patient_name,
        in_consultation_start_time=in_consultation_start_time,
        last_completed_token=last_completed_token,
    )
