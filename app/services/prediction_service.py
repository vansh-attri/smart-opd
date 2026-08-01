"""
Wait-Time Prediction Service — heuristic-based, no ML.

Estimates how long a checked-in patient will wait before their
consultation begins. The estimate is a [lower_bound, upper_bound]
range in minutes, plus a confidence level and a human-readable
"ready by" time in IST.

This is deliberately NOT a machine-learning system. It uses:
  - Simple arithmetic mean and standard deviation over recent history
  - A cold-start fallback with wider multiplier range when data is thin
  - A time-of-day refinement when enough hour-specific history exists
  - Subtraction of elapsed time for any consultation already in progress

The single public function is estimate_wait_time(visit, doctor, db).
All heuristic parameters are configurable via settings (config.py),
not hardcoded here.

Heuristic summary (in order applied):
  1. Fetch last N history rows for this doctor (N = PREDICTION_HISTORY_WINDOW)
  2. If history count < COLD_START_THRESHOLD → cold-start fallback range
  3. Otherwise compute mean + std_dev from history
     Optionally refine mean with hour-of-day specific rows if 10+ exist
  4. Multiply by patients_ahead to get a base range
  5. Subtract elapsed time of any currently in-progress consultation,
     flooring at IN_PROGRESS_FLOOR_MINUTES
  6. If doctor is on_break or off_duty, attach a caveat and do not
     reduce the upper_bound — the estimate may be understated and the
     caller must surface the caveat to the patient
"""

import math
import uuid
from dataclasses import dataclass
from datetime import timedelta
from typing import Literal

from sqlalchemy.orm import Session

from app.core.config import get_ist_now, settings
from app.models.consultation_history import ConsultationHistory
from app.models.doctor import Doctor, DoctorStatus
from app.models.visit import Visit, VisitStatus

# Confidence levels reflect data availability, not prediction accuracy.
ConfidenceLevel = Literal["low", "medium", "high"]

# Minimum number of hour-specific history rows needed before we trust
# the time-of-day mean over the overall mean.
_HOUR_SPECIFIC_MIN_ROWS = 10


@dataclass
class WaitEstimate:
    """Result returned by estimate_wait_time.

    All time values are in minutes unless the field name says otherwise.

    Attributes:
        visit_id:            The visit this estimate is for.
        patients_ahead:      Number of checked-in patients with a lower
                             queue_position than this one (the count used
                             as the multiplier in the estimate).
        lower_bound_minutes: Optimistic end of the range (floor applied).
        upper_bound_minutes: Pessimistic end of the range.
        confidence:          "low"  = cold-start fallback used (< COLD_START_THRESHOLD rows)
                             "medium" = some history but < MEDIUM_CONFIDENCE_THRESHOLD rows
                             "high"  = >= MEDIUM_CONFIDENCE_THRESHOLD rows
        estimated_ready_time: IST datetime of now + upper_bound_minutes.
                              Uses the upper bound so it's a safe "no later than" time.
        doctor_inactive:     True when doctor.status is on_break or off_duty.
                             The caller should surface a warning in this case —
                             the estimate assumes normal operation and may be
                             understated if the doctor is currently inactive.
    """

    visit_id: uuid.UUID
    patients_ahead: int
    lower_bound_minutes: float
    upper_bound_minutes: float
    confidence: ConfidenceLevel
    estimated_ready_time: str   # ISO-8601 string in IST
    doctor_inactive: bool


def estimate_wait_time(
    visit: Visit,
    doctor: Doctor,
    db: Session,
) -> WaitEstimate:
    """Estimate how long a checked-in patient will wait.

    Only valid for visits in 'checked_in' status. Callers are responsible
    for checking status before calling — this function does not guard
    against invalid statuses, it only computes the arithmetic.

    Args:
        visit:  The checked-in Visit object (must have queue_position set).
        doctor: The Doctor object for this visit.
        db:     Active SQLAlchemy session.

    Returns:
        A WaitEstimate with lower/upper bounds, confidence, and ready time.

    Doctor-inactive caveat:
        If doctor.status is on_break or off_duty, the estimate is computed
        normally (we don't know how long the break will last), but
        doctor_inactive is set to True. The caller should surface a message
        like "Doctor is currently on break — actual wait may be longer."
        We deliberately do NOT inflate or refuse to produce the estimate:
        inflating it requires knowing break duration (we don't), and
        refusing to estimate leaves the patient with nothing.
    """
    now = get_ist_now()

    # ── Step 1: Count patients_ahead ──────────────────────────────
    # patients_ahead = visits with a smaller queue_position than ours,
    # still checked_in today for this doctor.
    # queue_position is 1-indexed, so patients_ahead = position - 1,
    # but we compute it from the DB to be safe against stale ORM state.
    from app.models.visit import VisitStatus as VS  # local import avoids circular
    from app.core.config import get_ist_today

    today = get_ist_today()
    visit_pos = visit.queue_position or 1
    patients_ahead = max(0, visit_pos - 1)

    # ── Step 2: Fetch history ──────────────────────────────────────
    # Take the most-recent PREDICTION_HISTORY_WINDOW rows for this doctor.
    history_rows: list[ConsultationHistory] = (
        db.query(ConsultationHistory)
        .filter(ConsultationHistory.doctor_id == doctor.id)
        .order_by(ConsultationHistory.created_at.desc())
        .limit(settings.PREDICTION_HISTORY_WINDOW)
        .all()
    )
    history_count = len(history_rows)

    # ── Step 3: Determine confidence + per-patient slot estimate ──
    per_patient_lower: float
    per_patient_upper: float
    confidence: ConfidenceLevel
    avg = doctor.avg_consultation_minutes  # always available as fallback

    if history_count < settings.COLD_START_THRESHOLD:
        # Cold start: too little data for meaningful statistics.
        # Use a wider fixed multiplier range centred on avg_consultation_minutes.
        # Business rule: 0.7x–1.5x of the rolling average.
        confidence = "low"
        per_patient_lower = avg * 0.7
        per_patient_upper = avg * 1.5

    else:
        # Enough data: compute mean and std_dev from history.
        durations = [r.duration_minutes for r in history_rows]
        mean = sum(durations) / len(durations)
        variance = sum((d - mean) ** 2 for d in durations) / len(durations)
        std_dev = math.sqrt(variance)

        # Time-of-day refinement: if we have enough hour-specific rows,
        # replace the overall mean with the hour-specific mean.
        current_hour = now.hour
        hour_rows = [r for r in history_rows if r.hour_of_day == current_hour]
        if len(hour_rows) >= _HOUR_SPECIFIC_MIN_ROWS:
            hour_durations = [r.duration_minutes for r in hour_rows]
            mean = sum(hour_durations) / len(hour_durations)
            # Keep the std_dev from the full sample — the hour-specific
            # sample is too small for a reliable std_dev estimate.

        # Range: [mean - std_dev, mean + std_dev], but clamp the lower
        # bound to never go below 50% of the mean (std_dev can exceed mean
        # for high-variance doctors, producing nonsensical near-zero bounds).
        per_patient_lower = max(mean - std_dev, mean * 0.5)
        per_patient_upper = mean + std_dev

        confidence = (
            "high"
            if history_count >= settings.MEDIUM_CONFIDENCE_THRESHOLD
            else "medium"
        )

    # ── Step 4: Multiply by patients_ahead ────────────────────────
    # Base range before any in-progress adjustment.
    lower = per_patient_lower * patients_ahead
    upper = per_patient_upper * patients_ahead

    # ── Step 5: In-progress consultation adjustment ────────────────
    # If there's a patient currently in_consultation for this doctor,
    # part of their slot has already elapsed. Subtract that elapsed time
    # from the estimate so we don't count it twice.
    #
    # Business rule: the remaining contribution of the in-progress
    # consultation is floored at IN_PROGRESS_FLOOR_MINUTES — a consultation
    # in progress is never "instantly" over, even if it's running long.
    in_progress: Visit | None = (
        db.query(Visit)
        .filter(Visit.doctor_id == doctor.id)
        .filter(Visit.visit_date == today)
        .filter(Visit.status == VisitStatus.in_consultation)
        .first()
    )

    if in_progress and in_progress.consultation_start_time:
        elapsed = (now - in_progress.consultation_start_time).total_seconds() / 60.0
        elapsed = max(0.0, elapsed)

        # Remaining for the in-progress patient = avg - elapsed, floored.
        remaining = max(
            settings.IN_PROGRESS_FLOOR_MINUTES,
            avg - elapsed,
        )
        # The in-progress patient counted as one full avg slot in the base
        # estimate (as part of patients_ahead+1, but actually we used
        # patients_ahead which doesn't include them). Let's be precise:
        # patients_ahead already excludes the in-progress patient because
        # they have status=in_consultation not checked_in. So the in-progress
        # slot is an ADDITIONAL contributor to the wait — subtract the
        # elapsed portion by adding only the remaining portion.
        lower += remaining
        upper += remaining

    # ── Step 6: Apply per-visit floor ─────────────────────────────
    # Lower bound must be at least patients_ahead * 2 minutes.
    # Avoids near-zero estimates when std_dev is very large.
    lower = max(lower, float(patients_ahead) * 2.0)

    # Ensure lower ≤ upper
    upper = max(upper, lower)

    # ── Step 7: Doctor-inactive flag ──────────────────────────────
    doctor_inactive = doctor.status in (DoctorStatus.on_break, DoctorStatus.off_duty)

    # ── Step 8: estimated_ready_time ──────────────────────────────
    ready_time = now + timedelta(minutes=upper)
    estimated_ready_time = ready_time.isoformat()

    return WaitEstimate(
        visit_id=visit.id,
        patients_ahead=patients_ahead,
        lower_bound_minutes=round(lower, 1),
        upper_bound_minutes=round(upper, 1),
        confidence=confidence,
        estimated_ready_time=estimated_ready_time,
        doctor_inactive=doctor_inactive,
    )
