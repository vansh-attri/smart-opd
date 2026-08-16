"use client";

/**
 * /walkin — Walk-in registration flow
 *
 * Three in-page steps:
 *   1. Pick department
 *   2. Pick doctor
 *   3. Enter patient details → POST /register/walkin → RegistrationConfirmation
 *
 * Walk-ins are patients physically present at the clinic right now.
 * No date/time needed. After confirmation they get a "Check in now"
 * button that routes directly to /checkin/{visitId}.
 *
 * No staff-facing links anywhere on this page.
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { getDoctors, registerWalkin, DoctorResponse, RegistrationResponse } from "@/lib/api";
import RegistrationConfirmation from "@/components/RegistrationConfirmation";

// ── Helpers ─────────────────────────────────────────────────────────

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

type Step = "department" | "doctor" | "details" | "success";

// ── Component ────────────────────────────────────────────────────────

export default function WalkinPage() {
  // Data loading
  const [doctors, setDoctors] = useState<DoctorResponse[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [loadingDoctors, setLoadingDoctors] = useState(true);

  // Flow state
  const [step, setStep] = useState<Step>("department");
  const [selectedDept, setSelectedDept] = useState<string | null>(null);
  const [selectedDoctor, setSelectedDoctor] = useState<DoctorResponse | null>(null);

  // Form fields
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");

  // Submission state
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<RegistrationResponse | null>(null);

  useEffect(() => {
    getDoctors()
      .then((docs) => setDoctors(docs))
      .catch(() => setLoadError("Couldn't load doctor list. Please try again."))
      .finally(() => setLoadingDoctors(false));
  }, []);

  const grouped = groupByDepartment(doctors);
  const departments = Object.keys(grouped).sort();
  const doctorsInDept = selectedDept ? (grouped[selectedDept] ?? []) : [];

  // Validation
  const phoneError = phone.length === 0
    ? null
    : validatePhone(phone) === null
    ? "Enter a valid phone number (min 10 digits)"
    : null;

  const detailsValid =
    name.trim().length > 0 &&
    validatePhone(phone) !== null &&
    !phoneError;

  // Actions
  function selectDept(dept: string) {
    setSelectedDept(dept);
    setSelectedDoctor(null);
    setStep("doctor");
  }

  function selectDoctor(doc: DoctorResponse) {
    setSelectedDoctor(doc);
    setStep("details");
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedDoctor || !detailsValid) return;

    setSubmitting(true);
    setSubmitError(null);

    const result = await registerWalkin({
      name: name.trim(),
      phone: validatePhone(phone)!,
      ...(email.trim() ? { email: email.trim() } : {}),
      doctor_id: selectedDoctor.id,
    });

    setSubmitting(false);

    if (result.ok) {
      setConfirmation(result.data);
      setStep("success");
    } else {
      if (result.status === 404) {
        setSubmitError("The selected doctor was not found. Please go back and choose a different doctor.");
      } else {
        setSubmitError(result.detail || "Something went wrong. Please try again.");
      }
    }
  }

  function startOver() {
    setStep("department");
    setSelectedDept(null);
    setSelectedDoctor(null);
    setName("");
    setPhone("");
    setEmail("");
    setSubmitError(null);
    setConfirmation(null);
  }

  // Loading
  if (loadingDoctors) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-white">
        <div className="text-center">
          <div className="w-8 h-8 rounded-full border-4 border-slate-200 border-t-slate-900 animate-spin mx-auto mb-3" />
          <p className="text-slate-500 text-sm">Loading…</p>
        </div>
      </div>
    );
  }

  if (loadError) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-white px-5">
        <div className="text-center max-w-xs">
          <p className="text-slate-700 font-medium mb-4">{loadError}</p>
          <button
            onClick={() => window.location.reload()}
            className="px-5 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-medium"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  // Success
  if (step === "success" && confirmation) {
    return <RegistrationConfirmation data={confirmation} onStartOver={startOver} />;
  }

  return (
    <div className="min-h-screen bg-white flex flex-col px-5 pt-6 pb-10 max-w-sm mx-auto">
      {/* Back nav */}
      <div className="flex items-center gap-3 mb-6">
        {step === "department" && (
          <Link href="/" className="text-sm text-slate-500 hover:text-slate-700">
            ← Home
          </Link>
        )}
        {step === "doctor" && (
          <button onClick={() => setStep("department")} className="text-sm text-slate-500 hover:text-slate-700">
            ← Departments
          </button>
        )}
        {step === "details" && (
          <button onClick={() => setStep("doctor")} className="text-sm text-slate-500 hover:text-slate-700">
            ← Doctors
          </button>
        )}
      </div>

      {/* Progress indicator */}
      <div className="flex gap-1.5 mb-6">
        {(["department", "doctor", "details"] as Step[]).map((s, i) => (
          <div
            key={s}
            className={`h-1 flex-1 rounded-full transition-colors ${
              step === s
                ? "bg-slate-900"
                : i < ["department", "doctor", "details"].indexOf(step)
                ? "bg-slate-500"
                : "bg-slate-200"
            }`}
          />
        ))}
      </div>

      {/* ── Step 1: Department ───────────────────────────────────── */}
      {step === "department" && (
        <>
          <h1 className="text-2xl font-bold text-slate-900 mb-1">Walk-in visit</h1>
          <p className="text-slate-500 text-sm mb-6">
            Select a department. You&apos;ll be added to today&apos;s queue after registering.
          </p>
          <div className="space-y-3">
            {departments.map((dept) => (
              <button
                key={dept}
                onClick={() => selectDept(dept)}
                className="w-full flex items-center justify-between rounded-2xl border border-slate-200 px-5 py-4 text-left hover:border-slate-400 hover:bg-slate-50 transition-colors active:scale-[0.99]"
              >
                <div>
                  <p className="font-semibold text-slate-800">{dept}</p>
                  <p className="text-sm text-slate-400 mt-0.5">
                    {grouped[dept].length} doctor{grouped[dept].length !== 1 ? "s" : ""}
                  </p>
                </div>
                <span className="text-slate-300 text-xl" aria-hidden="true">›</span>
              </button>
            ))}
          </div>
        </>
      )}

      {/* ── Step 2: Doctor ───────────────────────────────────────── */}
      {step === "doctor" && (
        <>
          <h1 className="text-2xl font-bold text-slate-900 mb-1">{selectedDept}</h1>
          <p className="text-slate-500 text-sm mb-6">Choose your doctor.</p>
          <div className="space-y-3">
            {doctorsInDept.map((doc) => (
              <button
                key={doc.id}
                onClick={() => selectDoctor(doc)}
                className="w-full flex items-center justify-between rounded-2xl border border-slate-200 px-5 py-4 text-left hover:border-slate-400 hover:bg-slate-50 transition-colors active:scale-[0.99]"
              >
                <div>
                  <p className="font-semibold text-slate-800">{doc.name}</p>
                  <p className="text-sm text-slate-400 mt-0.5 flex items-center gap-1.5">
                    <span
                      className={`inline-block w-2 h-2 rounded-full ${
                        doc.status === "available"
                          ? "bg-green-400"
                          : doc.status === "in_consultation"
                          ? "bg-blue-400"
                          : "bg-slate-300"
                      }`}
                      aria-hidden="true"
                    />
                    {doc.status === "available"
                      ? "Available"
                      : doc.status === "in_consultation"
                      ? "In consultation"
                      : doc.status === "on_break"
                      ? "On break"
                      : "Off duty"}
                  </p>
                </div>
                <span className="text-slate-300 text-xl" aria-hidden="true">›</span>
              </button>
            ))}
          </div>
        </>
      )}

      {/* ── Step 3: Details ──────────────────────────────────────── */}
      {step === "details" && (
        <>
          <h1 className="text-2xl font-bold text-slate-900 mb-1">Your details</h1>
          <p className="text-slate-500 text-sm mb-6">
            Walk-in with <strong>{selectedDoctor?.name}</strong>
          </p>

          <form onSubmit={handleSubmit} noValidate className="space-y-4">
            {/* Name */}
            <div>
              <label htmlFor="name" className="block text-sm font-medium text-slate-700 mb-1">
                Full name <span className="text-red-500">*</span>
              </label>
              <input
                id="name"
                type="text"
                required
                autoComplete="name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Your full name"
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-slate-500 focus:border-slate-500"
              />
            </div>

            {/* Phone */}
            <div>
              <label htmlFor="phone" className="block text-sm font-medium text-slate-700 mb-1">
                Phone number <span className="text-red-500">*</span>
              </label>
              <input
                id="phone"
                type="tel"
                required
                autoComplete="tel"
                inputMode="numeric"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="10-digit mobile number"
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-slate-500 focus:border-slate-500"
              />
              {phoneError && <p className="text-xs text-red-500 mt-1">{phoneError}</p>}
            </div>

            {/* Email (optional) */}
            <div>
              <label htmlFor="email" className="block text-sm font-medium text-slate-700 mb-1">
                Email <span className="text-slate-400 font-normal">(optional)</span>
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="your@email.com"
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-slate-500 focus:border-slate-500"
              />
            </div>

            {/* Server error */}
            {submitError && (
              <div role="alert" className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
                {submitError}
              </div>
            )}

            <button
              type="submit"
              disabled={!detailsValid || submitting}
              className="w-full rounded-xl bg-slate-900 text-white text-base font-semibold py-4 disabled:opacity-50 transition-opacity mt-2"
            >
              {submitting ? (
                <span className="flex items-center justify-center gap-2">
                  <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin inline-block" />
                  Registering…
                </span>
              ) : (
                "Join the queue →"
              )}
            </button>
          </form>
        </>
      )}
    </div>
  );
}
