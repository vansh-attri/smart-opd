"""
Test fixtures for the Smart OPD queue engine tests.

Uses a REAL PostgreSQL test database exclusively — no SQLite fallback.
We use Postgres-specific features (UUID, enums, FOR UPDATE locks,
composite unique constraints) that SQLite either doesn't support or
silently behaves differently on.

The test database is created by docker-compose via init-test-db.sql.
Tables are created/dropped per test session. Each test gets its own
transaction that is rolled back after the test completes.
"""

import os
import uuid

import fakeredis
import pytest
import sqlalchemy as sa
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.models import Base
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.visit import Visit, VisitSource, VisitStatus
from app.services.queue_service import QueueService

# Use TEST_DATABASE_URL from env/settings
TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", settings.TEST_DATABASE_URL)


@pytest.fixture(scope="session")
def engine():
    """Create a test engine connected to the real Postgres test DB."""
    eng = create_engine(TEST_DB_URL, pool_pre_ping=True)

    # Create enum types first (models have create_type=False, so metadata
    # won't create them automatically)
    with eng.connect() as conn:
        conn.execute(sa.text(
            "DO $$ BEGIN "
            "CREATE TYPE doctor_status AS ENUM "
            "('available', 'in_consultation', 'on_break', 'off_duty'); "
            "EXCEPTION WHEN duplicate_object THEN NULL; END $$"
        ))
        conn.execute(sa.text(
            "DO $$ BEGIN "
            "CREATE TYPE visit_source AS ENUM ('booked', 'walk_in'); "
            "EXCEPTION WHEN duplicate_object THEN NULL; END $$"
        ))
        conn.execute(sa.text(
            "DO $$ BEGIN "
            "CREATE TYPE visit_status AS ENUM "
            "('registered', 'checked_in', 'in_consultation', "
            "'completed', 'no_show', 'cancelled'); "
            "EXCEPTION WHEN duplicate_object THEN NULL; END $$"
        ))
        conn.execute(sa.text(
            "DO $$ BEGIN "
            "CREATE TYPE user_role AS ENUM ('reception', 'doctor', 'admin'); "
            "EXCEPTION WHEN duplicate_object THEN NULL; END $$"
        ))
        conn.commit()

    # Create all tables at session start
    Base.metadata.create_all(bind=eng)
    yield eng
    # Drop all tables at session end
    Base.metadata.drop_all(bind=eng)

    # Drop enum types
    with eng.connect() as conn:
        conn.execute(sa.text("DROP TYPE IF EXISTS visit_status CASCADE"))
        conn.execute(sa.text("DROP TYPE IF EXISTS visit_source CASCADE"))
        conn.execute(sa.text("DROP TYPE IF EXISTS doctor_status CASCADE"))
        conn.execute(sa.text("DROP TYPE IF EXISTS user_role CASCADE"))
        conn.commit()

    eng.dispose()


@pytest.fixture()
def db_session(engine):
    """Provide a transactional DB session that rolls back after each test.

    This ensures test isolation without the cost of recreating tables.
    Each test sees a clean database.
    """
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture()
def redis_client():
    """Provide a fake Redis client for testing.

    Uses fakeredis so tests don't need a running Redis server.
    The fake server is fresh for each test.
    """
    server = fakeredis.FakeServer()
    client = fakeredis.FakeRedis(server=server, decode_responses=True)
    yield client
    client.close()


@pytest.fixture()
def queue_service(db_session, redis_client):
    """Provide a QueueService instance wired to test DB and fake Redis."""
    return QueueService(db=db_session, redis_client=redis_client)


@pytest.fixture()
def sample_doctor(db_session) -> Doctor:
    """Create and return a sample doctor."""
    doctor = Doctor(
        name="Dr. Sharma",
        department="General Medicine",
        avg_consultation_minutes=15.0,
        status=DoctorStatus.available,
    )
    db_session.add(doctor)
    db_session.flush()
    return doctor


@pytest.fixture()
def second_doctor(db_session) -> Doctor:
    """Create and return a second doctor for cross-doctor tests."""
    doctor = Doctor(
        name="Dr. Patel",
        department="Cardiology",
        avg_consultation_minutes=20.0,
        status=DoctorStatus.available,
    )
    db_session.add(doctor)
    db_session.flush()
    return doctor


@pytest.fixture()
def sample_patient(db_session) -> Patient:
    """Create and return a sample patient."""
    patient = Patient(name="Rajesh Kumar", phone="9876543210")
    db_session.add(patient)
    db_session.flush()
    return patient


def create_patient(db_session: Session, name: str, phone: str | None = None) -> Patient:
    """Helper to create a patient with a unique phone number."""
    patient = Patient(
        name=name,
        phone=phone or f"98765{uuid.uuid4().hex[:5]}",
    )
    db_session.add(patient)
    db_session.flush()
    return patient


def create_visit(
    db_session: Session,
    patient: Patient,
    doctor: Doctor,
    source: VisitSource = VisitSource.walk_in,
    booked_slot_time=None,
) -> Visit:
    """Helper to create a visit in registered status."""
    visit = Visit(
        patient_id=patient.id,
        doctor_id=doctor.id,
        source=source,
        booked_slot_time=booked_slot_time,
    )
    db_session.add(visit)
    db_session.flush()
    return visit
