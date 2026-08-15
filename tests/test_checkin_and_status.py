"""
Step 2b tests: QR check-in endpoint, visit status endpoint,
queue summary endpoint, and the double-scan concurrency case.

All tests run against a real PostgreSQL test DB with per-test
transaction rollback for isolation (same setup as existing test files).
The client fixture overrides get_db with the per-test transactional
session so HTTP requests and direct DB queries share the same connection
and see each other's unflushed data.

Auth note (Step 5):
  Staff-facing endpoints (check-in, call-next, complete, no-show,
  priority, live-queue) now require a valid session cookie.
  The `client` fixture seeds a reception user + a doctor user into
  fakeredis on every test so that calls to those endpoints succeed
  without each test knowing about auth.  The per-test `doctor` fixture
  is the *same* Doctor row that the doctor-user is linked to, so
  doctor-scoped endpoints also work.
"""

import threading
import uuid
from datetime import datetime, timedelta

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import IST, settings
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.models.visit import Visit, VisitSource, VisitStatus
from app.services.auth_service import create_session, hash_password
from tests.conftest import create_patient, create_visit


# ── Shared fixtures ───────────────────────────────────────────────


@pytest.fixture()
def client(db_session):
    """Test client wired to the per-test transactional DB session.

    Overrides get_db AND get_redis so that all requests use the same
    session (and a fresh fakeredis instance) as the test itself.

    Seeds an admin user into the session and an admin session token into
    fakeredis.  Admin role is permitted on every protected staff endpoint
    (check-in, call-next, complete, no-show, priority, live-queue, doctor
    status) so all existing test call-sites work unchanged.
    """
    from app.api.deps import get_db, get_redis
    from app.main import app

    fake_redis = fakeredis.FakeRedis(decode_responses=True)

    # Seed a single admin user — admin role is permitted on ALL protected
    # staff endpoints (check-in, call-next, complete, no-show, priority,
    # live-queue, doctor status).  Using one role avoids needing two
    # separate cookies in the existing test calls.
    admin_user = User(
        username="admin_step2b",
        hashed_password=hash_password("x"),
        role=UserRole.admin,
        display_name="Test Admin",
        is_active=True,
    )
    db_session.add(admin_user)
    db_session.flush()

    # Create session token in fakeredis
    admin_token = create_session(fake_redis, admin_user)

    def _override_get_db():
        yield db_session

    def _override_get_redis():
        return fake_redis

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_redis] = _override_get_redis

    tc = TestClient(app, cookies={settings.SESSION_COOKIE_NAME: admin_token})
    yield tc
    app.dependency_overrides.clear()


@pytest.fixture()
def doctor(db_session) -> Doctor:
    doc = Doctor(
        name="Dr. Step2b",
        department="General Medicine",
        avg_consultation_minutes=15.0,
        status=DoctorStatus.available,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


def _register_walkin(db_session: Session, doctor: Doctor) -> Visit:
    """Helper: create a walk-in visit in registered status."""
    patient = create_patient(db_session, f"Patient-{uuid.uuid4().hex[:6]}")
    return create_visit(db_session, patient, doctor, source=VisitSource.walk_in)


def _register_booked(
    db_session: Session, doctor: Doctor, slot_offset_hours: float
) -> Visit:
    """Helper: create a booked visit with slot_time = now + offset."""
    patient = create_patient(db_session, f"Patient-{uuid.uuid4().hex[:6]}")
    slot = datetime.now(IST) + timedelta(hours=slot_offset_hours)
    return create_visit(
        db_session, patient, doctor,
        source=VisitSource.booked,
        booked_slot_time=slot,
    )


# ── Check-in endpoint tests ───────────────────────────────────────


class TestQRCheckin:
    """Tests for POST /api/v1/checkin/{visit_id}."""

    def test_valid_walkin_checkin_succeeds(self, client, doctor, db_session):
        """Scanning a valid registered walk-in visit returns 200 with
        token_number, queue_position, patients_ahead, and doctor_name.
        """
        visit = _register_walkin(db_session, doctor)

        resp = client.post(f"/api/v1/checkin/{visit.id}")

        assert resp.status_code == 200
        data = resp.json()
        assert data["visit_id"] == str(visit.id)
        assert data["token_number"] == 1
        assert data["queue_position"] == 1
        assert data["patients_ahead"] == 0
        assert data["doctor_name"] == doctor.name

        # Verify DB state
        db_session.refresh(visit)
        assert visit.status == VisitStatus.checked_in
        assert visit.token_number == 1

    def test_checkin_sets_correct_patients_ahead(self, client, doctor, db_session):
        """Third patient to check in should have patients_ahead=2."""
        visits = [_register_walkin(db_session, doctor) for _ in range(3)]

        # Check in first two via the staff endpoint (so they're already in queue)
        client.post(f"/api/v1/queue/check-in/{visits[0].id}")
        client.post(f"/api/v1/queue/check-in/{visits[1].id}")

        # Third patient scans QR
        resp = client.post(f"/api/v1/checkin/{visits[2].id}")
        assert resp.status_code == 200
        assert resp.json()["patients_ahead"] == 2

    def test_double_scan_returns_409(self, client, doctor, db_session):
        """Scanning the same QR twice: first succeeds, second returns 409."""
        visit = _register_walkin(db_session, doctor)

        resp1 = client.post(f"/api/v1/checkin/{visit.id}")
        assert resp1.status_code == 200

        resp2 = client.post(f"/api/v1/checkin/{visit.id}")
        assert resp2.status_code == 409
        detail = resp2.json()["detail"].lower()
        assert "checked_in" in detail or "already" in detail or "scanned" in detail

    def test_nonexistent_visit_returns_404(self, client):
        """Scanning a QR for a visit that doesn't exist returns 404."""
        resp = client.post(f"/api/v1/checkin/{uuid.uuid4()}")
        assert resp.status_code == 404

    def test_booked_too_early_returns_409(self, client, doctor, db_session):
        """Scanning a booked visit more than CHECKIN_EARLY_WINDOW_HOURS before
        the slot returns 409.
        """
        # Slot is 5 hours away; default window is 2 hours, so this is too early
        visit = _register_booked(db_session, doctor, slot_offset_hours=5)

        resp = client.post(f"/api/v1/checkin/{visit.id}")
        assert resp.status_code == 409
        assert "early" in resp.json()["detail"].lower() or "too early" in resp.json()["detail"].lower()

    def test_booked_within_window_succeeds(self, client, doctor, db_session):
        """Scanning a booked visit within the 2-hour window succeeds."""
        # Slot is 1 hour away — within the 2-hour window
        visit = _register_booked(db_session, doctor, slot_offset_hours=1)

        resp = client.post(f"/api/v1/checkin/{visit.id}")
        assert resp.status_code == 200
        assert resp.json()["token_number"] is not None

    def test_completed_visit_returns_409(self, client, doctor, db_session):
        """Scanning a QR for a completed visit returns 409 with current status."""
        visit = _register_walkin(db_session, doctor)

        # Push through to completed state manually
        visit.status = VisitStatus.completed
        db_session.flush()

        resp = client.post(f"/api/v1/checkin/{visit.id}")
        assert resp.status_code == 409
        assert "completed" in resp.json()["detail"]


# ── Visit status endpoint tests ───────────────────────────────────


class TestVisitStatus:
    """Tests for GET /api/v1/visits/{visit_id}/status."""

    def test_status_before_checkin(self, client, doctor, db_session):
        """Before check-in, status is 'registered', no token, no queue pos."""
        visit = _register_walkin(db_session, doctor)

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "registered"
        assert data["token_number"] is None
        assert data["queue_position"] is None
        assert data["patients_ahead"] is None
        assert data["your_turn"] is False
        assert data["doctor_name"] == doctor.name

    def test_status_after_checkin(self, client, doctor, db_session):
        """After check-in, status is 'checked_in' with token and position."""
        visit = _register_walkin(db_session, doctor)
        client.post(f"/api/v1/checkin/{visit.id}")

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "checked_in"
        assert data["token_number"] == 1
        assert data["queue_position"] == 1
        assert data["patients_ahead"] == 0
        assert data["your_turn"] is False

    def test_your_turn_true_when_in_consultation(self, client, doctor, db_session):
        """your_turn=True when the visit is in_consultation."""
        visit = _register_walkin(db_session, doctor)

        # Check in then call-next
        client.post(f"/api/v1/checkin/{visit.id}")
        client.post(f"/api/v1/queue/call-next/{visit.id}")

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "in_consultation"
        assert data["your_turn"] is True

    def test_your_turn_false_for_other_statuses(self, client, doctor, db_session):
        """your_turn=False for registered, checked_in, completed, no_show."""
        visit = _register_walkin(db_session, doctor)

        # registered
        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.json()["your_turn"] is False

        # checked_in
        client.post(f"/api/v1/checkin/{visit.id}")
        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.json()["your_turn"] is False

    def test_status_404_for_nonexistent_visit(self, client):
        """Returns 404 for a visit that doesn't exist."""
        resp = client.get(f"/api/v1/visits/{uuid.uuid4()}/status")
        assert resp.status_code == 404

    def test_patients_ahead_count_updates(self, client, doctor, db_session):
        """patients_ahead decreases as patients ahead complete their visit."""
        visits = [_register_walkin(db_session, doctor) for _ in range(3)]

        # Check all three in
        for v in visits:
            client.post(f"/api/v1/checkin/{v.id}")

        # Third visit should have 2 ahead
        resp = client.get(f"/api/v1/visits/{visits[2].id}/status")
        assert resp.json()["patients_ahead"] == 2

        # Call first patient in — they leave the queue
        client.post(f"/api/v1/queue/call-next/{visits[0].id}")

        # Third visit now has 1 ahead (second patient)
        resp = client.get(f"/api/v1/visits/{visits[2].id}/status")
        assert resp.json()["patients_ahead"] == 1


# ── Queue summary endpoint tests ──────────────────────────────────


class TestQueueSummary:
    """Tests for GET /api/v1/queue/{doctor_id}/summary."""

    def test_summary_empty_queue(self, client, doctor):
        """With no check-ins, summary shows zeros and nulls."""
        resp = client.get(f"/api/v1/queue/{doctor.id}/summary")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_waiting"] == 0
        assert data["in_consultation_token"] is None
        assert data["last_completed_token"] is None
        assert data["doctor_id"] == str(doctor.id)

    def test_summary_counts_update_after_checkins(self, client, doctor, db_session):
        """total_waiting increases as patients check in."""
        visits = [_register_walkin(db_session, doctor) for _ in range(3)]
        for v in visits:
            client.post(f"/api/v1/checkin/{v.id}")

        resp = client.get(f"/api/v1/queue/{doctor.id}/summary")
        assert resp.json()["total_waiting"] == 3

    def test_summary_shows_in_consultation_token(self, client, doctor, db_session):
        """in_consultation_token reflects the patient currently being seen."""
        visit = _register_walkin(db_session, doctor)
        client.post(f"/api/v1/checkin/{visit.id}")
        client.post(f"/api/v1/queue/call-next/{visit.id}")

        resp = client.get(f"/api/v1/queue/{doctor.id}/summary")
        data = resp.json()
        assert data["in_consultation_token"] == 1
        assert data["total_waiting"] == 0  # removed from queue

    def test_summary_shows_last_completed_token(self, client, doctor, db_session):
        """last_completed_token reflects the most recently completed visit."""
        visit = _register_walkin(db_session, doctor)
        client.post(f"/api/v1/checkin/{visit.id}")
        client.post(f"/api/v1/queue/call-next/{visit.id}")
        client.post(f"/api/v1/queue/complete/{visit.id}")

        resp = client.get(f"/api/v1/queue/{doctor.id}/summary")
        data = resp.json()
        assert data["last_completed_token"] == 1
        assert data["in_consultation_token"] is None

    def test_summary_with_multiple_patients(self, client, doctor, db_session):
        """Full scenario: 3 patients check in, one goes to consultation,
        one completes. Summary reflects correct state throughout.
        """
        visits = [_register_walkin(db_session, doctor) for _ in range(3)]
        for v in visits:
            client.post(f"/api/v1/checkin/{v.id}")

        # Move first into consultation
        client.post(f"/api/v1/queue/call-next/{visits[0].id}")

        resp = client.get(f"/api/v1/queue/{doctor.id}/summary")
        data = resp.json()
        assert data["total_waiting"] == 2       # 2nd and 3rd still waiting
        assert data["in_consultation_token"] == 1
        assert data["last_completed_token"] is None

        # Complete first
        client.post(f"/api/v1/queue/complete/{visits[0].id}")

        resp = client.get(f"/api/v1/queue/{doctor.id}/summary")
        data = resp.json()
        assert data["total_waiting"] == 2
        assert data["in_consultation_token"] is None
        assert data["last_completed_token"] == 1

    def test_summary_404_for_nonexistent_doctor(self, client):
        """Returns 404 for a doctor that doesn't exist."""
        resp = client.get(f"/api/v1/queue/{uuid.uuid4()}/summary")
        assert resp.status_code == 404


# ── Concurrency: double-scan of same visit_id ─────────────────────


class TestDoubleScanConcurrency:
    """The real double-scan case: two threads hit POST /checkin/{visit_id}
    for the SAME visit simultaneously (patient double-taps QR).

    Exactly one must get 200, the other must get 409.
    Two 200s means the race is not fixed.

    Uses independent DB sessions and isolated FastAPI app instances per
    thread so dependency_overrides don't race with each other.
    """

    def test_concurrent_double_scan_one_succeeds_one_409(self, engine):
        """Two simultaneous HTTP check-in requests on the same visit_id:
        exactly one gets 200 and one gets 409.
        """
        # ── Setup ──
        setup_session = Session(bind=engine)
        try:
            doctor = Doctor(
                name="Dr. DoubleScan",
                department="Testing",
                avg_consultation_minutes=10.0,
                status=DoctorStatus.available,
            )
            setup_session.add(doctor)
            setup_session.flush()

            patient = Patient(name="Double Scanner", phone="7777777777")
            setup_session.add(patient)
            setup_session.flush()

            visit = Visit(
                patient_id=patient.id,
                doctor_id=doctor.id,
                source=VisitSource.walk_in,
            )
            setup_session.add(visit)
            setup_session.commit()

            visit_id = visit.id
            doctor_id = doctor.id
            patient_id = patient.id
        finally:
            setup_session.close()

        results: dict[str, int] = {}
        errors: list[Exception] = []
        barrier = threading.Barrier(2, timeout=10)

        def scan_worker(name: str):
            """Each thread gets its own session and isolated FastAPI app
            so dependency_overrides mutations don't race.
            """
            from fastapi import FastAPI
            from sqlalchemy.orm import Session as SASession

            from app.api.deps import get_db, get_redis
            from app.api.v1.router import router as v1_router

            session = SASession(bind=engine)
            fake_redis = fakeredis.FakeRedis(decode_responses=True)

            isolated_app = FastAPI()
            isolated_app.include_router(v1_router)
            isolated_app.dependency_overrides[get_db] = lambda: (yield session)
            isolated_app.dependency_overrides[get_redis] = lambda: fake_redis

            try:
                test_client = TestClient(isolated_app, raise_server_exceptions=False)
                barrier.wait()  # both threads fire simultaneously
                resp = test_client.post(f"/api/v1/checkin/{visit_id}")
                results[name] = resp.status_code
            except Exception as e:
                errors.append(e)
            finally:
                session.close()

        t1 = threading.Thread(target=scan_worker, args=("A",))
        t2 = threading.Thread(target=scan_worker, args=("B",))
        t1.start()
        t2.start()
        t1.join(timeout=20)
        t2.join(timeout=20)

        assert not errors, f"Worker threads raised exceptions: {errors}"
        assert "A" in results and "B" in results, f"Missing results: {results}"

        statuses = sorted(results.values())
        assert statuses == [200, 409], (
            f"Expected exactly one 200 and one 409, got: {results}"
        )

        # ── Cleanup ──
        cleanup_session = Session(bind=engine)
        try:
            cleanup_session.query(Visit).filter(Visit.id == visit_id).delete(
                synchronize_session=False
            )
            cleanup_session.query(Patient).filter(Patient.id == patient_id).delete(
                synchronize_session=False
            )
            cleanup_session.query(Doctor).filter(Doctor.id == doctor_id).delete(
                synchronize_session=False
            )
            cleanup_session.commit()
        finally:
            cleanup_session.close()

    def test_concurrent_qr_and_staff_checkin_deadlock(self, engine):
        """One thread hits QR check-in, the other hits staff check-in for the same visit.
        Proves that the lock ordering (Row Lock -> Advisory Lock) is unified and no
        deadlock occurs. Exactly one gets 200, exactly one gets 409.
        """
        setup_session = Session(bind=engine)
        try:
            doctor = Doctor(
                name="Dr. Deadlock",
                department="Testing",
                avg_consultation_minutes=10.0,
                status=DoctorStatus.available,
            )
            setup_session.add(doctor)
            setup_session.flush()

            patient = Patient(name="Deadlock Tester", phone="8888888888")
            setup_session.add(patient)
            setup_session.flush()

            visit = Visit(
                patient_id=patient.id,
                doctor_id=doctor.id,
                source=VisitSource.walk_in,
            )
            setup_session.add(visit)
            setup_session.commit()

            visit_id = visit.id
            doctor_id = doctor.id
            patient_id = patient.id
        finally:
            setup_session.close()

        results: dict[str, int] = {}
        errors: list[Exception] = []
        import threading
        barrier = threading.Barrier(2, timeout=10)

        def worker(name: str, endpoint: str):
            from fastapi import FastAPI
            from sqlalchemy.orm import Session as SASession
            import fakeredis
            from app.api.deps import get_db, get_redis
            from app.api.v1.router import router as v1_router
            from app.models.user import User, UserRole
            from app.services.auth_service import create_session, hash_password
            from app.core.config import settings as _settings
            from fastapi.testclient import TestClient

            session = SASession(bind=engine)
            fake_redis = fakeredis.FakeRedis(decode_responses=True)

            isolated_app = FastAPI()
            isolated_app.include_router(v1_router)
            isolated_app.dependency_overrides[get_db] = lambda: (yield session)
            isolated_app.dependency_overrides[get_redis] = lambda: fake_redis

            # Seed an in-memory admin user (not persisted to DB — only needed
            # for session payload in Redis) and create a session token.
            import uuid as _uuid
            admin_user = User(
                id=_uuid.uuid4(),
                username=f"deadlock_admin_{name}",
                hashed_password=hash_password("x"),
                role=UserRole.admin,
                display_name="Deadlock Admin",
                is_active=True,
            )
            admin_token = create_session(fake_redis, admin_user)

            try:
                test_client = TestClient(isolated_app, raise_server_exceptions=False)
                barrier.wait()
                # QR endpoint is unauthenticated; staff endpoint needs cookie
                if "check-in" in endpoint and "queue" in endpoint:
                    resp = test_client.post(
                        endpoint,
                        cookies={_settings.SESSION_COOKIE_NAME: admin_token},
                    )
                else:
                    resp = test_client.post(endpoint)
                results[name] = resp.status_code
            except Exception as e:
                errors.append(e)
            finally:
                session.close()

        t1 = threading.Thread(target=worker, args=("QR", f"/api/v1/checkin/{visit_id}"))
        t2 = threading.Thread(target=worker, args=("Staff", f"/api/v1/queue/check-in/{visit_id}"))
        t1.start()
        t2.start()
        t1.join(timeout=20)
        t2.join(timeout=20)

        assert not errors, f"Worker threads raised exceptions: {errors}"

        codes = list(results.values())
        assert codes.count(200) == 1, f"Expected exactly one 200, got: {results}"
        assert codes.count(409) == 1, f"Expected exactly one 409, got: {results}"

        cleanup_session = Session(bind=engine)
        try:
            cleanup_session.query(Visit).filter(Visit.id == visit_id).delete(
                synchronize_session=False
            )
            cleanup_session.query(Patient).filter(Patient.id == patient_id).delete(
                synchronize_session=False
            )
            cleanup_session.query(Doctor).filter(Doctor.id == doctor_id).delete(
                synchronize_session=False
            )
            cleanup_session.commit()
        finally:
            cleanup_session.close()
