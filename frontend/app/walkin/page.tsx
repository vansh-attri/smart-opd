"use client";

/**
 * /walkin — Walk-in registration flow
 * Steps: Department → Doctor → Details → Confirmation
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { getDoctors, registerWalkin, DoctorResponse, RegistrationResponse } from "@/lib/api";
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

const INPUT_CLASS = "w-full rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-emerald-500 focus:border-transparent transition-shadow";
const INPUT_ERROR_CLASS = "w-full rounded-xl border border-red-400 bg-white px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-red-400 focus:border-transparent transition-shadow";

export default function WalkinPage() {
  const [doctors, setDoctors] = useState<DoctorResponse[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadingDoctors, setLoadingDoctors] = useState(true);

  const [step, setStep] = useState<Step>("department");
  const [selectedDept, setSelectedDept] = useState<string | null>(null);
  const [selectedDoctor, setSelectedDoctor] = useState<DoctorResponse | null>(null);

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

  const grouped = groupByDepartment(doctors);
  const departments = Object.keys(grouped).sort();
  const doctorsInDept = selectedDept ? (grouped[selectedDept] ?? []) : [];

  const phoneError = phone && !validatePhone(phone) ? "Enter a valid phone number (at least 10 digits)" : null;
  const detailsValid = name.trim().length > 0 && !!validatePhone(phone) && !phoneError;

  const stepIndex = { department: 0, doctor: 1, details: 2, success: 3 }[step];

  function startOver() {
    setStep("department"); setSelectedDept(null); setSelectedDoctor(null);
    setName(""); setPhone(""); setEmail("");
    setSubmitError(null); setConfirmation(null);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedDoctor || !detailsValid) return;
    setSubmitting(true); setSubmitError(null);
    const result = await registerWalkin({
      name: name.trim(),
      phone: validatePhone(phone)!,
      ...(email.trim() ? { email: email.trim() } : {}),
      doctor_id: selectedDoctor.id,
    });
    setSubmitting(false);
    if (result.ok) { setConfirmation(result.data); setStep("success"); }
    else if (result.status === 404) setSubmitError("Doctor not found. Please go back and select again.");
    else setSubmitError(result.detail || "Something went wrong. Please try again.");
  }

  if (loadingDoctors) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-emerald-50 via-white to-teal-50 flex items-center justify-center">
        <div className="text-center">
          <div className="w-10 h-10 rounded-full border-4 border-slate-200 border-t-emerald-600 animate-spin mx-auto mb-3" />
          <p className="text-slate-500 text-sm">Loading…</p>
        </div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-emerald-50 via-white to-teal-50 flex items-center justify-center px-6">
        <div className="text-center max-w-xs">
          <p className="text-slate-700 font-medium mb-4">{loadError}</p>
          <button onClick={() => window.location.reload()}
            className="px-5 py-2.5 rounded-xl bg-emerald-600 text-white text-sm font-medium hover:bg-emerald-700">
            Retry
          </button>
        </div>
      </div>
    );
  }

  if (step === "success" && confirmation) {
    return <RegistrationConfirmation data={confirmation} onStartOver={startOver} />;
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-emerald-50 via-white to-teal-50">
      {/* Header */}
      <header className="bg-white border-b border-slate-100 shadow-sm">
        <div className="max-w-2xl mx-auto px-6 py-4 flex items-center gap-4">
          <Link href="/" className="text-slate-400 hover:text-slate-600 transition-colors">
            <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" />
            </svg>
          </Link>
          <div className="flex items-center gap-2.5">
            <div className="w-7 h-7 rounded-lg bg-emerald-600 flex items-center justify-center">
              <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
              </svg>
            </div>
            <span className="font-semibold text-slate-900 text-sm">Walk-in registration</span>
          </div>
        </div>
      </header>

      <main className="max-w-2xl mx-auto px-6 py-8">
        {/* Progress stepper */}
        <div className="flex items-center gap-0 mb-8">
          {STEP_LABELS.map((label, i) => (
            <div key={label} className="flex items-center flex-1 last:flex-none">
              <div className="flex flex-col items-center gap-1">
                <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-semibold transition-colors ${
                  i < stepIndex ? "bg-emerald-600 text-white" :
                  i === stepIndex ? "bg-emerald-600 text-white ring-4 ring-emerald-100" :
                  "bg-slate-200 text-slate-500"
                }`}>
                  {i < stepIndex ? (
                    <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                    </svg>
                  ) : i + 1}
                </div>
                <span className={`text-xs font-medium hidden sm:block ${i === stepIndex ? "text-emerald-600" : "text-slate-400"}`}>
                  {label}
                </span>
              </div>
              {i < STEP_LABELS.length - 1 && (
                <div className={`flex-1 h-0.5 mx-2 mb-4 transition-colors ${i < stepIndex ? "bg-emerald-600" : "bg-slate-200"}`} />
              )}
            </div>
          ))}
        </div>

        {/* ── Step 1: Department ─────────────────────────────── */}
        {step === "department" && (
          <div>
            <h2 className="text-2xl font-bold text-slate-900 mb-1">Select department</h2>
            <p className="text-slate-500 text-sm mb-6">
              Which department do you need today?
            </p>
            <div className="space-y-3">
              {departments.map((dept) => (
                <button key={dept} onClick={() => { setSelectedDept(dept); setStep("doctor"); }}
                  className="w-full bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-emerald-300 px-5 py-4 flex items-center justify-between text-left transition-all duration-150 group">
                  <div>
                    <p className="font-semibold text-slate-900">{dept}</p>
                    <p className="text-sm text-slate-400 mt-0.5">
                      {grouped[dept].length} doctor{grouped[dept].length !== 1 ? "s" : ""} available
                    </p>
                  </div>
                  <svg className="w-5 h-5 text-slate-300 group-hover:text-emerald-500 transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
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
            <p className="text-slate-500 text-sm mb-6">Choose your doctor.</p>
            <div className="space-y-3">
              {doctorsInDept.map((doc) => (
                <button key={doc.id} onClick={() => { setSelectedDoctor(doc); setStep("details"); }}
                  className="w-full bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-emerald-300 px-5 py-4 flex items-center justify-between text-left transition-all duration-150 group">
                  <div className="flex items-center gap-4">
                    <div className="w-10 h-10 rounded-full bg-emerald-100 flex items-center justify-center shrink-0">
                      <svg className="w-5 h-5 text-emerald-600" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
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
                  <svg className="w-5 h-5 text-slate-300 group-hover:text-emerald-500 shrink-0 transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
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
            <h2 className="text-2xl font-bold text-slate-900 mb-4">Your details</h2>

            {/* Selection summary */}
            <div className="bg-emerald-50 border border-emerald-100 rounded-xl px-4 py-3 mb-6 flex items-center gap-3">
              <div className="w-8 h-8 rounded-full bg-emerald-100 flex items-center justify-center shrink-0">
                <svg className="w-4 h-4 text-emerald-600" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
                </svg>
              </div>
              <div>
                <p className="text-sm font-semibold text-emerald-900">{selectedDoctor?.name}</p>
                <p className="text-xs text-emerald-600">{selectedDept}</p>
              </div>
              <button onClick={() => setStep("doctor")} className="ml-auto text-xs text-emerald-600 hover:text-emerald-800 underline">
                Change
              </button>
            </div>

            <form onSubmit={handleSubmit} noValidate className="space-y-5">
              <div>
                <label htmlFor="name" className="block text-sm font-medium text-slate-700 mb-1.5">
                  Full name <span className="text-red-500">*</span>
                </label>
                <input id="name" type="text" required autoComplete="name" value={name}
                  onChange={(e) => setName(e.target.value)} placeholder="Your full name"
                  className={INPUT_CLASS} />
              </div>

              <div>
                <label htmlFor="phone" className="block text-sm font-medium text-slate-700 mb-1.5">
                  Phone number <span className="text-red-500">*</span>
                </label>
                <input id="phone" type="tel" required autoComplete="tel" inputMode="numeric"
                  value={phone} onChange={(e) => setPhone(e.target.value)}
                  placeholder="10-digit mobile number"
                  className={phoneError ? INPUT_ERROR_CLASS : INPUT_CLASS} />
                {phoneError && <p className="text-xs text-red-500 mt-1.5">{phoneError}</p>}
              </div>

              <div>
                <label htmlFor="email" className="block text-sm font-medium text-slate-700 mb-1.5">
                  Email <span className="text-slate-400 font-normal">(optional)</span>
                </label>
                <input id="email" type="email" autoComplete="email" value={email}
                  onChange={(e) => setEmail(e.target.value)} placeholder="your@email.com"
                  className={INPUT_CLASS} />
              </div>

              {submitError && (
                <div role="alert" className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700 flex items-start gap-2">
                  <svg className="w-4 h-4 shrink-0 mt-0.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  {submitError}
                </div>
              )}

              <button type="submit" disabled={!detailsValid || submitting}
                className="w-full rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-base font-semibold py-4 disabled:opacity-40 transition-all duration-150 mt-2">
                {submitting ? (
                  <span className="flex items-center justify-center gap-2">
                    <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                    Registering…
                  </span>
                ) : "Join the queue →"}
              </button>
            </form>
          </div>
        )}
      </main>
    </div>
  );
}
