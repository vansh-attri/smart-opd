/**
 * Landing page — patient-facing entry point.
 *
 * Two paths:
 *   → Book an appointment  (/book)
 *   → Walk-in visit today  (/walkin)
 *
 * No staff-facing content, links, or references on this page.
 * Mobile-first: most patients arrive here on a phone.
 */

import Link from "next/link";

export default function Home() {
  return (
    <div className="min-h-screen bg-white flex flex-col px-5 pt-12 pb-10 max-w-sm mx-auto">
      {/* Header */}
      <div className="text-center mb-10">
        <div className="text-4xl mb-4" aria-hidden="true">🏥</div>
        <h1 className="text-3xl font-bold text-slate-900 mb-2">Smart OPD</h1>
        <p className="text-slate-500 text-base leading-relaxed">
          Register for your visit and get a QR code to check in at the clinic.
        </p>
      </div>

      {/* Primary paths */}
      <div className="space-y-4 mb-8">
        {/* Book appointment */}
        <Link
          href="/book"
          className="flex items-center gap-4 w-full rounded-2xl bg-indigo-600 text-white px-6 py-5 active:opacity-80 transition-opacity"
        >
          <span className="text-3xl shrink-0" aria-hidden="true">📅</span>
          <div className="text-left">
            <p className="text-base font-semibold leading-tight">
              Book an appointment
            </p>
            <p className="text-indigo-200 text-sm mt-0.5 leading-snug">
              Request a time slot for a future visit
            </p>
          </div>
          <span className="ml-auto text-indigo-300 text-xl" aria-hidden="true">›</span>
        </Link>

        {/* Walk-in */}
        <Link
          href="/walkin"
          className="flex items-center gap-4 w-full rounded-2xl bg-slate-900 text-white px-6 py-5 active:opacity-80 transition-opacity"
        >
          <span className="text-3xl shrink-0" aria-hidden="true">🚶</span>
          <div className="text-left">
            <p className="text-base font-semibold leading-tight">
              I&apos;m here today (walk-in)
            </p>
            <p className="text-slate-400 text-sm mt-0.5 leading-snug">
              Register and get in the queue right now
            </p>
          </div>
          <span className="ml-auto text-slate-500 text-xl" aria-hidden="true">›</span>
        </Link>
      </div>

      {/* Already have a QR */}
      <div className="bg-slate-50 rounded-2xl px-5 py-4 text-center">
        <p className="text-sm text-slate-500 leading-relaxed">
          Already registered?{" "}
          <span className="font-medium text-slate-700">
            Scan the QR code from your confirmation screen
          </span>{" "}
          to check in.
        </p>
      </div>
    </div>
  );
}
