"""
Verification utility for the wait-time prediction heuristic.

Creates a controlled scenario entirely in-process (no HTTP server needed,
rolls back when done) and checks that estimate_wait_time() produces the
correct numbers for the in-progress consultation case.

Scenario: 15 history rows all at 15.0 min (mean=15, std_dev=0, confidence=high),
one patient 8 minutes into a consultation, 3 patients checked in behind them.

Expected (avg=15, std_dev=0, elapsed_at_check≈8.0 min):
  remaining         = max(2, 15-8) = 7.0
  per_patient       = 15.0 (mean=15, std_dev=0)

  pos 1  patients_ahead=0  0*15 + 7 = 7.0   floor=max(7, 0) → 7.0
  pos 2  patients_ahead=1  1*15 + 7 = 22.0  floor=max(22,2) → 22.0
  pos 3  patients_ahead=2  2*15 + 7 = 37.0  floor=max(37,4) → 37.0

Run with: PYTHONPATH=. python scripts/seed_and_check.py
No side-effects — rolls back all inserted data at the end.
"""

import sys
import uuid
import math
from datetime import datetime, timedelta

sys.path.insert(0, ".")

from app.core.config import IST, get_ist_now, settings
from app.db.session import SessionLocal
from app.models.consultation_history import ConsultationHistory
from app.models.doctor import Doctor, DoctorStatus
from app.models.patient import Patient
from app.models.visit import Visit, VisitSource, VisitStatus
from app.services.prediction_service import estimate_wait_time

db = SessionLocal()
now = get_ist_now()

# Fresh doctor
doc = Doctor(
    name="Dr. InProgress2",
    department="Testing",
    avg_consultation_minutes=15.0,
    status=DoctorStatus.available,
)
db.add(doc)
db.flush()

# 15 history rows at exactly 15.0 min → mean=15, std_dev=0
for i in range(15):
    p = Patient(name=f"HP{i}", phone=f"6{i:09d}")
    db.add(p); db.flush()
    v = Visit(patient_id=p.id, doctor_id=doc.id,
              source=VisitSource.walk_in, status=VisitStatus.completed,
              visit_date=None, token_number=None,
              check_in_time=now - timedelta(hours=2),
              consultation_start_time=now - timedelta(hours=2),
              consultation_end_time=now - timedelta(hours=1))
    db.add(v); db.flush()
    h = ConsultationHistory(doctor_id=doc.id, visit_id=v.id,
                            duration_minutes=15.0,
                            day_of_week=now.weekday(), hour_of_day=now.hour)
    db.add(h)

# In-progress visit — started exactly 8 minutes ago
# We hold this timestamp and compute estimates immediately after flush.
start_time = now - timedelta(minutes=8)
ip_p = Patient(name="InProg", phone="5000000001"); db.add(ip_p); db.flush()
ip_v = Visit(patient_id=ip_p.id, doctor_id=doc.id,
             source=VisitSource.walk_in, status=VisitStatus.in_consultation,
             visit_date=now.date(), token_number=1, queue_position=None,
             check_in_time=now - timedelta(minutes=10),
             consultation_start_time=start_time)
db.add(ip_v); db.flush()

# 3 waiting visits
waiting = []
for pos in range(1, 4):
    p = Patient(name=f"WP{pos}", phone=f"500000000{pos+1}"); db.add(p); db.flush()
    v = Visit(patient_id=p.id, doctor_id=doc.id,
              source=VisitSource.walk_in, status=VisitStatus.checked_in,
              visit_date=now.date(), token_number=pos+1, queue_position=pos,
              check_in_time=now - timedelta(minutes=5))
    db.add(v); db.flush()
    waiting.append(v)

db.flush()  # everything visible in this session, no commit needed

# Compute estimates immediately — elapsed ≈ 8 min (sub-second since flush)
avg = 15.0
elapsed_at_check = (get_ist_now() - start_time).total_seconds() / 60.0
remaining = max(settings.IN_PROGRESS_FLOOR_MINUTES, avg - elapsed_at_check)

print(f"elapsed at check : {elapsed_at_check:.3f} min")
print(f"remaining        : {remaining:.3f} min  (max(2, 15-elapsed))")
print(f"per_patient      : 15.0  (mean=15, std_dev=0)")
print()

expected = [
    (0, remaining,       remaining),
    (1, 1*15 + remaining, 1*15 + remaining),
    (2, 2*15 + remaining, 2*15 + remaining),
]

for i, v in enumerate(waiting):
    est = estimate_wait_time(visit=v, doctor=doc, db=db)
    pa_exp, lo_exp, hi_exp = expected[i]
    lo_ok = abs(est.lower_bound_minutes - round(lo_exp, 1)) < 0.2
    hi_ok = abs(est.upper_bound_minutes - round(hi_exp, 1)) < 0.2

    print(f"Position {i+1}  patients_ahead={est.patients_ahead}")
    print(f"  lower: {est.lower_bound_minutes}  (expected {round(lo_exp,1)})  {'OK' if lo_ok else 'FAIL'}")
    print(f"  upper: {est.upper_bound_minutes}  (expected {round(hi_exp,1)})  {'OK' if hi_ok else 'FAIL'}")
    print(f"  confidence: {est.confidence}")
    print()

db.rollback()
db.close()
