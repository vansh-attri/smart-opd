"""Models package — imports all models so Alembic and Base.metadata see them."""

from app.models.base import Base
from app.models.consultation_history import ConsultationHistory
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.models.visit import Visit, VisitSource, VisitStatus

__all__ = [
    "Base",
    "ConsultationHistory",
    "Doctor",
    "DoctorStatus",
    "Patient",
    "User",
    "UserRole",
    "Visit",
    "VisitSource",
    "VisitStatus",
]
