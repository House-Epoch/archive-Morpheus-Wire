import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { createHash } from 'node:crypto';
import { users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { verifyOutput } from '../src/core/execution/provider-output.js';
import { replicateImages, REPLICATE_NANO_MODEL, REPLICATE_ZIMAGE_MODEL } from '../src/core/execution/replicate-images.js';
import { approveFrozenWave } from '../src/core/execution/conversation-approval.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { canonicalJson } from '../src/core/press.js';

// generate_all on a freshly enriched story: the Studio's fill-rest step (one free first picture per unpictured cast member and place, linked as
// its base) runs before the references are frozen, and an item the graph cannot yet prepare is named in later, not priced into the wave.
// explore_image keeps its picture per project and key in process memory, so each test uses its own workspace (its own stable keys).
let seq = 0;
const json = (status, body) => new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta?.['mw/payload'] ?? r.structuredContent; };

async function wired(t) {
  const WS = 'workspace_fill' + ++seq;
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    const u = new URL(url);
    calls.push({ method: init.method || 'GET', path: u.pathname, body: typeof init.body === 'string' ? JSON.parse(init.body) : init.body });
    if (init.method === 'POST' && u.pathname.endsWith('/predictions')) return json(201, { id: 'pred' + calls.length + 'abcdefgh', status: 'succeeded', output: ['https://replicate.delivery/x/a.png'] });
    throw Error('unexpected network call ' + u.href);
  };
  const png = await sharp({ create: { width: 800, height: 800, channels: 3, background: '#445566' } }).png().toBuffer();
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token },
    replicate: replicateImages({ REPLICATE_API_TOKEN: 'r8_test' }, fetchImpl),
    fetchOutput: async (_p, url, o) => ({ bytes: png, ...verifyOutput(png, 'image/png', o.expectedKind), source_host: new URL(url).hostname }) });
  t.after(s.close); sa.state.tokens.set(s.token, { user_id: users[0] });
  const posts = () => calls.filter(c => c.method === 'POST');
  sa.state.graph = { style_ref: 'media_style_0001', story_confirmed: true, style_line: 'Oil paint.' };
  sa.state.nodes = new Map([
    ['character_julie', { name: 'Julie', appearance: 'tall, red coat', age: '38', wardrobe: 'red coat' }],
    ['location_bar', { name: 'The Last Light Bar', location: { name: 'The Last Light Bar', description: 'a narrow bar with a jukebox' } }],
    ['prop_key', {}],
  ]);
  sa.require(users[0], PROJECT, WS, [{ node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' }, { node: 'location_bar', slot: 'location_draft', kind: 'location' },
    { node: 'prop_key', slot: 'prop_base', kind: 'prop' }]);
  return { WS, sa, s, posts, call: (n, a) => s.call(n, a, { client: 'chatgpt' }) };
}

test('generate_all explores and links a first picture for each unpictured identity, then freezes only the items that can be prepared', async t => {
  const w = await wired(t);
  const g = ok(await w.call('generate_all', { project_id: PROJECT, workspace_id: w.WS, idempotency_key: 'fillrest-0001' }));
  // Fill-rest: Julie and the bar, free, Z-Image (no input picture), linked as the base (reference, exploration_base).
  assert.deepEqual(g.identities.explored.map(e => [e.node, e.kind, e.role, e.slot, e.model]),
    [['character_julie', 'cast', 'reference', 'exploration_base', REPLICATE_ZIMAGE_MODEL], ['location_bar', 'location', 'reference', 'exploration_base', REPLICATE_ZIMAGE_MODEL]]);
  assert.deepEqual(g.identities.failed, []);
  assert.equal(w.posts().length, 2);
  assert.match(w.posts()[0].body.input.prompt, /Julie, 38 years old, tall, red coat, wearing red coat/);
  const links = (await w.s.repo.media(users[0], 'node_links', { project_id: PROJECT, node: 'character_julie' })).links;
  assert.ok(links.some(l => l.role === 'reference' && l.slot === 'exploration_base' && l.rebase === true && l.is_current !== false));
  // Preflight: the prop has no name or look in the graph, so it is not frozen or priced.
  assert.deepEqual(g.items.map(i => i.node).sort(), ['character_julie', 'location_bar']);
  assert.equal(g.total.items, 2);
  // The wave is named for what it holds: references only here, not the output wave. Images run on Replicate, so the unit is plain credits.
  assert.equal(g.wave, 'references');
  assert.equal(g.unit, 'credits');
  assert.equal(g.total.unit, 'credits');
  const late = g.later.find(l => l.item === 'prop_key:prop_base');
  // Only the subject (name) holds an item back; a missing look is a warning at prepare (owner ruling 2026-11-11).
  assert.deepEqual([late.code, late.route, late.details.route, late.details.missing], ['preset_field_missing', 'prop_base', 'prop_base', ['name']]);
  assert.match(late.reason, /name/);
  assert.equal(g.total.estimate_credits, g.items.reduce((n, i) => n + i.credits, 0));
  // A retry (same key, and a new key) makes no second picture: both nodes are pictured now.
  assert.equal(ok(await w.call('generate_all', { project_id: PROJECT, workspace_id: w.WS, idempotency_key: 'fillrest-0001' })).wave_id, g.wave_id);
  const again = ok(await w.call('generate_all', { project_id: PROJECT, workspace_id: w.WS, idempotency_key: 'fillrest-0002' }));
  assert.deepEqual(again.identities.already_pictured.map(x => x.node), ['character_julie', 'location_bar']);
  assert.equal(again.identities.explored.length, 0);
  assert.equal(w.posts().length, 2, 'no second model run');
});

test('with a readable style reference the first picture is Nano Banana 2.1 with it as input', async t => {
  const w = await wired(t);
  const style = ok(await w.call('explore_image', { project_id: PROJECT, prompt: 'A painted look, one lamp lit.', idempotency_key: 'fillrest-style-1' })).media_id;
  w.sa.state.graph.style_ref = style;
  const g = ok(await w.call('generate_all', { project_id: PROJECT, workspace_id: w.WS, idempotency_key: 'fillrest-0003' }));
  assert.deepEqual(g.identities.explored.map(e => e.model), [REPLICATE_NANO_MODEL, REPLICATE_NANO_MODEL]);
  assert.equal(w.posts().at(-1).body.input.image_input.length, 1);
});

test('when nothing can be prepared, generate_all freezes nothing and names every missing field in later', async t => {
  const w = await wired(t);
  w.sa.require(users[0], PROJECT, w.WS, [{ node: 'prop_key', slot: 'prop_base', kind: 'prop' }]);
  const r = ok(await w.call('generate_all', { project_id: PROJECT, workspace_id: w.WS, idempotency_key: 'fillrest-0004' }));
  assert.equal(r.state, 'nothing_to_make');
  assert.deepEqual(r.later[0].details.missing, ['name']);
  assert.equal((await w.s.db.query('select count(*)::int n from public.mwcp_waves')).rows[0].n, 0);
});

test('a refused preparation carries code, reason, details.route and details.missing', async () => {
  const WS = 'workspace_trailer';
  const CAST = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' });
  const wave = state => ({ project_id: 'project_julie', wave_id: 'wave_' + '1'.repeat(32), workspace_id: WS, wave: 'references', state, version: state === 'approved' ? 2 : 1,
    manifest_hash: 'a'.repeat(64), items: [CAST], jobs: [], estimate_credits: CAST.credits, expires_at: new Date(Date.now() + 3600_000).toISOString() });
  let state = 'pending_approval';
  const tool = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: { prompt: { type: 'string' } } } } } };
  const logs = [];
  const ctx = { owner: 'user_julie_writer', config: {}, replicate: {}, higgsfield: {}, log: e => logs.push(e),
    providers: { list: async () => ({ connections: [] }), session: async (_p, _o, fn) => fn({ tools: async () => [tool] }) },
    storyAtom: { graphFields: async () => ({ style_line: 'Oil paint.' }) },
    repo: { wave: async () => wave(state), approveWave: async () => { state = 'approved'; return wave(state); }, execution: async () => { throw Error('never reached'); }, media: async () => ({ links: [] }) } };
  const w = wave('pending_approval');
  const out = await approveFrozenWave(ctx, { project_id: w.project_id, workspace_id: WS, wave_id: w.wave_id, manifest_hash: w.manifest_hash, expected_version: 1,
    estimate_credits: Number(w.estimate_credits), items_hash: createHash('sha256').update(canonicalJson(w.items)).digest('hex') });
  const r = out.preparation.refused[0];
  assert.deepEqual([r.item, r.error, r.code], [CAST.key, 'preset_field_missing', 'preset_field_missing']);
  // Only the subject is required (owner ruling 2026-11-11); the refusal names the node, the field and how to fill it.
  assert.deepEqual([r.details.route, r.details.node, r.details.missing], ['cast_turnaround', 'character_julie', ['name']]);
  assert.match(r.details.fix, /Write name on character_julie in Story Atom \(story_atom_change\)/);
  assert.match(r.reason, /name/);
  assert.deepEqual(logs.find(e => e.event === 'wave_item_prepare_failed').details, r.details);
});
