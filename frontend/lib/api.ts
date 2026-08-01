/**
 * API client for the Smart OPD backend.
 *
 * Types mirror the exact Pydantic schemas in app/schemas/queue.py.
 * Field names are taken directly from the Python source — do not rename them.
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
