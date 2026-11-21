import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { mountOAuthGateway } from './oauth-gateway.mjs';

test('SDK resources reach authorization and token validation; unknown resources stay blocked', async t => {
  const app = express();
  const calls = [];
  const sdk = 'https://sdk.example.test/mcp';
  mountOAuthGateway(app, {
    env: { MORPHEUS_CLOUD_ORIGIN: 'https://media.example.test', MORPHEUS_SDK_ORIGIN: 'https://sdk.example.test', STORY_ATOM_ORIGIN: 'https://story.example.test' },
    personFor: async () => null,
    supabase: { rpc: async (_functionName, { action, p }) => {
      calls.push({ action, p });
      return action === 'code_owner' ? { error: { message: 'invalid_grant' } } : { data: {} };
    } },
  });
  const server = app.listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  t.after(() => new Promise(resolve => server.close(resolve)));
  const origin = `http://127.0.0.1:${server.address().port}`;
  const authorize = async resource => fetch(origin + '/oauth/authorize?' + new URLSearchParams({
    client_id: 'diagnostic', redirect_uri: 'https://claude.ai/api/mcp/auth_callback', response_type: 'code',
    code_challenge: 'A'.repeat(43), code_challenge_method: 'S256', resource, scope: 'projects:read', state: 'round-trip',
  }), { redirect: 'manual' });
  for (const resource of [sdk, 'https://media.example.test/mcp', 'https://story.example.test/mcp']) {
    const response = await authorize(resource);
    assert.equal(response.status, 302);
    const consentRoute = new URL(response.headers.get('location')).hash;
    assert.equal(new URLSearchParams(consentRoute.split('?')[1]).get('service'), resource);
    assert.equal(calls.at(-1).p.resource, resource);
  }
  const before = calls.length;
  const unknown = await authorize('https://untrusted.example.test/mcp');
  assert.equal(unknown.status, 400);
  assert.deepEqual(await unknown.json(), { error: 'invalid_target' });
  assert.equal(calls.length, before);
  const token = await fetch(origin + '/oauth/token', {
    method: 'POST', headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ grant_type: 'authorization_code', client_id: 'diagnostic', resource: sdk,
      code: 'invalid-code', redirect_uri: 'https://claude.ai/api/mcp/auth_callback', code_verifier: 'A'.repeat(43), scope: 'projects:read' }),
  });
  assert.equal(token.status, 400);
  assert.deepEqual(await token.json(), { error: 'invalid_grant' });
  assert.equal(calls.at(-1).action, 'code_owner');
});
