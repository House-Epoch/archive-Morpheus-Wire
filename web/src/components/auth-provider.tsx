"use client";
import { useEffect, useState } from "react";
import { supabase } from "@/lib/supabase";
import { useAppStore } from "@/lib/store";
import { API_BASE_URL } from "@/lib/utils";

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [whitelistDenied, setWhitelistDenied] = useState(false);

  useEffect(() => {
    // Check existing session (Supabase persists tokens in localStorage)
    supabase.auth.getSession().then(({ data: { session } }) => {
      useAppStore.getState().setSession(session);
      useAppStore.getState().setSessionChecked(true);

      // Check whitelist for existing sessions
      if (session?.user?.email) {
        checkWhitelistStatus(session.user.email);
      }
    });

    // Listen for auth changes (token refresh, sign-in, sign-out)
    const {
      data: { subscription },
    } = supabase.auth.onAuthStateChange((_event, session) => {
      useAppStore.getState().setSession(session);

      if (session?.user?.email) {
        checkWhitelistStatus(session.user.email);
      } else {
        setWhitelistDenied(false);
      }
    });

    return () => subscription.unsubscribe();
  }, []);

  const checkWhitelistStatus = async (email: string) => {
    try {
      const res = await fetch(`${API_BASE_URL}/api/auth/check-whitelist`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (res.ok) {
        const data = await res.json();
        if (data.approved === false) {
          setWhitelistDenied(true);
          // Sign out the unapproved user
          await supabase.auth.signOut();
          useAppStore.getState().signOut();
        }
      }
    } catch {
      // If check fails (network issue, table missing), don't block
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
