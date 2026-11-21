import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { priceSlot } from '../src/core/execution/waves.js';
import * as compose from '../src/core/compose/service.js';
import { BOARD_TAIL as P_BOARD_TAIL, LOCATION_FINAL_PROMPT, boardEditPrompt, boardInputOrder, castTurnaroundPrompt, locationPerspectivePrompt, propBasePrompt, propGridEditPrompt } from '../src/core/prompts/presets.js';
import { PRESET_ROUTES, missingPresetFields, orderPresetInputs, presetPrompt } from '../src/core/prompts/route-prompts.js';
import { keepDraftAsTopdown, presetAssociation } from '../src/core/execution/preset-links.js';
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
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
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
test('item 1: a caller prompt on a preset route replaces the template (warning preset_prompt_replaced); the job is prepared with the caller prompt', async () => {
  const h = harness({ sa: { style_line: 'Noir.' } });
  const out = await prepareProviderJob(h.ctx, prep('cast_turnaround', { prompt: 'A caller prompt.', inputs: [{ role: 'image_references', media_id: media('s'), step: 'style' }] }));
  assert.equal(h.spec().arguments.params.prompt, 'A caller prompt.');
  assert.ok(out.data.warnings.some(w => w.code === 'preset_prompt_replaced' && w.route === 'cast_turnaround'));
  assert.ok(out.data.warnings.some(w => w.code === 'preset_field_missing'), 'the graph fields are missing: the caller prompt stands in for them');
  assert.equal(out.data.readiness.ready, false);
  await prepareProviderJob(h.ctx, prep('prop_base', { node: 'prop_locket', prompt: 'A prop.' }));
  assert.equal(h.spec().arguments.params.prompt, 'A prop.');
  // A prop grid still needs its states: a caller prompt does not stand in for them.
  await assert.rejects(prepareProviderJob(h.ctx, prep('prop_grid', { node: 'prop_locket', prompt: 'A grid.', dissect: { kind: 'prop_grid', cells: [{ node: 'prop_locket' }] } })),
    err => err.message === 'preset_field_missing');
  assert.equal(h.prepared.length, 2);
});

test('item 1: the preset routes are the fifteen that build their prompt in code', () => {
  assert.deepEqual([...PRESET_ROUTES].sort(), ['board_frame', 'cast_state', 'cast_turnaround', 'frame_regenerate', 'identity_variant', 'location_draft', 'location_final', 'location_icon', 'location_state', 'product_hero', 'prop_base', 'prop_grid', 'storyboard', 'sublocation', 'wardrobe']);
});

test('item 1: cast_turnaround prompt is the code template of the graph fields; other routes still take the caller prompt', async () => {
  const h = harness();
  const style = media('s');
  const graph = { name: 'Julie', appearance: 'red coat, late 30s', age: '38', wardrobe: 'red wool coat', mark: 'scar on left cheek', style_line: 'Oil paint, muted palette.' };
  await prepareProviderJob(h.ctx, prep('cast_turnaround', { graph, inputs: [{ role: 'image_references', media_id: style, step: 'style' }] }));
  const params = h.spec().arguments.params;
  assert.equal(params.prompt, castTurnaroundPrompt({ style_line: 'Oil paint, muted palette.', name: 'Julie', appearance: 'red coat, late 30s', age: '38', wardrobe: 'red wool coat', mark: 'scar on left cheek' }).trim());
  assert.deepEqual([params.model, params.aspect_ratio], ['nano_banana_2_1', '16:9']);
  // Owner ruling 2026-11-11: only the subject (the name) is required; missing descriptive fields are prepared and named in a warning.
  const partial = await prepareProviderJob(h.ctx, prep('cast_turnaround', { graph: { name: 'Julie' }, inputs: [{ role: 'image_references', media_id: style, step: 'style' }] }));
  assert.deepEqual(partial.data.warnings.find(w => w.code === 'graph_field_missing').fields, ['appearance', 'age', 'wardrobe']);
  await rejectsWith(prepareProviderJob(h.ctx, prep('cast_turnaround', { graph: {}, inputs: [{ role: 'image_references', media_id: style, step: 'style' }] })), 'preset_field_missing');
  // cast_state is a preset route now (its template needs name and state): with neither in the graph and no caller prompt, it is refused.
  await assert.rejects(prepareProviderJob(h.ctx, prep('cast_state', {})), err => err.message === 'preset_field_missing', 'a state route with no graph fields is refused');
  // A state route needs its node and a confirmed state (6.5); its caller prompt stands and its one input is its own identity sheet.
  const st = harness({ sa: { state: { node: 'state_julie_tired', of_node: 'character_julie', confirmed: true, dropped: false } },
    links: { character_julie: [{ slot: 'cast_turnaround', role: 'reference', media_id: media('c'), is_stale: false }] } });
  await prepareProviderJob(st.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change only: rain-soaked coat.', arguments: { params: {} } }));
  assert.equal(st.spec().arguments.params.prompt, 'Edit image 1. Change only: rain-soaked coat.');
  assert.deepEqual(st.spec().inputs, [{ role: 'image_references', media_id: media('c'), node: 'character_julie' }]);
});

test('item 1 (round 2): location_icon is the perspective prompt with the style match line; image 1 = draft, image 2 = style reference; location_final is the constant prompt', async () => {
  const h = harness({ sa: { contents: ['booth', 'jukebox'] } });
  const draft = media('a'), style = media('s');
  const icon = [{ role: 'image_references', media_id: draft, step: 'draft' }, { role: 'image_references', media_id: style, step: 'style' }];
  await prepareProviderJob(h.ctx, prep('location_icon', { graph: { name: 'Diner', lighting: 'warm amber' }, inputs: icon }));
  assert.equal(h.spec().arguments.params.prompt, locationPerspectivePrompt({ name: 'Diner', contents: ['booth', 'jukebox'], lighting: 'warm amber', styleMatch: true }).trim());
  assert.match(h.spec().arguments.params.prompt, /Match the art style, palette and rendering of image 2 exactly\.$/);
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [draft, style]);
  assert.deepEqual(h.saCalls.at(-1), { project_id: PROJECT, workspace_id: null, node: null }, 'contents are read from Story Atom when the caller leaves them out');
  // Owner ruling 2026-11-11: no lighting is a warning naming the field (the fragment drops out), never a refusal.
  const dark = await prepareProviderJob(h.ctx, prep('location_icon', { graph: { name: 'Diner' }, inputs: icon }));
  assert.deepEqual(dark.data.warnings.find(w => w.code === 'graph_field_missing').fields, ['lighting']);
  assert.ok(!/undefined/.test(h.spec().arguments.params.prompt));
  await prepareProviderJob(h.ctx, prep('sublocation', { node: 'sublocation_booth', parent_node: 'location_diner', graph: { name: 'Booth' }, inputs: icon }));
  // The draft alone and no STYLE REFERENCE in Story Atom: prepared without the style line naming an image 2, and warned.
  const unstyled = await prepareProviderJob(h.ctx, prep('location_icon', { graph: { name: 'Diner', lighting: 'warm amber' }, inputs: [icon[0]] }));
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [draft]);
  assert.ok(!/image 2/.test(h.spec().arguments.params.prompt));
  assert.ok(unstyled.data.warnings.some(w => w.code === 'style_unanchored'));
  await prepareProviderJob(h.ctx, prep('location_final', { inputs: [{ role: 'image_references', media_id: draft, step: 'draft' }, { role: 'image_references', media_id: media('b'), step: 'perspective' }] }));
  assert.equal(h.spec().arguments.params.prompt, LOCATION_FINAL_PROMPT);
  assert.equal(h.spec().inputs.length, 2, 'step 3 takes the two images only: no style image');
});

test('round 2: location and sub-location outputs link by role and slot to their node; a sub-location keeps its parent', async () => {
  const h = harness({ sa: { contents: ['booth'] } });
  const draft = media('a'), style = media('s');
  await prepareProviderJob(h.ctx, prep('location_draft', { node: 'location_diner', graph: { name: 'Diner', style_line: 'Noir.' } }));
  assert.deepEqual(h.spec().association, { node: 'location_diner', role: 'reference', slot: 'location_draft' });
  await prepareProviderJob(h.ctx, prep('sublocation', { node: 'sublocation_booth', parent_node: 'location_diner', graph: { name: 'Booth', lighting: 'warm amber' },
    inputs: [{ role: 'image_references', media_id: draft, step: 'draft' }, { role: 'image_references', media_id: style, step: 'style' }] }));
  assert.deepEqual(h.spec().association, { node: 'sublocation_booth', role: 'icon', slot: 'location_icon', association_meta: { parent_node: 'location_diner', made_with: 2 } });
  await prepareProviderJob(h.ctx, prep('location_final', { node: 'location_diner', inputs: [{ role: 'image_references', media_id: draft, step: 'draft' }, { role: 'image_references', media_id: style, step: 'perspective' }] }));
  assert.deepEqual(h.spec().association, { node: 'location_diner', role: 'reference', slot: 'location_topdown', association_meta: { made_with: 4 } });
  assert.equal(presetAssociation('storyboard', { node: 'time_point_0001' }), null, 'a storyboard names its own association');
  assert.deepEqual(presetAssociation('cast_turnaround', { node: 'character_julie' }), { node: 'character_julie', role: 'sheet', slot: 'cast_turnaround' }, 'a wave-made cast sheet is linked and cut');
  assert.deepEqual(keepDraftAsTopdown({ node: 'location_diner', draft_media_id: draft }),
    { node: 'location_diner', media_id: draft, role: 'reference', slot: 'location_topdown', association_meta: { chosen: 'draft' } }, 'the person keeps step 1: a plain link to the same top-down slot');
});

test('round 2: a location slice builds the CONTENTS tags by code, people stripped, before the prompt is written', async () => {
  const h = harness();
  const slice = { name: 'Diner', description: 'Julie wipes the counter. Chrome counter and red stools.', cast: [{ name: 'Julie' }], props: ['jukebox'] };
  await prepareProviderJob(h.ctx, prep('location_icon', { graph: { name: 'Diner', location_slice: slice, lighting: 'warm amber' }, inputs: [
    { role: 'image_references', media_id: media('a'), step: 'draft' }, { role: 'image_references', media_id: media('s'), step: 'style' }] }));
  const prompt = h.spec().arguments.params.prompt;
  assert.ok(prompt.includes('Chrome counter and red stools.') && prompt.includes('jukebox'));
  assert.ok(!prompt.includes('Julie') && !prompt.includes('wipes'), 'no cast or cast action in the prompt');
});

// ---------------------------------------------------------------- item 2: STYLE LINE and CONTENTS from Story Atom
test('item 2: unset STYLE LINE is read from Story Atom; a caller value wins and Story Atom is not asked', async () => {
  const fromSA = harness({ sa: { style_line: 'Cel-shaded, bright.' } });
  await prepareProviderJob(fromSA.ctx, prep('location_draft', { node: 'location_diner', graph: { name: 'Diner' } }));
  assert.deepEqual(fromSA.saCalls, [{ project_id: PROJECT, workspace_id: null, node: 'location_diner' }]);
  assert.match(fromSA.spec().arguments.params.prompt, /^Cel-shaded, bright\..*Dollhouse cutaway/);

  const caller = harness({ sa: { style_line: 'Should not be used.' } });
  await prepareProviderJob(caller.ctx, prep('location_draft', { graph: { name: 'Diner', style_line: 'Caller style.', contents: [] } }));
  // Story Atom is asked once, for the style reference picture only (owner ruling 2026-11-11); the caller's style line stands.
  assert.equal(caller.saCalls.length, 1);
  assert.match(caller.spec().arguments.params.prompt, /^Caller style\..*Dollhouse cutaway/);
});

test('item 2: a Story Atom that cannot answer leaves the style line missing (prepared, warned: the look is unanchored); unreachable is passed on', async () => {
  const missing = harness({ saError: Object.assign(new Error('story_atom_rejected'), { status: 404 }) });
  const out = await prepareProviderJob(missing.ctx, prep('prop_base', { node: 'prop_locket', graph: { name: 'Locket', look: 'gold' } }));
  assert.deepEqual(out.data.warnings.find(w => w.code === 'graph_field_missing')?.fields, ['style_line']);
  assert.ok(out.data.warnings.some(w => w.code === 'style_unanchored'));
  assert.equal(missing.prepared.length, 1);
  const down = harness({ saError: Object.assign(new Error('story_atom_unavailable'), { status: 503 }) });
  await assert.rejects(prepareProviderJob(down.ctx, prep('location_draft', { graph: { name: 'Diner' } })), err => err.message === 'story_atom_unavailable');
  assert.deepEqual(missingPresetFields('prop_base', { name: '  ', look: 'gold' }), ['name'], 'a blank field is missing');
  assert.deepEqual(missingPresetFields('prop_base', { name: 'Locket', style_line: '  ' }), [], 'the style line and look never block');
  assert.deepEqual(missingPresetFields('prop_grid', { states: [] }), ['name'], 'the state grid needs no STYLE LINE: its base carries it');
});

// ---------------------------------------------------------------- item 3: prop grid canvas from the cell count
test('item 3 (round 2): prop_grid is an edit of the base (the only image); its canvas follows the cell count; a 1:1 caller ratio or a cell mismatch is refused', async () => {
  const states = ['broken', 'open', 'glowing', 'empty'];
  const dissect = { kind: 'prop_grid', cells: ['base', ...states].map(node => ({ node: 'prop_locket_' + node })) };
  const base = [{ role: 'image_references', media_id: media('b'), step: 'base' }];
  const h = harness();
  // No base is stored for the prop yet: the job waits for it (never refused, never submitted).
  await prepareProviderJob(h.ctx, prep('prop_grid', { node: 'prop_locket', dissect, graph: { name: 'Locket', states } }));
  assert.deepEqual(h.spec().waiting_parent.missing, [{ step: 'base', node: 'prop_locket', slot: 'prop_base' }], 'the base is the prop\'s own link');
  assert.equal(h.spec().inputs, undefined, 'a waiting job has no inputs');
  await prepareProviderJob(h.ctx, prep('prop_grid', { dissect, inputs: base, graph: { name: 'Locket', states } }));
  const params = h.spec().arguments.params;
  assert.equal(params.aspect_ratio, '3:2', '5 cells = 3 columns × 2 rows');
  assert.equal(params.prompt, propGridEditPrompt({ name: 'Locket', states }).trim());
  assert.deepEqual(h.spec().inputs, [{ role: 'image_references', media_id: media('b') }], 'image 1 = the base, and nothing else');
  await assert.rejects(prepareProviderJob(h.ctx, prep('prop_grid', { dissect, inputs: base, graph: { name: 'Locket', states }, arguments: { params: { aspect_ratio: '1:1' } } })),
    err => err.message === 'route_mismatch' && err.details.fields.join() === 'aspect_ratio');
  await assert.rejects(prepareProviderJob(h.ctx, prep('prop_grid', { dissect: { kind: 'prop_grid', cells: dissect.cells.slice(1) }, inputs: base, graph: { name: 'Locket', states } })),
    err => err.message === 'prop_grid_cells_mismatch');
});

test('round 2: prop base is text only: no input, no style image, and the prop sentence is the code template', async () => {
  const h = harness();
  await prepareProviderJob(h.ctx, prep('prop_base', { node: 'prop_locket', graph: { name: 'Locket', look: 'gold, oval', style_line: 'Noir.' } }));
  assert.equal(h.spec().arguments.params.prompt, propBasePrompt({ style_line: 'Noir.', name: 'Locket', look: 'gold, oval' }).trim());
  assert.equal(h.spec().inputs, undefined, 'text only');
  assert.deepEqual(h.spec().association, { node: 'prop_locket', role: 'reference', slot: 'prop_base' });
  await assert.rejects(prepareProviderJob(h.ctx, prep('prop_base', { graph: { name: 'Locket', look: 'gold', style_line: 'Noir.' }, inputs: [{ role: 'image_references', media_id: media('x'), step: 'style' }] })),
    err => err.message === 'input_step_not_allowed');
});

// ---------------------------------------------------------------- item 4: board one-shot inputs and sentence style
test('item 4: board inputs are the cell guide (grid input png), location, cast, props, and style reference sheet with the style as a sentence', () => {
  const r = boardInputOrder({ template: 'T', cast: ['C'], location: 'L', props: ['P1', 'P2'], style_ref: 'S', style_line: '  Noir, rain.  ' });
  assert.deepEqual(r.images, ['T', 'L', 'C', 'P1', 'P2', 'S']);
  const rNoStyle = boardInputOrder({ template: 'T', cast: ['C'], location: 'L', props: ['P1', 'P2'], style_line: '  Noir, rain.  ' });
  assert.deepEqual(rNoStyle.images, ['T', 'L', 'C', 'P1', 'P2']);
  assert.equal(r.style_sentence, 'Noir, rain.');
  assert.throws(() => boardInputOrder({ cast: ['C'] }), /board_template_required/);
});

test('item 4: the board edit prompt is the style sentence, then the scene edit built from the frames\' verbatim and dialogue', () => {
  // Phase 5: the storyboard route is deleted, so no job reaches this builder in production; it is exercised directly
  // as a library builder (the style sentence, then the scene edit built from the frames' verbatim and dialogue).
  assert.equal(presetPrompt('storyboard', { style_line: 'Hand-inked noir.', frames: [{ action: 'Julie waits.' }, { action: 'Evan sits.' }] }),
    'Hand-inked noir. ' + boardEditPrompt({ frames: [{ action: 'Julie waits.' }, { action: 'Evan sits.' }] }));
  assert.equal(boardEditPrompt({ frames: [{ action: 'Evan waits', speaker: 'EVAN', line: 'Hi.' }] }),
    'Edit image, maintain guided cells, paint all 1 scenes into the 2×2 quadrant cells of image 1 in ONE image, one scene per quadrant cell, in order. Scene 1 — Cell 1 (top-left): Evan waits. Leave Cell 2 (top-right), Cell 3 (bottom-left), Cell 4 (bottom-right) of the 2×2 grid completely blank pure white; never stretch 1 scene across the full canvas or into a 1×2 layout. ' + P_BOARD_TAIL);
});

// ---------------------------------------------------------------- round 2: no drift analysis, no automatic top-down choice
test('round 2: no drift analysis exists; the location sheet uses the top-down the location links, as given', () => {
  assert.equal(compose.locationTopdownOf, undefined, 'the drift fallback is removed');
  assert.equal(compose.chooseLocationTopdown, undefined);
});

test('round 2: the compose tool takes the location top-down and icon only: no draft or drifted fields', async () => {
  const { composeTools } = await import('../src/core/tools/compose.js');
  const location = composeTools.find(t => t.name === 'compose_board_sheets').input.shape.location.unwrap();
  const ok = location.safeParse({ node: 'location_diner', topdown: media('a'), icon: media('b') });
  assert.equal(ok.success, true);
  assert.equal(location.safeParse({ node: 'location_diner', topdown: media('a'), drifted: true }).success, false, 'drifted is refused');
  assert.equal(location.safeParse({ node: 'location_diner', draft: media('a') }).success, false, 'draft is refused');
});

// ---------------------------------------------------------------- item 6: identity variant is an edit of the parent's base sheet
test('item 6: an identity variant is priced as its own edit route, with its parent kept', () => {
  const variant = priceSlot(WS, { node: 'character_julie_age', slot: 'cast_turnaround', route: 'identity_variant', kind: 'reference', parent: 'character_julie' });
  assert.equal(variant.route, 'identity_variant');
  assert.equal(variant.model, 'nano_banana_2_1');
  assert.equal(variant.credits, 2);
  assert.equal(variant.parent, 'character_julie');
  const base = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround' });
  assert.equal(base.route, 'cast_turnaround');
  assert.equal(base.credits, 2);
  assert.equal(base.parent, undefined);
});

test('item 6: identity variant input is the parent\'s current base sheet; no parent, no sheet, or extra inputs are refused', async () => {
  const sheet = media('c');
  const links = { character_julie: [
    { slot: 'cast_turnaround_front', role: 'reference', media_id: media('d'), is_stale: false },
    { slot: 'cast_turnaround', role: 'reference', media_id: sheet, is_stale: false },
    { slot: 'cast_turnaround', role: 'reference', media_id: media('e'), is_stale: true }] };
  // The variant is a preset route (fB): the graph fields are given and no caller prompt (preset_route_prompt otherwise).
  const graph = { name: 'Julie Writer', appearance: 'Short dark hair.', age: 'seventy', wardrobe: 'Grey cardigan.' };
  const sa = { style_line: 'Noir, muted palette.' };
  const h = harness({ links, sa });
  await assert.rejects(prepareProviderJob(h.ctx, prep('identity_variant', { graph })), err => err.message === 'parent_node_required');
  await prepareProviderJob(h.ctx, prep('identity_variant', { graph, parent_node: 'character_julie', node: 'character_julie_age' }));
  assert.deepEqual(h.spec().inputs, [{ role: 'image_references', media_id: sheet, node: 'character_julie' }]);
  assert.equal(h.spec().arguments.params.model, 'nano_banana_2_1');

  const noSheet = harness({ links: { character_julie: [{ slot: 'cast_turnaround', role: 'reference', media_id: media('e'), is_stale: true }] }, sa });
  // No current sheet for the parent yet: the variant is stored as waiting (never submitted), its parent named.
  const waiting = await prepareProviderJob(noSheet.ctx, prep('identity_variant', { graph, parent_node: 'character_julie' }));
  assert.equal(waiting.data.state, 'waiting_parent');
  assert.deepEqual(noSheet.spec().waiting_parent.missing, [{ step: 'identity', node: 'character_julie', slot: 'cast_turnaround' }]);
  assert.equal(noSheet.spec().inputs, undefined, 'no input until the sheet is stored');

  await assert.rejects(prepareProviderJob(h.ctx, prep('identity_variant', { graph, parent_node: 'character_julie', inputs: [{ role: 'image_references', media_id: media('f') }] })),
    err => err.message === 'identity_variant_input_fixed');
  // A caller prompt on the variant replaces its template, with a warning (agent steer); the parent's sheet is still the input.
  const replaced = await prepareProviderJob(h.ctx, prep('identity_variant', { graph, prompt: 'Edit image 1. Aged.', parent_node: 'character_julie' }));
  assert.equal(h.spec().arguments.params.prompt, 'Edit image 1. Aged.');
  assert.ok(replaced.data.warnings.some(w => w.code === 'preset_prompt_replaced'));
  assert.deepEqual(h.spec().inputs, [{ role: 'image_references', media_id: sheet, node: 'character_julie' }]);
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

test('round 2: location_icon and sub-location take the draft first and the style reference second; prop_grid takes the base alone', () => {
  const s = { role: 'image_references', media_id: media('s'), step: 'style' }, d = { role: 'image_references', media_id: media('d'), step: 'draft' };
  for (const route of ['location_icon', 'sublocation']) {
    assert.deepEqual(orderPresetInputs(route, [s, d]).map(i => i.step), ['draft', 'style'], route);
    // No style reference yet: the draft alone (owner ruling 2026-11-11); the draft itself is never optional.
    assert.deepEqual(orderPresetInputs(route, [d]).map(i => i.step), ['draft'], route);
    assert.throws(() => orderPresetInputs(route, [s]), err => err.message === route + '_inputs', route);
    assert.throws(() => orderPresetInputs(route, [d, s, s]), err => err.message === route + '_inputs', route);
  }
  const b = { role: 'image_references', media_id: media('b'), step: 'base' };
  assert.deepEqual(orderPresetInputs('prop_grid', [b]), [b]);
  assert.throws(() => orderPresetInputs('prop_grid', []), err => err.message === 'prop_grid_inputs');
  assert.throws(() => orderPresetInputs('prop_grid', [b, b]), err => err.message === 'prop_grid_inputs');
});

// ---------------------------------------------------------------- item 7: skills say the service builds the prompt
test('item 7: the three skills that paraphrased these prompts say the service builds them', async () => {
  for (const name of ['morpheus-generate-references', 'morpheus_base_references', 'morpheus-director-boards']) {
    const text = await readFile(new URL('../skills/' + name + '/SKILL.md', import.meta.url), 'utf8');
    assert.match(text, /service builds the prompt/i, name);
  }
});

// Video clip inputs (Nik 2026-10-31): six slots in a fixed order; the grounding video is optional and omitted cleanly when absent.
test('timed prompt windows: 8 s per time point, the last end clamped to the 30 s clip (4 frames end 24–30)', async () => {
  const { beatWindow } = await import('../src/core/tools/execution.js');
  const { clipSeconds } = await import('../src/core/execution/routes.js');
  assert.deepEqual([0, 1, 2, 3].map(i => beatWindow(i, clipSeconds(4))), [[0, 8], [8, 16], [16, 24], [24, 30]]);
  assert.deepEqual([0, 1, 2].map(i => beatWindow(i, clipSeconds(3))), [[0, 8], [8, 16], [16, 24]], '3 frames are 24 s, no clamp');
});

test('clip inputs: director board, location, cast, prop, style reference, then the grounding video (video_references) when linked', async () => {
  const { clipInputOrder } = await import('../src/core/tools/execution.js');
  const sheets = { location: 'media_loc', cast: 'media_cast', prop: 'media_prop' };
  const base = { dirBoard: 'media_board', sheets, styleRef: 'media_style_ref', styleNode: 'media_style', bi: { location: { name: 'Diner' }, cast: [{ name: 'Julie' }], props: [{ name: 'Locket' }] } };
  const six = clipInputOrder({ ...base, grounding: 'media_drive' });
  assert.deepEqual(six.inputs.map(i => [i.media_id, i.role]), [['media_board', 'image_references'], ['media_loc', 'image_references'], ['media_cast', 'image_references'],
    ['media_prop', 'image_references'], ['media_style_ref', 'image_references'], ['media_drive', 'video_references']]);
  assert.equal(six.inputs[4].node, 'media_style');
  assert.deepEqual(six.orderedInputs.map(i => i.label).slice(0, 1).concat(six.orderedInputs.at(-1).label), ['Director Board', 'Grounding Video']);
  assert.ok(six.inputs.every(i => !('label' in i)), 'labels stay out of the provider inputs');
  const five = clipInputOrder(base);
  assert.deepEqual(five.inputs.map(i => i.media_id), ['media_board', 'media_loc', 'media_cast', 'media_prop', 'media_style_ref']);
  assert.ok(!five.inputs.some(i => i.role === 'video_references'), 'no grounding video, no placeholder');
  const sparse = clipInputOrder({ dirBoard: 'media_board', sheets: { cast: 'media_cast' }, grounding: 'media_drive' });
  assert.deepEqual(sparse.inputs.map(i => i.media_id), ['media_board', 'media_cast', 'media_drive'], 'missing slots are skipped, never padded');
  // The clip route accepts a video_references input (enforced by prepare through the route's video_role).
  const { ROUTES } = await import('../src/core/execution/routes.js');
  assert.deepEqual([ROUTES.clip.media_role, ROUTES.clip.video_role], ['image_references', 'video_references']);
});
