import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { customScene, customWorld, sealSession, CUSTOM_TOOLS } from '../src/core/tools/custom-spatial.js';
import { ensureLocationWorld, packJson, runWorldLoop, spatialProjects, WORLD_SLOTS } from '../src/core/execution/spatial-world.js';
import { ensureBoardScene, runSceneLoop, SCENE_SLOT } from '../src/core/execution/spatial-scene.js';
import { callNativeMedia, NATIVE_MEDIA_TOOLS, nativeMediaCatalog } from '../src/core/native-media.js';
import { groundingPictures } from '../src/core/execution/jobs.js';

test('a world belongs to its place: another workspace of the project still finds its renders', async () => {
  const links = [
    { slot: 'grounding_perspective', media_id: 'media_inside', workspace_id: 'workspace_first', is_stale: false, association_meta: { legend: 'A001 = Table' } },
    { slot: 'grounding_top_down', media_id: 'media_above', workspace_id: 'workspace_first', is_stale: false, association_meta: { legend: 'A001 = Table' } },
  ];
  const ctx = { owner: 'o', repo: { media: async () => ({ links }) } };
  const ids_of = async (route, workspace_id) => (await groundingPictures(ctx, { project_id: 'p', node: 'n', route, workspace_id })).map((g) => g.media_id);
  assert.deepEqual(await ids_of('location_icon', 'workspace_second'), ['media_inside']);
  assert.deepEqual(await ids_of('location_final', 'workspace_second'), ['media_above']);
});

test('a picture someone linked by hand for one workspace stays in that workspace', async () => {
  const links = [{ slot: 'grounding_top_down', media_id: 'media_hand', workspace_id: 'workspace_first', is_stale: false }];
  const ctx = { owner: 'o', repo: { media: async () => ({ links }) } };
  assert.deepEqual(await groundingPictures(ctx, { project_id: 'p', node: 'n', route: 'location_draft', workspace_id: 'workspace_second' }), []);
});

test('this workspace\'s own world comes first when two exist', async () => {
  const links = [
    { slot: 'grounding_perspective', media_id: 'media_other', workspace_id: 'workspace_first', is_stale: false, association_meta: { legend: 'x' } },
    { slot: 'grounding_perspective', media_id: 'media_mine', workspace_id: 'workspace_second', is_stale: false, association_meta: { legend: 'x' } },
  ];
  const ctx = { owner: 'o', repo: { media: async () => ({ links }) } };
  assert.equal((await groundingPictures(ctx, { project_id: 'p', node: 'n', route: 'location_icon', workspace_id: 'workspace_second' }))[0].media_id, 'media_mine');
});

const png = await sharp({ create: { width: 8, height: 8, channels: 3, background: '#445566' } }).png().toBuffer();
const clean = '• Lint Status: 0 Errors, 0 Warnings';
const dirty = '• Lint Status: 1 Errors\n  [ERROR:X] broken';
const worldJsx = '```jsx\n<Scope />\n```';
const sceneJsx = '```jsx\n<Scene id="scene_1" />\n```';
const place = { name: 'A room' };
const ids = { project_id: 'project_a', workspace_id: 'workspace_a' };
const node = 'location_a';
const scope = '/world/' + node;

function engine({ lint = () => clean } = {}) {
  const calls = [];
  const client = {
    calls, removed: [], gone: false, created: 0,
    create: async (bundle) => { client.created++; client.createdWith = bundle; return 'job_1'; },
    remove: async (job) => { client.removed.push(job); },
    bundle: async () => {
      if (client.gone) throw new Error('job gone');
      return { version: 1, scopes: { [scope]: { w: 10, d: 8, stickers: [] } } };
    },
    files: async (_j, prefix) => [{ path: `${prefix}shot.png` }, { path: `${prefix}shot_clean.png` }, { path: `${prefix}legend.txt` }],
    file: async (_j, rel) => {
      if (rel.endsWith('legend.txt')) return { bytes: Buffer.from(rel.startsWith('rig_top') ? 'A001 = Above' : 'A001 = Table') };
      if (rel.endsWith('tags.json')) return { bytes: Buffer.from(JSON.stringify({ frames: [{ codes: ['A001'] }, { codes: ['A001'] }] })) };
      return { bytes: png };
    },
    tool: async (_j, name, args) => {
      calls.push({ name, args });
      if (name === 'spatial_guide') return { text: `guide ${args.topic}` };
      if (name === 'spatial_apply') return { text: lint(args.jsx), images: [] };
      if (name === 'spatial_open') return { text: 'the built place' };
      if (name === 'spatial_scene_snapshots') return { text: 'A001 = Table', images: [] };
      return { text: 'ok', images: [] };
    },
  };
  return client;
}

function context({ client = engine(), links = [], worldProjects = null, owner = 'user_a', extra = {} } = {}) {
  const flags = [];
  let minted = 0;
  const ctx = {
    owner, links, flags, spatial: client, worldWriter: { write: async () => { throw new Error('Luna must not be called'); } }, worldProjects,
    config: { serviceToken: 'x'.repeat(40) },
    repo: {
      media: async (_o, action, p) => {
        if (action === 'node_links') return { links: links.filter((l) => l.node === p.node) };
        if (action === 'derived_reserve') { minted++; return { media_id: `media_${minted}`, object_path: `o/${minted}` }; }
        if (action === 'derive_finalize') return {};
        if (action === 'media_capability') return { status: 'ready', object_path: 'o/' + p.media_id };
        if (action === 'node_link') { const row = { ...p, is_stale: false }; links.push(row); return { links: [] }; }
        throw new Error('unexpected ' + action);
      },
      store: async () => {},
      download: async () => ctx.world,
    },
    storyAtom: {
      graphFields: async () => ({ location: place }),
      raiseFlag: async (_o, f) => flags.push(f),
      boardInputs: async () => board,
    },
    ...extra,
  };
  return ctx;
}
const board = { node: 'board_a', location: { node }, cast: [{ node: 'character_a', name: 'Ann' }],
  time_points: [{ time_point: 'time_point_0001', action: 'One' }, { time_point: 'time_point_0002', action: 'Two' }] };
const slots = (ctx, n) => ctx.links.filter((l) => l.node === n).map((l) => l.slot).sort();
const texts = (content) => content.filter((c) => c.type === 'input_text').map((c) => c.text).join('\n\n');
const images = (content) => content.filter((c) => c.type === 'input_image').length;

// One turn of the agent: what the tool says back.
const world = (ctx, session, reply) => customWorld(ctx, { ...ids, session, reply });
const scene = (ctx, session, reply) => customScene(ctx, { ...ids, session, reply });

test('a custom world starts with what Luna is given, and nothing is written yet', async () => {
  const ctx = context();
  const out = await customWorld(ctx, { ...ids, node });
  assert.equal(out.data.status, 'writing');
  assert.match(out.data.instructions, /You build one location/);
  assert.match(out.data.instructions, /guide worlds/);
  assert.match(out.data.say, /THE LOCATION/);
  assert.match(out.data.say, /A room/);
  assert.ok(out.data.session);
  assert.equal(ctx.links.length, 0);
  assert.equal(ctx.spatial.created, 1);
});

test('every turn of a custom world says exactly what Luna is told, with the same pictures', async () => {
  const lint = (jsx) => (jsx.includes('BAD') ? dirty : clean);
  const replies = ['```jsx\n<Scope BAD />\n```', worldJsx, 'CAMERA 3 4', 'no answer here', 'DONE'];
  const lunaSaw = [];
  const luna = { write: async ({ instructions, content }) => { lunaSaw.push({ instructions, content }); return { text: replies[lunaSaw.length - 1], id: 'r' }; } };
  await runWorldLoop({ client: engine({ lint }), luna, location: place, scope });

  const ctx = context({ client: engine({ lint }) });
  const first = await customWorld(ctx, { ...ids, node });
  assert.equal(first.data.instructions, lunaSaw[0].instructions);
  assert.equal(first.data.say, texts(lunaSaw[0].content));
  let session = first.data.session;
  for (let i = 0; i < replies.length - 1; i++) {
    const out = await world(ctx, session, replies[i]);
    assert.equal(out.data.say, texts(lunaSaw[i + 1].content), 'turn ' + i);
    assert.equal(out.blocks.length, images(lunaSaw[i + 1].content), 'turn ' + i);
    session = out.data.session;
  }
});

test('a custom world finishes into the same slots as Luna, and regular runs then skip it', async () => {
  const ctx = context();
  const start = await customWorld(ctx, { ...ids, node });
  const looked = await world(ctx, start.data.session, worldJsx);
  assert.equal(looked.data.status, 'look');
  assert.equal(looked.blocks.length, 2);
  assert.equal(looked.blocks[0].type, 'image');
  assert.equal(looked.blocks[0].mimeType, 'image/png');
  assert.equal(Buffer.from(looked.blocks[0].data, 'base64').toString(), png.toString());
  const moved = await world(ctx, looked.data.session, 'CAMERA 3 4');
  const done = await world(ctx, moved.data.session, 'DONE');
  assert.equal(done.data.status, 'finished');
  assert.deepEqual(slots(ctx, node), [WORLD_SLOTS.top, WORLD_SLOTS.view, WORLD_SLOTS.bundle].sort());
  const legendOf = (slot) => ctx.links.find((l) => l.slot === slot).association_meta.legend;
  assert.equal(legendOf(WORLD_SLOTS.top), 'A001 = Above');
  assert.equal(legendOf(WORLD_SLOTS.view), 'A001 = Table');
  assert.deepEqual(ctx.spatial.removed, ['job_1']);
  // The camera it chose is the one the stored picture was taken from.
  const rigs = ctx.spatial.calls.filter((c) => c.name === 'spatial_camera_rig' && c.args.id === 'room_view' && c.args.action === 'add');
  assert.equal(rigs.at(-1).args.key.x, 3);
  assert.equal(rigs.at(-1).args.key.y, 4);
  // Luna would throw if the wave called it.
  assert.equal(await ensureLocationWorld(ctx, { project_id: ids.project_id, workspace_id: ids.workspace_id, node }), null);
});

test('a custom world cannot finish before it has looked', async () => {
  const ctx = context();
  const start = await customWorld(ctx, { ...ids, node });
  const out = await world(ctx, start.data.session, 'DONE');
  assert.equal(out.data.status, 'writing');
  assert.equal(ctx.links.length, 0);
});

test('out of rounds: the last clean world is kept and reported as not finished, as with Luna', async () => {
  const ctx = context();
  let { session } = (await customWorld(ctx, { ...ids, node })).data;
  let out;
  for (let i = 0; i < 14; i++) { out = await world(ctx, session, worldJsx); session = out.data.session; }
  assert.equal(out.data.status, 'finished');
  assert.equal(out.data.finished, false);
  assert.equal(slots(ctx, node).length, 3);
});

test('out of rounds with no clean world: it fails plainly and stores nothing', async () => {
  const ctx = context({ client: engine({ lint: () => dirty }) });
  let { session } = (await customWorld(ctx, { ...ids, node })).data;
  let failure;
  for (let i = 0; i < 14 && !failure; i++) {
    try { session = (await world(ctx, session, worldJsx)).data.session; } catch (error) { failure = error; }
  }
  assert.equal(failure?.code, 'world_not_made');
  assert.equal(ctx.links.length, 0);
  assert.deepEqual(ctx.spatial.removed, ['job_1']);
});

test('a place that has a fresh world refuses a custom one; a stale one does not', async () => {
  const fresh = context({ links: [{ node, slot: WORLD_SLOTS.top, is_stale: false }] });
  await assert.rejects(customWorld(fresh, { ...ids, node }), (e) => e.code === 'world_exists');
  assert.equal(fresh.spatial.created, 0);
  const stale = context({ links: [{ node, slot: WORLD_SLOTS.top, is_stale: true }] });
  assert.equal((await customWorld(stale, { ...ids, node })).data.status, 'writing');
});

test('first to finish wins: a world stored while the agent worked is not overwritten', async () => {
  const ctx = context();
  const start = await customWorld(ctx, { ...ids, node });
  const looked = await world(ctx, start.data.session, worldJsx);
  ctx.links.push({ node, slot: WORLD_SLOTS.top, is_stale: false });
  await assert.rejects(world(ctx, looked.data.session, 'DONE'), (e) => e.code === 'world_exists');
  assert.equal(ctx.links.length, 1);
  assert.deepEqual(ctx.spatial.removed, ['job_1']);
});

test('a session is bound to its person, project, workspace and kind, and cannot be altered', async () => {
  const ctx = context();
  const { session } = (await customWorld(ctx, { ...ids, node })).data;
  const refused = (e) => e.code === 'custom_session_invalid';
  await assert.rejects(world(context({ owner: 'user_b' }), session, worldJsx), refused);
  await assert.rejects(customWorld(ctx, { ...ids, project_id: 'project_b', session, reply: worldJsx }), refused);
  await assert.rejects(customWorld(ctx, { ...ids, workspace_id: 'workspace_b', session, reply: worldJsx }), refused);
  await assert.rejects(scene(ctx, session, sceneJsx), refused);
  const [body, mark] = session.split('.');
  await assert.rejects(world(ctx, `${body}x.${mark}`, worldJsx), refused);
  await assert.rejects(world(ctx, 'not a session', worldJsx), refused);
  const other = sealSession(context({ extra: { config: { serviceToken: 'y'.repeat(40) } } }), { kind: 'world', owner: 'user_a', ...ids, node, scope, job: 'job_1', rounds: 0, state: {} });
  await assert.rejects(world(ctx, other, worldJsx), refused);
});

test('an expired session is refused, and one whose build is gone says to start again', async () => {
  const ctx = context();
  const old = sealSession(ctx, { kind: 'world', owner: 'user_a', ...ids, node, scope, job: 'job_1', rounds: 0, state: {}, expires_at: Date.now() - 1 });
  await assert.rejects(world(ctx, old, worldJsx), (e) => e.code === 'custom_session_expired');
  const { session } = (await customWorld(ctx, { ...ids, node })).data;
  ctx.spatial.gone = true;
  await assert.rejects(world(ctx, session, worldJsx), (e) => e.code === 'custom_session_lost');
});

test('turns before the last keep the session alive for another hour', async () => {
  const ctx = context();
  const before = Date.now();
  const start = await customWorld(ctx, { ...ids, node });
  assert.ok(start.data.expires_at >= before + 59 * 60000);
  const next = await world(ctx, start.data.session, 'no answer here');
  assert.ok(next.data.expires_at >= start.data.expires_at);
  assert.equal(next.data.rounds_left, start.data.rounds_left - 1);
});

test('with worlds off or for another project, custom worlds and scenes refuse plainly', async () => {
  const off = context({ extra: { spatial: null } });
  await assert.rejects(customWorld(off, { ...ids, node }), (e) => e.code === 'worlds_off');
  const other = context({ worldProjects: spatialProjects({ SPATIAL_PROJECTS: 'project_z' }) });
  await assert.rejects(customWorld(other, { ...ids, node }), (e) => e.code === 'worlds_off');
  await assert.rejects(customScene(other, { ...ids, time_point: 'time_point_0001' }), (e) => e.code === 'worlds_off');
});

test('a call says what it is missing', async () => {
  const ctx = context();
  await assert.rejects(customWorld(ctx, { ...ids }), (e) => e.code === 'custom_input_missing');
  await assert.rejects(customWorld(ctx, { ...ids, session: 'x' }), (e) => e.code === 'custom_input_missing');
  await assert.rejects(customScene(ctx, { ...ids }), (e) => e.code === 'custom_input_missing');
});

const storedWorld = async () => {
  const ctx = context();
  await ctx.repo.media('o', 'node_link', { node, slot: WORLD_SLOTS.bundle, media_id: 'media_world' });
  ctx.world = await packJson({ version: 1, scopes: { [scope]: { w: 10, d: 8 } } });
  return ctx;
};

test('a custom scene needs its place to have a world', async () => {
  await assert.rejects(customScene(context(), { ...ids, time_point: 'time_point_0001' }), (e) => e.code === 'world_missing');
});

test('every turn of a custom scene says exactly what Luna is told, with the same snapshots', async () => {
  const replies = [sceneJsx, 'no answer here', 'DONE'];
  const lunaSaw = [];
  const luna = { write: async ({ instructions, content }) => { lunaSaw.push({ instructions, content }); return { text: replies[lunaSaw.length - 1], id: 'r' }; } };
  const moments = [{ what: 'One', staging: null, dialogue: null }, { what: 'Two', staging: null, dialogue: null }];
  await runSceneLoop({ client: engine(), luna, bundle: {}, scope, cast: [{ id: 'a', name: 'Ann', wearing: null }], moments });

  const ctx = await storedWorld();
  const first = await customScene(ctx, { ...ids, time_point: 'time_point_0001' });
  assert.equal(first.data.instructions, lunaSaw[0].instructions);
  assert.equal(first.data.say, texts(lunaSaw[0].content));
  let session = first.data.session;
  for (let i = 0; i < replies.length - 1; i++) {
    const out = await scene(ctx, session, replies[i]);
    assert.equal(out.data.say, texts(lunaSaw[i + 1].content), 'turn ' + i);
    assert.equal(out.blocks.length, images(lunaSaw[i + 1].content), 'turn ' + i);
    session = out.data.session;
  }
});

test('a custom scene finishes into the same slots as Luna, and regular runs then skip it', async () => {
  const ctx = await storedWorld();
  const start = await customScene(ctx, { ...ids, time_point: 'time_point_0001' });
  assert.deepEqual(Object.keys(ctx.spatial.createdWith.scopes), [scope]);
  const looked = await scene(ctx, start.data.session, sceneJsx);
  assert.equal(looked.data.status, 'look');
  assert.equal(looked.blocks.length, 2);
  const done = await scene(ctx, looked.data.session, 'DONE');
  assert.equal(done.data.status, 'finished');
  assert.deepEqual(slots(ctx, 'time_point_0001'), ['grounding_frame', 'grounding_outline']);
  assert.deepEqual(slots(ctx, 'time_point_0002'), ['grounding_frame', 'grounding_outline']);
  assert.deepEqual(slots(ctx, board.node), [SCENE_SLOT]);
  assert.equal(ctx.links.find((l) => l.slot === SCENE_SLOT).association_meta.legend, 'A001 = Table');
  assert.equal(await ensureBoardScene(ctx, { ...ids, bi: board }), 'A001 = Table');
  await assert.rejects(customScene(ctx, { ...ids, time_point: 'time_point_0001' }), (e) => e.code === 'scene_exists');
});

test('a regular run needs no session key: Luna stays in-process', async () => {
  const luna = { write: async () => ({ text: 'x', id: 'r' }) };
  const replies = [worldJsx, 'DONE'];
  luna.write = async () => ({ text: replies.shift(), id: 'r' });
  const ctx = context({ extra: { config: {}, worldWriter: luna } });
  await ensureLocationWorld(ctx, { ...ids, node });
  assert.equal(slots(ctx, node).length, 3);
});

test('custom sessions need the service key to seal them', async () => {
  await assert.rejects(customWorld(context({ extra: { config: {} } }), { ...ids, node }), (e) => e.code === 'custom_not_ready');
});

test('the connector door offers both to a writer and refuses a reader', async () => {
  assert.ok(NATIVE_MEDIA_TOOLS.includes('custom_world'));
  assert.ok(NATIVE_MEDIA_TOOLS.includes('custom_scene'));
  const writer = ['projects:read', 'projects:write', 'media:read', 'media:write'];
  const names = nativeMediaCatalog(writer).tools.map((t) => t.name);
  assert.ok(names.includes('custom_world') && names.includes('custom_scene'));
  const reader = nativeMediaCatalog(['projects:read', 'media:read']).tools.map((t) => t.name);
  assert.ok(!reader.includes('custom_world') && !reader.includes('custom_scene'));
  for (const tool of CUSTOM_TOOLS) assert.ok(tool.description.length > 40);
});

test('pictures cross the connector door as image blocks, once', async () => {
  const deps = context();
  const scopes = ['projects:read', 'projects:write', 'media:read', 'media:write'];
  const call = (args) => callNativeMedia(deps, { owner: 'user_a', scopes }, 'custom_world', args);
  const start = await call({ ...ids, node });
  assert.equal(start.blocks, undefined);
  assert.ok(start.data.session);
  const looked = await call({ ...ids, session: start.data.session, reply: worldJsx });
  assert.equal(looked.content.filter((b) => b.type === 'image').length, 2);
  assert.equal(looked.blocks, undefined);
  assert.equal(looked.data.status, 'look');
});

test('custom_scene accepts node alias for time_point, and custom_world / custom_scene execute spatial_tool helpers', async () => {
  const ctx = await storedWorld();
  const scaffolded = await customWorld(context(), { ...ids, node, spatial_tool: { name: 'spatial_scaffold', args: { target: scope, width: 10, depth: 8 } } });
  assert.equal(scaffolded.data.status, 'look');
  assert.equal(scaffolded.data.tool_result, 'ok');
  assert.equal(scaffolded.blocks.length, 2);

  const startedByNode = await customScene(ctx, { ...ids, node: board.node, spatial_tool: { name: 'spatial_animation', args: { action: 'list' } } });
  assert.equal(startedByNode.data.status, 'writing');
  assert.equal(startedByNode.data.tool_result, 'ok');
  assert.ok(ctx.spatial.calls.some((c) => c.name === 'spatial_animation'));
});
