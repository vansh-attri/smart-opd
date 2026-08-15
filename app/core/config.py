"""
Application configuration loaded from environment variables.

Uses Pydantic Settings to read from .env file. All time-related operations
use IST (Asia/Kolkata) explicitly to prevent silent timezone issues on
cloud VMs that default to UTC.
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings


# Hardcoded timezone constant — NOT configurable via env.
# If you ever deploy on AWS/GCP (which default to UTC), server local time
# would silently become UTC and daily token reset would happen at 5:30am IST.
TIMEZONE = "Asia/Kolkata"
IST = ZoneInfo(TIMEZONE)


def get_ist_now() -> datetime:
    """Return the current datetime in IST (Asia/Kolkata)."""
    return datetime.now(IST)


def get_ist_today() -> date:
    """Return today's date in IST (Asia/Kolkata).

    Used for daily token boundaries and Redis key date components.
    """
    return datetime.now(IST).date()


class Settings(BaseSettings):
    """Application settings loaded from .env file."""

    APP_NAME: str = "Smart OPD Patient Journey System"
    DEBUG: bool = False

    # Database
    DATABASE_URL: str = "postgresql://opd_user:opd_pass@localhost:5432/opd_db"
    TEST_DATABASE_URL: str = "postgresql://opd_user:opd_pass@localhost:5432/opd_test"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # Queue configuration

    # How many minutes a walk-in must have been waiting before a booked
    # patient arriving within their slot window cannot jump ahead of them.
    WALK_IN_WAIT_THRESHOLD_MINUTES: int = 20

    # A booked patient is considered "within their slot window" if current
    # time is between (booked_slot_time - early) and (booked_slot_time + late).
    BOOKED_SLOT_EARLY_WINDOW_MINUTES: int = 15
    BOOKED_SLOT_LATE_WINDOW_MINUTES: int = 20

    # Check-in: how many hours before a booked slot a patient is allowed
    # to scan their QR and check in. Scanning earlier than this returns 409.
    CHECKIN_EARLY_WINDOW_HOURS: int = 2

    # Wait-time prediction (heuristic, not ML)

    # Number of most-recent consultation history rows to sample for
    # mean/std-dev calculation.
    PREDICTION_HISTORY_WINDOW: int = 30

    # Doctors with fewer than this many completed consultations fall back
    # to the wider cold-start range (lower confidence).
    COLD_START_THRESHOLD: int = 5

    # Doctors with at least this many completed consultations get
    # confidence="high"; between COLD_START_THRESHOLD and this → "medium".
    MEDIUM_CONFIDENCE_THRESHOLD: int = 15

    # Minimum remaining contribution (minutes) for a consultation already
    # in progress. Prevents the in-progress slot from contributing 0 or a
    # negative amount to the estimate when it has run long.
    IN_PROGRESS_FLOOR_MINUTES: float = 2.0

    # Frontend — used to build the check-in URL encoded in QR codes
    FRONTEND_BASE_URL: str = "http://localhost:3000"

    # Auth — session management
    # Session cookie name sent to browsers
    SESSION_COOKIE_NAME: str = "opd_session"
    # Session lifetime in seconds — 12 hours (one hospital shift)
    SESSION_TTL_SECONDS: int = 43200
    # Cookie domain — None means same-origin only (correct for dev + intranet)
    SESSION_COOKIE_DOMAIN: str | None = None
    # Set False only in development when running over plain HTTP
    SESSION_COOKIE_SECURE: bool = False
    # SECRET_KEY is used for future signed tokens; also documents the intent
    # that this value must be set in production .env
    SECRET_KEY: str = "change-me-in-production"

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
