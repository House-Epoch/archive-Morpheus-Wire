import test from 'node:test';
import assert from 'node:assert/strict';
import { prepareProviderJob } from '../src/core/execution/jobs.js';
import { EXPLORATION_SLOT } from '../src/core/execution/exploration-import.js';
import { ROUTES, NANO } from '../src/core/execution/routes.js';
import * as P from '../src/core/prompts/presets.js';
import { orderPresetInputs, presetPrompt } from '../src/core/prompts/route-prompts.js';

// Image-first inputs for locations (Intent Card, done-when 9): the person's picked exploration picture of a place is image 1 of its
// step 1 draft (location_draft). Without one the draft is text only, exactly as before. Nothing is spent: the fake provider is never called.

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const PICK = media('p'), STALE = media('q'), OTHER = media('o');
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };
const NAME = 'THE LAST LIGHT BAR';
const STYLE = 'Graphic noir, muted teal.';
const GRAPH = { name: NAME, style_line: STYLE, contents: ['jukebox', 'stairs', 'taps'] };
const image = (media_id, node) => ({ role: 'image_references', media_id, node });

// A fake store keeps prepared jobs by idempotency key the way the database does (the shape media-chained-inputs.test.js uses).
function harness({ links = {} } = {}) {
  const h = { byKey: new Map(), prepared: [], links };
  h.spec = () => h.prepared.at(-1).spec;
  h.ctx = {
    owner: OWNER, config: { executionEnabled: true },
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL], call: async () => { throw new Error('the fake provider is never called'); } }) },
    repo: {
      execution: async (owner, action, p) => {
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        const same = h.byKey.get(p.idempotency_key);
        if (same) return same;
        const job = { job_id: 'job_' + (h.byKey.size + 1), project_id: p.project_id, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
        h.byKey.set(p.idempotency_key, job);
        return job;
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: h.links[p.node] ?? [] };
        if (action === 'media_capability') return { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async () => ({}) },
  };
  return h;
}
const prep = (extra = {}) => ({ project_id: PROJECT, idempotency_key: 'explore-prepare-0001', provider: 'higgsfield', tool: 'generate_image', route: 'location_draft',
  prompt_field: 'params.prompt', arguments: { params: {} }, node: 'location_bar', graph: GRAPH, ...extra });
const pick = (media_id, extra = {}) => ({ slot: EXPLORATION_SLOT, role: 'reference', media_id, rebase: true, is_stale: false, ...extra });

const TEXT_ONLY = 'Graphic noir, muted teal. Full-environment top-down orthographic map grounded in its continuous surrounding world and parent exterior — never an isolated floating room or cutout in empty space. Dollhouse cutaway seen from exactly 90 degrees above: THE LAST LIGHT BAR, with the roof lifted off, satellite-map style orthographic projection, every wall perfectly straight and parallel to the image edges, the whole building fits inside the frame with margin. Contents: jukebox, stairs, taps. Include all details of the entire environment inside and outside the perimeter so the location sits naturally within its surrounding area and parent environment, never floating in the middle of nowhere. Neutral overcast light, no shadows, no people, no labels.';
const SENTENCE = 'Use image 1, the place the person chose, as the visual reference: preserve its recognisable layout and style, and redraw it as this top-down view.';

// (a) the prompt
test('locationDraftPrompt without an exploration picture is the text-only draft, unchanged', () => {
  assert.equal(P.locationDraftPrompt({ style_line: STYLE, name: NAME, contents: ['jukebox', 'stairs', 'taps'] }), TEXT_ONLY);
  assert.equal(P.locationDraftPrompt({ style_line: STYLE, name: NAME, contents: ['jukebox', 'stairs', 'taps'], exploration: false }), TEXT_ONLY);
  assert.ok(!P.locationDraftPrompt({ style_line: STYLE, name: NAME }).includes('Image 1'));
});

test('locationDraftPrompt with an exploration picture puts the image 1 sentence straight after the style line', () => {
  const s = P.locationDraftPrompt({ style_line: STYLE, name: NAME, contents: ['jukebox', 'stairs', 'taps'], exploration: true });
  assert.equal(s, TEXT_ONLY.replace(STYLE + ' ', STYLE + ' ' + SENTENCE + ' '));
  assert.ok(s.startsWith(STYLE + ' ' + SENTENCE + ' ' + P.TOP_DOWN_ENV_PREFIX + ' Dollhouse cutaway'));
});

test('presetPrompt passes the exploration flag to the draft prompt', () => {
  const fields = { style_line: STYLE, name: NAME, contents: ['jukebox'] };
  assert.equal(presetPrompt('location_draft', fields), P.locationDraftPrompt(fields));
  assert.equal(presetPrompt('location_draft', { ...fields, exploration: true }), P.locationDraftPrompt({ ...fields, exploration: true }));
  assert.notEqual(presetPrompt('location_draft', { ...fields, exploration: true }), presetPrompt('location_draft', fields));
});

// (b) the inputs
test('orderPresetInputs for location_draft takes none, or one exploration input; anything else is refused', () => {
  const ex = { ...image(PICK), step: 'exploration' };
  assert.deepEqual(orderPresetInputs('location_draft', []), []);
  assert.deepEqual(orderPresetInputs('location_draft', [ex]), [ex]);
  assert.throws(() => orderPresetInputs('location_draft', [{ ...image(PICK), step: 'style' }]), err => err.message === 'location_draft_inputs');
  assert.throws(() => orderPresetInputs('location_draft', [image(PICK)]), err => err.message === 'location_draft_inputs');
  assert.throws(() => orderPresetInputs('location_draft', [ex, { ...image(OTHER), step: 'exploration' }]), err => err.message === 'location_draft_inputs');
});

// (c) through prepareProviderJob
test('location_draft with the picked exploration picture: image 1 is that picture, and the prompt carries the image 1 sentence', async () => {
  const h = harness({ links: { location_bar: [pick(PICK)] } });
  await prepareProviderJob(h.ctx, prep());
  assert.deepEqual(h.spec().inputs, [image(PICK, 'location_bar')]);
  assert.equal(h.spec().arguments.params.prompt, P.locationDraftPrompt({ style_line: STYLE, name: NAME, contents: GRAPH.contents, exploration: true }));
  assert.ok(h.spec().arguments.params.prompt.includes(SENTENCE));
});

test('location_draft with no picked picture is text only: no inputs and the unchanged prompt', async () => {
  const h = harness({});
  await prepareProviderJob(h.ctx, prep());
  assert.equal(h.spec().inputs, undefined);
  assert.equal(h.spec().arguments.params.prompt, TEXT_ONLY);
});

test('a stale picture, or one linked under another slot, is not used: the draft stays text only', async () => {
  const stale = harness({ links: { location_bar: [pick(STALE, { is_stale: true })] } });
  await prepareProviderJob(stale.ctx, prep());
  assert.equal(stale.spec().inputs, undefined);
  const other = harness({ links: { location_bar: [pick(OTHER, { slot: 'location_icon' }), pick(OTHER, { rebase: false })] } });
  await prepareProviderJob(other.ctx, prep({ idempotency_key: 'explore-prepare-0002' }));
  assert.equal(other.spec().inputs, undefined);
});

test('the route takes the picture as its image role, with the model and price unchanged', () => {
  assert.equal(ROUTES.location_draft.media_role, 'image_references');
  assert.equal(ROUTES.location_draft.model, NANO);
  assert.equal(ROUTES.location_draft.fallback, null);
  assert.deepEqual(ROUTES.location_draft.args, { aspect_ratio: '16:9', thinking_level: 'high', resolution: '1k' });
});
