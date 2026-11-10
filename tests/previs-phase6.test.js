// Phase 6 — previs as a graph-derived skill. A location's 3D world is a derived cache of its graph slice: it is built
// from the graph, stamped with the fingerprint of the slice it was built from, and built again (the old one retired)
// when the graph changes; scenes staged in it follow. A staged scene's depth pass is stored as each frame's outline
// reference. The staging loops' round caps are workflow parameters with small defaults.
import assert from 'node:assert/strict';
import test from 'node:test';
import sharp from 'sharp';
import { ensureLocationWorld, spatialRounds, WORLD_SLOTS } from '../src/core/execution/spatial-world.js';
import { ensureBoardScene, sceneShots } from '../src/core/execution/spatial-scene.js';
import { presetPrompt } from '../src/core/prompts/route-prompts.js';

// 16:9, like every real render: a square picture would be off-shape and the world would be shot again.
const png = await sharp({ create: { width: 16, height: 9, channels: 3, background: '#445566' } }).png().toBuffer();
const clean = '• Lint Status: 0 Errors, 0 Warnings';
const worldJsx = '```jsx\n<Scope />\n```';
const sceneJsx = '```jsx\n<Scene id="scene_1" />\n```';
const ids = { project_id: 'project_a', workspace_id: 'workspace_a' };
const node = 'location_a';
const scope = '/world/' + node;

function engine() {
  const calls = [];
  const client = {
    calls, created: 0,
    create: async () => { client.created++; return 'job_' + client.created; },
    remove: async () => {},
    bundle: async () => ({ version: 1, scopes: { [scope]: { w: 10, d: 8, stickers: [] } } }),
    files: async (_j, prefix) => [{ path: `${prefix}shot.png` }, { path: `${prefix}shot_clean.png` }, { path: `${prefix}legend.txt` }],
    file: async (_j, rel) => {
      if (rel.endsWith('legend.txt')) return { bytes: Buffer.from('A001 = Table') };
      if (rel.endsWith('tags.json')) return { bytes: Buffer.from(JSON.stringify({ frames: [{ codes: ['A001'] }, { codes: ['A001'] }] })) };
      return { bytes: png };
    },
    tool: async (_j, name, args) => {
      calls.push({ name, args });
      if (name === 'spatial_guide') return { text: `guide ${args.topic}` };
      if (name === 'spatial_apply') return { text: clean, images: [] };
      if (name === 'spatial_open') return { text: 'the built place' };
      if (name === 'spatial_scene_snapshots') return { text: 'A001 = Table', images: [] };
      return { text: 'ok', images: [] };
    },
  };
  return client;
}
function fakeLuna(replies) {
  const seen = [];
  return {
    seen,
    write: async ({ content }) => {
      seen.push(content);
      const text = replies.shift();
      if (text === undefined) throw new Error('luna asked too many times');
      return { text, id: `r${seen.length}` };
    },
  };
}

// A hand-rolled service ctx in the custom-spatial tests' idiom: in-memory links and media bytes, a mutable graph.
function context({ client, luna, place }) {
  const links = [];
  const bytes = new Map();
  let minted = 0, clock = 0;
  const state = { place };
  const ctx = {
    owner: 'user_a', links, spatial: client, worldWriter: luna, worldProjects: null,
    config: { serviceToken: 'x'.repeat(40) },
    repo: {
      media: async (_o, action, p) => {
        if (action === 'node_links') return { links: links.filter((l) => l.node === p.node) };
        if (action === 'derived_reserve') { minted++; return { media_id: `media_${minted}`, object_path: `o/${minted}` }; }
        if (action === 'derive_finalize') return {};
        if (action === 'media_capability') return { status: 'ready', object_path: 'o/' + String(p.media_id).replace('media_', '') };
        if (action === 'node_link') { const row = { ...p, is_stale: false, created_at: ++clock }; links.push(row); return { links: [] }; }
        if (action === 'mark_stale') { for (const it of p.items) for (const l of links) if (l.node === it.node && l.media_id === it.media_id) l.is_stale = true; return {}; }
        throw new Error('unexpected ' + action);
      },
      store: async (object_path, data) => { bytes.set(object_path, Buffer.from(data)); },
      download: async (object_path) => bytes.get(object_path) ?? bytes.get('o/' + String(object_path).replace('media_', '')),
    },
    storyAtom: {
      graphFields: async () => ({ location: state.place }),
      raiseFlag: async () => {},
      boardInputs: async () => board,
    },
  };
  return { ctx, state, links };
}
const board = { node: 'board_a', location: { node }, cast: [{ node: 'character_a', name: 'Ann' }],
  time_points: [{ time_point: 'time_point_0001', action: 'One' }, { time_point: 'time_point_0002', action: 'Two' }] };const topOf = (links) => links.find((l) => l.node === node && l.slot === WORLD_SLOTS.top && !l.is_stale);

test('the round caps are workflow parameters with small defaults', () => {
  assert.deepEqual(spatialRounds({}), { world: 8, scene: 5 });
  assert.deepEqual(spatialRounds({ SPATIAL_WORLD_ROUNDS: '3', SPATIAL_SCENE_ROUNDS: '2' }), { world: 3, scene: 2 });
  assert.deepEqual(spatialRounds({ SPATIAL_WORLD_ROUNDS: 'junk' }), { world: 8, scene: 5 });
});

test('a world is built from the graph, stamped with its slice fingerprint, and reused while the graph stands', async () => {
  const client = engine();
  const luna = fakeLuna([worldJsx, 'DONE']);
  const { ctx, links } = context({ client, luna, place: { name: 'A room', contents: ['a table'] } });
  await ensureLocationWorld(ctx, { ...ids, node });
  const top = topOf(links);
  assert.ok(top, 'the world shots are linked on the location');
  assert.ok(links.some((l) => l.node === node && l.slot === WORLD_SLOTS.bundle && !l.is_stale), 'the world bundle is stored');
  assert.equal(typeof top.association_meta.graph_basis, 'string', 'the stored world carries its graph fingerprint');
  assert.ok(top.association_meta.graph_basis.length >= 16);
  await ensureLocationWorld(ctx, { ...ids, node });
  assert.equal(client.created, 1, 'the same graph builds nothing again');
});

test('a graph change retires the world and builds it again from the new slice; the scene follows', async () => {
  const client = engine();
  const luna = fakeLuna([worldJsx, 'DONE', sceneJsx, 'DONE', worldJsx, 'DONE', sceneJsx, 'DONE']);
  const { ctx, state, links } = context({ client, luna, place: { name: 'A room', contents: ['a table'] } });
  await ensureBoardScene(ctx, { ...ids, bi: board });
  const firstBasis = topOf(links).association_meta.graph_basis;
  const firstWorldMedia = links.filter((l) => l.node === node).map((l) => l.media_id);
  assert.equal(links.filter((l) => l.slot === 'grounding_frame' && !l.is_stale).length, 2, 'one guide frame per time point');
  assert.equal(links.filter((l) => l.slot === 'grounding_outline' && !l.is_stale).length, 2, 'one outline per time point, from the depth pass');
  const jobsAfterScene = client.created;
  await ensureBoardScene(ctx, { ...ids, bi: board });
  assert.equal(client.created, jobsAfterScene, 'a current scene in a current world is not remade');

  state.place = { name: 'A room', contents: ['a table', 'a new window'] };
  await ensureBoardScene(ctx, { ...ids, bi: board });
  assert.ok(client.created > jobsAfterScene, 'the graph change rebuilt the world and restaged the scene');
  assert.notEqual(topOf(links).association_meta.graph_basis, firstBasis, 'the rebuilt world carries the new fingerprint');
  for (const m of firstWorldMedia) assert.ok(links.find((l) => l.media_id === m).is_stale, 'the old world media is retired: ' + m);
});

test('the world loop honours the round cap from the workflow parameters', async () => {
  const client = engine();
  const luna = fakeLuna([worldJsx]);  const { ctx, links } = context({ client, luna, place: { name: 'A room', contents: ['a table'] } });
  ctx.worldRounds = 1;
  await ensureLocationWorld(ctx, { ...ids, node });
  assert.equal(luna.seen.length, 1, 'the writer was asked once: the cap is the parameter, not the writer deciding');
  assert.ok(topOf(links), 'a clean world inside the cap is kept');
});

test('sceneShots carries the depth pass of each panel as its outline, absent when the engine wrote none', async () => {
  const depth = Buffer.from('DEPTH');
  const client = { file: async (_j, rel) => {
    if (rel.endsWith('panel_01_depth.png')) return { bytes: depth };
    if (rel.endsWith('_depth.png')) throw new Error('no depth for this panel');
    if (rel.endsWith('legend.txt')) return { bytes: Buffer.from('A001 = Table') };
    if (rel.endsWith('tags.json')) throw new Error('no tags');
    if (rel.endsWith('.mp4')) throw new Error('no video');
    return { bytes: png };
  } };
  const shots = await sceneShots(client, 'job_1', 2);
  assert.deepEqual(shots.depths, [depth, null]);
  assert.equal(shots.panels.length, 2);
});

test('the frame prompt names the outline and the accepted previous frame at their input positions', () => {
  const prompt = presetPrompt('board_frame', {
    where: 'Kitchen', frame_legend: '', cast: false, cast_images: [{ name: 'Ann', image: 'm_ann' }], prop_images: [],
    style: false, location: false, set: true, outline: true, previous_frame: true, action: 'She turns.', staging: '',
  });
  // Input order: 1 render, 2 outline, 3 cast crop, 4 accepted previous frame, 5 set.
  assert.match(prompt, /Image 2 is the depth outline of image 1/);
  assert.match(prompt, /Image 4 is the accepted frame just before this one/);
  assert.match(prompt, /Image 5 is an earlier frame of this same set/);
});
