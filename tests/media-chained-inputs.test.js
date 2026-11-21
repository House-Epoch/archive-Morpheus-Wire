import test from 'node:test';
import assert from 'node:assert/strict';
import { executeProviderJob, prepareProviderJob } from '../src/core/execution/jobs.js';
import { LOCATION_FINAL_PROMPT } from '../src/core/prompts/presets.js';
import { CAST_TEMPLATE } from '../src/core/compose/cast-template.js';

// Chained inputs (the dependency tree): a route whose caller leaves a parent image out takes it from the graph by code; a parent
// not stored yet makes the job wait (never refused, never submitted); a state route runs only for its own confirmed state.
// A fake store keeps prepared jobs by idempotency key the way the database does; a fake provider counts submissions. Nothing is spent.

const OWNER = 'user_julie_writer';
const PROJECT = 'project_julie';
const media = n => 'media_' + String(n).repeat(32).slice(0, 32);
const TEMPLATE = media('t'), STYLE = media('s'), DRAFT = media('d'), ICON = media('i'), BASE = media('b'), SHEET = media('h');
const CAST = { name: 'Julie', appearance: 'red coat, late 30s', age: '38', wardrobe: 'red wool coat', style_line: 'Oil paint, muted palette.' };
const TOOL = { name: 'generate_image', description: '', inputSchema: { type: 'object', properties: { params: { type: 'object', properties: {
  prompt: { type: 'string' }, model: { type: 'string' }, aspect_ratio: { type: 'string' }, medias: { type: 'array' } } } } } };

// links: { [node]: [link rows] } as node_links returns them. sa: the graph answer for a route (style, contents...). states: { [state
// node]: state record | null } (null: Story Atom does not know the node, which it answers as an error).
function harness({ links = {}, sa = {}, states = {}, saError = null } = {}) {
  const h = { byKey: new Map(), byId: new Map(), prepared: [], saCalls: [], submitted: 0, links };
  h.spec = () => h.prepared.at(-1).spec;
  h.ctx = {
    owner: OWNER, config: { executionEnabled: true },
    providers: { list: async () => ({ connections: [{ provider: 'higgsfield' }] }), session: async (provider, owner, fn) => fn({ tools: async () => [TOOL], call: async () => { h.submitted++; throw new Error('the fake provider is never called'); } }) },
    repo: {
      execution: async (owner, action, p) => {
        if (action === 'read') return h.byId.get(p.job_id);
        if (action !== 'prepare') throw new Error('unexpected ' + action);
        h.prepared.push(p);
        // The store's rule: a repeated key returns the stored job; a repeated key with a different spec is a conflict.
        const same = h.byKey.get(p.idempotency_key);
        if (same) {
          if (JSON.stringify(same.spec) !== JSON.stringify(p.spec)) throw new Error('idempotency_conflict');
          return same;
        }
        const job = { job_id: 'job_' + (h.byKey.size + 1), project_id: p.project_id, state: 'prepared', version: 1, spec: p.spec, outputs: [], inputs_bound: [] };
        h.byKey.set(p.idempotency_key, job);
        h.byId.set(job.job_id, job);
        return job;
      },
      media: async (owner, action, p) => {
        if (action === 'node_links') return { links: h.links[p.node] ?? [] };
        // The cast template is reserved, stored and finalized by the service (castTemplateMediaId): the fake keeps it ready.
        if (action === 'reserve_media_upload') return { media_id: TEMPLATE, status: 'pending', object_path: 'tpl/' + TEMPLATE };
        if (action === 'finalize_media_upload') return { media_id: p.media_id, status: 'ready' };
        if (action === 'media_capability') return p.media_id === TEMPLATE ? { status: 'ready', media_id: TEMPLATE, sha256: CAST_TEMPLATE.sha256 } : { status: 'ready', media_id: p.media_id };
        throw new Error('unexpected ' + action);
      },
    },
    storyAtom: { graphFields: async (owner, body) => {
      h.saCalls.push(body);
      if (saError) throw saError;
      if (body.node && body.node in states) {
        if (states[body.node] === null) throw Object.assign(new Error('story_atom_rejected'), { status: 409 });
        return { state: states[body.node] };
      }
      return sa;
    } },
  };
  return h;
}
const prep = (route, extra = {}) => ({ project_id: PROJECT, idempotency_key: 'chain-prepare-0001', provider: 'higgsfield', tool: 'generate_image', route,
  prompt_field: 'params.prompt', arguments: { params: {} }, ...extra });
const link = (slot, media_id, extra = {}) => ({ slot, role: 'reference', media_id, is_stale: false, ...extra });
const image = (media_id, node) => ({ role: 'image_references', media_id, node });
const STATE = { node: 'state_julie_tired', of_node: 'character_julie', confirmed: true, dropped: false };
const SA_STYLE = { style_ref: STYLE, media_style: 'media_style_0001' };

// ---------------------------------------------------------------- (a) the STYLE REFERENCE from Story Atom
test('cast_turnaround: with no style input, image 2 is the STYLE REFERENCE read from Story Atom, with its media style node', async () => {
  const h = harness({ sa: SA_STYLE });
  await prepareProviderJob(h.ctx, prep('cast_turnaround', { node: 'character_julie', graph: CAST }));
  assert.deepEqual(h.spec().inputs, [{ role: 'image_references', media_id: TEMPLATE }, image(STYLE, 'media_style_0001')]);
  assert.deepEqual(h.saCalls.at(-1), { project_id: PROJECT, workspace_id: null, node: 'character_julie' });
});

test('owner ruling 2026-11-11: a cast with no style input and no STYLE REFERENCE in Story Atom is prepared and warned, never refused', async () => {
  const h = harness({ sa: { style_ref: null } });
  const out = await prepareProviderJob(h.ctx, prep('cast_turnaround', { node: 'character_julie', graph: CAST }));
  assert.ok(out.data.warnings.some(w => ['style_reference_missing', 'style_unanchored'].includes(w.code)), JSON.stringify(out.data.warnings));
  assert.equal(h.byKey.size, 1);
});

test('a caller style input wins: Story Atom is not asked for the style reference', async () => {
  const h = harness({ sa: SA_STYLE });
  await prepareProviderJob(h.ctx, prep('cast_turnaround', { node: 'character_julie', graph: CAST, inputs: [{ role: 'image_references', media_id: DRAFT, step: 'style' }] }));
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [TEMPLATE, DRAFT]);
  assert.equal(h.saCalls.length, 0, 'every field is set and the style is given: no read');
});

// ---------------------------------------------------------------- (b) location steps: the draft, the icon, the style
test('location_icon: image 1 is the location\'s step 1 draft (its current link), image 2 the STYLE REFERENCE from Story Atom', async () => {
  const h = harness({ sa: SA_STYLE, links: { location_diner: [link('location_draft', DRAFT)] } });
  await prepareProviderJob(h.ctx, prep('location_icon', { node: 'location_diner', graph: { name: 'Diner', contents: ['booth'], lighting: 'warm amber' } }));
  assert.deepEqual(h.spec().inputs, [image(DRAFT, 'location_diner'), image(STYLE, 'media_style_0001')]);
  assert.deepEqual(h.spec().association, { node: 'location_diner', role: 'icon', slot: 'location_icon', association_meta: { made_with: 4 } });
});

test('sub-location: image 1 is its PARENT\'s step 1 draft, never its own', async () => {
  const h = harness({ sa: SA_STYLE, links: { location_diner: [link('location_draft', DRAFT)], sublocation_booth: [link('location_draft', media('x'))] } });
  await prepareProviderJob(h.ctx, prep('sublocation', { node: 'sublocation_booth', parent_node: 'location_diner', graph: { name: 'Booth', contents: [], lighting: 'warm amber' } }));
  assert.deepEqual(h.spec().inputs, [image(DRAFT, 'location_diner'), image(STYLE, 'media_style_0001')]);
});

test('location_final: image 1 is the location\'s current icon, image 2 its step 1 draft; the prompt is the constant one and no style is read', async () => {
  const h = harness({ links: { location_diner: [link('location_draft', DRAFT), link('location_icon', ICON, { role: 'icon' })] } });
  await prepareProviderJob(h.ctx, prep('location_final', { node: 'location_diner' }));
  assert.deepEqual(h.spec().inputs, [image(ICON, 'location_diner'), image(DRAFT, 'location_diner')]);
  assert.equal(h.spec().arguments.params.prompt, LOCATION_FINAL_PROMPT);
  assert.equal(h.saCalls.length, 0, 'step 3 takes no style image');
});

test('a caller\'s own location inputs stand: nothing is read from the graph for them', async () => {
  const h = harness({ sa: SA_STYLE });
  await prepareProviderJob(h.ctx, prep('location_icon', { node: 'location_diner', graph: { name: 'Diner', contents: [], lighting: 'warm amber' },
    inputs: [{ role: 'image_references', media_id: DRAFT, step: 'draft' }, { role: 'image_references', media_id: STYLE, step: 'style' }] }));
  assert.deepEqual(h.spec().inputs.map(i => i.media_id), [DRAFT, STYLE]);
  assert.equal(h.saCalls.length, 0);
});

// ---------------------------------------------------------------- (c) prop base
test('prop_grid: image 1 is the prop\'s current base (its prop_base link), the only image', async () => {
  const dissect = { kind: 'prop_grid', cells: [{ node: 'prop_locket' }, { node: 'state_locket_open' }] };
  const h = harness({ links: { prop_locket: [link('prop_base', BASE)] } });
  await prepareProviderJob(h.ctx, prep('prop_grid', { node: 'prop_locket', dissect, graph: { name: 'Locket', states: ['open'] } }));
  assert.deepEqual(h.spec().inputs, [image(BASE, 'prop_locket')]);
});

// ---------------------------------------------------------------- (d) state routes: a confirmed state, its own base
test('cast_state: a confirmed state takes its OWN identity sheet (state.of_node), never the state\'s own media', async () => {
  const h = harness({ states: { state_julie_tired: STATE },
    links: { character_julie: [link('cast_turnaround', SHEET)], state_julie_tired: [link('cast_turnaround', media('z'))] } });
  await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change only: rain-soaked coat.' }));
  assert.deepEqual(h.spec().inputs, [image(SHEET, 'character_julie')]);
  assert.equal(h.spec().arguments.params.prompt, 'Edit image 1. Change only: rain-soaked coat.');
});

test('prop_mode: a prop state is refused (prop_state_via_grid) even when confirmed; it is a cell of the prop_grid', async () => {
  const h = harness({ states: { state_locket_open: { node: 'state_locket_open', of_node: 'prop_locket', confirmed: true, dropped: false } },
    links: { prop_locket: [link('prop_base', BASE)] } });
  await assert.rejects(prepareProviderJob(h.ctx, prep('prop_mode', { node: 'state_locket_open', prompt: 'Edit image 1. The lid is open.' })),
    err => err.message === 'prop_state_via_grid' && err.status === 400);
  assert.equal(h.byKey.size, 0);
});

test('a state that is not confirmed or dropped is a warning (state_not_confirmed): the job goes ahead on its base image; a state Story Atom does not know with no parent is refused (state_base_unknown)', async () => {
  for (const [i, record] of [{ confirmed: false, dropped: false }, { confirmed: true, dropped: true }].entries()) {
    const h = harness({ states: { state_julie_tired: { ...STATE, ...record } }, links: { character_julie: [link('cast_turnaround', SHEET)] } });
    const out = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.', idempotency_key: 'chain-state-warn-000' + i }));
    assert.ok(out.data.warnings.some(w => w.code === 'state_not_confirmed'), JSON.stringify(record));
    assert.equal(out.data.readiness.ready, false);
    assert.deepEqual(h.spec().inputs, [image(SHEET, 'character_julie')], 'the base is the state\'s own of_node');
  }
  const unknown = harness({ states: { state_julie_tired: null }, links: { character_julie: [link('cast_turnaround', SHEET)] } });
  await assert.rejects(prepareProviderJob(unknown.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.' })),
    err => err.message === 'state_base_unknown' && err.status === 409);
  assert.equal(unknown.byKey.size, 0);
});

test('a state route with no node is refused (state_node_required); Story Atom unreachable is passed on (503)', async () => {
  const none = harness({});
  await assert.rejects(prepareProviderJob(none.ctx, prep('cast_state', { prompt: 'Edit image 1. Change.' })), err => err.message === 'state_node_required');
  const down = harness({ states: { state_julie_tired: STATE }, saError: Object.assign(new Error('story_atom_unavailable'), { status: 503 }) });
  await assert.rejects(prepareProviderJob(down.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.' })), err => err.message === 'story_atom_unavailable');
  assert.equal(down.byKey.size, 0);
});

test('a state\'s media never feeds another state: the caller input is used with a warning (state_from_state); a caller input that is not the own identity sheet is used with a warning (state_input_not_identity)', async () => {
  const h = harness({ states: { state_julie_tired: STATE }, links: { character_julie: [link('cast_turnaround', SHEET)] } });
  const a = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.', idempotency_key: 'chain-steer-from-state',
    inputs: [{ role: 'image_references', media_id: media('x'), node: 'state_julie_open' }] }));
  assert.ok(a.data.warnings.some(w => w.code === 'state_from_state'));
  assert.deepEqual(h.spec().inputs, [image(media('x'), 'state_julie_open')], 'the caller input is accepted as given');
  const b = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.', idempotency_key: 'chain-steer-not-identity',
    inputs: [{ role: 'image_references', media_id: media('x') }] }));
  assert.ok(b.data.warnings.some(w => w.code === 'state_input_not_identity'));
  // The own identity sheet, given by the caller, is accepted with no warning.
  const c = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.', idempotency_key: 'chain-steer-own-sheet', inputs: [{ role: 'image_references', media_id: SHEET }] }));
  // cast_state is a preset route, so the caller prompt also carries the preset warnings; no state_* warning is raised.
  assert.deepEqual(c.data.warnings.filter(w => w.code.startsWith('state_')), []);
  assert.deepEqual(h.spec().inputs, [{ role: 'image_references', media_id: SHEET }]);
});

// ---------------------------------------------------------------- (e) waiting: the dependency tree
test('a parent not stored yet: the job is prepared as waiting_parent, not refused, with no inputs, and it is never submitted', async () => {
  const h = harness({ sa: SA_STYLE });
  const r = await prepareProviderJob(h.ctx, prep('location_icon', { node: 'location_diner', graph: { name: 'Diner', contents: [], lighting: 'warm amber' } }));
  assert.equal(r.data.state, 'waiting_parent');
  assert.deepEqual(r.data.waiting_parent, [{ step: 'draft', node: 'location_diner', slot: 'location_draft' }]);
  assert.deepEqual(h.spec().waiting_parent, { missing: [{ step: 'draft', node: 'location_diner', slot: 'location_draft' }] });
  assert.equal(h.spec().inputs, undefined);
  assert.equal(h.spec().arguments.params.medias, undefined, 'no medias argument until the inputs are read');
  assert.match(r.summary, /waits for its parent image/);
  assert.equal(h.submitted, 0);
});

test('waiting: a sub-location waits for its parent\'s draft; location_final waits for the icon; a cast state waits for its identity sheet', async () => {
  const sub = harness({ sa: SA_STYLE });
  assert.deepEqual((await prepareProviderJob(sub.ctx, prep('sublocation', { node: 'sublocation_booth', parent_node: 'location_diner', graph: { name: 'Booth', contents: [], lighting: 'warm amber' } }))).data.waiting_parent,
    [{ step: 'draft', node: 'location_diner', slot: 'location_draft' }]);
  const fin = harness({ links: { location_diner: [link('location_draft', DRAFT)] } });
  assert.deepEqual((await prepareProviderJob(fin.ctx, prep('location_final', { node: 'location_diner' }))).data.waiting_parent,
    [{ step: 'perspective', node: 'location_diner', slot: 'location_icon' }]);
  const state = harness({ states: { state_julie_tired: STATE } });
  assert.deepEqual((await prepareProviderJob(state.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.' }))).data.waiting_parent,
    [{ step: 'identity', node: 'character_julie', slot: 'cast_turnaround' }]);
});

test('a stale parent link is not a parent: the job waits', async () => {
  const h = harness({ states: { state_julie_tired: STATE }, links: { character_julie: [link('cast_turnaround', SHEET, { is_stale: true })] } });
  const r = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.' }));
  assert.equal(r.data.state, 'waiting_parent');
});

test('release: the same key re-checks and waits again while the parent is missing; once the parent is stored a NEW key prepares it ready', async () => {
  const links = { character_julie: [] };
  const h = harness({ states: { state_julie_tired: STATE }, links });
  const first = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.' }));
  const again = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.' }));
  assert.equal(again.data.job_id, first.data.job_id, 'the same key returns the same waiting job');
  assert.equal(again.data.state, 'waiting_parent');
  // The identity sheet is stored: the same key now carries a different spec, which the store refuses (idempotency_conflict).
  links.character_julie.push(link('cast_turnaround', SHEET));
  await assert.rejects(prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.' })), err => /idempotency_conflict/.test(err.message));
  // A prepare with a new key is the release: the job is ready, with its input.
  const ready = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.', idempotency_key: 'chain-prepare-0002' }));
  assert.equal(ready.data.state, 'prepared');
  assert.equal(ready.data.waiting_parent, null);
  assert.deepEqual(h.spec().inputs, [image(SHEET, 'character_julie')]);
});

test('a waiting job that is approved is still never submitted (parent_not_ready), before any provider call', async () => {
  const h = harness({ states: { state_julie_tired: STATE } });
  const waiting = await prepareProviderJob(h.ctx, prep('cast_state', { node: 'state_julie_tired', prompt: 'Edit image 1. Change.' }));
  h.byId.get(waiting.data.job_id).state = 'approved';
  await assert.rejects(executeProviderJob(h.ctx, { project_id: PROJECT, job_id: waiting.data.job_id, expected_version: 1 }),
    err => err.message === 'parent_not_ready' && err.details.missing[0].slot === 'cast_turnaround');
  assert.equal(h.submitted, 0);
});

test('a job with every input stored is not marked waiting, and its view reads prepared', async () => {
  const h = harness({ sa: SA_STYLE, links: { location_diner: [link('location_draft', DRAFT)] } });
  const r = await prepareProviderJob(h.ctx, prep('location_icon', { node: 'location_diner', graph: { name: 'Diner', contents: [], lighting: 'warm amber' } }));
  assert.equal(r.data.state, 'prepared');
  assert.equal(h.spec().waiting_parent, undefined);
});
