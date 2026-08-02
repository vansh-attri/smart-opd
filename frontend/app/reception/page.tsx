"use client";

/**
 * /reception
 *
 * Reception dashboard: doctor selector, doctor status control,
 * live queue table with priority toggle and no-show actions.
 *
 * Selected doctor is persisted in the URL as ?doctor=<id> so refreshing
 * or sharing the link keeps the same doctor selected.
 */

import { useCallback, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  DoctorResponse,
  getDoctors,
  updateDoctorStatus,
} from "@/lib/api";
import ReceptionQueueTable from "@/components/ReceptionQueueTable";
import { Suspense } from "react";

const DOCTOR_STATUSES: DoctorResponse["status"][] = [
  "available",
  "in_consultation",
  "on_break",
  "off_duty",
];

const STATUS_LABELS: Record<DoctorResponse["status"], string> = {
  available: "Available",
  in_consultation: "In consultation",
  on_break: "On break",
  off_duty: "Off duty",
};

const STATUS_COLORS: Record<DoctorResponse["status"], string> = {
  available: "bg-green-100 text-green-800",
  in_consultation: "bg-blue-100 text-blue-800",
  on_break: "bg-amber-100 text-amber-800",
  off_duty: "bg-slate-100 text-slate-500",
};

function ReceptionPageInner() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [doctors, setDoctors] = useState<DoctorResponse[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [doctorStatusUpdating, setDoctorStatusUpdating] = useState(false);
  const [doctorStatusError, setDoctorStatusError] = useState<string | null>(
    null
  );
  const [loadError, setLoadError] = useState<string | null>(null);

  // The selected doctor object (may have locally-updated status)
  const [selectedDoctor, setSelectedDoctor] = useState<DoctorResponse | null>(
    null
  );

  // Load doctors on mount
  useEffect(() => {
    getDoctors()
      .then((docs) => {
        setDoctors(docs);
        // Pick from URL param, then first doctor, then nothing
        const paramId = searchParams.get("doctor");
        const initial =
          docs.find((d) => d.id === paramId) ?? docs[0] ?? null;
        if (initial) {
          setSelectedId(initial.id);
          setSelectedDoctor(initial);
        }
      })
      .catch(() => setLoadError("Failed to load doctors. Is the backend running?"));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keep URL in sync with selection — only update if the param actually changed
  // to avoid a router.replace → searchParams change → effect re-run loop.
  useEffect(() => {
    if (!selectedId) return;
    const current = searchParams.get("doctor");
    if (current === selectedId) return; // already correct, don't replace
    const params = new URLSearchParams(searchParams.toString());
    params.set("doctor", selectedId);
    router.replace(`/reception?${params.toString()}`, { scroll: false });
  }, [selectedId, router, searchParams]);

  // When doctor selection changes, update selectedDoctor from the list
  useEffect(() => {
    if (!selectedId) return;
    const found = doctors.find((d) => d.id === selectedId);
    if (found) setSelectedDoctor(found);
  }, [selectedId, doctors]);

  const handleDoctorSelect = useCallback(
    (id: string) => {
      setSelectedId(id);
      const doc = doctors.find((d) => d.id === id) ?? null;
      setSelectedDoctor(doc);
    },
    [doctors]
  );

  async function handleStatusChange(
    newStatus: DoctorResponse["status"]
  ) {
    if (!selectedId || !selectedDoctor) return;
    setDoctorStatusUpdating(true);
    setDoctorStatusError(null);
    try {
      const updated = await updateDoctorStatus(selectedId, newStatus);
      // Update both the local selected doctor and the doctor list
      setSelectedDoctor(updated);
      setDoctors((prev) =>
        prev.map((d) => (d.id === updated.id ? updated : d))
      );
    } catch {
      setDoctorStatusError("Failed to update status. Please try again.");
      setTimeout(() => setDoctorStatusError(null), 3000);
    } finally {
      setDoctorStatusUpdating(false);
    }
  }

  // ── Render ────────────────────────────────────────────────────────

  if (loadError) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="text-center">
          <p className="text-lg font-semibold text-slate-700 mb-2">
            {loadError}
          </p>
          <button
            onClick={() => window.location.reload()}
            className="px-4 py-2 bg-slate-900 text-white rounded-lg text-sm"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Header */}
      <header className="bg-white border-b border-slate-200 px-6 py-4">
        <div className="max-w-6xl mx-auto flex items-center justify-between">
          <h1 className="text-xl font-semibold text-slate-900">
            Reception Dashboard
          </h1>
          <p className="text-sm text-slate-400">Smart OPD</p>
        </div>
      </header>

      <main className="max-w-6xl mx-auto px-6 py-6">
        {/* Doctor selector */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 mb-6">
          <div className="flex flex-wrap items-start gap-4">
            {/* Doctor buttons */}
            <div className="flex-1">
              <p className="text-xs text-slate-400 uppercase tracking-wide mb-2">
                Select doctor
              </p>
              <div className="flex flex-wrap gap-2">
                {doctors.map((doc) => (
                  <button
                    key={doc.id}
                    onClick={() => handleDoctorSelect(doc.id)}
                    className={`px-4 py-2 rounded-lg text-sm font-medium transition-colors ${
                      selectedId === doc.id
                        ? "bg-slate-900 text-white"
                        : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                    }`}
                  >
                    {doc.name}
                    <span className="ml-2 text-xs opacity-60">
                      {doc.department}
                    </span>
                  </button>
                ))}
              </div>
            </div>

            {/* Doctor status control */}
            {selectedDoctor && (
              <div className="shrink-0">
                <p className="text-xs text-slate-400 uppercase tracking-wide mb-2">
                  Doctor status
                </p>
                <div className="flex items-center gap-2">
                  <span
                    className={`px-2 py-1 rounded-full text-xs font-medium ${
                      STATUS_COLORS[selectedDoctor.status]
                    }`}
                  >
                    {STATUS_LABELS[selectedDoctor.status]}
                  </span>
                  <select
                    value={selectedDoctor.status}
                    onChange={(e) =>
                      handleStatusChange(
                        e.target.value as DoctorResponse["status"]
                      )
                    }
                    disabled={doctorStatusUpdating}
                    aria-label="Change doctor status"
                    className="text-sm border border-slate-200 rounded-lg px-3 py-1.5 bg-white text-slate-700 disabled:opacity-50"
                  >
                    {DOCTOR_STATUSES.map((s) => (
                      <option key={s} value={s}>
                        {STATUS_LABELS[s]}
                      </option>
                    ))}
                  </select>
                  {doctorStatusUpdating && (
                    <span className="text-xs text-slate-400">Saving…</span>
                  )}
                  {doctorStatusError && (
                    <span className="text-xs text-red-500">
                      {doctorStatusError}
                    </span>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Queue table */}
        {selectedId ? (
          <ReceptionQueueTable key={selectedId} doctorId={selectedId} />
        ) : (
          <div className="text-center py-16 text-slate-400">
            <p>Select a doctor above to view their queue.</p>
          </div>
        )}
      </main>
    </div>
  );
}

// useSearchParams requires Suspense boundary in Next.js App Router
export default function ReceptionPage() {
  return (
    <Suspense>
      <ReceptionPageInner />
    </Suspense>
  );
}
