import test from 'node:test';
import assert from 'node:assert/strict';
import { readyMedia, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';

// The bridge between Story Atom's connector and this service must tell the agent WHY a call failed:
// a Story Atom refusal keeps its code and problems, and a malformed argument names the field. Never a bare generic failure.
const WS = 'workspace_trailer';
async function boot(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const post = (name, args) => fetch(s.url + '/internal/native_media', { method: 'POST',
    headers: { 'content-type': 'application/json', authorization: 'Bearer ' + sa.token, 'x-user-id': users[0] },
    body: JSON.stringify({ action: 'call', name, arguments: args, scopes: ['projects:read', 'projects:write', 'media:read', 'media:write'] }) })
    .then(async r => ({ status: r.status, body: await r.json() }));
  return { sa, s, post };
}

test('link_node_media: a Story Atom refusal comes back with its code and problems, not a generic failure', async t => {
  const { sa, s, post } = await boot(t);
  const m = await readyMedia(s.db, { project_id: PROJECT, owner: users[0] });
  sa.state.reject = { status: 400, body: { error: 'no_style_node', problems: ['the workspace has no media style'] } };
  const r = await post('link_node_media', { project_id: PROJECT, workspace_id: WS, node: WS, media_id: m.media_id, role: 'style_ref', slot: 'style_reference', idempotency_key: 'link-style-detail-1' });
  assert.equal(r.status, 409);
  assert.equal(r.body.code, 'no_style_node');
  assert.match(r.body.message, /no_style_node/);
  assert.deepEqual(r.body.problems, ['the workspace has no media style']);
  assert.notEqual(r.body.error, 'Operation failed; retry or reconnect.');
});

test('a malformed argument names the field at fault', async t => {
  const { s, post } = await boot(t);
  const r = await post('link_node_media', { project_id: PROJECT, workspace_id: WS, node: WS, media_id: 'not-a-media-id', role: 'style_ref', idempotency_key: 'link-style-detail-2' });
  assert.equal(r.status, 400);
  assert.equal(r.body.code, 'invalid_request');
  assert.equal(r.body.field, 'media_id');
  void s;
});
