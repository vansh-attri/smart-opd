"use client";

/**
 * /reception
 *
 * Reception dashboard: doctor selector (in StaffNav), doctor status control
 * (in StaffNav), live queue table with priority toggle and no-show actions.
 *
 * Step 7 changes:
 *   - Wrapped in StaffGuard (auth + role enforcement — redirects to /login
 *     if unauthenticated, redirects to the user's own home if wrong role).
 *   - Inline header removed — replaced by <StaffNav />.
 *   - Doctor selector state lifted to page level and passed as props to
 *     StaffNav so the selector lives in the nav shell, not the page body.
 *   - Everything else (queue table, priority toggle, no-show, summary strip)
 *     is UNCHANGED from Step 4b/6.
 *
 * Doctor selector URL sync:
 *   ?doctor=<id> is still written to the URL so refreshing the page or
 *   sharing the link keeps the same doctor selected. This behaviour is
 *   unchanged from before; we just no longer *require* it on arrival.
 */

import { useCallback, useEffect, useState, Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  DoctorResponse,
  getDoctors,
  MeResponse,
  updateDoctorStatus,
} from "@/lib/api";
import ReceptionQueueTable from "@/components/ReceptionQueueTable";
import StaffGuard from "@/components/StaffGuard";
import StaffNav from "@/components/StaffNav";

// ── Inner page (requires auth, rendered by StaffGuard) ───────────────

function ReceptionPageInner({ user }: { user: MeResponse }) {
  const router = useRouter();
  const searchParams = useSearchParams();

  const [doctors, setDoctors] = useState<DoctorResponse[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selectedDoctor, setSelectedDoctor] = useState<DoctorResponse | null>(
    null
  );
  const [doctorStatusUpdating, setDoctorStatusUpdating] = useState(false);
  const [doctorStatusError, setDoctorStatusError] = useState<string | null>(
    null
  );
  const [loadError, setLoadError] = useState<string | null>(null);

  // Load doctors on mount
  useEffect(() => {
    getDoctors()
      .then((docs) => {
        setDoctors(docs);
        // Prefer ?doctor= URL param, then nothing (don't auto-select first doctor
        // so that the "select a doctor" empty state is shown on a fresh load).
        const paramId = searchParams.get("doctor");
        const fromParam = docs.find((d) => d.id === paramId) ?? null;
        if (fromParam) {
          setSelectedId(fromParam.id);
          setSelectedDoctor(fromParam);
        }
      })
      .catch(() =>
        setLoadError("Failed to load doctors. Is the backend running?")
      );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Keep URL in sync with selection — only update if the param actually changed
  // to avoid a router.replace → searchParams change → effect re-run loop.
  useEffect(() => {
    if (!selectedId) return;
    const current = searchParams.get("doctor");
    if (current === selectedId) return;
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

  async function handleStatusChange(newStatus: DoctorResponse["status"]) {
    if (!selectedId || !selectedDoctor) return;
    setDoctorStatusUpdating(true);
    setDoctorStatusError(null);
    try {
      const updated = await updateDoctorStatus(selectedId, newStatus);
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

  // ── Render: load error ───────────────────────────────────────────

  if (loadError) {
    return (
      <div className="min-h-screen bg-slate-50">
        <StaffNav user={user} />
        <div className="flex items-center justify-center min-h-[calc(100vh-3.5rem)]">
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
      </div>
    );
  }

  // ── Render: main ─────────────────────────────────────────────────

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Shared staff nav — carries doctor selector and status control */}
      <StaffNav
        user={user}
        doctors={doctors}
        selectedDoctorId={selectedId}
        selectedDoctor={selectedDoctor}
        onDoctorSelect={handleDoctorSelect}
        onStatusChange={handleStatusChange}
        doctorStatusUpdating={doctorStatusUpdating}
        doctorStatusError={doctorStatusError}
      />

      <main className="max-w-6xl mx-auto px-6 py-6">
        {/* Page title */}
        <h1 className="text-xl font-semibold text-slate-900 mb-6">
          Reception Dashboard
        </h1>

        {/* Queue table — unchanged from Step 4b */}
        {selectedId ? (
          <ReceptionQueueTable key={selectedId} doctorId={selectedId} />
        ) : (
          <div className="text-center py-20 text-slate-400">
            <svg
              className="w-12 h-12 mx-auto mb-4 text-slate-300"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={1.5}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0z"
              />
            </svg>
            <p className="text-base font-medium text-slate-500">
              No doctor selected
            </p>
            <p className="text-sm mt-1">
              Use the nav bar above to select a doctor and view their queue.
            </p>
          </div>
        )}
      </main>
    </div>
  );
}

// ── Suspense wrapper (required for useSearchParams in App Router) ─────

function ReceptionPageWithSuspense({ user }: { user: MeResponse }) {
  return (
    <Suspense>
      <ReceptionPageInner user={user} />
    </Suspense>
  );
}

// ── Default export: guarded ──────────────────────────────────────────

export default function ReceptionPage() {
  return (
    <StaffGuard requiredRole="reception">
      {(user) => <ReceptionPageWithSuspense user={user} />}
    </StaffGuard>
  );
}
