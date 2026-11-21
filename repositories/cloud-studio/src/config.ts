import { createClient, type SupabaseClient } from '@supabase/supabase-js';

export interface Release {
  version: string;
  fileName: string;
  sizeBytes: number | null;
  sha256: string | null;
  platform: string;
  /** False until the installer has been uploaded to the service. */
  available: boolean;
}

export interface CloudService { mcpUrl: string; installUrl: string | null; pluginOrigin: string }

export interface SiteConfig {
  /** morpheus-cloud-sdk: the inline workspace for ChatGPT and Claude. */
  sdk?: CloudService | null;
  /** morpheus-cloud-mcp: the general MCP service every other agent uses. */
  cloud?: CloudService | null;
  /** Story Atom: independent narrative graph MCP connector. */
  storyAtom?: CloudService | null;
  supabaseUrl: string;
  /** The publishable key: public by design; the tables are closed to it. */
  supabaseKey: string;
  termsVersion: string;
  /** The line a person ticks to accept the terms. */
  termsAgreement: string;
  /** Confirmed accounts at this domain see the team console. */
  teamDomain: string;
  /** Local cold loopback dev mode only. */
  devNoAuth?: boolean;
  release: Release;
}

export interface Terms { version: string; title: string; lines: string[]; sha256: string; publishedAt: string }
export interface Acceptance { version: string; sha256: string; acceptedAt: string; ip: string | null }
export interface Download { version: string; downloadedAt: string }
export interface Me {
  email: string;
  createdAt: string;
  lastSignInAt: string | null;
  team: boolean;
  accepted: boolean;
  acceptances: Acceptance[];
  downloads: Download[];
}
export type AccountStatus = 'none' | 'unconfirmed' | 'confirmed';

/** Calls this site's API, with the person's Supabase access token when signed in. Errors carry the server's message. */
export async function api<T>(path: string, options: { body?: unknown; token?: string | null } = {}): Promise<T> {
  const headers: Record<string, string> = {};
  if (options.token) headers.Authorization = `Bearer ${options.token}`;
  if (options.body !== undefined) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, {
    method: options.body === undefined ? 'GET' : 'POST',
    cache: 'no-store',
    headers,
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw Object.assign(new Error(data.error || 'Something went wrong. Try again.'), { status: response.status, field: data.field as string | undefined });
  return data as T;
}

export const loadConfig = () => api<SiteConfig>('/api/config');

export function supabaseFor(config: SiteConfig): SupabaseClient {
  return createClient(config.supabaseUrl, config.supabaseKey, {
    // The confirmation link carries a token hash that the page verifies itself (works on any device).
    auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: false },
  });
}

export const formatBytes = (bytes: number | null) =>
  bytes ? `${(bytes / (1024 * 1024)).toFixed(0)} MB` : null;

export const formatDate = (value: string | null | undefined) =>
  value ? new Date(value).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '—';
