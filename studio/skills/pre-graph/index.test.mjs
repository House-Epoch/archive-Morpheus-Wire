import test from 'node:test';
import assert from 'node:assert/strict';
import { PRE_GRAPH, preGraph } from './index.mjs';

const client = { call: async () => ({}) };

test('descriptor is a valid schema object', () => {
  assert.equal(PRE_GRAPH.name, 'pre-graph');
  assert.equal(PRE_GRAPH.input_schema.type, 'object');
  assert.equal(PRE_GRAPH.input_schema.oneOf.length, 2);
  assert.ok(PRE_GRAPH.description && PRE_GRAPH.output);
  assert.equal(JSON.parse(JSON.stringify(PRE_GRAPH)).name, 'pre-graph');
});
test('input is validated', async () => {
  await assert.rejects(preGraph({ client, project: '', run: async () => ({}) }), { code: 'invalid_request' });
  await assert.rejects(preGraph({ project: 'project_a', run: async () => ({}) }), { code: 'invalid_request' });
});
test('runs in binding mode by default and sets the mvg flag from report events', async () => {
  let seen;
  const events = [];
  const out = await preGraph({ client, project: 'project_a', report: e => events.push(e.type), run: async a => { seen = a; a.report({ type: 'mvg' }); return { done: true, stage1: null }; } });
  assert.equal(seen.stage2Mode, 'binding');
  assert.equal(seen.project, 'project_a');
  assert.deepEqual(events, ['mvg']);
  assert.deepEqual({ ...out, result: undefined }, { project: 'project_a', mvg: true, done: true, status: 'done', result: undefined });
});
test('no mvg event: mvg false, status mapped; stage2Mode override passes through', async () => {
  let seen;
  const out = await preGraph({ client, project: 'project_a', stage2Mode: 'cloud', run: async a => { seen = a; return { blocked: true }; } });
  assert.equal(seen.stage2Mode, 'cloud');
  assert.equal(out.mvg, false);
  assert.equal(out.status, 'blocked');
  assert.equal(out.done, false);
});
test('stage1Only and source pass through to run; source is not required', async () => {
  let seen;
  await preGraph({ client, project: 'project_a', source: 'text', stage1Only: true, run: async a => { seen = a; return {}; } });
  assert.equal(seen.stage1Only, true);
  assert.equal(seen.source, 'text');
  assert.equal(seen.stage2Mode, 'binding');
  await preGraph({ client, project: 'project_a', run: async a => { seen = a; return {}; } });
  assert.equal(seen.source, undefined);
});
test('run errors propagate', async () => {
  await assert.rejects(preGraph({ client, project: 'project_a', run: async () => { throw new Error('boom'); } }), /boom/);
});
