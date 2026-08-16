"use client";

/**
 * RegistrationConfirmation
 *
 * Shared confirmation screen used by both the booking flow and walk-in flow.
 * Receives the full RegistrationResponse from the backend and renders:
 *   - The QR code (from qr_code_base64, rendered as a data URI — no extra fetch)
 *   - Visit details (token pending, doctor name, department)
 *   - For booked: the requested slot time with a "requested, not guaranteed" note
 *   - For walk-in: a "Check in now" button (patient is physically present)
 *   - A "screenshot this" instruction — this is the patient's access token
 *   - A link to /checkin/{visitId} for immediate check-in
 *   - A "back to home" link
 */

import Link from "next/link";
import { RegistrationResponse } from "@/lib/api";

interface Props {
  data: RegistrationResponse;
  /** Called when the patient wants to start a new registration */
  onStartOver: () => void;
}

function formatSlotTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString("en-IN", {
    weekday: "short",
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

export default function RegistrationConfirmation({ data, onStartOver }: Props) {
  const isBooked = data.source === "booked";
  const qrDataUri = `data:image/png;base64,${data.qr_code_base64}`;

  return (
    <div className="min-h-screen bg-white flex flex-col px-5 pt-8 pb-10 max-w-sm mx-auto">
      {/* Success header */}
      <div className="text-center mb-6">
        <div className="text-5xl mb-3" aria-hidden="true">✅</div>
        <h1 className="text-2xl font-bold text-slate-900">
          {isBooked ? "Appointment requested" : "Walk-in registered"}
        </h1>
        <p className="text-slate-500 text-sm mt-1">
          {isBooked
            ? "Your appointment request has been received."
            : "You're registered. Check in when you're ready."}
        </p>
      </div>

      {/* QR code — the patient's access token */}
      <div className="bg-slate-50 rounded-2xl p-5 mb-4 flex flex-col items-center">
        <p className="text-xs font-semibold text-slate-400 uppercase tracking-widest mb-3">
          Your check-in QR code
        </p>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img
          src={qrDataUri}
          alt="Check-in QR code"
          className="w-48 h-48 rounded-lg"
          width={192}
          height={192}
        />
        <p className="text-xs text-slate-500 text-center mt-3 leading-relaxed">
          📸 <strong>Screenshot this page</strong> — this QR code is your only
          way to check in on the day of your visit.
        </p>
      </div>

      {/* Appointment / doctor details */}
      <div className="bg-slate-50 rounded-2xl p-5 mb-4 space-y-3">
        <div>
          <p className="text-xs text-slate-400 uppercase tracking-wide">Doctor</p>
          <p className="font-semibold text-slate-800">{data.doctor.name}</p>
          <p className="text-sm text-slate-500">{data.doctor.department}</p>
        </div>

        <div>
          <p className="text-xs text-slate-400 uppercase tracking-wide">Patient</p>
          <p className="font-semibold text-slate-800">{data.patient.name}</p>
          <p className="text-sm text-slate-500">{data.patient.phone}</p>
        </div>

        {isBooked && data.booked_slot_time && (
          <div>
            <p className="text-xs text-slate-400 uppercase tracking-wide">
              Requested time
            </p>
            <p className="font-semibold text-slate-800">
              {formatSlotTime(data.booked_slot_time)}
            </p>
            <p className="text-xs text-amber-600 mt-0.5 leading-snug">
              ⚠️ This is a time request, not a confirmed reservation. The clinic
              will accommodate you as close to this time as possible, but actual
              wait times depend on the queue on the day.
            </p>
          </div>
        )}
      </div>

      {/* Primary action */}
      {isBooked ? (
        /* Booked: link to check-in page for the day-of visit */
        <Link
          href={`/checkin/${data.visit_id}`}
          className="w-full rounded-xl bg-indigo-600 text-white text-base font-semibold py-4 text-center block mb-3 active:opacity-80"
        >
          Check in now (if you&apos;re here today)
        </Link>
      ) : (
        /* Walk-in: patient is here right now — "Check in now" is the main CTA */
        <Link
          href={`/checkin/${data.visit_id}`}
          className="w-full rounded-xl bg-indigo-600 text-white text-base font-semibold py-4 text-center block mb-3 active:opacity-80"
        >
          Check in now →
        </Link>
      )}

      {/* Secondary: start over */}
      <button
        onClick={onStartOver}
        className="w-full rounded-xl border border-slate-200 text-slate-600 text-base font-medium py-3 text-center mb-6 active:opacity-80"
      >
        Register another patient
      </button>

      {/* Home link */}
      <div className="text-center">
        <Link href="/" className="text-sm text-slate-400 hover:text-slate-600 underline">
          Back to home
        </Link>
      </div>
    </div>
  );
}
