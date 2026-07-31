"""Initial schema — doctors, patients, visits, consultation_history.

Revision ID: 001_initial
Revises: None
Create Date: 2026-07-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID, ENUM

# revision identifiers, used by Alembic.
revision: str = "001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create enum types via raw SQL to avoid any SQLAlchemy auto-creation hooks
    op.execute(
        "CREATE TYPE doctor_status AS ENUM "
        "('available', 'in_consultation', 'on_break', 'off_duty')"
    )
    op.execute("CREATE TYPE visit_source AS ENUM ('booked', 'walk_in')")
    op.execute(
        "CREATE TYPE visit_status AS ENUM "
        "('registered', 'checked_in', 'in_consultation', "
        "'completed', 'no_show', 'cancelled')"
    )

    # Use ENUM from postgresql dialect with create_type=False to reference
    # the already-created types without triggering auto-creation
    doctor_status = ENUM(
        "available", "in_consultation", "on_break", "off_duty",
        name="doctor_status", create_type=False,
    )
    visit_source = ENUM("booked", "walk_in", name="visit_source", create_type=False)
    visit_status = ENUM(
        "registered", "checked_in", "in_consultation",
        "completed", "no_show", "cancelled",
        name="visit_status", create_type=False,
    )

    # --- doctors ---
    op.create_table(
        "doctors",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("department", sa.String(255), nullable=False),
        sa.Column("avg_consultation_minutes", sa.Float, nullable=False,
                  server_default=sa.text("15.0")),
        sa.Column("status", doctor_status, nullable=False,
                  server_default=sa.text("'available'")),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_doctors_department", "doctors", ["department"])

    # --- patients ---
    op.create_table(
        "patients",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("email", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_patients_phone", "patients", ["phone"])

    # --- visits ---
    op.create_table(
        "visits",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("patient_id", UUID(as_uuid=True),
                  sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("doctor_id", UUID(as_uuid=True),
                  sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("source", visit_source, nullable=False),
        sa.Column("status", visit_status, nullable=False,
                  server_default=sa.text("'registered'")),
        sa.Column("booked_slot_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("check_in_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consultation_start_time", sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column("consultation_end_time", sa.DateTime(timezone=True),
                  nullable=True),
        sa.Column("token_number", sa.Integer, nullable=True),
        sa.Column("queue_position", sa.Integer, nullable=True),
        sa.Column("priority_flag", sa.Boolean, nullable=False,
                  server_default=sa.text("false")),
        sa.Column("visit_date", sa.Date, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_unique_constraint(
        "uq_visit_doctor_date_token",
        "visits",
        ["doctor_id", "visit_date", "token_number"],
    )
    op.create_index(
        "ix_visits_doctor_date_status",
        "visits",
        ["doctor_id", "visit_date", "status"],
    )
    op.create_index(
        "ix_visits_doctor_date_token",
        "visits",
        ["doctor_id", "visit_date", "token_number"],
    )

    # --- consultation_history ---
    op.create_table(
        "consultation_history",
        sa.Column("id", UUID(as_uuid=True), primary_key=True,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("doctor_id", UUID(as_uuid=True),
                  sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("visit_id", UUID(as_uuid=True),
                  sa.ForeignKey("visits.id"), nullable=False, unique=True),
        sa.Column("duration_minutes", sa.Float, nullable=False),
        sa.Column("day_of_week", sa.Integer, nullable=False,
                  comment="0=Monday, 6=Sunday"),
        sa.Column("hour_of_day", sa.Integer, nullable=False,
                  comment="0-23, IST"),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_consultation_doctor_day_hour",
        "consultation_history",
        ["doctor_id", "day_of_week", "hour_of_day"],
    )


def downgrade() -> None:
    op.drop_table("consultation_history")
    op.drop_table("visits")
    op.drop_table("patients")
    op.drop_table("doctors")

    op.execute("DROP TYPE IF EXISTS visit_status")
    op.execute("DROP TYPE IF EXISTS visit_source")
    op.execute("DROP TYPE IF EXISTS doctor_status")
