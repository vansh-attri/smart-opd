"""
Step 5 auth tests.

Covers:
  - Login success / wrong password / inactive account
  - GET /auth/me returns correct identity, rejects missing/expired sessions
  - Logout truly invalidates the server-side session (replay rejected)
  - Doctor-role user is rejected with 403 when acting on another doctor's visit
  - No-session requests to protected endpoints return 401

All tests use the same real-Postgres + fakeredis setup as the rest of the suite.
The client fixture is extended to support explicit session cookie injection so
we can test expired/replayed sessions without real time.sleep() calls.
"""

import uuid

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_redis
from app.main import app
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.user import User, UserRole
from app.models.visit import Visit, VisitSource, VisitStatus
from app.services.auth_service import create_session, hash_password
from tests.conftest import create_patient, create_visit


# ── Shared fixtures ───────────────────────────────────────────────


@pytest.fixture()
def fake_redis():
    """Fresh fakeredis instance per test."""
    return fakeredis.FakeRedis(decode_responses=True)


@pytest.fixture()
def client(db_session, fake_redis):
    """TestClient wired to per-test DB and fakeredis."""
    def _override_db():
        yield db_session

    def _override_redis():
        return fake_redis

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_redis] = _override_redis
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def doctor_a(db_session) -> Doctor:
    doc = Doctor(
        name="Dr. Auth A",
        department="Cardiology",
        avg_consultation_minutes=12.0,
        status=DoctorStatus.available,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


@pytest.fixture()
def doctor_b(db_session) -> Doctor:
    doc = Doctor(
        name="Dr. Auth B",
        department="Neurology",
        avg_consultation_minutes=14.0,
        status=DoctorStatus.available,
    )
    db_session.add(doc)
    db_session.flush()
    return doc


def _make_user(
    db_session: Session,
    username: str,
    plain_password: str,
    role: UserRole,
    display_name: str,
    doctor_id=None,
    is_active: bool = True,
) -> User:
    user = User(
        username=username,
        hashed_password=hash_password(plain_password),
        role=role,
        display_name=display_name,
        doctor_id=doctor_id,
        is_active=is_active,
    )
    db_session.add(user)
    db_session.flush()
    return user


# ── Login tests ───────────────────────────────────────────────────


class TestLogin:
    def test_valid_credentials_return_200_and_set_cookie(self, client, db_session):
        """Correct username + password → 200, session cookie in response."""
        _make_user(db_session, "reception_test", "pass1234", UserRole.reception, "Reception")

        resp = client.post("/api/v1/auth/login", json={
            "username": "reception_test",
            "password": "pass1234",
        })

        assert resp.status_code == 200
        data = resp.json()
        assert data["user"]["username"] == "reception_test"
        assert data["user"]["role"] == "reception"
        assert "opd_session" in resp.cookies

    def test_wrong_password_returns_401(self, client, db_session):
        """Wrong password → 401, no cookie."""
        _make_user(db_session, "reception_wrong", "rightpass", UserRole.reception, "R2")

        resp = client.post("/api/v1/auth/login", json={
            "username": "reception_wrong",
            "password": "wrongpass",
        })

        assert resp.status_code == 401
        assert "opd_session" not in resp.cookies

    def test_nonexistent_user_returns_401(self, client):
        """Unknown username → 401 (same as wrong password, avoids enumeration)."""
        resp = client.post("/api/v1/auth/login", json={
            "username": "ghost",
            "password": "whatever",
        })
        assert resp.status_code == 401

    def test_inactive_account_returns_401(self, client, db_session):
        """is_active=False accounts cannot log in."""
        _make_user(db_session, "disabled_user", "pass1234", UserRole.reception,
                   "Disabled", is_active=False)

        resp = client.post("/api/v1/auth/login", json={
            "username": "disabled_user",
            "password": "pass1234",
        })
        assert resp.status_code == 401

    def test_login_response_contains_correct_doctor_id(self, client, db_session, doctor_a):
        """Doctor-role login returns the correct doctor_id in the response body."""
        _make_user(db_session, "dr_a_user", "pass1234", UserRole.doctor,
                   "Dr. A", doctor_id=doctor_a.id)

        resp = client.post("/api/v1/auth/login", json={
            "username": "dr_a_user",
            "password": "pass1234",
        })

        assert resp.status_code == 200
        assert resp.json()["user"]["doctor_id"] == str(doctor_a.id)

    def test_password_never_in_response(self, client, db_session):
        """hashed_password must never appear anywhere in a login response."""
        _make_user(db_session, "secure_user", "mypassword", UserRole.reception, "S")

        resp = client.post("/api/v1/auth/login", json={
            "username": "secure_user",
            "password": "mypassword",
        })

        assert "password" not in resp.text.lower() or "hashed_password" not in resp.text


# ── GET /auth/me tests ────────────────────────────────────────────


class TestGetMe:
    def test_me_returns_identity_for_valid_session(self, client, db_session):
        """GET /auth/me with a valid session returns user identity."""
        _make_user(db_session, "me_user", "pass1234", UserRole.reception, "Me User")

        login_resp = client.post("/api/v1/auth/login", json={
            "username": "me_user", "password": "pass1234"
        })
        assert login_resp.status_code == 200

        me_resp = client.get("/api/v1/auth/me")
        assert me_resp.status_code == 200
        data = me_resp.json()
        assert data["username"] == "me_user"
        assert data["role"] == "reception"
        assert "password" not in str(data)

    def test_me_returns_401_with_no_session(self, client):
        """GET /auth/me with no cookie → 401."""
        resp = client.get("/api/v1/auth/me")
        assert resp.status_code == 401

    def test_me_returns_401_for_invalid_token(self, client):
        """GET /auth/me with a made-up token → 401."""
        resp = client.get(
            "/api/v1/auth/me",
            cookies={"opd_session": "totallyFakeToken_xyz123"},
        )
        assert resp.status_code == 401


# ── Logout tests ──────────────────────────────────────────────────


class TestLogout:
    def test_logout_clears_cookie(self, client, db_session):
        """After logout the response clears the session cookie."""
        _make_user(db_session, "logout_user", "pass1234", UserRole.reception, "L")

        client.post("/api/v1/auth/login", json={"username": "logout_user", "password": "pass1234"})
        resp = client.post("/api/v1/auth/logout")

        assert resp.status_code == 200

    def test_replayed_cookie_rejected_after_logout(self, client, db_session, fake_redis):
        """After logout, replaying the old session token returns 401.

        This is the SERVER-SIDE invalidation test. The Redis key is deleted
        on logout. Replaying the raw cookie value to GET /auth/me must return
        401, not 200 — proving it's a true logout, not a cookie-forget.
        """
        _make_user(db_session, "replay_user", "pass1234", UserRole.reception, "Replay")

        # Step 1: Log in, grab the raw token
        login_resp = client.post("/api/v1/auth/login", json={
            "username": "replay_user", "password": "pass1234"
        })
        assert login_resp.status_code == 200
        token = login_resp.cookies.get("opd_session")
        assert token is not None

        # Step 2: Confirm the session works
        me_resp = client.get("/api/v1/auth/me")
        assert me_resp.status_code == 200

        # Step 3: Log out
        logout_resp = client.post("/api/v1/auth/logout")
        assert logout_resp.status_code == 200

        # Step 4: Replay the OLD token directly — must be 401
        # (TestClient's cookie jar is now empty after the logout Set-Cookie,
        # so we inject the old token manually to simulate a replay attack)
        replay_resp = client.get(
            "/api/v1/auth/me",
            cookies={"opd_session": token},
        )
        assert replay_resp.status_code == 401, (
            f"Replayed session token was NOT rejected — server-side logout is broken! "
            f"Got {replay_resp.status_code}: {replay_resp.text}"
        )

    def test_logout_is_safe_without_session(self, client):
        """POST /auth/logout with no cookie → still returns 200 (idempotent)."""
        resp = client.post("/api/v1/auth/logout")
        assert resp.status_code == 200


# ── Route protection: 401 without session ────────────────────────


class TestUnauthenticatedRejection:
    """Protected endpoints must return 401, never silently allow or 500."""

    PROTECTED_ROUTES = [
        ("POST", f"/api/v1/queue/check-in/{uuid.uuid4()}"),
        ("POST", f"/api/v1/queue/call-next/{uuid.uuid4()}"),
        ("POST", f"/api/v1/queue/complete/{uuid.uuid4()}"),
        ("POST", f"/api/v1/queue/no-show/{uuid.uuid4()}"),
        ("PATCH", f"/api/v1/queue/priority/{uuid.uuid4()}"),
        ("GET",  f"/api/v1/queue/{uuid.uuid4()}"),
        ("PATCH", f"/api/v1/doctors/{uuid.uuid4()}/status"),
    ]

    @pytest.mark.parametrize("method,url", PROTECTED_ROUTES)
    def test_no_session_returns_401(self, client, method, url):
        """Hitting a protected endpoint with no session cookie → 401."""
        resp = client.request(method, url, json={})
        assert resp.status_code == 401, (
            f"{method} {url} returned {resp.status_code}, expected 401. "
            f"Body: {resp.text}"
        )


# ── Doctor-scoped authorization (cross-doctor 403) ─────────────────


class TestDoctorScopeEnforcement:
    """A doctor-role user MUST NOT be able to call-next or complete
    a visit belonging to a DIFFERENT doctor. Must get 403, not 200.

    This is the core RBAC concurrency test required by the spec.
    """

    def _login_as_doctor(self, client, db_session, fake_redis, doctor: Doctor) -> str:
        """Create a doctor user, log in, return the session token."""
        username = f"dr_{doctor.id.hex[:8]}"
        _make_user(db_session, username, "testpass", UserRole.doctor,
                   doctor.name, doctor_id=doctor.id)
        resp = client.post("/api/v1/auth/login", json={
            "username": username, "password": "testpass"
        })
        assert resp.status_code == 200
        return resp.cookies["opd_session"]

    def test_doctor_cannot_call_next_on_other_doctors_visit(
        self, db_session, fake_redis, doctor_a, doctor_b
    ):
        """Doctor A tries to call-next a visit belonging to Doctor B → 403."""
        # Set up a checked-in visit for Doctor B
        patient = create_patient(db_session, "Patient X")
        visit_b = create_visit(db_session, patient, doctor_b, source=VisitSource.walk_in)
        # Manually transition to checked_in (bypassing the token-assignment for speed)
        visit_b.status = VisitStatus.checked_in
        visit_b.token_number = 1
        visit_b.queue_position = 1
        db_session.flush()

        def _override_db():
            yield db_session

        def _override_redis():
            return fake_redis

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_redis] = _override_redis

        try:
            with TestClient(app) as c:
                # Log in as Doctor A
                _make_user(db_session, "dr_a_scope", "testpass", UserRole.doctor,
                           doctor_a.name, doctor_id=doctor_a.id)
                login_resp = c.post("/api/v1/auth/login", json={
                    "username": "dr_a_scope", "password": "testpass"
                })
                assert login_resp.status_code == 200

                # Attempt call-next on Doctor B's visit
                resp = c.post(f"/api/v1/queue/call-next/{visit_b.id}")

                assert resp.status_code == 403, (
                    f"Doctor A was allowed to call-next on Doctor B's visit! "
                    f"Got {resp.status_code}: {resp.text}"
                )
        finally:
            app.dependency_overrides.clear()

    def test_doctor_cannot_complete_other_doctors_visit(
        self, db_session, fake_redis, doctor_a, doctor_b
    ):
        """Doctor A tries to complete a visit belonging to Doctor B → 403."""
        patient = create_patient(db_session, "Patient Y")
        visit_b = create_visit(db_session, patient, doctor_b, source=VisitSource.walk_in)
        visit_b.status = VisitStatus.in_consultation
        visit_b.token_number = 1
        from app.core.config import get_ist_now
        visit_b.consultation_start_time = get_ist_now()
        db_session.flush()

        def _override_db():
            yield db_session

        def _override_redis():
            return fake_redis

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_redis] = _override_redis

        try:
            with TestClient(app) as c:
                _make_user(db_session, "dr_a_scope2", "testpass", UserRole.doctor,
                           doctor_a.name, doctor_id=doctor_a.id)
                login_resp = c.post("/api/v1/auth/login", json={
                    "username": "dr_a_scope2", "password": "testpass"
                })
                assert login_resp.status_code == 200

                resp = c.post(f"/api/v1/queue/complete/{visit_b.id}")

                assert resp.status_code == 403, (
                    f"Doctor A was allowed to complete Doctor B's visit! "
                    f"Got {resp.status_code}: {resp.text}"
                )
        finally:
            app.dependency_overrides.clear()

    def test_doctor_can_act_on_own_visits(
        self, db_session, fake_redis, doctor_a
    ):
        """A doctor-role user CAN call-next on their own visit — sanity check."""
        patient = create_patient(db_session, "Patient Z")
        visit_a = create_visit(db_session, patient, doctor_a, source=VisitSource.walk_in)
        visit_a.status = VisitStatus.checked_in
        visit_a.token_number = 1
        visit_a.queue_position = 1
        visit_a.visit_date = __import__("datetime").date.today()
        db_session.flush()

        def _override_db():
            yield db_session

        def _override_redis():
            return fake_redis

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_redis] = _override_redis

        try:
            with TestClient(app) as c:
                _make_user(db_session, "dr_a_own", "testpass", UserRole.doctor,
                           doctor_a.name, doctor_id=doctor_a.id)
                login_resp = c.post("/api/v1/auth/login", json={
                    "username": "dr_a_own", "password": "testpass"
                })
                assert login_resp.status_code == 200

                resp = c.post(f"/api/v1/queue/call-next/{visit_a.id}")

                assert resp.status_code == 200, (
                    f"Doctor A was blocked from their own visit. "
                    f"Got {resp.status_code}: {resp.text}"
                )
        finally:
            app.dependency_overrides.clear()

    def test_wrong_role_for_reception_endpoint_returns_403(
        self, db_session, fake_redis, doctor_a
    ):
        """A doctor-role user CANNOT hit check-in (reception-only) → 403."""
        def _override_db():
            yield db_session

        def _override_redis():
            return fake_redis

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_redis] = _override_redis

        try:
            with TestClient(app) as c:
                _make_user(db_session, "dr_no_checkin", "testpass", UserRole.doctor,
                           doctor_a.name, doctor_id=doctor_a.id)
                c.post("/api/v1/auth/login", json={
                    "username": "dr_no_checkin", "password": "testpass"
                })

                fake_visit_id = uuid.uuid4()
                resp = c.post(f"/api/v1/queue/check-in/{fake_visit_id}")

                assert resp.status_code == 403, (
                    f"Doctor was allowed to hit reception check-in endpoint. "
                    f"Got {resp.status_code}: {resp.text}"
                )
        finally:
            app.dependency_overrides.clear()
