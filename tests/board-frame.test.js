import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { boardFramePrompt, worldPerspectivePrompt, worldTopDownPrompt } from '../src/core/prompts/presets.js';
import { insideView, runWorldLoop } from '../src/core/execution/spatial-world.js';
import { presetPrompt, PRESET_ROUTES } from '../src/core/prompts/route-prompts.js';
import { frameLegend, runSceneLoop } from '../src/core/execution/spatial-scene.js';
import { worldsOn } from '../src/core/execution/spatial-client.js';
import { boardFrameEntries, priceSlot, waveItems, freezeBoardContext, validateBoardFrameContext, boardContextMatchesProvided } from '../src/core/execution/waves.js';
import { boardFrameJob } from '../src/core/tools/execution.js';
import { reviewRows } from '../src/core/execution/review.js';
import { dissectAfterIngest } from '../src/core/compose/service.js';

const WS = 'workspace_trailer';
const LEGEND = ['A001–A002 = Stone bed — A long bed.', 'A003 = Table', 'A004 = Name One (person) — Blue coat.', 'A005 = Name Two (person)'].join('\n');
const CAST = { cast: true, location: true };
const BOARD_SOURCE = [1, 2, 3, 4].map(n => ({
  time_point: 't' + n, source: 'Source beat ' + n + '.', action: 'Action ' + n + '.', staging: 'Shot ' + n + '.',
  story_staging: 'Staging ' + n + '.', time_of_day: 'night', sublocation_name: 'Room',
  dialogue: n === 3 ? [{ speaker: 'Julie', line: 'Keep it.', delivery: 'off_screen', full_line: 'She said: Keep it.', merged_into: 't4' }] : [],
}));

test('the prompt opens by keeping the geometry and shot, and adds no clothes or descriptions', () => {
  const p = boardFramePrompt({ where: 'Room', time_of_day: 'night', legend: LEGEND, cast: true, style: true, location: true });
  assert.ok(p.startsWith('Edit image 1. Maintain the original geometry and shot angle to create a new scene with the actors, as a new cinematic still, from the pre-conceptual placement and imaging in image 1, Room, night.'));
  assert.match(p, /Every edge in image 1 stays where it is/);
  assert.doesNotMatch(p, /lip-sync|quadrant|Blue coat|A long bed/);
});

test('the people are named by their tags and carry no codes', () => {
  const p = boardFramePrompt({ legend: LEGEND, cast: true, location: true });
  assert.match(p, /Each grey figure is the actor named on its tag, in that spot\./);
  assert.doesNotMatch(p, /Name One|Name Two|A004|A005/);
});

test('the objects keep their codes and names', () => {
  const p = boardFramePrompt({ legend: LEGEND, cast: true, location: true });
  assert.match(p, /A001–A002 = Stone bed\n/);
  assert.match(p, /A003 = Table/);
  assert.match(p, /Leave out every tag, label, ring and arrow\. No readable words or letters anywhere: signs, screens, flyers, posters and shirts stay blank or show plain shapes\.$/);
});

test('the image numbers follow the images sent, the location last', () => {
  const all = boardFramePrompt({ legend: LEGEND, cast: true, style: true, location: true });
  assert.match(all, /Image 2 shows the actors: their faces, hair and clothes\. Image 3 shows the film look\. Image 4 shows the location: its materials, architecture and light\./);
  const noStyle = boardFramePrompt({ legend: LEGEND, cast: true, location: true });
  assert.match(noStyle, /Image 3 shows the location/);
  assert.doesNotMatch(noStyle, /film look/);
  const noCast = boardFramePrompt({ legend: LEGEND, style: true, location: true });
  assert.match(noCast, /Image 2 shows the film look\. Image 3 shows the location/);
});

test('a frame with nobody in it asks for no actors', () => {
  const p = boardFramePrompt({ legend: 'A003 = Table', location: true });
  assert.ok(p.startsWith('Edit image 1. Maintain the original geometry and shot angle to create a new scene, as a new cinematic still,'));
  assert.doesNotMatch(p, /actor|figure is/);
  assert.match(p, /Image 2 shows the location/);
});

test('the prompt names no project: only the fields it is given', () => {
  const p = boardFramePrompt({ legend: '', location: false });
  assert.equal(p, 'Edit image 1. Maintain the original geometry and shot angle to create a new scene, as a new cinematic still, from the pre-conceptual placement and imaging in image 1. Every edge in image 1 stays where it is: the corner where two walls meet, the outline of each table, block and pillar, the outline of each figure. Leave out every tag, label, ring and arrow. No readable words or letters anywhere: signs, screens, flyers, posters and shirts stay blank or show plain shapes.');
});

test('the route builds its prompt from its fields', () => {
  assert.ok(PRESET_ROUTES.has('board_frame'));
  assert.match(presetPrompt('board_frame', { where: 'Room', frame_legend: LEGEND, cast: true, location: true }), /Each grey figure is the actor named on its tag/);
});

test('new frame prompts carry ordered source and correction separately from the spatial legend', () => {
  const context = [
    { time_point: 'tp123', verbatim: 'Julie has cheddar at her chin.', dialogue: [{ speaker: 'Julie', line: 'Not yet.', delivery: 'off_screen', full_line: 'Julie says: Not yet.' }] },
    { time_point: 'tp124', verbatim: 'Julie fixes it with a napkin.', dialogue: [] },
    { time_point: 'tp125', verbatim: 'The room falls quiet.', dialogue: [] },
    { time_point: 'tp126', verbatim: 'Evan looks up.', dialogue: [] },
  ];
  const p = presetPrompt('board_frame', {
    frame_legend: 'A028 = Warm pendant lamp (light)', action: 'Julie fixes it with a napkin.',
    board_context: context, current_time_point: 'tp124',
    redo_note: 'The napkin is for the cheddar at Julie’s chin.',
  });
  // Only the current frame's own text goes in (one time point per prompt): the other cells are not listed.
  assert.doesNotMatch(p, /tp123|tp125|tp126|Julie has cheddar|The room falls quiet|Evan looks up/);
  assert.match(p, /Julie fixes it with a napkin\./);
  assert.match(p, /CURRENT FRAME: tp124/);
  assert.ok(p.indexOf('PERSON\'S REVIEW CORRECTION') < p.indexOf('SPATIAL SCENE LEGEND'));
  assert.match(p, /The napkin is for the cheddar at Julie’s chin\./);
  assert.ok(p.indexOf('SPATIAL SCENE LEGEND') > p.indexOf('PERSON\'S REVIEW CORRECTION'));
  assert.match(p, /A028 = Warm pendant lamp \(light\)/);
  assert.doesNotMatch(p, /"delivery":"off_screen"/, 'the dialogue of another time point is not in this frame prompt');
});

test('a frame keeps only the legend lines it shows, a collapsed range when any of it is in view', () => {
  assert.equal(frameLegend(LEGEND, ['A002', 'A004']), 'A001–A002 = Stone bed — A long bed.\nA004 = Name One (person) — Blue coat.');
  assert.equal(frameLegend('A001–A009 = Tree', ['A005']), 'A001–A009 = Tree');
  assert.equal(frameLegend(LEGEND, ['A099']), '');
});

test('the scene gives one legend per frame from its tags', async () => {
  const tags = JSON.stringify({ frames: [{ codes: ['A003'] }, { codes: ['A004'] }] });
  const client = {
    create: async () => 'job_1', remove: async () => {},
    file: async (_j, rel) => ({ bytes: Buffer.from(rel.endsWith('.txt') ? LEGEND : rel.endsWith('tags.json') ? tags : rel) }),
    tool: async (_j, name) => ({ text: name, images: [] }),
  };
  const replies = ['```jsx\n<Scene id="scene_1" />\n```', 'DONE'];
  const luna = { write: async () => ({ text: replies.shift(), id: 'r' }) };
  const out = await runSceneLoop({ client, luna, bundle: {}, scope: '/world/place_a', cast: [], moments: [{ what: 'One' }, { what: 'Two' }] });
  assert.deepEqual(out.frameLegends, ['A003 = Table', 'A004 = Name One (person) — Blue coat.']);
});

test('single frames are only for projects with a world', () => {
  assert.equal(worldsOn({}, 'p'), false);
  assert.equal(worldsOn({ spatial: {}, worldWriter: {} }, 'p'), true);
  assert.equal(worldsOn({ spatial: {}, worldWriter: {}, worldProjects: new Set(['q']) }, 'p'), false);
  assert.equal(worldsOn({ spatial: {}, worldWriter: {}, worldProjects: new Set(['p']) }, 'p'), true);
});

test('a board becomes one priced item per time point', () => {
  const entries = boardFrameEntries({ node: 'board_0001', slot: 'storyboard', kind: 'board', time_point: 'board_0001', time_points: ['t1', 't2'] });
  assert.equal(entries.length, 2);
  const items = entries.map(e => priceSlot(WS, e));
  assert.deepEqual(items.map(i => i.key), ['board_0001:board_frame:t1', 'board_0001:board_frame:t2']);
  assert.deepEqual(items.map(i => [i.route, i.node, i.time_point, i.time_points, i.frames, i.credits]), [
    ['board_frame', 'board_0001', 't1', ['t1'], 1, 1.5], ['board_frame', 'board_0001', 't2', ['t2'], 1, 1.5]]);
  assert.notEqual(items[0].params.resolution, '2k');
});

const required = [{ node: 'board_0001', slot: 'storyboard', kind: 'board', time_point: 'board_0001', time_points: ['t1', 't2', 't3', 't4'] }];
const waveCtx = extra => ({ owner: 'o', config: {}, storyAtom: { requiredMedia: async () => required, boardInputs: async () => ({ node: 'board_0001', cast: [], time_points: BOARD_SOURCE }) }, ...extra });

test('a storyboards wave has one item per time point, with a world and without one', async () => {
  const on = await waveItems(waveCtx({ spatial: {}, worldWriter: {}, worldProjects: new Set(['p']) }), 'p', WS, 'storyboards');
  assert.deepEqual(on.items.map(i => i.route), ['board_frame', 'board_frame', 'board_frame', 'board_frame']);
  assert.deepEqual(on.items.map(i => [i.current_time_point, i.board_context.map(c => c.time_point), i.board_context_sha256.length, i.board_source_sha256.length]),
    [['t1', ['t1', 't2', 't3', 't4'], 64, 64], ['t2', ['t1', 't2', 't3', 't4'], 64, 64], ['t3', ['t1', 't2', 't3', 't4'], 64, 64], ['t4', ['t1', 't2', 't3', 't4'], 64, 64]]);
  assert.deepEqual(on.items[0].board_context[2].dialogue, [{ speaker: 'Julie', line: 'Keep it.', delivery: 'off_screen', full_line: 'She said: Keep it.', merged_into: 't4' }]);
  assert.equal(on.items[0].board_context[1].shot, 'Shot 2.');
  assert.equal(on.items[0].board_context[1].staging, 'Staging 2.');
  assert.deepEqual([on.items[0].credits, on.items[0].model], [1.5, 'nano_banana_2_1']);
  const off = await waveItems(waveCtx({}), 'p', WS, 'storyboards');
  assert.deepEqual(off.items.map(i => i.route), ['board_frame', 'board_frame', 'board_frame', 'board_frame']);
  assert.deepEqual(off.items.map(i => i.current_time_point), ['t1', 't2', 't3', 't4']);
});

test('frame context refuses changed source, retains redo source, and leaves legacy items on their old path', () => {
  const normal = freezeBoardContext(BOARD_SOURCE, 't4');
  const request = { route: 'board_frame', node: 'board_0001', time_point: 't4', ...normal };
  assert.equal(validateBoardFrameContext(request, BOARD_SOURCE).board_context_sha256, normal.board_context_sha256);
  const changed = BOARD_SOURCE.map(t => t.time_point === 't3' ? { ...t, source: 'Changed source.' } : t);
  assert.throws(() => validateBoardFrameContext(request, changed), err => err.message === 'board_context_changed');
  const metadataOnly = BOARD_SOURCE.map(t => t.time_point === 't3'
    ? { ...t, dialogue: [{ speaker: 'Julie', line: 'Keep it.', delivery: 'voiceover' }] }
    : t);
  assert.throws(() => validateBoardFrameContext(request, metadataOnly), err => err.message === 'board_context_changed',
    'delivery is part of the full basis even when line and speaker stay the same');
  const legacy = BOARD_SOURCE.map(t => ({
    time_point: t.time_point, verbatim: t.source, action: t.action, time_of_day: t.time_of_day,
    ...(t.staging ? { shot: t.staging } : {}),
    dialogue: t.dialogue.map(({ speaker, line }) => ({ speaker, line })),
  }));
  const current = freezeBoardContext(BOARD_SOURCE, 't4');
  assert.equal(boardContextMatchesProvided(legacy, current.board_context), true,
    'legacy prompt fields compare while derived shot stays in the frozen original snapshot');
  const changedProvided = BOARD_SOURCE.map(t => t.time_point === 't3' ? { ...t, action: 'Different action.' } : t);
  assert.equal(boardContextMatchesProvided(legacy, freezeBoardContext(changedProvided, 't4').board_context), false);
  const redo = freezeBoardContext(BOARD_SOURCE, 't3', { origin: 'redo_original', redo_note: 'Keep it at the chin.' });
  assert.equal(validateBoardFrameContext({ ...redo, node: 'board_0001', time_point: 't3' }, BOARD_SOURCE).redo_note, 'Keep it at the chin.');
  assert.notEqual(redo.board_context_sha256, freezeBoardContext(BOARD_SOURCE, 't3').board_context_sha256);
  assert.equal(validateBoardFrameContext({ time_point: 't3' }, changed), null, 'old approved items remain context-free');
  // D1: a board holds 1 to 6 frames, so a 3-frame board freezes its context (live run 2026-11-11: four_time_points_required on every item).
  assert.equal(freezeBoardContext(BOARD_SOURCE.slice(0, 3), 't3').board_context.length, 3);
  assert.equal(freezeBoardContext(BOARD_SOURCE.slice(0, 1), BOARD_SOURCE[0].time_point).board_context.length, 1);
  const six = [...BOARD_SOURCE, ...BOARD_SOURCE.slice(0, 2).map((t, i) => ({ ...t, time_point: 't_extra_' + i }))];
  assert.equal(freezeBoardContext(six, 't4').board_context.length, 6);
  assert.throws(() => freezeBoardContext([...six, { ...BOARD_SOURCE[0], time_point: 't_extra_7' }], 't4'), err => err.details.reason === 'board_frames_out_of_range');
  assert.throws(() => freezeBoardContext([], 't4'), err => err.details.reason === 'board_frames_out_of_range');
  assert.throws(() => freezeBoardContext(BOARD_SOURCE.map(t => ({ ...t, source: 'x'.repeat(9000) })), 't3'), err => err.details.reason === 'context_too_large');
});

test('a frame job sends the render, cast, style, then location, and freezes its board', () => {
  const plan = { kind: 'storyboard', board: { node: 'board_0001', time_points: [{ time_point: 't1', verbatim: 'One', where: 'Room', time_of_day: 'night', dialogue: [] }, { time_point: 't2', verbatim: 'Two', dialogue: [] }], cast: [], location_topdown: 'media_top' } };
  const job = boardFrameJob({ time_point: 't1', render: 'media_render', legend: LEGEND, sheets: { cast: 'media_cast', location: 'media_location', prop: 'media_prop', layout: 'media_layout' }, style: { media_id: 'media_style', node: 'style_node' }, dissect: plan, workspace_id: WS });
  assert.deepEqual(job.inputs, [{ media_id: 'media_render', role: 'image_references' }, { media_id: 'media_cast', role: 'image_references' }, { media_id: 'media_style', role: 'image_references', node: 'style_node' }, { media_id: 'media_location', role: 'image_references' }]);
  assert.deepEqual(job.graph, { where: 'Room', time_of_day: 'night', frame_legend: LEGEND, cast: true, style: true, location: true });
  assert.deepEqual(job.dissect, { kind: 'board_frame', time_point: 't1', cell: 1, board: plan.board });
  assert.deepEqual(job.association, { node: 'board_0001', role: 'board', workspace_id: WS, association_meta: { time_point: 't1' } });
  const lone = boardFrameJob({ time_point: 't2', render: 'media_render', legend: '', sheets: { location: 'media_location' }, dissect: plan, workspace_id: WS });
  assert.deepEqual(lone.inputs.map(i => i.media_id), ['media_render', 'media_location']);
  assert.equal(lone.graph.cast, false);
  assert.equal(lone.graph.style, false);
  assert.equal(lone.dissect.cell, 2);
});

test('with a world a location has no draft step, and its perspective is 16:9', async () => {
  const required2 = [{ node: 'location_a', slot: 'location_draft', kind: 'reference' }, { node: 'location_a', slot: 'location_icon', kind: 'reference' }, { node: 'location_a', slot: 'location_final', kind: 'reference' }];
  const ctx = extra => ({ owner: 'o', config: {}, storyAtom: { requiredMedia: async () => required2 }, ...extra });
  const on = await waveItems(ctx({ spatial: {}, worldWriter: {} }), 'p', WS, 'references');
  assert.deepEqual(on.items.map(i => i.route), ['location_icon', 'location_final']);
  assert.equal(on.items[0].params.aspect_ratio, '16:9');
  const off = await waveItems(ctx({}), 'p', WS, 'references');
  assert.deepEqual(off.items.map(i => i.route), ['location_draft', 'location_icon', 'location_final']);
  assert.equal(off.items[1].params.aspect_ratio, '1:1');
});

test('a top-down made after the perspective takes it as materials only, and opens with the edit', () => {
  const p = worldTopDownPrompt({ name: 'Hall', description: '', items: 'Table', style_line: 'A look.', perspective: true });
  assert.ok(p.startsWith('Edit image 1.'));
  assert.match(p, /A look\./);
  assert.match(p, /Image 2 is the same place seen from inside and carries that look: take only its materials, colours and plants from it\. It changes no position, size or framing in image 1\./);
  assert.doesNotMatch(worldTopDownPrompt({ name: 'Hall', items: 'Table' }), /Image 2/);
  assert.match(presetPrompt('location_final', { name: 'Hall', contents: [], groundingLegend: 'A001 = Table' }), /Image 2 is the same place/);
  assert.ok(worldPerspectivePrompt({ name: 'Hall', items: 'Table', lighting: 'L', style_line: 'A look.' }).startsWith('Edit image 1.'));
});

test('the camera stands in the largest room holding objects, away from them, looking along its length', () => {
  const room = { w: 30, d: 24,
    frames: [{ id: 'shell', x: 0, y: 0, w: 30, d: 24 }, { id: 'small', x: 1, y: 1, w: 9, d: 7 }, { id: 'big', x: 1, y: 8, w: 11, d: 15 }, { id: 'empty', x: 14, y: 2, w: 14, d: 20 }],
    stickers: [{ id: 'a', x: 2, y: 2 }, { id: 'b', x: 3, y: 3 }, { id: 'c', x: 4, y: 4 }, { id: 'd', x: 6, y: 10 }, { id: 'e', x: 6, y: 12 }, { id: 'top', x: 6, y: 12, stackedOn: 'e' }] };
  const v = insideView(room);
  assert.ok(v.x > 1 && v.x < 12);
  assert.ok(v.y > 8 && v.y < 23);
  assert.equal(v.x, 6.5);
  assert.ok(v.y > 20, 'at the end away from the objects');
  assert.ok(Math.abs(v.yaw) < 0.001, 'looking north along the room');
  const wide = insideView({ w: 20, d: 10, frames: [{ x: 0, y: 0, w: 20, d: 10 }], stickers: [{ x: 15, y: 5 }] });
  assert.equal(wide.y, 5);
  assert.ok(wide.x < 2, 'a room wider than deep is looked along its width');
  assert.ok(Math.abs(wide.yaw + 90) < 0.001);
  const bare = insideView({ w: 10, d: 8 });
  assert.ok(bare.x > 0 && bare.x < 10 && bare.y > 0 && bare.y < 8);
  const named = insideView(room, { x: 3, y: 20 });
  assert.equal(named.x, 3);
  assert.equal(named.y, 20);
});

test('a world keeps each shot legend apart and shoots its inside view at 16:9', async () => {
  const scope = '/world/p';
  const calls = [];
  const client = { create: async () => 'j', remove: async () => {}, bundle: async () => ({ scopes: { [scope]: { w: 10, d: 8 } } }),
    files: async (_j, prefix) => [{ path: prefix + 'shot.png' }, { path: prefix + 'shot_clean.png' }, { path: prefix + 'legend.txt' }],
    file: async (_j, rel) => ({ bytes: Buffer.from(rel.endsWith('.txt') ? (rel.startsWith('rig_top') ? 'A001 = Above' : 'A002 = Inside') : 'PNG') }),
    tool: async (_j, name, args) => { calls.push({ name, args }); return { text: name === 'spatial_apply' ? 'Lint Status: 0 Errors' : 'ok', images: [] }; } };
  const replies = ['```jsx\n<Scope />\n```', 'DONE'];
  const out = await runWorldLoop({ client, luna: { write: async () => ({ text: replies.shift(), id: 'r' }) }, location: {}, scope });
  assert.deepEqual(out.legends, { top: 'A001 = Above', view: 'A002 = Inside' });
  const renders = calls.filter(c => c.name === 'spatial_render').map(c => [c.args.target, c.args.width, c.args.height]);
  assert.deepEqual(renders, [['rig:top_view', 1024, 576], ['rig:room_view', 1024, 576]]);
});

test('a frame job shows one frame row, kept or redone on its own', async () => {
  const job = { job_id: 'job_1', item_key: 'board_0001:board_frame:t2', state: 'ingested', spec: { route: 'board_frame', association: { node: 'board_0001' }, dissect: { kind: 'board_frame', time_point: 't2', cell: 2, board: { node: 'board_0001', time_points: [{ time_point: 't1' }, { time_point: 't2' }] } } } };
  const links = [{ role: 'frame', media_id: 'media_f', association_meta: { board_node: 'board_0001', problems: [] } }];
  const ctx = { owner: 'o', repo: { execution: async () => job, media: async () => ({ links }) } };
  const rows = await reviewRows(ctx, 'p', { workspace_id: WS, jobs: [{ job_id: 'job_1' }] });
  assert.deepEqual(rows.map(r => [r.item, r.role, r.time_point, r.checks, r.preview, r.redo]), [
    ['board_0001:t2', 'frame', 't2', 'passed', { media_id: 'media_f' }, { node: 'board_0001', route: 'board_frame', time_point: 't2', time_points: ['t2'] }]]);
  const failed = await reviewRows({ ...ctx, repo: { ...ctx.repo, execution: async () => ({ ...job, state: 'provider_failed' }) } }, 'p', { workspace_id: WS, jobs: [{ job_id: 'job_1' }] });
  assert.deepEqual(failed.map(r => [r.item, r.role, r.preview, r.redo.route, r.redo.time_points]), [['job_1', 'storyboard', null, 'board_frame', ['t2']]]);
});

test('frames land on their time points, and the director board composes once all are in', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  const ctx = { repo: s.repo, owner: users[0], storyAtom: { raiseFlag: async () => ({ delivered: true }), linkMedia: async () => ({ delivered: true, held: false }) } };
  let n = 0;
  const put = async bytes => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'image.png', mime_type: 'image/png', size: bytes.length, idempotency_key: 'put-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, 'image/png');
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + n + '-' + Date.now() });
    return m.media_id;
  };
  const picture = () => sharp({ create: { width: 1376, height: 768, channels: 3, background: '#345' } }).png().toBuffer();
  const tps = [{ time_point: 'time_point_0001', verbatim: 'One', dialogue: [] }, { time_point: 'time_point_0002', verbatim: 'Two', dialogue: [] }];
  const board = { node: 'board_0001', time_points: tps, cast: [] };
  const run = async (tp, cell) => {
    const bytes = await picture();
    const media_id = await put(bytes);
    const job = { job_id: 'job_' + String(cell).repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'board_frame', association: { node: 'board_0001', role: 'board', workspace_id: WS }, dissect: { kind: 'board_frame', time_point: tp, cell, board } } };
    return dissectAfterIngest(ctx, job, { media_id, bytes, mime: 'image/png' });
  };
  const first = await run('time_point_0001', 1);
  assert.equal(first.media.length, 1);
  assert.equal(first.director_board, undefined);
  const links = await media(s.db, 'node_links', { project_id: PROJECT, node: 'time_point_0001' });
  assert.deepEqual(links.links.map(l => [l.role, l.slot, l.time_point, l.association_meta.board_node, l.association_meta.cell]), [['frame', 'storyboard_frame', 'time_point_0001', 'board_0001', 1]]);
  const second = await run('time_point_0002', 2);
  assert.ok(second.director_board.media_id);
  const made = await media(s.db, 'node_links', { project_id: PROJECT, node: 'board_0001' });
  assert.deepEqual(made.links.map(l => [l.role, l.slot]), [['board', 'director_board']]);
});

test('the world writer is told real shapes come first and hung things take a height', async () => {
  const seen = [];
  const client = { create: async () => 'j', remove: async () => {}, bundle: async () => ({ scopes: { '/world/p': { w: 10, d: 8 } } }),
    files: async (_j, prefix) => [{ path: prefix + 'shot.png' }, { path: prefix + 'shot_clean.png' }, { path: prefix + 'legend.txt' }],
    file: async (_j, rel) => ({ bytes: Buffer.from(rel.endsWith('.txt') ? 'A001 = X' : 'PNG') }),
    tool: async (_j, name) => ({ text: name === 'spatial_apply' ? 'Lint Status: 0 Errors' : 'ok', images: [] }) };
  const replies = ['```jsx\n<Scope />\n```', 'DONE'];
  await runWorldLoop({ client, luna: { write: async ({ instructions }) => { seen.push(instructions); return { text: replies.shift(), id: 'r' }; } }, location: {}, scope: '/world/p' });
  assert.match(seen[0], /an object with no form draws as a plain block/);
  assert.match(seen[0], /meta=\{\{ form: "counter", material: "dark_wood" \}\}/);
  assert.match(seen[0], /Anything that hangs or is mounted takes z/);
  assert.match(seen[0], /An open-air place/);
  assert.match(seen[0], /Every object names its material/);
});

test('in an open-air place the inside view stands on the ground, not on the water or in a building', () => {
  const place = { w: 30, d: 20,
    frames: [{ id: 'sea', x: 0, y: 0, w: 30, d: 8, fill: 'water_canal', stroke: 'none' }, { id: 'ground', x: 0, y: 8, w: 30, d: 12, fill: 'stone_flagstone', stroke: 'none' },
      { id: 'shop', x: 1, y: 15, w: 8, d: 4.5, fill: 'concrete_pad', stroke: 'wall_brick_exterior' }, { id: 'shop2', x: 10, y: 15, w: 10, d: 4.5, fill: 'concrete_pad', stroke: 'wall_brick_exterior' }],
    stickers: [{ id: 'sheet', x: 15, y: 3.5 }, { id: 'stand', x: 5, y: 11 }, { id: 'table', x: 14, y: 12 }] };
  const v = insideView(place);
  assert.ok(v.y > 8 && v.y < 15, 'on the ground in front of the buildings');
  assert.ok(v.x > 20, 'at the end away from its objects');
  assert.ok(Math.abs(v.yaw - 90) < 0.001 || Math.abs(v.yaw + 90) < 0.001, 'looking along it');
});

test('a walled shell with rooms inside is still not where the inside view stands', () => {
  const place = { w: 20, d: 20,
    frames: [{ id: 'shell', x: 0, y: 0, w: 20, d: 20, fill: 'hardwood_oak', stroke: 'wall_drywall' }, { id: 'room', x: 2, y: 2, w: 6, d: 8, fill: 'hardwood_oak', stroke: 'wall_drywall' }],
    stickers: [{ id: 'loose', x: 15, y: 15 }, { id: 'in', x: 4, y: 4 }] };
  const v = insideView(place);
  assert.ok(v.x > 2 && v.x < 8 && v.y > 2 && v.y < 10);
});

test('after a look the world writer is told how big the place is and how much is in it', async () => {
  const seen = [];
  const client = { create: async () => 'j', remove: async () => {}, bundle: async () => ({ scopes: { '/world/p': { w: 30, d: 20, stickers: [{ id: 'a', type: 'FURN_DESK' }, { id: 'b', type: 'FURN_DESK' }] } } }),
    files: async (_j, prefix) => [{ path: prefix + 'shot.png' }, { path: prefix + 'shot_clean.png' }, { path: prefix + 'legend.txt' }],
    file: async (_j, rel) => ({ bytes: Buffer.from(rel.endsWith('.txt') ? 'A001 = X' : 'PNG') }),
    tool: async (_j, name) => ({ text: name === 'spatial_apply' ? 'Lint Status: 0 Errors' : 'ok', images: [] }) };
  const replies = ['```jsx\n<Scope />\n```', 'DONE'];
  await runWorldLoop({ client, luna: { write: async ({ content }) => { seen.push(content); return { text: replies.shift(), id: 'r' }; } }, location: {}, scope: '/world/p' });
  assert.match(JSON.stringify(seen[1]), /30 by 20 metres and holds 2 objects/);
});

test('the object list ends before the next instruction starts', () => {
  const prompt = boardFramePrompt({ legend: 'A001 = Table — a table\nA002 = Chair — a chair' });
  assert.ok(prompt.includes('A002 = Chair. Leave out'), prompt);
});

test('after a look the world writer is told which objects still draw as plain blocks', async () => {
  const seen = [];
  const stickers = [{ id: 'bare', type: 'CUSTOM' }, { id: 'cube', type: 'CUSTOM', meta: { shape3d: 'cube' } }, { id: 'named', type: 'CUSTOM', meta: { form: 'crate' } }, { id: 'round', type: 'CUSTOM', meta: { shape3d: 'cylinder' } }, { id: 'built', type: 'FURN_DESK' }];
  const client = { create: async () => 'j', remove: async () => {}, bundle: async () => ({ scopes: { '/world/p': { w: 10, d: 8, stickers } } }),
    files: async (_j, prefix) => [{ path: prefix + 'shot.png' }, { path: prefix + 'shot_clean.png' }, { path: prefix + 'legend.txt' }],
    file: async (_j, rel) => ({ bytes: Buffer.from(rel.endsWith('.txt') ? 'A001 = X' : 'PNG') }),
    tool: async (_j, name) => ({ text: name === 'spatial_apply' ? 'Lint Status: 0 Errors' : 'ok', images: [] }) };
  const replies = ['```jsx\n<Scope />\n```', 'DONE'];
  await runWorldLoop({ client, luna: { write: async ({ content }) => { seen.push(content); return { text: replies.shift(), id: 'r' }; } }, location: {}, scope: '/world/p' });
  const words = JSON.stringify(seen[1]);
  assert.match(words, /still draw as plain blocks[^"]*bare, cube/);
  assert.doesNotMatch(words, /named|round|built/);
});

test('nothing is said about plain blocks when there are none', async () => {
  const seen = [];
  const client = { create: async () => 'j', remove: async () => {}, bundle: async () => ({ scopes: { '/world/p': { w: 10, d: 8, stickers: [{ id: 'named', type: 'CUSTOM', meta: { form: 'crate' } }] } } }),
    files: async (_j, prefix) => [{ path: prefix + 'shot.png' }, { path: prefix + 'shot_clean.png' }, { path: prefix + 'legend.txt' }],
    file: async (_j, rel) => ({ bytes: Buffer.from(rel.endsWith('.txt') ? 'A001 = X' : 'PNG') }),
    tool: async (_j, name) => ({ text: name === 'spatial_apply' ? 'Lint Status: 0 Errors' : 'ok', images: [] }) };
  const replies = ['```jsx\n<Scope />\n```', 'DONE'];
  await runWorldLoop({ client, luna: { write: async ({ content }) => { seen.push(content); return { text: replies.shift(), id: 'r' }; } }, location: {}, scope: '/world/p' });
  assert.doesNotMatch(JSON.stringify(seen[1]), /plain blocks/);
});
