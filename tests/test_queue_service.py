"""
Queue engine service tests.

Tests the core queue logic: token assignment, priority ordering,
booked-vs-walk-in fairness, and queue recalculation after state changes.

All tests run against a real PostgreSQL database to ensure Postgres-specific
features (UUID, enums, FOR UPDATE locks, composite unique constraints) are
tested with real behavior.
"""

import json
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest

from app.core.config import IST
from app.models.consultation_history import ConsultationHistory
from app.models.visit import Visit, VisitSource, VisitStatus
from tests.conftest import create_patient, create_visit


# ──────────────────────────────────────────────
# Token Assignment Tests
# ──────────────────────────────────────────────


class TestTokenAssignment:
    """Tests for sequential token assignment per doctor per day."""

    def test_token_assignment_sequential(
        self, db_session, queue_service, sample_doctor, sample_patient
    ):
        """Tokens should be assigned 1, 2, 3... for a single doctor on one day."""
        visits = []
        for i in range(3):
            p = create_patient(db_session, f"Patient {i}")
            v = create_visit(db_session, p, sample_doctor)
            visits.append(v)

        # Check in all three
        for i, v in enumerate(visits):
            result = queue_service.assign_token(v.id)
            assert result.token_number == i + 1
            assert result.status == VisitStatus.checked_in
            assert result.check_in_time is not None
            assert result.visit_date is not None

    def test_token_uniqueness_per_doctor_per_day(
        self, db_session, queue_service, sample_doctor, second_doctor
    ):
        """Different doctors should get independent token sequences.

        Doctor A's tokens: 1, 2, 3
        Doctor B's tokens: 1, 2 (independent sequence)
        """
        # Three patients for doctor A
        for i in range(3):
            p = create_patient(db_session, f"Patient A-{i}")
            v = create_visit(db_session, p, sample_doctor)
            result = queue_service.assign_token(v.id)
            assert result.token_number == i + 1

        # Two patients for doctor B — tokens start at 1 again
        for i in range(2):
            p = create_patient(db_session, f"Patient B-{i}")
            v = create_visit(db_session, p, second_doctor)
            result = queue_service.assign_token(v.id)
            assert result.token_number == i + 1

    def test_cannot_check_in_already_checked_in(
        self, db_session, queue_service, sample_doctor, sample_patient
    ):
        """Trying to check in an already checked-in visit should raise ValueError."""
        visit = create_visit(db_session, sample_patient, sample_doctor)
        queue_service.assign_token(visit.id)

        with pytest.raises(ValueError, match="checked_in"):
            queue_service.assign_token(visit.id)

    def test_cannot_check_in_nonexistent_visit(self, queue_service):
        """Trying to check in a non-existent visit should raise ValueError."""
        import uuid

        with pytest.raises(ValueError, match="not found"):
            queue_service.assign_token(uuid.uuid4())


# ──────────────────────────────────────────────
# Priority Flag Tests
# ──────────────────────────────────────────────


class TestPriorityOrdering:
    """Tests for priority flag queue reordering."""

    def test_priority_flag_reorders_queue(
        self, db_session, queue_service, sample_doctor
    ):
        """A patient with priority_flag=True should be at position 1,
        regardless of when they checked in.

        Scenario:
        1. Patient A checks in (no priority) → position 1
        2. Patient B checks in (no priority) → position 2
        3. Patient B gets priority flag → should move to position 1
        """
        patient_a = create_patient(db_session, "Patient A")
        patient_b = create_patient(db_session, "Patient B")

        visit_a = create_visit(db_session, patient_a, sample_doctor)
        visit_b = create_visit(db_session, patient_b, sample_doctor)

        # Check in both — A gets position 1, B gets position 2
        queue_service.assign_token(visit_a.id)
        queue_service.assign_token(visit_b.id)

        # Verify initial order
        db_session.refresh(visit_a)
        db_session.refresh(visit_b)
        assert visit_a.queue_position == 1
        assert visit_b.queue_position == 2

        # Set priority on B — should move to position 1
        queue_service.set_priority(visit_b.id, True)

        db_session.refresh(visit_a)
        db_session.refresh(visit_b)
        assert visit_b.queue_position == 1
        assert visit_a.queue_position == 2

    def test_multiple_priority_patients_ordered_by_checkin(
        self, db_session, queue_service, sample_doctor
    ):
        """Multiple priority patients should be ordered by check_in_time."""
        patients = [create_patient(db_session, f"P{i}") for i in range(3)]
        visits = [
            create_visit(db_session, p, sample_doctor) for p in patients
        ]

        # Check in all three
        for v in visits:
            queue_service.assign_token(v.id)

        # Set priority on first and third (both checked in, first earlier)
        queue_service.set_priority(visits[0].id, True)
        queue_service.set_priority(visits[2].id, True)

        for v in visits:
            db_session.refresh(v)

        # Priority patients first (ordered by check_in_time), then non-priority
        assert visits[0].queue_position == 1  # priority, checked in first
        assert visits[2].queue_position == 2  # priority, checked in third
        assert visits[1].queue_position == 3  # non-priority


# ──────────────────────────────────────────────
# Booked vs Walk-in Fairness Tests
# ──────────────────────────────────────────────


class TestBookedWalkinFairness:
    """Tests for the booked-vs-walk-in fairness algorithm."""

    def test_booked_ahead_of_walkin_within_window(
        self, db_session, queue_service, sample_doctor
    ):
        """A booked patient within their slot window should be placed
        ahead of a walk-in who checked in after them.

        Scenario: Walk-in checks in first, then booked patient checks in.
        Booked patient is within their slot window, so they get priority
        over the walk-in (who hasn't waited long).
        """
        now = datetime.now(IST)

        walkin_patient = create_patient(db_session, "Walk-in")
        booked_patient = create_patient(db_session, "Booked")

        # Walk-in registers and checks in
        walkin_visit = create_visit(
            db_session, walkin_patient, sample_doctor,
            source=VisitSource.walk_in,
        )

        # Booked patient with slot time near now
        booked_visit = create_visit(
            db_session, booked_patient, sample_doctor,
            source=VisitSource.booked,
            booked_slot_time=now + timedelta(minutes=5),
        )

        # Check in walk-in first, then booked
        queue_service.assign_token(walkin_visit.id)
        queue_service.assign_token(booked_visit.id)

        db_session.refresh(walkin_visit)
        db_session.refresh(booked_visit)

        # Booked should be ahead because they're within slot window
        # and walk-in hasn't waited past threshold
        assert booked_visit.queue_position < walkin_visit.queue_position

    def test_booked_does_not_jump_long_waiting_walkin(
        self, db_session, queue_service, sample_doctor
    ):
        """A booked patient should NOT jump a walk-in who has been
        waiting >= WALK_IN_WAIT_THRESHOLD_MINUTES.

        This prevents late booked patients from infinitely blocking
        the queue for walk-ins who've been waiting a long time.
        """
        now = datetime.now(IST)

        walkin_patient = create_patient(db_session, "Long-waiting walk-in")
        booked_patient = create_patient(db_session, "Booked")

        # Walk-in visit — we'll manually set a check_in_time far in the past
        walkin_visit = create_visit(
            db_session, walkin_patient, sample_doctor,
            source=VisitSource.walk_in,
        )

        # Booked patient within slot window
        booked_visit = create_visit(
            db_session, booked_patient, sample_doctor,
            source=VisitSource.booked,
            booked_slot_time=now + timedelta(minutes=5),
        )

        # Check in both — but manually backdate the walk-in's check_in_time
        # to simulate they've been waiting 25 minutes (past the 20min threshold)
        queue_service.assign_token(walkin_visit.id)
        queue_service.assign_token(booked_visit.id)

        # Backdate walk-in check_in_time to 25 minutes ago
        walkin_visit.check_in_time = now - timedelta(minutes=25)
        db_session.flush()

        # Force recalculation with the backdated time
        queue_service.recalculate_queue(sample_doctor.id)
        db_session.flush()

        db_session.refresh(walkin_visit)
        db_session.refresh(booked_visit)

        # Walk-in should be ahead because they've waited past threshold
        assert walkin_visit.queue_position < booked_visit.queue_position

    def test_late_booked_treated_as_walkin(
        self, db_session, queue_service, sample_doctor
    ):
        """A booked patient whose slot is outside the window should be
        treated like a walk-in and ordered by check_in_time.
        """
        now = datetime.now(IST)

        walkin_patient = create_patient(db_session, "Walk-in")
        late_booked_patient = create_patient(db_session, "Late Booked")

        # Walk-in checks in
        walkin_visit = create_visit(
            db_session, walkin_patient, sample_doctor,
            source=VisitSource.walk_in,
        )

        # Booked patient with slot time 2 hours ago (way outside window)
        late_booked_visit = create_visit(
            db_session, late_booked_patient, sample_doctor,
            source=VisitSource.booked,
            booked_slot_time=now - timedelta(hours=2),
        )

        # Check in walk-in first, then late booked
        queue_service.assign_token(walkin_visit.id)
        queue_service.assign_token(late_booked_visit.id)

        db_session.refresh(walkin_visit)
        db_session.refresh(late_booked_visit)

        # Walk-in checked in first → should be ahead (late booked has no
        # slot priority and checked in later)
        assert walkin_visit.queue_position < late_booked_visit.queue_position


# ──────────────────────────────────────────────
# Queue Recalculation Tests
# ──────────────────────────────────────────────


class TestQueueRecalculation:
    """Tests for queue recalculation after state changes."""

    def test_queue_recalc_after_completion(
        self, db_session, queue_service, sample_doctor
    ):
        """After a patient is completed, remaining patients should
        have their positions renumbered starting from 1.

        Scenario:
        1. A, B, C check in → positions 1, 2, 3
        2. A goes into consultation → B=1, C=2
        3. A completes → B=1, C=2 (no change, A was already out)
        """
        patients = [create_patient(db_session, f"P{i}") for i in range(3)]
        visits = [
            create_visit(db_session, p, sample_doctor) for p in patients
        ]

        for v in visits:
            queue_service.assign_token(v.id)

        # Move first patient to consultation
        queue_service.mark_in_consultation(visits[0].id)

        for v in visits:
            db_session.refresh(v)

        # First patient is out of queue
        assert visits[0].queue_position is None
        assert visits[0].status == VisitStatus.in_consultation
        assert visits[1].queue_position == 1
        assert visits[2].queue_position == 2

        # Complete first patient
        queue_service.mark_completed(visits[0].id)

        for v in visits:
            db_session.refresh(v)

        assert visits[0].status == VisitStatus.completed
        assert visits[1].queue_position == 1
        assert visits[2].queue_position == 2

        # Verify consultation history was created
        history = (
            db_session.query(ConsultationHistory)
            .filter(ConsultationHistory.visit_id == visits[0].id)
            .first()
        )
        assert history is not None
        assert history.doctor_id == sample_doctor.id

    def test_queue_recalc_after_noshow(
        self, db_session, queue_service, sample_doctor
    ):
        """After a no-show, remaining patients should move up.

        Scenario:
        1. A, B, C check in → positions 1, 2, 3
        2. A marked no-show → B=1, C=2
        """
        patients = [create_patient(db_session, f"P{i}") for i in range(3)]
        visits = [
            create_visit(db_session, p, sample_doctor) for p in patients
        ]

        for v in visits:
            queue_service.assign_token(v.id)

        # Mark first as no-show
        queue_service.mark_no_show(visits[0].id)

        for v in visits:
            db_session.refresh(v)

        assert visits[0].status == VisitStatus.no_show
        assert visits[0].queue_position is None
        assert visits[1].queue_position == 1
        assert visits[2].queue_position == 2


# ──────────────────────────────────────────────
# Redis Sync Tests
# ──────────────────────────────────────────────


class TestRedisSync:
    """Tests for Redis cache synchronization."""

    def test_redis_sync_after_recalc(
        self, db_session, queue_service, redis_client, sample_doctor
    ):
        """After queue recalculation, the Redis cache should contain
        the current queue state.
        """
        patients = [create_patient(db_session, f"P{i}") for i in range(2)]
        visits = [
            create_visit(db_session, p, sample_doctor) for p in patients
        ]

        for v in visits:
            queue_service.assign_token(v.id)

        # Check Redis has the queue
        from app.core.config import get_ist_today

        cache_key = f"queue:doctor:{sample_doctor.id}:{get_ist_today().isoformat()}"
        cached = redis_client.get(cache_key)
        assert cached is not None

        queue_data = json.loads(cached)
        assert len(queue_data) == 2
        assert queue_data[0]["queue_position"] == 1
        assert queue_data[1]["queue_position"] == 2

    def test_redis_updated_after_noshow(
        self, db_session, queue_service, redis_client, sample_doctor
    ):
        """Redis should reflect queue changes after a no-show."""
        patients = [create_patient(db_session, f"P{i}") for i in range(3)]
        visits = [
            create_visit(db_session, p, sample_doctor) for p in patients
        ]

        for v in visits:
            queue_service.assign_token(v.id)

        # Mark first as no-show
        queue_service.mark_no_show(visits[0].id)

        from app.core.config import get_ist_today

        cache_key = f"queue:doctor:{sample_doctor.id}:{get_ist_today().isoformat()}"
        cached = redis_client.get(cache_key)
        queue_data = json.loads(cached)

        # Should only have 2 entries now
        assert len(queue_data) == 2
        assert queue_data[0]["queue_position"] == 1
        assert queue_data[1]["queue_position"] == 2


# ──────────────────────────────────────────────
# State Transition Validation Tests
# ──────────────────────────────────────────────


class TestStateTransitions:
    """Tests for invalid state transition error handling."""

    def test_cannot_start_consultation_without_checkin(
        self, db_session, queue_service, sample_doctor, sample_patient
    ):
        """Cannot mark a registered visit as in_consultation."""
        visit = create_visit(db_session, sample_patient, sample_doctor)

        with pytest.raises(ValueError, match="registered"):
            queue_service.mark_in_consultation(visit.id)

    def test_cannot_complete_without_consultation(
        self, db_session, queue_service, sample_doctor, sample_patient
    ):
        """Cannot mark a checked_in visit as completed (must go through in_consultation)."""
        visit = create_visit(db_session, sample_patient, sample_doctor)
        queue_service.assign_token(visit.id)

        with pytest.raises(ValueError, match="checked_in"):
            queue_service.mark_completed(visit.id)

    def test_cannot_noshow_registered_visit(
        self, db_session, queue_service, sample_doctor, sample_patient
    ):
        """Cannot mark a registered visit as no-show (must be checked in first)."""
        visit = create_visit(db_session, sample_patient, sample_doctor)

        with pytest.raises(ValueError, match="registered"):
            queue_service.mark_no_show(visit.id)


# ──────────────────────────────────────────────
# Advisory Lock Concurrency Tests
# ──────────────────────────────────────────────


class TestAdvisoryLockConcurrency:
    """Test that pg_advisory_xact_lock prevents the race condition
    where two concurrent check-ins for the same doctor (with no prior
    visits for today) both compute token=1.

    This test uses real, independent DB sessions and threads — NOT the
    per-test rollback sessions from conftest — because advisory locks
    are per-connection and we need two truly concurrent transactions.
    """

    def test_concurrent_first_checkins_get_sequential_tokens(self, engine):
        """Two threads check in simultaneously for the same doctor on a
        day with zero prior visits. The advisory lock serializes them
        so both succeed with tokens 1 and 2, rather than one blowing
        up with an IntegrityError on the UNIQUE constraint.
        """
        import threading

        import fakeredis
        from sqlalchemy.orm import Session as SASession

        from app.core.config import get_ist_now
        from app.models.doctor import Doctor, DoctorStatus
        from app.models.patient import Patient
        from app.models.visit import Visit, VisitSource
        from app.services.queue_service import QueueService

        # ── Setup: create doctor + 2 patients in a setup session ──
        setup_session = SASession(bind=engine)
        try:
            doctor = Doctor(
                name="Dr. Concurrency",
                department="Testing",
                avg_consultation_minutes=10.0,
                status=DoctorStatus.available,
            )
            setup_session.add(doctor)
            setup_session.flush()

            patient_a = Patient(name="Thread-A Patient", phone="1111111111")
            patient_b = Patient(name="Thread-B Patient", phone="2222222222")
            setup_session.add_all([patient_a, patient_b])
            setup_session.flush()

            # Create two visits in 'registered' status
            visit_a = Visit(
                patient_id=patient_a.id,
                doctor_id=doctor.id,
                source=VisitSource.walk_in,
            )
            visit_b = Visit(
                patient_id=patient_b.id,
                doctor_id=doctor.id,
                source=VisitSource.walk_in,
            )
            setup_session.add_all([visit_a, visit_b])
            setup_session.commit()

            doctor_id = doctor.id
            patient_a_id = patient_a.id
            patient_b_id = patient_b.id
            visit_a_id = visit_a.id
            visit_b_id = visit_b.id
        finally:
            setup_session.close()

        # ── Race: two threads call assign_token concurrently ──
        barrier = threading.Barrier(2, timeout=10)
        results: dict[str, int | Exception] = {}

        def checkin_worker(name: str, visit_id):
            """Each worker gets its own session, waits at the barrier,
            then calls assign_token. If it succeeds, stores the token;
            if it throws, stores the exception.
            """
            session = SASession(bind=engine)
            try:
                fake_redis = fakeredis.FakeRedis(decode_responses=True)
                svc = QueueService(db=session, redis_client=fake_redis)

                # Both threads arrive here ~simultaneously
                barrier.wait()

                visit = svc.assign_token(visit_id)
                results[name] = visit.token_number
            except Exception as exc:
                results[name] = exc
            finally:
                session.close()

        t1 = threading.Thread(target=checkin_worker, args=("A", visit_a_id))
        t2 = threading.Thread(target=checkin_worker, args=("B", visit_b_id))
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        # ── Assert: both succeeded with sequential tokens ──
        assert "A" in results and "B" in results, (
            f"Missing results: {results}"
        )

        # Neither should be an exception
        for name in ("A", "B"):
            assert not isinstance(results[name], Exception), (
                f"Thread {name} raised: {results[name]}"
            )

        tokens = sorted([results["A"], results["B"]])
        assert tokens == [1, 2], (
            f"Expected sequential tokens [1, 2], got {tokens}"
        )

        # ── Cleanup: remove test data ──
        cleanup_session = SASession(bind=engine)
        try:
            cleanup_session.query(Visit).filter(
                Visit.id.in_([visit_a_id, visit_b_id])
            ).delete(synchronize_session=False)
            cleanup_session.query(Patient).filter(
                Patient.id.in_([patient_a_id, patient_b_id])
            ).delete(synchronize_session=False)
            cleanup_session.query(Doctor).filter(
                Doctor.id == doctor_id
            ).delete(synchronize_session=False)
            cleanup_session.commit()
        finally:
            cleanup_session.close()

    def test_concurrent_mark_in_consultation(self, engine):
        """Two threads call mark_in_consultation simultaneously for the same doctor
        on two different eligible checked_in patients.
        The advisory lock should serialize them so one succeeds and one raises a
        ValueError (409 Conflict), preventing two patients from being in consultation
        at once.
        """
        import threading
        import fakeredis
        from sqlalchemy.orm import Session as SASession
        from app.core.config import get_ist_today
        from app.models.doctor import Doctor, DoctorStatus
        from app.models.patient import Patient
        from app.models.visit import Visit, VisitSource, VisitStatus
        from app.services.queue_service import QueueService

        # ── Setup: create doctor + 2 checked_in patients ──
        setup_session = SASession(bind=engine)
        today = get_ist_today()
        try:
            doctor = Doctor(
                name="Dr. Consult Race",
                department="Testing",
                avg_consultation_minutes=10.0,
                status=DoctorStatus.available,
            )
            setup_session.add(doctor)
            setup_session.flush()

            patient_a = Patient(name="Thread-A Patient", phone="1111111112")
            patient_b = Patient(name="Thread-B Patient", phone="2222222223")
            setup_session.add_all([patient_a, patient_b])
            setup_session.flush()

            visit_a = Visit(
                patient_id=patient_a.id,
                doctor_id=doctor.id,
                source=VisitSource.walk_in,
                status=VisitStatus.checked_in,
                token_number=1,
                visit_date=today,
            )
            visit_b = Visit(
                patient_id=patient_b.id,
                doctor_id=doctor.id,
                source=VisitSource.walk_in,
                status=VisitStatus.checked_in,
                token_number=2,
                visit_date=today,
            )
            setup_session.add_all([visit_a, visit_b])
            setup_session.commit()

            doctor_id = doctor.id
            patient_a_id = patient_a.id
            patient_b_id = patient_b.id
            visit_a_id = visit_a.id
            visit_b_id = visit_b.id
        finally:
            setup_session.close()

        # ── Race: two threads call mark_in_consultation concurrently ──
        barrier = threading.Barrier(2, timeout=10)
        results: dict[str, str | Exception] = {}

        def consult_worker(name: str, visit_id):
            session = SASession(bind=engine)
            try:
                fake_redis = fakeredis.FakeRedis(decode_responses=True)
                svc = QueueService(db=session, redis_client=fake_redis)

                barrier.wait()
                visit = svc.mark_in_consultation(visit_id)
                results[name] = "SUCCESS"
            except Exception as exc:
                results[name] = exc
            finally:
                session.close()

        t1 = threading.Thread(target=consult_worker, args=("A", visit_a_id))
        t2 = threading.Thread(target=consult_worker, args=("B", visit_b_id))
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        # ── Cleanup ──
        cleanup_session = SASession(bind=engine)
        try:
            cleanup_session.query(Visit).filter(
                Visit.id.in_([visit_a_id, visit_b_id])
            ).delete(synchronize_session=False)
            cleanup_session.query(Patient).filter(
                Patient.id.in_([patient_a_id, patient_b_id])
            ).delete(synchronize_session=False)
            cleanup_session.query(Doctor).filter(
                Doctor.id == doctor_id
            ).delete(synchronize_session=False)
            cleanup_session.commit()
        finally:
            cleanup_session.close()

        # ── Assert: exactly one success, exactly one ValueError ──
        successes = [name for name, res in results.items() if res == "SUCCESS"]
        exceptions = [name for name, res in results.items() if isinstance(res, ValueError)]

        assert len(successes) == 1, (
            f"Expected exactly 1 success, got {len(successes)}: {results}"
        )
        assert len(exceptions) == 1, (
            f"Expected exactly 1 ValueError, got {len(exceptions)}: {results}"
        )
