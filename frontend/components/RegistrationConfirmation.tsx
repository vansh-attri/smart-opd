"use client";

/**
 * RegistrationConfirmation — shared confirmation screen.
 * Used by both booking and walk-in flows.
 */

import Link from "next/link";
import { RegistrationResponse } from "@/lib/api";

interface Props {
  data: RegistrationResponse;
  onStartOver: () => void;
}

function formatSlotTime(iso: string): string {
  return new Date(iso).toLocaleString("en-IN", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });
}

export default function RegistrationConfirmation({ data, onStartOver }: Props) {
  const isBooked = data.source === "booked";
  const accentColor = isBooked ? "indigo" : "emerald";
  const qrDataUri = `data:image/png;base64,${data.qr_code_base64}`;

  return (
    <div className={`min-h-screen bg-gradient-to-br ${isBooked ? "from-blue-50 via-white to-indigo-50" : "from-emerald-50 via-white to-teal-50"}`}>
      {/* Header */}
      <header className="bg-white border-b border-slate-100 shadow-sm">
        <div className="max-w-2xl mx-auto px-6 py-4 flex items-center gap-3">
          <div className={`w-7 h-7 rounded-lg ${isBooked ? "bg-indigo-600" : "bg-emerald-600"} flex items-center justify-center`}>
            <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
            </svg>
          </div>
          <span className="font-semibold text-slate-900 text-sm">
            {isBooked ? "Appointment requested" : "Walk-in registered"}
          </span>
        </div>
      </header>

      <main className="max-w-2xl mx-auto px-6 py-8 space-y-4">
        {/* Success banner */}
        <div className={`rounded-2xl ${isBooked ? "bg-indigo-600" : "bg-emerald-600"} text-white px-6 py-5`}>
          <div className="flex items-center gap-3 mb-2">
            <div className="w-8 h-8 rounded-full bg-white/20 flex items-center justify-center shrink-0">
              <svg className="w-5 h-5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
              </svg>
            </div>
            <h2 className="text-lg font-bold">
              {isBooked ? "Appointment request received" : "You're in the system"}
            </h2>
          </div>
          <p className={`text-sm ${isBooked ? "text-indigo-200" : "text-emerald-200"} leading-relaxed`}>
            {isBooked
              ? "Save your QR code below. Bring it on the day of your visit to check in."
              : "Your QR code is ready. Scan it at reception to join today's queue."}
          </p>
        </div>

        {/* QR code card */}
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-6">
          <div className="flex items-center justify-between mb-4">
            <h3 className="font-semibold text-slate-900">Your check-in QR code</h3>
            <span className="text-xs bg-amber-100 text-amber-700 font-medium px-2.5 py-1 rounded-full">
              Save this
            </span>
          </div>

          <div className="flex flex-col items-center">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={qrDataUri}
              alt="Check-in QR code"
              className="w-52 h-52 rounded-xl border border-slate-100"
              width={208}
              height={208}
            />
            <div className="mt-4 bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 w-full text-center">
              <p className="text-sm font-semibold text-amber-800 mb-0.5">
                Screenshot this page
              </p>
              <p className="text-xs text-amber-700 leading-relaxed">
                This QR code is your only way to check in. You won&apos;t receive it again.
              </p>
            </div>
          </div>
        </div>

        {/* Details card */}
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm divide-y divide-slate-100">
          {/* Doctor */}
          <div className="px-5 py-4 flex items-center gap-4">
            <div className={`w-9 h-9 rounded-full ${isBooked ? "bg-indigo-100" : "bg-emerald-100"} flex items-center justify-center shrink-0`}>
              <svg className={`w-5 h-5 ${isBooked ? "text-indigo-600" : "text-emerald-600"}`} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
              </svg>
            </div>
            <div>
              <p className="text-xs text-slate-400 uppercase tracking-wide font-medium">Doctor</p>
              <p className="font-semibold text-slate-900">{data.doctor.name}</p>
              <p className="text-sm text-slate-500">{data.doctor.department}</p>
            </div>
          </div>

          {/* Patient */}
          <div className="px-5 py-4 flex items-center gap-4">
            <div className="w-9 h-9 rounded-full bg-slate-100 flex items-center justify-center shrink-0">
              <svg className="w-5 h-5 text-slate-500" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M5.121 17.804A13.937 13.937 0 0112 16c2.5 0 4.847.655 6.879 1.804M15 10a3 3 0 11-6 0 3 3 0 016 0z" />
              </svg>
            </div>
            <div>
              <p className="text-xs text-slate-400 uppercase tracking-wide font-medium">Patient</p>
              <p className="font-semibold text-slate-900">{data.patient.name}</p>
              <p className="text-sm text-slate-500">{data.patient.phone}</p>
            </div>
          </div>

          {/* Slot time (booked only) */}
          {isBooked && data.booked_slot_time && (
            <div className="px-5 py-4">
              <div className="flex items-start gap-4">
                <div className="w-9 h-9 rounded-full bg-indigo-100 flex items-center justify-center shrink-0 mt-0.5">
                  <svg className="w-5 h-5 text-indigo-600" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                </div>
                <div>
                  <p className="text-xs text-slate-400 uppercase tracking-wide font-medium">Requested time</p>
                  <p className="font-semibold text-slate-900">{formatSlotTime(data.booked_slot_time)}</p>
                  <p className="text-xs text-amber-600 mt-1 leading-snug">
                    Time request only — actual wait depends on queue on the day.
                  </p>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Actions */}
        <div className="space-y-3 pt-1">
          <Link
            href={`/checkin/${data.visit_id}`}
            className={`w-full rounded-xl ${isBooked ? "bg-indigo-600 hover:bg-indigo-700" : "bg-emerald-600 hover:bg-emerald-700"} text-white text-base font-semibold py-4 text-center block transition-colors`}
          >
            {isBooked ? "Check in now (if you're here today)" : "Check in now →"}
          </Link>

          <button
            onClick={onStartOver}
            className="w-full rounded-xl border border-slate-200 bg-white text-slate-600 hover:text-slate-900 hover:border-slate-300 text-base font-medium py-3.5 text-center transition-colors"
          >
            Register another patient
          </button>
        </div>

        <div className="text-center pb-2">
          <Link href="/" className="text-sm text-slate-400 hover:text-slate-600 underline">
            Back to home
          </Link>
        </div>
      </main>
    </div>
  );
}
