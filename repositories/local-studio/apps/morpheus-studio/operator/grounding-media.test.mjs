// Grounding media in the Studio tools: the media tool's ground action (role board, grounding slots only) and the wave tool's grounding_video.
import test from 'node:test';
import assert from 'node:assert/strict';
import { GROUNDING_SLOTS, LINK_ROLES, TOOLS, linkKey, runTool } from './tools.mjs';

const P = 'project_julie_opening';
const M = 'media_' + 'a'.repeat(32);
const BOARD = 'time_point_0001';
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });
function ctxWith() {
  const calls = [];
  return { calls, ctx: { person: { id: 'u1' }, project: P, store: null, idempotencyKey: () => 'k',
    async sa() { return ok({}); }, async morpheus(native, args) { calls.push([native, args]); return ok({ linked: true }); } } };
}
const run = (ctx, name, args) => runTool(ctx, name, JSON.stringify(args));

test("'board' stays out of the general link roles; only the ground action writes it", async () => {
  assert.equal(LINK_ROLES.includes('board'), false);
  const { ctx, calls } = ctxWith();
  const r = await run(ctx, 'media', { action: 'link', media_id: M, node: 'house', role: 'board' });
  assert.equal(r.ok, false);
  assert.equal(calls.length, 0);
});

test('ground: links role board to the slot with a keyed write; a repeat has the same key', async () => {
  const { ctx, calls } = ctxWith();
  for (let i = 0; i < 2; i++) assert.equal((await run(ctx, 'media', { action: 'ground', media_id: M, node: 'house', slot: 'grounding_left' })).ok, true);
  assert.equal(calls[0][0], 'link_node_media');
  assert.deepEqual(calls[0][1], { project_id: P, media_id: M, node: 'house', role: 'board', slot: 'grounding_left', idempotency_key: linkKey(P, 'house', M, 'board:grounding_left') });
  assert.deepEqual(calls[0], calls[1]);
});

test('ground: slot and node kind must match, and the slot list is only the grounding slots', async () => {
  assert.deepEqual(GROUNDING_SLOTS, ['grounding_top_down', 'grounding_left', 'grounding_right', 'grounding_frame', 'grounding_media']);
  const { ctx, calls } = ctxWith();
  for (const a of [
    { slot: 'grounding_frame', node: 'house' }, { slot: 'grounding_media', node: 'house' }, { slot: 'grounding_left', node: BOARD },
    { slot: 'icon', node: 'house' }, { node: 'house' },
  ]) assert.equal((await run(ctx, 'media', { action: 'ground', media_id: M, ...a })).ok, false);
  assert.equal(calls.length, 0);
});

test('media and wave schemas carry the SpatialLang sentence on the grounding fields', () => {
  const s = 'Grounding media, e.g. from SpatialLang, if applicable.';
  const media = TOOLS.find(t => t.name === 'media'), wave = TOOLS.find(t => t.name === 'wave');
  assert.ok(media.description.includes(s));
  assert.ok(media.params.properties.slot.description.includes(s));
  assert.doesNotMatch(JSON.stringify(TOOLS), /director|\bboard\b/i);
  assert.ok(wave.params.properties.grounding_video.description.includes(s));
  assert.equal((wave.params.required ?? []).includes('grounding_video'), false);
});

test('wave output with grounding_video links the board slot before the approval request', async () => {
  const { ctx, calls } = ctxWith();
  const r = await run(ctx, 'wave', { action: 'request_approval', wave: 'output', workspace_id: 'workspace_x', grounding_video: { time_point: BOARD, media_id: M } });
  assert.equal(r.ok, true, JSON.stringify(r));
  const names = calls.map(c => c[0]);
  assert.ok(names.indexOf('link_node_media') >= 0 && names.indexOf('link_node_media') < names.indexOf('request_wave_approval'));
  const link = calls.find(c => c[0] === 'link_node_media')[1];
  assert.deepEqual([link.node, link.role, link.slot, link.media_id], [BOARD, 'board', 'grounding_media', M]);
  assert.equal('grounding_video' in calls.find(c => c[0] === 'request_wave_approval')[1], false);
});

test('wave output without grounding_video makes no link call; a non-output wave refuses grounding_video', async () => {
  const a = ctxWith();
  await run(a.ctx, 'wave', { action: 'request_approval', wave: 'output', workspace_id: 'workspace_x' });
  assert.equal(a.calls.some(c => c[0] === 'link_node_media'), false);
  const b = ctxWith();
  const r = await run(b.ctx, 'wave', { action: 'request_approval', wave: 'storyboards', workspace_id: 'workspace_x', grounding_video: { time_point: BOARD, media_id: M } });
  assert.equal(r.ok, false);
  assert.equal(b.calls.some(c => c[0] === 'link_node_media'), false);
});
