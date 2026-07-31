"""
Visit API endpoints.

Visit registration (booked or walk-in). The visit is created in
'registered' status — the patient must then check in via the queue
endpoints to be assigned a token and enter the queue.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.models.visit import Visit, VisitSource
from app.schemas.visit import VisitCreate, VisitResponse
from app.services.qr_service import generate_qr_png_bytes

router = APIRouter(prefix="/visits", tags=["visits"])


@router.post(
    "",
    response_model=VisitResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_visit(payload: VisitCreate, db: Session = Depends(get_db)):
    """Register a new visit (booked or walk-in).

    For booked visits, booked_slot_time is required.
    For walk-in visits, booked_slot_time should be null.
    """
    # Validate that patient and doctor exist
    patient = db.get(Patient, payload.patient_id)
    if not patient:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Patient {payload.patient_id} not found",
        )
    doctor = db.get(Doctor, payload.doctor_id)
    if not doctor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Doctor {payload.doctor_id} not found",
        )

    # Validate booked visits have a slot time
    if payload.source == VisitSource.booked and payload.booked_slot_time is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Booked visits must include a booked_slot_time",
        )

    visit = Visit(
        patient_id=payload.patient_id,
        doctor_id=payload.doctor_id,
        source=payload.source,
        booked_slot_time=payload.booked_slot_time,
    )
    db.add(visit)
    db.commit()
    db.refresh(visit)
    return visit


@router.get("/{visit_id}", response_model=VisitResponse)
def get_visit(visit_id: uuid.UUID, db: Session = Depends(get_db)):
    """Get a visit by ID."""
    visit = db.get(Visit, visit_id)
    if not visit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visit {visit_id} not found",
        )
    return visit


@router.get(
    "/{visit_id}/qr",
    responses={200: {"content": {"image/png": {}}}},
    response_class=Response,
    summary="Get QR code PNG for a visit",
)
def get_visit_qr(visit_id: uuid.UUID, db: Session = Depends(get_db)):
    """Return the QR code as a raw PNG image (Content-Type: image/png).

    The QR encodes {FRONTEND_BASE_URL}/checkin/{visit_id}.
    Generated on-demand — never stored.
    """
    visit = db.get(Visit, visit_id)
    if not visit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Visit {visit_id} not found",
        )

    png_bytes = generate_qr_png_bytes(visit_id)
    return Response(content=png_bytes, media_type="image/png")
