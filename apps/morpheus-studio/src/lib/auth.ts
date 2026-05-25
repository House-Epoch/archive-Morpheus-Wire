import { createClient, type AuthChangeEvent, type SupabaseClient } from '@supabase/supabase-js';
import type { AuthBootstrapPayload, AuthEmailLookup, AuthRuntimeConfig, ConsentStatus } from '../types/auth';

let cachedConfigKey = '';
let cachedClient: SupabaseClient | null = null;

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  const payload = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(payload?.detail || payload?.error || `Request failed with status ${response.status}`);
  }
  return payload as T;
}

export async function fetchAuthConfig(): Promise<AuthRuntimeConfig> {
  return fetchJson<AuthRuntimeConfig>('/auth/config');
}

export async function lookupWhitelistAccess(email: string): Promise<AuthEmailLookup> {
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

export interface BetaAccessRequestPayload {
  email: string;
  name?: string | null;
  company?: string | null;
  interest?: string | null;
  source_role?: string | null;
}

/**
 * Public-form ingress: capture a non-whitelisted user's email so an
 * operator can review + invite. Hits the gateway endpoint that lands
 * in `beta_signups`. Errors are surfaced to the caller — the form
 * UI swallows failures with a toast since a duplicate or transient
 * fail shouldn't block the user.
 */
export async function requestBetaAccess(payload: BetaAccessRequestPayload): Promise<void> {
  await fetchJson<{ ok: boolean }>('/api/access/request-beta', {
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
