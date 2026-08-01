/**
 * Root page — not patient-facing.
 * Patients always arrive via /checkin/{visitId} from a QR scan.
 * This page just makes the root URL non-confusing during development.
 */
export default function Home() {
  return (
    <div className="min-h-screen flex flex-col items-center justify-center bg-slate-50 px-6 text-center">
      <h1 className="text-2xl font-semibold text-slate-800 mb-3">
        Smart OPD
      </h1>
      <p className="text-slate-500 text-base max-w-sm">
        Scan your QR code to check in. Direct URL format:
      </p>
      <code className="mt-3 px-4 py-2 bg-slate-100 rounded-lg text-sm text-slate-700 font-mono">
        /checkin/&#123;visit_id&#125;
      </code>
    </div>
  );
}
