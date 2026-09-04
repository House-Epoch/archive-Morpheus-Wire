import { createClient, type AuthChangeEvent, type SupabaseClient } from '@supabase/supabase-js';
import type {
  AuthBootstrapPayload,
  AuthEmailLookup,
  AuthRuntimeConfig,
  ConsentStatus,
  PrivacyPreferences,
} from '../types/auth';

let cachedConfigKey = '';
let cachedClient: SupabaseClient | null = null;

// Auth-gate requests block the full-screen loader (App.tsx flips
// loadingConfig / loadingBootstrap around them). A bare fetch() has no
// timeout, so a stalled connection — a Railway cold start, a dropped
// socket — left the loader spinning forever with no way out. Cap each
// attempt with an AbortController and retry once on a transient failure
// (network error or timeout, NOT an HTTP error, which is a real answer).
// After the retry the promise rejects, which flows to the caller's catch
// and clears the gate, so a hang becomes recoverable instead of terminal.
const AUTH_FETCH_TIMEOUT_MS = 12000;
const AUTH_FETCH_RETRIES = 1;

async function fetchWithTimeout(path: string, init: RequestInit | undefined, timeoutMs: number): Promise<Response> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetch(path, { ...init, signal: controller.signal });
  } finally {
    clearTimeout(timer);
  }
}

/**
 * An HTTP-level failure from an auth-gate request. Carries the status and
 * the gateway's correlation id (from the problem body or the
 * `x-correlation-id` header) so the shell can show a support code instead
 * of a bare message (2026-09-04 Production Audit, S-6 / O-4).
 */
export class AuthRequestError extends Error {
  readonly status: number;
  readonly correlationId: string | null;

  constructor(message: string, status: number, correlationId: string | null) {
    super(message);
    this.name = 'AuthRequestError';
    this.status = status;
    this.correlationId = correlationId;
  }
}

function correlationIdFrom(response: Response, payload: unknown): string | null {
  const body = payload && typeof payload === 'object' ? (payload as Record<string, unknown>) : null;
  const fromBody = body?.correlation_id ?? body?.correlationId;
  if (typeof fromBody === 'string' && fromBody) return fromBody;
  const fromHeader = response.headers.get('x-correlation-id');
  return fromHeader && fromHeader.trim() ? fromHeader.trim() : null;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  let lastError: unknown = null;
  for (let attempt = 0; attempt <= AUTH_FETCH_RETRIES; attempt += 1) {
    try {
      const response = await fetchWithTimeout(path, init, AUTH_FETCH_TIMEOUT_MS);
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        // An HTTP error is a definitive answer, not a transient stall —
        // surface it immediately rather than burning the retry on it.
        throw new AuthRequestError(
          payload?.detail || payload?.error || `Request failed with status ${response.status}`,
          response.status,
          correlationIdFrom(response, payload),
        );
      }
      return payload as T;
    } catch (error) {
      lastError = error;
      const isAbort = error instanceof DOMException && error.name === 'AbortError';
      const isNetwork = error instanceof TypeError; // fetch() network failure
      if ((isAbort || isNetwork) && attempt < AUTH_FETCH_RETRIES) {
        continue;
      }
      throw error instanceof Error ? error : new Error(String(error));
    }
  }
  throw lastError instanceof Error ? lastError : new Error('Request failed');
}

export async function fetchAuthConfig(): Promise<AuthRuntimeConfig> {
  return fetchJson<AuthRuntimeConfig>('/auth/config');
}

/**
 * Ask whether this email already has an account, so the form can open on
 * "sign in" or "create account". Signup is open — this never decides
 * whether someone is allowed in.
 */
export async function lookupAccountStatus(email: string): Promise<AuthEmailLookup> {
  const params = new URLSearchParams({ email });
  return fetchJson<AuthEmailLookup>(`/auth/lookup?${params.toString()}`);
}

export interface TrialInviteRedeemPayload {
  email: string;
  token: string;
}

export interface TrialInviteRedeemResult {
  ok: boolean;
  email: string;
  role: 'trial';
  grantExpiresAt: string | null;
  hasAccount: boolean;
}

export async function redeemTrialInvite(payload: TrialInviteRedeemPayload): Promise<TrialInviteRedeemResult> {
  return fetchJson<TrialInviteRedeemResult>('/auth/trial-invite/redeem', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export interface ContactRequestPayload {
  email: string;
  name?: string | null;
  company?: string | null;
  message: string;
  viewer_role?: string | null;
}

export async function submitContactRequest(payload: ContactRequestPayload): Promise<void> {
  await fetchJson<{ ok: boolean }>('/api/access/contact', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

export async function fetchAuthBootstrap(accessToken: string): Promise<AuthBootstrapPayload> {
  return fetchJson<AuthBootstrapPayload>('/auth/bootstrap', {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
  });
}

export interface LegalDocument {
  doc: string;
  version: string;
  markdown: string;
}

export async function fetchLegalDoc(doc: string): Promise<LegalDocument> {
  return fetchJson<LegalDocument>(`/api/legal/${encodeURIComponent(doc)}`);
}

export interface ConsentRecordResult {
  ok: boolean;
  recorded: string[];
  consent: ConsentStatus;
}

/**
 * Record that the signed-in user accepts the current legal-document versions.
 * Requires the Supabase access token so the gateway can attribute consent.
 */
export async function recordConsent(accessToken: string): Promise<ConsentRecordResult> {
  return fetchJson<ConsentRecordResult>('/api/account/consent', {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${accessToken}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({ accept_all: true }),
  });
}

export async function recordImprovementPreference(
  accessToken: string,
  enabled: boolean,
  source: 'beta_onboarding' | 'profile',
): Promise<PrivacyPreferences> {
  const result = await fetchJson<{ ok: boolean; privacyPreferences: PrivacyPreferences }>(
    '/api/account/privacy-preferences',
    {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
        'Idempotency-Key': crypto.randomUUID(),
      },
      body: JSON.stringify({
        submit_data_for_improvement: enabled,
        policy_version: 'improvement-v1',
        source,
      }),
    },
  );
  return result.privacyPreferences;
}

export function createBrowserSupabaseClient(config: AuthRuntimeConfig): SupabaseClient {
  const cacheKey = `${config.supabaseUrl}::${config.supabaseAnonKey}`;
  if (cachedClient && cachedConfigKey === cacheKey) {
    return cachedClient;
  }

  cachedConfigKey = cacheKey;
  cachedClient = createClient(config.supabaseUrl, config.supabaseAnonKey, {
    auth: {
      autoRefreshToken: true,
      detectSessionInUrl: true,
      persistSession: true,
    },
  });
  return cachedClient;
}

export function isPasswordRecoveryEvent(event: AuthChangeEvent) {
  return event === 'PASSWORD_RECOVERY';
}

export interface AuthTelemetryPayload {
  event: string;
  email?: string | null;
  errorMessage?: string | null;
  errorCode?: string | null;
  status?: number | null;
  path?: string | null;
  context?: Record<string, unknown> | null;
}

export function reportAuthTelemetry(payload: AuthTelemetryPayload): void {
  // Fire-and-forget: surface auth failures to the server for Railway logs.
  try {
    const body = JSON.stringify({
      ...payload,
      path: payload.path ?? (typeof window !== 'undefined' ? window.location.pathname : null),
    });
    void fetch('/auth/telemetry', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body,
      keepalive: true,
    }).catch(() => {
      /* swallow: telemetry must never break the UX */
    });
  } catch {
    /* noop */
  }
}
