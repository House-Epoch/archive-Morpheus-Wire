import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import { supabase } from "./supabase";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

// ---------------------------------------------------------------------------
// Session token cache — avoids calling supabase.auth.getSession() per request.
// The Supabase client fires onAuthStateChange whenever the token refreshes,
// so we listen once and keep a hot reference. Cuts ~100-300ms per API call
// on deployed environments.
// ---------------------------------------------------------------------------
let _cachedToken: string | null = null;

if (typeof window !== "undefined") {
  // Seed from current session on module load (async, non-blocking)
  supabase.auth.getSession().then(({ data: { session } }) => {
    _cachedToken = session?.access_token ?? null;
  });
  // Keep token hot on refresh / sign-in / sign-out
  supabase.auth.onAuthStateChange((_event, session) => {
    _cachedToken = session?.access_token ?? null;
  });
}

/** Get a valid auth token — uses cache, only falls back to getSession if empty. */
export async function getToken(): Promise<string | null> {
  if (_cachedToken) return _cachedToken;
  const { data: { session } } = await supabase.auth.getSession();
  _cachedToken = session?.access_token ?? null;
  return _cachedToken;
}

// ---------------------------------------------------------------------------
// Handle 401 — clear Supabase session so login page won't bounce back
// ---------------------------------------------------------------------------
let _handlingUnauthorized = false;

async function handleUnauthorized(): Promise<void> {
  _cachedToken = null;
  // Prevent multiple 401s from racing (e.g. parallel API calls)
  if (_handlingUnauthorized) return;
  _handlingUnauthorized = true;
  try {
    // Sign out of Supabase — clears localStorage session tokens.
    // This is critical: without it the login page sees a stale session
    // and immediately redirects back to /, creating an infinite loop.
    await supabase.auth.signOut();
  } catch {
    // If signOut fails, still redirect — the store listener will clear state
  }
  if (typeof window !== "undefined") {
    window.location.href = "/login";
  }
}

// ---------------------------------------------------------------------------
// Parse error responses from FastAPI
// ---------------------------------------------------------------------------
function parseErrorBody(errorData: Record<string, unknown>): string {
  if (errorData.detail) {
    if (Array.isArray(errorData.detail)) {
      return errorData.detail
        .map((d: { msg?: string; loc?: string[] }) => d.msg || JSON.stringify(d))
        .join(", ");
    }
    if (typeof errorData.detail === "string") return errorData.detail;
    return JSON.stringify(errorData.detail);
  }
  if (typeof errorData.error === "string") return errorData.error;
  return "";
}

export async function fetchAPI<T>(
  endpoint: string,
  options?: RequestInit
): Promise<T> {
  const token = await getToken();

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options?.headers,
    },
  });

  // Handle 401 — sign out fully so login page doesn't bounce back
  if (response.status === 401) {
    await handleUnauthorized();
    throw new Error("Unauthorized - please sign in");
  }

  if (!response.ok) {
    let errorMessage = `API Error: ${response.status} ${response.statusText}`;
    try {
      const errorData = await response.json();
      const parsed = parseErrorBody(errorData);
      if (parsed) errorMessage = parsed;
    } catch {
      // If we can't parse JSON, use the default message
    }
    throw new Error(errorMessage);
  }

  return response.json();
}

/**
 * Fetch with FormData (for file uploads). Injects auth but doesn't set Content-Type.
 */
export async function fetchAPIFormData<T>(
  endpoint: string,
  formData: FormData,
  method: string = "POST",
): Promise<T> {
  const token = await getToken();

  const response = await fetch(`${API_BASE_URL}${endpoint}`, {
    method,
    body: formData,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
  });

  // Handle 401 — sign out fully so login page doesn't bounce back
  if (response.status === 401) {
    await handleUnauthorized();
    throw new Error("Unauthorized - please sign in");
  }

  if (!response.ok) {
    let errorMessage = `API Error: ${response.status} ${response.statusText}`;
    try {
      const errorData = await response.json();
      const parsed = parseErrorBody(errorData);
      if (parsed) errorMessage = parsed;
    } catch {}
    throw new Error(errorMessage);
  }

  return response.json();
}

/**
 * Convert a Supabase signed storage URL to a resized thumbnail URL.
 *
 * Supabase supports image transforms via the `render/image/sign` endpoint.
 * Input:  .../storage/v1/object/sign/{bucket}/{path}?token=xxx
 * Output: .../storage/v1/render/image/sign/{bucket}/{path}?token=xxx&width=W&height=H&resize=cover
 *
 * Falls back to the original URL if it's not a Supabase signed URL.
 */
/** Trigger a browser download. Fetches as blob so the filename works cross-origin. */
export async function triggerDownload(url: string, filename?: string) {
  try {
    const resp = await fetch(url);
    const blob = await resp.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    if (filename) a.download = filename;
    a.click();
    URL.revokeObjectURL(blobUrl);
  } catch {
    // Fallback: direct link (filename hint may be ignored cross-origin)
    const a = document.createElement("a");
    a.href = url;
    if (filename) a.download = filename;
    a.click();
  }
}

export function getThumbnailUrl(
  url: string,
  width: number,
  height: number,
): string {
  if (!url) return url;
  // Only transform Supabase signed object URLs
  if (!url.includes("/storage/v1/object/sign/")) return url;
  const transformed = url.replace(
    "/storage/v1/object/sign/",
    "/storage/v1/render/image/sign/",
  );
  const sep = transformed.includes("?") ? "&" : "?";
  return `${transformed}${sep}width=${width}&height=${height}&resize=cover&quality=60`;
}
