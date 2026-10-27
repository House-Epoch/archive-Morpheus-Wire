import test from 'node:test';
import assert from 'node:assert/strict';
import { MAKE_REFERENCES, REVIEW_REFERENCES, makeReferences, reviewReferences } from './index.mjs';

// Answers each tool by name; the states confirm and the wave both succeed by default.
const stub = (replies = {}) => {
  const calls = [];
  const run = async (ctx, name, json) => {
    calls.push([name, JSON.parse(json)]);
    return replies[name] ?? { ok: true, data: { wave: 'references', state: 'pending_approval' } };
  };
  return { calls, run };
};
const PROJECT = 'project_julie';

test('descriptor names the pipeline and requires project and scope', () => {
  assert.equal(MAKE_REFERENCES.name, 'make-references');
  assert.deepEqual(MAKE_REFERENCES.input_schema.required, ['project_id', 'scope']);
  assert.deepEqual(MAKE_REFERENCES.input_schema.properties.scope.enum, ['all', 'chosen']);
});

test('scope all, no states: one approval request for the references wave, with no include', async () => {
  const s = stub();
  const out = await makeReferences({ ctx: {}, run: s.run, project_id: PROJECT, scope: 'all' });
  assert.deepEqual(s.calls, [['wave', { action: 'request_approval', project_id: PROJECT, wave: 'references' }]]);
  assert.deepEqual(out.steps, []);
  assert.equal(out.wave.state, 'pending_approval');
});

test('confirmed states run first, then the one wave; chosen nodes become prefixes', async () => {
  const s = stub();
  const out = await makeReferences({ ctx: {}, run: s.run, project_id: PROJECT, scope: 'chosen', nodes: ['julie', 'house'], confirmed_states: ['julie_wet_hair'] });
  assert.deepEqual(s.calls.map(([n, a]) => [n, a.action]), [['states', 'confirm'], ['wave', 'request_approval']]);
  assert.deepEqual(s.calls[0][1], { project_id: PROJECT, action: 'confirm', states: ['julie_wet_hair'] });
  assert.deepEqual(s.calls[1][1].include, ['julie:', 'house:']);
  assert.equal(out.steps[0].tool, 'states');
});

test('exclude passes through with scope chosen', async () => {
  const s = stub();
  await makeReferences({ ctx: {}, run: s.run, project_id: PROJECT, scope: 'chosen', nodes: ['julie'], exclude: ['julie:back'] });
  assert.deepEqual(s.calls[0][1].exclude, ['julie:back']);
});

test('invalid combinations are refused before any call', async () => {
  const bad = [
    { project_id: PROJECT, scope: 'chosen' },
    { project_id: PROJECT, scope: 'chosen', nodes: [] },
    { project_id: PROJECT, scope: 'all', nodes: ['julie'] },
    { project_id: PROJECT, scope: 'all', exclude: ['julie:back'] },
    { project_id: PROJECT, scope: 'by_kind' },
    { project_id: PROJECT, scope: 'all', confirmed_states: [] },
    { project_id: PROJECT, scope: 'all', step: 'approve' },
    { scope: 'all' },
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(makeReferences({ ctx: {}, run: s.run, ...input }), e => e.code === 'invalid_request', JSON.stringify(input));
    assert.equal(s.calls.length, 0, JSON.stringify(input));
  }
});

test('a failing states confirm stops the pipeline before the wave is priced', async () => {
  const s = stub({ states: { ok: false, data: { error: 'invalid_arguments' } } });
  await assert.rejects(makeReferences({ ctx: {}, run: s.run, project_id: PROJECT, scope: 'all', confirmed_states: ['julie_wet_hair'] }), e => e.code === 'invalid_arguments');
  assert.deepEqual(s.calls.map(([n]) => n), ['states']);
});

const WAVE = 'wave_' + 'c'.repeat(32);

test('review descriptor: results and submit only, one wave, never a board', () => {
  assert.equal(REVIEW_REFERENCES.name, 'make-references-review');
  assert.deepEqual(REVIEW_REFERENCES.input_schema.required, ['project_id', 'wave_id', 'action']);
  assert.deepEqual(REVIEW_REFERENCES.input_schema.properties.action.enum, ['results', 'submit']);
  assert.doesNotMatch(JSON.stringify(REVIEW_REFERENCES), /director|board/i);
});

test('results reads the wave through the review tool with no decisions', async () => {
  const s = stub({ review: { ok: true, data: { title: 'References', rows: [], total: { rows: 0 } } } });
  const out = await reviewReferences({ ctx: {}, run: s.run, project_id: PROJECT, wave_id: WAVE, action: 'results' });
  assert.deepEqual(s.calls, [['review', { action: 'results', project_id: PROJECT, wave_id: WAVE }]]);
  assert.equal(out.title, 'References');
});

test('submit sends one decision per item to the review tool', async () => {
  const s = stub();
  const decisions = [{ item: 'julie:front', decision: 'keep' }, { item: 'julie:back', decision: 'redo', note: 'coat' }];
  await reviewReferences({ ctx: {}, run: s.run, project_id: PROJECT, wave_id: WAVE, action: 'submit', decisions });
  assert.deepEqual(s.calls, [['review', { action: 'submit', project_id: PROJECT, wave_id: WAVE, decisions }]]);
});

test('review refusals come before any call: submit without decisions, repeats, decisions with results, bad values, bad wave', async () => {
  const dup = [{ item: 'julie:front', decision: 'keep' }, { item: 'julie:front', decision: 'redo' }];
  const bad = [
    { project_id: PROJECT, wave_id: WAVE, action: 'submit' },
    { project_id: PROJECT, wave_id: WAVE, action: 'submit', decisions: [] },
    { project_id: PROJECT, wave_id: WAVE, action: 'submit', decisions: dup },
    { project_id: PROJECT, wave_id: WAVE, action: 'results', decisions: dup },
    { project_id: PROJECT, wave_id: WAVE, action: 'submit', decisions: [{ item: 'julie:front', decision: 'approve' }] },
    { project_id: PROJECT, wave_id: 'wave_short', action: 'results' },
    { project_id: PROJECT, wave_id: WAVE, action: 'approve' },
    { project_id: PROJECT, action: 'results' },
  ];
  for (const input of bad) {
    const s = stub();
    await assert.rejects(reviewReferences({ ctx: {}, run: s.run, ...input }), e => e.code === 'invalid_request', JSON.stringify(input));
    assert.equal(s.calls.length, 0, JSON.stringify(input));
  }
});

test('a refused review call keeps the tool error as the code', async () => {
  const s = stub({ review: { ok: false, data: { error: 'STORYBOARD_NOT_READY' } } });
  await assert.rejects(reviewReferences({ ctx: {}, run: s.run, project_id: PROJECT, wave_id: WAVE, action: 'results' }), e => e.code === 'STORYBOARD_NOT_READY');
});
