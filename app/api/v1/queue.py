"""
Queue operation API endpoints.

These endpoints wrap the QueueService methods and handle HTTP-specific
concerns: status codes, error mapping (ValueError → 404/409), and
response serialization. All business logic lives in queue_service.py.
"""

import uuid

import redis
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_redis
from app.models.doctor import Doctor
from app.schemas.queue import LiveQueueResponse, QueueEntry
from app.schemas.visit import SetPriorityRequest, VisitResponse
from app.services.queue_service import QueueService

router = APIRouter(prefix="/queue", tags=["queue"])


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


@router.post("/check-in/{visit_id}", response_model=VisitResponse)
def check_in(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
):
    """Check in a patient: assign token and enter the queue.

    The visit must be in 'registered' status.
    Returns 404 if visit doesn't exist, 409 if already checked in.
    """
    try:
        visit = service.mark_checked_in(visit_id)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.post("/call-next/{visit_id}", response_model=VisitResponse)
def call_next(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
):
    """Move a patient from queue into consultation.

    The visit must be in 'checked_in' status.
    Returns 404 if visit doesn't exist, 409 if not in queue.
    """
    try:
        visit = service.mark_in_consultation(visit_id)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.post("/complete/{visit_id}", response_model=VisitResponse)
def complete(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
):
    """Mark a consultation as completed.

    Records consultation history and updates doctor's average.
    The visit must be in 'in_consultation' status.
    Returns 404 if visit doesn't exist, 409 if not in consultation.
    """
    try:
        visit = service.mark_completed(visit_id)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.post("/no-show/{visit_id}", response_model=VisitResponse)
def no_show(
    visit_id: uuid.UUID,
    service: QueueService = Depends(_get_queue_service),
):
    """Mark a patient as no-show.

    Removes them from the queue and recalculates positions.
    The visit must be in 'checked_in' status.
    Returns 404 if visit doesn't exist, 409 if not in queue.
    """
    try:
        visit = service.mark_no_show(visit_id)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.patch("/priority/{visit_id}", response_model=VisitResponse)
def set_priority(
    visit_id: uuid.UUID,
    payload: SetPriorityRequest,
    service: QueueService = Depends(_get_queue_service),
):
    """Set or clear the priority flag on a visit.

    Triggers queue recalculation if the visit is in the active queue.
    Returns 404 if visit doesn't exist.
    """
    try:
        visit = service.set_priority(visit_id, payload.priority)
    except ValueError as e:
        raise _handle_value_error(e)
    return visit


@router.get("/{doctor_id}", response_model=LiveQueueResponse)
def get_live_queue(
    doctor_id: uuid.UUID,
    db: Session = Depends(get_db),
    redis_client: redis.Redis = Depends(get_redis),
):
    """Get the live queue for a doctor.

    Reads from Redis (fast path), falls back to DB on cache miss.
    Returns 404 if doctor doesn't exist.
    """
    doctor = db.get(Doctor, doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {doctor_id} not found",
        )

    service = QueueService(db=db, redis_client=redis_client)
    queue_data = service.get_live_queue(doctor_id)

    from app.core.config import get_ist_today

    return LiveQueueResponse(
        doctor_id=doctor_id,
        date=get_ist_today().isoformat(),
        queue=[QueueEntry(**entry) for entry in queue_data],
        total_waiting=len(queue_data),
    )
