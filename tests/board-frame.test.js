import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { boardFramePrompt } from '../src/core/prompts/presets.js';
import { presetPrompt, PRESET_ROUTES } from '../src/core/prompts/route-prompts.js';
import { frameLegend, runSceneLoop } from '../src/core/execution/spatial-scene.js';
import { worldsOn } from '../src/core/execution/spatial-client.js';
import { boardFrameEntries, priceSlot, waveItems } from '../src/core/execution/waves.js';
import { boardFrameJob } from '../src/core/tools/execution.js';
import { reviewRows } from '../src/core/execution/review.js';
import { dissectAfterIngest } from '../src/core/compose/service.js';

const WS = 'workspace_trailer';
const LEGEND = ['A001–A002 = Stone bed — A long bed.', 'A003 = Table', 'A004 = Name One (person) — Blue coat.', 'A005 = Name Two (person)'].join('\n');
const CAST = { cast: true, location: true };

test('the prompt edits the render as a surface change, and carries no action and no style placeholder', () => {
  const p = boardFramePrompt({ where: 'Room', time_of_day: 'night', legend: LEGEND, ...CAST });
  assert.ok(p.startsWith('Edit image 1.'));
  assert.match(p, /surface change only/);
  assert.match(p, /Every edge in image 1 stays where it is/);
  assert.match(p, /Room, night/);
  assert.doesNotMatch(p, /lip-sync|style reference|quadrant|cell/i);
});

test('the prompt holds the chosen camera, what the frame cuts off, and takes only materials from the place', () => {
  const p = boardFramePrompt({ legend: LEGEND, ...CAST });
  assert.match(p, /Keep its camera exactly/);
  assert.match(p, /nothing zoomed, turned or recomposed/);
  assert.match(p, /Whatever the frame cuts off in image 1 stays cut off/);
  assert.match(p, /none of them appears here/);
  assert.doesNotMatch(p, /seen from other cameras/);
  assert.doesNotMatch(p, /there is wall/);
});

test('the people are told by the name on their tag, counted, with no code', () => {
  const p = boardFramePrompt({ legend: LEGEND, ...CAST });
  assert.match(p, /exactly 2 people/);
  assert.doesNotMatch(p, /Name One|Name Two|Blue coat/);
  assert.doesNotMatch(p, /A004|A005/);
  assert.match(boardFramePrompt({ legend: 'A004 = Name One (person)', ...CAST }), /exactly 1 person\b/);
});

test('the objects keep their number labels and names, with no descriptions', () => {
  const p = boardFramePrompt({ legend: LEGEND, ...CAST });
  assert.match(p, /A001–A002 = Stone bed\n/);
  assert.match(p, /A003 = Table/);
  assert.doesNotMatch(p, /A long bed/);
  assert.match(p, /Leave every tag and label out/);
});

test('the prompt stays bare: the images say how things look', () => {
  const p = boardFramePrompt({ legend: LEGEND, ...CAST });
  assert.doesNotMatch(p, /surfaces are rich|piece of furniture|plain coloured walls/);
  assert.match(boardFramePrompt({ legend: LEGEND, ...CAST }), /^Edit image 1\. Image 1 is a render\. Keep its camera/);
});

test('the image numbers follow the images sent', () => {
  const both = boardFramePrompt({ legend: LEGEND, cast: true, location: true });
  assert.match(both, /Image 2 shows the people/);
  assert.match(both, /Image 3 is only a swatch/);
  const noCast = boardFramePrompt({ legend: LEGEND, cast: false, location: true });
  assert.doesNotMatch(noCast, /shows the people/);
  assert.match(noCast, /Image 2 is only a swatch/);
  const none = boardFramePrompt({ legend: 'A003 = Table', cast: false, location: false });
  assert.doesNotMatch(none, /Image 2|Image 3/);
  assert.match(none, /No people/);
});

test('the route builds its prompt from its fields', () => {
  assert.ok(PRESET_ROUTES.has('board_frame'));
  assert.match(presetPrompt('board_frame', { where: 'Room', frame_legend: LEGEND, cast: true, location: true }), /exactly 2 people/);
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
const waveCtx = extra => ({ owner: 'o', config: {}, storyAtom: { requiredMedia: async () => required, boardInputs: async () => ({ node: 'board_0001', cast: [], time_points: [] }) }, ...extra });

test('a storyboards wave has one item per time point with a world, and the grid without one', async () => {
  const on = await waveItems(waveCtx({ spatial: {}, worldWriter: {}, worldProjects: new Set(['p']) }), 'p', WS, 'storyboards');
  assert.deepEqual(on.items.map(i => i.route), ['board_frame', 'board_frame', 'board_frame', 'board_frame']);
  const off = await waveItems(waveCtx({}), 'p', WS, 'storyboards');
  assert.deepEqual(off.items.map(i => i.route), ['storyboard']);
});

test('a frame job sends the render, then the cast, then the location, and freezes its board', () => {
  const plan = { kind: 'storyboard', board: { node: 'board_0001', time_points: [{ time_point: 't1', verbatim: 'One', where: 'Room', time_of_day: 'night', dialogue: [] }, { time_point: 't2', verbatim: 'Two', dialogue: [] }], cast: [], location_topdown: 'media_top' } };
  const job = boardFrameJob({ time_point: 't1', render: 'media_render', legend: LEGEND, sheets: { cast: 'media_cast', location: 'media_location', prop: 'media_prop', layout: 'media_layout' }, dissect: plan, workspace_id: WS });
  assert.deepEqual(job.inputs.map(i => [i.media_id, i.role]), [['media_render', 'image_references'], ['media_cast', 'image_references'], ['media_location', 'image_references']]);
  assert.deepEqual(job.graph, { where: 'Room', time_of_day: 'night', frame_legend: LEGEND, cast: true, location: true });
  assert.deepEqual(job.dissect, { kind: 'board_frame', time_point: 't1', cell: 1, board: plan.board });
  assert.deepEqual(job.association, { node: 'board_0001', role: 'board', workspace_id: WS, association_meta: { time_point: 't1' } });
  const lone = boardFrameJob({ time_point: 't2', render: 'media_render', legend: '', sheets: { location: 'media_location' }, dissect: plan, workspace_id: WS });
  assert.deepEqual(lone.inputs.map(i => i.media_id), ['media_render', 'media_location']);
  assert.equal(lone.graph.cast, false);
  assert.equal(lone.dissect.cell, 2);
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
