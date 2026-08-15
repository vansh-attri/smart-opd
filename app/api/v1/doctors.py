"""
Doctor API endpoints.

CRUD operations for doctors. No auth in this step — endpoints are open,
but structured so auth middleware can be added later without a rewrite.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.auth_deps import SessionUser, require_auth
from app.api.deps import get_db
from app.models.doctor import Doctor
from app.schemas.doctor import DoctorCreate, DoctorResponse, DoctorStatusUpdate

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

    Valid values: available, in_consultation, on_break, off_duty.
    Returns 404 if the doctor doesn't exist.
    Requires: any authenticated staff role.
    (Reception sets doctor status manually; doctors set their own.)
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
