"use client";
import { useEffect } from "react";
import { supabase } from "@/lib/supabase";
import { useAppStore } from "@/lib/store";

/**
 * AuthProvider — manages Supabase session state only.
 *
 * Whitelist enforcement happens in two places:
 *   1. Login page (UX gate): checks whitelist BEFORE sign-in/sign-up
 *   2. Backend get_current_user() (security gate): checks on every API call
 *
 * This provider does NOT check the whitelist — doing so caused infinite
 * sign-in loops because Supabase fires SIGNED_IN on session restore
 * from localStorage on every page load.
 */
export function AuthProvider({ children }: { children: React.ReactNode }) {
  useEffect(() => {
    // On mount: restore existing session from localStorage
    supabase.auth.getSession().then(({ data: { session } }) => {
      useAppStore.getState().setSession(session);
      useAppStore.getState().setSessionChecked(true);
    });

    // Listen for auth changes (sign-in, sign-out, token refresh)
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      useAppStore.getState().setSession(session);
    });

    return () => subscription.unsubscribe();
  }, []);

  return <>{children}</>;
}
