import { describe, expect, it, vi, beforeEach } from 'vitest';
import {
  fetchAuthConfig,
  lookupAccountStatus,
  fetchAuthBootstrap,
  createBrowserSupabaseClient,
} from './auth';

describe('auth direct local fallback', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('fetchAuthConfig returns direct Supabase config when /auth/config fails with 404', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ detail: 'Not Found' }),
      headers: new Headers(),
    } as Response);

    const config = await fetchAuthConfig();
    expect(config.authEnabled).toBe(true);
    expect(config.supabaseUrl).toContain('supabase.co');
    expect(config.supabaseAnonKey).toBeDefined();
    expect(config.supportEmail).toBe('support@morpheuswire.io');
  });

  it('lookupAccountStatus defaults to credentials mode when /auth/lookup fails with 404', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ detail: 'Not Found' }),
      headers: new Headers(),
    } as Response);

    const lookup = await lookupAccountStatus('test@example.com');
    expect(lookup.email).toBe('test@example.com');
    expect(lookup.hasAccount).toBe(true);
    expect(lookup.recommendedFlow).toBe('sign_in');
  });

  it('fetchAuthBootstrap resolves local studio viewer when /auth/bootstrap fails with 404', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ detail: 'Not Found' }),
      headers: new Headers(),
    } as Response);

    const payload = await fetchAuthBootstrap('mock-access-token', 'director@example.com', 'user-123');
    expect(payload.authenticated).toBe(true);
    expect(payload.userId).toBe('user-123');
    expect(payload.viewer.allowed).toBe(true);
    expect(payload.viewer.email).toBe('director@example.com');
    expect(payload.viewer.canManageProjects).toBe(true);
    expect(payload.viewer.permissions).toContain('manage_projects');
  });

  it('fetchAuthBootstrap grants super_admin capabilities to owner email on fallback', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: false,
      status: 404,
      json: async () => ({ detail: 'Not Found' }),
      headers: new Headers(),
    } as Response);

    const payload = await fetchAuthBootstrap('mock-access-token', 'thrivingnik@gmail.com', 'user-nik');
    expect(payload.viewer.isSuperAdmin).toBe(true);
    expect(payload.viewer.role).toBe('super_admin');
    expect(payload.viewer.canSeeAdminPanel).toBe(true);
  });

  it('createBrowserSupabaseClient initializes client from config', () => {
    const config = {
      authEnabled: true,
      supabaseUrl: 'https://ecemhjaqlfzbirxwtudc.supabase.co',
      supabaseAnonKey: 'mock-anon-key',
      supportEmail: 'support@morpheuswire.io',
    };
    const client = createBrowserSupabaseClient(config);
    expect(client).toBeDefined();
    expect(client.auth).toBeDefined();
  });
});
