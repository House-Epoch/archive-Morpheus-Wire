import { createClient, type AuthChangeEvent, type SupabaseClient } from '@supabase/supabase-js';
import type { AuthBootstrapPayload, AuthEmailLookup, AuthRuntimeConfig } from '../types/auth';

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

export async function fetchAuthBootstrap(accessToken: string): Promise<AuthBootstrapPayload> {
  return fetchJson<AuthBootstrapPayload>('/auth/bootstrap', {
    headers: {
      Authorization: `Bearer ${accessToken}`,
    },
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
