"""
Verifies every backend response that the frontend /checkin/[visitId] page
handles, and confirms the detail strings match the frontend's detection logic.

Run: PYTHONPATH=. python scripts/verify_frontend_states.py
Requires: backend running at http://localhost:8000, docker compose up -d
"""

import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BASE = "http://localhost:8000/api/v1"


def api(method, path, body=None):
    url = f"{BASE}{path}"
    data = json.dumps(body).encode() if body else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


def check(label, condition, got=None):
    status = "OK" if condition else "FAIL"
    suffix = f"  (got: {got})" if got is not None and not condition else ""
    print(f"  [{status}] {label}{suffix}")
    return condition


all_ok = True


def section(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


# ── Setup: create a doctor ─────────────────────────────────────────────
section("Setup")
status, doc = api("POST", "/doctors", {
    "name": "Dr. Frontend Test",
    "department": "General Medicine",
    "avg_consultation_minutes": 15,
})
check("doctor created", status == 201)
doc_id = doc["id"]
print(f"  doctor_id: {doc_id}")

# ── State 1: fresh registration + check-in (200) ──────────────────────
section("State 1: Fresh check-in → 200")
_, reg = api("POST", "/register/walkin", {
    "name": "FE Test Patient",
    "phone": "9700000001",
    "doctor_id": doc_id,
})
visit_id = reg["visit_id"]
print(f"  visit_id: {visit_id}")

status, checkin = api("POST", f"/checkin/{visit_id}")
all_ok &= check("POST /checkin returns 200", status == 200)
all_ok &= check("has token_number", "token_number" in checkin)
all_ok &= check("has patients_ahead", "patients_ahead" in checkin)
all_ok &= check("has doctor_name", checkin.get("doctor_name") == "Dr. Frontend Test")

status, st = api("GET", f"/visits/{visit_id}/status")
all_ok &= check("GET /status returns 200", status == 200)
all_ok &= check("status=checked_in", st.get("status") == "checked_in")
all_ok &= check("your_turn=false", st.get("your_turn") is False)
all_ok &= check("wait_estimate present", st.get("wait_estimate") is not None)

# ── State 2: double-scan → 409 with 'scanned' in detail ───────────────
section("State 2: Double-scan → 409")
status, err = api("POST", f"/checkin/{visit_id}")
all_ok &= check("POST /checkin returns 409", status == 409)
detail = err.get("detail", "").lower()
all_ok &= check("detail contains 'scanned' (frontend detects already-checked-in)", 
                "scanned" in detail, detail)
# Confirm frontend re-fetch path: GET /status still works
status, st2 = api("GET", f"/visits/{visit_id}/status")
all_ok &= check("GET /status still returns status after 409", status == 200)
all_ok &= check("still checked_in", st2.get("status") == "checked_in")

# ── State 3: 404 invalid visit_id ─────────────────────────────────────
section("State 3: Invalid visit_id → 404")
status, err = api("POST", "/checkin/00000000-0000-0000-0000-000000000000")
all_ok &= check("returns 404", status == 404)

# ── State 4: too-early booked appointment → 409 ───────────────────────
section("State 4: Too-early booked → 409")
slot = (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat()
_, reg2 = api("POST", "/register/booked", {
    "name": "Early Bird",
    "phone": "9700000002",
    "doctor_id": doc_id,
    "booked_slot_time": slot,
})
early_visit_id = reg2["visit_id"]
status, err = api("POST", f"/checkin/{early_visit_id}")
all_ok &= check("returns 409", status == 409)
detail = err.get("detail", "").lower()
all_ok &= check("detail contains 'early' (frontend detects too-early path)", 
                "early" in detail, detail)

# ── State 5: your_turn + polling stops ────────────────────────────────
section("State 5: your_turn=True after call-next")
status, _ = api("POST", f"/queue/call-next/{visit_id}")
all_ok &= check("call-next returns 200", status == 200)
status, st3 = api("GET", f"/visits/{visit_id}/status")
all_ok &= check("your_turn=True", st3.get("your_turn") is True)
all_ok &= check("wait_estimate=null when in_consultation", st3.get("wait_estimate") is None)

# ── State 6: completed ────────────────────────────────────────────────
section("State 6: completed")
status, _ = api("POST", f"/queue/complete/{visit_id}")
all_ok &= check("complete returns 200", status == 200)
status, st4 = api("GET", f"/visits/{visit_id}/status")
all_ok &= check("status=completed", st4.get("status") == "completed")
all_ok &= check("wait_estimate=null when completed", st4.get("wait_estimate") is None)

# ── State 7: doctor on_break warning ──────────────────────────────────
section("State 7: doctor on_break → inactive_warning")
_, reg3 = api("POST", "/register/walkin", {
    "name": "Break Test",
    "phone": "9700000003",
    "doctor_id": doc_id,
})
v3 = reg3["visit_id"]
api("POST", f"/checkin/{v3}")
api("PATCH", f"/doctors/{doc_id}/status", {"status": "on_break"})
status, st5 = api("GET", f"/visits/{v3}/status")
est = st5.get("wait_estimate")
all_ok &= check("doctor_status=on_break in response", st5.get("doctor_status") == "on_break")
all_ok &= check("wait_estimate present", est is not None)
all_ok &= check("doctor_inactive_warning non-null", est is not None and est.get("doctor_inactive_warning") is not None)
if est:
    print(f"  warning text: {est['doctor_inactive_warning']}")

# ── Summary ───────────────────────────────────────────────────────────
section("Summary")
if all_ok:
    print("  All checks passed. Backend contracts match frontend handling.")
else:
    print("  SOME CHECKS FAILED — review output above.")
    sys.exit(1)
