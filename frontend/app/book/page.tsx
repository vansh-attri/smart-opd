"use client";

/**
 * /book — Appointment booking flow
 *
 * Steps:
 *   1. Department
 *   2. Doctor
 *   3. Date → available slots grid
 *   4. Patient details
 *   → Confirmation
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  getDoctors,
  getDoctorSlots,
  registerBooked,
  DoctorResponse,
  SlotResponse,
  RegistrationResponse,
} from "@/lib/api";
import RegistrationConfirmation from "@/components/RegistrationConfirmation";

// ── Helpers ────────────────────────────────────────────────────────

function groupByDepartment(
  doctors: DoctorResponse[]
): Record<string, DoctorResponse[]> {
  return doctors.reduce<Record<string, DoctorResponse[]>>((acc, doc) => {
    if (!acc[doc.department]) acc[doc.department] = [];
    acc[doc.department].push(doc);
    return acc;
  }, {});
}

function validatePhone(raw: string): string | null {
  const cleaned = raw.replace(/[\s\-\(\)\+]/g, "");
  if (!/^\d{10,15}$/.test(cleaned)) return null;
  return cleaned;
}

/** YYYY-MM-DD of today in local time */
function todayLocal(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** YYYY-MM-DD of today + maxDays */
function maxDateLocal(maxDays = 30): string {
  const d = new Date();
  d.setDate(d.getDate() + maxDays);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** "Monday, 16 Aug 2026" */
function formatDateLabel(dateStr: string): string {
  return new Date(dateStr + "T00:00:00").toLocaleDateString("en-IN", {
    weekday: "long",
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** Day-of-week name for a YYYY-MM-DD string, using local time */
function dayName(dateStr: string): string {
  return new Date(dateStr + "T00:00:00").toLocaleDateString("en-IN", { weekday: "short" });
}

const STATUS_DOT: Record<string, string> = {
  available: "bg-emerald-400",
  in_consultation: "bg-blue-400",
  on_break: "bg-amber-400",
  off_duty: "bg-slate-300",
};
const STATUS_LABEL: Record<string, string> = {
  available: "Available",
  in_consultation: "In consultation",
  on_break: "On break",
  off_duty: "Off duty",
};

type Step = "department" | "doctor" | "slot" | "details" | "success";
const STEP_LABELS = ["Department", "Doctor", "Date & slot", "Your details"];

/** Convert JS getDay() (0=Sun…6=Sat) to our 0=Mon…6=Sun encoding */
function jsDayToOurDay(jsDay: number): number {
  return jsDay === 0 ? 6 : jsDay - 1;
}

const INPUT_CLASS =
  "w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent transition-shadow";
const INPUT_ERROR_CLASS =
  "w-full rounded-xl border border-red-400 bg-white px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-red-400 focus:border-transparent transition-shadow";

// ── Component ──────────────────────────────────────────────────────

export default function BookPage() {
  const [doctors, setDoctors] = useState<DoctorResponse[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadingDoctors, setLoadingDoctors] = useState(true);

  const [step, setStep] = useState<Step>("department");
  const [selectedDept, setSelectedDept] = useState<string | null>(null);
  const [selectedDoctor, setSelectedDoctor] = useState<DoctorResponse | null>(null);

  // Slot selection
  const [selectedDate, setSelectedDate] = useState<string>(todayLocal());
  const [slots, setSlots] = useState<SlotResponse[]>([]);
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [slotsError, setSlotsError] = useState<string | null>(null);
  const [selectedSlot, setSelectedSlot] = useState<SlotResponse | null>(null);

  // Patient details
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<RegistrationResponse | null>(null);

  useEffect(() => {
    getDoctors()
      .then(setDoctors)
      .catch(() => setLoadError("Couldn't load doctors. Please try again."))
      .finally(() => setLoadingDoctors(false));
  }, []);

  // Reload slots when doctor or date changes
  useEffect(() => {
    if (!selectedDoctor || step !== "slot") return;
    setLoadingSlots(true);
    setSlotsError(null);
    setSelectedSlot(null);
    getDoctorSlots(selectedDoctor.id, selectedDate)
      .then((s) => {
        setSlots(s);
        if (s.length === 0) setSlotsError(null); // handled in render
      })
      .catch(() => setSlotsError("Couldn't load slots. Please try again."))
      .finally(() => setLoadingSlots(false));
  }, [selectedDoctor, selectedDate, step]);

  const grouped = groupByDepartment(doctors);
  const departments = Object.keys(grouped).sort();
  const doctorsInDept = selectedDept ? (grouped[selectedDept] ?? []) : [];

  const phoneError =
    phone && !validatePhone(phone)
      ? "Enter a valid phone number (at least 10 digits)"
      : null;
  const detailsValid =
    name.trim().length > 0 && !!validatePhone(phone) && !phoneError;

  const stepIndex: Record<Step, number> = {
    department: 0,
    doctor: 1,
    slot: 2,
    details: 3,
    success: 4,
  };

  function startOver() {
    setStep("department");
    setSelectedDept(null);
    setSelectedDoctor(null);
    setSelectedDate(todayLocal());
    setSlots([]);
    setSelectedSlot(null);
    setName(""); setPhone(""); setEmail("");
    setSubmitError(null); setConfirmation(null);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedDoctor || !selectedSlot || !detailsValid) return;
    setSubmitting(true);
    setSubmitError(null);
    const result = await registerBooked({
      name: name.trim(),
      phone: validatePhone(phone)!,
      ...(email.trim() ? { email: email.trim() } : {}),
      doctor_id: selectedDoctor.id,
      booked_slot_time: selectedSlot.slot_datetime,
    });
    setSubmitting(false);
    if (result.ok) {
      setConfirmation(result.data);
      setStep("success");
    } else if (result.status === 422) {
      setSubmitError(
        "This slot is no longer available. Please go back and choose another."
      );
    } else if (result.status === 404) {
      setSubmitError("Doctor not found. Please go back and select again.");
    } else {
      setSubmitError(result.detail || "Something went wrong. Please try again.");
    }
  }

  if (loadingDoctors) return <PageShell><LoadingSpinner color="indigo" /></PageShell>;
  if (loadError) return <PageShell><ErrorState message={loadError} /></PageShell>;
  if (step === "success" && confirmation) {
    return <RegistrationConfirmation data={confirmation} onStartOver={startOver} />;
  }

  const currentStepIndex = stepIndex[step];
  const hasSchedule =
    selectedDoctor &&
    selectedDoctor.working_days !== null &&
    selectedDoctor.slot_duration_minutes !== null;

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 via-white to-indigo-50">
      {/* Header */}
      <header className="bg-white border-b border-slate-100 shadow-sm">
        <div className="max-w-2xl mx-auto px-6 py-4 flex items-center gap-4">
          {step === "department" ? (
            <Link href="/" className="text-slate-400 hover:text-slate-600 transition-colors">
              <BackIcon />
            </Link>
          ) : (
            <button
              onClick={() => {
                if (step === "doctor") setStep("department");
                else if (step === "slot") setStep("doctor");
                else if (step === "details") setStep("slot");
              }}
              className="text-slate-400 hover:text-slate-600 transition-colors"
            >
              <BackIcon />
            </button>
          )}
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-indigo-600 flex items-center justify-center">
              <CalendarIcon className="w-4 h-4 text-white" />
            </div>
            <span className="font-semibold text-slate-900 text-sm">
              Book an appointment
            </span>
          </div>
        </div>
      </header>

      <main className="max-w-2xl mx-auto px-6 py-8">
        {/* Stepper */}
        <div className="flex items-center mb-8">
          {STEP_LABELS.map((label, i) => (
            <div key={label} className="flex items-center flex-1 last:flex-none">
              <div className="flex flex-col items-center gap-1">
                <div
                  className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-semibold transition-colors ${
                    i < currentStepIndex
                      ? "bg-indigo-600 text-white"
                      : i === currentStepIndex
                      ? "bg-indigo-600 text-white ring-4 ring-indigo-100"
                      : "bg-slate-200 text-slate-400"
                  }`}
                >
                  {i < currentStepIndex ? <CheckIcon /> : i + 1}
                </div>
                <span
                  className={`text-xs font-medium hidden sm:block whitespace-nowrap ${
                    i === currentStepIndex ? "text-indigo-600" : "text-slate-400"
                  }`}
                >
                  {label}
                </span>
              </div>
              {i < STEP_LABELS.length - 1 && (
                <div
                  className={`flex-1 h-0.5 mx-2 mb-4 transition-colors ${
                    i < currentStepIndex ? "bg-indigo-600" : "bg-slate-200"
                  }`}
                />
              )}
            </div>
          ))}
        </div>

        {/* ── Step 1: Department ────────────────────────────── */}
        {step === "department" && (
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-1">
              Select department
            </h2>
            <p className="text-slate-500 text-sm mb-6">
              Which department do you need to visit?
            </p>
            <div className="space-y-3">
              {departments.map((dept) => (
                <button
                  key={dept}
                  onClick={() => {
                    setSelectedDept(dept);
                    setStep("doctor");
                  }}
                  className="w-full bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-indigo-300 px-5 py-4 flex items-center justify-between text-left transition-all group"
                >
                  <div>
                    <p className="font-semibold text-slate-900">{dept}</p>
                    <p className="text-sm text-slate-400 mt-0.5">
                      {grouped[dept].length} doctor
                      {grouped[dept].length !== 1 ? "s" : ""}
                    </p>
                  </div>
                  <ChevronRight className="text-slate-300 group-hover:text-indigo-500 transition-colors" />
                </button>
              ))}
            </div>
          </div>
        )}

        {/* ── Step 2: Doctor ───────────────────────────────── */}
        {step === "doctor" && (
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-1">
              {selectedDept}
            </h2>
            <p className="text-slate-500 text-sm mb-6">
              Choose a doctor for your appointment.
            </p>
            <div className="space-y-3">
              {doctorsInDept.map((doc) => (
                <button
                  key={doc.id}
                  onClick={() => {
                    setSelectedDoctor(doc);
                    setStep("slot");
                  }}
                  className="w-full bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-indigo-300 px-5 py-4 flex items-center justify-between text-left transition-all group"
                >
                  <div className="flex items-center gap-4">
                    <div className="w-10 h-10 rounded-full bg-indigo-100 flex items-center justify-center shrink-0">
                      <DoctorIcon className="text-indigo-600" />
                    </div>
                    <div>
                      <p className="font-semibold text-slate-900">{doc.name}</p>
                      <div className="flex items-center gap-1.5 mt-0.5">
                        <span
                          className={`w-2 h-2 rounded-full ${STATUS_DOT[doc.status] ?? "bg-slate-300"}`}
                        />
                        <span className="text-sm text-slate-500">
                          {STATUS_LABEL[doc.status] ?? doc.status}
                        </span>
                      </div>
                      {!doc.working_days && (
                        <p className="text-xs text-amber-600 mt-0.5">
                          Schedule not set
                        </p>
                      )}
                    </div>
                  </div>
                  <ChevronRight className="text-slate-300 group-hover:text-indigo-500 shrink-0 transition-colors" />
                </button>
              ))}
            </div>
          </div>
        )}

        {/* ── Step 3: Date + Slots ─────────────────────────── */}
        {step === "slot" && (
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-1">
              Choose a date &amp; time
            </h2>

            {/* Doctor summary badge */}
            <div className="bg-indigo-50 border border-indigo-100 rounded-xl px-4 py-3 mb-5 flex items-center gap-3">
              <div className="w-8 h-8 rounded-full bg-indigo-100 flex items-center justify-center shrink-0">
                <DoctorIcon className="text-indigo-600 w-4 h-4" />
              </div>
              <div>
                <p className="text-sm font-semibold text-indigo-900">
                  {selectedDoctor?.name}
                </p>
                <p className="text-xs text-indigo-600">{selectedDept}</p>
              </div>
              <button
                onClick={() => setStep("doctor")}
                className="ml-auto text-xs text-indigo-500 hover:text-indigo-700 underline"
              >
                Change
              </button>
            </div>

            {!hasSchedule ? (
              <div className="bg-amber-50 border border-amber-200 rounded-2xl px-5 py-6 text-center">
                <p className="font-medium text-amber-800 mb-1">
                  Schedule not available
                </p>
                <p className="text-sm text-amber-700">
                  This doctor hasn&apos;t set their appointment schedule yet.
                  Please choose a different doctor or try walk-in registration.
                </p>
              </div>
            ) : (
              <>
                {/* Schedule info */}
                <div className="flex items-center gap-2 text-xs text-slate-500 mb-4">
                  <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  {selectedDoctor!.slot_start_time} – {selectedDoctor!.slot_end_time},&nbsp;
                  {selectedDoctor!.slot_duration_minutes}-min slots &nbsp;·&nbsp;
                  {(selectedDoctor!.working_days ?? [])
                    .map((d) => ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"][d])
                    .join(", ")}
                </div>

                {/* Date picker — horizontal scroll of next 14 days */}
                <div className="mb-6">
                  <p className="text-sm font-medium text-slate-700 mb-2">
                    Select date
                  </p>
                  <div className="flex gap-2 overflow-x-auto pb-2">
                    {Array.from({ length: 14 }, (_, i) => {
                      const d = new Date();
                      d.setDate(d.getDate() + i);
                      const val = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
                      const isSelected = val === selectedDate;
                      const isWorkingDay = (selectedDoctor!.working_days ?? []).includes(jsDayToOurDay(d.getDay()));
                      return (
                        <button
                          key={val}
                          onClick={() => setSelectedDate(val)}
                          disabled={!isWorkingDay}
                          className={`flex flex-col items-center px-3 py-2.5 rounded-xl shrink-0 transition-all border text-sm ${
                            isSelected
                              ? "bg-indigo-600 text-white border-indigo-600 shadow-sm"
                              : isWorkingDay
                              ? "bg-white border-slate-200 text-slate-700 hover:border-indigo-300 hover:bg-indigo-50"
                              : "bg-slate-50 border-slate-100 text-slate-300 cursor-not-allowed"
                          }`}
                        >
                          <span className="text-xs font-medium opacity-80">
                            {dayName(val)}
                          </span>
                          <span className="font-bold text-base leading-tight">
                            {d.getDate()}
                          </span>
                          <span className="text-xs opacity-70">
                            {d.toLocaleDateString("en-IN", { month: "short" })}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Slot grid */}
                <div>
                  <p className="text-sm font-medium text-slate-700 mb-2">
                    Available times —{" "}
                    <span className="text-slate-500 font-normal">
                      {formatDateLabel(selectedDate)}
                    </span>
                  </p>

                  {loadingSlots ? (
                    <div className="flex items-center justify-center py-10 gap-3">
                      <div className="w-6 h-6 rounded-full border-4 border-slate-200 border-t-indigo-600 animate-spin" />
                      <span className="text-slate-500 text-sm">Loading slots…</span>
                    </div>
                  ) : slotsError ? (
                    <p className="text-red-500 text-sm py-4">{slotsError}</p>
                  ) : slots.length === 0 ? (
                    <div className="bg-slate-50 border border-slate-200 rounded-2xl px-5 py-6 text-center">
                      <p className="font-medium text-slate-700 mb-1">
                        No slots available
                      </p>
                      <p className="text-sm text-slate-500">
                        {(selectedDoctor!.working_days ?? []).includes(
                          jsDayToOurDay(new Date(selectedDate + "T00:00:00").getDay())
                        )
                          ? "All slots for this date are booked or in the past."
                          : "The doctor doesn't work on this day. Pick another date."}
                      </p>
                    </div>
                  ) : (
                    <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                      {slots.map((slot) => {
                        const isSelected =
                          selectedSlot?.slot_datetime === slot.slot_datetime;
                        return (
                          <button
                            key={slot.slot_datetime}
                            onClick={() =>
                              !slot.booked && setSelectedSlot(slot)
                            }
                            disabled={slot.booked}
                            className={`rounded-xl px-2 py-3 text-sm font-medium text-center transition-all border ${
                              slot.booked
                                ? "bg-slate-50 border-slate-100 text-slate-300 cursor-not-allowed line-through"
                                : isSelected
                                ? "bg-indigo-600 text-white border-indigo-600 shadow-sm"
                                : "bg-white border-slate-200 text-slate-700 hover:border-indigo-300 hover:bg-indigo-50"
                            }`}
                          >
                            {slot.label}
                            {slot.booked && (
                              <span className="block text-xs mt-0.5 opacity-60">
                                Booked
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>

                {/* Continue button */}
                {selectedSlot && (
                  <div className="mt-6 pt-4 border-t border-slate-100">
                    <div className="bg-indigo-50 border border-indigo-100 rounded-xl px-4 py-3 mb-4 flex items-center gap-2 text-sm text-indigo-800">
                      <CalendarIcon className="w-4 h-4 shrink-0 text-indigo-500" />
                      <span>
                        <strong>{formatDateLabel(selectedDate)}</strong>
                        {" at "}
                        <strong>{selectedSlot.label}</strong>
                      </span>
                    </div>
                    <button
                      onClick={() => setStep("details")}
                      className="w-full rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-base font-semibold py-4 transition-colors"
                    >
                      Continue to details →
                    </button>
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {/* ── Step 4: Details ──────────────────────────────── */}
        {step === "details" && (
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-4">
              Your details
            </h2>

            {/* Appointment summary */}
            <div className="bg-white border border-slate-200 rounded-2xl divide-y divide-slate-100 mb-6 shadow-sm">
              <div className="px-4 py-3 flex items-center gap-3">
                <div className="w-8 h-8 rounded-full bg-indigo-100 flex items-center justify-center shrink-0">
                  <DoctorIcon className="text-indigo-600 w-4 h-4" />
                </div>
                <div>
                  <p className="text-xs text-slate-400 uppercase tracking-wide font-medium">Doctor</p>
                  <p className="font-semibold text-slate-900 text-sm">{selectedDoctor?.name}</p>
                </div>
                <button
                  onClick={() => setStep("doctor")}
                  className="ml-auto text-xs text-indigo-500 hover:text-indigo-700 underline"
                >
                  Change
                </button>
              </div>
              <div className="px-4 py-3 flex items-center gap-3">
                <div className="w-8 h-8 rounded-full bg-indigo-100 flex items-center justify-center shrink-0">
                  <CalendarIcon className="w-4 h-4 text-indigo-600" />
                </div>
                <div>
                  <p className="text-xs text-slate-400 uppercase tracking-wide font-medium">Slot</p>
                  <p className="font-semibold text-slate-900 text-sm">
                    {formatDateLabel(selectedDate)} at {selectedSlot?.label}
                  </p>
                </div>
                <button
                  onClick={() => setStep("slot")}
                  className="ml-auto text-xs text-indigo-500 hover:text-indigo-700 underline"
                >
                  Change
                </button>
              </div>
            </div>

            <div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 mb-6">
              <p className="text-xs text-amber-700 leading-relaxed">
                <strong>Note:</strong> This is a time request, not a confirmed
                reservation. The clinic will see you as close to your requested
                time as the queue allows.
              </p>
            </div>

            <form onSubmit={handleSubmit} noValidate className="space-y-5">
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1.5">
                  Full name <span className="text-red-500">*</span>
                </label>
                <input
                  type="text" required autoComplete="name" value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="Your full name" className={INPUT_CLASS}
                />
              </div>

              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1.5">
                  Phone number <span className="text-red-500">*</span>
                </label>
                <input
                  type="tel" required autoComplete="tel" inputMode="numeric"
                  value={phone} onChange={(e) => setPhone(e.target.value)}
                  placeholder="10-digit mobile number"
                  className={phoneError ? INPUT_ERROR_CLASS : INPUT_CLASS}
                />
                {phoneError && (
                  <p className="text-xs text-red-500 mt-1.5">{phoneError}</p>
                )}
              </div>

              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1.5">
                  Email{" "}
                  <span className="text-slate-400 font-normal">(optional)</span>
                </label>
                <input
                  type="email" autoComplete="email" value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="your@email.com" className={INPUT_CLASS}
                />
              </div>

              {submitError && (
                <div
                  role="alert"
                  className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700 flex items-start gap-2"
                >
                  <svg className="w-4 h-4 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  {submitError}
                </div>
              )}

              <button
                type="submit"
                disabled={!detailsValid || submitting}
                className="w-full rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-base font-semibold py-4 disabled:opacity-40 transition-colors mt-2"
              >
                {submitting ? (
                  <span className="flex items-center justify-center gap-2">
                    <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    Submitting…
                  </span>
                ) : (
                  "Confirm appointment →"
                )}
              </button>
            </form>
          </div>
        )}
      </main>
    </div>
  );
}

// ── Icon components ────────────────────────────────────────────────

function BackIcon() {
  return (
    <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" />
    </svg>
  );
}

function CalendarIcon({ className = "w-5 h-5" }: { className?: string }) {
  return (
    <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
    </svg>
  );
}

function DoctorIcon({ className = "w-5 h-5" }: { className?: string }) {
  return (
    <svg className={className} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
    </svg>
  );
}

function ChevronRight({ className = "" }: { className?: string }) {
  return (
    <svg className={`w-5 h-5 shrink-0 ${className}`} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
    </svg>
  );
}

function CheckIcon() {
  return (
    <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
      <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
    </svg>
  );
}

function LoadingSpinner({ color = "indigo" }: { color?: string }) {
  return (
    <div className="flex flex-col items-center gap-3 py-20">
      <div className={`w-10 h-10 rounded-full border-4 border-slate-200 border-t-${color}-600 animate-spin`} />
      <p className="text-slate-500 text-sm">Loading…</p>
    </div>
  );
}

function ErrorState({ message }: { message: string }) {
  return (
    <div className="flex flex-col items-center gap-4 py-20 text-center">
      <p className="text-slate-700 font-medium">{message}</p>
      <button
        onClick={() => window.location.reload()}
        className="px-5 py-2.5 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700"
      >
        Retry
      </button>
    </div>
  );
}

function PageShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 via-white to-indigo-50">
      <div className="max-w-2xl mx-auto px-6 py-8">{children}</div>
    </div>
  );
}
