import type { PrivacyPreferences, UserProfile } from '../types/auth';

import { fetchWithTimeout } from './fetchWithTimeout';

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

function confirmedProfile(payload: unknown): UserProfile {
  const profile = (payload as { profile?: UserProfile } | null)?.profile;
  if (!profile || typeof profile !== 'object' || typeof profile.user_id !== 'string' || !profile.user_id
    || typeof profile.display_name !== 'string' || typeof profile.social_handle !== 'string') {
    throw new Error('Could not confirm your saved profile. Reload and try again.');
  }
  return profile;
}

export async function fetchProfile(signal?: AbortSignal): Promise<UserProfile | null> {
  const response = await fetchWithTimeout('/api/profile', { headers: authHeaders(), signal });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`Profile API ${response.status}`);
  return confirmedProfile(await response.json());
}

export interface ProfileUpdate {
  display_name?: string;
  social_handle?: string;
  avatar_url?: string | null;
  newsletter_opt_in?: boolean;
  phase_complete_email_opt_in?: boolean;
}

export async function fetchPrivacyPreferences(signal?: AbortSignal): Promise<PrivacyPreferences | null> {
  const response = await fetchWithTimeout('/api/account/privacy-preferences', { headers: authHeaders(), signal });
  if (response.status === 401) return null;
  if (!response.ok) throw new Error(`Privacy preferences API ${response.status}`);
  return (await response.json()) as PrivacyPreferences;
}

export async function updatePrivacyPreferences(
  enabled: boolean,
  source: 'beta_onboarding' | 'profile' = 'profile',
): Promise<PrivacyPreferences> {
  const response = await fetchWithTimeout('/api/account/privacy-preferences', {
    method: 'PUT',
    headers: { ...authHeaders(), 'Idempotency-Key': crypto.randomUUID() },
    body: JSON.stringify({
      submit_data_for_improvement: enabled,
      policy_version: 'improvement-v1',
      source,
    }),
  });
  const payload = await response.json().catch(() => null) as
    | { detail?: string; privacyPreferences?: PrivacyPreferences }
    | null;
  if (!response.ok || !payload?.privacyPreferences) {
    throw new Error(payload?.detail || `Privacy preference update failed (${response.status})`);
  }
  return payload.privacyPreferences;
}

export async function updateProfile(patch: ProfileUpdate): Promise<UserProfile | null> {
  const response = await fetchWithTimeout('/api/profile', {
    method: 'PATCH',
    headers: authHeaders(),
    body: JSON.stringify(patch),
  });
  if (!response.ok) {
    const message = await response.text().catch(() => '');
    throw new Error(message || `Profile update failed (${response.status})`);
  }
  const next = confirmedProfile(await response.json());
  broadcastProfile(next);
  return next;
}

function uploadHeaders(): Record<string, string> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  const token = authHeader?.();
  if (token) headers.Authorization = token.startsWith('Bearer ') ? token : `Bearer ${token}`;
  return headers;
}

export async function uploadAvatar(file: File): Promise<UserProfile | null> {
  const formData = new FormData();
  formData.append('file', file);
  const response = await fetchWithTimeout('/api/profile/avatar', {
    method: 'POST',
    headers: uploadHeaders(),
    body: formData,
  });
  if (!response.ok) {
    const message = await response.text().catch(() => '');
    throw new Error(message || `Avatar upload failed (${response.status})`);
  }
  const next = confirmedProfile(await response.json());
  broadcastProfile(next);
  return next;
}

export async function deleteAvatar(): Promise<UserProfile | null> {
  const response = await fetchWithTimeout('/api/profile/avatar', {
    method: 'DELETE',
    headers: authHeaders(),
  });
  if (!response.ok) {
    const message = await response.text().catch(() => '');
    throw new Error(message || `Avatar delete failed (${response.status})`);
  }
  const next = confirmedProfile(await response.json());
  broadcastProfile(next);
  return next;
}

function broadcastProfile(profile: UserProfile): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent<UserProfile>('morpheus:profile-updated', { detail: profile }));
}
