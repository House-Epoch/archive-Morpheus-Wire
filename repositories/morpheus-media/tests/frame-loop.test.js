import test from 'node:test';
import assert from 'node:assert/strict';
import { executionTools } from '../src/core/tools/execution.js';
import { boardFrameEntries, priceSlot } from '../src/core/execution/waves.js';

// Phase 5 sequential frame loop: a board's frames are prepared ONE AT A TIME, and a frame's inputs carry the
// ACCEPTED previous frame (a recorded keep decision for board:previous) as its continuity reference. An undecided
// or redone predecessor chains nothing. Frame 1's picture also rides as the set for later frames; when the kept
// predecessor IS frame 1 it is sent once, not twice. Fakes stand in for the wave store, Story Atom and the media
// store, in the shape of tests/media-wave-prepare.test.js; nothing is spent and no job is submitted.

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const WS = 'workspace_trailer';
const WAVE = 'wave_' + '2'.repeat(32);
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const F1 = media('a');
const F2 = media('b');

const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
const prepareTool = executionTools.find(t => t.name === 'prepare_wave_item');

const TPS = ['t1', 't2', 't3'];
const SOURCE = TPS.map((tp, i) => ({
  time_point: tp, source: 'Source beat ' + (i + 1) + '.', action: 'Action ' + (i + 1) + '.', staging: 'Shot ' + (i + 1) + '.',
  story_staging: 'Staging ' + (i + 1) + '.', time_of_day: 'night', sublocation_name: 'Room', where: 'Room', dialogue: [],
}));
const ITEMS = boardFrameEntries({ node: 'board_0001', slot: 'storyboard', kind: 'board', time_points: TPS }).map(e => priceSlot(WS, e));
const itemOf = tp => ITEMS.find(i => i.time_point === tp);

function harness() {
  const h = { prepared: [], decisions: [] };
  h.spec = i => h.prepared[i ?? h.prepared.length - 1].spec;
  const wave = { wave_id: WAVE, workspace_id: WS, wave: 'storyboards', state: 'approved', version: 1, items: ITEMS, jobs: [],
    estimate_credits: ITEMS.reduce((s, i) => s + i.credits, 0) };
  const links = {
    t1: [{ slot: 'storyboard_frame', role: 'frame', media_id: F1, is_stale: false }],
    t2: [{ slot: 'storyboard_frame', role: 'frame', media_id: F2, is_stale: false }],
  };
  h.ctx = {
    owner: OWNER, config: {},
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      wave: async (owner, action, p) => {        if (action === 'read') return p.wave_id === WAVE ? wave : null;
        if (action === 'review_read') return { decisions: h.decisions };
        throw new Error('unexpected wave action ' + action);
      },
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        return { job_id: 'job_' + h.prepared.length, project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: links[p.node] ?? [] };
        if (action === 'reserve_media_upload') return { media_id: media('u'), status: 'pending', object_path: 'up/' + media('u') };
        if (action === 'finalize_media_upload') return { media_id: p.media_id, status: 'ready' };
        if (action === 'media_capability') return { status: 'ready', media_id: p.media_id, object_path: 'm/' + p.media_id };
        if (action === 'derived_reserve') return { media_id: media('d'), object_path: 'derived/' + media('d') };
        if (action === 'derive_finalize') return { media_id: p.media_id, status: 'ready' };
        throw new Error('unexpected media action ' + action);
      },
      store: async () => ({}),
      download: async () => Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=', 'base64'),
    },
    storyAtom: {
      boardInputs: async () => ({ node: 'board_0001', time_points: SOURCE, cast: [], props: [], location: null }),
      graphFields: async () => ({}),
    },
  };
  return h;
}
const call = (h, item, key) => prepareTool.run(h.ctx, prepareTool.input.parse({ project_id: PROJECT, wave_id: WAVE, item: item.key, idempotency_key: key, provider: 'higgsfield' }));
const inputIds = spec => spec.inputs.map(i => i.media_id);

test('the loop chains only the accepted previous frame into the next frame\'s inputs', async () => {
  const h = harness();
  // D1 (live run 2026-11-11 item 7): frame 3 is not prepared before frame 2 is kept - no job, nothing of the item's allowance used,
  // and the refusal says what to do between frames.
  await assert.rejects(call(h, itemOf('t3'), 'loop-0001'), err => err.message === 'previous_frame_not_kept' && err.details.item === 'board_0001:t2' && /one at a time/.test(err.details.next));
  assert.equal(h.prepared?.length ?? 0, 0);
  // Frame 2 kept: preparing frame 3 again carries frame 2's accepted output as the continuity reference.
  h.decisions = [{ item: 'board_0001:t2', decision: 'keep' }];
  await call(h, itemOf('t3'), 'loop-0002');
  assert.ok(inputIds(h.spec()).includes(F2), 'the kept frame 2 is chained into frame 3');
  assert.ok(inputIds(h.spec()).includes(F1), 'frame 1 still rides as the set');
  // Frame 2 sent back instead: frame 3 waits again for a kept frame 2.
  h.decisions = [{ item: 'board_0001:t2', decision: 'redo' }];
  await assert.rejects(call(h, itemOf('t3'), 'loop-0003'), err => err.message === 'previous_frame_not_kept');
});

test('when the kept predecessor is frame 1, its picture is sent once, not twice', async () => {
  const h = harness();
  h.decisions = [{ item: 'board_0001:t1', decision: 'keep' }];
  await call(h, itemOf('t2'), 'loop-0004');
  assert.equal(inputIds(h.spec()).filter(id => id === F1).length, 1, 'frame 1 is both the set and the previous frame, sent once');
});
