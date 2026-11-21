// Frames 2 to 4 of a board take its painted frame 1 as a same-set picture, so the walls, furniture, materials and light match across
// the board (Nik 2026-11-05, "Yes, bring them back"; benched in web-verify/evidence/quick-wins/3-set-carry). When frame 1 is in the same
// wave, they wait for its result. Structure only: which frame is first comes from the board's cells, never from words.
import test from 'node:test';
import assert from 'node:assert/strict';
import { boardFramePrompt } from '../src/core/prompts/presets.js';
import { presetPrompt } from '../src/core/prompts/route-prompts.js';
import { boardFrameJob, boardSetPicture, frameOneDone } from '../src/core/tools/execution.js';
import { requeueWaiting } from '../src/core/queue.js';
import { PROCESS_VERSIONS } from '../src/core/execution/process-versions.js';

const LEGEND = 'A001 = Table\nA002 = Name One (person)';
const plan = { kind: 'storyboard', board: { node: 'board_0001', time_points: ['t1', 't2', 't3', 't4'].map(time_point => ({ time_point, verbatim: '', dialogue: [] })), cast: [] } };
const WAVE = 'wave_' + 'a'.repeat(32);
const items = [{ key: 'b:t1', route: 'board_frame', time_point: 't1' }, { key: 'b:t2', route: 'board_frame', time_point: 't2' }];
const kept = { node: 't1', slot: 'storyboard_frame', role: 'frame', media_id: 'media_frame_one', is_stale: false, is_current: true };
const ctxWith = (wave, links = []) => ({ owner: 'o', repo: { wave: async () => wave, media: async () => ({ links }) } });

test('the same-set picture comes last, after the location, and keeps every place in image 1', () => {
  const p = boardFramePrompt({ legend: LEGEND, cast: true, style: true, location: true, set: true });
  assert.match(p, /Image 4 shows the location: its materials, architecture and light\. Image 5 is an earlier frame of this same set, seen from another camera: take only the look of its walls, furniture, materials and light\. It changes no position, size or framing in image 1\./);
  assert.doesNotMatch(boardFramePrompt({ legend: LEGEND, cast: true, location: true }), /same set/);
});

test("a frame job sends frame 1's picture last and says so", () => {
  const job = boardFrameJob({ time_point: 't2', render: 'media_render', legend: LEGEND, sheets: { cast: 'media_cast', location: 'media_location' }, style: { media_id: 'media_style', node: 'style_node' }, set: 'media_frame_one', dissect: plan, workspace_id: 'workspace_one' });
  assert.deepEqual(job.inputs.map(i => i.media_id), ['media_render', 'media_cast', 'media_style', 'media_location', 'media_frame_one']);
  assert.equal(job.graph.set, true);
  assert.match(presetPrompt('board_frame', job.graph), /Image 5 is an earlier frame of this same set/);
});

test('frame 1 still painting in the same wave: the frame waits for it', async () => {
  const wave = { items, jobs: [{ job_id: 'job_1', item_key: 'b:t1', state: 'running' }] };
  const r = await boardSetPicture(ctxWith(wave, [kept]), { project_id: 'p', workspace_id: 'w', wave_id: WAVE, first: 't1' });
  assert.deepEqual(r, { set: null, waiting: { step: 'set', node: 't1', slot: 'storyboard_frame', wave_id: WAVE, item: 'b:t1' } });
});

test("frame 1 painted in the same wave: its picture is the set", async () => {
  const wave = { items, jobs: [{ job_id: 'job_0', item_key: 'b:t1', state: 'provider_failed' }, { job_id: 'job_1', item_key: 'b:t1', state: 'ingested' }] };
  assert.deepEqual(await boardSetPicture(ctxWith(wave, [kept]), { project_id: 'p', workspace_id: 'w', wave_id: WAVE, first: 't1' }), { set: 'media_frame_one', waiting: null });
});

test('frame 1 failed, was refused, or is not in the wave: the kept frame 1 is the set, or none', async () => {
  const failed = { items, jobs: [{ job_id: 'job_1', item_key: 'b:t1', state: 'provider_failed' }] };
  assert.deepEqual(await boardSetPicture(ctxWith(failed, [kept]), { project_id: 'p', workspace_id: 'w', wave_id: WAVE, first: 't1' }), { set: 'media_frame_one', waiting: null });
  const refused = { items, jobs: [] };
  assert.deepEqual(await boardSetPicture(ctxWith(refused, []), { project_id: 'p', workspace_id: 'w', wave_id: WAVE, first: 't1' }), { set: null, waiting: null });
  const other = { items: [items[1]], jobs: [] };
  assert.deepEqual(await boardSetPicture(ctxWith(other, [kept]), { project_id: 'p', workspace_id: 'w', wave_id: WAVE, first: 't1' }), { set: 'media_frame_one', waiting: null });
});

test("frame 1 is done when its item's latest job is final", () => {
  assert.equal(frameOneDone({ jobs: [{ item_key: 'b:t1', state: 'queued' }] }, 'b:t1'), false);
  assert.equal(frameOneDone({ jobs: [{ item_key: 'b:t1', state: 'ingested' }] }, 'b:t1'), true);
  assert.equal(frameOneDone({ jobs: [{ item_key: 'b:t1', state: 'cancelled' }] }, 'b:t1'), true);
  assert.equal(frameOneDone({ jobs: [] }, 'b:t1'), true);
});

test('a frame waiting for frame 1 is not prepared again until frame 1 is done', async () => {
  const job = 'job_' + 'b'.repeat(32), calls = [];
  const wave = { items, jobs: [{ job_id: 'job_1', item_key: 'b:t1', state: 'running' }] };
  const ctx = { owner: 'o', repo: {
    execution: async () => ({ job_id: job, project_id: 'p', version: 1, state: 'approved', wave_id: WAVE, item_key: 'b:t2',
      spec: { route: 'board_frame', waiting_parent: { missing: [{ step: 'set', node: 't1', slot: 'storyboard_frame', wave_id: WAVE, item: 'b:t1' }] } } }),
    wave: async (_o, action) => { calls.push(action); return wave; },
    media: async () => ({ links: [kept] }) } };
  assert.deepEqual(await requeueWaiting(ctx, { job_id: job, project_id: 'p', version: 1 }), { waiting: 'set of t1' });
  assert.ok(calls.every(a => a === 'read'), 'only reads');
});

test('frames made before the set picture are offered for a rebuild', () => {
  assert.equal(PROCESS_VERSIONS.board_frame, 7);
});
