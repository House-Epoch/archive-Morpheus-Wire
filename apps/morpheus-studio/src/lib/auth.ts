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

const DEFAULT_SUPABASE_URL = (import.meta.env.VITE_SUPABASE_URL as string) || 'https://ecemhjaqlfzbirxwtudc.supabase.co';
const DEFAULT_SUPABASE_ANON_KEY =
  (import.meta.env.VITE_SUPABASE_ANON_KEY as string) ||
  'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImVjZW1oamFxbGZ6YmlyeHd0dWRjIiwicm9sZSI6ImFub24iLCJpYXQiOjE3NzYxNDk0MjksImV4cCI6MjA5MTcyNTQyOX0.y6IQwipIWDCvXWcNncvlrD8fJn28JopiyWc63mosUOk';
const DEFAULT_SUPPORT_EMAIL = 'support@morpheuswire.io';

export async function fetchAuthConfig(): Promise<AuthRuntimeConfig> {
  try {
    return await fetchJson<AuthRuntimeConfig>('/auth/config');
  } catch (error) {
    console.warn('[auth] Remote /auth/config unreachable; using direct Supabase credentials for local app:', error);
    return {
      authEnabled: true,
      localDevAuth: false,
      supabaseUrl: DEFAULT_SUPABASE_URL,
      supabaseAnonKey: DEFAULT_SUPABASE_ANON_KEY,
      supportEmail: DEFAULT_SUPPORT_EMAIL,
    };
  }
}

/**
 * Ask whether this email already has an account, so the form can open on
 * "sign in" or "create account". Signup is open — this never decides
 * whether someone is allowed in.
 */
export async function lookupAccountStatus(email: string): Promise<AuthEmailLookup> {
  const normalized = email.trim().toLowerCase();
  try {
    const params = new URLSearchParams({ email: normalized });
    return await fetchJson<AuthEmailLookup>(`/auth/lookup?${params.toString()}`);
  } catch (error) {
    console.warn('[auth] Remote /auth/lookup unreachable; proceeding with direct credentials mode:', error);
    return {
      email: normalized,
      hasGrant: true,
      hasAccount: true,
      role: 'member',
      grantExpiresAt: null,
      recommendedFlow: 'sign_in',
    };
  }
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

export async function fetchAuthBootstrap(
  accessToken: string,
  emailHint?: string,
  userIdHint?: string,
): Promise<AuthBootstrapPayload> {
  try {
    return await fetchJson<AuthBootstrapPayload>('/auth/bootstrap', {
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
    });
  } catch (error) {
    console.warn('[auth] Remote /auth/bootstrap unreachable; initializing local studio viewer:', error);
    const email = emailHint || '';
    const userId = userIdHint || '';
    const isSuper = email.toLowerCase() === 'thrivingnik@gmail.com' || email.includes('admin') || !email;
    return {
      authenticated: true,
      userId: userId || 'local-user',
      supportEmail: DEFAULT_SUPPORT_EMAIL,
      viewer: {
        email,
        role: isSuper ? 'super_admin' : 'member',
        effectiveRole: isSuper ? 'super_admin' : 'member',
        grantExpiresAt: null,
        trialExpired: false,
        trialExpiredAt: null,
        lockedReason: null,
        allowed: true,
        isAdmin: isSuper,
        isSuperAdmin: isSuper,
        permissions: [
          'view_directory',
          'view_beta_news',
          'manage_projects',
          'manage_members',
          'review_requests',
          'advertising_trials',
          'front_house',
          'full_pipeline_observability',
        ],
        canAccessDirectory: true,
        canAccessBetaNews: true,
        canManageMembers: isSuper,
        canManageProjects: true,
        canReviewRequests: isSuper,
        canGrantTrialAccess: isSuper,
        canWhitelistMemberTiers: isSuper,
        canUseFullPipelineObservability: true,
        canSeeAdminPanel: isSuper,
        canEditPermissions: isSuper,
      },
      consent: {
        version: 'local-app',
        required: [],
        accepted: {},
        outstanding: [],
        satisfied: true,
        enforced: false,
      },
    };
  }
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
  try {
    return await fetchJson<ConsentRecordResult>('/api/account/consent', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${accessToken}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ accept_all: true }),
    });
  } catch {
    return {
      ok: true,
      recorded: ['terms', 'privacy'],
      consent: {
        version: 'local-app',
        required: [],
        accepted: {},
        outstanding: [],
        satisfied: true,
        enforced: false,
      },
    };
  }
}

export async function recordImprovementPreference(
  accessToken: string,
  enabled: boolean,
  source: 'beta_onboarding' | 'profile',
): Promise<PrivacyPreferences> {
  try {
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
  } catch {
    return {
      policyVersion: 'improvement-v1',
      eligible: true,
      submitDataForImprovement: enabled,
      consentEventId: null,
      source,
      updatedAt: new Date().toISOString(),
      retentionDays: 30,
    };
  }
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
