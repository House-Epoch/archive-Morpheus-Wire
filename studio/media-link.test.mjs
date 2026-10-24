import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { CALL_ALLOW, callAllowed } from './allow.mjs';
import { FORBIDDEN, LINK_ROLES, TOOLS, linkKey, runTool } from './tools.mjs';
import { mediaTools } from './media.mjs';

const P = 'project_julie_opening';
const N = 'node_story_atom_7';
const MEDIA = 'media_' + 'a'.repeat(32);
const TP = 'time_point_0012_02';
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });

// Chat ctx whose morpheus(native, args) records the native name it was given, as the chat tool path calls it.
function chatCtx() {
  const calls = [];
  return {
    calls,
    ctx: {
      person: { id: 'u1' }, project: P, store: null, idempotencyKey: () => 'studio_fixed',
      async sa() { throw new Error('sa must not be called by link'); },
      async morpheus(native, args) { calls.push([native, args]); return ok({ linked: true }); },
    },
  };
}

// A person-scoped MCP stand-in for mediaTools: sdk lists morpheus_* tools, mw lists native ones.
function fakeMcp({ sdkTools = [], mwTools = [] } = {}) {
  const log = [];
  const make = (service, list) => ({ tools: list.map(name => ({ name })), call: async (name, args) => { log.push([service, name, args]); return ok({ service, name }); } });
  const services = { sdk: make('sdk', sdkTools), mw: make('mw', mwTools), sa: make('sa', []) };
  return { log, mcp: async (_person, service) => services[service] };
}

test('linkKey: sha256 of project|node|media|role|time_point, 24 hex chars after link_', () => {
  const key = linkKey(P, N, MEDIA, 'frame', TP);
  const want = 'link_' + createHash('sha256').update([P, N, MEDIA, 'frame', TP].join('|')).digest('hex').slice(0, 24);
  assert.equal(key, want);
  assert.match(key, /^link_[0-9a-f]{24}$/);
});

test('linkKey: same inputs give the same key; any changed field gives a different key; absent time point is empty', () => {
  assert.equal(linkKey(P, N, MEDIA, 'icon', undefined), linkKey(P, N, MEDIA, 'icon', null));
  assert.equal(linkKey(P, N, MEDIA, 'icon'), linkKey(P, N, MEDIA, 'icon', ''));
  assert.equal(linkKey(P, N, MEDIA, 'icon'), linkKey(P, N, MEDIA, 'icon'));
  const base = linkKey(P, N, MEDIA, 'state', TP);
  assert.notEqual(base, linkKey('project_other', N, MEDIA, 'state', TP));
  assert.notEqual(base, linkKey(P, 'node_other', MEDIA, 'state', TP));
  assert.notEqual(base, linkKey(P, N, 'media_' + 'b'.repeat(32), 'state', TP));
  assert.notEqual(base, linkKey(P, N, MEDIA, 'frame', TP));
  assert.notEqual(base, linkKey(P, N, MEDIA, 'state', 'time_point_0013'));
});

test('link: valid input calls link_node_media once with the deterministic key and the project', async () => {
  const { ctx, calls } = chatCtx();
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'icon', label: 'Base look' }));
  assert.equal(r.ok, true);
  assert.equal(calls.length, 1);
  assert.equal(calls[0][0], 'link_node_media');
  assert.deepEqual(calls[0][1], { project_id: P, media_id: MEDIA, node: N, role: 'icon', label: 'Base look', idempotency_key: linkKey(P, N, MEDIA, 'icon', undefined) });
  assert.equal('time_point' in calls[0][1], false, 'absent time point is not sent');
  assert.equal('workspace_id' in calls[0][1], false);
});

test('link: frame needs a time point and sends it; key includes it', async () => {
  const { ctx, calls } = chatCtx();
  const missing = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'frame' }));
  assert.deepEqual(missing, { ok: false, data: { error: 'time_point_required_for_frame' } });
  assert.equal(calls.length, 0, 'nothing is sent when the input is refused');
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'frame', time_point: TP, workspace_id: 'ws_1' }));
  assert.equal(r.ok, true);
  assert.equal(calls[0][1].time_point, TP);
  assert.equal(calls[0][1].workspace_id, 'ws_1');
  assert.equal(calls[0][1].idempotency_key, linkKey(P, N, MEDIA, 'frame', TP));
});

test('link: coded errors for missing media_id, node and role', async () => {
  const { ctx, calls } = chatCtx();
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', node: N, role: 'icon' })), { ok: false, data: { error: 'media_id_required' } });
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, role: 'icon' })), { ok: false, data: { error: 'node_required' } });
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: '   ', role: 'icon' })), { ok: false, data: { error: 'node_required' } });
  assert.deepEqual(await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N })), { ok: false, data: { error: 'role_required' } });
  assert.equal(calls.length, 0);
});

test('link: schema refuses bad media id, time point, role and an empty node', async () => {
  const { ctx, calls } = chatCtx();
  const bad = [
    { action: 'link', media_id: 'media_XYZ', node: N, role: 'icon' },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', time_point: 'tp_1' },
    { action: 'link', media_id: MEDIA, node: N, role: 'state_of_mind' },
    { action: 'link', media_id: MEDIA, node: '', role: 'icon' },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', approve: true },
    { action: 'link', media_id: MEDIA, node: N, role: 'icon', label: 'x'.repeat(121) },
  ];
  for (const args of bad) {
    const r = await runTool(ctx, 'media', JSON.stringify(args));
    assert.equal(r.ok, false, JSON.stringify(args));
    assert.equal(r.data.error, 'invalid_arguments', JSON.stringify(args));
  }
  assert.equal(calls.length, 0);
});

test('link: role enum is exactly the Story Atom media roles from the spec', () => {
  assert.deepEqual(LINK_ROLES, ['reference', 'icon', 'state', 'sheet', 'frame', 'board', 'clip', 'comic_page', 'cover', 'style_ref']);
  const media = TOOLS.find(t => t.name === 'media');
  assert.deepEqual(media.params.properties.role.enum, LINK_ROLES);
  assert.deepEqual(media.params.properties.action.enum, ['list', 'delivery', 'link']);
  assert.match(media.params.properties.role.description, /icon = the node's base picture, shown in its dot \(never a state\)/);
  assert.match(media.params.properties.role.description, /frame = a time point's picture/);
  assert.match(media.description, /never ids/);
});

test('link: project comes from the open project, or fails with project_id_required', async () => {
  const { ctx, calls } = chatCtx();
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'cover' }));
  assert.equal(calls[0][1].project_id, P);
  const none = { ...ctx, project: null };
  const r = await runTool(none, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'cover' }));
  assert.equal(r.ok, false);
  assert.match(r.data.error, /^project_id_required/);
});

test('list and delivery are unchanged: link-only fields are not sent to list_media', async () => {
  const { ctx, calls } = chatCtx();
  await runTool(ctx, 'media', JSON.stringify({ action: 'list', limit: 5 }));
  assert.deepEqual(calls[0], ['list_media', { project_id: P, limit: 5 }]);
  await runTool(ctx, 'media', JSON.stringify({ action: 'delivery', media_id: MEDIA }));
  assert.deepEqual(calls[1], ['get_media_delivery', { project_id: P, media_id: MEDIA }]);
});

test('wiring: chat link goes to the SDK tool morpheus_link_node_media when the SDK lists it', async () => {
  const { mcp, log } = fakeMcp({ sdkTools: ['morpheus_link_node_media'], mwTools: ['link_node_media'] });
  const tools = mediaTools({ id: 'u1' }, mcp);
  const { ctx } = chatCtx();
  ctx.morpheus = (native, args) => tools.call(native, args);
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'sheet' }));
  assert.equal(r.ok, true);
  assert.equal(log.length, 1);
  assert.equal(log[0][0], 'sdk');
  assert.equal(log[0][1], 'morpheus_link_node_media');
  assert.equal(log[0][2].idempotency_key, linkKey(P, N, MEDIA, 'sheet', undefined));
});

test('wiring: falls back to Morpheus Wire native link_node_media when the SDK does not list it', async () => {
  const { mcp, log } = fakeMcp({ sdkTools: [], mwTools: ['link_node_media'] });
  const tools = mediaTools({ id: 'u1' }, mcp);
  const { ctx } = chatCtx();
  ctx.morpheus = (native, args) => tools.call(native, args);
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: N, role: 'icon' }));
  assert.equal(r.ok, true);
  assert.equal(log[0][0], 'mw');
  assert.equal(log[0][1], 'link_node_media');
});

test('allowlist: link_node_media is NOT on the page /studio-api/call route, and is not forbidden on the chat path', () => {
  assert.equal(callAllowed('sdk', 'link_node_media'), false);
  assert.equal(callAllowed('sdk', 'morpheus_link_node_media'), false);
  assert.equal(CALL_ALLOW.sdk.includes('link_node_media'), false);
  assert.equal(FORBIDDEN.has('link_node_media'), false);
  assert.equal(FORBIDDEN.has('morpheus_link_node_media'), false);
});
