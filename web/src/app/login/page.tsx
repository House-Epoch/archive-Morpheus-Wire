"use client";
import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabase";
import { useAppStore } from "@/lib/store";
import { API_BASE_URL } from "@/lib/utils";

async function checkWhitelist(email: string): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/auth/check-whitelist`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email: email.trim().toLowerCase() }),
    });
    if (!res.ok) return false;
    const data = await res.json();
    return data.approved === true;
  } catch {
    // If whitelist check fails (e.g. table not yet created), allow through
    return true;
  }
}

export default function LoginPage() {
  const router = useRouter();
  const { isAuthenticated, sessionChecked } = useAppStore();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isSignUp, setIsSignUp] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [message, setMessage] = useState("");
  const [denied, setDenied] = useState(false);

  // If already authenticated, redirect home
  useEffect(() => {
    if (sessionChecked && isAuthenticated) {
      router.push("/");
    }
  }, [sessionChecked, isAuthenticated, router]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setMessage("");
    setDenied(false);
    setLoading(true);

    try {
      // Check whitelist before both signup and signin
      const isApproved = await checkWhitelist(email);
      if (!isApproved) {
        setDenied(true);
        setLoading(false);
        return;
      }

      if (isSignUp) {
        const { error } = await supabase.auth.signUp({ email, password });
        if (error) throw error;
        setMessage("Check your email for a confirmation link.");
      } else {
        const { error } = await supabase.auth.signInWithPassword({
          email,
          password,
        });
        if (error) throw error;
        router.push("/");
      }
    } catch (err: any) {
      setError(err.message || "An error occurred");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-background">
      <div className="w-full max-w-sm p-8 bg-card rounded-lg border border-border shadow-lg">
        <div className="text-center mb-8">
          <div className="w-10 h-10 bg-primary rounded-lg flex items-center justify-center mx-auto mb-3">
            <span className="text-primary-foreground font-bold text-lg">
              G
            </span>
          </div>
          <h1 className="text-xl font-semibold text-foreground">
            Project Greenlight
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            {isSignUp ? "Create an account" : "Sign in to continue"}
          </p>
        </div>

        {denied ? (
          <div className="text-center space-y-4">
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
                setDenied(false);
                setEmail("");
                setPassword("");
              }}
              className="text-sm text-primary hover:underline"
            >
              Try a different email
            </button>
          </div>
        ) : (
          <>
            <form onSubmit={handleSubmit} className="space-y-4">
              <div>
                <label className="block text-sm font-medium text-foreground mb-1">
                  Email
                </label>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  className="w-full px-3 py-2 bg-background border border-border rounded-md text-foreground text-sm focus:outline-none focus:ring-2 focus:ring-primary"
                  placeholder="you@example.com"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-foreground mb-1">
                  Password
                </label>
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  minLength={6}
                  className="w-full px-3 py-2 bg-background border border-border rounded-md text-foreground text-sm focus:outline-none focus:ring-2 focus:ring-primary"
                  placeholder="At least 6 characters"
                />
              </div>

              {error && (
                <div className="text-sm text-red-400 bg-red-400/10 px-3 py-2 rounded-md">
                  {error}
                </div>
              )}
              {message && (
                <div className="text-sm text-green-400 bg-green-400/10 px-3 py-2 rounded-md">
                  {message}
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                className="w-full py-2 bg-primary text-primary-foreground rounded-md text-sm font-medium hover:bg-primary/90 disabled:opacity-50 disabled:cursor-not-allowed"
              >
                {loading ? "Loading..." : isSignUp ? "Sign Up" : "Sign In"}
              </button>
            </form>

            <p className="text-center text-sm text-muted-foreground mt-6">
              {isSignUp
                ? "Already have an account?"
                : "Don't have an account?"}{" "}
              <button
                onClick={() => {
                  setIsSignUp(!isSignUp);
                  setError("");
                  setMessage("");
                }}
                className="text-primary hover:underline"
              >
                {isSignUp ? "Sign In" : "Sign Up"}
              </button>
            </p>
          </>
        )}
      </div>
    </div>
  );
}
