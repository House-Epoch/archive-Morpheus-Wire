"use client";
import { useEffect, useState, useRef } from "react";
import { supabase } from "@/lib/supabase";
import { useAppStore } from "@/lib/store";
import { API_BASE_URL } from "@/lib/utils";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [whitelistDenied, setWhitelistDenied] = useState(false);
  const checkingRef = useRef(false); // prevent concurrent checks

  useEffect(() => {
    // On mount: restore existing session without whitelist re-check.
    // Approved users shouldn't be re-verified on every page load —
    // the backend enforces the whitelist on every API call anyway.
    supabase.auth.getSession().then(({ data: { session } }) => {
      useAppStore.getState().setSession(session);
      useAppStore.getState().setSessionChecked(true);
    });

    // Listen for auth changes
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((event, session) => {
      useAppStore.getState().setSession(session);

      // Only check whitelist on fresh sign-in (not token refresh, not initial load)
      if (event === "SIGNED_IN" && session?.user?.email) {
        checkWhitelistStatus(session.user.email);
      }

      if (event === "SIGNED_OUT") {
        // Don't clear whitelistDenied here — let the denied screen stay
        // until user clicks "Back to login"
      }
    });

    return () => subscription.unsubscribe();
  }, []);

  const checkWhitelistStatus = async (email: string) => {
    // Prevent concurrent/recursive checks
    if (checkingRef.current) return;
    checkingRef.current = true;

    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/check-whitelist`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.approved === false) {
          // Sign out first, then show denied screen
          await supabase.auth.signOut();
          useAppStore.getState().signOut();
          setWhitelistDenied(true);
        }
      }
      // If fetch fails (CORS, network), don't block — backend enforces on API calls
    } catch {
      // Silent fail — backend is the real gatekeeper
    } finally {
      checkingRef.current = false;
    }
  };

  if (whitelistDenied) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-background">
        <div className="w-full max-w-sm p-8 bg-card rounded-lg border border-border shadow-lg text-center space-y-4">
          <div className="w-10 h-10 bg-primary rounded-lg flex items-center justify-center mx-auto">
            <span className="text-primary-foreground font-bold text-lg">G</span>
          </div>
          <h1 className="text-xl font-semibold text-foreground">
            Project Greenlight
          </h1>
          <div className="p-4 bg-amber-500/10 border border-amber-500/20 rounded-lg">
            <p className="text-sm text-amber-300 font-medium mb-1">
              Invitation Only
            </p>
            <p className="text-xs text-muted-foreground leading-relaxed">
              Project Greenlight is currently in development and available by
              invitation only. Stay tuned — coming soon!
            </p>
          </div>
          <button
            onClick={() => {
              setWhitelistDenied(false);
              window.location.href = "/login";
            }}
            className="text-sm text-primary hover:underline"
          >
            Back to login
          </button>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
