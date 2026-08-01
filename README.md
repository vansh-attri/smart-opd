# Smart OPD Patient Journey System — Backend

A FastAPI backend for hospital OPD (outpatient department) queue management.
Patients register (booked or walk-in), check in, get a digital token, and enter
a priority-aware queue. Reception manages the queue, doctors call the next
patient with one click.

## Tech Stack

- **Backend**: FastAPI (Python 3.11+)
- **Database**: PostgreSQL 16 (via SQLAlchemy ORM + Alembic migrations)
- **Cache**: Redis 7 (live queue state cache)
- **Timezone**: IST (Asia/Kolkata) — hardcoded, not server-local

## Quick Start

### 1. Start infrastructure

```bash
docker compose up -d
```

This starts PostgreSQL (port 5433) and Redis (port 6379), and creates both
`opd_db` (dev) and `opd_test` (test) databases.

> **Note**: Port 5433 is used to avoid conflict with a local PostgreSQL on 5432. If you don't have a local PG, you can change it to 5432 in `docker-compose.yml` and `.env`.

### 2. Set up Python environment

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. Configure environment

```bash
cp .env.example .env
# Edit .env if needed (defaults work with docker-compose)
```

### 4. Run database migrations

```bash
alembic upgrade head
```

### 5. Start the server

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

API docs available at: http://localhost:8000/docs

## Running Tests

Tests require the PostgreSQL test database (started by `docker compose up -d`).

```bash
pytest tests/ -v
```

Run only queue engine tests:

```bash
pytest tests/test_queue_service.py -v
```

Run only registration tests:

```bash
pytest tests/test_registration.py -v
```

Run only Step 2b tests:

```bash
pytest tests/test_checkin_and_status.py -v
```

Run only Step 3 prediction tests:

```bash
pytest tests/test_prediction.py -v
```

## API Endpoints

All endpoints under `/api/v1/`.

### Check-in and Live Queue (Step 2b)

#### QR Check-in (patient-facing)

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/checkin/{visit_id}` | Scan QR → check in, get token |

Fires when a patient scans their QR code. Handles all error cases explicitly:

- Visit not found → 404
- Already checked in / completed / no-show / cancelled → 409 with current status
- Booked visit scanned more than `CHECKIN_EARLY_WINDOW_HOURS` before slot → 409
- Otherwise → assigns token, enters queue, returns confirmation

**Response:**
```json
{
  "visit_id": "<uuid>",
  "token_number": 3,
  "queue_position": 3,
  "patients_ahead": 2,
  "doctor_name": "Dr. Sharma"
}
```

Safe to call twice — second call returns 409, no duplicate token.

#### Patient waiting-room status (patient-facing, poll every 15–30s)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/visits/{visit_id}/status` | Visit status for phone screen |

Reads queue state from Redis (falls back to Postgres on cache miss).

**Response:**
```json
{
  "visit_id": "<uuid>",
  "status": "checked_in",
  "token_number": 3,
  "queue_position": 3,
  "patients_ahead": 2,
  "doctor_name": "Dr. Sharma",
  "doctor_status": "available",
  "your_turn": false
}
```

`your_turn` is `true` only when `status == "in_consultation"` for this visit — lets the frontend show "please proceed to the room" distinctly.

#### Queue summary (waiting-room display / reception overview)

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/queue/{doctor_id}/summary` | Lightweight summary, safe to poll frequently |

**Response:**
```json
{
  "doctor_id": "<uuid>",
  "date": "2026-07-31",
  "total_waiting": 4,
  "in_consultation_token": 2,
  "last_completed_token": 1
}
```

Intentionally small — returns counts only, not every patient's details. `total_waiting` reads from Redis; the two token fields are direct scalar Postgres queries.

### Registration (Step 2a)

Two flows that create a patient (reusing an existing record if the phone number
is already on file) and a visit in `status=registered`. Both return the visit
details and a QR code for check-in.

| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/register/booked` | Register a booked appointment |
| POST | `/api/v1/register/walkin` | Register a walk-in patient |

**Booked registration request body:**
```json
{
  "name": "Anita Sharma",
  "phone": "9876543210",
  "email": "anita@example.com",
  "doctor_id": "<uuid>",
  "booked_slot_time": "2026-07-29T10:30:00+05:30"
}
```

**Walk-in registration request body:**
```json
{
  "name": "Rajesh Kumar",
  "phone": "9876543210",
  "doctor_id": "<uuid>"
}
```

**Response** (both endpoints):
```json
{
  "visit_id": "<uuid>",
  "source": "booked",
  "status": "registered",
  "booked_slot_time": "2026-07-29T10:30:00+05:30",
  "created_at": "...",
  "patient": { "id": "...", "name": "...", "phone": "...", "email": null },
  "doctor":  { "id": "...", "name": "...", "department": "...", "status": "available" },
  "qr_code_base64": "<base64-encoded PNG>"
}
```

#### QR Code

- Every registration response embeds a base64-encoded PNG QR code in the
  `qr_code_base64` field. The frontend can render it immediately as
  `<img src="data:image/png;base64,<value>">` without a second request.
- The QR encodes the URL: `{FRONTEND_BASE_URL}/checkin/{visit_id}`
  (default: `http://localhost:3000/checkin/<visit_id>`)
- A standalone image endpoint is also available for kiosks / `<img src="">` use:

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/visits/{visit_id}/qr` | Raw PNG QR code (`Content-Type: image/png`) |

QR codes are generated on-demand and never stored — the check-in URL can be
regenerated at any time from the `visit_id` alone.

### Doctors
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/doctors` | Create doctor |
| GET | `/api/v1/doctors` | List doctors |
| GET | `/api/v1/doctors/{id}` | Get doctor |

### Patients
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/patients` | Create patient |
| GET | `/api/v1/patients/{id}` | Get patient |

### Visits
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/visits` | Register visit (raw — use `/register/*` instead) |
| GET | `/api/v1/visits/{id}` | Get visit |
| GET | `/api/v1/visits/{id}/qr` | Get QR code PNG for a visit |

### Queue Operations
| Method | Path | Description |
|--------|------|-------------|
| POST | `/api/v1/queue/check-in/{visit_id}` | Check in → assign token |
| POST | `/api/v1/queue/call-next/{visit_id}` | Start consultation |
| POST | `/api/v1/queue/complete/{visit_id}` | Complete consultation |
| POST | `/api/v1/queue/no-show/{visit_id}` | Mark no-show |
| PATCH | `/api/v1/queue/priority/{visit_id}` | Set/clear priority |
| GET | `/api/v1/queue/{doctor_id}` | Get live queue |

## Wait-Time Estimation (Step 3)

The `wait_estimate` field in `GET /api/v1/visits/{visit_id}/status` is populated for `checked_in` visits. It is `null` for all other statuses.

**This is a heuristic, not a machine-learning model.** No scikit-learn, no training pipeline, no model files. The estimate is pure arithmetic on data already in Postgres.

### How it works

1. Fetch the most recent `PREDICTION_HISTORY_WINDOW` (default 30) completed consultations for this doctor from `consultation_history`.
2. **Cold start** (fewer than `COLD_START_THRESHOLD` = 5 rows): use a wide fixed range — `0.7×` to `1.5×` of `avg_consultation_minutes` per patient ahead. Confidence = `"low"`.
3. **Enough data**: compute mean and standard deviation of those durations. Range = `[mean − std_dev, mean + std_dev]` per patient, clamped so lower ≥ 50% of mean. Confidence = `"medium"` (5–14 rows) or `"high"` (≥ 15 rows).
4. **Time-of-day refinement**: if ≥ 10 history rows exist for the current hour, use the hour-specific mean instead of the overall mean.
5. **In-progress adjustment**: if a consultation is currently active, subtract the elapsed time from that slot's contribution (floored at `IN_PROGRESS_FLOOR_MINUTES` = 2 min so it never goes negative).
6. Multiply by `patients_ahead` to get the total range.
7. If `doctor.status` is `on_break` or `off_duty`, `doctor_inactive_warning` is set — the estimate is produced normally but may be understated since break duration is unknown.

**`estimated_ready_time`** is `now + upper_bound_minutes` in IST — a conservative "no later than" time.

```json
"wait_estimate": {
  "patients_ahead": 2,
  "lower_bound_minutes": 22.5,
  "upper_bound_minutes": 37.5,
  "confidence": "high",
  "estimated_ready_time": "2026-07-31T11:45:00+05:30",
  "doctor_inactive_warning": null
}
```

## Queue Ordering Logic

Patients are ordered in three tiers:

1. **Priority patients** — flagged by reception (elderly, pregnant, etc.), ordered by check-in time
2. **Booked patients within slot window** — get a boost over walk-ins, but cannot jump walk-ins who have waited ≥ 20 min (configurable)
3. **Walk-ins and late booked patients** — ordered by check-in time

## Configuration

Via `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `postgresql://...` | PostgreSQL connection |
| `TEST_DATABASE_URL` | `postgresql://...` | Test DB connection |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection |
| `WALK_IN_WAIT_THRESHOLD_MINUTES` | `20` | Walk-in wait protection |
| `BOOKED_SLOT_EARLY_WINDOW_MINUTES` | `15` | How early a booked patient's window starts |
| `BOOKED_SLOT_LATE_WINDOW_MINUTES` | `20` | How late a booked patient can arrive |
| `FRONTEND_BASE_URL` | `http://localhost:3000` | Base URL embedded in QR check-in links |
| `CHECKIN_EARLY_WINDOW_HOURS` | `2` | How many hours before slot a booked patient may check in |
| `PREDICTION_HISTORY_WINDOW` | `30` | Recent consultation rows sampled for wait-time mean/std-dev |
| `COLD_START_THRESHOLD` | `5` | Min rows before std-dev estimate is used; below this = wide fallback range |
| `MEDIUM_CONFIDENCE_THRESHOLD` | `15` | Min rows for confidence="high"; between 5 and 15 = "medium" |
| `IN_PROGRESS_FLOOR_MINUTES` | `2.0` | Minimum remaining contribution of an in-progress consultation |
| `DEBUG` | `true` | Enable debug mode |
