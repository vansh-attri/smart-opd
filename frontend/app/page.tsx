/**
 * Landing page — patient-facing entry point.
 * No staff-facing content anywhere on this page.
 */

import Link from "next/link";

export default function Home() {
  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50 via-white to-indigo-50">
      {/* Header */}
      <header className="bg-white border-b border-slate-100 shadow-sm">
        <div className="max-w-2xl mx-auto px-6 py-4 flex items-center gap-3">
          <div className="w-8 h-8 rounded-lg bg-indigo-600 flex items-center justify-center shrink-0">
            <svg className="w-5 h-5 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-2 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4" />
            </svg>
          </div>
          <div>
            <h1 className="text-base font-bold text-slate-900 leading-none">Smart OPD</h1>
            <p className="text-xs text-slate-400 mt-0.5">Patient Registration</p>
          </div>
        </div>
      </header>

      {/* Hero */}
      <main className="max-w-2xl mx-auto px-6 py-12">
        <div className="text-center mb-10">
          <h2 className="text-3xl font-bold text-slate-900 mb-3">
            Welcome to the clinic
          </h2>
          <p className="text-slate-500 text-base max-w-md mx-auto leading-relaxed">
            Register for your visit to get a QR code. Use it to check in at the
            reception desk or on arrival.
          </p>
        </div>

        {/* Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 mb-8">
          {/* Book appointment */}
          <Link
            href="/book"
            className="group bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-indigo-300 p-6 flex flex-col gap-4 transition-all duration-200"
          >
            <div className="w-12 h-12 rounded-xl bg-indigo-100 flex items-center justify-center group-hover:bg-indigo-600 transition-colors">
              <svg className="w-6 h-6 text-indigo-600 group-hover:text-white transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z" />
              </svg>
            </div>
            <div>
              <p className="text-lg font-semibold text-slate-900 mb-1">
                Book an appointment
              </p>
              <p className="text-sm text-slate-500 leading-relaxed">
                Request a time for a future visit. Pick your department and doctor.
              </p>
            </div>
            <div className="flex items-center text-indigo-600 text-sm font-medium mt-auto">
              Get started
              <svg className="w-4 h-4 ml-1 group-hover:translate-x-1 transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
              </svg>
            </div>
          </Link>

          {/* Walk-in */}
          <Link
            href="/walkin"
            className="group bg-white rounded-2xl border border-slate-200 shadow-sm hover:shadow-md hover:border-emerald-300 p-6 flex flex-col gap-4 transition-all duration-200"
          >
            <div className="w-12 h-12 rounded-xl bg-emerald-100 flex items-center justify-center group-hover:bg-emerald-600 transition-colors">
              <svg className="w-6 h-6 text-emerald-600 group-hover:text-white transition-colors" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z" />
              </svg>
            </div>
            <div>
              <p className="text-lg font-semibold text-slate-900 mb-1">
                Walk-in today
              </p>
              <p className="text-sm text-slate-500 leading-relaxed">
                You&apos;re at the clinic right now. Register and join today&apos;s queue.
              </p>
            </div>
            <div className="flex items-center text-emerald-600 text-sm font-medium mt-auto">
              Register now
              <svg className="w-4 h-4 ml-1 group-hover:translate-x-1 transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
              </svg>
            </div>
          </Link>
        </div>

        {/* Already registered hint */}
        <div className="bg-white border border-slate-200 rounded-2xl px-6 py-4 text-center shadow-sm">
          <p className="text-sm text-slate-500">
            Already registered?{" "}
            <span className="font-medium text-slate-700">
              Scan the QR code from your confirmation to check in.
            </span>
          </p>
        </div>
      </main>

      {/* Footer — staff login link, intentionally low-profile */}
      <footer className="max-w-2xl mx-auto px-6 pb-6 text-center">
        <Link
          href="/login"
          className="text-xs text-slate-300 hover:text-slate-500 transition-colors"
        >
          Staff login →
        </Link>
      </footer>
    </div>
  );
}
