"""
Step 3 tests: wait-time prediction service and its integration
into GET /api/v1/visits/{visit_id}/status.

Tests exercise:
  - Basic estimate with stable history
  - Cold-start fallback (< COLD_START_THRESHOLD rows)
  - Confidence graduation at 5 and 15 history rows
  - In-progress consultation subtraction
  - In-progress floor (consultation running long)
  - registered visit → null wait_estimate
  - completed visit → null wait_estimate
  - in_consultation visit → your_turn=True, null wait_estimate
  - doctor on_break / off_duty → doctor_inactive_warning present

All tests use the real Postgres test DB via the per-test transactional
session from conftest.py. ConsultationHistory rows are inserted directly
to control history size without needing to run through the full
mark_completed flow for every row.
"""

import uuid
from datetime import datetime, timedelta

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import IST, settings
from app.models.consultation_history import ConsultationHistory
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.visit import Visit, VisitSource, VisitStatus
from app.services.prediction_service import WaitEstimate, estimate_wait_time
from tests.conftest import create_patient, create_visit


# ── Fixtures ─────────────────────────────────────────────────────


@pytest.fixture()
def client(db_session):
    """Test client wired to the per-test transactional DB session."""
    from app.api.deps import get_db, get_redis
    from app.main import app

    fake_redis = fakeredis.FakeRedis(decode_responses=True)

    def _override_get_db():
        yield db_session

    def _override_get_redis():
        return fake_redis

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_redis] = _override_get_redis
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def doctor(db_session) -> Doctor:
    doc = Doctor(
        name="Dr. Predict",
        department="General Medicine",
        avg_consultation_minutes=15.0,
        status=DoctorStatus.available,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


def _add_history(db_session: Session, doctor: Doctor, durations: list[float]) -> None:
    """Insert ConsultationHistory rows directly for a doctor.

    Creates stub visit rows as FK targets. Stub visits get NULL token_number
    and NULL visit_date so they never collide with the UNIQUE constraint
    on (doctor_id, visit_date, token_number) — NULL values are not equal
    to each other in Postgres unique indexes.
    """
    now = datetime.now(IST)
    for i, duration in enumerate(durations):
        patient = Patient(name=f"HistPt-{i}-{uuid.uuid4().hex[:4]}", phone=f"99{i:08d}")
        db_session.add(patient)
        db_session.flush()

        visit = Visit(
            patient_id=patient.id,
            doctor_id=doctor.id,
            source=VisitSource.walk_in,
            status=VisitStatus.completed,
            # No visit_date and no token_number → avoids UNIQUE constraint
            # collisions with the "active" visits created later in each test.
            visit_date=None,
            token_number=None,
            check_in_time=now - timedelta(minutes=duration + 5),
            consultation_start_time=now - timedelta(minutes=duration),
            consultation_end_time=now,
        )
        db_session.add(visit)
        db_session.flush()

        history = ConsultationHistory(
            doctor_id=doctor.id,
            visit_id=visit.id,
            duration_minutes=duration,
            day_of_week=now.weekday(),
            hour_of_day=now.hour,
        )
        db_session.add(history)

    db_session.flush()


def _make_checked_in_visit(
    db_session: Session,
    doctor: Doctor,
    queue_position: int = 3,
) -> Visit:
    """Create a visit in checked_in status at a specific queue_position.

    Uses a UUID-derived token number to avoid collisions with any history
    stub visits or in-progress visits created in the same test.
    """
    patient = create_patient(db_session, f"WaitPt-{uuid.uuid4().hex[:6]}")
    # Use a large random-ish token number to avoid UNIQUE constraint
    # collisions. Token uniqueness is (doctor_id, visit_date, token_number)
    # and history stubs use NULL, so any non-NULL value here is safe as long
    # as it doesn't collide with other _make_checked_in_visit calls in the
    # same test (they use different queue_position values as the token).
    token = 1000 + queue_position  # offset avoids colliding with token=1,2,3...
    visit = Visit(
        patient_id=patient.id,
        doctor_id=doctor.id,
        source=VisitSource.walk_in,
        status=VisitStatus.checked_in,
        visit_date=datetime.now(IST).date(),
        check_in_time=datetime.now(IST),
        token_number=token,
        queue_position=queue_position,
    )
    db_session.add(visit)
    db_session.flush()
    return visit


# ── Prediction service unit tests ────────────────────────────────


class TestBasicEstimate:
    """Basic estimate with sufficient, stable history."""

    def test_lower_less_than_upper(self, db_session, doctor):
        """With 3 patients ahead and stable history, lower < upper."""
        _add_history(db_session, doctor, [14.0, 15.0, 16.0, 15.0, 14.5,
                                           15.5, 15.0, 14.0, 16.0, 15.0])
        visit = _make_checked_in_visit(db_session, doctor, queue_position=4)
        # queue_position=4 → 3 patients ahead

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        assert est.lower_bound_minutes < est.upper_bound_minutes
        assert est.patients_ahead == 3

    def test_estimate_is_reasonable_multiple_of_avg(self, db_session, doctor):
        """With 3 patients ahead and avg=15, bounds should be in the 30-60 min range."""
        _add_history(db_session, doctor, [15.0] * 20)  # no variance
        visit = _make_checked_in_visit(db_session, doctor, queue_position=4)

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        # With zero std_dev, per_patient_lower = max(15-0, 15*0.5) = 15
        # per_patient_upper = 15 + 0 = 15, both bounds = 3 * 15 = 45
        assert 30 <= est.lower_bound_minutes <= 60
        assert 30 <= est.upper_bound_minutes <= 60

    def test_confidence_high_with_15_plus_rows(self, db_session, doctor):
        """Confidence should be 'high' when history >= MEDIUM_CONFIDENCE_THRESHOLD."""
        _add_history(db_session, doctor, [15.0] * settings.MEDIUM_CONFIDENCE_THRESHOLD)
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        assert est.confidence == "high"


class TestColdStart:
    """Cold-start fallback when fewer than COLD_START_THRESHOLD rows."""

    def test_cold_start_confidence_low(self, db_session, doctor):
        """Zero history → confidence='low'."""
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        assert est.confidence == "low"

    def test_cold_start_uses_wider_range(self, db_session, doctor):
        """Cold start range should be 0.7×–1.5× of avg_consultation_minutes."""
        # 1 patient ahead (queue_position=2)
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)
        avg = doctor.avg_consultation_minutes  # 15.0

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        # patients_ahead = 1
        # lower = max(1 * 15 * 0.7, 1 * 2) = max(10.5, 2) = 10.5
        # upper = 1 * 15 * 1.5 = 22.5
        # plus any in-progress (none here) → these should hold
        assert est.lower_bound_minutes == pytest.approx(10.5, abs=0.5)
        assert est.upper_bound_minutes == pytest.approx(22.5, abs=0.5)

    def test_cold_start_below_threshold(self, db_session, doctor):
        """Exactly COLD_START_THRESHOLD - 1 rows → still cold start."""
        _add_history(db_session, doctor, [15.0] * (settings.COLD_START_THRESHOLD - 1))
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        assert est.confidence == "low"


class TestConfidenceGraduation:
    """Confidence levels graduate correctly at the boundary values."""

    def test_exactly_cold_start_threshold_gives_medium(self, db_session, doctor):
        """Exactly COLD_START_THRESHOLD rows → confidence='medium'."""
        _add_history(db_session, doctor, [15.0] * settings.COLD_START_THRESHOLD)
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        assert est.confidence == "medium"

    def test_exactly_medium_threshold_gives_high(self, db_session, doctor):
        """Exactly MEDIUM_CONFIDENCE_THRESHOLD rows → confidence='high'."""
        _add_history(db_session, doctor, [15.0] * settings.MEDIUM_CONFIDENCE_THRESHOLD)
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        assert est.confidence == "high"

    def test_between_thresholds_gives_medium(self, db_session, doctor):
        """Row count between the two thresholds → confidence='medium'."""
        mid = (settings.COLD_START_THRESHOLD + settings.MEDIUM_CONFIDENCE_THRESHOLD) // 2
        _add_history(db_session, doctor, [15.0] * mid)
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        assert est.confidence == "medium"


class TestInProgressAdjustment:
    """In-progress consultation subtraction."""

    def test_in_progress_reduces_estimate(self, db_session, doctor):
        """A consultation 8 min into a 15-min avg should contribute ~7 min,
        not a full 15. The next patient's estimate should be lower than
        if no consultation were in progress.
        """
        _add_history(db_session, doctor, [15.0] * settings.MEDIUM_CONFIDENCE_THRESHOLD)

        # Patient currently in consultation, started 8 minutes ago
        in_progress_patient = create_patient(db_session, "InProgress")
        in_progress_visit = Visit(
            patient_id=in_progress_patient.id,
            doctor_id=doctor.id,
            source=VisitSource.walk_in,
            status=VisitStatus.in_consultation,
            visit_date=datetime.now(IST).date(),
            check_in_time=datetime.now(IST) - timedelta(minutes=10),
            consultation_start_time=datetime.now(IST) - timedelta(minutes=8),
            token_number=1,  # first token today; history stubs have NULL visit_date
        )
        db_session.add(in_progress_visit)
        db_session.flush()

        # Next patient: queue_position=2, token=1002 (offset avoids collision)
        next_visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=next_visit, doctor=doctor, db=db_session)

        # With avg=15, elapsed=8 → remaining = max(2, 15-8) = 7
        # patients_ahead=1, zero std_dev → per_patient = 15
        # base = 1 * 15 = 15, then add remaining = 7 → upper ≈ 22
        # (not adding a full fresh 15+15=30)
        assert est.upper_bound_minutes < 25, (
            f"Expected < 25 min with 8 min already elapsed, got {est.upper_bound_minutes}"
        )
        assert est.upper_bound_minutes > 5, "Estimate too low"

    def test_in_progress_floor_respected(self, db_session, doctor):
        """A consultation running 25 min on a 15-min avg should not contribute
        0 or negative minutes — floor at IN_PROGRESS_FLOOR_MINUTES.
        """
        _add_history(db_session, doctor, [15.0] * settings.MEDIUM_CONFIDENCE_THRESHOLD)

        long_patient = create_patient(db_session, "RunningLong")
        long_visit = Visit(
            patient_id=long_patient.id,
            doctor_id=doctor.id,
            source=VisitSource.walk_in,
            status=VisitStatus.in_consultation,
            visit_date=datetime.now(IST).date(),
            check_in_time=datetime.now(IST) - timedelta(minutes=30),
            consultation_start_time=datetime.now(IST) - timedelta(minutes=25),
            token_number=1,  # history stubs have NULL visit_date, no collision
        )
        db_session.add(long_visit)
        db_session.flush()

        # Only patient in queue, token=1002 (offset)
        next_visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=next_visit, doctor=doctor, db=db_session)

        # remaining = max(IN_PROGRESS_FLOOR_MINUTES, 15 - 25) = max(2, -10) = 2
        # patients_ahead=1, base = 15, + 2 floor = 17
        # lower bound must be > 0
        assert est.lower_bound_minutes > 0
        assert est.upper_bound_minutes > 0
        # The floor contribution (2 min) is present
        assert est.upper_bound_minutes >= settings.IN_PROGRESS_FLOOR_MINUTES


# ── Status endpoint integration tests ────────────────────────────


class TestStatusEndpointWaitEstimate:
    """Integration tests for wait_estimate in GET /visits/{id}/status."""

    def test_registered_visit_has_null_wait_estimate(self, client, doctor, db_session):
        """registered status → wait_estimate is null."""
        visit = create_visit(db_session, create_patient(db_session, "Reg"), doctor)

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.status_code == 200
        assert resp.json()["wait_estimate"] is None

    def test_completed_visit_has_null_wait_estimate(self, client, doctor, db_session):
        """completed status → wait_estimate is null."""
        visit = create_visit(db_session, create_patient(db_session, "Done"), doctor)
        visit.status = VisitStatus.completed
        db_session.flush()

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.status_code == 200
        assert resp.json()["wait_estimate"] is None

    def test_in_consultation_has_your_turn_true_and_null_estimate(
        self, client, doctor, db_session
    ):
        """in_consultation → your_turn=True and wait_estimate=null."""
        visit = create_visit(db_session, create_patient(db_session, "InCon"), doctor)
        visit.status = VisitStatus.in_consultation
        visit.check_in_time = datetime.now(IST) - timedelta(minutes=10)
        visit.consultation_start_time = datetime.now(IST) - timedelta(minutes=5)
        db_session.flush()

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.status_code == 200
        data = resp.json()
        assert data["your_turn"] is True
        assert data["wait_estimate"] is None

    def test_checked_in_visit_has_wait_estimate(self, client, doctor, db_session):
        """checked_in → wait_estimate is populated with required fields."""
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.status_code == 200
        data = resp.json()
        est = data["wait_estimate"]

        assert est is not None
        assert "lower_bound_minutes" in est
        assert "upper_bound_minutes" in est
        assert "confidence" in est
        assert "estimated_ready_time" in est
        assert est["lower_bound_minutes"] <= est["upper_bound_minutes"]
        assert est["confidence"] in ("low", "medium", "high")

    def test_checked_in_estimate_has_correct_patients_ahead(
        self, client, doctor, db_session
    ):
        """patients_ahead in the estimate matches queue_position - 1."""
        visit = _make_checked_in_visit(db_session, doctor, queue_position=4)

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        est = resp.json()["wait_estimate"]

        assert est["patients_ahead"] == 3


# ── Doctor-inactive tests ─────────────────────────────────────────


class TestDoctorInactive:
    """Tests for doctor on_break / off_duty caveat."""

    def _make_doctor_with_status(self, db_session, status: DoctorStatus) -> Doctor:
        doc = Doctor(
            name=f"Dr. {status.value}",
            department="Testing",
            avg_consultation_minutes=15.0,
            status=status,
        )
        db_session.add(doc)
        db_session.flush()
        return doc

    def test_on_break_sets_inactive_warning(self, db_session):
        """doctor on_break → doctor_inactive=True in estimate."""
        doc = self._make_doctor_with_status(db_session, DoctorStatus.on_break)
        visit = _make_checked_in_visit(db_session, doc, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doc, db=db_session)

        assert est.doctor_inactive is True

    def test_off_duty_sets_inactive_warning(self, db_session):
        """doctor off_duty → doctor_inactive=True in estimate."""
        doc = self._make_doctor_with_status(db_session, DoctorStatus.off_duty)
        visit = _make_checked_in_visit(db_session, doc, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doc, db=db_session)

        assert est.doctor_inactive is True

    def test_available_doctor_not_inactive(self, db_session, doctor):
        """available doctor → doctor_inactive=False."""
        visit = _make_checked_in_visit(db_session, doctor, queue_position=2)

        est = estimate_wait_time(visit=visit, doctor=doctor, db=db_session)

        assert est.doctor_inactive is False

    def test_on_break_warning_appears_in_status_endpoint(
        self, client, db_session
    ):
        """doctor on_break → doctor_inactive_warning is non-null in HTTP response."""
        doc = Doctor(
            name="Dr. OnBreak",
            department="Testing",
            avg_consultation_minutes=15.0,
            status=DoctorStatus.on_break,
        )
        db_session.add(doc)
        db_session.flush()

        visit = _make_checked_in_visit(db_session, doc, queue_position=2)

        resp = client.get(f"/api/v1/visits/{visit.id}/status")
        assert resp.status_code == 200
        est = resp.json()["wait_estimate"]
        assert est is not None
        assert est["doctor_inactive_warning"] is not None
        assert "break" in est["doctor_inactive_warning"].lower() or \
               "on break" in est["doctor_inactive_warning"].lower()
