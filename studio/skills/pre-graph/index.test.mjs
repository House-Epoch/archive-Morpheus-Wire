import test from 'node:test';
import assert from 'node:assert/strict';
import { PRE_GRAPH, preGraph, statusOf } from './index.mjs';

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
test('runs the pregraph and sets the mvg flag from report events', async () => {
  let seen;
  const events = [];
  const out = await preGraph({ client, project: 'project_a', report: e => events.push(e.type), run: async a => { seen = a; a.report({ type: 'mvg' }); return { done: true, graph_status: 'satisfied', stage1: null }; } });
  assert.equal(seen.project, 'project_a');
  assert.deepEqual(events, ['mvg']);
  assert.deepEqual({ ...out, result: undefined }, { project: 'project_a', mvg: true, done: true, status: 'done', result: undefined });
});
test('workflow completion without a saved graph is surfaced separately', async () => {
  const out = await preGraph({ client, project: 'project_a', run: async () => ({ done: true, graph_status: 'empty' }) });
  assert.equal(out.done, true);
  assert.equal(out.mvg, false);
  assert.equal(out.status, 'graph_missing');
});
test('no mvg event: mvg false, status mapped', async () => {
  const out = await preGraph({ client, project: 'project_a', run: async () => ({ blocked: true }) });
  assert.equal(out.mvg, false);
  assert.equal(out.status, 'blocked');
  assert.equal(out.done, false);
});
test('a build the engine aborted (abort code) is failed and not done, even when the result also says done', async () => {
  const out = await preGraph({ client, project: 'project_a', run: async () => ({ done: true, blocked: true, abort: 'auth_failed', graph_status: 'empty' }) });
  assert.equal(out.status, 'failed');
  assert.equal(out.done, false);
  assert.equal(statusOf({ done: false, blocked: true, abort: 'budget_exhausted' }), 'failed');
  assert.equal(statusOf({ done: false, blocked: true }), 'blocked');
  assert.equal(statusOf({ done: true, graph_status: 'empty' }), 'graph_missing');
});
test('stage1Only and source pass through to run; source is not required', async () => {
  let seen;
  await preGraph({ client, project: 'project_a', source: 'text', stage1Only: true, run: async a => { seen = a; return {}; } });
  assert.equal(seen.stage1Only, true);
  assert.equal(seen.source, 'text');
  await preGraph({ client, project: 'project_a', run: async a => { seen = a; return {}; } });
  assert.equal(seen.source, undefined);
});
test('run errors propagate', async () => {
  await assert.rejects(preGraph({ client, project: 'project_a', run: async () => { throw new Error('boom'); } }), /boom/);
});
