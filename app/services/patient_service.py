"""
Patient Service — shared patient lookup-or-create logic.

The single find_or_create_by_phone function is used by both the booked
and walk-in registration endpoints to avoid duplicate patients.
"""

from sqlalchemy.orm import Session

from app.models.patient import Patient


def find_or_create_by_phone(
    db: Session,
    *,
    phone: str,
    name: str,
    email: str | None = None,
) -> tuple[Patient, bool]:
    """Look up a patient by phone number; create if not found.

    Returns a (patient, created) tuple where `created` is True if a new
    patient row was inserted and False if an existing one was reused.

    The caller is responsible for committing the transaction.
    """
    patient = db.query(Patient).filter(Patient.phone == phone).first()
    if patient:
        return patient, False

    patient = Patient(name=name, phone=phone, email=email)
    db.add(patient)
    db.flush()  # assign ID without committing
    return patient, True
