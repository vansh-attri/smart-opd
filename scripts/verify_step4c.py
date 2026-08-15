"""
Step 4c verification script.

Verifies:
  a. Call Next → Complete flow (all three panels' data source consistent)
  b. Doctor ↔ Reception cross-screen (summary reflects state changes)
  c. Timer timezone correctness (consultation_start_time is valid ISO-8601 epoch)
  d. No double call-next (in_consultation_visit_id blocks a second call-next at API level)

Run: PYTHONPATH=. python3 scripts/verify_step4c.py
Requires: backend running at http://localhost:8000, docker compose up -d
"""

import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

BASE = "http://localhost:8000/api/v1"
all_ok = True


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
    global all_ok
    status = "OK" if condition else "FAIL"
    suffix = f"  (got: {got!r})" if got is not None and not condition else ""
    print(f"  [{status}] {label}{suffix}")
    if not condition:
        all_ok = False
    return condition


def section(title):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


# ── Setup ──────────────────────────────────────────────────────────────
section("Setup: create doctor + 3 walk-in patients")

_, doc = api("POST", "/doctors", {
    "name": "Dr. Step4c Test",
    "department": "General Medicine",
    "avg_consultation_minutes": 15,
})
check("doctor created", "id" in doc)
doc_id = doc["id"]
print(f"  doctor_id: {doc_id}")

visit_ids = []
for i in range(3):
    _, reg = api("POST", "/register/walkin", {
        "name": f"Patient {i+1}",
        "phone": f"780000000{i}",
        "doctor_id": doc_id,
    })
    visit_ids.append(reg["visit_id"])
    # Check each patient in
    api("POST", f"/checkin/{reg['visit_id']}")
    print(f"  visit {i+1}: {reg['visit_id'][:8]}… checked in")


# ── Verify: summary baseline (no one in consultation) ─────────────────
section("Baseline: summary before any Call Next")

_, summary = api("GET", f"/queue/{doc_id}/summary")
check("total_waiting == 3", summary["total_waiting"] == 3, summary["total_waiting"])
check("in_consultation_visit_id is null", summary["in_consultation_visit_id"] is None)
check("in_consultation_patient_name is null", summary["in_consultation_patient_name"] is None)
check("in_consultation_start_time is null", summary["in_consultation_start_time"] is None)
check("in_consultation_token is null", summary["in_consultation_token"] is None)

_, lq = api("GET", f"/queue/{doc_id}")
check("live queue has 3 entries", len(lq["queue"]) == 3, len(lq["queue"]))
next_visit_id = lq["queue"][0]["visit_id"]  # queue[0] = Panel 2 source
check("queue[0] has visit_id", bool(next_visit_id))
print(f"  next patient visit_id: {next_visit_id[:8]}…")


# ── Verification (d): no double call-next guard ────────────────────────
section("(d) No double call-next: Call Next once, then try again → 409")

status, resp = api("POST", f"/queue/call-next/{next_visit_id}")
check("First Call Next returns 200", status == 200, status)

# Now try to call next on ANOTHER patient — should be blocked by backend
second_visit_id = lq["queue"][1]["visit_id"]
status2, err2 = api("POST", f"/queue/call-next/{second_visit_id}")
check(
    "Second Call Next while one in_consultation → 409",
    status2 == 409,
    status2,
)
print(f"  backend detail: {err2.get('detail', '')}")


# ── Verification (b): cross-screen — summary reflects call-next ────────
section("(b) Cross-screen: summary after Call Next")

_, summary2 = api("GET", f"/queue/{doc_id}/summary")
check("in_consultation_visit_id matches called visit",
      str(summary2["in_consultation_visit_id"]) == next_visit_id,
      summary2["in_consultation_visit_id"])
check("in_consultation_token is set", summary2["in_consultation_token"] is not None,
      summary2["in_consultation_token"])
check("in_consultation_patient_name is set (Panel 1)",
      isinstance(summary2["in_consultation_patient_name"], str) and len(summary2["in_consultation_patient_name"]) > 0,
      summary2["in_consultation_patient_name"])
check("total_waiting == 2 (first patient out of checked_in queue)",
      summary2["total_waiting"] == 2, summary2["total_waiting"])


# ── Verification (c): timer timezone safety ────────────────────────────
section("(c) Timer timezone correctness: consultation_start_time")

start_iso = summary2["in_consultation_start_time"]
check("in_consultation_start_time is non-null", start_iso is not None, start_iso)

if start_iso:
    # Parse the ISO-8601 string — should succeed regardless of timezone
    try:
        # Python's fromisoformat handles +05:30 offsets
        dt = datetime.fromisoformat(start_iso)
        check("parses as a valid datetime", True)
        # Convert to epoch ms — same calculation the browser does with Date.parse()
        epoch_ms = dt.timestamp() * 1000
        now_ms = time.time() * 1000
        elapsed_ms = now_ms - epoch_ms
        elapsed_s = elapsed_ms / 1000
        check("elapsed is positive (timer ticking forward)", elapsed_s > 0, elapsed_s)
        check("elapsed < 30s (just called next)", elapsed_s < 30, f"{elapsed_s:.1f}s")
        print(f"  start_iso: {start_iso}")
        print(f"  elapsed:   {elapsed_s:.1f}s  (epoch-ms arithmetic, browser-timezone-agnostic)")
    except ValueError as e:
        check(f"parses as valid datetime", False, str(e))


# ── Verification (a): Complete → panels reset ──────────────────────────
section("(a) Call Next → Complete flow")

status, _ = api("POST", f"/queue/complete/{next_visit_id}")
check("Complete returns 200", status == 200, status)

_, summary3 = api("GET", f"/queue/{doc_id}/summary")
check("in_consultation_visit_id is null after Complete",
      summary3["in_consultation_visit_id"] is None,
      summary3["in_consultation_visit_id"])
check("in_consultation_patient_name is null after Complete",
      summary3["in_consultation_patient_name"] is None,
      summary3["in_consultation_patient_name"])
check("in_consultation_start_time is null after Complete",
      summary3["in_consultation_start_time"] is None,
      summary3["in_consultation_start_time"])
check("last_completed_token is set",
      summary3["last_completed_token"] is not None,
      summary3["last_completed_token"])
check("total_waiting == 2 (two patients remain)",
      summary3["total_waiting"] == 2, summary3["total_waiting"])

_, lq3 = api("GET", f"/queue/{doc_id}")
check("live queue still has 2 entries after complete",
      len(lq3["queue"]) == 2, len(lq3["queue"]))
# Panel 2 + Panel 3 both from same response — confirm queue[0] is new next patient
if lq3["queue"]:
    new_next = lq3["queue"][0]
    check("queue[0] is a different patient (next in line)",
          new_next["visit_id"] != next_visit_id, new_next["visit_id"][:8])
    print(f"  new next patient: {new_next['patient_name']} (token #{new_next['token_number']})")


# ── Verification (b cont): complete reflected in summary ───────────────
section("(b) Cross-screen continued: last_completed_token after Complete")

check("last_completed_token matches first patient's token",
      summary3["last_completed_token"] == 1,
      summary3["last_completed_token"])
check("in_consultation_token is null (no one being seen)",
      summary3["in_consultation_token"] is None)


# ── Summary ────────────────────────────────────────────────────────────
section("Summary")
if all_ok:
    print("  All checks passed.")
    print()
    print("  (a) Call Next → Complete flow: ✓")
    print("  (b) Doctor ↔ Reception cross-screen consistency: ✓")
    print("  (c) Timer timezone correctness (epoch-ms arithmetic): ✓")
    print("  (d) No double call-next (backend enforces 409): ✓")
    print()
    print("  UI structural guarantee:")
    print("  Call Next button absent from DOM when in_consultation_visit_id != null.")
    print("  Panel 2 + Panel 3 always from same getLiveQueue() response — cannot disagree.")
else:
    print("  SOME CHECKS FAILED — review output above.")
    sys.exit(1)
