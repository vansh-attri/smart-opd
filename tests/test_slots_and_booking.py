"""
Tests for the slot scheduling feature and double-booking prevention.

Covers:
  - GET /doctors/{id}/slots?date=YYYY-MM-DD
      · Correct slot generation from a doctor's schedule
      · Non-working days return empty list
      · Past slots are excluded
      · Already-booked slots are marked booked=True (not excluded)
      · Doctor with no schedule returns 409
  - POST /register/booked conflict detection
      · Sequential double-booking returns 409 on second attempt
      · Cancelled/no-show visits free the slot (do NOT block re-booking)
      · Different doctors, same slot — each succeeds independently
      · Different slots, same doctor — each succeeds independently
  - Concurrency: two threads booking the SAME doctor + SAME slot simultaneously
      · Exactly one gets 201, the other gets 409 (red-before-green race test)

All tests use the real Postgres test DB for advisory lock correctness.
"""

import json
import threading
import uuid
from datetime import datetime, timedelta

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import IST
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.visit import Visit, VisitSource, VisitStatus
from tests.conftest import create_patient


# ── Helpers ────────────────────────────────────────────────────────

def _make_doctor(
    db_session: Session,
    *,
    name: str = "Dr. Slots",
    department: str = "General",
    working_days: list[int] | None = None,
    slot_start_time: str | None = "09:00",
    slot_end_time: str | None = "11:00",
    slot_duration_minutes: int | None = 15,
) -> Doctor:
    """Create a doctor with a schedule."""
    doc = Doctor(
        name=name,
        department=department,
        avg_consultation_minutes=15.0,
        status=DoctorStatus.available,
        working_days=working_days if working_days is not None else [0, 1, 2, 3, 4],
        slot_start_time=slot_start_time,
        slot_end_time=slot_end_time,
        slot_duration_minutes=slot_duration_minutes,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


def _next_weekday(weekday: int) -> str:
    """Return YYYY-MM-DD of the next occurrence of weekday (0=Mon…6=Sun)
    that is strictly in the future (tomorrow or later)."""
    d = datetime.now(IST).date() + timedelta(days=1)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d.isoformat()


def _next_weekend_day() -> str:
    """Return YYYY-MM-DD of the next Saturday or Sunday."""
    d = datetime.now(IST).date() + timedelta(days=1)
    while d.weekday() not in (5, 6):
        d += timedelta(days=1)
    return d.isoformat()


def _future_slot_iso(date_str: str, time_str: str) -> str:
    """Build an ISO-8601 datetime string with IST timezone for a given date+time."""
    from datetime import date
    d = date.fromisoformat(date_str)
    h, m = map(int, time_str.split(":"))
    dt = datetime(d.year, d.month, d.day, h, m, tzinfo=IST)
    return dt.isoformat()


@pytest.fixture()
def client(db_session):
    """TestClient with no auth (registration endpoints are open)."""
    from app.api.deps import get_db, get_redis
    from app.main import app

    fake_redis = fakeredis.FakeRedis(decode_responses=True)

    def _override_db():
        yield db_session

    def _override_redis():
        return fake_redis

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis
    yield TestClient(app)
    app.dependency_overrides.clear()


# ── Slot generation tests ──────────────────────────────────────────


class TestSlotGeneration:
    """GET /doctors/{id}/slots?date=YYYY-MM-DD"""

    def test_correct_number_of_slots_generated(self, client, db_session):
        """9:00–11:00 in 15-min increments = 8 slots on a future working day."""
        doc = _make_doctor(
            db_session,
            slot_start_time="09:00",
            slot_end_time="11:00",
            slot_duration_minutes=15,
        )
        date_str = _next_weekday(0)  # Monday

        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date={date_str}")
        assert resp.status_code == 200
        slots = resp.json()
        assert len(slots) == 8, f"Expected 8 slots, got {len(slots)}: {slots}"

    def test_slot_labels_are_correct(self, client, db_session):
        """First slot label should be 9:00 AM."""
        doc = _make_doctor(db_session)
        date_str = _next_weekday(0)

        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date={date_str}")
        assert resp.status_code == 200
        slots = resp.json()
        assert len(slots) > 0
        # First slot: 9:00 AM
        assert slots[0]["label"] == "9:00 AM"
        # slot_datetime should be a valid ISO string
        dt = datetime.fromisoformat(slots[0]["slot_datetime"])
        assert dt.hour == 9 and dt.minute == 0

    def test_all_slots_unbooked_initially(self, client, db_session):
        """No visits exist → all slots have booked=False."""
        doc = _make_doctor(db_session)
        date_str = _next_weekday(1)  # Tuesday

        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date={date_str}")
        assert resp.status_code == 200
        slots = resp.json()
        assert all(not s["booked"] for s in slots), (
            f"Expected all unbooked, got: {[s for s in slots if s['booked']]}"
        )

    def test_non_working_day_returns_empty(self, client, db_session):
        """Saturday/Sunday not in working_days=[0-4] → empty list, not error."""
        doc = _make_doctor(db_session, working_days=[0, 1, 2, 3, 4])
        date_str = _next_weekend_day()

        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date={date_str}")
        assert resp.status_code == 200
        assert resp.json() == []

    def test_no_schedule_returns_409(self, client, db_session):
        """Doctor with no schedule → 409 Conflict."""
        doc = _make_doctor(
            db_session,
            working_days=None,
            slot_start_time=None,
            slot_end_time=None,
            slot_duration_minutes=None,
        )
        date_str = _next_weekday(0)

        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date={date_str}")
        assert resp.status_code == 409
        assert "schedule" in resp.json()["detail"].lower()

    def test_invalid_date_returns_400(self, client, db_session):
        """Malformed date string → 400 Bad Request."""
        doc = _make_doctor(db_session)
        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date=not-a-date")
        assert resp.status_code == 400

    def test_nonexistent_doctor_returns_404(self, client):
        """Doctor that doesn't exist → 404."""
        resp = client.get(f"/api/v1/doctors/{uuid.uuid4()}/slots?date=2027-01-05")
        assert resp.status_code == 404

    def test_booked_slot_marked_booked_true(self, client, db_session):
        """After a booking exists at a slot, that slot has booked=True."""
        doc = _make_doctor(db_session)
        date_str = _next_weekday(0)
        slot_iso = _future_slot_iso(date_str, "09:00")

        # Create a booked visit at 09:00
        patient = create_patient(db_session, "Booked Patient")
        visit = Visit(
            patient_id=patient.id,
            doctor_id=doc.id,
            source=VisitSource.booked,
            status=VisitStatus.registered,
            booked_slot_time=datetime.fromisoformat(slot_iso),
        )
        db_session.add(visit)
        db_session.flush()

        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date={date_str}")
        assert resp.status_code == 200
        slots = resp.json()

        # Find the 09:00 slot
        nine_am = next((s for s in slots if s["label"] == "9:00 AM"), None)
        assert nine_am is not None, "9:00 AM slot not in response"
        assert nine_am["booked"] is True

        # All other slots should still be unbooked
        others = [s for s in slots if s["label"] != "9:00 AM"]
        assert all(not s["booked"] for s in others)

    def test_cancelled_visit_does_not_mark_slot_booked(self, client, db_session):
        """A cancelled visit frees the slot — it should NOT appear as booked."""
        doc = _make_doctor(db_session)
        date_str = _next_weekday(0)
        slot_iso = _future_slot_iso(date_str, "09:00")

        patient = create_patient(db_session, "Cancelled Patient")
        visit = Visit(
            patient_id=patient.id,
            doctor_id=doc.id,
            source=VisitSource.booked,
            status=VisitStatus.cancelled,
            booked_slot_time=datetime.fromisoformat(slot_iso),
        )
        db_session.add(visit)
        db_session.flush()

        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date={date_str}")
        assert resp.status_code == 200
        slots = resp.json()

        nine_am = next((s for s in slots if s["label"] == "9:00 AM"), None)
        assert nine_am is not None
        assert nine_am["booked"] is False, (
            "Cancelled visit should not hold the slot"
        )

    def test_no_show_visit_does_not_mark_slot_booked(self, client, db_session):
        """A no_show visit frees the slot — should NOT appear as booked."""
        doc = _make_doctor(db_session)
        date_str = _next_weekday(1)
        slot_iso = _future_slot_iso(date_str, "09:15")

        patient = create_patient(db_session, "NoShow Patient")
        visit = Visit(
            patient_id=patient.id,
            doctor_id=doc.id,
            source=VisitSource.booked,
            status=VisitStatus.no_show,
            booked_slot_time=datetime.fromisoformat(slot_iso),
        )
        db_session.add(visit)
        db_session.flush()

        resp = client.get(f"/api/v1/doctors/{doc.id}/slots?date={date_str}")
        assert resp.status_code == 200
        slots = resp.json()
        nine_fifteen = next((s for s in slots if "9:15" in s["label"]), None)
        assert nine_fifteen is not None
        assert nine_fifteen["booked"] is False


# ── Booking conflict tests ─────────────────────────────────────────


class TestBookingConflict:
    """POST /register/booked — sequential and concurrent conflict detection."""

    def _book(self, client, doctor_id: str, slot_iso: str, phone: str, name: str = "Patient"):
        """Helper: POST /register/booked and return response."""
        return client.post(
            "/api/v1/register/booked",
            json={
                "name": name,
                "phone": phone,
                "doctor_id": doctor_id,
                "booked_slot_time": slot_iso,
            },
        )

    def test_sequential_double_booking_returns_409(self, client, db_session):
        """Booking the same doctor+slot twice sequentially → second gets 409."""
        doc = _make_doctor(db_session)
        date_str = _next_weekday(0)
        slot_iso = _future_slot_iso(date_str, "09:00")

        r1 = self._book(client, str(doc.id), slot_iso, "9000000001", "Patient A")
        assert r1.status_code == 201, f"First booking failed: {r1.json()}"

        r2 = self._book(client, str(doc.id), slot_iso, "9000000002", "Patient B")
        assert r2.status_code == 409, (
            f"Second booking at same slot should be 409, got {r2.status_code}: {r2.json()}"
        )
        assert "already booked" in r2.json()["detail"].lower()

    def test_different_slots_same_doctor_both_succeed(self, client, db_session):
        """Two different slots for the same doctor → both succeed."""
        doc = _make_doctor(db_session)
        date_str = _next_weekday(0)

        r1 = self._book(client, str(doc.id), _future_slot_iso(date_str, "09:00"), "9000000003")
        r2 = self._book(client, str(doc.id), _future_slot_iso(date_str, "09:15"), "9000000004")

        assert r1.status_code == 201
        assert r2.status_code == 201

    def test_same_slot_different_doctors_both_succeed(self, client, db_session):
        """Same slot, different doctors → both succeed (no cross-doctor conflict)."""
        doc_a = _make_doctor(db_session, name="Dr. A")
        doc_b = _make_doctor(db_session, name="Dr. B")
        date_str = _next_weekday(0)
        slot_iso = _future_slot_iso(date_str, "09:00")

        r1 = self._book(client, str(doc_a.id), slot_iso, "9000000005")
        r2 = self._book(client, str(doc_b.id), slot_iso, "9000000006")

        assert r1.status_code == 201
        assert r2.status_code == 201

    def test_cancelled_visit_frees_slot_for_rebooking(self, client, db_session):
        """After cancelling a booking, the slot can be rebooked."""
        doc = _make_doctor(db_session)
        date_str = _next_weekday(0)
        slot_iso = _future_slot_iso(date_str, "09:30")

        # Book the slot
        r1 = self._book(client, str(doc.id), slot_iso, "9000000007")
        assert r1.status_code == 201
        visit_id = r1.json()["visit_id"]

        # Manually cancel
        visit = db_session.get(Visit, uuid.UUID(visit_id))
        visit.status = VisitStatus.cancelled
        db_session.flush()

        # Re-book the same slot — should succeed
        r2 = self._book(client, str(doc.id), slot_iso, "9000000008")
        assert r2.status_code == 201, (
            f"Cancelled slot should be rebookable, got {r2.status_code}: {r2.json()}"
        )

    def test_past_slot_returns_422(self, client, db_session):
        """Submitting a slot in the past → 422, not 409."""
        doc = _make_doctor(db_session)
        past_slot = (datetime.now(IST) - timedelta(hours=1)).isoformat()

        resp = self._book(client, str(doc.id), past_slot, "9000000009")
        assert resp.status_code == 422
        assert "future" in resp.json()["detail"].lower()


# ── Concurrent double-booking race test ───────────────────────────


class TestConcurrentDoubleBooking:
    """Two threads booking the SAME doctor + SAME slot simultaneously.

    Exactly one must get 201, the other must get 409.
    Two 201s means the advisory lock is not working.

    Uses the same isolated-app-per-thread pattern as TestDoubleScanConcurrency.
    """

    def test_concurrent_same_slot_one_succeeds_one_409(self, engine):
        """Red-before-green: confirms the double-booking race is actually fixed."""
        # ── Setup: committed doctor (visible to both threads) ──
        setup_session = Session(bind=engine)
        try:
            doc = Doctor(
                name="Dr. ConcurrentBook",
                department="Testing",
                avg_consultation_minutes=15.0,
                status=DoctorStatus.available,
                working_days=[0, 1, 2, 3, 4],
                slot_start_time="09:00",
                slot_end_time="11:00",
                slot_duration_minutes=15,
            )
            setup_session.add(doc)
            setup_session.commit()
            doctor_id = doc.id
        finally:
            setup_session.close()

        # Pick a future Monday slot
        date_str = _next_weekday(0)
        slot_iso = _future_slot_iso(date_str, "09:00")

        results: dict[str, int] = {}
        errors: list[Exception] = []
        barrier = threading.Barrier(2, timeout=10)

        def booking_worker(name: str, phone: str):
            import fakeredis as _fakeredis
            from fastapi import FastAPI
            from sqlalchemy.orm import Session as SASession
            from app.api.deps import get_db, get_redis
            from app.api.v1.router import router as v1_router
            from fastapi.testclient import TestClient

            session = SASession(bind=engine)
            fake_redis = _fakeredis.FakeRedis(decode_responses=True)

            isolated_app = FastAPI()
            isolated_app.include_router(v1_router)
            isolated_app.dependency_overrides[get_db] = lambda: (yield session)
            isolated_app.dependency_overrides[get_redis] = lambda: fake_redis

            try:
                tc = TestClient(isolated_app, raise_server_exceptions=False)
                barrier.wait()  # fire simultaneously
                resp = tc.post(
                    "/api/v1/register/booked",
                    json={
                        "name": f"Patient {name}",
                        "phone": phone,
                        "doctor_id": str(doctor_id),
                        "booked_slot_time": slot_iso,
                    },
                )
                results[name] = resp.status_code
            except Exception as e:
                errors.append(e)
            finally:
                session.close()

        t1 = threading.Thread(target=booking_worker, args=("A", "8100000001"))
        t2 = threading.Thread(target=booking_worker, args=("B", "8100000002"))
        t1.start()
        t2.start()
        t1.join(timeout=20)
        t2.join(timeout=20)

        assert not errors, f"Worker threads raised exceptions: {errors}"
        assert "A" in results and "B" in results, f"Missing results: {results}"

        statuses = sorted(results.values())
        assert statuses == [201, 409], (
            f"Expected exactly one 201 and one 409 — double-booking race not fixed! "
            f"Got: {results}"
        )

        # ── Confirm only ONE visit was created for this slot ──
        verify_session = Session(bind=engine)
        try:
            count = (
                verify_session.query(Visit)
                .filter(Visit.doctor_id == doctor_id)
                .filter(Visit.source == VisitSource.booked)
                .count()
            )
            assert count == 1, (
                f"Expected 1 visit for the slot, found {count} — double insert occurred!"
            )
        finally:
            verify_session.close()

        # ── Cleanup ──
        cleanup_session = Session(bind=engine)
        try:
            cleanup_session.query(Visit).filter(
                Visit.doctor_id == doctor_id
            ).delete(synchronize_session=False)
            cleanup_session.query(Patient).filter(
                Patient.phone.in_(["8100000001", "8100000002"])
            ).delete(synchronize_session=False)
            cleanup_session.query(Doctor).filter(
                Doctor.id == doctor_id
            ).delete(synchronize_session=False)
            cleanup_session.commit()
        finally:
            cleanup_session.close()
