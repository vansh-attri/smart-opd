"use client";

/**
 * /login
 *
 * Staff login screen. Desktop-first — this is an intranet-only screen,
 * never accessed from a phone.
 *
 * On successful login:
 *   reception → /reception
 *   doctor    → /doctor/{their own doctor_id}
 *   admin     → /admin (placeholder page, full UI is Step 8)
 *
 * The session cookie is set httpOnly by the backend — this page never
 * sees or stores it. After a successful POST /auth/login, all subsequent
 * fetch calls automatically carry the cookie via credentials: "include".
 */

import { useState, useEffect, FormEvent } from "react";
import { useRouter } from "next/navigation";
import { login, getMe } from "@/lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  // If already logged in, redirect immediately without showing the form
  const [checking, setChecking] = useState(true);

  useEffect(() => {
    getMe().then((user) => {
      if (user) {
        redirectForRole(user.role, user.doctor_id, router);
      } else {
        setChecking(false);
      }
    });
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);

    const result = await login(username.trim(), password);

    if (result.ok) {
      redirectForRole(result.user.role, result.user.doctor_id, router);
    } else {
      setError(result.detail);
      setLoading(false);
    }
  }

  if (checking) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="w-8 h-8 rounded-full border-4 border-slate-200 border-t-indigo-600 animate-spin" />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
      <div className="w-full max-w-sm">
        {/* Header */}
        <div className="text-center mb-8">
          <h1 className="text-2xl font-semibold text-slate-900">Smart OPD</h1>
          <p className="text-sm text-slate-500 mt-1">Staff login</p>
        </div>

        {/* Login card */}
        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm p-8">
          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label
                htmlFor="username"
                className="block text-sm font-medium text-slate-700 mb-1.5"
              >
                Username
              </label>
              <input
                id="username"
                type="text"
                autoComplete="username"
                required
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                disabled={loading}
                className="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 disabled:opacity-50 disabled:bg-slate-50"
                placeholder="Enter username"
              />
            </div>

            <div>
              <label
                htmlFor="password"
                className="block text-sm font-medium text-slate-700 mb-1.5"
              >
                Password
              </label>
              <input
                id="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                disabled={loading}
                className="w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:border-indigo-500 disabled:opacity-50 disabled:bg-slate-50"
                placeholder="Enter password"
              />
            </div>

            {error && (
              <p
                role="alert"
                className="text-sm text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2"
              >
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={loading || !username || !password}
              className="w-full rounded-xl bg-indigo-600 py-3 text-sm font-semibold text-white hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-2 disabled:opacity-50 transition-colors"
            >
              {loading ? (
                <span className="flex items-center justify-center gap-2">
                  <span className="inline-block w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  Signing in…
                </span>
              ) : (
                "Sign in"
              )}
            </button>
          </form>
        </div>

        <p className="text-center text-xs text-slate-400 mt-6">
          Patient? Scan your QR code to check in.
        </p>
      </div>
    </div>
  );
}

function redirectForRole(
  role: string,
  doctorId: string | null,
  router: ReturnType<typeof useRouter>
) {
  if (role === "reception") {
    router.replace("/reception");
  } else if (role === "doctor" && doctorId) {
    router.replace(`/doctor/${doctorId}`);
  } else if (role === "admin") {
    router.replace("/admin");
  } else {
    // Fallback — shouldn't happen with seeded accounts
    router.replace("/reception");
  }
}
