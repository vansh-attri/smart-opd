"use client";

/**
 * /checkin/[visitId]
 *
 * This is the page the QR code links to: {FRONTEND_BASE_URL}/checkin/{visitId}
 *
 * On mount:
 *   1. POST /api/v1/checkin/{visitId}
 *   2a. 200 → check-in succeeded → show LiveQueueStatus
 *   2b. 409 "already checked in" → fetch GET /status → show LiveQueueStatus
 *   2c. 409 "too early" → show slot time message, no live view
 *   2d. 404 → invalid/expired QR message
 *   2e. Network error → retryable error state
 */

import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { getVisitStatus, postCheckin, VisitStatusResponse } from "@/lib/api";
import LiveQueueStatus from "@/components/LiveQueueStatus";

type PageState =
  | { phase: "loading" }
  | { phase: "live"; status: VisitStatusResponse }
  | { phase: "too_early"; message: string }
  | { phase: "invalid_qr" }
  | { phase: "error"; message: string };

export default function CheckinPage() {
  const params = useParams();
  const visitId = Array.isArray(params.visitId)
    ? params.visitId[0]
    : params.visitId ?? "";

  const [state, setState] = useState<PageState>({ phase: "loading" });

  useEffect(() => {
    if (!visitId) {
      setState({ phase: "invalid_qr" });
      return;
    }

    let cancelled = false;

    async function doCheckin() {
      const result = await postCheckin(visitId);

      if (cancelled) return;

      if (result.ok) {
        // Success — fetch full status (check-in response doesn't include
        // wait_estimate, so we poll once immediately to get it)
        const statusResult = await getVisitStatus(visitId);
        if (cancelled) return;
        if (statusResult.ok) {
          setState({ phase: "live", status: statusResult.data });
        } else {
          // Status fetch failed after successful check-in — construct a
          // minimal status from the check-in response so the patient still
          // sees something useful.
          setState({
            phase: "live",
            status: {
              visit_id: result.data.visit_id,
              status: "checked_in",
              token_number: result.data.token_number,
              queue_position: result.data.queue_position,
              patients_ahead: result.data.patients_ahead,
              doctor_name: result.data.doctor_name,
              doctor_status: "available",
              your_turn: false,
              wait_estimate: null,
            },
          });
        }
        return;
      }

      // 409 — determine which subcase
      if (result.status === 409) {
        const detail = result.detail.toLowerCase();

        if (
          detail.includes("already") ||
          detail.includes("checked_in") ||
          detail.includes("scanned")
        ) {
          // Already checked in — patient re-scanned their QR.
          // Fetch current status and go straight to live view.
          const statusResult = await getVisitStatus(visitId);
          if (cancelled) return;
          if (statusResult.ok) {
            setState({ phase: "live", status: statusResult.data });
          } else {
            setState({
              phase: "error",
              message:
                "You're already checked in, but we couldn't load your status. Please try again.",
            });
          }
          return;
        }

        if (detail.includes("too early") || detail.includes("early")) {
          setState({ phase: "too_early", message: result.detail });
          return;
        }

        // Any other 409 (e.g. completed, cancelled) — show as informational
        setState({ phase: "too_early", message: result.detail });
        return;
      }

      if (result.status === 404) {
        setState({ phase: "invalid_qr" });
        return;
      }

      // Network error or unexpected status
      setState({
        phase: "error",
        message:
          result.status === 0
            ? "Couldn't reach the server. Please check your connection and try again."
            : `Something went wrong (${result.status}). Please try again.`,
      });
    }

    doCheckin();
    return () => {
      cancelled = true;
    };
  }, [visitId]);

  // ── Retry handler for network errors ───────────────────────────
  function retry() {
    setState({ phase: "loading" });
    // Re-trigger the effect by temporarily nulling — simpler to just re-run
    // the full check-in flow; the backend handles double-scan gracefully.
    setTimeout(() => {
      window.location.reload();
    }, 100);
  }

  // ── Render ──────────────────────────────────────────────────────

  if (state.phase === "loading") {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center px-6 text-center bg-white">
        <div
          className="w-10 h-10 rounded-full border-4 border-slate-200 border-t-slate-600 animate-spin mb-6"
          aria-label="Loading"
          role="status"
        />
        <p className="text-slate-500 text-base">Checking you in…</p>
      </div>
    );
  }

  if (state.phase === "live") {
    return <LiveQueueStatus visitId={visitId} initial={state.status} />;
  }

  if (state.phase === "too_early") {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center px-6 text-center bg-white max-w-sm mx-auto">
        <div className="text-5xl mb-5" aria-hidden="true">
          🕐
        </div>
        <h1 className="text-2xl font-semibold text-slate-800 mb-3">
          Too early to check in
        </h1>
        <p className="text-slate-600 text-base leading-relaxed">
          {state.message}
        </p>
        <p className="mt-6 text-sm text-slate-400">
          Come back closer to your appointment time and scan again.
        </p>
      </div>
    );
  }

  if (state.phase === "invalid_qr") {
    return (
      <div className="min-h-screen flex flex-col items-center justify-center px-6 text-center bg-white max-w-sm mx-auto">
        <div className="text-5xl mb-5" aria-hidden="true">
          ❌
        </div>
        <h1 className="text-2xl font-semibold text-slate-800 mb-3">
          Invalid QR code
        </h1>
        <p className="text-slate-600 text-base">
          This QR code is invalid or has expired. Please contact the reception
          desk for help.
        </p>
      </div>
    );
  }

  // error state
  return (
    <div className="min-h-screen flex flex-col items-center justify-center px-6 text-center bg-white max-w-sm mx-auto">
      <div className="text-5xl mb-5" aria-hidden="true">
        ⚠️
      </div>
      <h1 className="text-2xl font-semibold text-slate-800 mb-3">
        Something went wrong
      </h1>
      <p className="text-slate-600 text-base mb-8">{state.message}</p>
      <button
        onClick={retry}
        className="w-full max-w-xs rounded-xl bg-slate-900 text-white text-base font-medium py-4 active:opacity-80"
      >
        Try again
      </button>
    </div>
  );
}
