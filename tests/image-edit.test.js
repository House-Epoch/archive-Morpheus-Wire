import test from 'node:test';
import assert from 'node:assert/strict';
import { executionTools } from '../src/core/tools/execution.js';
import { waveTools } from '../src/core/tools/waves.js';
import { imageEditPrompt } from '../src/core/prompts/presets.js';
import { ROUTES } from '../src/core/execution/routes.js';
import { recomposeEditedBoard } from '../src/core/execution/jobs.js';

// Image regeneration: the original image goes into Nano Banana 2.1 with a prompt whose first words are "Edit image". It runs as a
// one-item wave, so the person's approval, the job and the link are the ordinary ones.

const PROJECT = 'project_p';
const WS = 'workspace_w';
const WAVE = 'wave_' + '1'.repeat(32);
const FRAME = 'media_' + 'f'.repeat(32);
const OLD = 'media_' + 'e'.repeat(32);
const TP = 'time_point_0025';
const FRAME_LINK = { media_id: FRAME, node: TP, role: 'frame', slot: 'storyboard_frame', time_point: TP, is_stale: false, association_meta: { cell: 4, board_node: 'time_point_0021', problems: [] } };
const SHEET = 'media_' + 'c'.repeat(32);
const SHEET_LINK = { media_id: SHEET, node: 'character_ada', role: 'reference', slot: 'cast_turnaround_front', is_stale: false };
const LINKS = { [TP]: [{ ...FRAME_LINK, media_id: OLD, is_stale: true }, FRAME_LINK], character_ada: [SHEET_LINK] };

const requestTool = waveTools.find(t => t.name === 'request_image_edit');
const prepareTool = executionTools.find(t => t.name === 'prepare_wave_item');
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };

function harness() {
  const h = { requested: [], prepared: [], wave: null };
  h.ctx = {
    owner: 'user_u', config: {},
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      wave: async (owner, action, p) => {
        if (action === 'request') {
          h.requested.push(p);
          h.wave = { wave_id: WAVE, workspace_id: p.workspace_id, project_id: p.project_id, wave: p.wave, state: 'pending_approval', version: 1, items: p.items, jobs: [], manifest_hash: 'h'.repeat(64),
            estimate_credits: p.items.reduce((s, i) => s + i.credits, 0) };
          return h.wave;
        }
        if (action === 'read') return { ...h.wave, state: 'approved' };
        throw new Error('unexpected ' + action);
      },
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        return { job_id: 'job_1', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: (LINKS[p.node] ?? []).filter(l => !p.role || l.role === p.role) };
        if (action === 'media_capability') return { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: {},
  };
  return h;
}
const ask = (h, extra) => requestTool.run(h.ctx, requestTool.input.parse({ project_id: PROJECT, workspace_id: WS, idempotency_key: 'image-edit-0001', change: 'Frank polishes the jukebox instead of wiping a plate.', ...extra }));

test('the prompt always opens with the words Edit image, then what to change and how', () => {
  assert.equal(imageEditPrompt('Frank polishes the jukebox.'), 'Edit image, Frank polishes the jukebox.');
  assert.equal(imageEditPrompt('edit image: make the table cedar'), 'Edit image, make the table cedar');
  assert.throws(() => imageEditPrompt('   '), /change_required/);
});

test('the route is Nano Banana 2.1 with no other model, outside any priced wave of its own', () => {
  assert.equal(ROUTES.image_edit.model, 'nano_banana_2_1');
  assert.equal(ROUTES.image_edit.fallback, null);
  assert.equal(ROUTES.image_edit.wave, null);
  assert.equal(ROUTES.image_edit.tool, 'generate_image');
});

test('a frame edit asks for one approval on its current frame, at the table price, and spends nothing yet', async () => {
  const h = harness();
  const out = await ask(h, { time_point: TP, aspect_ratio: '16:9' });
  const [req] = h.requested;
  assert.equal(req.items.length, 1);
  const [item] = req.items;
  assert.equal(item.route, 'image_edit');
  assert.equal(item.edit.media_id, FRAME, 'the current frame, not a stale one');
  assert.equal(item.params.aspect_ratio, '16:9');
  assert.ok(item.credits > 0);
  assert.equal(h.prepared.length, 0, 'nothing is prepared before approval');
  assert.equal(out.data.approve.wave_id, WAVE, 'the approval card comes from the result');
});

test('once approved the job takes the original image as its only input and saves into the original slot', async () => {
  const h = harness();
  await ask(h, { time_point: TP, aspect_ratio: '16:9' });
  const key = h.requested[0].items[0].key;
  await prepareTool.run(h.ctx, prepareTool.input.parse({ project_id: PROJECT, wave_id: WAVE, item: key, idempotency_key: 'prepare-0001', provider: 'higgsfield' }));
  const { spec } = h.prepared[0];
  assert.equal(spec.route, 'image_edit');
  assert.match(spec.arguments.params.prompt, /^Edit image, Frank polishes the jukebox/);
  assert.deepEqual(spec.inputs.map(i => i.media_id), [FRAME]);
  assert.equal(spec.arguments.params.aspect_ratio, '16:9');
  assert.equal(spec.association.node, TP);
  assert.equal(spec.association.role, 'frame');
  assert.equal(spec.association.slot, 'storyboard_frame');
  assert.equal(spec.association.time_point, TP);
  assert.equal(spec.association.association_meta.board_node, 'time_point_0021', 'the new frame stays on its board');
});

test('any linked image can be edited, not only frames', async () => {
  const h = harness();
  await ask(h, { node: 'character_ada', media_id: SHEET, change: 'give her a red scarf' });
  const [item] = h.requested[0].items;
  assert.equal(item.edit.media_id, SHEET);
  assert.equal(item.edit.association.slot, 'cast_turnaround_front');
});

test('two different changes to one image are different jobs; an image with no link is refused plainly', async () => {
  const h = harness();
  await ask(h, { time_point: TP });
  await ask(h, { time_point: TP, change: 'make the room darker', idempotency_key: 'image-edit-0002' });
  assert.notEqual(h.requested[0].items[0].output_key, h.requested[1].items[0].output_key);
  await assert.rejects(ask(harness(), { time_point: 'time_point_0099' }), err => err.message === 'image_not_found');
  await assert.rejects(ask(harness(), { media_id: FRAME }), err => err.message === 'image_not_found');
});

test('an edited frame recomposes its own board; a failure is flagged and the edit stands', async () => {
  const spec = { route: 'image_edit', association: { node: TP, role: 'frame', slot: 'storyboard_frame', association_meta: { board_node: 'time_point_0021' } } };
  const job = { job_id: 'job_1', project_id: PROJECT, workspace_id: WS, state: 'ingested', spec };
  const calls = [];
  const out = await recomposeEditedBoard({}, job, async (ctx, p) => { calls.push(p); return { data: { media_id: 'media_board' } }; });
  assert.deepEqual(calls, [{ project_id: PROJECT, workspace_id: WS, node: 'time_point_0021' }]);
  assert.equal(out.board, 'time_point_0021');
  assert.equal(await recomposeEditedBoard({}, { ...job, spec: { ...spec, route: 'storyboard' } }, async () => { throw new Error('not called'); }), null);
  assert.equal(await recomposeEditedBoard({}, { ...job, spec: { ...spec, association: { node: 'character_ada', role: 'reference' } } }, async () => { throw new Error('not called'); }), null);
  const flags = [];
  const failed = await recomposeEditedBoard({ storyAtom: { raiseFlag: async (o, f) => flags.push(f) } }, job, async () => { throw new Error('boom'); });
  assert.equal(failed.error, 'boom');
  assert.equal(flags[0].kind, 'recompose_failed');
});
