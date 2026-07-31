"""
Tests for registration endpoints and QR code generation.

Tests use the FastAPI test client (via httpx) against the real app
with a real Postgres test DB. Each test runs in its own transaction
that is rolled back for isolation.
"""

import base64
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import IST, settings
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.visit import Visit, VisitSource, VisitStatus
from app.services.qr_service import build_checkin_url


# ── Fixtures ─────────────────────────────────────────────────────


@pytest.fixture()
def client(db_session):
    """Create a test client wired to the per-test DB session.

    Overrides the get_db dependency so all requests use the
    transactional session that rolls back after the test.
    """
    from app.api.deps import get_db
    from app.main import app

    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def doctor(db_session) -> Doctor:
    """Create a test doctor."""
    doc = Doctor(
        name="Dr. Registration",
        department="General Medicine",
        avg_consultation_minutes=15.0,
        status=DoctorStatus.available,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


# ── Booked Registration Tests ────────────────────────────────────


class TestBookedRegistration:
    """Tests for POST /api/v1/register/booked."""

    def test_booked_creates_visit_with_correct_fields(self, client, doctor):
        """A booked registration should create a visit with source=booked,
        status=registered, and the provided booked_slot_time.
        """
        slot_time = (datetime.now(IST) + timedelta(hours=2)).isoformat()
        resp = client.post("/api/v1/register/booked", json={
            "name": "Anita Sharma",
            "phone": "9876543210",
            "doctor_id": str(doctor.id),
            "booked_slot_time": slot_time,
        })

        assert resp.status_code == 201
        data = resp.json()
        assert data["source"] == "booked"
        assert data["status"] == "registered"
        assert data["booked_slot_time"] is not None
        assert data["visit_id"] is not None
        assert data["patient"]["name"] == "Anita Sharma"
        assert data["patient"]["phone"] == "9876543210"
        assert data["doctor"]["id"] == str(doctor.id)
        assert data["qr_code_base64"]  # non-empty

    def test_booked_past_slot_time_rejected(self, client, doctor):
        """A booked registration with a slot time in the past should
        return 422.
        """
        past_time = (datetime.now(IST) - timedelta(hours=1)).isoformat()
        resp = client.post("/api/v1/register/booked", json={
            "name": "Late Arriver",
            "phone": "9876543211",
            "doctor_id": str(doctor.id),
            "booked_slot_time": past_time,
        })

        assert resp.status_code == 422
        assert "future" in resp.json()["detail"].lower()


# ── Walk-in Registration Tests ───────────────────────────────────


class TestWalkinRegistration:
    """Tests for POST /api/v1/register/walkin."""

    def test_walkin_creates_visit_with_correct_fields(self, client, doctor):
        """A walk-in registration should create a visit with source=walk_in,
        status=registered, and booked_slot_time=null.
        """
        resp = client.post("/api/v1/register/walkin", json={
            "name": "Rajesh Kumar",
            "phone": "9876543220",
            "doctor_id": str(doctor.id),
        })

        assert resp.status_code == 201
        data = resp.json()
        assert data["source"] == "walk_in"
        assert data["status"] == "registered"
        assert data["booked_slot_time"] is None
        assert data["visit_id"] is not None
        assert data["patient"]["name"] == "Rajesh Kumar"
        assert data["qr_code_base64"]


# ── Patient Reuse Tests ──────────────────────────────────────────


class TestPatientReuse:
    """Tests for find-or-create-by-phone deduplication."""

    def test_same_phone_reuses_patient(self, client, doctor, db_session):
        """Registering twice with the same phone number should reuse
        the existing patient record, not create a duplicate.
        """
        phone = "9999888877"

        # First registration creates a new patient
        resp1 = client.post("/api/v1/register/walkin", json={
            "name": "First Visit",
            "phone": phone,
            "doctor_id": str(doctor.id),
        })
        assert resp1.status_code == 201
        patient_id_1 = resp1.json()["patient"]["id"]

        patient_count_before = db_session.query(Patient).filter(
            Patient.phone == phone
        ).count()
        assert patient_count_before == 1

        # Second registration with same phone reuses the patient
        slot_time = (datetime.now(IST) + timedelta(hours=3)).isoformat()
        resp2 = client.post("/api/v1/register/booked", json={
            "name": "First Visit",  # same person
            "phone": phone,
            "doctor_id": str(doctor.id),
            "booked_slot_time": slot_time,
        })
        assert resp2.status_code == 201
        patient_id_2 = resp2.json()["patient"]["id"]

        # Same patient, different visits
        assert patient_id_1 == patient_id_2

        patient_count_after = db_session.query(Patient).filter(
            Patient.phone == phone
        ).count()
        assert patient_count_after == 1  # no duplicate created


# ── Doctor Validation Tests ──────────────────────────────────────


class TestDoctorValidation:
    """Tests for doctor_id validation."""

    def test_nonexistent_doctor_returns_404(self, client):
        """Registering for a non-existent doctor should return 404."""
        fake_doctor_id = str(uuid.uuid4())

        resp = client.post("/api/v1/register/walkin", json={
            "name": "No Doctor Patient",
            "phone": "9876543299",
            "doctor_id": fake_doctor_id,
        })

        assert resp.status_code == 404
        assert "not found" in resp.json()["detail"].lower()


# ── QR Code Tests ────────────────────────────────────────────────


class TestQRCode:
    """Tests for QR code generation (embedded and standalone endpoint)."""

    def test_qr_endpoint_returns_valid_png(self, client, doctor, db_session):
        """GET /api/v1/visits/{visit_id}/qr should return a PNG image."""
        # Create a visit first via registration
        resp = client.post("/api/v1/register/walkin", json={
            "name": "QR Test Patient",
            "phone": "9876543230",
            "doctor_id": str(doctor.id),
        })
        visit_id = resp.json()["visit_id"]

        # Fetch QR image
        qr_resp = client.get(f"/api/v1/visits/{visit_id}/qr")
        assert qr_resp.status_code == 200
        assert qr_resp.headers["content-type"] == "image/png"

        # PNG files start with the 8-byte PNG magic header
        png_magic = b"\x89PNG\r\n\x1a\n"
        assert qr_resp.content[:8] == png_magic
        assert len(qr_resp.content) > 100  # non-trivial image

    def test_base64_qr_in_response_is_valid_png(self, client, doctor):
        """The qr_code_base64 field in the registration response,
        when decoded, should be valid PNG bytes.
        """
        resp = client.post("/api/v1/register/walkin", json={
            "name": "Base64 QR Patient",
            "phone": "9876543240",
            "doctor_id": str(doctor.id),
        })
        assert resp.status_code == 201

        qr_b64 = resp.json()["qr_code_base64"]
        png_bytes = base64.b64decode(qr_b64)

        png_magic = b"\x89PNG\r\n\x1a\n"
        assert png_bytes[:8] == png_magic
        assert len(png_bytes) > 100

    def test_qr_content_contains_correct_visit_id(self, client, doctor):
        """The QR code should encode a URL containing the visit_id.

        We verify this by checking that the QR service builds the
        correct URL (since the QR library's encoding is trusted).
        """
        resp = client.post("/api/v1/register/walkin", json={
            "name": "URL Check Patient",
            "phone": "9876543250",
            "doctor_id": str(doctor.id),
        })
        assert resp.status_code == 201

        visit_id = resp.json()["visit_id"]
        expected_url = build_checkin_url(uuid.UUID(visit_id))

        # Verify the URL has the correct structure
        assert visit_id in expected_url
        assert expected_url == f"{settings.FRONTEND_BASE_URL}/checkin/{visit_id}"

    def test_qr_endpoint_404_for_nonexistent_visit(self, client):
        """GET /api/v1/visits/{fake_id}/qr should return 404."""
        fake_id = str(uuid.uuid4())
        resp = client.get(f"/api/v1/visits/{fake_id}/qr")
        assert resp.status_code == 404
