import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createProject, createUser } from '../../service/sa/projects.mjs';
import { createNativeMediaBridge } from '../../service/sdk/native-media.mjs';

const descriptor = (name, readOnlyHint) => ({ name, description: 'Native ' + name, inputSchema: { type: 'object', properties: { project_id: { type: 'string' } } }, annotations: { readOnlyHint }, securitySchemes: [{ type: 'oauth2', scopes: ['media:read'] }] });

async function setup(drops) {
  const store = createMemoryStore(), u = await createUser(store, { name: 'Owner' });
  const p = await createProject(store, { owner_id: u.id, name: 'P' });
  const calls = [];
  const fetchImpl = async (_u, init) => {
    const b = JSON.parse(init.body);
    if (b.action === 'catalog') return Response.json({ contract: 'morpheus.native-media/v1', tools: [descriptor('list_node_media', true), descriptor('link_node_media', false)] });
    calls.push(b.name);
    if (calls.length <= drops) throw new TypeError('fetch failed');
    return Response.json({ data: { ok: true }, summary: 'done' });
  };
  const bridge = createNativeMediaBridge({ store, env: { MW_INTERNAL_URL: 'http://mw.internal', SERVICE_TOKEN: 'test_service_token_0123456789' }, fetchImpl });
  return { bridge, calls, who: { user_id: u.id, scopes: ['projects:read', 'projects:write', 'media:read', 'media:write'] }, project_id: p.id };
}

test('a read that loses its connection is tried once more', async () => {
  const s = await setup(1);
  const out = await s.bridge.invoke(s.who, 'morpheus_list_node_media', { project_id: s.project_id });
  assert.equal(out.result.ok, true);
  assert.equal(s.calls.length, 2);
});

test('a read that fails twice reports it, and tries no more', async () => {
  const s = await setup(5);
  await assert.rejects(s.bridge.invoke(s.who, 'morpheus_list_node_media', { project_id: s.project_id }), (e) => e.code === 'MORPHEUS_UNAVAILABLE');
  assert.equal(s.calls.length, 2);
});

test('a write is never retried: the first attempt may have landed', async () => {
  const s = await setup(1);
  await assert.rejects(s.bridge.invoke(s.who, 'morpheus_link_node_media', { project_id: s.project_id }), (e) => e.code === 'MORPHEUS_UNAVAILABLE');
  assert.equal(s.calls.length, 1);
});
