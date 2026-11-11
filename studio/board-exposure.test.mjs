// The composed director board is INTERNAL ONLY. Users see individual frames as a storyboard. These tests pin the removed
// exposure: no chat tool offers or links a board, no media route or listing serves one, and no approval card or
// plugin listing names one. The frame review flow stays (frames, storyboard frames, storyboards wave).
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { LINK_ROLES, TOOLS, runTool } from './tools.mjs';
import { workspaceMedia } from './media.mjs';
import { SHARED_CONTRACT, SYSTEM } from './chat-instructions.mjs';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = rel => readFileSync(path.join(ROOT, rel), 'utf8');
// Director / board wording, as a user or an agent would read it. "storyboard" and "directory" do not match.
const BOARD = /\bdirector\b|\bboards?\b/i;
const MEDIA = 'media_' + 'a'.repeat(32);
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });

test('chat: the link role enum has no board, and a board link is refused before any call', async () => {
  assert.equal(LINK_ROLES.includes('board'), false);
  assert.equal(LINK_ROLES.includes('frame'), true, 'frames stay linkable');
  const calls = [];
  const ctx = { person: { id: 'u1' }, project: 'project_julie_opening', store: null, idempotencyKey: () => 'k',
    async sa() { throw new Error('sa must not be called'); }, async morpheus(native, args) { calls.push([native, args]); return ok({}); } };
  const r = await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'node_story_atom_7', role: 'board' }));
  assert.equal(r.ok, false);
  assert.equal(r.data.error, 'invalid_arguments');
  assert.equal(calls.length, 0);
});

test('chat: no tool description, role help or wave enum names a director board', () => {
  const text = JSON.stringify(TOOLS);
  assert.equal(BOARD.test(text), false, text.match(BOARD)?.[0]);
  const wave = TOOLS.find(t => t.name === 'wave');
  assert.deepEqual(wave.params.properties.wave.enum, ['references', 'cover', 'storyboards', 'output', 'rebuild']);
});

test('chat: the system prompt and the server speak of storyboard frames, never a board', () => {
  // chat-12 (Nik, 2026-11-11): the agent IS the person's co-director — a role, in the role line only.
  // What stays banned in these files is the composed board artifact (a director board, a board link/route).
  const BOARD_ARTIFACT = /\bdirector board\b|\bboards?\b/i;
  for (const rel of ['studio/chat.mjs', 'studio/chat-instructions.mjs', 'studio/server.mjs']) {
    assert.equal(BOARD_ARTIFACT.test(read(rel)), false, rel + ': ' + read(rel).match(BOARD_ARTIFACT)?.[0]);
  }
  // chat-14 (Nik, D1 + D5, deliberate): the one shared contract (studio/shared-contract.md, word for word what outside agents read) names the
  // board as the unit a clip is made from, and the director board step. That file is the only source of the word in the prompt.
  const prompt = SYSTEM('P', ['story-atom']);
  assert.equal(BOARD_ARTIFACT.test(prompt.replace(SHARED_CONTRACT, '')), false, 'board appears only inside the shared contract');
  // TASK-215: the shape is asked with its workspace (one per output and shape), never guessed.
  assert.match(read('studio/chat-instructions.mjs'), /ask the shape unless said/);
});

test('media: a board link is never listed as clips, audio or pages', async () => {
  const links = [{ media_id: MEDIA, role: 'board', workspace_id: 'ws_1', slot: 1, time_point: 'time_point_0001' }];
  const tools = {
    async sa(name) { return name === 'story_atom_workspace' ? ok({ workspaces: [{ id: 'ws_1', name: 'Main', time_points: ['time_point_0001'] }] }) : ok({}); },
    async call(name) {
      if (name === 'list_media') return ok({ media: [{ media_id: MEDIA, status: 'ready', mime_type: 'image/png' }] });
      if (name === 'list_node_media') return ok({ links });
      if (name === 'get_workspace_audio') return ok({});
      throw new Error('unexpected ' + name);
    },
  };
  const out = await workspaceMedia(tools, 'project_julie_opening', 'ws_1');
  assert.deepEqual(out.clips, []);
  assert.deepEqual(out.audio, []);
  assert.deepEqual(out.pages, []);
});

test('server: no route path names a board, so no route serves one', () => {
  const routes = read('studio/server.mjs').split('\n').filter(l => /^app\.(get|post|put|patch|delete|use)\(/.test(l));
  assert.ok(routes.length > 20, 'route list was read');
  assert.deepEqual(routes.filter(l => BOARD.test(l)), []);
});

test('approval: the frames wave is titled storyboard frames, and a wave card shows text only (no image)', () => {
  const approval = read('src/WaveApproval.tsx');
  assert.match(approval, /frames: 'Storyboard frames'/);
  assert.equal(BOARD.test(approval), false, approval.match(BOARD)?.[0]);
  const spend = read('src/studio/SpendCards.tsx');
  const wave = spend.slice(spend.indexOf('export function WaveCard'), spend.indexOf('type ImageView'));
  assert.ok(wave.length > 500, 'wave card was read');
  assert.equal(wave.includes('<img'), false);
  assert.equal(BOARD.test(spend), false, spend.match(BOARD)?.[0]);
});

test('listing: the ChatGPT plugin copy names storyboard frames, not boards', () => {
  const manifest = read('plugin-submission/plugin.json');
  assert.equal(BOARD.test(manifest), false, manifest.match(BOARD)?.[0]);
  assert.match(manifest, /storyboard frames/);
});

test('a reference linked to a story record by id is its base (rebase), like one linked by name; a frame or icon is not', async () => {
  const calls = [];
  const ctx = { person: { id: 'u1' }, project: 'project_x', store: null, idempotencyKey: () => 'k', describePicture: async () => null,
    async sa(name) { return ok(name === 'story_atom_node' ? { node: { id: 'location_bakery', kind: 'locations', fields: {} } } : {}); },
    async morpheus(native, args) { calls.push([native, args]); return ok({}); } };
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'location_bakery', role: 'reference' }));
  await runTool(ctx, 'media', JSON.stringify({ action: 'link', media_id: MEDIA, node: 'location_bakery', role: 'icon' }));
  const links = calls.filter(c => c[0] === 'link_node_media').map(c => c[1].rebase);
  assert.deepEqual(links, [true, undefined]);
});

test('the moments the person names go to Morpheus Wire exactly as given: no board mapping, no estimate call', async () => {
  const calls = [];
  const items = [{ key: 'time_point_0001:storyboard:time_point_0001' }, { key: 'time_point_0004:storyboard:time_point_0004' }];
  const ctx = { person: { id: 'u1' }, project: 'project_x', store: null, idempotencyKey: () => 'k',
    async sa() { return ok({}); }, async morpheus(native, args) { calls.push([native, args]); return ok({ items: args.include ? items.filter(i => args.include.some(p => i.key.startsWith(p))) : items }); } };
  await runTool(ctx, 'wave', JSON.stringify({ action: 'request_approval', wave: 'storyboards', workspace_id: 'workspace_x', include: ['time_point_0001', 'time_point_0003', 'time_point_0005'] }));
  assert.equal(calls.some(c => c[0] === 'estimate_wave'), false);
  const req = calls.filter(c => c[0] === 'request_wave_approval').at(-1)[1];
  assert.equal(req.wave, 'storyboards');
  assert.deepEqual(req.include, ['time_point_0001', 'time_point_0003', 'time_point_0005']);
});
