"use client";

/**
 * StaffGuard — route protection wrapper for all staff pages.
 *
 * Behaviour:
 *   - loading  → full-screen spinner, no flash of protected content
 *   - unauthenticated → router.replace("/login"), render nothing
 *   - authenticated, role mismatch → redirect to the user's natural home
 *   - authenticated, role matches → render children with the resolved user
 *
 * Usage:
 *   <StaffGuard requiredRole="reception">
 *     {(user) => <ReceptionPageInner user={user} />}
 *   </StaffGuard>
 *
 * The render-prop pattern avoids prop-drilling through an extra wrapper
 * component and keeps type safety: children always receive a non-null
 * MeResponse once the guard has cleared.
 */

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/lib/useAuth";
import { MeResponse } from "@/lib/api";

type StaffRole = "reception" | "doctor" | "admin";

interface StaffGuardProps {
  requiredRole: StaffRole;
  children: (user: MeResponse) => React.ReactNode;
}

/** Mirrors redirectForRole() in login/page.tsx — kept in sync manually. */
function homeFor(user: MeResponse): string {
  if (user.role === "reception") return "/reception";
  if (user.role === "doctor" && user.doctor_id)
    return `/doctor/${user.doctor_id}`;
  if (user.role === "admin") return "/admin";
  return "/login";
}

export default function StaffGuard({ requiredRole, children }: StaffGuardProps) {
  const auth = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (auth.status === "unauthenticated") {
      router.replace("/login");
    }
    if (auth.status === "authenticated" && auth.user.role !== requiredRole) {
      // Wrong role — redirect to the user's own home rather than 403/blank
      router.replace(homeFor(auth.user));
    }
  }, [auth, requiredRole, router]);

  // 1. Still checking session
  if (auth.status === "loading") {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-900">
        <div className="flex flex-col items-center gap-3">
          <div className="w-10 h-10 rounded-full border-4 border-slate-700 border-t-indigo-400 animate-spin" />
          <p className="text-slate-400 text-sm">Verifying session…</p>
        </div>
      </div>
    );
  }

  // 2. Unauthenticated or wrong role — useEffect handles redirect, render nothing
  if (
    auth.status === "unauthenticated" ||
    auth.user.role !== requiredRole
  ) {
    return null;
  }

  // 3. Authenticated and correct role — render children with the resolved user
  return <>{children(auth.user)}</>;
}
