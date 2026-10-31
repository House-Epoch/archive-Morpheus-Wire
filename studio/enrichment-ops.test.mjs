import test from 'node:test';
import assert from 'node:assert/strict';
import { createSkillOps, skillToolCtx } from './skill-ops.mjs';

const WRITTEN = { characters: 2, locations: 1, wardrobe: 0, state: 1, action: 4 };
const person = { id: 'u1', email: 'a@b.c' };
const tick = () => new Promise(r => setTimeout(r, 25));

// Story Atom as the op reaches it: mcp(person,'sa') -> { call } returning MCP results (structuredContent).
function rig({ runs, startFails = false, users = new Set(['a@b.c']) } = {}) {
  const calls = [], notices = [], logs = [], cleared = [];
  const queue = [...(runs ?? [{ status: 'running' }, { status: 'done', done: true, result: { enrichment: { written: WRITTEN } } }])];
  const sa = { call: async (name, args) => {
    calls.push([name, args]);
    if (name === 'story_atom_enrich_start') { if (startFails) throw new Error('sa_down'); return { structuredContent: { run: 'run_' + calls.filter(c => c[0] === name).length, status: 'running' } }; }
    return { structuredContent: queue.length > 1 ? queue.shift() : queue[0] };
  } };
  const ops = createSkillOps({ env: {}, dataDir: '.', users, pregraphActive: new Set(), mcp: async () => sa, livePerson: p => p,
    callWithSession: fn => fn(), recordCost: () => undefined, providerReady: () => ({ ok: true }),
    notify: (p, project, result) => notices.push({ project, ...result }), invalidateStoryCache: p => cleared.push(p),
    log: l => logs.push(l), enrichPollMs: 1 });
  const DONE = { status: 'done', done: true, result: { enrichment: { written: WRITTEN } } };
  // Ends any run still polling, so the test process can exit.
  const finish = async () => { queue.length = 0; queue.push(DONE); await tick(); await tick(); };
  return { ops, calls, notices, logs, cleared, finish };
}

test('start returns at once, polls in the background, then invalidates the cache and notices started and finished with counts', async () => {
  const { ops, notices, cleared, calls } = rig();
  const view = await ops.enrichment(person, 'project_a').start();
  assert.equal(view.status, 'running');
  await tick(); await tick();
  const status = ops.enrichment(person, 'project_a').status();
  assert.equal(status.status, 'done');
  assert.deepEqual(status.enrichment.written, WRITTEN);
  assert.deepEqual(cleared, ['project_a']);
  assert.deepEqual(notices.map(n => n.outcome), ['skill-pending', 'skill-success']);
  assert.equal(notices[1].tool_result.content, 'Story enrichment finished, adding looks for 2 cast members, 1 condition state, motion for 4 scene spans and looks for 1 place; details not stated in the source are marked inferred.');
  assert.notEqual(notices[0].tool_call_id, notices[1].tool_call_id);
  assert.ok(calls.some(c => c[0] === 'story_atom_run'));
});

test('one live run per project: a second start returns the existing one and starts nothing', async () => {
  const { ops, calls, finish } = rig({ runs: [{ status: 'running' }] });
  const first = await ops.enrichment(person, 'project_a').start();
  const second = await ops.enrichment(person, 'project_a').start();
  assert.equal(second.already_running, true);
  assert.equal(calls.filter(c => c[0] === 'story_atom_enrich_start').length, 1);
  assert.equal(second.started, first.started);
  await ops.enrichment(person, 'project_b').start();
  assert.equal(calls.filter(c => c[0] === 'story_atom_enrich_start').length, 2);
  await finish();
});

test('a finished run can be started again (force reaches Story Atom)', async () => {
  const { ops, calls } = rig();
  await ops.enrichment(person, 'project_a').start();
  await tick(); await tick();
  const again = await ops.enrichment(person, 'project_a').start({ force: true });
  assert.equal(again.status, 'running');
  assert.deepEqual(calls.filter(c => c[0] === 'story_atom_enrich_start').map(c => c[1]), [{ project_id: 'project_a' }, { project_id: 'project_a', force: true }]);
});

test('a failure is logged loudly, noticed, and the cache is still dropped; nothing throws into the caller', async () => {
  const { ops, logs, notices, cleared } = rig({ startFails: true });
  await ops.enrichment(person, 'project_a').start();
  await tick();
  assert.equal(ops.enrichment(person, 'project_a').status().status, 'failed');
  assert.ok(logs.some(l => l.kind === 'enrichment_failed' && /sa_down/.test(l.error)));
  assert.deepEqual(notices.map(n => n.outcome), ['skill-failure']);
  assert.deepEqual(cleared, ['project_a']);
});

test('refuses people off the allowlist and runs that belong to someone else', async () => {
  const { ops, finish } = rig({ runs: [{ status: 'running' }] });
  await assert.rejects(ops.enrichment({ id: 'u9', email: 'x@y.z' }, 'project_a').start(), { status: 403 });
  assert.throws(() => ops.enrichment(person, 'nope'), { status: 400 });
  await ops.enrichment(person, 'project_a').start();
  const other = { id: 'u2', email: 'a@b.c' };
  await assert.rejects(ops.enrichment(other, 'project_a').start(), { status: 404 });
  assert.equal(ops.enrichmentSnapshot(other, 'project_a'), null);
  assert.equal(ops.enrichmentSnapshot(person, 'project_a').status, 'running');
  assert.equal(ops.enrichment(person, 'project_c').status().status, 'none');
  await finish();
});

test('the chat ctx binds start and status to the person', async () => {
  const { ops, finish } = rig({ runs: [{ status: 'running' }] });
  const ctx = skillToolCtx(ops, person);
  assert.equal((await ctx.enrichment.start('project_a')).status, 'running');
  assert.equal(ctx.enrichment.status('project_a').status, 'running');
  await finish();
});

test('the finished notice names each count in plain words (cast looks, outfits, condition states, motion, places)', async () => {
  const written = { state: 8, action: 78, wardrobe: 21, locations: 12, characters: 23 };
  const { ops, notices } = rig({ runs: [{ status: 'done', done: true, result: { enrichment: { written } } }] });
  await ops.enrichment(person, 'project_b').start();
  await tick(); await tick();
  const done = notices.find(n => n.outcome === 'skill-success');
  assert.equal(done.tool_result.content, 'Story enrichment finished, adding looks for 23 cast members, 21 outfits, 8 condition states, motion for 78 scene spans and looks for 12 places; details not stated in the source are marked inferred.');
});
