import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { writeFile } from 'node:fs/promises';
import sharp from 'sharp';
import { media, users, PROJECT } from './helpers.js';
import { mcpService, stack } from './stack.js';
import { storyAtom as createStoryAtom } from '../src/core/story-atom.js';
import { fakeStoryAtom } from './fake-story-atom.js';
import { assembleWorkspace, composeBoardSheets, dissectAfterIngest, resolveWorkspaceAssemblyPlan, splitBoards } from '../src/core/compose/service.js';
import { canonicalJson } from '../src/core/press.js';
import { STYLE_TRANSFER_PROMPT, styleTransferRequests } from '../src/core/compose/style-transfer.js';
import { assemblyPlan, mp4Info } from '../src/core/compose/assembly.js';
import { TURNAROUND } from '../src/core/compose/dissect.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { executionTools } from '../src/core/tools/execution.js';

const WS = 'workspace_trailer';
const solid = (width, height, color) => sharp({ create: { width, height, channels: 3, background: color } }).png().toBuffer();
const dims = async b => { const m = await sharp(b).metadata(); return [m.width, m.height]; };
// The MP4 boxes assembly reads: mvhd (timescale, duration) and one hdlr per track ('vide', 'soun').
const fakeMp4 = ({ seconds = 5, audio = true } = {}) => {
  const mvhd = Buffer.alloc(32); mvhd.write('mvhd', 0, 'latin1'); mvhd.writeUInt32BE(1000, 16); mvhd.writeUInt32BE(seconds * 1000, 20);
  const hdlr = type => { const b = Buffer.alloc(20); b.write('hdlr', 0, 'latin1'); b.write(type, 12, 'latin1'); return b; };
  return Buffer.concat([Buffer.from('ftypisom'), mvhd, hdlr('vide'), ...(audio ? [hdlr('soun')] : [])]);
};
const ok = r => { assert.equal(r.isError, undefined, r.content?.[0]?.text); return r._meta['mw/payload']; };

async function wired(t, extra = {}) {
  const sa = await fakeStoryAtom(); t.after(sa.close);
  const storyAtom = extra.storyAtom ?? (repo => {
    const base = createStoryAtom({ url: sa.url, serviceToken: sa.token, repo, log: () => {} });
    return { ...base, workspaceNodes: async () => ({ time_points: ['time_point_0001'] }),
      boardInputs: async () => ({ workspace_arrangement_present: false }) };
  });
  const s = await stack({ service: { ...mcpService, ui: '<!doctype html><title>media</title>' }, env: { SA_INTERNAL_URL: sa.url, SERVICE_TOKEN: sa.token }, ...extra, storyAtom }); t.after(s.close);
  sa.state.tokens.set(s.token, { user_id: users[0] });
  const ctx = { repo: s.repo, owner: users[0], storyAtom: { raiseFlag: async () => ({ delivered: true }), linkMedia: async () => ({ delivered: true, held: false }) } };
  let n = 0;
  // A ready media item with real bytes in storage.
  const put = async (bytes, mime_type = 'image/png', filename = 'image.png') => {
    const m = await media(s.db, 'reserve_media_upload', { project_id: PROJECT, filename, mime_type, size: bytes.length, idempotency_key: 'put-' + (++n) + '-' + Date.now() });
    await s.repo.store(m.object_path, bytes, mime_type);
    await media(s.db, 'finalize_media_upload', { project_id: PROJECT, media_id: m.media_id, idempotency_key: 'fin-' + n + '-' + Date.now() });
    return m.media_id;
  };
  const bytes = async id => s.repo.download((await s.repo.media(users[0], 'media_capability', { project_id: PROJECT, media_id: id })).object_path);
  const call = (name, args) => s.call(name, args, { client: 'chatgpt' });
  return { sa, s, ctx, put, bytes, call };
}

test('plan_boards: four time points per board, split at a location change, never at a sublocation', async t => {
  const tp = (n, location, parent_location) => ({ time_point: 'time_point_' + String(n).padStart(4, '0'), location, ...(parent_location ? { parent_location } : {}) });
  const tps = [tp(1, 'location_diner'), tp(2, 'sublocation_booth', 'location_diner'), tp(3, 'location_diner'), tp(4, 'location_street'), tp(5, 'location_street'),
    ...Array.from({ length: 8 }, (_, i) => tp(6 + i, 'location_street'))];
  assert.deepEqual(splitBoards(tps).map(b => [b.location, b.time_points.length]), [['location_diner', 3], ['location_street', 4], ['location_street', 4], ['location_street', 2]]);
  const { call } = await wired(t);
  const r = ok(await call('plan_boards', { project_id: PROJECT, workspace_id: WS, time_points: tps }));
  assert.equal(r.boards.length, 4);
});

test('compose_board_sheets: layout + location + cast + prop sheets of only what is in the board, states resolved, working files', async t => {
  const { s, put, bytes, call } = await wired(t);
  const crop = (w, h, c) => solid(w, h, c).then(put);
  const julie = { front: await crop(648, 1152, '#0a0'), back: await crop(648, 1152, '#070'), icon: await crop(752, 752, '#0f0'), eyes: await crop(752, 197, '#050') };
  const wet = { front: await crop(648, 1152, '#00a'), back: await crop(648, 1152, '#007'), icon: await crop(752, 752, '#00f') };
  const evan = { front: await crop(648, 1152, '#a00'), icon: await crop(752, 752, '#f00') };
  const absent = { front: await crop(648, 1152, '#aa0') };
  const topdown = await crop(2048, 1152, '#ccc'), icon = await crop(1024, 1024, '#999'), locket = await crop(512, 512, '#c90');
  const tps = [
    { time_point: 'time_point_0001', location: 'location_diner', time_of_day: 'night', cast: ['character_julie'], props: ['prop_locket'], action: 'Julie waits.' },
    { time_point: 'time_point_0002', location: 'location_diner', cast: ['character_julie', 'character_evan_mercer'], action: 'Evan sits down.' },
  ];
  const r = ok(await call('compose_board_sheets', { project_id: PROJECT, workspace_id: WS, node: 'board_0001', time_points: tps,
    cast: [{ node: 'character_julie', name: 'Julie', billing: 1, images: julie, states: [{ node: 'state_julie_wet', time_points: ['time_point_0001'], images: wet }] },
      { node: 'character_evan_mercer', billing: 2, images: evan }, { node: 'character_absent', billing: 3, images: absent }],
    location: { node: 'location_diner', name: 'Diner', topdown, icon }, props: [{ node: 'prop_locket', cell: locket, connections: 4 }], style_line: 'Hand-inked noir, rain-soaked streets.' }));
  // EJ 2026-10-26: the cell guide (layout sheet) → location → cast → props; the style is a sentence, not an image.
  assert.deepEqual(r.generation_inputs, [r.sheets.layout, r.sheets.location, r.sheets.cast, r.sheets.prop], 'cell guide → location → cast → props');
  assert.equal(r.style_sentence, 'Hand-inked noir, rain-soaked streets.');
  // When style_ref is passed, it becomes the 5th input image (after layout, location, cast, prop) tagged with media_style.
  const styleRefId = await crop(1024, 1024, '#555');
  const rWithStyle = ok(await call('compose_board_sheets', { project_id: PROJECT, workspace_id: WS, node: 'board_0001', time_points: tps,
    cast: [{ node: 'character_julie', name: 'Julie', billing: 1, images: julie }],
    location: { node: 'location_diner', name: 'Diner', topdown, icon }, props: [{ node: 'prop_locket', cell: locket, connections: 4 }],
    style_ref: styleRefId, style_line: 'Hand-inked noir, rain-soaked streets.' }));
  assert.deepEqual(rWithStyle.generation_inputs, [rWithStyle.sheets.layout, rWithStyle.sheets.location, rWithStyle.sheets.cast, rWithStyle.sheets.prop, styleRefId]);
  assert.deepEqual(rWithStyle.provider_inputs[4], { media_id: styleRefId, role: 'image_references', node: 'media_style' });
  // The served compositor output must be usable by the real strict provider tool schema without caller conversion.
  const prepare = executionTools.find(tool => tool.name === 'prepare_provider_job');
  const request = { project_id: PROJECT, workspace_id: WS, route: 'cast_turnaround', provider: 'higgsfield', tool: 'generate_image',
    association: { node: 'board_0001', role: 'board', workspace_id: WS }, graph: { style_line: 'Hand-inked noir, rain-soaked streets.' },
    dissect: { kind: 'turnaround' },
    idempotency_key: 'compose-handoff-0001' };
  const parsed = prepare.input.parse({ ...request, inputs: r.provider_inputs });
  assert.deepEqual(parsed.inputs.map(input => input.media_id), [r.sheets.layout, r.sheets.location, r.sheets.cast, r.sheets.prop]);
  assert.ok(parsed.inputs.every(input => input.role === 'image_references'));
  assert.equal(prepare.input.safeParse({ ...request, inputs: r.generation_inputs }).success, false, 'legacy bare ids are not provider input objects');
  assert.deepEqual(r.video_inputs_after_board, [r.sheets.location, r.sheets.cast, r.sheets.prop], 'the style reference sheet (slot 5) and the grounding video (slot 6) are added by prepareClipItem');
  assert.deepEqual(await dims(await bytes(r.sheets.layout)), [2016, 1134]);
  for (const k of ['location', 'cast', 'prop']) assert.deepEqual(await dims(await bytes(r.sheets[k])), [2048, 1152]);
  // Julie is resolved to her wet state (time_point_0001); the absent cast member is not on the sheet.
  const castRow = (await s.db.query("select metadata from public.mwcp_media where media_id=$1", [r.sheets.cast])).rows[0].metadata;
  assert.equal(castRow.internal, true);
  const sheet = await sharp(await bytes(r.sheets.cast)).raw().toBuffer({ resolveWithObject: true });
  const colors = new Set();
  for (let i = 0; i < sheet.data.length; i += 3 * 97) colors.add(sheet.data.slice(i, i + 3).join(','));
  assert.ok(colors.has('0,0,170'), 'wet front present');
  // Multi-outfit boards (71a5ccf): time_point_0002 has Julie with no state pinned, so her base (dry) outfit is on the sheet too, next to the wet one.
  assert.ok(colors.has('0,170,0'), 'dry base outfit present for the time point where no state is pinned');
  // On a board holding only the time point the state is pinned to, the state replaces the dry front.
  const only = ok(await call('compose_board_sheets', { project_id: PROJECT, workspace_id: WS, node: 'board_0002', time_points: [tps[0]],
    cast: [{ node: 'character_julie', name: 'Julie', billing: 1, images: julie, states: [{ node: 'state_julie_wet', time_points: ['time_point_0001'], images: wet }] }],
    location: { node: 'location_diner', name: 'Diner', topdown, icon }, props: [{ node: 'prop_locket', cell: locket, connections: 4 }], style_line: 'Hand-inked noir, rain-soaked streets.' }));
  const onlySheet = await sharp(await bytes(only.sheets.cast)).raw().toBuffer({ resolveWithObject: true });
  const onlyColors = new Set();
  for (let i = 0; i < onlySheet.data.length; i += 3 * 97) onlyColors.add(onlySheet.data.slice(i, i + 3).join(','));
  assert.ok(onlyColors.has('0,0,170'), 'wet front present'); assert.ok(!onlyColors.has('0,170,0'), 'dry front replaced by the state');
  assert.ok(!colors.has('170,170,0'), 'cast not in these time points stays off the sheet');
  // Working files are listed like any other media.
  const listed = ok(await call('list_media', { project_id: PROJECT })).media.map(m => m.media_id);
  for (const id of Object.values(r.sheets)) assert.ok(listed.includes(id));
  // A regenerate takes one time point on a 16:9 single-cell sheet; a comic page a 2:3 panel sheet.
  const single = ok(await call('compose_board_sheets', { project_id: PROJECT, workspace_id: WS, node: 'board_0001', layout: 'single', time_points: [tps[1]],
    cast: [{ node: 'character_evan_mercer', images: evan }] }));
  assert.deepEqual(await dims(await bytes(single.sheets.layout)), [1008, 567]);
  assert.equal(single.sheets.location, undefined);
  assert.deepEqual(prepare.input.parse({ ...request, inputs: single.provider_inputs }).inputs.map(input => input.media_id),
    [single.sheets.layout, single.sheets.cast], 'single-frame handoff omits absent location, prop and style sheets');
  assert.equal((await call('compose_board_sheets', { project_id: PROJECT, workspace_id: WS, node: 'board_0001', layout: 'single', time_points: tps })).isError, true);
  const page = ok(await call('compose_board_sheets', { project_id: PROJECT, workspace_id: WS, node: 'page_0001', layout: 'panels', time_points: tps }));
  assert.deepEqual(await dims(await bytes(page.sheets.layout)), [1024, 1536]);
  assert.deepEqual(prepare.input.parse({ ...request, inputs: page.provider_inputs }).inputs,
    [{ media_id: page.sheets.layout, role: 'image_references' }], 'layout-only handoff contains no absent-sheet placeholders');
});

test('references_missing: a board whose cast member or location lacks its reference images is refused before any sheet is stored', async t => {
  const { s, ctx, put, call } = await wired(t);
  const crop = (w, h, c) => solid(w, h, c).then(put);
  const julie = { front: await crop(648, 1152, '#0a0'), icon: await crop(752, 752, '#0f0') };
  const ghost = { icon: await crop(752, 752, '#555') };
  const topdown = await crop(2048, 1152, '#ccc');
  const tps = [{ time_point: 'time_point_0001', location: 'location_diner', cast: ['character_julie', 'character_ghost'], action: 'Julie waits.' }];
  const board = { project_id: PROJECT, workspace_id: WS, node: 'board_0001', time_points: tps,
    cast: [{ node: 'character_julie', name: 'Julie', billing: 1, images: julie }, { node: 'character_ghost', billing: 2, images: ghost }],
    location: { node: 'location_diner', name: 'Diner', topdown } };
  const count = async () => (await s.db.query('select count(*)::int as n from public.mwcp_media')).rows[0].n;
  const before = await count();
  // Refused as a whole, with the reason in the error: the ghost has no front, and the location has no icon.
  await assert.rejects(composeBoardSheets(ctx, board), err => err.message === 'references_missing'
    && JSON.stringify(err.details.entities) === JSON.stringify([
      { node: 'character_ghost', kind: 'cast', missing: ['front'] },
      { node: 'location_diner', kind: 'location', missing: ['icon'] }]));
  // The tool refuses it too, and nothing is stored: no blank sheet, no working file.
  assert.equal((await call('compose_board_sheets', board)).isError, true);
  assert.equal(await count(), before, 'nothing stored by a refused board');
});

test('after a storyboard is stored: four frames linked to their time points (snap-back) and the director board composed', async t => {
  const { s, ctx, put, bytes } = await wired(t);
  const grid = await put(await solid(2016, 1134, '#345'));
  const front = await put(await solid(648, 1152, '#0a0')), topdown = await put(await solid(2048, 1152, '#ccc'));
  const tps = [1, 2, 3, 4].map(n => ({ time_point: 'time_point_000' + n, verbatim: 'Source ' + n, dialogue: [{ speaker: 'Julie', line: 'Line ' + n }] }));
  const job = { job_id: 'job_' + 'a'.repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'storyboard', association: { node: 'board_0001', role: 'board', workspace_id: WS },
    dissect: { kind: 'storyboard', board: { time_points: tps, cast: [{ node: 'character_julie', front }], location_topdown: topdown } } } };
  const out = await dissectAfterIngest(ctx, job, { media_id: grid, bytes: await bytes(grid), mime: 'image/png' });
  assert.equal(out.media.length, 4);
  for (const [i, f] of out.media.entries()) {
    assert.deepEqual(await dims(await bytes(f.media_id)), [1008, 567]);
    const links = await media(s.db, 'node_links', { project_id: PROJECT, node: tps[i].time_point });
    assert.deepEqual(links.links.map(l => [l.role, l.time_point, l.workspace_id, l.media_id]), [['frame', tps[i].time_point, WS, f.media_id]]);
  }
  const board = await media(s.db, 'node_links', { project_id: PROJECT, node: 'board_0001' });
  assert.deepEqual(board.links.map(l => [l.role, l.slot]), [['board', 'director_board']]);
  assert.deepEqual(await dims(await bytes(out.director_board.media_id)), [5040, 2160]);
  const meta = (await s.db.query('select metadata from public.mwcp_media where media_id=$1', [out.director_board.media_id])).rows[0].metadata;
  assert.equal(meta.internal, true, 'the board keeps its stored working-file flag; it no longer hides it');
  assert.equal(meta.details.frames.length, 4);
});

test('after a turnaround or a prop grid is stored: crops and cells linked to their nodes, clean copies only', async t => {
  const { s, ctx, put, bytes } = await wired(t);
  const regions = await Promise.all(Object.values(TURNAROUND.crops).map(async (c, i) => ({ input: await solid(c.w, c.h, { r: 40 * i, g: 90, b: 10 }), left: c.x, top: c.y })));
  const sheet = await put(await sharp({ create: { width: 2048, height: 1152, channels: 3, background: '#fff' } }).composite(regions).png().toBuffer());
  const job = { job_id: 'job_' + 'b'.repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'cast_turnaround', association: { node: 'character_julie', role: 'reference', slot: 'cast_turnaround', workspace_id: WS }, dissect: { kind: 'turnaround' } } };
  const out = await dissectAfterIngest(ctx, job, { media_id: sheet, bytes: await bytes(sheet), mime: 'image/png' });
  assert.deepEqual(out.media.map(m => m.crop), ['front', 'back', 'icon', 'eyes', 'strip', 'profile_left', 'profile_right', 'back_head']);
  const links = (await media(s.db, 'node_links', { project_id: PROJECT, node: 'character_julie', tagged: true })).links;
  assert.deepEqual(links.filter(l => l.variant === 'clean').map(l => [l.role, l.slot]).sort(), [['icon', 'cast_turnaround_icon'], ['reference', 'cast_turnaround_back'], ['reference', 'cast_turnaround_back_head'],
    ['reference', 'cast_turnaround_eyes'], ['reference', 'cast_turnaround_front'], ['reference', 'cast_turnaround_profile_left'], ['reference', 'cast_turnaround_profile_right'], ['reference', 'cast_turnaround_strip']]);
  assert.equal(links.filter(l => l.variant === 'tagged').length, 0, 'no name-tagged copy is stored: it is made at dispatch');
  // Each piece carries its tag NAME · <piece> on the link (association_meta.label); the strip has none and keeps the node name.
  assert.deepEqual(links.filter(l => l.variant === 'clean' && l.association_meta?.label).map(l => l.association_meta.label).sort(),
    ['Julie · BACK', 'Julie · BACK HEAD', 'Julie · EYES', 'Julie · FRONT', 'Julie · ICON', 'Julie · L-PROFILE', 'Julie · R-PROFILE']);
  assert.deepEqual(await dims(await bytes(out.media[2].media_id)), [747, 749]);
  // Prop grid: cell 0 is the prop's icon, the others its states in order.
  const grid = await put(await solid(1024, 1024, '#c90'));
  const pjob = { job_id: 'job_' + 'c'.repeat(32), project_id: PROJECT, workspace_id: WS, spec: { route: 'prop_grid', association: { node: 'prop_locket', role: 'reference', slot: 'prop_grid', workspace_id: WS },
    dissect: { kind: 'prop_grid', cells: [{ node: 'prop_locket' }, { node: 'state_locket_open' }, { node: 'state_locket_broken' }] } } };
  const cells = await dissectAfterIngest(ctx, pjob, { media_id: grid, bytes: await bytes(grid), mime: 'image/png' });
  assert.deepEqual(cells.media.map(c => [c.cell_index, c.node]), [[0, 'prop_locket'], [1, 'state_locket_open'], [2, 'state_locket_broken']]);
  assert.deepEqual((await media(s.db, 'node_links', { project_id: PROJECT, node: 'state_locket_broken' })).links.map(l => [l.role, l.association_meta.cell_index]), [['state', 2]]);
  assert.deepEqual(await dims(await bytes(cells.media[0].media_id)), [512, 512]);
  // A prop grid cannot be prepared without saying what its cells are; the deleted storyboard route is refused outright.
  const { prepareProviderJob } = await import('../src/core/execution/jobs.js');
  await assert.rejects(prepareProviderJob(ctx, { project_id: PROJECT, route: 'prop_grid', provider: 'higgsfield', tool: 'generate_image', graph: { name: 'Locket', states: [] } }), /prop_grid_dissect_required/);
  await assert.rejects(prepareProviderJob(ctx, { project_id: PROJECT, route: 'storyboard', provider: 'higgsfield', tool: 'generate_image', graph: { style_line: 'Noir.' } }), /invalid_request/);
});

test('style transfer: each core reference edited with the workspace style ref as image 2, on the style_transfer route of the wave', () => {
  const reqs = styleTransferRequests({ project_id: PROJECT, workspace_id: WS, style_ref: 'media_' + 'e'.repeat(32), wave_id: 'wave_' + 'f'.repeat(32), idempotency_key: 'style-0001',
    references: [{ node: 'character_julie', media_id: 'media_' + '1'.repeat(32), turnaround: true }, { node: 'location_diner', media_id: 'media_' + '2'.repeat(32) }] });
  assert.equal(reqs.length, 2);
  const [a, b] = reqs;
  assert.deepEqual(a.inputs.map(i => i.media_id), ['media_' + '1'.repeat(32), 'media_' + 'e'.repeat(32)], 'original first, style reference second');
  assert.equal(a.prompt, STYLE_TRANSFER_PROMPT);
  assert.deepEqual([a.route, a.arguments.params.model, a.association.slot, a.association.workspace_id, a.item_key], ['style_transfer', 'nano_banana_2_1', 'style_transfer', WS, 'character_julie:style_transfer']);
  assert.deepEqual(a.dissect, { kind: 'turnaround' }); assert.equal(b.dissect, undefined);
  // The wave item for the same slot carries the same params, so the job is admitted under it.
  const item = priceSlot(WS, { node: 'character_julie', slot: 'style_transfer' });
  assert.equal(item.key, a.item_key);
  for (const [k, v] of Object.entries(item.params)) if (k !== 'model') assert.deepEqual(a.arguments.params[k], v, k);
});

test('arrangement resolver uses the actual stored three-pick sequence and refuses reordered, partial, or unverifiable plans', async () => {
  const workspace_id = 'workspace_julie_clean_romance_trailer_test_9_16_60s';
  const tps = ['time_point_0121','time_point_0122','time_point_0123','time_point_0124',
    'time_point_0253','time_point_0254','time_point_0255','time_point_0256',
    'time_point_0427','time_point_0428','time_point_0429','time_point_0430'];
  const picks = [
    { pick_id: 'pick_1_hook', role: 'hook', board_index: 1, time_points: tps.slice(0, 4), duration_seconds: 20 },
    { pick_id: 'pick_2_setup', role: 'setup', board_index: 2, time_points: tps.slice(4, 8), duration_seconds: 20 },
    { pick_id: 'pick_3_button', role: 'button', board_index: 3, time_points: tps.slice(8, 12), duration_seconds: 20 },
  ];
  const mediaIds = ['media_99bdfcbf8aa74c68b6ee755eb7392499','media_98fbbee5c4384ab088ba924f2a73e1a8','media_2e57e25343c240758244614aad55c2ff'];
  const jobIds = ['job_b3999967f7f94f76a3529b85f3636940','job_2fe86ba59388448d95516740c5555f99','job_1153ec8602cb4e3597b9451821dda2ca'];
  const makeCtx = ({ presence = true, rawDuration = 20, jobDuration = 20, badBoard = false, noRows = false,
    missingPickAt = null, reverseBoardIndex = false } = {}) => {
    const boardCalls = { count: 0, active: 0, maxActive: 0 };
    const links = picks.map((pick, index) => ({ node: pick.time_points[0], media_id: mediaIds[index], role: 'clip', slot: 'clip',
      workspace_id, time_point: pick.time_points[0], is_current: true, is_stale: false, created_by_job_id: jobIds[index] }));
    const jobs = Object.fromEntries(jobIds.map((job_id, index) => [job_id, {
      state: 'ingested', spec: { route: 'clip', association: { node: picks[index].time_points[0], time_point: picks[index].time_points[0],
        role: 'clip', slot: 'clip', workspace_id }, arguments: { params: { duration: jobDuration } } },
      outputs: [{ media_id: mediaIds[index], status: 'ready' }],
    }]));
    const mediaRows = Object.fromEntries(mediaIds.map((media_id, index) => [media_id, {
      media_id, job_id: jobIds[index], status: 'ready', variant: 'clean', mime_type: 'video/mp4',
    }]));
    const storyAtom = {
      workspaceNodes: async () => ({ time_points: noRows ? [] : tps }),
      boardInputs: async (_owner, request) => {
        boardCalls.count++;
        boardCalls.active++;
        boardCalls.maxActive = Math.max(boardCalls.maxActive, boardCalls.active);
        await Promise.resolve();
        const pick = picks.find(item => item.time_points.includes(request.time_point));
        const node = pick?.time_points[0] ?? request.time_point;
        const visiblePoints = pick?.time_points.filter(id => id !== missingPickAt) ?? [];
        const points = visiblePoints.map(time_point => ({ time_point })) || [{ time_point: request.time_point }];
        const stored = pick && { ...pick, time_points: visiblePoints, duration_seconds: rawDuration,
          ...(reverseBoardIndex ? { board_index: picks.length + 1 - pick.board_index } : {}) };
        const result = { workspace_arrangement_present: presence, node, pick: request.time_point === missingPickAt ? null : stored,
          time_points: badBoard && pick ? [] : (pick ? points : [{ time_point: request.time_point }]) };
        boardCalls.active--;
        return result;
      },
    };
    const repo = {
      media: async (_owner, action, p) => action === 'node_links' ? { links: links.filter(link => link.node === p.node) } :
        action === 'media_capability' ? mediaRows[p.media_id] : null,
      execution: async (_owner, _action, p) => jobs[p.job_id],
    };
    return { owner: 'user_nikoles_7770ae', storyAtom, repo, boardCalls };
  };
  const p = { project_id: 'project_9e52316482094dec84a1d050800165b3', workspace_id, clips: mediaIds };
  const current = makeCtx();
  const resolved = await resolveWorkspaceAssemblyPlan(current, p);
  assert.equal(current.boardCalls.count, 3, 'one complete Story board response covers each validated four-cell pick; no fixed group size is assumed');
  assert.equal(current.boardCalls.maxActive, 1, 'adaptive reads are sequential and do not fan out');
  assert.deepEqual(resolved.clips.map(item => [item.pick_id, item.media_id, item.frames]), [
    ['pick_1_hook', mediaIds[0], 480], ['pick_2_setup', mediaIds[1], 480], ['pick_3_button', mediaIds[2], 480],
  ]);
  assert.equal(resolved.total_frames, 1440);
  await assert.rejects(resolveWorkspaceAssemblyPlan(makeCtx(), { ...p, clips: [...mediaIds].reverse() }), /assembly_arrangement_mismatch/);
  await assert.rejects(resolveWorkspaceAssemblyPlan(makeCtx(), { ...p, clips: mediaIds.slice(0, 2) }), /assembly_arrangement_mismatch/);
  await assert.rejects(resolveWorkspaceAssemblyPlan(makeCtx({ rawDuration: '20' }), p), /assembly_pick_provenance_unavailable/);
  await assert.rejects(resolveWorkspaceAssemblyPlan(makeCtx({ jobDuration: null }), p), /assembly_pick_duration_unverifiable/);
  await assert.rejects(resolveWorkspaceAssemblyPlan(makeCtx({ badBoard: true }), p), /assembly_arrangement_mismatch/);
  await assert.rejects(resolveWorkspaceAssemblyPlan(makeCtx({ missingPickAt: 'time_point_0430' }), p), /assembly_arrangement_mismatch/,
    'every selected workspace time point must have a pick assignment');
  await assert.rejects(resolveWorkspaceAssemblyPlan(makeCtx({ reverseBoardIndex: true }), p), /workspace_arrangement_inconsistent/,
    'board indexes may not reverse the stored workspace order');
  const legacy = makeCtx({ presence: false });
  assert.equal(await resolveWorkspaceAssemblyPlan(legacy, p), null, 'explicitly absent arrangement preserves legacy full-clip path');
  assert.equal(legacy.boardCalls.count, 1, 'workspace-level absent arrangement is decided by one complete board response');
  assert.equal(await resolveWorkspaceAssemblyPlan(makeCtx({ noRows: true, presence: false }), p), null,
    'an empty graph reaches the explicit false capability through the clip job time point');
  await assert.rejects(resolveWorkspaceAssemblyPlan(makeCtx({ noRows: true }), p), /workspace_time_points_invalid/);
});

test('assembly: clips in cut order, A1 under, voiceover over, muted clips silent; stored and linked to the workspace', async t => {
  const plan = assemblyPlan({ clips: [{ path: 'c0.mp4' }, { path: 'c1.mp4', muted: true }], a1: { path: 'song.mp3' }, voiceovers: [{ path: 'vo.mp3', at_seconds: 2.5, duration_s: 3.5 }], output: 'out.mp4' });
  const fc = plan.args[plan.args.indexOf('-filter_complex') + 1];
  assert.deepEqual(plan.args.filter((_, i, a) => a[i - 1] === '-i'), ['c0.mp4', 'c1.mp4', 'song.mp3', 'vo.mp3']);
  assert.match(fc, /\[0:a\]anull/); assert.match(fc, /\[1:a\]volume=0,/);
  assert.match(fc, /\[v0\]\[a0\]\[v1\]\[a1\]concat=n=2:v=1:a=1\[vcut\]\[acut_raw\]/);
  assert.match(fc, /\[acut_raw\]volume='if\(gt\(between\(t,2\.5,6\),0\),0\.25,1\)':eval=frame\[acut\]/);
  assert.match(fc, /\[2:a\]volume=0\.5/); assert.match(fc, /\[3:a\]adelay=2500\|2500/);
  assert.match(fc, /\[acut\]\[music\]\[vo0\]amix=inputs=3:duration=first/);
  assert.equal(plan.args.at(-1), 'out.mp4');
  assert.throws(() => assemblyPlan({ clips: [], output: 'x' }), /no_clips/);

  const runs = [];
  const runFfmpeg = async args => { if (!args.includes('-frames:v')) runs.push(args); await writeFile(args.at(-1), Buffer.from('assembled-mp4')); }; // the inline poster-frame cut is not a render
  const { s, put, call } = await wired(t, { runFfmpeg });
  assert.deepEqual(mp4Info(fakeMp4({ seconds: 15 })), { has_audio: true, duration_s: 15 });
  assert.deepEqual(mp4Info(fakeMp4({ seconds: 5, audio: false })), { has_audio: false, duration_s: 5 });
  const c1 = await put(fakeMp4(), 'video/mp4', 'one.mp4'), c2 = await put(fakeMp4({ seconds: 10 }), 'video/mp4', 'two.mp4');
  const song = await put(Buffer.from('song'), 'audio/mpeg', 'song.mp3'), vo = await put(Buffer.from('voice'), 'audio/mpeg', 'vo.mp3');
  ok(await call('set_master_audio', { project_id: PROJECT, workspace_id: WS, media_id: song, duration_sec: 60, idempotency_key: 'a1-000001' }));
  ok(await call('set_clip_audio', { project_id: PROJECT, workspace_id: WS, muted: [c2], idempotency_key: 'mute-00001' }));
  const r = ok(await call('assemble_workspace', { project_id: PROJECT, workspace_id: WS, clips: [c2, c1], voiceovers: [{ media_id: vo, at_seconds: 4 }], idempotency_key: 'assemble-0001' }));
  assert.deepEqual(r.clips, [{ media_id: c2, muted: true }, { media_id: c1, muted: false }], 'cut order kept, mute applied');
  assert.equal(r.a1, song);
  const fc2 = runs[0][runs[0].indexOf('-filter_complex') + 1];
  assert.match(fc2, /\[0:a\]volume=0,/); assert.match(fc2, /\[3:a\]adelay=4000\|4000/);
  // A host retry with the same key returns the same cut; nothing renders twice.
  const again = ok(await call('assemble_workspace', { project_id: PROJECT, workspace_id: WS, clips: [c2, c1], voiceovers: [{ media_id: vo, at_seconds: 4 }], idempotency_key: 'assemble-0001' }));
  assert.equal(again.media_id, r.media_id); assert.equal(runs.length, 1);
  // A silent clip gets generated silence of its own length; a non-video media id is refused.
  const silent = await put(fakeMp4({ seconds: 7, audio: false }), 'video/mp4', 'silent.mp4');
  const r2 = ok(await call('assemble_workspace', { project_id: PROJECT, workspace_id: WS, clips: [c1, silent], idempotency_key: 'assemble-0003' }));
  assert.deepEqual(r2.clips[1], { media_id: silent, muted: false, silent: true });
  assert.deepEqual(runs[1].slice(runs[1].indexOf('-f'), runs[1].indexOf('-f') + 6), ['-f', 'lavfi', '-t', '7', '-i', 'anullsrc=r=48000:cl=stereo']);
  assert.ok(runs[1][runs[1].indexOf('-filter_complex') + 1].includes('[2:a]anull,aresample=48000[a1]'), 'the silent clip takes its sound from the generated silence');
  assert.equal((await call('assemble_workspace', { project_id: PROJECT, workspace_id: WS, clips: [song], idempotency_key: 'assemble-0004' })).isError, true);
  assert.throws(() => assemblyPlan({ clips: [{ path: 'x.mp4', has_audio: false }], output: 'o.mp4' }), /clip_duration_unknown/);
  const links = (await media(s.db, 'node_links', { project_id: PROJECT, node: WS, role: 'assembly', history: true })).links.filter(l => l.media_id === r.media_id);
  assert.deepEqual(links.map(l => [l.media_id, l.slot]), [[r.media_id, 'assembly']]);
  assert.ok(ok(await call('list_media', { project_id: PROJECT })).media.some(m => m.media_id === r.media_id), 'the cut is shown and downloadable');
  // FFmpeg missing: flagged, nothing linked.
  const broken = await wired(t, { runFfmpeg: async () => { throw Object.assign(Error('assembly_unavailable'), { status: 503 }); } });
  const clip = await broken.put(fakeMp4(), 'video/mp4', 'c.mp4');
  assert.equal((await broken.call('assemble_workspace', { project_id: PROJECT, workspace_id: WS, clips: [clip], idempotency_key: 'assemble-0002' })).isError, true);
  assert.ok(broken.sa.state.flags.some(f => f.kind === 'assembly_failed'));
});


test('assembly retry fingerprint ignores object key order in persisted JSON plans and audio', async () => {
  const baseRequest = { clips: ['media_clip'], size: { width: 480, height: 854 }, voiceovers: [] };
  const savedAudio = { a1: null, muted: ['media_muted'] };
  const savedPlan = { version: 1, workspace_id: 'workspace_test', frame_rate: 24, total_frames: 480,
    clips: [{ pick_id: 'pick_1', media_id: 'media_clip', node: 'node_clip', time_points: ['time_point_0001'],
      duration_seconds: 20, frames: 480, frozen_source_duration_seconds: 20 }] };
  const requestHash = createHash('sha256').update(canonicalJson({
    ...baseRequest, arrangement_plan: savedPlan, audio: savedAudio,
  })).digest('hex');
  const ctx = { owner: 'owner_test', repo: { media: async (_owner, action) => {
    if (action === 'node_links') return { links: [{ media_id: 'media_assembled', association_meta: {
      idempotency_key: 'assembly-key-order', assembly_request_hash: requestHash,
    } }] };
    if (action === 'media_capability') return { metadata: { details: { arrangement_plan: savedPlan } } };
    throw new Error('unexpected_media_action:' + action);
  } } };
  const reorderedPlan = { clips: [{ frozen_source_duration_seconds: 20, frames: 480, duration_seconds: 20,
    time_points: ['time_point_0001'], node: 'node_clip', media_id: 'media_clip', pick_id: 'pick_1' }],
    total_frames: 480, frame_rate: 24, workspace_id: 'workspace_test', version: 1 };
  const reorderedAudio = { muted: ['media_muted'], a1: null };
  const result = await assembleWorkspace(ctx, {
    project_id: PROJECT, workspace_id: 'workspace_test', clips: ['media_clip'], size: { height: 854, width: 480 },
    voiceovers: [], idempotency_key: 'assembly-key-order', arrangement_plan: reorderedPlan, audio_snapshot: reorderedAudio,
  }, async () => { throw new Error('renderer_must_not_run'); });
  assert.equal(result.media_id, 'media_assembled');
  assert.equal(result.repeated, true);
});
