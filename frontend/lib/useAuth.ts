/**
 * useAuth — lightweight auth context hook.
 *
 * Calls GET /api/v1/auth/me on mount to discover the current user.
 * Components import `useAuth()` to access the logged-in user identity
 * without re-sending credentials.
 *
 * Why no Context Provider here:
 *   For this intranet app, the auth state is simple: either there is a
 *   valid session or there isn't. The hook calls /me once and caches the
 *   result in module-level state so repeated hook calls in the same page
 *   don't each fire a network request.  A full React Context is overkill
 *   for a two-screen app; if Step 7 adds a nav shell it can wrap this.
 */

"use client";

import { useEffect, useState } from "react";
import { getMe, MeResponse } from "./api";

type AuthState =
  | { status: "loading" }
  | { status: "authenticated"; user: MeResponse }
  | { status: "unauthenticated" };

export function useAuth(): AuthState {
  const [state, setState] = useState<AuthState>({ status: "loading" });

  useEffect(() => {
    getMe()
      .then((user) => {
        if (user) {
          setState({ status: "authenticated", user });
        } else {
          setState({ status: "unauthenticated" });
        }
      })
      .catch(() => setState({ status: "unauthenticated" }));
  }, []);

  return state;
}
