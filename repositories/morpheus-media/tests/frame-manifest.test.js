// A frame's manifest from Story Atom says who and what its picture shows. With every time point's manifest the grid holds only what its frames
// show, and a 3D frame sends one reference per visible person (her front) and per visible prop (its cell), within the 14-picture limit.
// Without manifests the board keeps today's plan and says so (frame_manifest_missing). Fakes stand in for the wave store, Story Atom and the
// media store; the prepare runs for real and nothing is spent.
import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { executionTools, storyboardPlan, frameManifestOf, visibleOf, boardFrameJob } from '../src/core/tools/execution.js';
import { boardFramePrompt } from '../src/core/prompts/presets.js';
import { presetPrompt } from '../src/core/prompts/route-prompts.js';
import { boardFrameEntries, priceSlot } from '../src/core/execution/waves.js';

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const WS = 'workspace_trailer';
const WAVE = 'wave_' + '2'.repeat(32);
const BOARD = 'board_0001';
const T1 = 'time_point_0001', T2 = 'time_point_0002';
const LEGEND = ['A001 = Ada Ash (person) — red coat', 'A002 = Bo Birch (person) — green scarf', 'A003 = Cy Cole (person)', 'A004 = Table'].join('\n');
const mid = n => 'media_' + n.toString(16).padStart(32, '0');
const STYLE = mid(0x5e), RENDER1 = mid(0x91), RENDER2 = mid(0x92);
const prepareTool = executionTools.find(t => t.name === 'prepare_wave_item');
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
const PNG = await sharp({ create: { width: 1376, height: 768, channels: 3, background: '#345' } }).png().toBuffer();

// Cast members on the board: each has a front, an icon and a cast sheet (the sheet field is a media id, so none is left out).
const castOf = (n, name, billing) => ({ node: 'character_' + n, name, billing, sheet: mid(0x100 + billing) });
const linksFor = (c, billing) => [
  { slot: 'cast_turnaround_front', role: 'reference', media_id: mid(0x200 + billing) },
  { slot: 'cast_turnaround_icon', role: 'icon', media_id: mid(0x300 + billing) },
  { slot: 'cast_turnaround', role: 'reference', media_id: mid(0x100 + billing) },
];
const CAST = [castOf('ada', 'Ada Ash', 1), castOf('bo', 'Bo Birch', 2), castOf('cy', 'Cy Cole', 3)];
const PROP = { node: 'prop_table', name: 'table', connections: 1 };
const PROP_CELL = mid(0x400);

// The board's links: the grounding frame of each time point (its legend in association_meta) and the cast's crops; the prop has a grid cell.
function nodeLinks() {
  const out = {
    [T1]: [{ slot: 'grounding_frame', role: 'frame', media_id: RENDER1, association_meta: { legend: LEGEND } }],
    [T2]: [{ slot: 'grounding_frame', role: 'frame', media_id: RENDER2, association_meta: { legend: LEGEND } }],
    [PROP.node]: [{ slot: 'prop_grid_cell', role: 'icon', media_id: PROP_CELL }],
  };
  CAST.forEach((c, i) => { out[c.node] = linksFor(c, i + 1); });
  return out;
}

// A board of two cells; each cell's manifest says who is visible (and what props).
function board({ manifests = true, t1 = ['character_ada', 'character_bo'], t2 = ['character_bo', 'character_cy'], props1 = [PROP.node], cast = CAST, props = [PROP] } = {}) {
  const frame = (tp, visible, props_visible) => ({ time_point: tp, place: { node: 'location_hall', room: null }, camera: { shot: 'medium', angle: 'eye level', pose: null },
    visible: visible.map(node => ({ node, performer: null, wardrobe: null, states: [], screen_position: 'left', facing: 'toward camera', posture: 'standing', coverage: null, occluded: null, speaking: false })),
    props_visible, present_not_visible: [], source: 'staging' });
  const tp = (id, cast_, props_) => ({ time_point: id, source: 'Words ' + id + '.', action: 'Action ' + id + '.', staging: 'Shot ' + id + '.', dialogue: [], cast: cast_, props: props_ });
  const time_points = [
    { ...tp(T1, t1, props1), ...(manifests ? { frame_manifest: frame(T1, t1, props1) } : {}) },
    { ...tp(T2, t2, []), ...(manifests ? { frame_manifest: frame(T2, t2, []) } : {}) },
  ];
  return { node: BOARD, style_line: 'Warm film.', time_points, cast, props, location: undefined };
}

// The execution store takes the prepared job; the media store answers links, capability, uploads and derived pictures. Every picture is a
// small PNG; nothing is spent.
function harness({ bi = board(), wave_items = null, extraLinks = {} } = {}) {
  const h = { prepared: [] };
  const links = { ...nodeLinks(), ...extraLinks };
  const item = priceSlot(WS, boardFrameEntries({ node: BOARD, slot: 'storyboard', kind: 'board', time_point: BOARD, time_points: [T1, T2] })[0]);
  const wave = { wave_id: WAVE, workspace_id: WS, wave: 'storyboards', state: 'approved', version: 1, items: wave_items ?? [item], jobs: [], estimate_credits: item.credits };
  let derived = 0;
  h.ctx = {
    owner: OWNER, config: {},
    // The native image engine counts as configured (its key is never used: nothing is submitted here).
    replicate: {},
    providers: { list: async () => ({ connections: [] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      wave: async (owner, action, p) => (action === 'read' && p.wave_id === WAVE ? wave : null),
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        return { job_id: 'job_' + h.prepared.length, project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: links[p.node] ?? [] };
        if (action === 'media_capability') return { status: 'ready', media_id: p.media_id, object_path: 'obj/' + p.media_id, variant: 'clean', mime_type: 'image/png' };
        if (action === 'derived_reserve') { derived += 1; const media_id = mid(0x900 + derived); return { media_id, object_path: 'obj/' + media_id }; }
        if (action === 'derive_finalize') return { media_id: p.media_id, status: 'ready' };
        throw new Error('unexpected media ' + action);
      },
      download: async () => PNG,
      store: async () => {},
    },
    storyAtom: {
      boardInputs: async () => bi,
      graphFields: async () => ({ style_ref: STYLE, media_style: 'media_style', story_confirmed: true }),
    },
  };
  return h;
}
const call = (h) => prepareTool.run(h.ctx, prepareTool.input.parse({ project_id: PROJECT, wave_id: WAVE, item: BOARD + ':board_frame:' + T1, idempotency_key: 'frame-manifest-0001' }));

// The grid's plan, read from the same board the frames see.
const slotsOf = async node => {
  const l = nodeLinks()[node] ?? [];
  return { links: l, slot: s => l.find(x => x.slot === s && !x.is_stale)?.media_id };
};

test('a frame with two visible characters sends exactly those two characters’ references, and its prompt names them and not the third', async () => {
  const h = harness();
  const result = await call(h);
  assert.ok(result, 'the frame prepares');
  const spec = h.prepared[0].spec;
  const ids = spec.inputs.map(i => i.media_id);
  assert.equal(ids[0], RENDER1, 'the render comes first');
  assert.deepEqual(ids.slice(1, 3), [mid(0x201), mid(0x202)], 'Ada’s and Bo’s fronts, in billing order');
  assert.ok(!ids.includes(mid(0x203)), 'Cy, who is not visible in this frame, has no reference');
  assert.deepEqual(ids.slice(3), [STYLE, PROP_CELL], 'then the style reference, then the table this frame shows (no cast sheet for two people)');
  const prompt = spec.params?.prompt ?? spec.prompt ?? JSON.stringify(spec);
  assert.match(prompt, /Image 2 shows Ada Ash/);
  assert.match(prompt, /Image 3 shows Bo Birch/);
  assert.match(prompt, /Image 5 shows table/);
  assert.doesNotMatch(prompt, /Cy Cole/);
  // The manifest is more than a filter (audit #9): its per-person staging and camera reach the prompt.
  assert.match(prompt, /Frame manifest: Ada Ash: left, facing toward camera, standing/);
  assert.match(prompt, /Bo Birch: left, facing toward camera, standing/);
  assert.match(prompt, /Camera: medium, eye level/);
});

test('the grid: a cast member on the board but in no frame’s visible list is in no cell and no reference, and is named not_visible', async () => {
  const bi = board({ t1: ['character_ada', 'character_bo'], t2: ['character_ada', 'character_bo'] });
  const plan = await storyboardPlan(bi, slotsOf);
  assert.deepEqual(plan.compose.time_points.map(t => t.cast), [['character_ada', 'character_bo'], ['character_ada', 'character_bo']]);
  assert.deepEqual(plan.compose.cast.map(c => c.node), ['character_ada', 'character_bo']);
  assert.ok(plan.omitted.some(o => o.node === 'character_cy' && o.kind === 'cast' && o.reason === 'not_visible'), JSON.stringify(plan.omitted));
  assert.deepEqual(plan.warnings, [], 'every time point has a manifest: no warning');
  assert.ok(!JSON.stringify(plan.dissect.board.cast).includes('character_cy'), 'and the sidebar has no Cy');
});

test('the grid: a cell holds only its manifest’s visible props', async () => {
  const bi = board({ props1: [PROP.node], props: [PROP, { node: 'prop_lamp', name: 'lamp', connections: 0 }] });
  const plan = await storyboardPlan(bi, slotsOf);
  assert.deepEqual(plan.compose.time_points[0].props, [PROP.node]);
  assert.deepEqual(plan.compose.time_points[1].props, []);
});

test('the frame prompt carries one time point’s text: the current cell’s verbatim, and none of the other three cells', () => {
  const cells = ['tp123', 'tp124', 'tp125', 'tp126'].map((tp, i) => ({ time_point: tp, verbatim: ['The first cell says alpha.', 'The second cell says bravo.', 'The third cell says charlie.', 'The fourth cell says delta.'][i], dialogue: [], action: 'Action ' + i }));
  const p = boardFramePrompt({ legend: 'A001 = Table', location: true, board_context: cells, current_time_point: 'tp125' });
  assert.match(p, /The third cell says charlie\./);
  for (const other of ['alpha', 'bravo', 'delta']) assert.doesNotMatch(p, new RegExp(other));
  assert.doesNotMatch(p, /tp123|tp124|tp126/);
  assert.doesNotMatch(p, /ORDERED BOARD STORY CONTEXT/);
  assert.match(p, /CURRENT FRAME: tp125/);
});

test('the frame prompt numbers each person and prop image, in the order the inputs are sent', () => {
  const p = presetPrompt('board_frame', {
    frame_legend: 'A001 = Table', location: true, style: true, set: true,
    cast_images: [{ name: 'Ada Ash', image: mid(1) }, { name: 'Bo Birch', image: mid(2) }],
    prop_images: [{ name: 'table', image: mid(3) }],
  });
  assert.match(p, /Image 2 shows Ada Ash: their face, hair and clothes\. Image 3 shows Bo Birch: their face, hair and clothes\./);
  assert.match(p, /Image 4 shows the film look\. Image 5 shows the location/);
  assert.match(p, /Image 6 shows table: its shape, material and colour\./);
  assert.match(p, /Image 7 is an earlier frame of this same set/);
});

test('a board with no frame manifests keeps today’s plan and says so in its warnings', async () => {
  const bi = board({ manifests: false, t1: ['character_ada', 'character_bo', 'character_cy'], t2: ['character_ada'] });
  const plan = await storyboardPlan(bi, slotsOf);
  assert.deepEqual(plan.compose.cast.map(c => c.node), ['character_ada', 'character_bo', 'character_cy'], 'everyone on the board is kept');
  assert.equal(plan.warnings.length, 1);
  assert.equal(plan.warnings[0].code, 'frame_manifest_missing');
  assert.deepEqual(plan.warnings[0].time_points, [T1, T2]);
});

test('a frame without a manifest uses the legend’s people and carries frame_manifest_missing in its result', async () => {
  const bi = board({ manifests: false, t1: ['character_ada', 'character_bo', 'character_cy'], t2: ['character_ada'] });
  const h = harness({ bi });
  const result = await call(h);
  assert.deepEqual(result.data.warnings.map(w => w.code), ['frame_manifest_missing']);
  assert.equal(result.data.readiness.ready, false);
  const ids = h.prepared[0].spec.inputs.map(i => i.media_id);
  assert.ok(ids.includes(mid(0x201)) && ids.includes(mid(0x202)) && ids.includes(mid(0x203)), 'the legend names all three, so all three are sent');
  assert.ok(!ids.includes(PROP_CELL), 'no prop reference without a manifest');
});

test('a visible prop yields a prop reference input on the 3D path, after the people', async () => {
  const h = harness({ bi: board({ t1: ['character_ada'], props1: [PROP.node] }) });
  await call(h);
  const ids = h.prepared[0].spec.inputs.map(i => i.media_id);
  assert.deepEqual(ids, [RENDER1, mid(0x201), STYLE, PROP_CELL], 'render, Ada, style, then the table’s cell');
});

test('a frame takes at most 14 pictures: the first people get their own picture, the rest go in through one cast sheet', async () => {
  // Thirteen people in one frame: render + style leave room for 12 pictures, so 11 fronts and one overflow sheet for the last two.
  const many = Array.from({ length: 13 }, (_, i) => castOf('p' + i, 'Person ' + (i + 1), i + 1));
  const extraLinks = Object.fromEntries(many.map((c, i) => [c.node, linksFor(c, i + 1)]));
  const h = harness({ bi: { ...board({ t1: many.map(c => c.node), t2: [] }), cast: many }, extraLinks });
  await call(h);
  const ids = h.prepared[0].spec.inputs.map(i => i.media_id);
  assert.equal(ids.length, 14, 'render, 11 fronts, the overflow sheet, style');
  assert.deepEqual(ids.slice(1, 12), Array.from({ length: 11 }, (_, i) => mid(0x201 + i)), 'the first 11 by billing, one front each');
  assert.ok(!ids.slice(1, 12).includes(mid(0x20d)) && !ids.slice(1, 12).includes(mid(0x20c)), 'the last two are not sent as single fronts');
  assert.ok(!ids.includes(mid(0x20c)) && !ids.includes(mid(0x20d)), 'nor as their own pictures at all');
  assert.equal(ids.at(-1), STYLE, 'style is last when there is no location or set');
});

test('boardFrameJob puts the render, each cast crop, the overflow sheet, style, location, each prop cell and the set in order', () => {
  const plan = { kind: 'storyboard', board: { node: BOARD, time_points: [{ time_point: T1, verbatim: 'One', dialogue: [] }, { time_point: T2, verbatim: 'Two', dialogue: [] }], cast: [] } };
  const job = boardFrameJob({
    time_point: T1, render: 'media_render', legend: LEGEND, sheets: { cast: 'media_overflow', location: 'media_location' },
    castRefs: [{ name: 'Ada Ash', media_id: 'media_ada' }, { name: 'Bo Birch', media_id: 'media_bo' }],
    propRefs: [{ name: 'table', media_id: 'media_table' }], style: { media_id: 'media_style', node: 'media_style' }, set: 'media_set', dissect: plan, workspace_id: WS,
  });
  assert.deepEqual(job.inputs.map(i => i.media_id), ['media_render', 'media_ada', 'media_bo', 'media_overflow', 'media_style', 'media_location', 'media_table', 'media_set']);
  assert.deepEqual(job.graph.cast_images, [{ name: 'Ada Ash', image: 'media_ada' }, { name: 'Bo Birch', image: 'media_bo' }]);
  assert.deepEqual(job.graph.prop_images, [{ name: 'table', image: 'media_table' }]);
});

// A four-cell board (a frozen board context needs four cells): the first two as board(), two more with nobody in them.
const four = () => {
  const b = board();
  const more = ['time_point_0003', 'time_point_0004'].map(id => ({ time_point: id, source: 'Words ' + id + '.', action: 'Action.', staging: 'Shot.', dialogue: [], cast: [], props: [],
    frame_manifest: { time_point: id, place: null, camera: null, visible: [], props_visible: [], present_not_visible: [], source: 'staging' } }));
  return { ...b, time_points: [...b.time_points, ...more] };
};

test('with board context, a frame names only its visible characters: a legend line for a character the frame does not show never reaches the prompt', async () => {
  const bi = four();
  const { freezeBoardContext } = await import('../src/core/execution/waves.js');
  const frozen = freezeBoardContext(bi.time_points, T1);
  const item = { ...priceSlot(WS, boardFrameEntries({ node: BOARD, slot: 'storyboard', kind: 'board', time_point: BOARD, time_points: [T1, T2, 'time_point_0003', 'time_point_0004'] })[0]), ...frozen };
  const h = harness({ bi, wave_items: [item] });
  await call(h);
  const spec = h.prepared[0].spec;
  const prompt = spec.arguments.params.prompt;
  assert.match(prompt, /Ada Ash/, 'a visible character stays');
  assert.match(prompt, /Table/, 'a visible prop stays');
  assert.doesNotMatch(prompt, /Cy Cole/, 'Cy is on the board but not in this frame: his legend line is left out');
  assert.doesNotMatch(JSON.stringify(spec.graph ?? {}), /Cy Cole/);
  // B3: the frame's manifest is on the prepared spec, for the vision verdict.
  assert.deepEqual(spec.frame_manifest, bi.time_points[0].frame_manifest);
});

test('the grid’s board legend keeps only the visible people and props when every time point has a manifest', async () => {
  const { boardLegendShowing } = await import('../src/core/tools/execution.js');
  const bi = board({ t1: ['character_ada', 'character_bo'], t2: ['character_bo'] });
  const plan = await storyboardPlan(bi, slotsOf);
  const shown = boardLegendShowing(bi, plan.compose, LEGEND);
  assert.match(shown, /Ada Ash \(person\)/);
  assert.match(shown, /Bo Birch \(person\)/);
  assert.doesNotMatch(shown, /Cy Cole/, 'Cy is on the board in no cell: no line for him');
  assert.match(shown, /A004 = Table/, 'the visible table keeps its line');
  // Without a manifest on every time point the legend is what the scene gave, unchanged.
  const partial = board({ manifests: false, t1: ['character_ada'], t2: [] });
  const plan2 = await storyboardPlan(partial, slotsOf);
  assert.equal(boardLegendShowing(partial, plan2.compose, LEGEND), LEGEND);
});

test('the manifest helpers read a time point’s own manifest, or the board’s list, and say who is visible', () => {
  const m = { time_point: T2, visible: [{ node: 'character_bo' }, 'character_cy'], props_visible: [{ node: 'prop_table' }, 'prop_lamp'] };
  assert.equal(frameManifestOf({ time_points: [{ time_point: T2, frame_manifest: m }] }, T2), m);
  assert.equal(frameManifestOf({ time_points: [{ time_point: T2 }], frame_manifests: [m] }, T2), m);
  assert.equal(frameManifestOf({ time_points: [{ time_point: T1 }] }, T1), null);
  assert.deepEqual(visibleOf(m), { cast: ['character_bo', 'character_cy'], performers: [], props: ['prop_table', 'prop_lamp'], prop_names: [] });
  assert.deepEqual(visibleOf(null), { cast: [], performers: [], props: [], prop_names: [] });
});
