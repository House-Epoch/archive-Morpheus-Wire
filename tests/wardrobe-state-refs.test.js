import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { replicateImages } from '../src/core/execution/replicate-images.js';
import { buildOrder, priceSlot } from '../src/core/execution/waves.js';
import { executionTools } from '../src/core/tools/execution.js';
import { requeueWaiting } from '../src/core/queue.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';

// Every outfit, the main one included, is a wardrobe state reference: an edit of the wearer's cast_turnaround sheet. The wearer's sheet is
// prepared first, a wardrobe item with no sheet to edit waits for it, and its result is linked as role state, slot wardrobe on the outfit.
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta?.['mw/payload'] ?? r.structuredContent; };
let seq = 0;

// ---------------------------------------------------------------- 1. the build order
test('buildOrder: inside a stage identity items come first, items with a parent or of_node follow, each group in its original order; later stages after', () => {
  const wardrobeA = { key: 'wardrobe_a:wardrobe', node: 'wardrobe_a', route: 'wardrobe', parent: 'character_a', stage: 1 };
  const sheetA = { key: 'character_a:cast_turnaround', node: 'character_a', route: 'cast_turnaround', stage: 1 };
  const icon = { key: 'location_bar:location_icon', node: 'location_bar', route: 'location_icon', stage: 1 };
  const wardrobeB = { key: 'wardrobe_b:wardrobe', node: 'wardrobe_b', route: 'wardrobe', parent: 'character_b', stage: 1 };
  const board = { key: 'time_point_0001:storyboard', node: 'time_point_0001', route: 'storyboard', stage: 3 };
  const input = [wardrobeA, sheetA, icon, wardrobeB, board];
  assert.deepEqual(buildOrder(input).map(i => i.key), [sheetA.key, icon.key, wardrobeA.key, wardrobeB.key, board.key]);
  assert.deepEqual(input.map(i => i.key), [wardrobeA.key, sheetA.key, icon.key, wardrobeB.key, board.key], 'the input list is not reordered in place');
  // An item naming of_node (a confirmed state) is also a dependent item.
  const state = { key: 'state_a:cast_state', node: 'state_a', route: 'cast_state', of_node: 'character_a', stage: 1 };
  assert.deepEqual(buildOrder([state, sheetA]).map(i => i.key), [sheetA.key, state.key]);
});

// ---------------------------------------------------------------- 2. generate the rest
async function wired(t) {
  const WS = 'workspace_wardrobe' + ++seq;
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url);
    calls.push({ method: init.method || 'GET', path: u.pathname });
    if (init.method === 'POST' && u.pathname.endsWith('/predictions')) return json(201, { id: 'pred' + calls.length + 'abcdefgh', status: 'succeeded', output: ['https://replicate.delivery/x/a.png'] });
    throw Error('unexpected network call ' + u.href);
  };
  const png = await sharp({ create: { width: 800, height: 800, channels: 3, background: '#445566' } }).png().toBuffer();
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token },
    replicate: replicateImages({ REPLICATE_API_TOKEN: 'r8_test' }, fetchImpl),
    fetchOutput: async (_p, url, o) => ({ bytes: png, ...verifyOutput(png, 'image/png', o.expectedKind), source_host: new URL(url).hostname }) });
  t.after(s.close); sa.state.tokens.set(s.token, { user_id: users[0] });
  sa.state.graph = { style_ref: 'media_style_0001', story_confirmed: true, style_line: 'Oil paint.' };
  sa.state.nodes = new Map([
    ['character_julie', { name: 'Julie', appearance: 'tall, red coat', age: '38', wardrobe: 'red coat' }],
    ['location_bar', { name: 'The Last Light Bar', location: { name: 'The Last Light Bar', description: 'a narrow bar with a jukebox' } }],
    ['wardrobe_red_coat', { name: 'Julie', wardrobe: 'red coat' }],
    ['wardrobe_rain_cape', { name: 'Julie', wardrobe: 'rain cape' }],
  ]);
  return { WS, sa, s, call: (n, a) => s.call(n, a, { client: 'chatgpt' }) };
}

test('generate_all freezes every outfit as a wardrobe item after its wearer\'s cast_turnaround, and makes no first picture for an outfit', async t => {
  const w = await wired(t);
  // Story Atom lists the wardrobe items FIRST (main outfit and a second one), then the wearer's sheet and the place.
  w.sa.require(users[0], PROJECT, w.WS, [
    { node: 'wardrobe_red_coat', slot: 'wardrobe', kind: 'reference', route: 'wardrobe', parent: 'character_julie' },
    { node: 'wardrobe_rain_cape', slot: 'wardrobe', kind: 'reference', route: 'wardrobe', parent: 'character_julie' },
    { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' },
    { node: 'location_bar', slot: 'location_draft', kind: 'location' },
  ]);
  const g = ok(await w.call('generate_all', { project_id: PROJECT, workspace_id: w.WS, idempotency_key: 'wardrobe-refs-0001' }));
  const keys = g.items.map(i => i.key);
  const wardrobe = g.items.filter(i => i.route === 'wardrobe');
  assert.deepEqual(wardrobe.map(i => i.node).sort(), ['wardrobe_rain_cape', 'wardrobe_red_coat']);
  assert.ok(wardrobe.every(i => i.parent === 'character_julie' && i.slot === 'wardrobe'), JSON.stringify(wardrobe));
  const sheetAt = keys.indexOf('character_julie:cast_turnaround');
  assert.ok(sheetAt >= 0, 'the wearer\'s cast_turnaround is in the wave');
  for (const item of wardrobe) assert.ok(keys.indexOf(item.key) > sheetAt, item.key + ' comes after the wearer\'s cast_turnaround: ' + keys.join(', '));
  // The wardrobe items keep Story Atom's relative order among themselves.
  assert.deepEqual(wardrobe.map(i => i.node), ['wardrobe_red_coat', 'wardrobe_rain_cape']);
  // Fill-rest pictured only the person and the place, never an outfit.
  assert.deepEqual(g.identities.explored.map(e => e.node), ['character_julie', 'location_bar']);
  assert.ok(![...g.identities.explored, ...g.identities.failed, ...g.identities.already_pictured].some(e => String(e.node).startsWith('wardrobe_')));
});

// ---------------------------------------------------------------- 3. preparing a wardrobe item
const OWNER = 'user_julie_writer';
const WS = 'workspace_trailer';
const WAVE = 'wave_' + '2'.repeat(32);
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const TEMPLATE = media('t'), SHEET = media('c');
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
const OUTFIT = priceSlot(WS, { node: 'wardrobe_red_coat', slot: 'wardrobe', kind: 'reference', route: 'wardrobe', parent: 'character_julie' });
const prepareTool = executionTools.find(t => t.name === 'prepare_wave_item');

function harness() {
  const h = { byKey: new Map(), byId: new Map(), prepared: [], links: { character_julie: [] }, submitted: 0 };
  h.ctx = {
    owner: OWNER, config: { executionEnabled: true },
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (_p, _o, fn) => fn({ tools: async () => [TOOL], call: async () => { h.submitted++; throw new Error('never called'); } }) },
    repo: {
      wave: async (_o, action) => {
        if (action !== 'read') throw new Error('unexpected ' + action);
        return { wave_id: WAVE, workspace_id: WS, wave: 'references', state: 'approved', version: 1, items: [OUTFIT], jobs: [], estimate_credits: OUTFIT.credits };
      },
      execution: async (_o, action, p) => {
        if (action === 'read') return h.byId.get(p.job_id);
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        const same = h.byKey.get(p.idempotency_key);
        if (same) return same;
        const job = { job_id: 'job_' + (h.byKey.size + 1), project_id: p.project_id, state: 'prepared', version: 1, wave_id: p.wave_id, item_key: p.item_key, spec: p.spec, outputs: [], inputs_bound: [] };
        h.byKey.set(p.idempotency_key, job); h.byId.set(job.job_id, job);
        return job;
      },
      media: async (_o, action, p) => {
        if (action === 'node_links') return { links: h.links[p.node] ?? [] };
        if (action === 'reserve_media_upload') return { media_id: TEMPLATE, status: 'pending', object_path: 'tpl/' + TEMPLATE };
        if (action === 'finalize_media_upload') return { media_id: p.media_id, status: 'ready' };
        if (action === 'media_capability') return p.media_id === TEMPLATE ? { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 } : { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async () => ({ name: 'Julie', wardrobe: 'red coat', style_line: 'Oil paint.', style_ref: media('s'), story_confirmed: true }) },
  };
  return h;
}
const prepare = (h, key) => prepareTool.run(h.ctx, prepareTool.input.parse({ project_id: PROJECT, wave_id: WAVE, item: OUTFIT.key, idempotency_key: key, provider: 'higgsfield' }));

test('a wardrobe item waits for its wearer\'s cast_turnaround; once it exists the re-prepared job edits exactly that sheet and links as state/wardrobe', async () => {
  const h = harness();
  assert.deepEqual([OUTFIT.route, OUTFIT.parent, OUTFIT.node], ['wardrobe', 'character_julie', 'wardrobe_red_coat']);
  const first = await prepare(h, 'wardrobe-prepare-0001');
  assert.equal(first.data.state, 'waiting_parent');
  assert.deepEqual(first.data.waiting_parent, [{ step: 'identity', node: 'character_julie', slot: 'cast_turnaround' }]);
  assert.equal(h.prepared.at(-1).spec.inputs, undefined, 'a waiting job carries no inputs');
  // A stale sheet is not a sheet: the item still waits.
  h.links.character_julie.push({ slot: 'cast_turnaround', role: 'sheet', media_id: media('e'), is_stale: true });
  assert.equal((await prepare(h, 'wardrobe-prepare-0002')).data.state, 'waiting_parent');
  // The queue does not re-prepare while the parent is missing.
  assert.deepEqual(await requeueWaiting(h.ctx, { job_id: first.data.job_id, project_id: PROJECT, version: 1 }), { waiting: 'identity of character_julie' });
  const before = h.prepared.length;
  // The wearer's sheet is linked: the queue re-prepares the waiting item (new key) and the job takes exactly that media as its one input.
  h.links.character_julie.push({ slot: 'cast_turnaround', role: 'sheet', media_id: SHEET, is_stale: false });
  const re = await requeueWaiting(h.ctx, { job_id: first.data.job_id, project_id: PROJECT, version: 1 });
  assert.equal(re.state, 'prepared', JSON.stringify(re));
  assert.equal(h.prepared.length, before + 1);
  const spec = h.prepared.at(-1).spec;
  assert.equal(spec.waiting_parent, undefined);
  // Image 1 is the wearer's sheet; the STYLE REFERENCE rides as the last image (owner ruling 2026-11-11), said in one prompt line.
  assert.deepEqual(spec.inputs[0], { role: 'image_references', media_id: SHEET, node: 'character_julie' });
  assert.equal(spec.inputs.length, 2);
  assert.match(spec.arguments.params.prompt, /Image 2 is the STYLE REFERENCE/);
  assert.deepEqual(spec.arguments.params.medias[0], { role: 'image_references', value: SHEET });
  assert.equal(spec.route, 'wardrobe');
  assert.deepEqual([spec.association.node, spec.association.role, spec.association.slot], ['wardrobe_red_coat', 'state', 'wardrobe']);
  assert.equal(h.submitted, 0);
});
