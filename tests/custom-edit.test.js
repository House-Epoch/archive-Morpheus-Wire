import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { customScene, customWorld } from '../src/core/tools/custom-spatial.js';
import { ensureLocationWorld, packJson, WORLD_PROCESS, WORLD_SLOTS } from '../src/core/execution/spatial-world.js';
import { ensureBoardScene, SCENE_PROCESS, SCENE_SLOT, sceneIsCurrent } from '../src/core/execution/spatial-scene.js';

const png = await sharp({ create: { width: 8, height: 8, channels: 3, background: '#445566' } }).png().toBuffer();
const ids = { project_id: 'project_a', workspace_id: 'workspace_a' };
const node = 'location_a';
const scope = '/world/' + node;
const worldJsx = '```jsx\n<Scope changed />\n```';
const sceneJsx = '```jsx\n<Scene id="scene_1" changed />\n```';
const board = { node: 'board_a', location: { node }, cast: [], time_points: [{ time_point: 'time_point_0001', action: 'One' }, { time_point: 'time_point_0002', action: 'Two' }] };

function setup({ world = true, scene = false, sceneAt, worldAt, worldWith = WORLD_PROCESS } = {}) {
  const calls = [], applied = [], links = [], blobs = new Map(), changed = [], flags = [];
  let minted = 0;
  const client = {
    calls, removed: [], createdWith: null,
    create: async (bundle) => { client.createdWith = bundle; return 'job_1'; },
    remove: async (job) => { client.removed.push(job); },
    bundle: async () => ({ version: 2, scopes: { [scope]: { w: 10, d: 8, stickers: [] } } }),
    files: async (_j, prefix) => [{ path: `${prefix}shot.png` }, { path: `${prefix}shot_clean.png` }, { path: `${prefix}legend.txt` }],
    file: async (_j, rel) => {
      if (rel.endsWith('legend.txt')) return { bytes: Buffer.from('A001 = Table') };
      if (rel.endsWith('tags.json')) return { bytes: Buffer.from(JSON.stringify({ frames: [{ codes: ['A001'] }, { codes: ['A001'] }] })) };
      return { bytes: png };
    },
    tool: async (_j, name, args) => {
      calls.push({ name, args });
      if (name === 'spatial_guide') return { text: `guide ${args.topic}` };
      if (name === 'spatial_apply') { applied.push(args.jsx); return { text: 'Lint Status: 0 Errors', images: [] }; }
      if (name === 'spatial_scene') { applied.push(args.jsx); return { text: 'ok', images: [] }; }
      if (name === 'spatial_open') return { text: 'the place as stored' };
      if (name === 'spatial_scene_snapshots') return { text: 'A001 = Table', images: [] };
      return { text: 'ok', images: [] };
    },
  };
  const ctx = {
    owner: 'user_a', spatial: client, worldProjects: null, config: { serviceToken: 'x'.repeat(40) },
    repo: {
      media: async (_o, action, p) => {
        if (action === 'node_links') return { links: links.filter((l) => l.node === p.node) };
        if (action === 'derived_reserve') { minted++; return { media_id: `media_new_${minted}`, object_path: `o/media_new_${minted}` }; }
        if (action === 'derive_finalize') return {};
        if (action === 'media_capability') return { status: 'ready', object_path: 'o/' + p.media_id };
        if (action === 'node_link') { links.push({ ...p, is_stale: false }); return { links: [] }; }
        if (action === 'mark_stale') {
          for (const i of p.items) for (const l of links) if (l.node === i.node && l.media_id === i.media_id) { l.is_stale = true; l.stale_reason = i.reason; }
          return { marked: p.items.length };
        }
        throw new Error('unexpected ' + action);
      },
      store: async (path, bytes) => { blobs.set(path, bytes); },
      download: async (path) => blobs.get(path),
    },
    storyAtom: {
      graphFields: async () => ({ location: { name: 'A room' } }),
      raiseFlag: async (_o, f) => { flags.push(f); },
      boardInputs: async () => board,
      mediaChanged: async (_o, p) => { changed.push(p); return { marked: 1 }; },
    },
  };
  const seed = async () => {
    if (world) {
      for (const [slot, media_id] of [[WORLD_SLOTS.top, 'media_old_top'], [WORLD_SLOTS.view, 'media_old_view'], [WORLD_SLOTS.bundle, 'media_old_world']]) {
        links.push({ node, slot, media_id, is_stale: false, workspace_id: 'workspace_a', role: 'board', created_at: worldAt ?? '2026-11-01T00:00:00Z', association_meta: { legend: 'A001 = Table', ...(worldWith ? { made_with: worldWith } : {}) } });
      }
      blobs.set('o/media_old_world', await packJson({ version: 1, scopes: { [scope]: { w: 10, d: 8 } } }));
    }
    if (scene) {
      links.push({ node: board.node, slot: SCENE_SLOT, media_id: 'media_old_scene', is_stale: false, created_at: sceneAt ?? '2026-11-02T00:00:00Z', association_meta: { legend: 'A001 = Old', made_with: SCENE_PROCESS } });
      links.push({ node: 'time_point_0001', slot: 'grounding_frame', media_id: 'media_old_frame_1', is_stale: false, created_at: sceneAt ?? '2026-11-02T00:00:00Z' });
      links.push({ node: 'time_point_0002', slot: 'grounding_frame', media_id: 'media_old_frame_2', is_stale: false, created_at: sceneAt ?? '2026-11-02T00:00:00Z' });
      blobs.set('o/media_old_scene', await packJson({ jsx: '<Scene id="scene_1" old />', legend: 'A001 = Old' }));
    }
  };
  return { ctx, client, links, blobs, changed, flags, applied, seed };
}
const fresh = (links, n, slot) => links.filter((l) => l.node === n && l.slot === slot && !l.is_stale).map((l) => l.media_id);
const world = (ctx, session, reply) => customWorld(ctx, { ...ids, session, reply });
const scene = (ctx, session, reply) => customScene(ctx, { ...ids, session, reply });

test('a world with no edit flag is still refused, and says how to change it', async () => {
  const s = setup(); await s.seed();
  await assert.rejects(customWorld(s.ctx, { ...ids, node }), (e) => e.code === 'world_exists' && /edit: true/.test(e.message));
});

test('editing a place with no world is refused', async () => {
  const s = setup({ world: false }); await s.seed();
  await assert.rejects(customWorld(s.ctx, { ...ids, node, edit: true }), (e) => e.code === 'world_missing');
});

test('editing a world opens the stored version and shows it', async () => {
  const s = setup(); await s.seed();
  const out = await customWorld(s.ctx, { ...ids, node, edit: true });
  assert.deepEqual(Object.keys(s.client.createdWith.scopes), [scope]);
  assert.equal(s.client.createdWith.version, 1);
  assert.equal(out.data.status, 'look');
  assert.match(out.data.say, /THE PLACE AS IT STANDS/);
  assert.match(out.data.say, /the place as stored/);
  assert.equal(out.blocks.length, 2);
  assert.equal(s.links.filter((l) => l.is_stale).length, 0);
});

test('DONE with no change stores nothing and marks nothing', async () => {
  const s = setup(); await s.seed();
  const start = await customWorld(s.ctx, { ...ids, node, edit: true });
  const out = await world(s.ctx, start.data.session, 'DONE');
  assert.equal(out.data.status, 'unchanged');
  assert.deepEqual(fresh(s.links, node, WORLD_SLOTS.bundle), ['media_old_world']);
  assert.deepEqual(s.changed, []);
  assert.deepEqual(s.client.removed, ['job_1']);
});

test('an edited world replaces the old one, and what was painted from it goes stale', async () => {
  const s = setup(); await s.seed();
  const start = await customWorld(s.ctx, { ...ids, node, edit: true });
  const look = await world(s.ctx, start.data.session, worldJsx);
  assert.equal(look.data.status, 'look');
  assert.ok(s.applied.some((j) => j.includes('changed')));
  const done = await world(s.ctx, look.data.session, 'DONE');
  assert.equal(done.data.status, 'finished');
  assert.equal(done.data.replaced, true);
  assert.equal(done.data.stale_marked, true);
  for (const slot of Object.values(WORLD_SLOTS)) {
    const now = fresh(s.links, node, slot);
    assert.equal(now.length, 1, slot);
    assert.match(now[0], /^media_new_/, slot);
  }
  assert.equal(s.changed.length, 1);
  assert.equal(s.changed[0].node, node);
  assert.deepEqual(s.changed[0].slots, ['location_icon', 'location_topdown']);
});

test('moving only the camera counts as a change: the stored pictures change', async () => {
  const s = setup(); await s.seed();
  const start = await customWorld(s.ctx, { ...ids, node, edit: true });
  const look = await world(s.ctx, start.data.session, 'CAMERA 3 4');
  const done = await world(s.ctx, look.data.session, 'DONE');
  assert.equal(done.data.status, 'finished');
});

test('an edit is refused when the world changed underneath it, and nothing is overwritten', async () => {
  const s = setup(); await s.seed();
  const start = await customWorld(s.ctx, { ...ids, node, edit: true });
  const look = await world(s.ctx, start.data.session, worldJsx);
  s.links.find((l) => l.slot === WORLD_SLOTS.bundle).is_stale = true;
  s.links.push({ node, slot: WORLD_SLOTS.bundle, media_id: 'media_someone_else', is_stale: false });
  await assert.rejects(world(s.ctx, look.data.session, 'DONE'), (e) => e.code === 'world_changed');
  assert.deepEqual(fresh(s.links, node, WORLD_SLOTS.bundle), ['media_someone_else']);
  assert.deepEqual(s.changed, []);
  assert.deepEqual(s.client.removed, ['job_1']);
});

test('if Story Atom cannot be told, the edit still stands and a flag says so', async () => {
  const s = setup(); await s.seed();
  s.ctx.storyAtom.mediaChanged = async () => { throw new Error('down'); };
  const start = await customWorld(s.ctx, { ...ids, node, edit: true });
  const look = await world(s.ctx, start.data.session, worldJsx);
  const done = await world(s.ctx, look.data.session, 'DONE');
  assert.equal(done.data.status, 'finished');
  assert.equal(done.data.stale_marked, false);
  assert.equal(s.flags.length, 1);
});

test('a scene with no edit flag is still refused, and says how to change it', async () => {
  const s = setup({ scene: true }); await s.seed();
  await assert.rejects(customScene(s.ctx, { ...ids, time_point: 'time_point_0001' }), (e) => e.code === 'scene_exists' && /edit: true/.test(e.message));
});

test('editing a board with no scene is refused', async () => {
  const s = setup(); await s.seed();
  await assert.rejects(customScene(s.ctx, { ...ids, time_point: 'time_point_0001', edit: true }), (e) => e.code === 'scene_missing');
});

test('editing a scene plays the stored scene in the stored world and shows it', async () => {
  const s = setup({ scene: true }); await s.seed();
  const out = await customScene(s.ctx, { ...ids, time_point: 'time_point_0001', edit: true });
  assert.ok(s.applied[0].includes('old'));
  assert.equal(out.data.status, 'look');
  assert.match(out.data.say, /THE SCENE AS IT STANDS/);
  assert.match(out.data.say, /<Scene id="scene_1" old \/>/);
  assert.equal(out.blocks.length, 2);
});

test('DONE on an untouched scene stores nothing', async () => {
  const s = setup({ scene: true }); await s.seed();
  const start = await customScene(s.ctx, { ...ids, time_point: 'time_point_0001', edit: true });
  const out = await scene(s.ctx, start.data.session, 'DONE');
  assert.equal(out.data.status, 'unchanged');
  assert.deepEqual(fresh(s.links, board.node, SCENE_SLOT), ['media_old_scene']);
  assert.deepEqual(s.changed, []);
});

test('an edited scene replaces the old one, and the frames on its time points go stale', async () => {
  const s = setup({ scene: true }); await s.seed();
  const start = await customScene(s.ctx, { ...ids, time_point: 'time_point_0001', edit: true });
  const look = await scene(s.ctx, start.data.session, sceneJsx);
  const done = await scene(s.ctx, look.data.session, 'DONE');
  assert.equal(done.data.status, 'finished');
  assert.equal(done.data.replaced, true);
  assert.match(fresh(s.links, board.node, SCENE_SLOT)[0], /^media_new_/);
  assert.equal(fresh(s.links, board.node, SCENE_SLOT).length, 1);
  for (const tp of ['time_point_0001', 'time_point_0002']) {
    const frames = fresh(s.links, tp, 'grounding_frame');
    assert.equal(frames.length, 1, tp);
    assert.match(frames[0], /^media_new_/, tp);
  }
  assert.deepEqual(s.changed[0].time_points, ['time_point_0001', 'time_point_0002']);
});

test('a scene edit is refused when the scene changed underneath it', async () => {
  const s = setup({ scene: true }); await s.seed();
  const start = await customScene(s.ctx, { ...ids, time_point: 'time_point_0001', edit: true });
  const look = await scene(s.ctx, start.data.session, sceneJsx);
  s.links.find((l) => l.slot === SCENE_SLOT).is_stale = true;
  s.links.push({ node: board.node, slot: SCENE_SLOT, media_id: 'media_someone_else', is_stale: false });
  await assert.rejects(scene(s.ctx, look.data.session, 'DONE'), (e) => e.code === 'scene_changed');
});

test('a scene older than its world is staged again; one newer is reused', async () => {
  const replies = ['```jsx\n<Scene id="scene_1" />\n```', 'DONE'];
  const older = setup({ scene: true, sceneAt: '2026-11-01T00:00:00Z', worldAt: '2026-11-03T00:00:00Z' }); await older.seed();
  older.ctx.worldWriter = { write: async () => ({ text: replies.shift(), id: 'r' }) };
  assert.equal(await ensureBoardScene(older.ctx, { ...ids, bi: board }), 'A001 = Table');
  assert.match(fresh(older.links, board.node, SCENE_SLOT).at(-1), /^media_new_/);
  const newer = setup({ scene: true, sceneAt: '2026-11-04T00:00:00Z', worldAt: '2026-11-03T00:00:00Z' }); await newer.seed();
  newer.ctx.worldWriter = { write: async () => { throw new Error('Luna must not be called'); } };
  assert.equal(await ensureBoardScene(newer.ctx, { ...ids, bi: board }), 'A001 = Old');
});

import { waveItems, PROCESS_VERSIONS } from '../src/core/execution/waves.js';

test('a rebuild of a stale location remakes both pictures, at 16:9 with a world', async () => {
  const rows = { media_icon: { role: 'icon', slot: 'location_icon' }, media_top: { role: 'reference', slot: 'location_topdown' } };
  const ctx = (extra) => ({ owner: 'o', config: {}, repo: { media: async (_o, action, p) => (action === 'link_of' ? rows[p.media_id] : {}) },
    storyAtom: { staleSet: async () => [{ node, media_id: 'media_icon', reason: 'r' }, { node, media_id: 'media_top', reason: 'r' }] }, ...extra });
  const on = await waveItems(ctx({ spatial: {}, worldWriter: {} }), 'p', 'workspace_a', 'rebuild');
  assert.deepEqual(on.unrouted, []);
  assert.deepEqual(on.items.map((i) => i.route), ['location_icon', 'location_final']);
  assert.equal(on.items[0].params.aspect_ratio, '16:9');
  assert.equal(on.items[0].fallback_params.aspect_ratio, '16:9');
  const off = await waveItems(ctx({}), 'p', 'workspace_a', 'rebuild');
  assert.deepEqual(off.items.map((i) => i.route), ['location_icon', 'location_final']);
  assert.equal(off.items[0].params.aspect_ratio, '1:1');
});

test('a rebuild with worlds on does not remake a location draft, a step worlds no longer use', async () => {
  const rows = { media_draft: { role: 'reference', slot: 'location_draft' }, media_icon: { role: 'icon', slot: 'location_icon' } };
  const ctx = (extra) => ({ owner: 'o', config: {}, repo: { media: async (_o, action, p) => (action === 'link_of' ? rows[p.media_id] : {}) },
    storyAtom: { staleSet: async () => [{ node, media_id: 'media_draft', reason: 'r' }, { node, media_id: 'media_icon', reason: 'r' }] }, ...extra });
  const on = await waveItems(ctx({ spatial: {}, worldWriter: {} }), 'p', 'workspace_a', 'rebuild');
  assert.deepEqual(on.items.map((i) => i.route), ['location_icon']);
  assert.deepEqual(on.unrouted, []);
  const off = await waveItems(ctx({}), 'p', 'workspace_a', 'rebuild');
  assert.deepEqual(off.items.map((i) => i.route), ['location_draft', 'location_icon']);
});

const picture = (width, height) => sharp({ create: { width, height, channels: 3, background: '#445566' } }).png().toBuffer();
const shapeSetup = async (views) => {
  const s = setup(); await s.seed();
  s.ctx.worldWriter = { write: async () => { throw new Error('the writer is not needed to shoot a stored world again'); } };
  s.blobs.set('o/media_old_top', await picture(1024, 576));
  s.blobs.set('o/media_old_view', views);
  return s;
};

test('a stored square render is shot again from the stored world, the old one retired, with no writer', async () => {
  const s = await shapeSetup(await picture(1024, 1024));
  await ensureLocationWorld(s.ctx, { ...ids, node });
  const [view] = fresh(s.links, node, WORLD_SLOTS.view);
  assert.notEqual(view, 'media_old_view');
  assert.equal(fresh(s.links, node, WORLD_SLOTS.view).length, 1);
  assert.deepEqual(fresh(s.links, node, WORLD_SLOTS.top), ['media_old_top'], 'a render already 16:9 stands');
  assert.deepEqual(fresh(s.links, node, WORLD_SLOTS.bundle), ['media_old_world'], 'the world itself did not change');
  assert.deepEqual(s.client.createdWith, { version: 1, scopes: { [scope]: { w: 10, d: 8 } } });
  const render = s.client.calls.filter((c) => c.name === 'spatial_render').at(-1);
  assert.equal(render.args.width / render.args.height, 16 / 9);
  assert.deepEqual(s.client.removed, ['job_1']);
  assert.equal(s.links.find((l) => l.media_id === view).association_meta.legend, 'A001 = Table');
  assert.deepEqual(s.changed, [], 'the geometry is the same, so nothing downstream goes stale');
});

test('a stored render already 16:9 is left alone', async () => {
  const s = await shapeSetup(await picture(1024, 576));
  assert.equal(await ensureLocationWorld(s.ctx, { ...ids, node }), null);
  assert.deepEqual(fresh(s.links, node, WORLD_SLOTS.view), ['media_old_view']);
  assert.equal(s.client.createdWith, null);
});

test('a square render with no stored world to shoot from stops the item, flagged, and is not painted from', async () => {
  const s = await shapeSetup(await picture(1024, 1024));
  s.links.find((l) => l.slot === WORLD_SLOTS.bundle).is_stale = true;
  await assert.rejects(ensureLocationWorld(s.ctx, { ...ids, node }), (e) => e.code === 'world_off_shape');
  assert.equal(s.flags.length, 1);
  assert.match(s.flags[0].message, /world_off_shape/);
  assert.deepEqual(fresh(s.links, node, WORLD_SLOTS.view), ['media_old_view']);
});

const older = (links, stale = []) => ({
  owner: 'o', config: {}, spatial: {}, worldWriter: {},
  repo: { media: async (_o, action, p) => {
    if (action === 'node_links') return { links: links.filter((l) => l.node === p.node) };
    if (action === 'link_of') return links.find((l) => l.node === p.node && l.media_id === p.media_id) ?? null;
    return {};
  } },
  storyAtom: { staleSet: async () => stale, workspaceNodes: async () => ({ nodes: [...new Set(links.map((l) => l.node))], time_points: [] }) },
});
const madeNow = (route) => ({ made_with: PROCESS_VERSIONS[route] });

test('a rebuild offers what an older process made, with a reason, and nothing else', async () => {
  const links = [
    { node: 'character_a', media_id: 'media_sheet', role: 'sheet', slot: 'cast_turnaround', is_stale: false },
    { node: 'character_a', media_id: 'media_crop', role: 'reference', slot: 'cast_turnaround_front', is_stale: false },
    { node: 'character_b', media_id: 'media_new_sheet', role: 'sheet', slot: 'cast_turnaround', is_stale: false, association_meta: madeNow('cast_turnaround') },
    { node: 'location_a', media_id: 'media_icon', role: 'icon', slot: 'location_icon', is_stale: false },
    { node: 'location_a', media_id: 'media_top', role: 'reference', slot: 'location_topdown', is_stale: false },
    { node: 'location_a', media_id: 'media_render', role: 'board', slot: 'grounding_top_down', is_stale: false },
    { node: 'location_a', media_id: 'media_pick', role: 'reference', slot: 'exploration_base', is_stale: false },
  ];
  const { items } = await waveItems(older(links), 'p', 'workspace_a', 'rebuild');
  assert.deepEqual(items.map((i) => i.node + ':' + i.route).sort(), ['character_a:cast_turnaround', 'location_a:location_final', 'location_a:location_icon']);
  for (const i of items) assert.match(i.reason, /older process/);
  assert.equal(items.find((i) => i.route === 'location_icon').params.aspect_ratio, '16:9');
});

test('rebuilding clears it: one newer version of a slot, on any workspace, means it is not offered again', async () => {
  const links = [
    { node: 'character_a', media_id: 'media_old', role: 'sheet', slot: 'cast_turnaround', workspace_id: 'workspace_other', is_stale: false },
    { node: 'character_a', media_id: 'media_new', role: 'sheet', slot: 'cast_turnaround', workspace_id: 'workspace_a', is_stale: false, association_meta: madeNow('cast_turnaround') },
  ];
  assert.deepEqual((await waveItems(older(links), 'p', 'workspace_a', 'rebuild')).items, []);
});

test('work that is both stale and older is one item, with the stale reason', async () => {
  const links = [{ node: 'character_a', media_id: 'media_sheet', role: 'sheet', slot: 'cast_turnaround', is_stale: false }];
  const { items } = await waveItems(older(links, [{ node: 'character_a', media_id: 'media_sheet', reason: 'the look changed' }]), 'p', 'workspace_a', 'rebuild');
  assert.equal(items.length, 1);
  assert.equal(items[0].reason, 'the look changed');
});

test('a scene staged by an older process is staged again, and a current one is not', () => {
  const world = { created_at: '2026-11-01T00:00:00Z' };
  assert.equal(sceneIsCurrent({ created_at: '2026-11-02T00:00:00Z' }, world), false);
  assert.equal(sceneIsCurrent({ created_at: '2026-11-02T00:00:00Z', association_meta: { made_with: SCENE_PROCESS } }, world), true);
  assert.equal(sceneIsCurrent({ created_at: '2026-10-30T00:00:00Z', association_meta: { made_with: SCENE_PROCESS } }, world), false);
});

test('a re-shot render keeps the camera the writer chose', async () => {
  const s = await shapeSetup(await picture(1024, 1024));
  s.links.find((l) => l.slot === WORLD_SLOTS.view).association_meta.camera = { x: 2, y: 3 };
  await ensureLocationWorld(s.ctx, { ...ids, node });
  const adds = s.client.calls.filter((c) => c.name === 'spatial_camera_rig' && c.args.action === 'add' && c.args.id === 'room_view');
  assert.equal(adds.at(-1).args.key.x, 2);
  assert.equal(adds.at(-1).args.key.y, 3);
  const [fresh_view] = fresh(s.links, node, WORLD_SLOTS.view);
  assert.deepEqual(s.links.find((l) => l.media_id === fresh_view).association_meta.camera, { x: 2, y: 3 });
});
