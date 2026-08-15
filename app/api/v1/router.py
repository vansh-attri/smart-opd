"""
V1 API router — aggregates all sub-routers under /api/v1.
"""

from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.doctors import router as doctors_router
from app.api.v1.patients import router as patients_router
from app.api.v1.queue import router as queue_router
from app.api.v1.registration import router as registration_router
from app.api.v1.visits import router as visits_router

router = APIRouter(prefix="/api/v1")

router.include_router(auth_router)
router.include_router(doctors_router)
router.include_router(patients_router)
router.include_router(visits_router)
router.include_router(queue_router)
router.include_router(registration_router)

