import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createStoryAtomAuthenticator } from '../src/samo/story_atom_auth.js';
const serviceToken = 'private_service_token_' + 'a'.repeat(64);
const token = 'access_token_' + 'b'.repeat(64);
const options = { internalUrl: 'http://storyatom.railway.internal:7788', serviceToken, resource: 'https://media.example/mcp' };
const context = { owner_user_id: 'user_owner', client_id: 'oauth_client_example', client_name: 'ChatGPT',
  scopes: ['media:read'], expires_at: new Date(Date.now() + 60000).toISOString(), project_id: 'project_owner' };

test('bearer verification never leaves private networking and never follows redirects', async () => {
  for (const internalUrl of ['https://attacker.test', 'http://storyatom.railway.internal.attacker.test', 'http://user:password@storyatom.railway.internal',
    'http://127.0.0.1:7788', 'http://storyatom.railway.internal/path']) assert.throws(() => createStoryAtomAuthenticator({ ...options, internalUrl }));
  let requests = 0;
  const auth = createStoryAtomAuthenticator({ ...options, fetch: async (url, request) => {
    requests++;
    assert.equal(url.hostname, 'storyatom.railway.internal');
    assert.equal(request.redirect, 'error');
    assert.equal(request.headers['x-story-atom-service-token'], serviceToken);
    assert.equal(request.headers.Authorization, undefined);
    assert.equal(new URL(url).search, '');
    assert.deepEqual(JSON.parse(request.body), { token, resource: options.resource, scope: 'media:read', project_id: 'project_owner' });
    return Response.json({ ...context, token: 'must_not_escape' });
  } });
  const first = await auth.authenticate('Bearer ' + token, { scope: 'media:read', project_id: 'project_owner' });
  await auth.authenticate('Bearer ' + token, { scope: 'media:read', project_id: 'project_owner' });
  assert.equal(requests, 2);
  assert.equal(first.token, undefined);
});

test('SA denial, outage, malformed identity and expired result all fail closed without leaking response contents', async () => {
  for (const response of [Response.json({ error: 'secret ' + token }, { status: 401 }),
    Response.json({ error: 'secret ' + token }, { status: 503 }),
    Response.json({ ...context, owner_user_id: 'not-authority' }),
    Response.json({ ...context, expires_at: '2000-01-01T00:00:00Z' })]) {
    const auth = createStoryAtomAuthenticator({ ...options, fetch: async () => response });
    await assert.rejects(auth.authenticate('Bearer ' + token), error => !error.message.includes(token) && [401, 503].includes(error.status));
  }
  const unavailable = createStoryAtomAuthenticator({ ...options, fetch: async () => { throw Error('request leaked ' + token); } });
  await assert.rejects(unavailable.authenticate('Bearer ' + token), error => error.code === 'authentication_unavailable' && !error.message.includes(token));
});

test('private handoff rejects missing token before querying SA and rejects a mismatched owner response', async () => {
  let called = 0;
  const auth = createStoryAtomAuthenticator({ ...options, fetch: async () => { called++; return Response.json({ owner_user_id: 'user_wrong', project_id: 'project_owner' }); } });
  await assert.rejects(auth.authorizeServiceProject({}, { owner_user_id: 'user_owner', project_id: 'project_owner' }), error => error.status === 401);
  assert.equal(called, 0);
  await assert.rejects(auth.authorizeServiceProject({ 'x-story-atom-service-token': serviceToken },
    { owner_user_id: 'user_owner', project_id: 'project_owner' }), error => error.status === 404);
});
