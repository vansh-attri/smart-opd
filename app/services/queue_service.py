"""
Queue Engine Service — the core of the OPD queue management system.

ALL queue logic lives in this single file, in the QueueService class.
This is intentional: the ordering algorithm needs to be read, tested, and
modified as a single unit as requirements evolve. Do not split this across
multiple files.

Key design decisions:
- Token assignment uses pg_advisory_xact_lock to prevent race conditions
  when multiple reception staff check in patients simultaneously.
  Advisory locks work even when zero rows exist (first check-in of the day),
  unlike SELECT FOR UPDATE which only locks existing rows.
- The 'waiting' status was collapsed into 'checked_in' — the queue
  engine queries for status='checked_in' to build the active queue.
- PostgreSQL is the source of truth; Redis is a cache layer synced
  after every recalculation.
- All timestamps use IST (Asia/Kolkata) explicitly.
"""

import json
import uuid
from datetime import timedelta

import redis
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_ist_now, get_ist_today, settings
from app.models.consultation_history import ConsultationHistory
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.models.visit import Visit, VisitSource, VisitStatus


class QueueService:
    """Encapsulates all queue management business logic.

    Every public method that mutates queue state triggers a recalculation
    and Redis sync. The ordering algorithm is in _compute_queue_order(),
    which is the one function to read if you need to understand or modify
    how patients are ordered.
    """

    def __init__(self, db: Session, redis_client: redis.Redis):
        self.db = db
        self.redis = redis_client

    # ──────────────────────────────────────────────
    # Public API
    # ──────────────────────────────────────────────

    def assign_token(self, visit_id: uuid.UUID, allow_early: bool = True) -> Visit:
        """Check in a patient: assign the next sequential token for this doctor today.

        Business rule: Token numbers are sequential per doctor per day, starting
        at 1. They reset at midnight IST. 

        Concurrency: 
        1. A row-level lock (FOR UPDATE) is acquired on the visit FIRST. This 
           prevents double-check-ins for the same visit.
        2. An advisory lock is acquired SECOND. This serializes token assignment 
           across DIFFERENT visits for the same doctor.

        State transition: registered → checked_in

        Args:
            visit_id: The visit to check in.
            allow_early: If False, enforces the CHECKIN_EARLY_WINDOW_HOURS rule.

        Returns:
            The updated Visit with token_number, check_in_time, and status set.

        Raises:
            ValueError: If visit doesn't exist, is not 'registered', or is too early.
        """
        # 1. Acquire row lock first to serialize concurrent check-ins on THIS visit,
        # and to guarantee Row Lock -> Advisory Lock acquisition order system-wide.
        visit = (
            self.db.query(Visit)
            .filter(Visit.id == visit_id)
            .with_for_update()
            .first()
        )
        if not visit:
            raise ValueError(f"Visit {visit_id} not found")
        if visit.status != VisitStatus.registered:
            raise ValueError(
                f"Visit {visit_id} is in '{visit.status.value}' status, "
                f"expected 'registered'. Cannot check in."
            )

        # Early check-in validation (must happen inside the row lock)
        if not allow_early and visit.source == VisitSource.booked and visit.booked_slot_time is not None:
            from datetime import timedelta
            from app.core.config import settings
            now = get_ist_now()
            earliest_checkin = visit.booked_slot_time - timedelta(
                hours=settings.CHECKIN_EARLY_WINDOW_HOURS
            )
            if now < earliest_checkin:
                raise ValueError(
                    f"Too early to check in. Your appointment slot is at "
                    f"{visit.booked_slot_time.isoformat()}. "
                    f"Check-in opens at {earliest_checkin.isoformat()} "
                    f"({settings.CHECKIN_EARLY_WINDOW_HOURS} hours before your slot)."
                )

        today = get_ist_today()
        now = get_ist_now()

        # Acquire a Postgres advisory lock scoped to this doctor+date.
        # This serializes ALL concurrent token assignments for the same
        # doctor on the same day, INCLUDING the very first check-in when
        # no rows exist yet (which FOR UPDATE cannot do — it only locks
        # existing rows).
        #
        # hashtext() returns a stable int4 hash of the concatenated key.
        # pg_advisory_xact_lock() is transaction-scoped: the lock is
        # released automatically when the transaction commits or rolls
        # back — no manual unlock needed.
        lock_key = f"{visit.doctor_id}{today.isoformat()}"
        self.db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": lock_key},
        )

        # Now safely compute max token — we're the only session that can
        # reach this point for this doctor+date until we commit.
        max_token_query = (
            select(func.coalesce(func.max(Visit.token_number), 0))
            .where(Visit.doctor_id == visit.doctor_id)
            .where(Visit.visit_date == today)
        )
        max_token: int = self.db.execute(max_token_query).scalar_one()

        visit.token_number = max_token + 1
        visit.check_in_time = now
        visit.visit_date = today
        visit.status = VisitStatus.checked_in

        self.db.flush()

        # Recalculate queue positions for this doctor
        self.recalculate_queue(visit.doctor_id)

        self.db.commit()
        self.db.refresh(visit)
        return visit

    def recalculate_queue(self, doctor_id: uuid.UUID) -> list[Visit]:
        """Recalculate queue_position for all waiting visits under a doctor.

        Business rule: This is called whenever the queue state changes —
        new check-in, completion, no-show, or priority flag toggle. It
        fetches all checked-in visits for today, applies the tiered ordering
        algorithm, updates queue_position in the DB, and syncs to Redis.

        The ordering tiers are:
        1. Priority patients first (ordered by check_in_time)
        2. Non-priority patients ordered by the booked-vs-walk-in fairness
           algorithm (see _compute_queue_order for details)

        Args:
            doctor_id: The doctor whose queue to recalculate.

        Returns:
            The ordered list of visits with updated queue_position values.
        """
        today = get_ist_today()

        # Fetch all checked-in visits for this doctor today
        visits = (
            self.db.query(Visit)
            .where(Visit.doctor_id == doctor_id)
            .where(Visit.visit_date == today)
            .where(Visit.status == VisitStatus.checked_in)
            .all()
        )

        # Apply the ordering algorithm
        ordered = self._compute_queue_order(visits)

        # Update positions (1-indexed)
        for position, visit in enumerate(ordered, start=1):
            visit.queue_position = position

        self.db.flush()

        # Sync to Redis
        self._sync_to_redis(doctor_id, today, ordered)

        return ordered

    def get_live_queue(self, doctor_id: uuid.UUID) -> list[dict]:
        """Get the current live queue for a doctor.

        Business rule: Reads from Redis first (fast path for real-time
        display). Falls back to a DB query if the Redis cache is missing
        or stale. This is the read path that frontends and displays will
        hit frequently, so it should be fast.

        Args:
            doctor_id: The doctor whose queue to retrieve.

        Returns:
            A list of dicts representing queue entries, ordered by position.
        """
        today = get_ist_today()
        cache_key = self._redis_key(doctor_id, today)

        # Try Redis first
        cached = self.redis.get(cache_key)
        if cached:
            return json.loads(cached)

        # Cache miss — read from DB
        visits = (
            self.db.query(Visit)
            .join(Patient, Visit.patient_id == Patient.id)
            .where(Visit.doctor_id == doctor_id)
            .where(Visit.visit_date == today)
            .where(Visit.status == VisitStatus.checked_in)
            .order_by(Visit.queue_position.asc())
            .all()
        )

        queue_data = self._visits_to_queue_data(visits)

        # Populate cache for next read
        if queue_data:
            self.redis.set(cache_key, json.dumps(queue_data), ex=86400)

        return queue_data

    def mark_checked_in(self, visit_id: uuid.UUID, allow_early: bool = True) -> Visit:
        """Check in a patient — alias for assign_token, with early check-in logic.

        Business rule: This is the primary entry point for the check-in
        flow. It assigns a token, sets check-in time, and recalculates
        the queue. The visit must be in 'registered' status.

        Args:
            visit_id: The visit to check in.
            allow_early: If False, booked patients scanned too far in advance are rejected.

        Returns:
            The updated Visit.

        Raises:
            ValueError: If visit doesn't exist, is not in 'registered' status, or is too early.
        """
        return self.assign_token(visit_id, allow_early=allow_early)

    def mark_in_consultation(self, visit_id: uuid.UUID) -> Visit:
        """Move a patient from the queue into consultation.

        Business rule: The doctor clicks "call next" and the patient
        is moved from 'checked_in' to 'in_consultation'. This removes
        them from the active queue and triggers a recalculation so
        remaining patients' positions update.

        State transition: checked_in → in_consultation

        Args:
            visit_id: The visit to move into consultation.

        Returns:
            The updated Visit.

        Raises:
            ValueError: If visit doesn't exist or is not in 'checked_in' status.
        """
        visit = self.db.get(Visit, visit_id)
        if not visit:
            raise ValueError(f"Visit {visit_id} not found")
        if visit.status != VisitStatus.checked_in:
            raise ValueError(
                f"Visit {visit_id} is in '{visit.status.value}' status, "
                f"expected 'checked_in'. Cannot start consultation."
            )

        # Acquire a Postgres advisory lock scoped to this doctor+date.
        # This serializes ALL concurrent queue mutations for the same doctor
        # (check-ins, call-next, complete), preventing TOCTOU races.
        today = visit.visit_date or get_ist_today()
        lock_key = f"{visit.doctor_id}{today.isoformat()}"
        self.db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": lock_key},
        )

        # Ensure doctor does not already have a patient in consultation for today
        existing = (
            self.db.query(Visit.id)
            .filter(Visit.doctor_id == visit.doctor_id)
            .filter(Visit.visit_date == today)
            .filter(Visit.status == VisitStatus.in_consultation)
            .filter(Visit.id != visit_id)
            .first()
        )
        if existing:
            raise ValueError(
                f"Doctor {visit.doctor_id} already has a patient in consultation. "
                "Complete the current consultation before calling next."
            )

        visit.status = VisitStatus.in_consultation
        visit.consultation_start_time = get_ist_now()
        visit.queue_position = None  # No longer in the queue

        self.db.flush()

        # Recalculate remaining queue
        self.recalculate_queue(visit.doctor_id)

        self.db.commit()
        self.db.refresh(visit)
        return visit

    def mark_completed(self, visit_id: uuid.UUID) -> Visit:
        """Mark a consultation as completed.

        Business rule: When a doctor finishes with a patient, this:
        1. Sets the visit to 'completed' with end time
        2. Calculates consultation duration
        3. Writes a row to consultation_history (training data for
           future wait-time prediction)
        4. Updates the doctor's rolling average consultation time
        5. Recalculates the queue

        The rolling average is computed as: total duration of all
        consultations for this doctor / total count. This is a true
        average, not an exponential moving average — simpler to reason
        about and sufficient until we have enough data for ML.

        State transition: in_consultation → completed

        Args:
            visit_id: The visit to mark completed.

        Returns:
            The updated Visit.

        Raises:
            ValueError: If visit doesn't exist or is not in 'in_consultation' status.
        """
        visit = self.db.get(Visit, visit_id)
        if not visit:
            raise ValueError(f"Visit {visit_id} not found")
        if visit.status != VisitStatus.in_consultation:
            raise ValueError(
                f"Visit {visit_id} is in '{visit.status.value}' status, "
                f"expected 'in_consultation'. Cannot complete."
            )

        # Acquire advisory lock before modifying the queue state
        today = visit.visit_date or get_ist_today()
        lock_key = f"{visit.doctor_id}{today.isoformat()}"
        self.db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
            {"key": lock_key},
        )

        now = get_ist_now()
        visit.status = VisitStatus.completed
        visit.consultation_end_time = now

        # Calculate duration
        if visit.consultation_start_time:
            duration = (now - visit.consultation_start_time).total_seconds() / 60.0
        else:
            duration = 0.0

        # Record consultation history for future ML training
        start_time_ist = visit.consultation_start_time or now
        history = ConsultationHistory(
            doctor_id=visit.doctor_id,
            visit_id=visit.id,
            duration_minutes=round(duration, 2),
            day_of_week=start_time_ist.weekday(),
            hour_of_day=start_time_ist.hour,
        )
        self.db.add(history)

        # Update doctor's rolling average consultation time
        self._update_doctor_avg(visit.doctor_id)

        self.db.flush()

        # Recalculate remaining queue
        self.recalculate_queue(visit.doctor_id)

        self.db.commit()
        self.db.refresh(visit)
        return visit

    def mark_no_show(self, visit_id: uuid.UUID) -> Visit:
        """Mark a patient as no-show, removing them from the queue.

        Business rule: If a patient's token is called but they don't
        appear, reception marks them as no-show. This removes them from
        the active queue and triggers a recalculation so remaining
        patients move up.

        State transition: checked_in → no_show

        Args:
            visit_id: The visit to mark as no-show.

        Returns:
            The updated Visit.

        Raises:
            ValueError: If visit doesn't exist or is not in 'checked_in' status.
        """
        visit = self.db.get(Visit, visit_id)
        if not visit:
            raise ValueError(f"Visit {visit_id} not found")
        if visit.status != VisitStatus.checked_in:
            raise ValueError(
                f"Visit {visit_id} is in '{visit.status.value}' status, "
                f"expected 'checked_in'. Cannot mark no-show."
            )

        visit.status = VisitStatus.no_show
        visit.queue_position = None

        self.db.flush()

        # Recalculate remaining queue
        self.recalculate_queue(visit.doctor_id)

        self.db.commit()
        self.db.refresh(visit)
        return visit

    def set_priority(self, visit_id: uuid.UUID, priority: bool) -> Visit:
        """Set or clear the priority flag on a visit.

        Business rule: Reception can manually flag a patient as priority
        (e.g., elderly, pregnant, disabled). Priority patients go to the
        front of the queue, ordered by check_in_time among themselves.
        Clearing the flag moves the patient back into normal ordering.

        This triggers a full queue recalculation for the doctor.

        Args:
            visit_id: The visit to update.
            priority: True to set priority, False to clear it.

        Returns:
            The updated Visit.

        Raises:
            ValueError: If visit doesn't exist.
        """
        visit = self.db.get(Visit, visit_id)
        if not visit:
            raise ValueError(f"Visit {visit_id} not found")

        visit.priority_flag = priority

        self.db.flush()

        # Recalculate queue if the visit is still in the active queue
        if visit.status == VisitStatus.checked_in:
            self.recalculate_queue(visit.doctor_id)

        self.db.commit()
        self.db.refresh(visit)
        return visit

    # ──────────────────────────────────────────────
    # Core ordering algorithm (the most important function in the codebase)
    # ──────────────────────────────────────────────

    def _compute_queue_order(self, visits: list[Visit]) -> list[Visit]:
        """Compute the ordering of visits in the queue.

        This is THE queue ordering function. All ordering logic is here,
        in one place. If you need to change how patients are ordered,
        this is the only function to modify.

        Ordering tiers (applied in this order):

        Tier 1 — Priority patients:
            Patients with priority_flag=True go first. Among priority
            patients, they are ordered by check_in_time ascending
            (first to check in goes first, preserving FIFO within
            the priority tier).

        Tier 2 — Non-priority patients (booked-vs-walk-in fairness):
            Among non-priority patients, we apply a fairness merge:
            - Booked patients whose booked_slot_time is within the
              configured slot window get a boost: they can be placed
              ahead of walk-in patients who checked in AFTER them.
            - BUT a booked patient CANNOT jump ahead of a walk-in who
              has been waiting >= WALK_IN_WAIT_THRESHOLD_MINUTES. This
              prevents late booked patients from infinitely blocking
              the queue.
            - A booked patient whose slot is outside the window (they
              arrived very late) is treated as a walk-in for ordering
              purposes and sorted purely by check_in_time.
            - Within each sub-group, ordering is by check_in_time ASC.

        Args:
            visits: All checked-in visits for a doctor today. These are
                    the visits that should appear in the queue.

        Returns:
            The visits sorted in queue order (position 1 = next to be called).
        """
        now = get_ist_now()

        # Tier 1: Split into priority and non-priority
        priority_visits = sorted(
            [v for v in visits if v.priority_flag],
            key=lambda v: v.check_in_time or now,
        )
        non_priority_visits = [v for v in visits if not v.priority_flag]

        # Tier 2: Apply booked-vs-walk-in fairness merge
        merged_non_priority = self._merge_booked_walkin(non_priority_visits, now)

        return priority_visits + merged_non_priority

    def _merge_booked_walkin(
        self, visits: list[Visit], now
    ) -> list[Visit]:
        """Merge booked and walk-in patients with fairness rules.

        This implements the booked-vs-walk-in fairness algorithm:

        1. Separate visits into:
           - booked_in_window: Booked patients within their slot window
           - others: Walk-in patients + booked patients outside their window

        2. Sort each group by check_in_time ASC.

        3. Merge using the fairness rule: a booked-in-window patient can
           be placed ahead of walk-ins who checked in after them, BUT NOT
           ahead of walk-ins who have been waiting >= threshold.

        The threshold is configurable via WALK_IN_WAIT_THRESHOLD_MINUTES
        in settings.

        Args:
            visits: Non-priority visits to merge.
            now: Current IST datetime.

        Returns:
            Merged and fairly ordered list of visits.
        """
        early_window = timedelta(minutes=settings.BOOKED_SLOT_EARLY_WINDOW_MINUTES)
        late_window = timedelta(minutes=settings.BOOKED_SLOT_LATE_WINDOW_MINUTES)
        wait_threshold = timedelta(minutes=settings.WALK_IN_WAIT_THRESHOLD_MINUTES)

        booked_in_window = []
        others = []

        for v in visits:
            if (
                v.source == VisitSource.booked
                and v.booked_slot_time is not None
                and (v.booked_slot_time - early_window) <= now <= (v.booked_slot_time + late_window)
            ):
                booked_in_window.append(v)
            else:
                # Walk-ins, and booked patients outside their slot window
                others.append(v)

        # Sort each group by check_in_time
        booked_in_window.sort(key=lambda v: v.check_in_time or now)
        others.sort(key=lambda v: v.check_in_time or now)

        # Merge with fairness: booked can go ahead of walk-ins who
        # checked in after them, but not ahead of long-waiters.
        result: list[Visit] = []
        bi = 0  # index into booked_in_window
        oi = 0  # index into others

        while bi < len(booked_in_window) and oi < len(others):
            booked = booked_in_window[bi]
            other = others[oi]

            booked_checkin = booked.check_in_time or now
            other_checkin = other.check_in_time or now
            other_wait_time = now - other_checkin

            if other_wait_time >= wait_threshold:
                # This walk-in/other has waited too long — booked patient
                # cannot jump them regardless of slot time.
                result.append(other)
                oi += 1
            elif booked_checkin <= other_checkin:
                # Booked patient checked in before/same as this other —
                # booked goes first (they have slot priority AND checked in
                # earlier).
                result.append(booked)
                bi += 1
            else:
                # Booked checked in after this other, but other hasn't
                # waited past threshold. Booked still gets slot priority.
                result.append(booked)
                bi += 1

        # Append remaining from whichever list isn't exhausted
        result.extend(booked_in_window[bi:])
        result.extend(others[oi:])

        return result

    # ──────────────────────────────────────────────
    # Redis sync
    # ──────────────────────────────────────────────

    def _sync_to_redis(
        self, doctor_id: uuid.UUID, today, ordered_visits: list[Visit]
    ) -> None:
        """Sync the computed queue order to Redis.

        Redis is a cache/read-optimization layer. The data stored here
        is always a derivative of what's in Postgres. After every
        recalculation, we overwrite the Redis key with the fresh queue
        state. TTL is 24 hours (keys auto-expire after the day ends).

        Key pattern: queue:doctor:{doctor_id}:{YYYY-MM-DD}

        Args:
            doctor_id: The doctor whose queue to cache.
            today: The IST date.
            ordered_visits: The visits in queue order.
        """
        cache_key = self._redis_key(doctor_id, today)
        queue_data = self._visits_to_queue_data(ordered_visits)
        self.redis.set(cache_key, json.dumps(queue_data), ex=86400)

    def _redis_key(self, doctor_id: uuid.UUID, date_val) -> str:
        """Build the Redis cache key for a doctor's daily queue."""
        return f"queue:doctor:{doctor_id}:{date_val.isoformat()}"

    # ──────────────────────────────────────────────
    # Helpers
    # ──────────────────────────────────────────────

    def _visits_to_queue_data(self, visits: list[Visit]) -> list[dict]:
        """Convert Visit objects to serializable dicts for Redis/API.

        Eagerly loads the patient name to avoid lazy-loading issues
        when serializing outside a session context.
        """
        result = []
        for v in visits:
            # Ensure patient is loaded
            patient = self.db.get(Patient, v.patient_id)
            patient_name = patient.name if patient else "Unknown"

            result.append({
                "visit_id": str(v.id),
                "patient_id": str(v.patient_id),
                "patient_name": patient_name,
                "token_number": v.token_number,
                "queue_position": v.queue_position,
                "source": v.source.value if v.source else None,
                "status": v.status.value if v.status else None,
                "priority_flag": v.priority_flag,
                "check_in_time": v.check_in_time.isoformat() if v.check_in_time else None,
                "booked_slot_time": v.booked_slot_time.isoformat() if v.booked_slot_time else None,
            })
        return result

    def _update_doctor_avg(self, doctor_id: uuid.UUID) -> None:
        """Update a doctor's rolling average consultation time.

        Business rule: After each completed consultation, recompute the
        average across ALL consultations for this doctor. This is a true
        arithmetic mean — simple to understand and sufficient until there's
        enough data to justify a more sophisticated model (e.g., exponential
        moving average or per-hour averages).

        Args:
            doctor_id: The doctor to update.
        """
        avg_query = (
            select(func.avg(ConsultationHistory.duration_minutes))
            .where(ConsultationHistory.doctor_id == doctor_id)
        )
        avg_duration = self.db.execute(avg_query).scalar_one_or_none()

        if avg_duration is not None:
            doctor = self.db.get(Doctor, doctor_id)
            if doctor:
                doctor.avg_consultation_minutes = round(float(avg_duration), 2)
