import type { UserProfile } from '../types/auth';

let authHeader: (() => string | null) | null = null;

export function configureProfileApi(getAuthHeader: () => string | null): void {
  authHeader = getAuthHeader;
}

function authHeaders(): Record<string, string> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json', Accept: 'application/json' };
  const token = authHeader?.();
  if (token) headers.Authorization = token.startsWith('Bearer ') ? token : `Bearer ${token}`;
  return headers;
}

export async function fetchProfile(signal?: AbortSignal): Promise<UserProfile | null> {
  const response = await fetch('/api/profile', { headers: authHeaders(), signal });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`Profile API ${response.status}`);
  const payload = (await response.json()) as { profile?: UserProfile };
  return payload.profile ?? null;
}

export interface ProfileUpdate {
  display_name?: string;
  social_handle?: string;
  avatar_url?: string | null;
  newsletter_opt_in?: boolean;
  data_share_opt_in?: boolean;
}

export async function updateProfile(patch: ProfileUpdate): Promise<UserProfile | null> {
  const response = await fetch('/api/profile', {
    method: 'PATCH',
    headers: authHeaders(),
    body: JSON.stringify(patch),
  });
  if (!response.ok) {
    const message = await response.text().catch(() => '');
    throw new Error(message || `Profile update failed (${response.status})`);
  }
  const payload = (await response.json()) as { profile?: UserProfile };
  return payload.profile ?? null;
}
