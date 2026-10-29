// SA-2 item 2: Story Atom owns users; it issues and verifies the one shared token, and the Claude fallback API key.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createProject, findOrCreateUser } from '../../service/sa/projects.mjs';
import { handleInternal } from '../../service/sa/internal.mjs';
import { issueToken, refreshToken, verifyToken, createApiKey, listApiKeys, revokeToken, bearerOf, SCOPES } from '../../service/sa/auth.mjs';
import { isUserId } from '../../service/sa/ids.mjs';

async function user() {
  const store = createMemoryStore();
  const u = await findOrCreateUser(store, { name: 'Nik Ostrowski', email: 'nik@example.com', auth_subject: 'web_home:123' });
  return { store, u };
}

test('users are user_<name>, full-word snake_case; the same sign-in subject maps to the same user', async () => {
  const { store, u } = await user();
  assert.equal(u.id, 'user_nik_ostrowski');
  assert.ok(isUserId(u.id));
  assert.equal((await findOrCreateUser(store, { name: 'Someone Else', auth_subject: 'web_home:123' })).id, u.id);
  assert.equal((await findOrCreateUser(store, { name: 'Nik Ostrowski', auth_subject: 'web_home:999' })).id, 'user_nik_ostrowski_2');
});

test('canonical auth-user mapping wins over a legacy subject-only account', async () => {
  const store = createMemoryStore();
  const authId = '11111111-2222-4333-8444-555555555555';
  await store.insert('sa_users', { id: 'user_legacy', email: 'nik@example.com', auth_subject: authId, auth_user_id: null });
  const canonical = await store.insert('sa_users', { id: 'user_canonical', email: 'nik@example.com', auth_subject: null, auth_user_id: authId });
  const resolved = await findOrCreateUser(store, { name: 'Nik Ostrowski', email: 'nik@example.com', auth_subject: authId, auth_user_id: authId });
  assert.equal(resolved.id, canonical.id, 'legacy subject collisions must not switch the person to the legacy account');
});

test('ambiguous legacy subject mappings fail instead of selecting an arbitrary account', async () => {
  const store = createMemoryStore();
  const authId = '11111111-2222-4333-8444-555555555555';
  await store.insert('sa_users', { id: 'user_legacy_a', auth_subject: authId, auth_user_id: null });
  await store.insert('sa_users', { id: 'user_legacy_b', auth_subject: authId, auth_user_id: null });
  await assert.rejects(findOrCreateUser(store, { name: 'Nik Ostrowski', email: 'nik@example.com', auth_subject: authId }), /AMBIGUOUS_AUTH_SUBJECT_MAPPING/);
});

test('an unmapped authenticated identity does not fall back to a matching email account', async () => {
  const store = createMemoryStore();
  await store.insert('sa_users', { id: 'user_existing', email: 'nik@example.com', auth_subject: 'other-person', auth_user_id: null });
  const resolved = await findOrCreateUser(store, { name: 'Nik Ostrowski', email: 'nik@example.com', auth_subject: 'new-person' });
  assert.notEqual(resolved.id, 'user_existing');
  assert.equal(resolved.auth_subject, 'new-person');
});

test('OAuth session token binds to the canonical owner and denies another owner access', async () => {
  const store = createMemoryStore();
  const serviceToken = 'test-service-token';
  const authId = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee';
  await store.insert('sa_users', { id: 'user_legacy', auth_subject: authId, auth_user_id: null });
  const canonical = await store.insert('sa_users', { id: 'user_canonical', auth_subject: null, auth_user_id: authId });
  const project = await createProject(store, { owner_id: canonical.id, name: 'Orchids Gambit' });
  const headers = { authorization: `Bearer ${serviceToken}` };
  const context = { store, serviceToken };

  const resolved = await handleInternal(context, { method: 'POST', path: '/internal/users', headers,
    body: { name: 'Nik Ostrowski', email: 'nik@example.com', auth_subject: authId, auth_user_id: authId } });
  assert.equal(resolved.status, 200);
  assert.equal(resolved.body.user_id, canonical.id);
  const issued = await handleInternal(context, { method: 'POST', path: '/internal/issue_token', headers,
    body: { user_id: resolved.body.user_id, client_id: 'web_home', scopes: ['projects:read'], refresh: false } });
  assert.equal(issued.status, 200);
  const verified = await handleInternal(context, { method: 'POST', path: '/internal/verify_token', headers,
    body: { token: issued.body.access_token } });
  assert.equal(verified.body.user_id, canonical.id);

  const correctOwner = await handleInternal(context, { method: 'POST', path: '/internal/graph_fields',
    headers: { ...headers, 'x-user-id': canonical.id }, body: { project_id: project.id } });
  assert.equal(correctOwner.status, 200);
  const other = await findOrCreateUser(store, { name: 'Other Person', auth_subject: 'other-person' });
  const wrongOwner = await handleInternal(context, { method: 'POST', path: '/internal/graph_fields',
    headers: { ...headers, 'x-user-id': other.id }, body: { project_id: project.id } });
  assert.deepEqual(wrongOwner, { status: 404, body: { error: 'no_such_project' } });
});

test('new OAuth users retain both auth identifiers when the mapping column exists', async () => {
  const store = createMemoryStore();
  const authId = 'aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee';
  const created = await findOrCreateUser(store, { name: 'New Person', auth_subject: authId, auth_user_id: authId });
  assert.equal(created.auth_subject, authId);
  assert.equal(created.auth_user_id, authId);
});

test('issue -> verify -> refresh (rotating) -> revoke; only a hash is stored', async () => {
  const { store, u } = await user();
  const t0 = Date.parse('2026-10-19T12:00:00Z');
  const t = await issueToken(store, { user_id: u.id }, t0);
  assert.equal(t.token_type, 'Bearer'); assert.equal(t.expires_in, 3600); assert.equal(t.scope, SCOPES.join(' '));
  assert.match(t.access_token, /^story_atom_token_/); assert.match(t.refresh_token, /^story_atom_refresh_/);
  const rows = await store.list('sa_tokens', {});
  assert.ok(rows.every(r => !JSON.stringify(r).includes(t.access_token) && !JSON.stringify(r).includes(t.refresh_token)));
  const v = await verifyToken(store, t.access_token, t0 + 1000);
  assert.deepEqual([v.active, v.user_id, v.token_kind, v.client_id], [true, u.id, 'access', 'web_home']);
  assert.deepEqual(v.scopes, SCOPES);
  assert.deepEqual(await verifyToken(store, t.access_token, t0 + 3601 * 1000), { active: false });      // expired
  assert.deepEqual(await verifyToken(store, t.refresh_token, t0), { active: false });                   // refresh never authorizes
  assert.deepEqual(await verifyToken(store, 'story_atom_token_forged', t0), { active: false });
  const r = await refreshToken(store, { refresh_token: t.refresh_token }, t0 + 5000);
  assert.notEqual(r.access_token, t.access_token);
  await assert.rejects(refreshToken(store, { refresh_token: t.refresh_token }, t0 + 6000), /INVALID_GRANT/);   // rotated
  assert.deepEqual(await revokeToken(store, { token: r.access_token }, t0 + 7000), { revoked: true });
  assert.deepEqual(await verifyToken(store, r.access_token, t0 + 8000), { active: false });
  await assert.rejects(refreshToken(store, { refresh_token: r.refresh_token }, t0 + 9000), /INVALID_GRANT/);   // revoked with its access token
});

test('scopes are the shared Morpheus + Story Atom set; unknown users and scopes are refused', async () => {
  const { store, u } = await user();
  const t = await issueToken(store, { user_id: u.id, scopes: 'projects:read media:read', refresh: false });
  assert.equal(t.refresh_token, undefined);
  assert.deepEqual((await verifyToken(store, t.access_token)).scopes, ['projects:read', 'media:read']);
  await assert.rejects(issueToken(store, { user_id: u.id, scopes: ['admin'] }), /INVALID_SCOPE/);
  await assert.rejects(issueToken(store, { user_id: 'user_ghost' }), /NO_SUCH_USER/);
  await assert.rejects(issueToken(store, { user_id: '0b7c1d7e-0000-4000-8000-000000000000' }), /NO_SUCH_USER/);
});

test('Claude fallback API key: shown once, verifies like a token, listed without the secret, revocable by its owner', async () => {
  const { store, u } = await user();
  const k = await createApiKey(store, { user_id: u.id });
  assert.match(k.api_key, /^story_atom_key_/);
  const v = await verifyToken(store, k.api_key);
  assert.deepEqual([v.active, v.user_id, v.token_kind, v.exp], [true, u.id, 'api_key', null]);
  const listed = await listApiKeys(store, u.id);
  assert.deepEqual(listed.map(x => x.id), [k.id]);
  assert.ok(!JSON.stringify(listed).includes(k.api_key));
  assert.deepEqual(await revokeToken(store, { id: k.id, user_id: 'user_someone_else' }), { revoked: false });
  assert.deepEqual(await revokeToken(store, { id: k.id, user_id: u.id }), { revoked: true });
  assert.deepEqual(await verifyToken(store, k.api_key), { active: false });
});

test('bearerOf reads only a Bearer credential', () => {
  assert.equal(bearerOf('Bearer story_atom_token_abcdefghijklmnop'), 'story_atom_token_abcdefghijklmnop');
  assert.equal(bearerOf('Basic abc'), null);
  assert.equal(bearerOf('Bearer short'), null);
  assert.equal(bearerOf(undefined), null);
});
