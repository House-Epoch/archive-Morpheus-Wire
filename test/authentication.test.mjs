import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { pathToFileURL } from 'node:url';
import { randomBytes } from 'node:crypto';
import { createAuthentication, createAuthenticationHandler, authenticationHash, proofKeyChallenge } from '../service/authentication.mjs';
import { createAuthenticationRepository } from '../service/authentication_repository.mjs';
import { createPrivateServiceHandler, SERVICE_TOKEN_HEADER } from '../service/private_service.mjs';
import { createStorage } from '../service/storage.mjs';
import { createAuthenticationFixture } from './authentication_fixture.mjs';

const issuer = 'https://home.authentication.test';
const resources = { story_atom: 'https://story.authentication.test/mcp', morpheus_wire: 'https://media.authentication.test/mcp' };
const redirect = 'https://chatgpt.com/connector_platform_oauth_redirect';
const serviceToken = randomBytes(32).toString('hex');
let fixture, repository, authority, server, base;
before(async () => {
  fixture = await createAuthenticationFixture();
  const storage = createStorage({ rpc: fixture.rpc });
  repository = createAuthenticationRepository({ rpc: fixture.rpc, storage,
    verifyCredential: async value => value === 'credential_owner'
      ? { data: { user: { id: fixture.auth_subject, email_confirmed_at: '2026-01-01T00:00:00Z' } } }
      : { error: { message: 'invalid credential ' + value } } });
  authority = createAuthentication({ repository, issuer, resources });
  const oauth = createAuthenticationHandler(authority, { resource: resources.story_atom });
  const internal = createPrivateServiceHandler({ authority, repository, serviceToken });
  server = createServer(async (request, response) => {
    if (await internal(request, response)) return;
    if (await oauth(request, response)) return;
    response.writeHead(404); response.end();
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  base = 'http://127.0.0.1:' + server.address().port;
});
after(async () => {
  if (server?.listening) await new Promise(resolve => server.close(resolve));
  await fixture?.close();
});
const http = async (path, { method = 'GET', body, headers = {} } = {}) => {
  const response = await fetch(base + path, { method, redirect: 'manual',
    headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...headers }, ...(body ? { body: JSON.stringify(body) } : {}) });
  return { status: response.status, headers: response.headers, body: await response.json().catch(() => null) };
};
async function requestCode(scope) {
  const registered = await http('/oauth/register', { method: 'POST', body: { client_name: 'SAMO integration', redirect_uris: [redirect] } });
  assert.equal(registered.status, 201);
  const client_id = registered.body.client_id, verifier = randomBytes(32).toString('base64url');
  const authorization = await http('/oauth/authorize?' + new URLSearchParams({
    client_id, redirect_uri: redirect, resource: resources.morpheus_wire + '?client=chatgpt', response_type: 'code',
    state: 'preserve_state', code_challenge_method: 'S256', code_challenge: proofKeyChallenge(verifier),
    ...(scope ? { scope } : {}),
  }));
  assert.equal(authorization.status, 302);
  const target = new URL(authorization.headers.get('location'));
  assert.equal(target.origin, issuer);
  const request = new URLSearchParams(target.hash.slice('/connectors?'.length + 1)).get('request');
  assert.ok(request);
  const consent = await http('/oauth/consent', { method: 'POST',
    headers: { Origin: issuer, Authorization: 'Bearer credential_owner' }, body: { request, decision: 'allow' } });
  assert.equal(consent.status, 200);
  const callback = new URL(consent.body.redirect);
  assert.equal(callback.searchParams.get('state'), 'preserve_state');
  assert.equal(callback.searchParams.get('iss'), issuer);
  return { client_id, verifier, code: callback.searchParams.get('code'), request };
}
async function tokens(scope) {
  const issued = await requestCode(scope);
  const result = await http('/oauth/token', { method: 'POST', body: {
    grant_type: 'authorization_code', client_id: issued.client_id, code: issued.code,
    redirect_uri: redirect, code_verifier: issued.verifier, resource: resources.story_atom,
  } });
  assert.equal(result.status, 200);
  assert.equal(result.headers.get('cache-control'), 'no-store');
  assert.equal(result.body.expires_in, 900);
  return { ...issued, ...result.body };
}
const verify = (token, project_id, scope = 'projects:read', headers = { [SERVICE_TOKEN_HEADER]: serviceToken }) =>
  http('/internal/authentication/verify', { method: 'POST', headers, body: { token, resource: resources.morpheus_wire, scope, ...(project_id ? { project_id } : {}) } });

test('metadata names one web-home issuer; DCR and origin checks preserve callback and PKCE protections', async () => {
  const metadata = await http('/.well-known/oauth-authorization-server');
  assert.equal(metadata.body.issuer, issuer);
  assert.deepEqual(metadata.body.code_challenge_methods_supported, ['S256']);
  assert.equal(authority.protectedResource(resources.story_atom).authorization_servers[0], issuer);
  assert.equal(authority.protectedResource(resources.morpheus_wire).authorization_servers[0], issuer);
  for (const callback of ['http://attacker.test/callback', 'https://chatgpt.com.attacker.test/connector_platform_oauth_redirect', redirect + '#secret']) {
    const result = await http('/oauth/register', { method: 'POST', body: { redirect_uris: [callback] } });
    assert.equal(result.status, 400);
  }
  assert.equal((await http('/oauth/consent', { method: 'POST', headers: { Origin: 'https://attacker.test' }, body: { request: 'forged', decision: 'allow' } })).status, 403);
});

test('authorization code binds client, redirect, resource and S256 proof; successful code is single use', async () => {
  const grant = await requestCode('projects:read media:read');
  const body = { grant_type: 'authorization_code', client_id: grant.client_id, code: grant.code,
    redirect_uri: redirect, code_verifier: grant.verifier, resource: resources.story_atom };
  for (const patch of [{ code_verifier: randomBytes(32).toString('base64url') }, { client_id: 'oauth_client_wrong' },
    { redirect_uri: 'https://claude.ai/api/mcp/auth_callback' }, { resource: 'https://attacker.test/mcp' }]) {
    assert.equal((await http('/oauth/token', { method: 'POST', body: { ...body, ...patch } })).status, 400);
  }
  const success = await http('/oauth/token', { method: 'POST', body });
  assert.equal(success.status, 200);
  assert.match(success.body.access_token, /^access_token_[a-f0-9]{64}$/);
  assert.equal((await http('/oauth/token', { method: 'POST', body })).status, 400);
  const stored = await fixture.query('select hash from public.sa_oauth_tokens');
  assert.ok(!JSON.stringify(stored).includes(success.body.access_token));
  assert.ok(!JSON.stringify(stored).includes(success.body.refresh_token));
});

test('one SA-issued token authorizes both resources; private token, expiry, scope and project owner are enforced', async () => {
  const issued = await tokens('projects:read media:read');
  for (const resource of Object.values(resources)) {
    const context = await authority.verifyAccess({ token: issued.access_token, resource, project_id: fixture.project_id });
    assert.equal(context.owner_user_id, fixture.owner_user_id);
    assert.equal(context.project_id, fixture.project_id);
    assert.ok(!JSON.stringify(context).includes(issued.access_token));
    assert.ok(!JSON.stringify(context).includes(authenticationHash(issued.access_token)));
  }
  assert.equal((await verify(issued.access_token, fixture.project_id)).status, 200);
  assert.equal((await verify(issued.access_token, fixture.project_id, 'media:write')).status, 401);
  assert.equal((await verify(issued.access_token, fixture.other_project_id)).status, 401);
  assert.equal((await verify(issued.access_token, fixture.project_id, 'projects:read', {})).status, 401);
  assert.equal((await verify('access_token_' + 'a'.repeat(64), fixture.project_id)).status, 401);
  await fixture.query("update public.sa_oauth_tokens set expires_at=now()-interval '1 second' where hash='" + authenticationHash(issued.access_token) + "'");
  assert.equal((await verify(issued.access_token, fixture.project_id)).status, 401);
});

test('private service project handoff checks SA ownership and rejects forged owner/token', async () => {
  const request = body => http('/internal/authentication/project', { method: 'POST', headers: { [SERVICE_TOKEN_HEADER]: serviceToken }, body });
  assert.equal((await request({ owner_user_id: fixture.owner_user_id, project_id: fixture.project_id })).status, 200);
  assert.equal((await request({ owner_user_id: fixture.other_owner_user_id, project_id: fixture.project_id })).status, 404);
  assert.equal((await http('/internal/authentication/project', { method: 'POST', body: { owner_user_id: fixture.owner_user_id, project_id: fixture.project_id } })).status, 401);
  const issued = await tokens();
  const spoof = await http('/internal/authentication/verify', { method: 'POST', headers: { [SERVICE_TOKEN_HEADER]: serviceToken },
    body: { token: issued.access_token, resource: resources.story_atom, owner_user_id: fixture.other_owner_user_id } });
  assert.equal(spoof.status, 400);
});

test('refresh rotation revokes the whole family on replay, including previously accepted access', async () => {
  const issued = await tokens();
  const body = { grant_type: 'refresh_token', client_id: issued.client_id, refresh_token: issued.refresh_token, resource: resources.morpheus_wire };
  const refreshed = await http('/oauth/token', { method: 'POST', body });
  assert.equal(refreshed.status, 200);
  assert.equal((await verify(refreshed.body.access_token)).status, 200);
  assert.equal((await http('/oauth/token', { method: 'POST', body })).body.error, 'invalid_grant');
  assert.equal((await verify(refreshed.body.access_token)).status, 401);
  assert.equal((await verify(issued.access_token)).status, 401);
});

test('credential identity resolves to one canonical SA user and does not trust credential claims on failure', async () => {
  assert.equal(await repository.identity('credential_owner'), fixture.owner_user_id);
  assert.equal(await repository.identity('credential_owner'), fixture.owner_user_id);
  await assert.rejects(repository.identity('forged_supabase_session'), error => error.code === 'unauthorized');
});

test('real MW verifier accepts the same SQL-backed SA token and refuses revocation and cross-owner access', {
  skip: process.env.MORPHEUS_AUTH_MODULE ? false : 'Set MORPHEUS_AUTH_MODULE to the MW module path for cross-repository acceptance.',
}, async () => {
  const { createStoryAtomAuthenticator } = await import(pathToFileURL(process.env.MORPHEUS_AUTH_MODULE).href);
  const mw = createStoryAtomAuthenticator({ internalUrl: base, serviceToken, resource: resources.morpheus_wire, allowLoopbackForTests: true });
  const issued = await tokens();
  const context = await mw.authenticate('Bearer ' + issued.access_token, { scope: 'media:read', project_id: fixture.project_id });
  assert.equal(context.owner_user_id, fixture.owner_user_id);
  await assert.rejects(mw.authenticate('Bearer ' + issued.access_token, { project_id: fixture.other_project_id }), error => error.status === 401);
  assert.deepEqual(await mw.authorizeServiceProject({ [SERVICE_TOKEN_HEADER]: serviceToken },
    { owner_user_id: fixture.owner_user_id, project_id: fixture.project_id }), { owner_user_id: fixture.owner_user_id, project_id: fixture.project_id });
  await assert.rejects(mw.authorizeServiceProject({}, { owner_user_id: fixture.owner_user_id, project_id: fixture.project_id }), error => error.status === 401);
  await authority.revoke({ token: issued.access_token, client_id: issued.client_id });
  await assert.rejects(mw.authenticate('Bearer ' + issued.access_token), error => error.status === 401);
});
