"use client";

/**
 * /doctor/[doctorId]
 *
 * Doctor-facing queue management screen. Polls both:
 *   GET /api/v1/queue/{doctorId}/summary   — Panel 1 (current patient)
 *   GET /api/v1/queue/{doctorId}           — Panel 2 (next patient) + Panel 3 (queue preview)
 *
 * Both endpoints are always fetched together via Promise.all in a single poll()
 * call. The same poll() function is called by:
 *   1. The 5-second interval (ambient refresh)
 *   2. Immediately after Call Next fires (action refresh)
 *   3. Immediately after Complete fires (action refresh)
 *
 * This guarantees all three panels update simultaneously — Panel 2 and Panel 3
 * are derived from the same getLiveQueue() response object and can never
 * disagree within a single render.
 *
 * Timer correctness:
 *   consultation_start_time arrives from the backend as an ISO-8601 string in
 *   IST. The timer computes:
 *     elapsed = Date.now() - Date.parse(in_consultation_start_time)
 *   Both sides operate in epoch milliseconds. The browser's local timezone
 *   setting has zero effect on this arithmetic.
 *
 * No double call-next:
 *   The Call Next button is not rendered (absent from DOM) when
 *   summary.in_consultation_visit_id is non-null. The backend also enforces
 *   this with a 409 if call-next is attempted while someone is in_consultation.
 *
 * Step 7 changes:
 *   - Wrapped in StaffGuard (auth + role enforcement).
 *   - After guard clears, compare params.doctorId against user.doctor_id from
 *     the session. Mismatch → router.replace to own URL. This is a UX fix on
 *     top of the backend 403 — not a replacement for it.
 *   - Inline header removed — replaced by <StaffNav />.
 *   - All queue poll logic, panels, call-next, complete, timer UNCHANGED.
 *
 * Route stays /doctor/[doctorId] (not changed to a fixed /doctor/dashboard)
 * because:
 *   (a) login/page.tsx already routes the doctor to /doctor/{their-id}, so
 *       the correct URL is always auto-populated at login — no manual typing.
 *   (b) Keeping a param in the URL makes the mismatch-redirect logic trivial
 *       and consistent: wrong id → replace with own id.
 *   (c) Changing to a fixed route would add an extra redirect hop and break
 *       the login redirect without touching api.ts/login/page.tsx.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  callNext,
  completeConsultation,
  getDoctors,
  getLiveQueue,
  getQueueSummary,
  LiveQueueResponse,
  MeResponse,
  QueueEntry,
  QueueSummaryResponse,
} from "@/lib/api";
import { DOCTOR_POLL_INTERVAL_MS } from "@/lib/constants";
import StaffGuard from "@/components/StaffGuard";
import StaffNav from "@/components/StaffNav";

// ── Types ──────────────────────────────────────────────────────────

type LoadState =
  | { phase: "loading" }
  | { phase: "error"; message: string }
  | { phase: "ready" };

interface PollData {
  summary: QueueSummaryResponse;
  liveQueue: LiveQueueResponse;
  doctorName: string;
}

// ── Helpers ────────────────────────────────────────────────────────

/** Format elapsed seconds as MM:SS */
function formatDuration(seconds: number): string {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

function formatTime(iso: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

// ── Sub-components ─────────────────────────────────────────────────

/** Live timer — ticks every second using epoch-ms arithmetic. */
function ConsultationTimer({ startTimeIso }: { startTimeIso: string }) {
  // Date.parse returns epoch ms — timezone of browser has no effect.
  const startMs = Date.parse(startTimeIso);
  const [elapsed, setElapsed] = useState(
    Math.floor((Date.now() - startMs) / 1000)
  );

  useEffect(() => {
    const id = setInterval(() => {
      setElapsed(Math.floor((Date.now() - startMs) / 1000));
    }, 1000);
    return () => clearInterval(id);
  }, [startMs]);

  return (
    <span className="font-mono text-4xl font-bold text-indigo-700 tabular-nums">
      {formatDuration(elapsed)}
    </span>
  );
}

interface ActionButtonProps {
  label: string;
  onClick: () => void;
  loading: boolean;
  error: string | null;
  variant: "primary" | "danger";
}

function ActionButton({
  label,
  onClick,
  loading,
  error,
  variant,
}: ActionButtonProps) {
  const base =
    "w-full rounded-xl py-4 text-base font-semibold transition-all duration-150 focus:outline-none focus:ring-2 focus:ring-offset-2 disabled:opacity-50 active:scale-[0.98]";
  const colors =
    variant === "primary"
      ? "bg-indigo-600 text-white hover:bg-indigo-700 focus:ring-indigo-500"
      : "bg-red-500 text-white hover:bg-red-600 focus:ring-red-400";

  return (
    <div className="w-full">
      <button
        onClick={onClick}
        disabled={loading}
        className={`${base} ${colors}`}
      >
        {loading ? (
          <span className="flex items-center justify-center gap-2">
            <span className="inline-block w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
            {label}…
          </span>
        ) : (
          label
        )}
      </button>
      {error && (
        <p className="mt-2 text-sm text-red-600 text-center">{error}</p>
      )}
    </div>
  );
}

// ── Panel 1: Current Patient ───────────────────────────────────────

interface CurrentPatientPanelProps {
  summary: QueueSummaryResponse;
  onComplete: () => void;
  completeLoading: boolean;
  completeError: string | null;
}

function CurrentPatientPanel({
  summary,
  onComplete,
  completeLoading,
  completeError,
}: CurrentPatientPanelProps) {
  return (
    <section
      aria-label="Current patient"
      className="bg-indigo-50 border border-indigo-200 rounded-2xl p-6"
    >
      <p className="text-xs font-semibold text-indigo-500 uppercase tracking-widest mb-4">
        In Consultation
      </p>

      <div className="flex items-start justify-between gap-4 mb-6">
        <div>
          <p className="text-2xl font-bold text-slate-900 leading-tight">
            {summary.in_consultation_patient_name ?? "—"}
          </p>
          {summary.in_consultation_token != null && (
            <p className="text-sm text-slate-500 mt-0.5">
              Token #{summary.in_consultation_token}
            </p>
          )}
        </div>

        {/* Live timer */}
        <div className="text-right shrink-0">
          <p className="text-xs text-slate-400 mb-1">Duration</p>
          {summary.in_consultation_start_time ? (
            <ConsultationTimer
              startTimeIso={summary.in_consultation_start_time}
            />
          ) : (
            <span className="font-mono text-4xl font-bold text-indigo-700">
              —
            </span>
          )}
        </div>
      </div>

      {summary.in_consultation_visit_id && (
        <ActionButton
          label="Complete Consultation"
          onClick={onComplete}
          loading={completeLoading}
          error={completeError}
          variant="danger"
        />
      )}
    </section>
  );
}

// ── Panel 2: Next Patient ──────────────────────────────────────────

interface NextPatientPanelProps {
  next: QueueEntry;
  onCallNext: () => void;
  callNextLoading: boolean;
  callNextError: string | null;
}

function NextPatientPanel({
  next,
  onCallNext,
  callNextLoading,
  callNextError,
}: NextPatientPanelProps) {
  return (
    <section
      aria-label="Next patient"
      className="bg-white border border-slate-200 rounded-2xl p-6"
    >
      <p className="text-xs font-semibold text-slate-400 uppercase tracking-widest mb-4">
        Next Up
      </p>

      <div className="mb-6">
        <p className="text-2xl font-bold text-slate-900 leading-tight">
          {next.patient_name}
        </p>
        <div className="flex items-center gap-3 mt-1">
          {next.token_number != null && (
            <p className="text-sm text-slate-500">Token #{next.token_number}</p>
          )}
          <span
            className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${
              next.source === "booked"
                ? "bg-blue-100 text-blue-700"
                : "bg-slate-100 text-slate-600"
            }`}
          >
            {next.source === "booked" ? "Booked" : "Walk-in"}
          </span>
          {next.priority_flag && (
            <span className="inline-block px-2 py-0.5 rounded-full text-xs font-medium bg-amber-100 text-amber-700">
              ★ Priority
            </span>
          )}
        </div>
        {next.check_in_time && (
          <p className="text-xs text-slate-400 mt-1">
            Checked in at {formatTime(next.check_in_time)}
          </p>
        )}
      </div>

      <ActionButton
        label="Call Next"
        onClick={onCallNext}
        loading={callNextLoading}
        error={callNextError}
        variant="primary"
      />
    </section>
  );
}

// ── Panel 3: Queue Preview ─────────────────────────────────────────

interface QueuePreviewPanelProps {
  upcoming: QueueEntry[]; // queue[1]+ — next patient already shown in Panel 2
  totalWaiting: number;
  lastCompletedToken: number | null;
}

function QueuePreviewPanel({
  upcoming,
  totalWaiting,
  lastCompletedToken,
}: QueuePreviewPanelProps) {
  return (
    <section
      aria-label="Queue preview"
      className="bg-white border border-slate-200 rounded-2xl p-6"
    >
      <div className="flex items-center justify-between mb-4">
        <p className="text-xs font-semibold text-slate-400 uppercase tracking-widest">
          Queue
        </p>
        <div className="flex items-center gap-4 text-sm text-slate-500">
          <span>
            <strong className="text-slate-800">{totalWaiting}</strong> waiting
          </span>
          {lastCompletedToken != null && (
            <span>
              Last done:{" "}
              <strong className="text-slate-800">#{lastCompletedToken}</strong>
            </span>
          )}
        </div>
      </div>

      {upcoming.length === 0 ? (
        <p className="text-sm text-slate-400 text-center py-4">
          No more patients in queue
        </p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {upcoming.slice(0, 5).map((entry) => (
            <li
              key={entry.visit_id}
              className="flex items-center gap-3 py-3"
            >
              <span className="text-xs text-slate-400 font-mono w-6 text-right shrink-0">
                {entry.queue_position}
              </span>
              <span className="font-medium text-slate-800 text-sm flex-1 truncate">
                {entry.patient_name}
              </span>
              {entry.token_number != null && (
                <span className="text-sm font-bold text-slate-600 tabular-nums">
                  #{entry.token_number}
                </span>
              )}
              {entry.priority_flag && (
                <span className="text-amber-500 text-xs" aria-label="Priority">
                  ★
                </span>
              )}
              <span
                className={`shrink-0 inline-block px-2 py-0.5 rounded-full text-xs font-medium ${
                  entry.source === "booked"
                    ? "bg-blue-100 text-blue-700"
                    : "bg-slate-100 text-slate-600"
                }`}
              >
                {entry.source === "booked" ? "Booked" : "Walk-in"}
              </span>
            </li>
          ))}
        </ul>
      )}

      {upcoming.length > 5 && (
        <p className="text-xs text-slate-400 mt-3 text-center">
          +{upcoming.length - 5} more
        </p>
      )}
    </section>
  );
}

// ── Main inner page (rendered after guard clears) ──────────────────

function DoctorPageInner({ user }: { user: MeResponse }) {
  const params = useParams();
  const router = useRouter();

  // Resolve the doctorId from the URL segment
  const urlDoctorId = Array.isArray(params.doctorId)
    ? params.doctorId[0]
    : params.doctorId ?? "";

  // The doctor's own ID from the session
  const sessionDoctorId = user.doctor_id ?? "";

  // ── Mismatch redirect: if the URL references someone else's ID, ──
  //    silently redirect to the logged-in doctor's own URL.
  //    useEffect is the right place — it runs after hydration.
  useEffect(() => {
    if (!sessionDoctorId) {
      // doctor_id missing from session — shouldn't happen, but redirect safely
      router.replace("/login");
      return;
    }
    if (urlDoctorId && urlDoctorId !== sessionDoctorId) {
      router.replace(`/doctor/${sessionDoctorId}`);
    }
  }, [urlDoctorId, sessionDoctorId, router]);

  // Use the session's doctor_id as the authoritative ID for all API calls.
  // If there's a mismatch the redirect above fires and this component
  // will unmount before any API call completes.
  const doctorId = sessionDoctorId || urlDoctorId;

  const [loadState, setLoadState] = useState<LoadState>({ phase: "loading" });
  const [data, setData] = useState<PollData | null>(null);
  const [pollError, setPollError] = useState<string | null>(null);

  // Action state
  const [callNextLoading, setCallNextLoading] = useState(false);
  const [callNextError, setCallNextError] = useState<string | null>(null);
  const [completeLoading, setCompleteLoading] = useState(false);
  const [completeError, setCompleteError] = useState<string | null>(null);

  // ── Poll function — always fetches both endpoints together ──────
  const poll = useCallback(async (): Promise<void> => {
    try {
      const [summary, liveQueue] = await Promise.all([
        getQueueSummary(doctorId),
        getLiveQueue(doctorId),
      ]);
      setPollError(null);
      setData((prev) => ({
        summary,
        liveQueue,
        // Keep doctorName from initial load; getDoctors isn't cheap to re-poll
        doctorName: prev?.doctorName ?? "",
      }));
    } catch {
      setPollError("Having trouble reaching the server. Data shown may be stale.");
    }
  }, [doctorId]);

  // ── Initial load: resolve doctor name + first poll ──────────────
  useEffect(() => {
    if (!doctorId) {
      setLoadState({ phase: "error", message: "No doctor ID in session." });
      return;
    }

    let cancelled = false;

    async function initialLoad() {
      try {
        const [doctors, summary, liveQueue] = await Promise.all([
          getDoctors(),
          getQueueSummary(doctorId),
          getLiveQueue(doctorId),
        ]);
        if (cancelled) return;

        const doctor = doctors.find((d) => d.id === doctorId);
        setData({
          summary,
          liveQueue,
          doctorName: doctor?.name ?? user.display_name,
        });
        setLoadState({ phase: "ready" });
      } catch {
        if (!cancelled) {
          setLoadState({
            phase: "error",
            message: "Failed to load. Is the backend running?",
          });
        }
      }
    }

    initialLoad();
    return () => {
      cancelled = true;
    };
  }, [doctorId, user.display_name]);

  // ── Background polling interval ─────────────────────────────────
  useEffect(() => {
    if (loadState.phase !== "ready") return;
    const id = setInterval(poll, DOCTOR_POLL_INTERVAL_MS);
    return () => clearInterval(id);
  }, [poll, loadState.phase]);

  // ── Action: Call Next ───────────────────────────────────────────
  async function handleCallNext(visitId: string) {
    setCallNextLoading(true);
    setCallNextError(null);
    try {
      await callNext(visitId);
      // Re-poll both endpoints immediately — same poll() the interval calls
      await poll();
    } catch (err) {
      setCallNextError(
        err instanceof Error ? err.message : "Failed to call next patient"
      );
      setTimeout(() => setCallNextError(null), 4000);
    } finally {
      setCallNextLoading(false);
    }
  }

  // ── Action: Complete ────────────────────────────────────────────
  async function handleComplete(visitId: string) {
    setCompleteLoading(true);
    setCompleteError(null);
    try {
      await completeConsultation(visitId);
      // Re-poll both endpoints immediately — same poll() the interval calls
      await poll();
    } catch (err) {
      setCompleteError(
        err instanceof Error ? err.message : "Failed to complete consultation"
      );
      setTimeout(() => setCompleteError(null), 4000);
    } finally {
      setCompleteLoading(false);
    }
  }

  // ── Render: loading ─────────────────────────────────────────────
  if (loadState.phase === "loading") {
    return (
      <div className="min-h-screen bg-slate-50">
        <StaffNav user={user} />
        <div className="flex items-center justify-center min-h-[calc(100vh-3.5rem)]">
          <div className="text-center">
            <div className="w-10 h-10 rounded-full border-4 border-slate-200 border-t-indigo-600 animate-spin mx-auto mb-4" />
            <p className="text-slate-500 text-sm">Loading queue…</p>
          </div>
        </div>
      </div>
    );
  }

  // ── Render: error ───────────────────────────────────────────────
  if (loadState.phase === "error") {
    return (
      <div className="min-h-screen bg-slate-50">
        <StaffNav user={user} />
        <div className="flex items-center justify-center min-h-[calc(100vh-3.5rem)] px-6">
          <div className="text-center max-w-sm">
            <p className="text-lg font-semibold text-slate-700 mb-2">
              {loadState.message}
            </p>
            <button
              onClick={() => window.location.reload()}
              className="px-4 py-2 bg-indigo-600 text-white rounded-lg text-sm font-medium"
            >
              Retry
            </button>
          </div>
        </div>
      </div>
    );
  }

  // ── Render: ready ───────────────────────────────────────────────
  if (!data) return null;

  const { summary, liveQueue } = data;

  // Panel 2 + Panel 3 both derive from the same liveQueue response.
  // Sort by queue_position (backend guarantees this but be defensive).
  const sortedQueue = [...liveQueue.queue].sort(
    (a, b) => a.queue_position - b.queue_position
  );
  const nextPatient = sortedQueue[0] ?? null;    // Panel 2
  const upcomingQueue = sortedQueue.slice(1);    // Panel 3

  // Whether a patient is currently in consultation (controls Panel 1 vs 2)
  const hasCurrentPatient = summary.in_consultation_visit_id != null;

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Shared staff nav — shows doctor's own identity, no selector */}
      <StaffNav user={user} />

      <main className="max-w-2xl mx-auto px-4 py-6 space-y-4">
        {/* Poll error banner */}
        {pollError && (
          <div
            role="alert"
            className="rounded-xl bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-800"
          >
            {pollError}
          </div>
        )}

        {/* Panel 1 — Current Patient
            Shown whenever in_consultation_visit_id is non-null.           */}
        {hasCurrentPatient && (
          <CurrentPatientPanel
            summary={summary}
            onComplete={() =>
              handleComplete(summary.in_consultation_visit_id!)
            }
            completeLoading={completeLoading}
            completeError={completeError}
          />
        )}

        {/* Panel 2 — Next Patient
            The Call Next button is NOT rendered (absent from DOM) when
            hasCurrentPatient is true. This is the no-double-call-next
            guarantee: structural absence, not just disabled.             */}
        {!hasCurrentPatient && nextPatient ? (
          <NextPatientPanel
            next={nextPatient}
            onCallNext={() => handleCallNext(nextPatient.visit_id)}
            callNextLoading={callNextLoading}
            callNextError={callNextError}
          />
        ) : !hasCurrentPatient && !nextPatient ? (
          <section className="bg-white border border-slate-200 rounded-2xl p-8 text-center">
            <p className="text-slate-400 text-sm">
              No patients waiting in queue.
            </p>
          </section>
        ) : null}

        {/* Panel 3 — Queue Preview
            upcoming = sortedQueue[1]+ (same response object as Panel 2)  */}
        <QueuePreviewPanel
          upcoming={upcomingQueue}
          totalWaiting={summary.total_waiting}
          lastCompletedToken={summary.last_completed_token}
        />

        {/* Poll indicator */}
        <p className="text-xs text-slate-400 text-right">
          Updates every {DOCTOR_POLL_INTERVAL_MS / 1000}s
        </p>
      </main>
    </div>
  );
}

// ── Default export: guarded ──────────────────────────────────────────

export default function DoctorPage() {
  return (
    <StaffGuard requiredRole="doctor">
      {(user) => <DoctorPageInner user={user} />}
    </StaffGuard>
  );
}
