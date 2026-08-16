"use client";

/**
 * /admin — placeholder page.
 * Full admin panel is Step 8. This page exists so admin-role login
 * redirects somewhere sensible rather than 404.
 *
 * Step 7 changes:
 *   - Replaced ad-hoc inline auth guard with <StaffGuard requiredRole="admin">.
 *   - Replaced inline header with <StaffNav />.
 *   - Placeholder content unchanged.
 */

import StaffGuard from "@/components/StaffGuard";
import StaffNav from "@/components/StaffNav";
import { MeResponse } from "@/lib/api";

function AdminPageInner({ user }: { user: MeResponse }) {
  return (
    <div className="min-h-screen bg-slate-50">
      <StaffNav user={user} />

      <main className="max-w-4xl mx-auto px-6 py-16 text-center">
        <p className="text-lg font-semibold text-slate-700 mb-2">
          Admin panel coming in Step 8
        </p>
        <p className="text-slate-400 text-sm">
          You are logged in as <strong>{user.username}</strong> (admin).
        </p>
      </main>
    </div>
  );
}

export default function AdminPage() {
  return (
    <StaffGuard requiredRole="admin">
      {(user) => <AdminPageInner user={user} />}
    </StaffGuard>
  );
}
