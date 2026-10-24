import test from 'node:test';
import assert from 'node:assert/strict';
import { MAKE_REFERENCES, makeReferences } from './index.mjs';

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

test('scope all, no states: one estimate of the references wave, with no include', async () => {
  const s = stub();
  const out = await makeReferences({ ctx: {}, run: s.run, project_id: PROJECT, scope: 'all' });
  assert.deepEqual(s.calls, [['wave', { action: 'estimate', project_id: PROJECT, wave: 'references' }]]);
  assert.deepEqual(out.steps, []);
  assert.equal(out.wave.state, 'pending_approval');
});

test('confirmed states run first, then the one wave; chosen nodes become prefixes', async () => {
  const s = stub();
  const out = await makeReferences({ ctx: {}, run: s.run, project_id: PROJECT, scope: 'chosen', nodes: ['julie', 'house'], confirmed_states: ['julie_wet_hair'], step: 'request' });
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
