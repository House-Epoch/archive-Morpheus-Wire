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
  const next = payload.profile ?? null;
  if (next) broadcastProfile(next);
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
  const response = await fetch('/api/profile/avatar', {
    method: 'POST',
    headers: uploadHeaders(),
    body: formData,
  });
  if (!response.ok) {
    const message = await response.text().catch(() => '');
    throw new Error(message || `Avatar upload failed (${response.status})`);
  }
  const payload = (await response.json()) as { profile?: UserProfile };
  const next = payload.profile ?? null;
  if (next) broadcastProfile(next);
  return next;
}

export async function deleteAvatar(): Promise<UserProfile | null> {
  const response = await fetch('/api/profile/avatar', {
    method: 'DELETE',
    headers: authHeaders(),
  });
  if (!response.ok) {
    const message = await response.text().catch(() => '');
    throw new Error(message || `Avatar delete failed (${response.status})`);
  }
  const payload = (await response.json()) as { profile?: UserProfile };
  const next = payload.profile ?? null;
  if (next) broadcastProfile(next);
  return next;
}

function broadcastProfile(profile: UserProfile): void {
  if (typeof window === 'undefined') return;
  window.dispatchEvent(new CustomEvent<UserProfile>('morpheus:profile-updated', { detail: profile }));
}
