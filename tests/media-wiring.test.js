import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { priceSlot } from '../src/core/execution/waves.js';
import { locationTopdownOf } from '../src/core/compose/service.js';
import { LOCATION_FINAL_PROMPT, boardEditPrompt, boardInputOrder, castTurnaroundPrompt, locationPerspectivePrompt, propGridPrompt } from '../src/core/prompts/presets.js';
import { PRESET_ROUTES, missingPresetFields, orderPresetInputs } from '../src/core/prompts/route-prompts.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';

// Wiring slice: the preset routes build their prompts in code from graph fields, prop grids take their canvas from the cell
// count, location steps are ordered, identity variants edit their parent's base sheet, and the skills say so. A fake provider
// session and execution store stand in for Higgsfield and the database; nothing is spent.

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const WS = 'workspace_0001';
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const TEMPLATE = media('t');

const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };

// links: { [node]: [link rows] } as node_links returns them (is_current rows only, newest first).
function harness({ links = {}, sa = {}, saError = null } = {}) {
  const h = { prepared: [], saCalls: [] };
  h.spec = () => h.prepared.at(-1).spec;
  h.ctx = {
    owner: OWNER, config: {},
    providers: { session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        return { job_id: 'job_wiring', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: links[p.node] ?? [] };
        // The cast template is reserved, stored and finalized by the service (castTemplateMediaId): the fake keeps it ready.
        if (action === 'reserve_media_upload') return { media_id: TEMPLATE, status: 'pending', object_path: 'tpl/' + TEMPLATE };
        if (action === 'finalize_media_upload') return { media_id: p.media_id, status: 'ready' };
        if (action === 'media_capability') return p.media_id === TEMPLATE ? { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 } : { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async (owner, body) => { h.saCalls.push(body); if (saError) throw saError; return sa; } },
  };
  return h;
}
const prep = (route, extra = {}) => ({ project_id: PROJECT, idempotency_key: 'wiring-prepare-0001', provider: 'higgsfield', tool: 'generate_image', route,
  prompt_field: 'params.prompt', arguments: { params: {} }, ...extra });
const rejectsWith = (promise, code) => assert.rejects(promise, err => err.message === code || err.details?.reason === code || String(err.message).includes(code), code);

// ---------------------------------------------------------------- item 1: the server builds the prompt
test('item 1: a caller prompt on a preset route is refused (preset_route_prompt) and nothing is stored', async () => {
  const h = harness({ sa: { style_line: 'Noir.' } });
  for (const route of ['cast_turnaround', 'prop_grid', 'location_draft', 'location_icon', 'location_final', 'storyboard']) {
    await assert.rejects(prepareProviderJob(h.ctx, prep(route, { prompt: 'A caller prompt.' })), err => err.message === 'preset_route_prompt' && err.details.route === route, route);
  }
  assert.equal(h.prepared.length, 0);
  assert.deepEqual([...PRESET_ROUTES].sort(), ['cast_turnaround', 'location_draft', 'location_final', 'location_icon', 'prop_grid', 'storyboard']);
});

test('item 1: cast_turnaround prompt is the code template of the graph fields; other routes still take the caller prompt', async () => {
  const h = harness();
  const style = media('s');
  const graph = { name: 'Julie', appearance: 'red coat, late 30s', age: '38', wardrobe: 'red wool coat', mark: 'scar on left cheek', style_line: 'Oil paint, muted palette.' };
  await prepareProviderJob(h.ctx, prep('cast_turnaround', { graph, inputs: [{ role: 'image_references', media_id: style, step: 'style' }] }));
  const params = h.spec().arguments.params;
  assert.equal(params.prompt, castTurnaroundPrompt({ style_line: 'Oil paint, muted palette.', name: 'Julie', appearance: 'red coat, late 30s', age: '38', wardrobe: 'red wool coat', mark: 'scar on left cheek' }).trim());
  assert.deepEqual([params.model, params.aspect_ratio], ['seedream_5_flash', '16:9']);
  await rejectsWith(prepareProviderJob(h.ctx, prep('cast_turnaround', { graph: { name: 'Julie' }, inputs: [{ role: 'image_references', media_id: style, step: 'style' }] })), 'preset_field_missing');
  await assert.rejects(prepareProviderJob(h.ctx, prep('cast_state', {})), err => err.message === 'invalid_request', 'an edit route still needs its caller prompt');
  await prepareProviderJob(h.ctx, prep('cast_state', { prompt: 'Edit image 1. Change only: rain-soaked coat.', arguments: { params: {} } }));
  assert.equal(h.spec().arguments.params.prompt, 'Edit image 1. Change only: rain-soaked coat.');
});

test('item 1: location_icon is the perspective prompt from the graph; location_final is the constant prompt', async () => {
  const h = harness({ sa: { contents: ['booth', 'jukebox'] } });
  const draft = media('a');
  await prepareProviderJob(h.ctx, prep('location_icon', { graph: { name: 'Diner', lighting: 'warm amber' }, inputs: [{ role: 'image_references', media_id: draft, step: 'draft' }] }));
  assert.equal(h.spec().arguments.params.prompt, locationPerspectivePrompt({ name: 'Diner', contents: ['booth', 'jukebox'], lighting: 'warm amber' }).trim());
  assert.deepEqual(h.saCalls.at(-1), { project_id: PROJECT, workspace_id: null, node: null }, 'contents are read from Story Atom when the caller leaves them out');
  await prepareProviderJob(h.ctx, prep('location_final', { inputs: [{ role: 'image_references', media_id: draft, step: 'draft' }, { role: 'image_references', media_id: media('b'), step: 'perspective' }] }));
  assert.equal(h.spec().arguments.params.prompt, LOCATION_FINAL_PROMPT);
});

// ---------------------------------------------------------------- item 2: STYLE LINE and CONTENTS from Story Atom
test('item 2: unset STYLE LINE is read from Story Atom; a caller value wins and Story Atom is not asked', async () => {
  const fromSA = harness({ sa: { style_line: 'Cel-shaded, bright.' } });
  await prepareProviderJob(fromSA.ctx, prep('location_draft', { node: 'location_diner', graph: { name: 'Diner' } }));
  assert.deepEqual(fromSA.saCalls, [{ project_id: PROJECT, workspace_id: null, node: 'location_diner' }]);
  assert.match(fromSA.spec().arguments.params.prompt, /^Cel-shaded, bright\. Dollhouse cutaway/);

  const caller = harness({ sa: { style_line: 'Should not be used.' } });
  await prepareProviderJob(caller.ctx, prep('location_draft', { graph: { name: 'Diner', style_line: 'Caller style.', contents: [] } }));
  assert.equal(caller.saCalls.length, 0);
  assert.match(caller.spec().arguments.params.prompt, /^Caller style\. Dollhouse cutaway/);
});

test('item 2: a Story Atom that cannot answer leaves the field missing (refused); unreachable is passed on', async () => {
  const missing = harness({ saError: Object.assign(new Error('story_atom_rejected'), { status: 404 }) });
  await assert.rejects(prepareProviderJob(missing.ctx, prep('storyboard', { dissect: { kind: 'storyboard', board: { time_points: [{ time_point: 'time_point_0001', verbatim: 'Hi.' }] } } })),
    err => err.message === 'preset_field_missing' && err.details.missing.join() === 'style_line');
  assert.equal(missing.prepared.length, 0);
  const down = harness({ saError: Object.assign(new Error('story_atom_unavailable'), { status: 503 }) });
  await assert.rejects(prepareProviderJob(down.ctx, prep('location_draft', { graph: { name: 'Diner' } })), err => err.message === 'story_atom_unavailable');
  assert.deepEqual(missingPresetFields('prop_grid', { name: 'Locket', look: 'gold', states: [], style_line: '  ' }), ['style_line'], 'a blank field is missing');
});

// ---------------------------------------------------------------- item 3: prop grid canvas from the cell count
test('item 3: prop_grid asks for the canvas of its cells (base + states); a 1:1 caller ratio or a cell mismatch is refused', async () => {
  const states = ['broken', 'open', 'glowing', 'empty'];
  const dissect = { kind: 'prop_grid', cells: ['base', ...states].map(node => ({ node: 'prop_locket_' + node })) };
  const h = harness();
  await prepareProviderJob(h.ctx, prep('prop_grid', { dissect, graph: { name: 'Locket', look: 'gold, oval', states, style_line: 'Noir.' } }));
  const params = h.spec().arguments.params;
  assert.equal(params.aspect_ratio, '3:2', '5 cells = 3 columns × 2 rows');
  assert.equal(params.prompt, propGridPrompt({ style_line: 'Noir.', name: 'Locket', look: 'gold, oval', states: ['base', ...states] }).trim());
  await assert.rejects(prepareProviderJob(h.ctx, prep('prop_grid', { dissect, graph: { name: 'Locket', look: 'gold', states, style_line: 'Noir.' }, arguments: { params: { aspect_ratio: '1:1' } } })),
    err => err.message === 'route_mismatch' && err.details.fields.join() === 'aspect_ratio');
  await assert.rejects(prepareProviderJob(h.ctx, prep('prop_grid', { dissect: { kind: 'prop_grid', cells: dissect.cells.slice(1) }, graph: { name: 'Locket', look: 'gold', states, style_line: 'Noir.' } })),
    err => err.message === 'prop_grid_cells_mismatch');
});

// ---------------------------------------------------------------- item 4: board one-shot inputs and sentence style
test('item 4: board inputs are template, cast, location, props with the style as a sentence', () => {
  const r = boardInputOrder({ template: 'T', cast: ['C'], location: 'L', props: ['P1', 'P2'], style_line: '  Noir, rain.  ' });
  assert.deepEqual(r.images, ['T', 'C', 'L', 'P1', 'P2']);
  assert.equal(r.style_sentence, 'Noir, rain.');
  assert.throws(() => boardInputOrder({ cast: ['C'] }), /board_template_required/);
});

test('item 4: the storyboard prompt is the style sentence, then the scene edit built from the frames\' verbatim and dialogue', async () => {
  const dissect = { kind: 'storyboard', board: { time_points: [
    { time_point: 'time_point_0001', verbatim: 'Julie waits.', dialogue: [{ speaker: 'JULIE', line: 'Where is he?' }] },
    { time_point: 'time_point_0002', verbatim: 'Evan sits.', dialogue: [] }] } };
  const h = harness();
  await prepareProviderJob(h.ctx, prep('storyboard', { dissect, graph: { style_line: 'Hand-inked noir.' } }));
  assert.equal(h.spec().arguments.params.prompt, 'Hand-inked noir. ' + boardEditPrompt({ frames: [
    { action: 'Julie waits.', dialogue: [{ speaker: 'JULIE', line: 'Where is he?' }] }, { action: 'Evan sits.', dialogue: [] }] }));
  assert.equal(h.spec().arguments.params.aspect_ratio, '21:9');
  assert.equal(h.spec().inputs, undefined, 'the inputs come from compose_board_sheets, not the prompt');
  assert.equal(boardEditPrompt({ frames: [{ action: 'Evan waits', speaker: 'EVAN', line: 'Hi.' }] }),
    'Edit image 1. Paint all 1 scenes into the cells of the template in ONE image, one scene per cell, in order. Scene 1: Evan waits. EVAN: "Hi."');
});

// ---------------------------------------------------------------- item 5: location drift fallback
test('item 5: a drifted location uses step 1 alone; an undrifted one uses step 3; the rule needs its image', () => {
  assert.equal(locationTopdownOf({ topdown: 'F', draft: 'D' }), 'F', 'step 3 holds: the final top-down');
  assert.equal(locationTopdownOf({ topdown: 'F', draft: 'D', drifted: true }), 'D', 'step 3 drifted: step 1 alone');
  assert.equal(locationTopdownOf({ topdown: 'F' }), 'F', 'no draft and no drift answer: as given');
  assert.throws(() => locationTopdownOf({ topdown: 'F', drifted: true }), /location_draft_missing/);
  assert.throws(() => locationTopdownOf({ draft: 'D' }), /location_final_missing/);
});

// ---------------------------------------------------------------- item 6: identity variant is an edit of the parent's base sheet
test('item 6: an identity variant is priced as its own edit route, with its parent kept', () => {
  const variant = priceSlot(WS, { node: 'character_julie_age', slot: 'cast_turnaround', route: 'identity_variant', kind: 'reference', parent: 'character_julie' });
  assert.equal(variant.route, 'identity_variant');
  assert.equal(variant.model, 'nano_banana_2_1');
  assert.equal(variant.credits, 1.5);
  assert.equal(variant.parent, 'character_julie');
  const base = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround' });
  assert.equal(base.route, 'cast_turnaround');
  assert.equal(base.credits, 1);
  assert.equal(base.parent, undefined);
});

test('item 6: identity variant input is the parent\'s current base sheet; no parent, no sheet, or extra inputs are refused', async () => {
  const sheet = media('c');
  const links = { character_julie: [
    { slot: 'cast_turnaround_front', role: 'reference', media_id: media('d'), is_stale: false },
    { slot: 'cast_turnaround', role: 'reference', media_id: sheet, is_stale: false },
    { slot: 'cast_turnaround', role: 'reference', media_id: media('e'), is_stale: true }] };
  const prompt = 'Edit image 1. Same person, aged to seventy.';
  const h = harness({ links });
  await assert.rejects(prepareProviderJob(h.ctx, prep('identity_variant', { prompt })), err => err.message === 'parent_node_required');
  await prepareProviderJob(h.ctx, prep('identity_variant', { prompt, parent_node: 'character_julie', node: 'character_julie_age' }));
  assert.deepEqual(h.spec().inputs, [{ role: 'image_references', media_id: sheet }]);
  assert.equal(h.spec().arguments.params.model, 'nano_banana_2_1');

  const noSheet = harness({ links: { character_julie: [{ slot: 'cast_turnaround', role: 'reference', media_id: media('e'), is_stale: true }] } });
  await assert.rejects(prepareProviderJob(noSheet.ctx, prep('identity_variant', { prompt, parent_node: 'character_julie' })), err => err.message === 'parent_sheet_missing' && err.status === 409);
  assert.equal(noSheet.prepared.length, 0);

  await assert.rejects(prepareProviderJob(h.ctx, prep('identity_variant', { prompt, parent_node: 'character_julie', inputs: [{ role: 'image_references', media_id: media('f') }] })),
    err => err.message === 'identity_variant_input_fixed');
});

// ---------------------------------------------------------------- input order helper
test('location steps: orderPresetInputs puts perspective first and draft second, and refuses a missing or unknown step', () => {
  const p = { role: 'image_references', media_id: media('p'), step: 'perspective' }, d = { role: 'image_references', media_id: media('d'), step: 'draft' };
  assert.deepEqual(orderPresetInputs('location_final', [d, p]).map(i => i.step), ['perspective', 'draft']);
  assert.throws(() => orderPresetInputs('location_final', [d]), err => err.message === 'location_final_inputs');
  assert.throws(() => orderPresetInputs('location_final', [d, { ...d, step: 'draft' }]), err => err.message === 'location_final_inputs');
  assert.throws(() => orderPresetInputs('cast_state', [d]), err => err.message === 'input_step_not_allowed');
  assert.deepEqual(orderPresetInputs('cast_state', [{ role: 'image_references', media_id: media('x') }]).length, 1);
});

// ---------------------------------------------------------------- item 7: skills say the service builds the prompt
test('item 7: the three skills that paraphrased these prompts say the service builds them', async () => {
  for (const name of ['morpheus-generate-references', 'morpheus_base_references', 'morpheus-director-boards']) {
    const text = await readFile(new URL('../skills/' + name + '/SKILL.md', import.meta.url), 'utf8');
    assert.match(text, /service builds the prompt/i, name);
  }
});
