"use client";

/**
 * /book — Appointment booking flow
 * Steps: Department → Doctor → Details → Confirmation
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { getDoctors, registerBooked, DoctorResponse, RegistrationResponse } from "@/lib/api";
import RegistrationConfirmation from "@/components/RegistrationConfirmation";

function groupByDepartment(doctors: DoctorResponse[]): Record<string, DoctorResponse[]> {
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

function minDatetimeLocal(): string {
  const d = new Date(Date.now() + 60_000);
  return d.toISOString().slice(0, 16);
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

type Step = "department" | "doctor" | "details" | "success";
const STEP_LABELS = ["Department", "Doctor", "Your details"];

export default function BookPage() {
  const [doctors, setDoctors] = useState<DoctorResponse[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadingDoctors, setLoadingDoctors] = useState(true);

  const [step, setStep] = useState<Step>("department");
  const [selectedDept, setSelectedDept] = useState<string | null>(null);
  const [selectedDoctor, setSelectedDoctor] = useState<DoctorResponse | null>(null);

  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [slotTime, setSlotTime] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<RegistrationResponse | null>(null);

  useEffect(() => {
    getDoctors()
      .then(setDoctors)
      .catch(() => setLoadError("Couldn't load doctors. Please try again."))
      .finally(() => setLoadingDoctors(false));
  }, []);

  const grouped = groupByDepartment(doctors);
  const departments = Object.keys(grouped).sort();
  const doctorsInDept = selectedDept ? (grouped[selectedDept] ?? []) : [];

  const phoneError = phone && !validatePhone(phone) ? "Enter a valid phone number (at least 10 digits)" : null;
  const slotError = slotTime && new Date(slotTime) <= new Date() ? "Please pick a future date and time" : null;
  const detailsValid = name.trim().length > 0 && !!validatePhone(phone) && !!slotTime && !slotError;

  const stepIndex = { department: 0, doctor: 1, details: 2, success: 3 }[step];

  function startOver() {
    setStep("department"); setSelectedDept(null); setSelectedDoctor(null);
    setName(""); setPhone(""); setEmail(""); setSlotTime("");
    setSubmitError(null); setConfirmation(null);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedDoctor || !detailsValid) return;
    setSubmitting(true); setSubmitError(null);
    const result = await registerBooked({
      name: name.trim(),
      phone: validatePhone(phone)!,
      ...(email.trim() ? { email: email.trim() } : {}),
      doctor_id: selectedDoctor.id,
      booked_slot_time: new Date(slotTime).toISOString(),
    });
    setSubmitting(false);
    if (result.ok) { setConfirmation(result.data); setStep("success"); }
    else if (result.status === 422) setSubmitError("The requested time must be in the future. Please pick a later date and time.");
    else if (result.status === 404) setSubmitError("Doctor not found. Please go back and select again.");
    else setSubmitError(result.detail || "Something went wrong. Please try again.");
  }

  if (loadingDoctors) return <PageShell><LoadingSpinner /></PageShell>;
  if (loadError) return <PageShell><ErrorState message={loadError} /></PageShell>;
  if (step === "success" && confirmation) {
    return <RegistrationConfirmation data={confirmation} onStartOver={startOver} />;
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 via-white to-indigo-50">
      {/* Header */}
      <header className="bg-white border-b border-slate-100 shadow-sm">
        <div className="max-w-2xl mx-auto px-6 py-4 flex items-center gap-4">
          <Link href="/" className="text-slate-400 hover:text-slate-600 transition-colors">
            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" />
            </svg>
          </Link>
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-indigo-600 flex items-center justify-center">
              <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
              </svg>
            </div>
            <span className="font-semibold text-slate-900 text-sm">Book an appointment</span>
          </div>
        </div>
      </header>

      <main className="max-w-2xl mx-auto px-6 py-8">
        {/* Progress stepper */}
        {step !== "success" && (
          <div className="flex items-center gap-0 mb-8">
            {STEP_LABELS.map((label, i) => (
              <div key={label} className="flex items-center flex-1 last:flex-none">
                <div className="flex flex-col items-center gap-1">
                  <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-semibold transition-colors ${
                    i < stepIndex ? "bg-indigo-600 text-white" :
                    i === stepIndex ? "bg-indigo-600 text-white ring-4 ring-indigo-100" :
                    "bg-slate-200 text-slate-500"
                  }`}>
                    {i < stepIndex ? (
                      <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
                        <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                      </svg>
                    ) : i + 1}
                  </div>
                  <span className={`text-xs font-medium hidden sm:block ${i === stepIndex ? "text-indigo-600" : "text-slate-400"}`}>
                    {label}
                  </span>
                </div>
                {i < STEP_LABELS.length - 1 && (
                  <div className={`flex-1 h-0.5 mx-2 mb-4 transition-colors ${i < stepIndex ? "bg-indigo-600" : "bg-slate-200"}`} />
                )}
              </div>
            ))}
          </div>
        )}

        {/* ── Step 1: Department ─────────────────────────────── */}
        {step === "department" && (
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-1">Select department</h2>
            <p className="text-slate-500 text-sm mb-6">Which department do you need to visit?</p>
            <div className="space-y-3">
              {departments.map((dept) => (
                <button
                  key={dept}
                  onClick={() => { setSelectedDept(dept); setStep("doctor"); }}
                  className="w-full bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-indigo-300 px-5 py-4 flex items-center justify-between text-left transition-all duration-150 group"
                >
                  <div>
                    <p className="font-semibold text-slate-900">{dept}</p>
                    <p className="text-sm text-slate-400 mt-0.5">
                      {grouped[dept].length} doctor{grouped[dept].length !== 1 ? "s" : ""} available
                    </p>
                  </div>
                  <svg className="w-5 h-5 text-slate-300 group-hover:text-indigo-500 group-hover:translate-x-0.5 transition-all" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
                  </svg>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* ── Step 2: Doctor ──────────────────────────────────── */}
        {step === "doctor" && (
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-1">{selectedDept}</h2>
            <p className="text-slate-500 text-sm mb-6">Choose a doctor for your appointment.</p>
            <div className="space-y-3">
              {doctorsInDept.map((doc) => (
                <button
                  key={doc.id}
                  onClick={() => { setSelectedDoctor(doc); setStep("details"); }}
                  className="w-full bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-indigo-300 px-5 py-4 flex items-center justify-between text-left transition-all duration-150 group"
                >
                  <div className="flex items-center gap-4">
                    <div className="w-10 h-10 rounded-full bg-indigo-100 flex items-center justify-center shrink-0">
                      <svg className="w-5 h-5 text-indigo-600" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                        <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
                      </svg>
                    </div>
                    <div>
                      <p className="font-semibold text-slate-900">{doc.name}</p>
                      <div className="flex items-center gap-1.5 mt-0.5">
                        <span className={`inline-block w-2 h-2 rounded-full ${STATUS_DOT[doc.status] ?? "bg-slate-300"}`} />
                        <span className="text-sm text-slate-500">{STATUS_LABEL[doc.status] ?? doc.status}</span>
                      </div>
                    </div>
                  </div>
                  <svg className="w-5 h-5 text-slate-300 group-hover:text-indigo-500 shrink-0 transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
                  </svg>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* ── Step 3: Details ─────────────────────────────────── */}
        {step === "details" && (
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-1">Your details</h2>

            {/* Selection summary */}
            <div className="bg-indigo-50 border border-indigo-100 rounded-xl px-4 py-3 mb-5 flex items-center gap-3">
              <div className="w-8 h-8 rounded-full bg-indigo-100 flex items-center justify-center shrink-0">
                <svg className="w-4 h-4 text-indigo-600" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
                </svg>
              </div>
              <div>
                <p className="text-sm font-semibold text-indigo-900">{selectedDoctor?.name}</p>
                <p className="text-xs text-indigo-600">{selectedDept}</p>
              </div>
              <button onClick={() => setStep("doctor")} className="ml-auto text-xs text-indigo-500 hover:text-indigo-700 underline">Change</button>
            </div>

            <div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 mb-6">
              <p className="text-xs text-amber-700 leading-relaxed">
                <strong>Note:</strong> This is a time request, not a confirmed reservation.
                The clinic will see you as close to your requested time as the queue allows.
              </p>
            </div>

            <form onSubmit={handleSubmit} noValidate className="space-y-5">
              <FormField label="Full name" required>
                <input id="name" type="text" required autoComplete="name" value={name}
                  onChange={(e) => setName(e.target.value)} placeholder="Your full name"
                  className={INPUT_CLASS} />
              </FormField>

              <FormField label="Phone number" required error={phoneError}>
                <input id="phone" type="tel" required autoComplete="tel" inputMode="numeric"
                  value={phone} onChange={(e) => setPhone(e.target.value)}
                  placeholder="10-digit mobile number" className={phoneError ? INPUT_ERROR_CLASS : INPUT_CLASS} />
              </FormField>

              <FormField label="Email" optional>
                <input id="email" type="email" autoComplete="email" value={email}
                  onChange={(e) => setEmail(e.target.value)} placeholder="your@email.com"
                  className={INPUT_CLASS} />
              </FormField>

              <FormField label="Requested date & time" required error={slotError}>
                <input id="slotTime" type="datetime-local" required min={minDatetimeLocal()}
                  value={slotTime} onChange={(e) => setSlotTime(e.target.value)}
                  className={slotError ? INPUT_ERROR_CLASS : INPUT_CLASS} />
              </FormField>

              {submitError && <ErrorBanner message={submitError} />}

              <button type="submit" disabled={!detailsValid || submitting}
                className="w-full rounded-xl bg-indigo-600 hover:bg-indigo-700 text-white text-base font-semibold py-4 disabled:opacity-40 transition-all duration-150 mt-2">
                {submitting ? <Spinner label="Submitting…" /> : "Request appointment →"}
              </button>
            </form>
          </div>
        )}
      </main>
    </div>
  );
}

// ── Shared sub-components ──────────────────────────────────────────

const INPUT_CLASS = "w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-transparent transition-shadow";
const INPUT_ERROR_CLASS = "w-full rounded-xl border border-red-400 bg-white px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-red-400 focus:border-transparent transition-shadow";

function FormField({ label, required, optional, error, children }: {
  label: string; required?: boolean; optional?: boolean; error?: string | null; children: React.ReactNode;
}) {
  return (
    <div>
      <label className="block text-sm font-medium text-slate-700 mb-1.5">
        {label}
        {required && <span className="text-red-500 ml-0.5">*</span>}
        {optional && <span className="text-slate-400 font-normal ml-1">(optional)</span>}
      </label>
      {children}
      {error && <p className="text-xs text-red-500 mt-1.5 flex items-center gap-1">{error}</p>}
    </div>
  );
}

function ErrorBanner({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700 flex items-start gap-2">
      <svg className="w-4 h-4 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
        <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
      </svg>
      {message}
    </div>
  );
}

function Spinner({ label }: { label: string }) {
  return (
    <span className="flex items-center justify-center gap-2">
      <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
      {label}
    </span>
  );
}

function LoadingSpinner() {
  return (
    <div className="flex flex-col items-center gap-3 py-20">
      <div className="w-10 h-10 rounded-full border-4 border-slate-200 border-t-indigo-600 animate-spin" />
      <p className="text-slate-500 text-sm">Loading…</p>
    </div>
  );
}

function ErrorState({ message }: { message: string }) {
  return (
    <div className="flex flex-col items-center gap-4 py-20 text-center">
      <p className="text-slate-700 font-medium">{message}</p>
      <button onClick={() => window.location.reload()}
        className="px-5 py-2.5 rounded-xl bg-indigo-600 text-white text-sm font-medium hover:bg-indigo-700">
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
