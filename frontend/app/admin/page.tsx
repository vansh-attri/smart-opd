"use client";

/**
 * /admin — placeholder page.
 * Full admin panel is Step 8. This page exists so admin-role login
 * redirects somewhere sensible rather than 404.
 */

import { useAuth } from "@/lib/useAuth";
import { logout } from "@/lib/api";
import { useRouter } from "next/navigation";

export default function AdminPage() {
  const auth = useAuth();
  const router = useRouter();

  async function handleLogout() {
    await logout();
    router.replace("/login");
  }

  if (auth.status === "loading") {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50">
        <div className="w-8 h-8 rounded-full border-4 border-slate-200 border-t-indigo-600 animate-spin" />
      </div>
    );
  }

  if (auth.status === "unauthenticated") {
    if (typeof window !== "undefined") router.replace("/login");
    return null;
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="bg-white border-b border-slate-200 px-6 py-4">
        <div className="max-w-4xl mx-auto flex items-center justify-between">
          <div>
            <h1 className="text-xl font-semibold text-slate-900">Admin Panel</h1>
            <p className="text-xs text-slate-400 mt-0.5">Smart OPD</p>
          </div>
          <div className="flex items-center gap-4">
            <span className="text-sm text-slate-500">
              {auth.user.display_name}
            </span>
            <button
              onClick={handleLogout}
              className="text-sm text-red-600 hover:text-red-700 font-medium"
            >
              Logout
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-6 py-16 text-center">
        <p className="text-lg font-semibold text-slate-700 mb-2">
          Admin panel coming in Step 8
        </p>
        <p className="text-slate-400 text-sm">
          You are logged in as <strong>{auth.user.username}</strong> (admin).
        </p>
      </main>
    </div>
  );
}
