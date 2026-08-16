"use client";

/**
 * /book — Appointment booking flow
 *
 * Four in-page steps:
 *   1. Pick department  (derived from GET /doctors — no hardcoded list)
 *   2. Pick doctor
 *   3. Enter patient details + requested date/time
 *   4. Confirm → POST /register/booked → RegistrationConfirmation
 *
 * Phone validation mirrors app/schemas/registration.py:
 *   - Strip [\s\-\(\)\+], must have ≥10 digits
 * Date/time: must be in the future (enforced server-side too, but we catch
 * it client-side for immediate feedback). Past-date submissions return 422,
 * handled explicitly with a styled error — not a raw failed request.
 *
 * No staff-facing links anywhere on this page.
 */

import { useEffect, useState } from "react";
import Link from "next/link";
import { getDoctors, registerBooked, DoctorResponse, RegistrationResponse } from "@/lib/api";
import RegistrationConfirmation from "@/components/RegistrationConfirmation";

// ── Helpers ────────────────────────────────────────────────────────

function groupByDepartment(doctors: DoctorResponse[]): Record<string, DoctorResponse[]> {
  return doctors.reduce<Record<string, DoctorResponse[]>>((acc, doc) => {
    if (!acc[doc.department]) acc[doc.department] = [];
    acc[doc.department].push(doc);
    return acc;
  }, {});
}

/** Mirror of backend phone validator: strip formatting chars, require ≥10 digits */
function validatePhone(raw: string): string | null {
  const cleaned = raw.replace(/[\s\-\(\)\+]/g, "");
  if (!/^\d{10,15}$/.test(cleaned)) return null;
  return cleaned;
}

/** Min datetime-local value: now + 1 minute, formatted for <input type="datetime-local"> */
function minDatetimeLocal(): string {
  const d = new Date(Date.now() + 60_000);
  return d.toISOString().slice(0, 16);
}

type Step = "department" | "doctor" | "details" | "success";

// ── Component ──────────────────────────────────────────────────────

export default function BookPage() {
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
  const [slotTime, setSlotTime] = useState("");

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

  // ── Derived ──────────────────────────────────────────────────────
  const grouped = groupByDepartment(doctors);
  const departments = Object.keys(grouped).sort();
  const doctorsInDept = selectedDept ? (grouped[selectedDept] ?? []) : [];

  // ── Validation ────────────────────────────────────────────────────
  const nameError = name.trim().length === 0 ? null : name.trim().length > 255 ? "Name too long" : null;
  const phoneError = phone.length === 0
    ? null
    : validatePhone(phone) === null
    ? "Enter a valid phone number (min 10 digits)"
    : null;
  const slotError = slotTime === ""
    ? null
    : new Date(slotTime) <= new Date()
    ? "Please pick a future date and time"
    : null;

  const detailsValid =
    name.trim().length > 0 &&
    validatePhone(phone) !== null &&
    slotTime !== "" &&
    new Date(slotTime) > new Date() &&
    !nameError &&
    !phoneError &&
    !slotError;

  // ── Actions ───────────────────────────────────────────────────────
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

    // Convert datetime-local (local time, no tz) to ISO-8601 with timezone.
    // The browser gives "2026-09-01T14:30" — append the local tz offset so
    // the backend receives a timezone-aware datetime and can compare to IST.
    const localDate = new Date(slotTime);
    const isoWithTz = localDate.toISOString(); // UTC ISO string

    const result = await registerBooked({
      name: name.trim(),
      phone: validatePhone(phone)!,
      ...(email.trim() ? { email: email.trim() } : {}),
      doctor_id: selectedDoctor.id,
      booked_slot_time: isoWithTz,
    });

    setSubmitting(false);

    if (result.ok) {
      setConfirmation(result.data);
      setStep("success");
    } else {
      if (result.status === 422) {
        setSubmitError("The requested time must be in the future. Please pick a later date and time.");
      } else if (result.status === 404) {
        setSubmitError("The selected doctor was not found. Please go back and select a different doctor.");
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
    setSlotTime("");
    setSubmitError(null);
    setConfirmation(null);
  }

  // ── Loading state ─────────────────────────────────────────────────
  if (loadingDoctors) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-white">
        <div className="text-center">
          <div className="w-8 h-8 rounded-full border-4 border-slate-200 border-t-indigo-600 animate-spin mx-auto mb-3" />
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
            className="px-5 py-2.5 rounded-xl bg-indigo-600 text-white text-sm font-medium"
          >
            Retry
          </button>
        </div>
      </div>
    );
  }

  // ── Success ───────────────────────────────────────────────────────
  if (step === "success" && confirmation) {
    return <RegistrationConfirmation data={confirmation} onStartOver={startOver} />;
  }

  // ── Step shell ────────────────────────────────────────────────────
  return (
    <div className="min-h-screen bg-white flex flex-col px-5 pt-6 pb-10 max-w-sm mx-auto">
      {/* Back nav */}
      <div className="flex items-center gap-3 mb-6">
        {step === "department" && (
          <Link href="/" className="text-sm text-slate-500 hover:text-slate-700 flex items-center gap-1">
            ← Home
          </Link>
        )}
        {step === "doctor" && (
          <button onClick={() => setStep("department")} className="text-sm text-slate-500 hover:text-slate-700 flex items-center gap-1">
            ← Departments
          </button>
        )}
        {step === "details" && (
          <button onClick={() => setStep("doctor")} className="text-sm text-slate-500 hover:text-slate-700 flex items-center gap-1">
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
                ? "bg-indigo-600"
                : i < ["department", "doctor", "details"].indexOf(step)
                ? "bg-indigo-300"
                : "bg-slate-200"
            }`}
          />
        ))}
      </div>

      {/* ── Step 1: Department ───────────────────────────────────── */}
      {step === "department" && (
        <>
          <h1 className="text-2xl font-bold text-slate-900 mb-1">Book an appointment</h1>
          <p className="text-slate-500 text-sm mb-6">Select a department to get started.</p>
          <div className="space-y-3">
            {departments.map((dept) => (
              <button
                key={dept}
                onClick={() => selectDept(dept)}
                className="w-full flex items-center justify-between rounded-2xl border border-slate-200 px-5 py-4 text-left hover:border-indigo-300 hover:bg-indigo-50 transition-colors active:scale-[0.99]"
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
          <p className="text-slate-500 text-sm mb-6">Choose a doctor for your appointment.</p>
          <div className="space-y-3">
            {doctorsInDept.map((doc) => (
              <button
                key={doc.id}
                onClick={() => selectDoctor(doc)}
                className="w-full flex items-center justify-between rounded-2xl border border-slate-200 px-5 py-4 text-left hover:border-indigo-300 hover:bg-indigo-50 transition-colors active:scale-[0.99]"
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
          <p className="text-slate-500 text-sm mb-1">
            Appointment with <strong>{selectedDoctor?.name}</strong>
          </p>
          <p className="text-xs text-amber-600 mb-6 leading-snug">
            ⚠️ This is a time request, not a confirmed reservation. We&apos;ll accommodate
            you as close to your requested time as possible.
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
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500"
              />
              {nameError && <p className="text-xs text-red-500 mt-1">{nameError}</p>}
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
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500"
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
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500"
              />
            </div>

            {/* Requested date/time */}
            <div>
              <label htmlFor="slotTime" className="block text-sm font-medium text-slate-700 mb-1">
                Requested date &amp; time <span className="text-red-500">*</span>
              </label>
              <input
                id="slotTime"
                type="datetime-local"
                required
                min={minDatetimeLocal()}
                value={slotTime}
                onChange={(e) => setSlotTime(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-4 py-3 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500"
              />
              {slotError && <p className="text-xs text-red-500 mt-1">{slotError}</p>}
            </div>

            {/* Server-side error */}
            {submitError && (
              <div role="alert" className="rounded-xl bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-700">
                {submitError}
              </div>
            )}

            {/* Submit */}
            <button
              type="submit"
              disabled={!detailsValid || submitting}
              className="w-full rounded-xl bg-indigo-600 text-white text-base font-semibold py-4 disabled:opacity-50 transition-opacity mt-2"
            >
              {submitting ? (
                <span className="flex items-center justify-center gap-2">
                  <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin inline-block" />
                  Submitting…
                </span>
              ) : (
                "Request appointment →"
              )}
            </button>
          </form>
        </>
      )}
    </div>
  );
}
