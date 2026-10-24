import test from 'node:test';
import assert from 'node:assert/strict';
import { TOOLS, present, WRITE } from './fill-fields.mjs';
import { FILL_STEPS } from '../skills/fill-media-fields/index.mjs';

const P = 'project_julie_opening';
const tool = TOOLS.find(t => t.name === 'fill_fields');

// A node as story_atom_node returns it (unwrapped by the sa helper from structuredContent).
const node = (kind, name, fields = {}, description = '') => ({ structuredContent: { node: { id: name.toLowerCase(), kind, name, description, fields } } });

// Fake ctx: sa('story_atom_node') returns the node given; explore and graphNote are recorded.
function fakeCtx({ n, running = true, explore, receipt = { status: 'applied' }, noteId = 'inbox_4' } = {}) {
  const calls = [];
  return {
    calls, project: P, person: { id: 'u1', email: 'x@example.invalid' },
    async sa(name, args) { calls.push(['sa', name, args]); return n; },
    async explore(options) {
      calls.push(['explore', options]);
      if (explore instanceof Error) throw explore;
      return explore ?? [{ id: 'explore_1', url: '/studio-api/explore/explore_1', prompt: options[0].prompt, label: options[0].label }];
    },
    graphNote: {
      async status(project) { calls.push(['status', project]); return { started: running, running, settled: !running }; },
      async start(project) { calls.push(['start', project]); return { started: true, running: true }; },
      async note(project, body) { calls.push(['note', project, body]); return noteId ? { id: noteId } : null; },
      async receipt(project, id) { calls.push(['receipt', project, id]); return receipt; },
    },
  };
}

test('check on a cast node: finds the missing fields and the tell names them in plain words', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', { appearance: 'short dark hair and a quick smile' }) });
  const out = await tool.handler(ctx, { action: 'check', node: 'Julie' });
  assert.equal(out.type, 'cast');
  assert.equal(out.node_name, 'Julie');
  assert.deepEqual(out.missing, ['age', 'wardrobe', 'marks']);
  assert.deepEqual(out.present, ['appearance']);
  assert.equal(out.tell, 'Julie still needs: age, outfit and any marks. Let\'s pick them.');
  assert.equal(out.steps, FILL_STEPS);
  assert.equal(ctx.calls[0][1], 'story_atom_node');
  assert.equal(ctx.calls[0][2].node, 'Julie');
});

test('check: age counts as present when the appearance text states an age', async () => {
  for (const appearance of ['in her mid-30s, short dark hair', '34 years old, tall', 'age 34, freckles', 'in her 30s']) {
    const ctx = fakeCtx({ n: node('characters', 'Julie', { appearance }) });
    const out = await tool.handler(ctx, { action: 'check', node: 'Julie' });
    assert.equal(out.missing.includes('age'), false, appearance);
  }
  assert.equal(present('cast', 'age', { fields: { appearance: 'short dark hair' } }), false);
  assert.equal(present('cast', 'age', { fields: { age: '34' } }), true);
});

test('check: all present gives the ready tell', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', { appearance: 'in her 30s', wardrobe: 'a green raincoat', marks: 'a scar' }) });
  const out = await tool.handler(ctx, { action: 'check', node: 'Julie' });
  assert.deepEqual(out.missing, []);
  assert.equal(out.tell, 'Julie has everything the picture needs.');
});

test('check finds the missing fields per type: location and prop', async () => {
  const loc = await tool.handler(fakeCtx({ n: node('locations', 'Julie\'s House', {}, '') }), { action: 'check', node: 'Julie\'s House' });
  assert.equal(loc.type, 'location');
  assert.deepEqual(loc.missing, ['description', 'lighting', 'interior_exterior']);
  assert.equal(loc.tell, 'Julie\'s House still needs: what it looks like, the lighting and inside or outside. Let\'s pick them.');

  const lit = await tool.handler(fakeCtx({ n: node('locations', 'Kitchen', { appearance: 'A dim kitchen, inside the flat' }) }), { action: 'check', node: 'Kitchen' });
  assert.deepEqual(lit.missing, []);

  const prop = await tool.handler(fakeCtx({ n: node('props', 'Satchel', { material: 'leather' }, 'A worn satchel') }), { action: 'check', node: 'Satchel' });
  assert.equal(prop.type, 'prop');
  assert.deepEqual(prop.missing, ['details']);
  assert.deepEqual(prop.present, ['description', 'material']);
});

test('check on a node that is not a character, place or prop: nothing to fill', async () => {
  const out = await tool.handler(fakeCtx({ n: node('time_points', 'Morning', {}) }), { action: 'check', node: 'Morning' });
  assert.equal(out.type, null);
  assert.deepEqual(out.missing, []);
});

test('explore passes the options and returns the explore array with the fixed tell', async () => {
  const options = [{ label: 'Early 30s', prompt: 'a woman in her early 30s' }, { label: 'Mid 30s', prompt: 'a woman in her mid 30s' }];
  const ctx = fakeCtx({ explore: [{ id: 'explore_1', url: '/studio-api/explore/explore_1', label: 'Early 30s' }, { id: 'explore_2', url: '/studio-api/explore/explore_2', label: 'Mid 30s' }] });
  const out = await tool.handler(ctx, { action: 'explore', options });
  assert.deepEqual(ctx.calls[0], ['explore', options]);
  assert.deepEqual(out.explore, [{ id: 'explore_1', url: '/studio-api/explore/explore_1', label: 'Early 30s' }, { id: 'explore_2', url: '/studio-api/explore/explore_2', label: 'Mid 30s' }]);
  assert.equal(out.tell, 'Here are quick examples. They are only for choosing, not final pictures.');
});

test('explore: limit, unavailable and failed give a plain tell with the options in words and no explore array', async () => {
  const options = [{ label: 'Red coat', prompt: 'red coat' }, { label: 'Grey coat', prompt: 'grey coat' }];
  for (const code of ['explore_limit', 'explore_unavailable', 'explore_failed']) {
    const err = Object.assign(new Error(code), { code });
    const out = await tool.handler(fakeCtx({ explore: err }), { action: 'explore', options });
    assert.equal('explore' in out, false, code);
    assert.deepEqual(out.options, ['Red coat', 'Grey coat']);
    assert.match(out.tell, /Red coat, Grey coat|Red coat and Grey coat/, code);
    assert.doesNotMatch(out.tell, /explore_|inbox_|appearance|wardrobe/, code);
  }
});

test('explore refuses more than 4 options and empty labels', async () => {
  const ctx = fakeCtx();
  await assert.rejects(tool.handler(ctx, { action: 'explore', options: [1, 2, 3, 4, 5].map(i => ({ label: 'L' + i, prompt: 'p' })) }), /options_required/);
  await assert.rejects(tool.handler(ctx, { action: 'explore', options: [{ label: ' ', prompt: 'p' }] }), /invalid_options/);
  assert.equal(ctx.calls.length, 0);
});

test('write builds one correction note with the contract mapping and sends it through graphNote', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', { appearance: 'short dark hair' }), running: true });
  const out = await tool.handler(ctx, { action: 'write', node: 'Julie', fields: { age: 'mid-30s', wardrobe: 'a faded green raincoat', marks: 'a small scar over her left eyebrow' } });
  const note = ctx.calls.find(c => c[0] === 'note');
  assert.equal(note[1], P);
  assert.equal(note[2].kind, 'correction');
  assert.equal(note[2].text, 'Julie is mid-30s. Julie wears a faded green raincoat. Julie has a small scar over her left eyebrow.');
  assert.deepEqual(out, { accepted: true, note_id: 'inbox_4', tell: 'Saved. I\'m adding that to the story now.' });
  assert.equal(ctx.calls.some(c => c[0] === 'start'), false);
});

test('write starts the loop first when none is running (same as graph_note)', async () => {
  const ctx = fakeCtx({ n: node('locations', 'Kitchen', {}), running: false });
  await tool.handler(ctx, { action: 'write', node: 'Kitchen', fields: { lighting: 'warm lamplight', interior_exterior: 'interior', description: 'a cramped room with yellow walls' } });
  assert.deepEqual(ctx.calls.map(c => c[0]), ['sa', 'status', 'start', 'note']);
  assert.equal(ctx.calls[3][2].text, 'The light is warm lamplight. Kitchen is set inside. A cramped room with yellow walls.');
});

test('write maps prop fields into the prop text', async () => {
  const ctx = fakeCtx({ n: node('props', 'Satchel', {}) });
  await tool.handler(ctx, { action: 'write', node: 'Satchel', fields: { material: 'worn leather', details: 'a brass clasp' } });
  assert.equal(ctx.calls.find(c => c[0] === 'note')[2].text, 'Satchel is made of worn leather. A brass clasp.');
});

test('write refuses empty fields and never writes values that were not chosen', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', {}) });
  await assert.rejects(tool.handler(ctx, { action: 'write', node: 'Julie', fields: {} }), /fields_required/);
  await assert.rejects(tool.handler(ctx, { action: 'write', node: 'Julie', fields: { age: '   ' } }), /fields_required/);
  assert.equal(ctx.calls.some(c => c[0] === 'note'), false);
});

test('write refuses a field the node type does not have', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', {}) });
  await assert.rejects(tool.handler(ctx, { action: 'write', node: 'Julie', fields: { lighting: 'warm' } }), /invalid_field/);
  assert.equal(ctx.calls.some(c => c[0] === 'note'), false);
});

test('write reports a note that did not land', async () => {
  const ctx = fakeCtx({ n: node('characters', 'Julie', {}), noteId: null });
  const out = await tool.handler(ctx, { action: 'write', node: 'Julie', fields: { marks: 'a scar' } });
  assert.equal(out.accepted, false);
  assert.equal(out.tell, 'That didn\'t land. Do you want me to send it again?');
});

test('receipt reads the note once and tells the outcome in plain words', async () => {
  for (const [status, tell] of [['applied', 'Added.'], ['failed', 'That didn\'t land. Do you want me to send it again?'], ['routed', 'Still working on that.']]) {
    const ctx = fakeCtx({ receipt: { status } });
    const out = await tool.handler(ctx, { action: 'receipt', note_id: 'inbox_4' });
    assert.deepEqual(ctx.calls, [['receipt', P, 'inbox_4']]);
    assert.deepEqual(out, { note_id: 'inbox_4', status, tell });
  }
  await assert.rejects(tool.handler(fakeCtx(), { action: 'receipt', note_id: 'x' }), /invalid_id/);
});

test('the mapping has one writer per field and the sentences name no field', () => {
  assert.deepEqual(Object.keys(WRITE.cast), ['appearance', 'age', 'wardrobe', 'marks']);
  assert.equal(WRITE.location.interior_exterior('Kitchen', 'exterior'), 'Kitchen is set outside.');
});

test('description length is within the limit and the tool schema is closed', () => {
  assert.ok(tool.description.length <= 260, String(tool.description.length));
  assert.equal(tool.params.additionalProperties, false);
  assert.equal(typeof tool.handler, 'function');
});
