import test from 'node:test';
import assert from 'node:assert/strict';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { assertStyleConfirmed, priceSlot, reuseStates, waveItems } from '../src/core/execution/waves.js';
import { propSliceFill } from '../src/core/prompts/route-prompts.js';

// The final fix batch's hooks (fA/fB/fC/fD/fE): the prop slice reaches the prop prompts, the story gate sits beside the style gate,
// a state served by a twin's media is not priced, and a wave item prices by its route. Fakes only: nothing is spent or stored.

const WS = 'workspace_0001';
const PROJECT = 'project_julie';
const OWNER = 'user_julie_writer';
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };

// A minimal job store and Story Atom for prepareProviderJob: graph_fields answers `sa`, node links are empty.
function harness({ sa = {} } = {}) {
  const h = { prepared: [] };
  h.spec = () => h.prepared.at(-1).spec;
  h.ctx = {
    owner: OWNER, config: {},
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL] }) },
    repo: {
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        return { job_id: 'job_final', project_id: PROJECT, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: [] };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async () => sa },
  };
  return h;
}
const prep = (route, extra = {}) => ({ project_id: PROJECT, idempotency_key: 'final-prepare-0001', provider: 'higgsfield', tool: 'generate_image', route,
  prompt_field: 'params.prompt', arguments: { params: {} }, ...extra });

// ---------------------------------------------------------------- fD: the story gate (row 2.0) beside the style gate
const fakeGraph = graph => ({ storyAtom: { graphFields: async () => graph }, owner: OWNER });

test('fD: a references wave needs the story confirmed as well as the style (story_not_confirmed, an advisory warning); both set has none', async () => {
  const unconfirmed = await assertStyleConfirmed(fakeGraph({ style_ref: media('s'), story_confirmed: false }), PROJECT, WS);
  assert.deepEqual(unconfirmed.map(w => [w.code, w.reason]), [['story_not_confirmed', 'story_not_confirmed']]);
  assert.deepEqual((await assertStyleConfirmed(fakeGraph({ style_ref: media('s') }), PROJECT, WS)).map(w => w.code), ['story_not_confirmed']);
  // The style is checked first: no style means style_not_confirmed, whatever the story says.
  assert.deepEqual((await assertStyleConfirmed(fakeGraph({ style_ref: null, story_confirmed: true }), PROJECT, WS)).map(w => w.code), ['style_not_confirmed']);
  assert.deepEqual(await assertStyleConfirmed(fakeGraph({ style_ref: media('s'), story_confirmed: true }), PROJECT, WS), []);
});

// ---------------------------------------------------------------- fC: a state served by a twin's media is not priced
const STATE = (node, differences, extra = {}) => ({ node, slot: 'cast_state', kind: 'reference', of_node: 'character_julie', differences, ...extra });

test('fC: a state whose differences match a twin that has media is served by it: no item, no price, listed as reused', () => {
  const items = [STATE('state_wet', 'Hair wet.'), STATE('state_wet_again', '  Hair   wet. ', { has_media: true })];
  const out = reuseStates(items);
  assert.deepEqual(out.items, []);
  assert.deepEqual(out.reused, [{ node: 'state_wet', source: 'state_wet_again' }, { node: 'state_wet_again', source: 'state_wet_again' }]);
});

test('fC: a state with other differences, or no differences, is still priced; items without of_node pass through', () => {
  const plain = { node: 'character_julie', slot: 'cast_turnaround', kind: 'reference' };
  const items = [STATE('state_wet', 'Hair wet.'), STATE('state_tired', 'Eyes red.', { has_media: true }), STATE('state_bare', null), plain];
  const out = reuseStates(items);
  assert.deepEqual(out.items.map(i => i.node), ['state_wet', 'state_bare', 'character_julie']);
  assert.deepEqual(out.reused, [{ node: 'state_tired', source: 'state_tired' }]);
});

test('fC: waveItems prices the references wave without the reused state (no job, no credits)', async () => {
  const required = [
    { node: 'state_wet', slot: 'cast_state', kind: 'state', of_node: 'character_julie', differences: 'Hair wet.' },
    { node: 'state_wet_twin', slot: 'cast_state', kind: 'state', of_node: 'character_julie', differences: 'Hair wet.', has_media: true },
    { node: 'state_red', slot: 'cast_state', kind: 'state', of_node: 'character_julie', differences: 'Eyes red.' },
  ];
  const ctx = { owner: OWNER, storyAtom: { requiredMedia: async () => required, staleSet: async () => [] }, repo: {} };
  const out = await waveItems(ctx, PROJECT, WS, 'references');
  assert.deepEqual(out.items.map(i => i.node), ['state_red']);
  assert.equal(out.items[0].credits, 2, 'the one state still left is priced (a 2k character sheet edit)');
  assert.deepEqual(out.reused, [{ node: 'state_wet', source: 'state_wet_twin' }, { node: 'state_wet_twin', source: 'state_wet_twin' }]);
});

// ---------------------------------------------------------------- fE: a required item prices by its route when Story Atom gives one
test('fE: a required item with a route prices by that route (identity variant on a cast slot); without one, by its slot', async () => {
  const variant = priceSlot(WS, { node: 'character_julie_age', slot: 'cast_turnaround', route: 'identity_variant', kind: 'reference', parent: 'character_julie' });
  assert.equal(variant.route, 'identity_variant');
  assert.equal(variant.credits, 2);
  const base = priceSlot(WS, { node: 'character_julie', slot: 'cast_turnaround', kind: 'reference' });
  assert.equal(base.route, 'cast_turnaround');
  assert.equal(base.credits, 2);
  const required = [
    { node: 'character_julie_age', slot: 'cast_turnaround', route: 'identity_variant', kind: 'reference', parent: 'character_julie' },
    { node: 'prop_locket', slot: 'prop_base', route: 'prop_base', kind: 'reference' },
    { node: 'prop_locket', slot: 'prop_grid', route: 'prop_grid', kind: 'reference', states: ['state_locket_open'], n: 1 },
  ];
  const ctx = { owner: OWNER, storyAtom: { requiredMedia: async () => required, staleSet: async () => [] }, repo: {} };
  const out = await waveItems(ctx, PROJECT, WS, 'references');
  // build order (waves.js buildOrder, Nik 2026-11-06): an edit of another node's picture (the age variant names its parent) follows the identity items
  assert.deepEqual(out.items.map(i => i.route), ['prop_base', 'prop_grid', 'identity_variant']);
  assert.equal(out.items.find(i => i.route === 'identity_variant').credits, 2, 'a 2k character sheet edit (Nik 2026-10-31)');
});

// ---------------------------------------------------------------- fB: the prop slice fills the prop routes (presetFields)
test('fB: propSliceFill fills name and look from the Story Atom prop slice, only where the caller left them out', () => {
  const slice = { name: 'Locket', description: 'Brass oval', material: null, details: 'Engraved lid' };
  assert.deepEqual(propSliceFill({ prop_slice: slice }), { name: 'Locket', look: 'Brass oval, Engraved lid' });
  assert.deepEqual(propSliceFill({ prop_slice: slice, name: 'Given', look: 'Caller look' }), {});
  assert.deepEqual(propSliceFill({}), {});
});

test('fB: prop_base reads the prop slice through presetFields: the prompt names the prop and its look', async () => {
  const h = harness({ sa: { style_line: 'Noir, muted palette.', prop_slice: { name: 'Locket', description: 'Brass oval', material: null, details: 'Engraved lid' } } });
  await prepareProviderJob(h.ctx, prep('prop_base', { graph: {} }));
  const prompt = h.spec().arguments.params.prompt;
  assert.match(prompt, /Locket: Brass oval, Engraved lid\./);
  assert.match(prompt, /Noir, muted palette\./);
});

test('fB: prop_base with no prop slice and no caller name is refused (preset_field_missing), nothing stored', async () => {
  const h = harness({ sa: { style_line: 'Noir.' } });
  await assert.rejects(prepareProviderJob(h.ctx, prep('prop_base', { graph: {} })), err => err.message === 'preset_field_missing' && err.details.missing.includes('name'));
  assert.equal(h.prepared.length, 0);
});
