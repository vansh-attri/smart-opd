/**
 * API client for the Smart OPD backend.
 *
 * Types mirror the exact Pydantic schemas in app/schemas/queue.py.
 * Field names are taken directly from the Python source — do not rename them.
 *
 * Auth note (Step 5):
 *   All fetch calls include `credentials: "include"` so the browser
 *   automatically sends the httpOnly session cookie on every request.
 *   This is required for cross-origin requests (Next.js on :3000 →
 *   FastAPI on :8000) when using cookie-based auth.
 *   The backend CORS config sets allow_credentials=True + a specific
 *   allow_origins list — the two settings must be in sync.
 */

const API_BASE =
  process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

// ── Response types (field names match Python schemas exactly) ──────

/** POST /api/v1/checkin/{visit_id} → 200 */
export interface CheckinResponse {
  visit_id: string;
  token_number: number;
  queue_position: number;
  patients_ahead: number;
  doctor_name: string;
}

/** Embedded in VisitStatusResponse when status === "checked_in" */
export interface WaitEstimate {
  patients_ahead: number;
  lower_bound_minutes: number;
  upper_bound_minutes: number;
  /** Raw confidence level from backend — translate before showing to patient */
  confidence: "low" | "medium" | "high";
  /** ISO-8601 datetime string in IST */
  estimated_ready_time: string;
  /** Non-null when doctor is on_break or off_duty */
  doctor_inactive_warning: string | null;
}

/** GET /api/v1/visits/{visit_id}/status → 200 */
export interface VisitStatusResponse {
  visit_id: string;
  status:
    | "registered"
    | "checked_in"
    | "in_consultation"
    | "completed"
    | "no_show"
    | "cancelled";
  token_number: number | null;
  queue_position: number | null;
  /** null when status !== "checked_in" */
  patients_ahead: number | null;
  doctor_name: string;
  doctor_status: "available" | "in_consultation" | "on_break" | "off_duty";
  /** true only when status === "in_consultation" for this visit */
  your_turn: boolean;
  /** null unless status === "checked_in" */
  wait_estimate: WaitEstimate | null;
}

/** Shape of a 4xx/5xx error body from the backend */
export interface ApiError {
  detail: string;
}

// ── API calls ──────────────────────────────────────────────────────

export type CheckinResult =
  | { ok: true; data: CheckinResponse }
  | { ok: false; status: number; detail: string };

/**
 * POST /api/v1/checkin/{visitId}
 * Called once on page load when the patient lands on /checkin/[visitId].
 */
export async function postCheckin(visitId: string): Promise<CheckinResult> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/checkin/${visitId}`, {
      method: "POST",
      credentials: "include",
    });
    if (res.ok) {
      const data: CheckinResponse = await res.json();
      return { ok: true, data };
    }
    const err: ApiError = await res.json().catch(() => ({
      detail: res.statusText,
    }));
    return { ok: false, status: res.status, detail: err.detail };
  } catch {
    return { ok: false, status: 0, detail: "Network error" };
  }
}

export type StatusResult =
  | { ok: true; data: VisitStatusResponse }
  | { ok: false; status: number; detail: string };

/**
 * GET /api/v1/visits/{visitId}/status
 * Polled every POLL_INTERVAL_MS while the patient is waiting.
 */
export async function getVisitStatus(visitId: string): Promise<StatusResult> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/visits/${visitId}/status`, {
      // Disable Next.js cache so every poll hits the backend fresh
      cache: "no-store",
      credentials: "include",
    });
    if (res.ok) {
      const data: VisitStatusResponse = await res.json();
      return { ok: true, data };
    }
    const err: ApiError = await res.json().catch(() => ({
      detail: res.statusText,
    }));
    return { ok: false, status: res.status, detail: err.detail };
  } catch {
    return { ok: false, status: 0, detail: "Network error" };
  }
}

// ── Reception dashboard types ──────────────────────────────────────

/** GET /api/v1/doctors → 200 */
export interface DoctorResponse {
  id: string;
  name: string;
  department: string;
  avg_consultation_minutes: number;
  status: "available" | "in_consultation" | "on_break" | "off_duty";
  created_at: string;
  // Schedule fields — null if doctor hasn't configured their schedule yet
  working_days: number[] | null;
  slot_start_time: string | null;
  slot_end_time: string | null;
  slot_duration_minutes: number | null;
}

/** GET /api/v1/doctors/{doctorId}/slots?date=YYYY-MM-DD → 200 */
export interface SlotResponse {
  /** ISO-8601 datetime string with IST timezone offset */
  slot_datetime: string;
  /** Human-readable label e.g. "9:00 AM" */
  label: string;
  /** True if already booked — show as unavailable */
  booked: boolean;
}

/** A single entry in GET /api/v1/queue/{doctor_id} */
export interface QueueEntry {
  visit_id: string;
  patient_id: string;
  patient_name: string;
  token_number: number | null;
  queue_position: number;
  /** "booked" or "walk_in" — exact strings from backend */
  source: "booked" | "walk_in";
  status: string;
  priority_flag: boolean;
  check_in_time: string | null;
  booked_slot_time: string | null;
}

/** GET /api/v1/queue/{doctor_id} → 200 */
export interface LiveQueueResponse {
  doctor_id: string;
  date: string;
  queue: QueueEntry[];
  total_waiting: number;
}

/** GET /api/v1/queue/{doctor_id}/summary → 200 */
export interface QueueSummaryResponse {
  doctor_id: string;
  date: string;
  total_waiting: number;
  in_consultation_token: number | null;
  /** visit_id of the patient currently in consultation — needed for Complete button */
  in_consultation_visit_id: string | null;
  /** Patient name of the visit currently in consultation — shown in Panel 1 */
  in_consultation_patient_name: string | null;
  /**
   * ISO-8601 datetime (IST) when the current consultation started.
   * Use Date.parse(in_consultation_start_time) for epoch-ms arithmetic;
   * the browser's local timezone has no effect on the elapsed duration.
   */
  in_consultation_start_time: string | null;
  last_completed_token: number | null;
}

// ── Reception API calls ────────────────────────────────────────────

/** GET /api/v1/doctors */
export async function getDoctors(): Promise<DoctorResponse[]> {
  const res = await fetch(`${API_BASE}/api/v1/doctors`, {
    cache: "no-store",
    credentials: "include",
  });
  if (!res.ok) throw new Error("Failed to load doctors");
  return res.json();
}

/** GET /api/v1/doctors/{doctorId}/slots?date=YYYY-MM-DD */
export async function getDoctorSlots(
  doctorId: string,
  date: string // YYYY-MM-DD
): Promise<SlotResponse[]> {
  const res = await fetch(
    `${API_BASE}/api/v1/doctors/${doctorId}/slots?date=${date}`,
    { cache: "no-store", credentials: "include" }
  );
  if (res.status === 409) {
    // Doctor has no schedule configured
    return [];
  }
  if (!res.ok) throw new Error("Failed to load slots");
  return res.json();
}

/** GET /api/v1/queue/{doctorId} */
export async function getLiveQueue(
  doctorId: string
): Promise<LiveQueueResponse> {
  const res = await fetch(`${API_BASE}/api/v1/queue/${doctorId}`, {
    cache: "no-store",
    credentials: "include",
  });
  if (!res.ok) throw new Error("Failed to load queue");
  return res.json();
}

/** GET /api/v1/queue/{doctorId}/summary */
export async function getQueueSummary(
  doctorId: string
): Promise<QueueSummaryResponse> {
  const res = await fetch(`${API_BASE}/api/v1/queue/${doctorId}/summary`, {
    cache: "no-store",
    credentials: "include",
  });
  if (!res.ok) throw new Error("Failed to load summary");
  return res.json();
}

/** PATCH /api/v1/queue/priority/{visitId} */
export async function setPriority(
  visitId: string,
  priority: boolean
): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/queue/priority/${visitId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ priority }),
    credentials: "include",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to set priority");
  }
}

/** POST /api/v1/queue/no-show/{visitId} */
export async function markNoShow(visitId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/queue/no-show/${visitId}`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to mark no-show");
  }
}

/** POST /api/v1/queue/call-next/{visitId} */
export async function callNext(visitId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/queue/call-next/${visitId}`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to call next patient");
  }
}

/** POST /api/v1/queue/complete/{visitId} */
export async function completeConsultation(visitId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/api/v1/queue/complete/${visitId}`, {
    method: "POST",
    credentials: "include",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to complete consultation");
  }
}

/** PATCH /api/v1/doctors/{doctorId}/status */
export async function updateDoctorStatus(
  doctorId: string,
  status: DoctorResponse["status"]
): Promise<DoctorResponse> {
  const res = await fetch(`${API_BASE}/api/v1/doctors/${doctorId}/status`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
    credentials: "include",
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail ?? "Failed to update doctor status");
  }
  return res.json();
}

// ── Patient registration types ─────────────────────────────────────

/**
 * POST /api/v1/register/booked and POST /api/v1/register/walkin → 201
 * Field names match RegistrationResponse in app/schemas/registration.py exactly.
 */
export interface RegistrationResponse {
  visit_id: string;
  source: "booked" | "walk_in";
  status: string;
  /** ISO-8601 datetime string — null for walk-ins */
  booked_slot_time: string | null;
  created_at: string;
  patient: {
    id: string;
    name: string;
    phone: string;
    email: string | null;
  };
  doctor: {
    id: string;
    name: string;
    department: string;
    status: string;
  };
  /** Base64-encoded PNG of the check-in QR code */
  qr_code_base64: string;
}

export type RegistrationResult =
  | { ok: true; data: RegistrationResponse }
  | { ok: false; status: number; detail: string };

// ── Patient registration API calls ─────────────────────────────────

/**
 * POST /api/v1/register/booked
 * No auth required — patient-facing endpoint.
 */
export async function registerBooked(payload: {
  name: string;
  phone: string;
  email?: string;
  doctor_id: string;
  booked_slot_time: string; // ISO-8601
}): Promise<RegistrationResult> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/register/booked`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      credentials: "include",
    });
    if (res.ok) {
      const data: RegistrationResponse = await res.json();
      return { ok: true, data };
    }
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    // FastAPI 422 wraps errors differently — flatten to a single string
    let detail: string = "Registration failed";
    if (err.detail) {
      if (typeof err.detail === "string") {
        detail = err.detail;
      } else if (Array.isArray(err.detail)) {
        detail = err.detail.map((e: { msg?: string }) => e.msg ?? String(e)).join("; ");
      }
    }
    return { ok: false, status: res.status, detail };
  } catch {
    return { ok: false, status: 0, detail: "Network error" };
  }
}

/**
 * POST /api/v1/register/walkin
 * No auth required — patient-facing endpoint.
 */
export async function registerWalkin(payload: {
  name: string;
  phone: string;
  email?: string;
  doctor_id: string;
}): Promise<RegistrationResult> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/register/walkin`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      credentials: "include",
    });
    if (res.ok) {
      const data: RegistrationResponse = await res.json();
      return { ok: true, data };
    }
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    let detail: string = "Registration failed";
    if (err.detail) {
      if (typeof err.detail === "string") {
        detail = err.detail;
      } else if (Array.isArray(err.detail)) {
        detail = err.detail.map((e: { msg?: string }) => e.msg ?? String(e)).join("; ");
      }
    }
    return { ok: false, status: res.status, detail };
  } catch {
    return { ok: false, status: 0, detail: "Network error" };
  }
}

// ── Auth types ─────────────────────────────────────────────────────

/** GET /api/v1/auth/me → 200 */
export interface MeResponse {
  user_id: string;
  username: string;
  role: "reception" | "doctor" | "admin";
  /** Only set when role === "doctor" */
  doctor_id: string | null;
  display_name: string;
}

// ── Auth API calls ─────────────────────────────────────────────────

/**
 * POST /api/v1/auth/login
 * Returns the user identity on success, null on failure.
 */
export async function login(
  username: string,
  password: string
): Promise<{ ok: true; user: MeResponse } | { ok: false; detail: string }> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
      credentials: "include",
    });
    if (res.ok) {
      const data = await res.json();
      return { ok: true, user: data.user as MeResponse };
    }
    const err = await res.json().catch(() => ({ detail: "Login failed" }));
    return { ok: false, detail: err.detail ?? "Login failed" };
  } catch {
    return { ok: false, detail: "Network error" };
  }
}

/**
 * POST /api/v1/auth/logout
 * Always resolves — failure is non-fatal (cookie will expire anyway).
 */
export async function logout(): Promise<void> {
  await fetch(`${API_BASE}/api/v1/auth/logout`, {
    method: "POST",
    credentials: "include",
  }).catch(() => {/* best-effort */});
}

/**
 * GET /api/v1/auth/me
 * Returns the current user or null if not authenticated.
 */
export async function getMe(): Promise<MeResponse | null> {
  try {
    const res = await fetch(`${API_BASE}/api/v1/auth/me`, {
      cache: "no-store",
      credentials: "include",
    });
    if (res.ok) return res.json();
    return null;
  } catch {
    return null;
  }
}
