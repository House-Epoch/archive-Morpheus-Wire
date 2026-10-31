import test from 'node:test';
import assert from 'node:assert/strict';
import { readyMedia, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { approvedPortrait } from '../src/core/execution/jobs.js';

// IMAGE-FIRST INPUTS (EJ Q1/Q7): the exploration picture the person picked becomes the node's base, and the cast sheet takes it as
// its person picture. Nothing is generated or paid; the link is handed to Story Atom.
async function wired(t) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const call = s.call; s.call = (name, args) => call(name, args, { client: 'chatgpt' });
  s.callAs = (client, name, args) => call(name, args, { client });
  sa.state.tokens.set(s.token, { user_id: users[0] });
  return { sa, s, ctx: { owner: users[0], repo: s.repo } };
}
const base = { project_id: PROJECT, node: 'character_julie', kind: 'cast', selected_by_person: true };

test('a picked exploration picture becomes the cast member\'s base and the cast sheet\'s person picture', async t => {
  const { sa, s, ctx } = await wired(t);
  const m = await readyMedia(s.db);
  const r = await s.call('import_exploration_image', { ...base, media_id: m.media_id, idempotency_key: 'explore-0001' });
  assert.equal(r.isError, undefined, r.content?.[0]?.text);
  const data = r._meta['mw/payload'];
  assert.deepEqual([data.role, data.slot, data.rebase, data.paid], ['reference', 'exploration_base', true, false]);
  assert.deepEqual(data.links.map(l => [l.node, l.role, l.slot, l.rebase]), [['character_julie', 'reference', 'exploration_base', true]]);
  assert.ok(sa.state.links.some(l => l.media_id === m.media_id && l.node === 'character_julie' && l.rebase === true), 'handed to Story Atom');
  assert.equal(await approvedPortrait(ctx, { project_id: PROJECT, node: 'character_julie' }, { age: 34 }), m.media_id);
});

test('someone who may be under eighteen takes the picture only with the Studio\'s safety look "clean"', async t => {
  const { s, ctx } = await wired(t);
  const m = await readyMedia(s.db);
  await s.callAs('studio', 'import_exploration_image', { ...base, node: 'character_kid', media_id: m.media_id, idempotency_key: 'explore-0002' });
  assert.equal(await approvedPortrait(ctx, { project_id: PROJECT, node: 'character_kid' }, { age: 12 }), null);
  const clean = await readyMedia(s.db);
  const marked = await s.callAs('studio', 'import_exploration_image', { ...base, node: 'character_kid', media_id: clean.media_id, safety: 'clean', idempotency_key: 'explore-0003' });
  assert.equal(marked.isError, undefined, marked.content?.[0]?.text);
  assert.equal(await approvedPortrait(ctx, { project_id: PROJECT, node: 'character_kid' }, { age: 12 }), clean.media_id);
});

test('exactly one of file or media_id, and only a person\'s pick', async t => {
  const { s } = await wired(t);
  const m = await readyMedia(s.db);
  const file = { download_url: 'https://files.oaiusercontent.com/x', file_id: 'file_1' };
  assert.equal((await s.call('import_exploration_image', { ...base, media_id: m.media_id, file, idempotency_key: 'explore-0004' })).isError, true);
  assert.equal((await s.call('import_exploration_image', { ...base, idempotency_key: 'explore-0005' })).isError, true);
  assert.equal((await s.call('import_exploration_image', { ...base, media_id: m.media_id, selected_by_person: false, idempotency_key: 'explore-0006' })).isError, true);
  // A director board or working sheet is refused like link_node_media refuses it.
  const board = await readyMedia(s.db, { key: 'reserve-explore-board' });
  await s.db.query("update public.mwcp_media set metadata=jsonb_build_object('kind','morpheus.director_board/v1') where media_id=$1", [board.media_id]);
  const refused = await s.call('import_exploration_image', { ...base, media_id: board.media_id, idempotency_key: 'explore-0008' });
  assert.equal(refused.isError, true);
  assert.match(refused.content[0].text, /board_internal/);
  const place = await s.call('import_exploration_image', { ...base, node: 'location_kitchen', kind: 'location', media_id: m.media_id, idempotency_key: 'explore-0007' });
  assert.match(place._meta['mw/payload'].uses, /the first location draft \(step 1\) takes it as image 1/);
});

test('safety is honored from the Studio only: every other caller is refused with safety_studio_only and nothing is linked', async t => {
  const { sa, s, ctx } = await wired(t);
  const m = await readyMedia(s.db);
  for (const client of ['chatgpt', 'claude', 'gemini', 'cli']) {
    const refused = await s.callAs(client, 'import_exploration_image', { ...base, node: 'character_kid', media_id: m.media_id, safety: 'clean', idempotency_key: 'explore-safety-' + client });
    assert.equal(refused.isError, true, client);
    assert.match(refused.content[0].text, /safety_studio_only/, client);
  }
  assert.ok(!sa.state.links.some(l => l.node === 'character_kid'), 'a refused call links nothing');
  assert.equal(await approvedPortrait(ctx, { project_id: PROJECT, node: 'character_kid' }, { age: 12 }), null);
  // The same call without safety still works for an outside host, and the link carries no safety mark.
  const ok = await s.callAs('claude', 'import_exploration_image', { ...base, node: 'character_kid', media_id: m.media_id, idempotency_key: 'explore-safety-ok' });
  assert.equal(ok.isError, undefined, ok.content?.[0]?.text);
  assert.equal(await approvedPortrait(ctx, { project_id: PROJECT, node: 'character_kid' }, { age: 12 }), null, 'unmarked picture is still not a minor base');
});

test('safety is in the Studio schema only: gone from the claude, chatgpt and native catalogs', async () => {
  const { negotiate } = await import('../src/core/router.js');
  const { toolByName, descriptor } = await import('../src/core/tools/index.js');
  const { nativeMediaCatalog } = await import('../src/core/native-media.js');
  const { mcpService, sdkService } = await import('./stack.js');
  const scopes = ['projects:read', 'projects:write', 'media:read', 'media:write'];
  const tool = toolByName('import_exploration_image');
  const props = profile => Object.keys(descriptor(tool, profile).inputSchema.properties);
  assert.ok(props(negotiate({ clientInfo: { name: 'morpheuswire-studio' }, capabilities: {}, scopes, service: mcpService })).includes('safety'));
  for (const name of ['claude', 'openai-mcp']) assert.ok(!props(negotiate({ clientInfo: { name }, capabilities: {}, scopes, service: sdkService })).includes('safety'), name);
  const native = nativeMediaCatalog(scopes).tools.find(t => t.name === 'import_exploration_image');
  assert.ok(native.inputSchema.properties.node && !native.inputSchema.properties.safety);
  assert.doesNotMatch(descriptor(tool, negotiate({ clientInfo: { name: 'claude' }, capabilities: {}, scopes, service: sdkService })).description, /safety/i);
});

test('the safety mark cannot be written through link_node_media or run_link_media by an outside host either', async t => {
  const { s, ctx } = await wired(t);
  const m = await readyMedia(s.db);
  const link = { project_id: PROJECT, node: 'character_kid', media_id: m.media_id, role: 'reference', rebase: true, association_meta: { safety: 'clean' } };
  for (const client of ['chatgpt', 'claude']) {
    const one = await s.callAs(client, 'link_node_media', { ...link, idempotency_key: 'link-safety-' + client });
    assert.equal(one.isError, true, client);
    assert.match(one.content[0].text, /safety_studio_only/, client);
  }
  const batch = await s.callAs('gemini', 'run_link_media', { project_id: PROJECT, idempotency_key: 'link-batch-0001', links: [{ node: 'character_kid', media_id: m.media_id, role: 'reference', rebase: true, association_meta: { safety: 'clean' } }] });
  assert.equal(batch.isError, true);
  assert.equal(await approvedPortrait(ctx, { project_id: PROJECT, node: 'character_kid' }, { age: 12 }), null);
  // Without the mark the same link is fine, and the Studio may carry the mark.
  const plain = await s.callAs('claude', 'link_node_media', { ...link, association_meta: {}, idempotency_key: 'link-plain-0001' });
  assert.equal(plain.isError, undefined, plain.content?.[0]?.text);
  const studio = await s.callAs('studio', 'link_node_media', { ...link, idempotency_key: 'link-studio-0001' });
  assert.equal(studio.isError, undefined, studio.content?.[0]?.text);
  assert.equal(await approvedPortrait(ctx, { project_id: PROJECT, node: 'character_kid' }, { age: 12 }), m.media_id);
});
