// Director boards are shown (owner decision 2026-11-11: "director boards should be shown, so it's ok, there's no point of hiding it").
// The Studio chat and outside agents read the same SHOW line (shared contract): every picture, storyboard frame, director board and clip
// as it is made, with the final clip prompt. Morpheus Wire links each board it composes; the chat never links one by hand.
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
const MEDIA = 'media_' + 'a'.repeat(32);
const ok = data => ({ structuredContent: data, content: [{ type: 'text', text: JSON.stringify(data) }] });

test('chat: the link role enum has no board (Morpheus Wire links the boards it composes), and a hand link is refused before any call', async () => {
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

test('chat: the wave tool composes a director board on request; the wave enum is unchanged', () => {
  const wave = TOOLS.find(t => t.name === 'wave');
  assert.deepEqual(wave.params.properties.wave.enum, ['references', 'cover', 'storyboards', 'output', 'rebuild']);
  assert.ok(wave.params.properties.action.enum.includes('compose_board'));
});

test('chat and outside agents say the same thing: every picture, frame, director board and clip is shown, with the final clip prompt', () => {
  const SHOW = 'SHOW: every picture, storyboard frame, director board and clip as it is made, with the final clip prompt.';
  assert.ok(SHARED_CONTRACT.includes(SHOW), 'the shared contract carries the SHOW line');
  const prompt = SYSTEM('P', ['story-atom']);
  assert.ok(prompt.includes(SHOW), 'the Studio chat carries it word for word');
  assert.doesNotMatch(prompt, /internal frame sheets|never (show|name) .*board|board is internal/i);
  for (const rel of ['studio/chat.mjs', 'studio/chat-instructions.mjs', 'studio/tools.mjs']) assert.doesNotMatch(read(rel), /INTERNAL ONLY|board is internal|internal only, so the chat never/i, rel);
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

test('approval: the frames wave is titled storyboard frames, and a wave card shows text only (no image)', () => {
  const approval = read('src/WaveApproval.tsx');
  assert.match(approval, /frames: 'Storyboard frames'/);
  const spend = read('src/studio/SpendCards.tsx');
  const wave = spend.slice(spend.indexOf('export function WaveCard'), spend.indexOf('type ImageView'));
  assert.ok(wave.length > 500, 'wave card was read');
  assert.equal(wave.includes('<img'), false);
});

test('listing: the ChatGPT plugin copy names storyboard frames', () => {
  const manifest = read('plugin-submission/plugin.json');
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
