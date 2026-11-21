import test from 'node:test';
import assert from 'node:assert/strict';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';
import { castTurnaroundPrompt } from '../src/core/prompts/presets.js';

// Agent steer: a caller can replace or extend a route's prompt, and the workflow refusals in the job-prepare path come back as
// warnings ({ code, message, ...details }) with the final prompt returned before any spend. Same fake session and store as
// media-wiring.test.js; nothing is spent.

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const TEMPLATE = media('t');
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };

// links: { [node]: [link rows] }. sa: the graph answer Story Atom gives for a route (empty = no style reference confirmed).
function harness({ links = {}, sa = {} } = {}) {
  const h = { prepared: [] };
  h.spec = () => h.prepared.at(-1).spec;
  h.ctx = {
    owner: OWNER, config: {},
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        return { job_id: 'job_steer_' + h.prepared.length, project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: links[p.node] ?? [] };
        if (action === 'reserve_media_upload') return { media_id: TEMPLATE, status: 'pending', object_path: 'tpl/' + TEMPLATE };
        if (action === 'finalize_media_upload') return { media_id: p.media_id, status: 'ready' };
        if (action === 'media_capability') return p.media_id === TEMPLATE ? { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 } : { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async () => sa },
  };
  return h;
}
const prep = (route, extra = {}) => ({ project_id: PROJECT, idempotency_key: 'steer-prepare-0001', provider: 'higgsfield', tool: 'generate_image', route,
  prompt_field: 'params.prompt', arguments: { params: {} }, ...extra });
const CAST = { name: 'Julie', appearance: 'red coat, late 30s', age: '38', wardrobe: 'red wool coat', style_line: 'Oil paint, muted palette.' };

test('a: board_frame with a prompt_override and no confirmed style reference is prepared; the warning and readiness say so', async () => {
  const h = harness({ sa: {} });
  const out = await prepareProviderJob(h.ctx, prep('board_frame', { prompt_override: 'My own frame prompt.', inputs: [{ role: 'image_references', media_id: media('m') }] }));
  assert.ok(out.data.final_prompt.startsWith('My own frame prompt.'));
  assert.equal(h.spec().arguments.params.prompt.startsWith('My own frame prompt.'), true);
  assert.ok(out.data.warnings.some(w => w.code === 'style_not_confirmed' && typeof w.message === 'string'));
  assert.equal(out.data.readiness.ready, false);
  assert.ok(out.data.readiness.codes.includes('style_not_confirmed'));
});

test('b: cast_turnaround with a prompt is prepared with that prompt as final prompt and a preset_prompt_replaced warning', async () => {
  const h = harness({ sa: { style_line: 'Oil paint.' } });
  const out = await prepareProviderJob(h.ctx, prep('cast_turnaround', { prompt: 'Julie, a plain turnaround.', inputs: [{ role: 'image_references', media_id: media('s'), step: 'style' }] }));
  assert.equal(out.data.final_prompt, 'Julie, a plain turnaround.');
  assert.ok(out.data.warnings.some(w => w.code === 'preset_prompt_replaced' && w.route === 'cast_turnaround'));
  assert.equal(h.spec().arguments.params.prompt, 'Julie, a plain turnaround.');
});

test('c: a non-preset route takes prompt_append after its prompt', async () => {
  const h = harness();
  const out = await prepareProviderJob(h.ctx, prep('image_edit', { prompt: 'Edit image 1. Change only: the sky.', prompt_append: 'Warmer light.' }));
  assert.ok(out.data.final_prompt.endsWith('Warmer light.'), out.data.final_prompt);
  assert.equal(h.spec().arguments.params.prompt, 'Edit image 1. Change only: the sky. Warmer light.');
  assert.deepEqual(out.data.warnings, []);
});

test('c: prompt_override wins over prompt on a non-preset route', async () => {
  const h = harness();
  await prepareProviderJob(h.ctx, prep('image_edit', { prompt: 'Edit image 1. Old.', prompt_override: 'Edit image 1. New.' }));
  assert.equal(h.spec().arguments.params.prompt, 'Edit image 1. New.');
});

test('d: cast_turnaround with its graph fields and a redo_note carries the Redo note line after the template', async () => {
  const h = harness({ sa: {} });
  const graph = { ...CAST, mark: 'scar on left cheek' };
  const out = await prepareProviderJob(h.ctx, prep('cast_turnaround', { graph, redo_note: 'Fix the scar side.', inputs: [{ role: 'image_references', media_id: media('s'), step: 'style' }] }));
  const expected = castTurnaroundPrompt({ style_line: CAST.style_line, name: 'Julie', appearance: CAST.appearance, age: '38', wardrobe: CAST.wardrobe, mark: 'scar on left cheek' }).trim();
  assert.equal(h.spec().arguments.params.prompt, expected + ' Redo note: Fix the scar side.');
  assert.ok(out.data.final_prompt.includes('Redo note: Fix the scar side.'));
  assert.deepEqual(out.data.warnings, []);
});

test('d: a redo_note the prompt already holds is not repeated', async () => {
  const h = harness();
  await prepareProviderJob(h.ctx, prep('image_edit', { prompt: 'Edit image 1. Fix the scar side.', redo_note: 'Fix the scar side.' }));
  assert.equal(h.spec().arguments.params.prompt, 'Edit image 1. Fix the scar side.');
});

test('a non-preset route with neither prompt nor prompt_override is still refused (invalid_request)', async () => {
  const h = harness();
  await assert.rejects(prepareProviderJob(h.ctx, prep('image_edit', { prompt_append: 'Only an append.' })), err => err.message === 'invalid_request');
  assert.equal(h.prepared.length, 0);
});
