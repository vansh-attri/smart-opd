"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { getVisitStatus, VisitStatusResponse } from "@/lib/api";
import { MAX_CONSECUTIVE_POLL_FAILURES, POLL_INTERVAL_MS } from "@/lib/constants";

interface Props {
  visitId: string;
  /** Initial status snapshot from the check-in response (or first poll). */
  initial: VisitStatusResponse;
}

/**
 * Renders the live waiting-room status screen and polls
 * GET /api/v1/visits/{visitId}/status every POLL_INTERVAL_MS.
 *
 * Polling rules:
 * - Does NOT show a full-page spinner on every refresh — numbers update in place.
 * - Silently retries on network blips; shows a persistent error banner only after
 *   MAX_CONSECUTIVE_POLL_FAILURES consecutive failures.
 * - Stops polling when your_turn becomes true or status becomes "completed".
 * - A subtle pulsing dot indicates a refresh just happened.
 *
 * Polling design note:
 * We use a single `terminated` ref (set-once, never reset) to signal that polling
 * should stop. We do NOT set it in the effect cleanup — that would race with
 * re-renders caused by non-terminal state updates (patients_ahead changing, etc.),
 * which tear down and re-setup the interval. The only place `terminated` is set
 * to true is inside `poll()` when a terminal response arrives.
 */
export default function LiveQueueStatus({ visitId, initial }: Props) {
  const [status, setStatus] = useState<VisitStatusResponse>(initial);
  const [pollError, setPollError] = useState<string | null>(null);
  const [justRefreshed, setJustRefreshed] = useState(false);
  const consecutiveFailures = useRef(0);
  // Set to true once — never reset. Only poll() writes to this.
  const terminated = useRef(false);

  // Terminal states — drives whether the interval is even created.
  const isTerminal =
    status.your_turn ||
    status.status === "completed" ||
    status.status === "no_show" ||
    status.status === "cancelled";

  const poll = useCallback(async () => {
    // Already done — interval hasn't been cleared yet but we're past terminal
    if (terminated.current) return;

    const result = await getVisitStatus(visitId);

    if (result.ok) {
      consecutiveFailures.current = 0;
      setPollError(null);
      setStatus(result.data);

      // Flash the refresh indicator briefly
      setJustRefreshed(true);
      setTimeout(() => setJustRefreshed(false), 800);

      // Reached a terminal state — mark done so the guard above stops
      // future firings even if clearInterval hasn't run yet.
      if (
        result.data.your_turn ||
        result.data.status === "completed" ||
        result.data.status === "no_show" ||
        result.data.status === "cancelled"
      ) {
        terminated.current = true;
      }
    } else {
      consecutiveFailures.current += 1;
      if (consecutiveFailures.current >= MAX_CONSECUTIVE_POLL_FAILURES) {
        setPollError(
          "Having trouble reaching the server. Your last known status is shown below."
        );
      }
      // Keep showing stale data — don't blank the screen on a blip
    }
  }, [visitId]);

  useEffect(() => {
    // Don't start the interval if we're already in a terminal state
    // (e.g. page loaded directly onto a completed visit).
    if (isTerminal) return;

    const id = setInterval(poll, POLL_INTERVAL_MS);
    // Cleanup only clears the interval — does NOT touch terminated.
    return () => clearInterval(id);
  }, [poll, isTerminal]);

  // ── Terminal: your turn ─────────────────────────────────────────
  if (status.your_turn) {
    return (
      <div className="min-h-screen bg-green-50 flex flex-col items-center justify-center px-6 text-center">
        <div className="text-6xl mb-4" aria-hidden="true">
          🟢
        </div>
        <h1 className="text-3xl font-bold text-green-800 mb-3">
          It&apos;s your turn!
        </h1>
        <p className="text-xl text-green-700 mb-6">
          Please proceed to {status.doctor_name}.
        </p>
        {status.token_number != null && (
          <p className="text-sm text-green-600">Token #{status.token_number}</p>
        )}
      </div>
    );
  }

  // ── Terminal: completed ─────────────────────────────────────────
  if (status.status === "completed") {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center px-6 text-center">
        <div className="text-5xl mb-4" aria-hidden="true">
          ✅
        </div>
        <h1 className="text-2xl font-semibold text-slate-800 mb-2">
          Visit complete
        </h1>
        <p className="text-slate-500">Thank you. Have a good day!</p>
      </div>
    );
  }

  // ── Terminal: no_show / cancelled ───────────────────────────────
  if (status.status === "no_show" || status.status === "cancelled") {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center px-6 text-center">
        <div className="text-5xl mb-4" aria-hidden="true">
          ℹ️
        </div>
        <h1 className="text-2xl font-semibold text-slate-800 mb-2">
          Visit {status.status === "no_show" ? "marked no-show" : "cancelled"}
        </h1>
        <p className="text-slate-500">
          Please check with reception if you think this is a mistake.
        </p>
      </div>
    );
  }

  // ── Waiting view ────────────────────────────────────────────────
  const est = status.wait_estimate;

  // Don't render "0–0 min" when the patient is next and both bounds are 0.
  const hasUsefulEstimate =
    est != null &&
    (est.lower_bound_minutes > 0 || est.upper_bound_minutes > 0);

  const waitRangeText = hasUsefulEstimate
    ? `${Math.round(est.lower_bound_minutes)}–${Math.round(
        est.upper_bound_minutes
      )} min`
    : null;

  const confidenceCaveat =
    hasUsefulEstimate && est?.confidence === "low"
      ? "Estimate may vary — limited history for this doctor."
      : hasUsefulEstimate && est?.confidence === "medium"
      ? "Estimate may vary."
      : null;

  return (
    <div className="min-h-screen bg-white flex flex-col px-5 pt-10 pb-8 max-w-sm mx-auto">
      {/* Poll error banner */}
      {pollError && (
        <div
          role="alert"
          className="mb-4 rounded-lg bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-800"
        >
          {pollError}
        </div>
      )}

      {/* Doctor inactive warning */}
      {est?.doctor_inactive_warning && (
        <div
          role="status"
          className="mb-4 rounded-lg bg-blue-50 border border-blue-200 px-4 py-3 text-sm text-blue-800"
        >
          {est.doctor_inactive_warning}
        </div>
      )}

      {/* Token — the most prominent element */}
      <div className="text-center mb-8">
        <p className="text-sm font-medium text-slate-500 uppercase tracking-widest mb-1">
          Your token
        </p>
        <p
          className="text-8xl font-black text-slate-900 leading-none"
          aria-label={`Token number ${status.token_number}`}
        >
          {status.token_number ?? "—"}
        </p>
      </div>

      {/* Doctor */}
      <div className="bg-slate-50 rounded-2xl px-5 py-4 mb-4">
        <p className="text-xs text-slate-400 uppercase tracking-wide mb-1">
          Doctor
        </p>
        <p className="text-lg font-semibold text-slate-800">
          {status.doctor_name}
        </p>
        {(status.doctor_status === "on_break" ||
          status.doctor_status === "off_duty") && (
          <p className="text-sm text-slate-500 mt-0.5">
            Currently {status.doctor_status.replace("_", " ")}
          </p>
        )}
      </div>

      {/* Patients ahead */}
      <div className="bg-slate-50 rounded-2xl px-5 py-4 mb-4">
        <p className="text-xs text-slate-400 uppercase tracking-wide mb-1">
          Patients ahead
        </p>
        <p className="text-3xl font-bold text-slate-900">
          {status.patients_ahead ?? "—"}
        </p>
        {status.patients_ahead === 0 && (
          <p className="text-sm text-green-600 mt-1 font-medium">
            You&apos;re next!
          </p>
        )}
      </div>

      {/* Wait estimate */}
      {waitRangeText && (
        <div className="bg-slate-50 rounded-2xl px-5 py-4 mb-4">
          <p className="text-xs text-slate-400 uppercase tracking-wide mb-1">
            Estimated wait
          </p>
          <p className="text-3xl font-bold text-slate-900">{waitRangeText}</p>
          {confidenceCaveat && (
            <p className="text-xs text-slate-400 mt-1">{confidenceCaveat}</p>
          )}
        </div>
      )}

      {/* Refresh indicator */}
      <div className="flex items-center justify-center gap-2 mt-auto pt-6">
        <span
          className={`inline-block w-2 h-2 rounded-full transition-all duration-300 ${
            justRefreshed ? "bg-green-400 scale-125" : "bg-slate-200"
          }`}
          aria-hidden="true"
        />
        <p className="text-xs text-slate-400">
          Updates every {POLL_INTERVAL_MS / 1000}s
        </p>
      </div>
    </div>
  );
}
