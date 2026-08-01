"use client";

/**
 * ReceptionQueueTable
 *
 * Polls GET /api/v1/queue/{doctorId} and GET /api/v1/queue/{doctorId}/summary
 * every RECEPTION_POLL_INTERVAL_MS. Both are fetched in the same poll cycle —
 * they're related data at the same freshness requirement, and adding a second
 * independent interval would just double the request count for no benefit.
 *
 * Polling lifecycle note (applies the corrected pattern from LiveQueueStatus):
 * The reception queue has no terminal state — it runs until the component
 * unmounts. So we don't need a `terminated` ref at all. The effect simply sets
 * up the interval and the cleanup clears it. There is no mutable ref that gets
 * reset mid-lifecycle.
 *
 * Optimistic priority updates:
 * On toggle, we immediately update local row state (so reception sees instant
 * feedback), fire the API call, and on failure restore the previous state and
 * set a per-row error flag. The next poll will reconcile regardless.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  getLiveQueue,
  getQueueSummary,
  markNoShow,
  QueueEntry,
  QueueSummaryResponse,
  setPriority,
} from "@/lib/api";
import { RECEPTION_POLL_INTERVAL_MS } from "@/lib/constants";

interface Props {
  doctorId: string;
}

// Per-row UI state for actions in flight
interface RowUiState {
  priorityLoading: boolean;
  priorityError: boolean;
  noShowConfirming: boolean; // true = showing "Are you sure?" confirmation
  noShowLoading: boolean;
  noShowError: boolean;
}

const defaultRowUi: RowUiState = {
  priorityLoading: false,
  priorityError: false,
  noShowConfirming: false,
  noShowLoading: false,
  noShowError: false,
};

function formatTime(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

export default function ReceptionQueueTable({ doctorId }: Props) {
  const [queue, setQueue] = useState<QueueEntry[]>([]);
  const [summary, setSummary] = useState<QueueSummaryResponse | null>(null);
  const [rowUi, setRowUi] = useState<Record<string, RowUiState>>({});
  const [pollError, setPollError] = useState<string | null>(null);
  const consecutiveFailures = useRef(0);

  // Optimistic overrides: visit_id → priority_flag value we set locally
  // before the API confirms. Cleared on next successful poll.
  const optimisticPriority = useRef<Record<string, boolean>>({});

  const poll = useCallback(async () => {
    try {
      const [queueData, summaryData] = await Promise.all([
        getLiveQueue(doctorId),
        getQueueSummary(doctorId),
      ]);
      consecutiveFailures.current = 0;
      setPollError(null);

      // Sort by queue_position — authoritative order from backend
      const sorted = [...queueData.queue].sort(
        (a, b) => a.queue_position - b.queue_position
      );

      // Apply optimistic priority overrides so the UI doesn't flicker back
      // to the old value between a toggle and the next poll confirming it.
      // The override map is cleared for each visit_id once a poll comes back
      // with a confirmed value that matches the override.
      const reconciled = sorted.map((entry) => {
        const override = optimisticPriority.current[entry.visit_id];
        if (override !== undefined && override === entry.priority_flag) {
          // Backend confirmed — remove override
          delete optimisticPriority.current[entry.visit_id];
        }
        return override !== undefined
          ? { ...entry, priority_flag: override }
          : entry;
      });

      setQueue(reconciled);
      setSummary(summaryData);
    } catch {
      consecutiveFailures.current += 1;
      if (consecutiveFailures.current >= 3) {
        setPollError(
          "Having trouble reaching the server. Data shown may be stale."
        );
      }
    }
  }, [doctorId]);

  // Initial load + interval. Cleanup only clears the interval — no ref mutation.
  useEffect(() => {
    poll(); // immediate first fetch
    const id = setInterval(poll, RECEPTION_POLL_INTERVAL_MS);
    return () => clearInterval(id);
  }, [poll]);

  // Reset row UI when doctorId changes
  useEffect(() => {
    setQueue([]);
    setSummary(null);
    setRowUi({});
    optimisticPriority.current = {};
    setPollError(null);
    consecutiveFailures.current = 0;
  }, [doctorId]);

  function setRow(visitId: string, patch: Partial<RowUiState>) {
    setRowUi((prev) => ({
      ...prev,
      [visitId]: { ...(prev[visitId] ?? defaultRowUi), ...patch },
    }));
  }

  // ── Priority toggle ──────────────────────────────────────────────
  async function handlePriorityToggle(entry: QueueEntry) {
    const newValue = !entry.priority_flag;
    const visitId = entry.visit_id;

    // Optimistic: update local queue immediately
    optimisticPriority.current[visitId] = newValue;
    setQueue((prev) =>
      [...prev.map((e) =>
        e.visit_id === visitId ? { ...e, priority_flag: newValue } : e
      )].sort((a, b) => {
        // Re-sort: priority patients first, then by queue_position
        if (a.priority_flag !== b.priority_flag) {
          return a.priority_flag ? -1 : 1;
        }
        return a.queue_position - b.queue_position;
      })
    );
    setRow(visitId, { priorityLoading: true, priorityError: false });

    try {
      await setPriority(visitId, newValue);
      setRow(visitId, { priorityLoading: false });
    } catch {
      // Rollback: revert optimistic update
      delete optimisticPriority.current[visitId];
      setQueue((prev) =>
        prev.map((e) =>
          e.visit_id === visitId ? { ...e, priority_flag: !newValue } : e
        )
      );
      setRow(visitId, { priorityLoading: false, priorityError: true });
      // Clear error indicator after 3 seconds
      setTimeout(
        () => setRow(visitId, { priorityError: false }),
        3000
      );
    }
  }

  // ── No-show ──────────────────────────────────────────────────────
  function handleNoShowClick(visitId: string) {
    setRow(visitId, { noShowConfirming: true });
  }

  function handleNoShowCancel(visitId: string) {
    setRow(visitId, { noShowConfirming: false });
  }

  async function handleNoShowConfirm(visitId: string) {
    setRow(visitId, { noShowLoading: true, noShowConfirming: false });
    try {
      await markNoShow(visitId);
      // Row will disappear on next poll (backend removes from checked_in queue)
      setRow(visitId, { noShowLoading: false });
    } catch {
      setRow(visitId, { noShowLoading: false, noShowError: true });
      setTimeout(() => setRow(visitId, { noShowError: false }), 3000);
    }
  }

  // ── Render ───────────────────────────────────────────────────────

  return (
    <div>
      {/* Summary strip */}
      {summary && (
        <div className="flex gap-4 mb-6">
          <div className="flex-1 bg-white rounded-xl border border-slate-200 px-5 py-3">
            <p className="text-xs text-slate-400 uppercase tracking-wide mb-1">
              Waiting
            </p>
            <p className="text-2xl font-bold text-slate-900">
              {summary.total_waiting}
            </p>
          </div>
          <div className="flex-1 bg-white rounded-xl border border-slate-200 px-5 py-3">
            <p className="text-xs text-slate-400 uppercase tracking-wide mb-1">
              In consultation
            </p>
            <p className="text-2xl font-bold text-slate-900">
              {summary.in_consultation_token != null
                ? `#${summary.in_consultation_token}`
                : "—"}
            </p>
          </div>
          <div className="flex-1 bg-white rounded-xl border border-slate-200 px-5 py-3">
            <p className="text-xs text-slate-400 uppercase tracking-wide mb-1">
              Last completed
            </p>
            <p className="text-2xl font-bold text-slate-900">
              {summary.last_completed_token != null
                ? `#${summary.last_completed_token}`
                : "—"}
            </p>
          </div>
        </div>
      )}

      {/* Poll error */}
      {pollError && (
        <div className="mb-4 rounded-lg bg-amber-50 border border-amber-200 px-4 py-3 text-sm text-amber-800">
          {pollError}
        </div>
      )}

      {/* Queue table */}
      {queue.length === 0 ? (
        <div className="text-center py-16 text-slate-400 bg-white rounded-xl border border-slate-200">
          <p className="text-lg font-medium">No patients waiting</p>
          <p className="text-sm mt-1">Queue will update automatically.</p>
        </div>
      ) : (
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="bg-slate-50 border-b border-slate-200 text-xs text-slate-500 uppercase tracking-wide">
                <th className="px-4 py-3 text-left w-10">#</th>
                <th className="px-4 py-3 text-left w-16">Token</th>
                <th className="px-4 py-3 text-left">Patient</th>
                <th className="px-4 py-3 text-left w-24">Source</th>
                <th className="px-4 py-3 text-left w-24">Check-in</th>
                <th className="px-4 py-3 text-center w-28">Priority</th>
                <th className="px-4 py-3 text-center w-32">No-show</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {queue.map((entry) => {
                const ui = rowUi[entry.visit_id] ?? defaultRowUi;
                const isPriority = entry.priority_flag;

                return (
                  <tr
                    key={entry.visit_id}
                    className={`transition-colors ${
                      isPriority
                        ? "bg-amber-50 hover:bg-amber-100"
                        : "hover:bg-slate-50"
                    }`}
                  >
                    {/* Position */}
                    <td className="px-4 py-3 font-mono text-slate-500">
                      {entry.queue_position}
                    </td>

                    {/* Token */}
                    <td className="px-4 py-3">
                      <span className="font-bold text-slate-900 text-base">
                        #{entry.token_number ?? "—"}
                      </span>
                      {isPriority && (
                        <span
                          className="ml-2 inline-block w-2 h-2 rounded-full bg-amber-400"
                          title="Priority"
                          aria-label="Priority patient"
                        />
                      )}
                    </td>

                    {/* Patient name */}
                    <td className="px-4 py-3">
                      <span className="font-medium text-slate-900">
                        {entry.patient_name}
                      </span>
                    </td>

                    {/* Source badge */}
                    <td className="px-4 py-3">
                      <span
                        className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium ${
                          entry.source === "booked"
                            ? "bg-blue-100 text-blue-700"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {entry.source === "booked" ? "Booked" : "Walk-in"}
                      </span>
                    </td>

                    {/* Check-in time */}
                    <td className="px-4 py-3 text-slate-500 tabular-nums">
                      {formatTime(entry.check_in_time)}
                    </td>

                    {/* Priority toggle */}
                    <td className="px-4 py-3 text-center">
                      {ui.priorityError ? (
                        <span className="text-xs text-red-500">Failed</span>
                      ) : (
                        <button
                          onClick={() => handlePriorityToggle(entry)}
                          disabled={ui.priorityLoading}
                          aria-pressed={isPriority}
                          aria-label={
                            isPriority ? "Remove priority" : "Set priority"
                          }
                          className={`px-3 py-1 rounded-lg text-xs font-medium transition-colors disabled:opacity-50 ${
                            isPriority
                              ? "bg-amber-400 text-amber-900 hover:bg-amber-300"
                              : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                          }`}
                        >
                          {ui.priorityLoading
                            ? "…"
                            : isPriority
                            ? "★ Priority"
                            : "☆ Set"}
                        </button>
                      )}
                    </td>

                    {/* No-show */}
                    <td className="px-4 py-3 text-center">
                      {ui.noShowError ? (
                        <span className="text-xs text-red-500">Failed</span>
                      ) : ui.noShowLoading ? (
                        <span className="text-xs text-slate-400">…</span>
                      ) : ui.noShowConfirming ? (
                        <div className="flex items-center justify-center gap-1">
                          <button
                            onClick={() =>
                              handleNoShowConfirm(entry.visit_id)
                            }
                            className="px-2 py-1 rounded bg-red-500 text-white text-xs font-medium hover:bg-red-600"
                          >
                            Confirm
                          </button>
                          <button
                            onClick={() =>
                              handleNoShowCancel(entry.visit_id)
                            }
                            className="px-2 py-1 rounded bg-slate-100 text-slate-600 text-xs hover:bg-slate-200"
                          >
                            Cancel
                          </button>
                        </div>
                      ) : (
                        <button
                          onClick={() =>
                            handleNoShowClick(entry.visit_id)
                          }
                          className="px-3 py-1 rounded-lg text-xs font-medium bg-slate-100 text-slate-600 hover:bg-red-50 hover:text-red-600 transition-colors"
                        >
                          No-show
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      <p className="text-xs text-slate-400 mt-3 text-right">
        Updates every {RECEPTION_POLL_INTERVAL_MS / 1000}s
      </p>
    </div>
  );
}
