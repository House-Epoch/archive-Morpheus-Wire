import test from 'node:test';
import assert from 'node:assert/strict';
import { GRAPH_ENRICHMENT, startEnrichment, enrichmentStatus, shouldAutostartEnrichment, graphEnrichment } from './index.mjs';

const WRITTEN = { characters: 2, locations: 1, wardrobe: 3, state: 1, action: 4 };
const ENRICH = { windows: 3, calls: 9, counts_before: {}, counts_after: {}, written: WRITTEN };

// A hand-rolled Story Atom client: start answers { run, status }; story_atom_run answers the queued replies in order (the last repeats).
const fake = ({ start = { run: 'run_1', status: 'running' }, runs = [{ status: 'running' }, { status: 'done', done: true, result: { enrichment: ENRICH } }] } = {}) => {
  const calls = [];
  const queue = [...runs];
  return { calls, call: async (name, args) => {
    calls.push([name, args]);
    if (name === 'story_atom_enrich_start') return typeof start === 'function' ? start(args) : start;
    const next = queue.length > 1 ? queue.shift() : queue[0];
    if (next instanceof Error) throw next;
    return next;
  } };
};
const instant = { pollMs: 0, sleep: async () => undefined };

test('descriptor names the skill and requires project and action', () => {
  assert.equal(GRAPH_ENRICHMENT.name, 'graph-enrichment');
  assert.deepEqual(GRAPH_ENRICHMENT.input_schema.required, ['project_id', 'action']);
  assert.deepEqual(GRAPH_ENRICHMENT.input_schema.properties.action.enum, ['start', 'status']);
});

test('startEnrichment starts, polls to done and returns the enrichment', async () => {
  const client = fake();
  const events = [];
  const out = await startEnrichment({ client, project_id: 'project_a', report: e => events.push(e), ...instant });
  assert.deepEqual(out, { status: 'done', run: 'run_1', enrichment: ENRICH });
  assert.deepEqual(client.calls.map(c => c[0]), ['story_atom_enrich_start', 'story_atom_run', 'story_atom_run']);
  assert.deepEqual(client.calls[0][1], { project_id: 'project_a' });
  assert.deepEqual(events[0], { type: 'enrich_started', run: 'run_1', status: 'running' });
});

test('force travels to story_atom_enrich_start', async () => {
  const client = fake();
  await startEnrichment({ client, project_id: 'project_a', force: true, ...instant });
  assert.deepEqual(client.calls[0][1], { project_id: 'project_a', force: true });
});

test('an already finished enrichment (start says done, no force) comes back flagged already_done', async () => {
  const client = fake({ start: { run: 'run_0', status: 'done' }, runs: [{ status: 'done', done: true, result: { enrichment: ENRICH } }] });
  const out = await startEnrichment({ client, project_id: 'project_a', ...instant });
  assert.equal(out.already_done, true);
  assert.equal(out.status, 'done');
});

test('a failed run throws its error; a blocked run returns blocked; a stop returns stopped', async () => {
  await assert.rejects(startEnrichment({ client: fake({ runs: [{ status: 'failed', error: 'MODEL_REFUSED' }] }), project_id: 'p', ...instant }), /MODEL_REFUSED/);
  const blocked = await startEnrichment({ client: fake({ runs: [{ done: true, result: { blocked: true, abort: 'quota_exhausted' } }] }), project_id: 'p', ...instant });
  assert.equal(blocked.status, 'blocked');
  const stop = new AbortController(); stop.abort();
  assert.equal((await startEnrichment({ client: fake(), project_id: 'p', signal: stop.signal, ...instant })).status, 'stopped');
});

test('no run from the start tool is an error, bad input is invalid_request', async () => {
  await assert.rejects(startEnrichment({ client: fake({ start: {} }), project_id: 'p', ...instant }), /no run/);
  await assert.rejects(startEnrichment({ client: fake(), project_id: '' }), { code: 'invalid_request' });
  await assert.rejects(startEnrichment({ project_id: 'p' }), { code: 'invalid_request' });
});

test('a transient poll error is retried; an interrupted run is started again', async () => {
  const flaky = fake({ runs: [new Error('HTTP 502'), { status: 'done', done: true, result: { enrichment: ENRICH } }] });
  assert.equal((await startEnrichment({ client: flaky, project_id: 'p', ...instant })).status, 'done');
  let starts = 0;
  const client = fake({ start: () => ({ run: 'run_' + ++starts, status: 'running' }), runs: [{ status: 'failed', error: 'RUN_INTERRUPTED' }, { status: 'done', done: true, result: { enrichment: ENRICH } }] });
  const events = [];
  const out = await startEnrichment({ client, project_id: 'p', report: e => events.push(e.type), ...instant });
  assert.equal(out.run, 'run_2');
  assert.ok(events.includes('enrich_interrupted') && events.includes('enrich_resumed'));
});

test('enrichmentStatus reads once, without polling', async () => {
  const client = fake({ runs: [{ status: 'running' }] });
  assert.deepEqual(await enrichmentStatus({ client, run: 'run_1' }), { status: 'running', run: 'run_1', enrichment: null });
  assert.equal(client.calls.length, 1);
  const done = await enrichmentStatus({ client: fake({ runs: [{ done: true, result: { enrichment: ENRICH } }] }), run: 'run_1' });
  assert.equal(done.status, 'done');
  assert.deepEqual(done.enrichment.written, WRITTEN);
  assert.equal((await enrichmentStatus({ client: fake({ runs: [{ status: 'failed', error: 'x' }] }), run: 'r' })).error, 'x');
});

test('autostart fires on status done and not on anything else, and GRAPH_ENRICH_AUTOSTART=0 disables it', () => {
  assert.equal(shouldAutostartEnrichment({ status: 'done', env: {} }), true);
  assert.equal(shouldAutostartEnrichment({ status: 'done', env: { GRAPH_ENRICH_AUTOSTART: '1' } }), true);
  for (const status of ['failed', 'graph_missing', 'graph_unverified', 'blocked', 'stopped', 'needs_repair', 'running', undefined]) {
    assert.equal(shouldAutostartEnrichment({ status, env: {} }), false, String(status));
  }
  assert.equal(shouldAutostartEnrichment({ status: 'done', env: { GRAPH_ENRICH_AUTOSTART: '0' } }), false);
  assert.equal(shouldAutostartEnrichment(), false);
});

test('the chat entry routes start and status to ctx.enrichment for the open project', async () => {
  const seen = [];
  const ctx = { project: 'project_a', enrichment: { start: (p, o) => { seen.push(['start', p, o]); return { status: 'running' }; }, status: p => { seen.push(['status', p]); return { status: 'none' }; } } };
  assert.deepEqual(await graphEnrichment({ ctx, action: 'start', force: true }), { status: 'running' });
  assert.deepEqual(await graphEnrichment({ ctx, action: 'status' }), { status: 'none' });
  assert.deepEqual(seen, [['start', 'project_a', { force: true }], ['status', 'project_a']]);
  await assert.rejects(graphEnrichment({ ctx, action: 'nope' }), { code: 'invalid_request' });
  await assert.rejects(graphEnrichment({ ctx: {}, action: 'start' }), { code: 'invalid_request' });
});
