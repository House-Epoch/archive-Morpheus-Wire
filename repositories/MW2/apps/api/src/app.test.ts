import { afterAll, describe, it, expect } from 'vitest';
import { buildApp } from './app.js';

// HTTP boundary checks only. Intentionally no database or auth double claims.
const app = buildApp({ databaseUrl: 'postgres://unused:unused@127.0.0.1:1/unused', supabaseUrl: 'https://example.supabase.co', publishableKey: 'test-publishable-key' });
afterAll(async () => { await app.close(); });
describe('HTTP security boundary', () => {
  it('exposes process liveness with generated correlation id', async () => {
    const response = await app.inject({ url: '/health', headers: { 'x-request-id': 'forged-client-trace' } });
    expect(response.statusCode).toBe(200);
    expect(response.headers['x-request-id']).toMatch(/^[0-9a-f-]{36}$/);
    expect(response.headers['cache-control']).toBe('no-store');
  });
  it.each(['/api/account','/api/projects','/api/wallet','/api/capabilities','/api/projects/00000000-0000-4000-8000-000000000001/bible','/api/projects/00000000-0000-4000-8000-000000000001/operations','/api/projects/00000000-0000-4000-8000-000000000001/sources'])('requires authentication for %s', async url => {
    const response = await app.inject({ url });
    expect(response.statusCode).toBe(401);
    expect(response.json().error).toBe('authentication_required');
  });
  it.each(['/api/projects/00000000-0000-4000-8000-000000000001/analyze','/api/projects/00000000-0000-4000-8000-000000000001/operations/00000000-0000-4000-8000-000000000002/resume','/api/projects/00000000-0000-4000-8000-000000000001/conflicts/00000000-0000-4000-8000-000000000002/resolve'])('requires authentication before knowledge writes at %s', async url => {
    const response = await app.inject({ method: 'POST', url, payload: {} });
    expect(response.statusCode).toBe(401);
    expect(response.json().error).toBe('authentication_required');
  });
  it('does not trust account or role headers on writes', async () => {
    const response = await app.inject({ method: 'POST', url: '/api/projects', headers: { 'x-role': 'super_admin', 'x-account-id': 'forged' }, payload: { name: 'Unauthorized' } });
    expect(response.statusCode).toBe(401);
  });
});
