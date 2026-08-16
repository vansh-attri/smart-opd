"""Add doctor schedule columns for slot-based booking.

Adds working_days (int[]), slot_start_time, slot_end_time,
slot_duration_minutes to the doctors table.

Revision ID: 003_doctor_schedule
Revises: 002_users
Create Date: 2026-08-16
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "003_doctor_schedule"
down_revision: Union[str, None] = "002_users"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # working_days: array of ints (0=Mon … 6=Sun), nullable
    op.add_column(
        "doctors",
        sa.Column("working_days", ARRAY(sa.Integer), nullable=True),
    )
    # slot window as HH:MM strings — simple, timezone-independent storage
    op.add_column(
        "doctors",
        sa.Column("slot_start_time", sa.String(5), nullable=True),
    )
    op.add_column(
        "doctors",
        sa.Column("slot_end_time", sa.String(5), nullable=True),
    )
    op.add_column(
        "doctors",
        sa.Column("slot_duration_minutes", sa.Integer, nullable=True),
    )


def downgrade() -> None:
    op.drop_column("doctors", "slot_duration_minutes")
    op.drop_column("doctors", "slot_end_time")
    op.drop_column("doctors", "slot_start_time")
    op.drop_column("doctors", "working_days")
