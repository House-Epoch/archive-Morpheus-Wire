import test from 'node:test';
import assert from 'node:assert/strict';
import { executionTools } from '../src/core/tools/execution.js';
import { waveJobKey } from '../src/core/execution/jobs.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { castTurnaroundPrompt, identityVariantPrompt } from '../src/core/prompts/presets.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';

// Wave-item prepare slice: prepare_wave_item takes the route, node, parent, inputs and prompt fields from the approved wave and the
// graph. The caller names only the wave, the item key and the idempotency key. Fakes stand in for the wave store, Story Atom, the
// media store and the provider catalogue; nothing is spent and no job is submitted.

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const WS = 'workspace_trailer';
const WAVE = 'wave_' + '1'.repeat(32);
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const TEMPLATE = media('t');
const STYLE = media('s');
const SHEET = media('c');

const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
const prepareTool = executionTools.find(t => t.name === 'prepare_wave_item');

// The cast turnaround of the base identity and an identity variant of it (its parent is the base): the two items the wave stores,
// priced from the route table exactly as request_wave_approval stores them.
const CAST = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'cast' });
const VARIANT = priceSlot(WS, { node: 'character_julie_older', slot: 'cast_turnaround', route: 'identity_variant', parent: 'character_julie', kind: 'cast' });
const GRAPH = { name: 'Julie', appearance: 'red coat, late 30s', age: '38', wardrobe: 'red wool coat', mark: 'scar on left cheek', style_line: 'Oil paint, muted palette.' };

// A wave of one workspace as the wave store reads it. state decides what prepare_wave_item may do with it.
function fakeWave({ state = 'approved', items = [VARIANT, CAST] } = {}) {
  return { wave_id: WAVE, workspace_id: WS, wave: 'references', state, version: 1, items, jobs: [], estimate_credits: items.reduce((s, i) => s + i.credits, 0) };
}

// The execution store records each prepared job; the media store answers the template, the style reference and the parent sheet.
function harness({ wave = fakeWave(), graph = GRAPH, links = { character_julie: [{ slot: 'cast_turnaround', role: 'reference', media_id: SHEET, is_stale: false }] } } = {}) {
  const h = { prepared: [], waveReads: [] };
  h.spec = i => h.prepared[i ?? h.prepared.length - 1].spec;
  h.ctx = {
    owner: OWNER, config: {},
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      wave: async (owner, action, p) => {
        if (action !== 'read') throw new Error('unexpected ' + action);
        h.waveReads.push(p);
        if (p.wave_id !== WAVE) return null;
        return wave;
      },
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        return { job_id: 'job_' + h.prepared.length, project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: links[p.node] ?? [] };
        if (action === 'reserve_media_upload') return { media_id: TEMPLATE, status: 'pending', object_path: 'tpl/' + TEMPLATE };
        if (action === 'finalize_media_upload') return { media_id: p.media_id, status: 'ready' };
        if (action === 'media_capability') return p.media_id === TEMPLATE ? { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 } : { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async () => ({ ...graph, style_ref: STYLE, story_confirmed: true }) },
  };
  return h;
}
// The caller's whole input: wave, item and idempotency key. Anything else is refused by the schema.
const call = (h, extra = {}) => prepareTool.run(h.ctx, prepareTool.input.parse({ project_id: PROJECT, wave_id: WAVE, item: CAST.key, idempotency_key: 'wave-prepare-0001', provider: 'higgsfield', ...extra }));
const code = (promise, expected) => assert.rejects(promise, err => err.message === expected, expected);

// ---------------------------------------------------------------- the caller supplies no route, node, inputs, fields or arguments
test('the schema takes the wave, the item, the provider and an idempotency key; nothing the graph should supply', () => {
  const base = { project_id: PROJECT, wave_id: WAVE, item: CAST.key, idempotency_key: 'wave-prepare-0001' };
  assert.equal(prepareTool.input.parse(base).provider, undefined, 'the provider is optional: left out, the account selection or the Morpheus Wallet');
  // Runway is a choice the Studio can send: accepted at the schema, then refused as provider_not_supported (board-size-provider.test.js).
  assert.equal(prepareTool.input.safeParse({ ...base, provider: 'runway' }).success, true, 'runway reaches the service and gets a coded refusal');
  assert.equal(prepareTool.input.safeParse({ ...base, provider: 'morpheus_wallet' }).success, true);
  assert.equal(prepareTool.input.safeParse({ ...base, provider: 'nowhere' }).success, false);
  for (const field of ['route', 'node', 'parent_node', 'inputs', 'graph', 'arguments', 'prompt', 'prompt_field', 'tool', 'time_point', 'association', 'output_key']) {
    assert.equal(prepareTool.input.safeParse({ ...base, [field]: 'caller value' }).success, false, field + ' is not a caller field');
  }
  assert.equal(prepareTool.input.safeParse({ ...base, item: 'Not A Key!' }).success, false, 'an item key has the wave key shape');
});

test('prepare_provider_job still takes free-form edits and says wave items use prepare_wave_item', () => {
  const free = executionTools.find(t => t.name === 'prepare_provider_job');
  assert.match(free.description, /prepare_wave_item/);
  assert.match(free.description, /free-form/);
});

// ---------------------------------------------------------------- end to end: an approved wave, two items, nothing from the caller
test('an approved wave prepares its cast turnaround and identity variant with the item\'s route, the graph\'s inputs and the verbatim prompt', async () => {
  const h = harness();
  const cast = await call(h);
  assert.equal(cast.data.job_id, 'job_1', 'the prepared job is returned');
  const castSpec = h.spec(0);
  assert.equal(castSpec.route, 'cast_turnaround');
  assert.equal(castSpec.tool, 'generate_image');
  assert.equal(castSpec.arguments.params.prompt, castTurnaroundPrompt({ style_line: GRAPH.style_line, name: GRAPH.name, appearance: GRAPH.appearance, age: GRAPH.age, wardrobe: GRAPH.wardrobe, mark: GRAPH.mark }).trim());
  assert.deepEqual([castSpec.arguments.params.model, castSpec.arguments.params.aspect_ratio], [CAST.model, '16:9']);
  // Image 1 is the service's cast template, image 2 the STYLE REFERENCE from Story Atom; nothing the caller named.
  assert.deepEqual(castSpec.inputs.map(i => i.media_id), [TEMPLATE, STYLE]);
  assert.equal(h.prepared[0].wave_id, WAVE);
  assert.equal(h.prepared[0].item_key, CAST.key);
  assert.equal(h.prepared[0].workspace_id, WS, 'the workspace is the wave\'s');
  // One canonical key per wave item + frozen spec (audit B6): the caller's key no longer decides, so approval,
  // Studio and a manual agent prepare of the same request all land on the job that already exists.
  assert.equal(h.prepared[0].idempotency_key, waveJobKey(WAVE, CAST.key, castSpec));

  await call(h, { item: VARIANT.key, idempotency_key: 'wave-prepare-0002' });
  const variantSpec = h.spec(1);
  assert.equal(variantSpec.route, 'identity_variant', 'the stored route, not the slot cast_turnaround');
  assert.equal(variantSpec.tool, VARIANT.tool);
  // Owner ruling 2026-11-11: the STYLE REFERENCE goes into every image route; an edit of a sheet takes it as its last image, said in one line.
  assert.equal(variantSpec.arguments.params.prompt, identityVariantPrompt({ style_line: GRAPH.style_line, name: GRAPH.name, appearance: GRAPH.appearance, age: GRAPH.age, wardrobe: GRAPH.wardrobe, mark: GRAPH.mark }).trim()
    + '\nImage 2 is the STYLE REFERENCE: take only its colour palette and rendering, never a face, body, object or place from it.');
  // The parent's current base sheet is image 1, the style reference image 2.
  assert.deepEqual(variantSpec.inputs[0], { role: 'image_references', media_id: SHEET, node: 'character_julie' });
  assert.equal(variantSpec.inputs[1].media_id, STYLE);
  assert.equal(variantSpec.inputs.length, 2);
  assert.equal(h.prepared[1].item_key, VARIANT.key);
  assert.ok(h.waveReads.length >= 2 && h.waveReads.every(p => p.wave_id === WAVE && p.project_id === PROJECT), 'every read is the wave of the project');
});

test('a variant whose parent has no current sheet is prepared as waiting, never guessed', async () => {
  const h = harness({ links: { character_julie: [{ slot: 'cast_turnaround', role: 'reference', media_id: media('e'), is_stale: true }] } });
  await call(h, { item: VARIANT.key });
  assert.deepEqual(h.spec().waiting_parent.missing, [{ step: 'identity', node: 'character_julie', slot: 'cast_turnaround' }]);
  assert.equal(h.spec().inputs, undefined, 'a waiting job carries no inputs yet');
});

// ---------------------------------------------------------------- refusals
test('an unknown wave is refused (WAVE_UNKNOWN) and nothing is prepared', async () => {
  const h = harness();
  await assert.rejects(call(h, { wave_id: 'wave_' + '9'.repeat(32) }), err => err.message === 'WAVE_UNKNOWN' && err.status === 404);
  assert.equal(h.prepared.length, 0);
});

test('a wave that is not approved is refused (WAVE_NOT_APPROVED) for every state but approved', async () => {
  for (const state of ['pending_approval', 'expired', 'cancelled']) {
    const h = harness({ wave: fakeWave({ state }) });
    await assert.rejects(call(h), err => err.message === 'WAVE_NOT_APPROVED' && err.status === 403 && err.details.state === state, state);
    assert.equal(h.prepared.length, 0, state + ' prepares nothing');
  }
});

test('an item the wave does not hold is refused (WAVE_ITEM_UNKNOWN) and nothing is prepared', async () => {
  const h = harness();
  await assert.rejects(call(h, { item: 'nobody:cast_turnaround' }), err => err.message === 'WAVE_ITEM_UNKNOWN' && err.status === 404);
  assert.equal(h.prepared.length, 0);
});
