import test from 'node:test';
import assert from 'node:assert/strict';
import sharp from 'sharp';
import { media as dbMedia, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { executionTools, storyboardPlan, clipInputOrder } from '../src/core/tools/execution.js';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { EXPLORATION_SLOT } from '../src/core/execution/exploration-import.js';
import { GROUNDING_SENTENCE } from '../src/core/execution/grounding.js';
import { shotLayoutSheet, layoutCells } from '../src/core/compose/layout-sheet.js';
import { composeBoardSheets } from '../src/core/compose/service.js';
import { locationDraftPrompt } from '../src/core/prompts/presets.js';
import { orderPresetInputs } from '../src/core/prompts/route-prompts.js';

// Grounding media (optional): location reference images, storyboard cell frames, a clip grounding video. Absent = everything as before.
const OWNER = 'user_julie_writer';
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const [EXPL, TOP, LEFT, RIGHT] = [media('e'), media('1'), media('2'), media('3')];
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
const GRAPH = { name: 'THE LAST LIGHT BAR', style_line: 'Graphic noir.', contents: ['jukebox'] };
const prepareJob = executionTools.find(t => t.name === 'prepare_provider_job');
const prepareWave = executionTools.find(t => t.name === 'prepare_wave_item');

function harness(links = {}) {
  const h = { prepared: [], links, linked: [] };
  h.ctx = {
    owner: OWNER, config: { executionEnabled: true },
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL], call: async () => { throw new Error('never called'); } }) },
    repo: {
      execution: async (owner, action, p) => { h.prepared.push(p); return { job_id: 'job_1', project_id: p.project_id, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] }; },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: h.links[p.node] ?? [] };
        if (action === 'media_capability') return { status: 'ready', media_id: p.media_id };
        if (action === 'node_link') {
          const l = { link_id: 'link_' + (h.linked.length + 1), node: p.node, media_id: p.media_id, role: p.role, slot: p.slot, workspace_id: p.workspace_id, is_stale: false, is_current: true, idempotency_key: p.idempotency_key };
          h.linked.push(l); (h.links[p.node] ??= []).push(l);
          return { links: [l] };
        }
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async () => ({}), linkMedia: async () => ({ delivered: true, held: false }) },
  };
  return h;
}
const grounded = (slot, media_id) => ({ slot, role: 'board', media_id, is_stale: false });
const job = (extra = {}) => ({ project_id: PROJECT, idempotency_key: 'grounding-prepare-0001', provider: 'higgsfield', tool: 'generate_image', route: 'location_draft',
  prompt_field: 'params.prompt', arguments: { params: {} }, node: 'location_bar', graph: GRAPH, ...extra });
const sent = h => h.prepared.at(-1).spec;

// ---------------------------------------------------------------- (a) location reference
test('location_draft: grounding images follow the exploration picture in order, untagged, and the prompt names them', async () => {
  const h = harness({ location_bar: [grounded('grounding_right', RIGHT), grounded('grounding_top_down', TOP), grounded('grounding_left', LEFT),
    { slot: EXPLORATION_SLOT, role: 'reference', media_id: EXPL, rebase: true, is_stale: false }] });
  await prepareProviderJob(h.ctx, job());
  const spec = sent(h);
  assert.deepEqual(spec.inputs, [{ role: 'image_references', media_id: EXPL, node: 'location_bar' }, { role: 'image_references', media_id: TOP }, { role: 'image_references', media_id: LEFT }, { role: 'image_references', media_id: RIGHT }]);
  assert.deepEqual(spec.arguments.params.medias.map(m => m.value), [EXPL, TOP, LEFT, RIGHT]);
  assert.ok(spec.arguments.params.prompt.includes('Images 2–4 are grounding renders of this place (top-down, then left and right perspective views): match their layout, structure and proportions exactly; take no colour, style or lighting from them.'));
});

test('location_draft: without an exploration picture the grounding images are images 1–3; absent grounding leaves the job unchanged', async () => {
  const withG = harness({ location_bar: [grounded('grounding_top_down', TOP), grounded('grounding_left', LEFT), grounded('grounding_right', RIGHT)] });
  await prepareProviderJob(withG.ctx, job());
  assert.ok(sent(withG).arguments.params.prompt.includes('Images 1–3 are grounding renders'));
  assert.equal(sent(withG).inputs.length, 3);
  const none = harness({ location_bar: [{ ...grounded('grounding_top_down', TOP), is_stale: true }] });
  await prepareProviderJob(none.ctx, job());
  assert.equal(sent(none).inputs, undefined, 'a stale grounding link is not read');
  assert.equal(sent(none).arguments.params.prompt, locationDraftPrompt({ style_line: GRAPH.style_line, name: GRAPH.name, contents: GRAPH.contents }).trim());
  assert.ok(!sent(none).arguments.params.prompt.includes('grounding'));
});

test('orderPresetInputs and the prompt: exploration first, then up to three grounding; a fourth is refused', () => {
  const g = n => ({ role: 'image_references', media_id: media(n), step: 'grounding' }), ex = { role: 'image_references', media_id: EXPL, step: 'exploration' };
  assert.deepEqual(orderPresetInputs('location_draft', [g(1), ex, g(2)]).map(i => i.step), ['exploration', 'grounding', 'grounding']);
  assert.throws(() => orderPresetInputs('location_draft', [g(1), g(2), g(3), g(4)]), /location_draft_inputs/);
  assert.equal(locationDraftPrompt({ style_line: 's', name: 'n', grounding: 1 }).includes('Image 1 is a grounding render of this place:'), true);
});

// ---------------------------------------------------------------- (b) storyboard cell
const m = c => 'media_' + c.repeat(32);
const tpNode = n => 'time_point_000' + n;
const bi = { node: tpNode(1), style_line: 'Warm film.', cast: [], props: [],
  time_points: [1, 2, 3, 4].map(n => ({ time_point: tpNode(n), source: 'Beat ' + n + '.', cast: [], props: [], dialogue: [] })) };
const slotsOf = links => async node => { const l = links[node] ?? []; return { links: l, slot: s => l.find(x => x.slot === s && !x.is_stale)?.media_id }; };

test('storyboardPlan puts grounding_media on the time point that has a grounding_frame', async () => {
  const { compose } = await storyboardPlan(bi, slotsOf({ [tpNode(2)]: [grounded('grounding_frame', m('a'))], [tpNode(3)]: [{ ...grounded('grounding_frame', m('b')), is_stale: true }] }));
  assert.deepEqual(compose.time_points.map(t => t.grounding_media), [undefined, m('a'), undefined, undefined]);
  const plain = await storyboardPlan(bi, slotsOf({}));
  assert.ok(plain.compose.time_points.every(t => !('grounding_media' in t)));
});

test('layout sheet: a grounded cell differs from the plain sheet, the other cells stay identical, no grounding is byte-identical', async () => {
  const tps = bi.time_points.map(t => ({ ...t, source: undefined, action: 'Beat.' }));
  const plain = await shotLayoutSheet(tps), again = await shotLayoutSheet(tps, null);
  assert.ok(plain.bytes.equals(again.bytes), 'no grounding: byte-identical');
  const pic = await sharp({ create: { width: 640, height: 360, channels: 3, background: '#d02020' } }).png().toBuffer();
  const g = await shotLayoutSheet(tps, [null, pic, null, null]);
  const raw = async b => sharp(b).ensureAlpha().raw().toBuffer({ resolveWithObject: true });
  const [a, b] = [await raw(plain.bytes), await raw(g.bytes)];
  const cells = layoutCells(tps, { cols: 2, rows: 2, width: 2016, height: 1134 });
  const diff = c => { let n = 0; for (let y = c.y; y < c.y + c.height; y++) for (let x = c.x; x < c.x + c.width; x++) { const i = (y * a.info.width + x) * 4; if (a.data[i] !== b.data[i] || a.data[i + 1] !== b.data[i + 1] || a.data[i + 2] !== b.data[i + 2]) n++; } return n; };
  assert.deepEqual(cells.map(c => diff(c) > 0), [false, true, false, false], 'only cell 2 changed');
  const mid = ((cells[1].y + Math.round(cells[1].height * 0.9)) * a.info.width + cells[1].x + Math.round(cells[1].width * 0.5)) * 4;
  assert.ok(b.data[mid] > b.data[mid + 1] + 60, 'the grounding picture (red) shows in the cell');
});

test('composeBoardSheets draws a time point grounding_media into its cell and reports it in layout_cells', async t => {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token } }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const ctx = { repo: s.repo, owner: users[0], storyAtom: { raiseFlag: async () => ({ delivered: true }), linkMedia: async () => ({ delivered: true, held: false }) } };
  let n = 0;
  const put = async bytes => {
    const r = await dbMedia(s.db, 'reserve_media_upload', { project_id: PROJECT, filename: 'g.png', mime_type: 'image/png', size: bytes.length, idempotency_key: 'put-' + (++n) + '-' + Date.now() });
    await s.repo.store(r.object_path, bytes, 'image/png');
    await dbMedia(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: r.media_id, idempotency_key: 'fin-' + n + '-' + Date.now() });
    return r.media_id;
  };
  const bytes = async id => s.repo.download((await s.repo.media(users[0], 'media_capability', { project_id: PROJECT, media_id: id })).object_path);
  const pic = await put(await sharp({ create: { width: 640, height: 360, channels: 3, background: '#d02020' } }).png().toBuffer());
  const tps = [1, 2].map(i => ({ time_point: tpNode(i), action: 'Beat ' + i + '.', cast: [], props: [] }));
  const base = { project_id: PROJECT, workspace_id: 'workspace_trailer', node: 'board_0001', layout: 'shots', cast: [], props: [] };
  const plain = await composeBoardSheets(ctx, { ...base, time_points: tps });
  const withG = await composeBoardSheets(ctx, { ...base, time_points: [tps[0], { ...tps[1], grounding_media: pic }] });
  assert.deepEqual(withG.layout_cells.map(c => c.grounding_media), [undefined, pic]);
  assert.ok(plain.layout_cells.every(c => !('grounding_media' in c)));
  assert.ok(!(await bytes(plain.sheets.layout)).equals(await bytes(withG.sheets.layout)));
});

// ---------------------------------------------------------------- (c) clip input 6
test('clipInputOrder: the grounding video is the sixth input (video_references, Grounding Video); without it there are five', () => {
  const base = { dirBoard: media('b'), sheets: { location: media('l'), cast: media('c'), prop: media('p') }, bi: {}, styleRef: media('s'), styleNode: 'media_style' };
  const six = clipInputOrder({ ...base, grounding: media('4') });
  assert.equal(six.orderedInputs.length, 6);
  assert.deepEqual(six.orderedInputs.at(-1), { media_id: media('4'), role: 'video_references', label: 'Grounding Video' });
  assert.equal(clipInputOrder(base).orderedInputs.length, 5);
});

// ---------------------------------------------------------------- (d) tools/list
test('tools/list shows grounding_media on prepare_wave_item, prepare_provider_job and compose_board_sheets time points, each with the sentence', async t => {
  const s = await stack(); t.after(s.close);
  const tools = (await s.rpc('tools/list', {}, { client: 'chatgpt' })).body.result.tools;
  const by = name => tools.find(x => x.name === name);
  for (const name of ['prepare_wave_item', 'prepare_provider_job']) {
    const g = by(name).inputSchema.properties.grounding_media;
    assert.ok(g, name);
    assert.ok(g.description.includes(GROUNDING_SENTENCE));
    assert.deepEqual(Object.keys(g.properties), ['top_down', 'left', 'right', 'cells', 'video']);
    for (const k of Object.keys(g.properties)) assert.ok(g.properties[k].description.includes(GROUNDING_SENTENCE), name + '.' + k);
    assert.equal(g.additionalProperties, false);
    assert.ok(by(name).description.includes(GROUNDING_SENTENCE));
  }
  const cell = by('compose_board_sheets').inputSchema.properties.time_points.items.properties.grounding_media;
  assert.ok(cell.description.includes(GROUNDING_SENTENCE));
  assert.ok(by('link_node_media').description.includes('grounding_top_down') && by('link_node_media').description.includes(GROUNDING_SENTENCE));
});

// ---------------------------------------------------------------- (e) route fit, linking
test('a key that does not fit the route is refused before anything is linked', async () => {
  const h = harness();
  const parse = x => prepareJob.input.parse(job(x));
  await assert.rejects(prepareJob.run(h.ctx, parse({ grounding_media: { video: media('4') } })), err => err.message === 'grounding_media_route_mismatch' && err.status === 400 && err.details.keys[0] === 'video');
  await assert.rejects(prepareJob.run(h.ctx, parse({ grounding_media: { cells: [{ time_point: tpNode(1), media_id: media('4') }] } })), /grounding_media_route_mismatch/);
  assert.equal(h.linked.length, 0);
  assert.equal(h.prepared.length, 0);
});

test('prepare_provider_job on location_draft links the given grounding as board links (keyed) and then reads them', async () => {
  const h = harness();
  await prepareJob.run(h.ctx, prepareJob.input.parse(job({ workspace_id: 'workspace_trailer', grounding_media: { top_down: TOP, left: LEFT } })));
  assert.deepEqual(h.linked.map(l => [l.node, l.slot, l.role, l.media_id, l.workspace_id, l.idempotency_key]),
    [['location_bar', 'grounding_top_down', 'board', TOP, 'workspace_trailer', 'grounding-grounding_top_down-location_bar-' + TOP], ['location_bar', 'grounding_left', 'board', LEFT, 'workspace_trailer', 'grounding-grounding_left-location_bar-' + LEFT]]);
  assert.deepEqual(sent(h).inputs, [{ role: 'image_references', media_id: TOP }, { role: 'image_references', media_id: LEFT }]);
  assert.ok(sent(h).arguments.params.prompt.includes('Images 1–2 are grounding renders of this place:'));
});

test('storyboard cells must be time points of the board', async () => {
  const h = harness();
  const dissect = { kind: 'storyboard', board: { time_points: [1, 2].map(n => ({ time_point: tpNode(n), verbatim: 'x' })) } };
  const run = cells => prepareJob.run(h.ctx, prepareJob.input.parse(job({ route: 'storyboard', node: tpNode(1), dissect, grounding_media: { cells } })));
  await assert.rejects(run([{ time_point: tpNode(3), media_id: media('4') }]), err => err.message === 'grounding_media_time_point_not_on_board' && err.status === 400);
  assert.equal(h.linked.length, 0);
  await run([{ time_point: tpNode(2), media_id: media('4') }]);
  assert.deepEqual(h.linked.map(l => [l.node, l.slot, l.role]), [[tpNode(2), 'grounding_frame', 'board']]);
});

test('prepare_wave_item takes grounding_media with known keys only', () => {
  const base = { project_id: PROJECT, wave_id: 'wave_' + '1'.repeat(32), item: 'character_julie:cast_turnaround', idempotency_key: 'wave-prepare-0001' };
  assert.equal(prepareWave.input.safeParse({ ...base, grounding_media: { left: media('1') } }).success, true);
  assert.equal(prepareWave.input.safeParse({ ...base, grounding_media: { bogus: media('1') } }).success, false);
});

test('a director board or working sheet is accepted as grounding media like any other media', async () => {
  const h = harness();
  const base = h.ctx.repo.media;
  h.ctx.repo.media = async (owner, action, p) => (action === 'media_capability' ? { status: 'ready', media_id: p.media_id, metadata: { kind: 'morpheus.director_board/v1', internal: true } } : base(owner, action, p));
  await prepareJob.run(h.ctx, prepareJob.input.parse(job({ grounding_media: { top_down: TOP } }))).catch(e => assert.doesNotMatch(e.message, /board_internal/));
  assert.ok(h.linked.length > 0, 'the board was linked as grounding');
});
