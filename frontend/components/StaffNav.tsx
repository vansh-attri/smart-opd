"use client";

/**
 * StaffNav — shared navigation shell for all staff-facing pages.
 *
 * Renders a dark slate-900 top bar that clearly differentiates the
 * staff workstation UI from the patient-facing (light) pages.
 *
 * Layout:
 *   [Logo + wordmark]  |  [Doctor selector — reception only]  |  [User identity + Logout]
 *
 * Reception: doctor selector buttons + status dropdown live in the center
 *   of the nav bar, extracted from the page body where they used to live.
 *
 * Doctor: no selector; shows the doctor's own name and department badge.
 *
 * Admin: shows "Admin" role badge; no selector.
 *
 * Logout: POST /auth/logout (best-effort) → router.replace("/login").
 */

import { useRouter } from "next/navigation";
import { logout, DoctorResponse, MeResponse } from "@/lib/api";

// ── Status label/colour helpers (mirror reception/page.tsx) ──────────

const STATUS_LABELS: Record<DoctorResponse["status"], string> = {
  available: "Available",
  in_consultation: "In consultation",
  on_break: "On break",
  off_duty: "Off duty",
};

const STATUS_DOT: Record<DoctorResponse["status"], string> = {
  available: "bg-emerald-400",
  in_consultation: "bg-blue-400",
  on_break: "bg-amber-400",
  off_duty: "bg-slate-500",
};

const DOCTOR_STATUSES: DoctorResponse["status"][] = [
  "available",
  "in_consultation",
  "on_break",
  "off_duty",
];

// ── Props ────────────────────────────────────────────────────────────

interface StaffNavProps {
  user: MeResponse;

  // Reception-only — doctor selector
  doctors?: DoctorResponse[];
  selectedDoctorId?: string | null;
  selectedDoctor?: DoctorResponse | null;
  onDoctorSelect?: (id: string) => void;

  // Reception-only — doctor status control
  onStatusChange?: (status: DoctorResponse["status"]) => void;
  doctorStatusUpdating?: boolean;
  doctorStatusError?: string | null;
}

// ── Role badge ───────────────────────────────────────────────────────

const ROLE_LABEL: Record<string, string> = {
  reception: "Reception",
  doctor: "Doctor",
  admin: "Admin",
};

// ── Component ────────────────────────────────────────────────────────

export default function StaffNav({
  user,
  doctors = [],
  selectedDoctorId,
  selectedDoctor,
  onDoctorSelect,
  onStatusChange,
  doctorStatusUpdating,
  doctorStatusError,
}: StaffNavProps) {
  const router = useRouter();

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  const isReception = user.role === "reception";

  return (
    <header className="bg-slate-900 border-b border-slate-700 sticky top-0 z-40">
      <div className="max-w-7xl mx-auto px-4 sm:px-6">
        {/* Main bar */}
        <div className="flex items-center gap-4 h-14">
          {/* ── Branding ─────────────────────────────────── */}
          <div className="flex items-center gap-2.5 shrink-0">
            <div className="w-7 h-7 rounded-md bg-indigo-500 flex items-center justify-center">
              <svg
                className="w-4 h-4 text-white"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2}
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-2 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4"
                />
              </svg>
            </div>
            <span className="text-sm font-semibold text-white tracking-tight">
              Smart OPD
            </span>
          </div>

          {/* Divider */}
          <div className="h-5 w-px bg-slate-700 shrink-0" />

          {/* ── Center: doctor selector (reception) or doctor identity ── */}
          <div className="flex-1 min-w-0">
            {isReception ? (
              <div className="flex items-center gap-3 flex-wrap">
                {doctors.length === 0 ? (
                  <span className="text-xs text-slate-500">Loading doctors…</span>
                ) : (
                  <>
                    <span className="text-xs text-slate-500 uppercase tracking-wide shrink-0">
                      Viewing:
                    </span>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {doctors.map((doc) => (
                        <button
                          key={doc.id}
                          onClick={() => onDoctorSelect?.(doc.id)}
                          className={`px-3 py-1 rounded-md text-xs font-medium transition-colors ${
                            selectedDoctorId === doc.id
                              ? "bg-indigo-600 text-white"
                              : "bg-slate-800 text-slate-300 hover:bg-slate-700 hover:text-white"
                          }`}
                        >
                          {doc.name}
                          <span className="ml-1.5 opacity-60 font-normal">
                            {doc.department}
                          </span>
                        </button>
                      ))}
                    </div>

                    {/* Status control — only shown once a doctor is selected */}
                    {selectedDoctor && (
                      <>
                        <div className="h-4 w-px bg-slate-700 shrink-0" />
                        <div className="flex items-center gap-2 shrink-0">
                          {/* Status dot */}
                          <span
                            className={`inline-block w-2 h-2 rounded-full shrink-0 ${
                              STATUS_DOT[selectedDoctor.status]
                            }`}
                          />
                          <select
                            value={selectedDoctor.status}
                            onChange={(e) =>
                              onStatusChange?.(
                                e.target.value as DoctorResponse["status"]
                              )
                            }
                            disabled={doctorStatusUpdating}
                            aria-label="Change doctor status"
                            className="text-xs bg-slate-800 border border-slate-600 text-slate-200 rounded-md px-2 py-1 disabled:opacity-50 focus:outline-none focus:ring-1 focus:ring-indigo-500"
                          >
                            {DOCTOR_STATUSES.map((s) => (
                              <option key={s} value={s}>
                                {STATUS_LABELS[s]}
                              </option>
                            ))}
                          </select>
                          {doctorStatusUpdating && (
                            <span className="text-xs text-slate-500">
                              Saving…
                            </span>
                          )}
                          {doctorStatusError && (
                            <span className="text-xs text-red-400">
                              {doctorStatusError}
                            </span>
                          )}
                        </div>
                      </>
                    )}
                  </>
                )}
              </div>
            ) : user.role === "doctor" ? (
              /* Doctor: show their own name in the centre slot */
              <div className="flex items-center gap-2">
                <span className="text-sm font-medium text-white truncate">
                  {user.display_name}
                </span>
                <span className="shrink-0 text-xs px-2 py-0.5 rounded-full bg-indigo-900 text-indigo-300 font-medium">
                  Doctor&apos;s Queue
                </span>
              </div>
            ) : (
              /* Admin placeholder link */
              <span className="text-xs text-slate-400 uppercase tracking-wide">
                Admin Console
              </span>
            )}
          </div>

          {/* ── Right: identity + logout ─────────────────── */}
          <div className="flex items-center gap-3 shrink-0">
            {/* User info */}
            <div className="text-right hidden sm:block">
              <p className="text-xs font-medium text-white leading-none">
                {user.display_name}
              </p>
              <p className="text-xs text-slate-400 mt-0.5">
                {ROLE_LABEL[user.role] ?? user.role}
              </p>
            </div>

            {/* Avatar initials */}
            <div className="w-7 h-7 rounded-full bg-indigo-700 flex items-center justify-center shrink-0">
              <span className="text-xs font-bold text-white">
                {user.display_name.charAt(0).toUpperCase()}
              </span>
            </div>

            {/* Logout */}
            <button
              onClick={handleLogout}
              className="text-xs text-slate-400 hover:text-red-400 font-medium transition-colors px-2 py-1 rounded hover:bg-slate-800"
              aria-label="Log out"
            >
              Logout
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
