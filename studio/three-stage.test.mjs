import test from 'node:test';
import assert from 'node:assert/strict';
import { CONFIG, runPregraph } from './pregraph.mjs';
import { runStage2Mode } from './stage2-modes.mjs';

const sc = x => ({ structuredContent: x });

// Stage modules as stubs: each call is logged in order, so a test can see which stage ran and when.
function stubStages(order, { withCleanup = true } = {}) {
  const loaded = [];
  const loadStage = async name => {
    loaded.push(name);
    if (name === 'fast-bind') return { runFastBind: async ctx => { order.push('binding'); return { ctxKeys: Object.keys(ctx).length }; } };
    if (name === 'binding') return {
      runBinding: async () => { order.push('whole-list'); },
      ...(withCleanup ? { runCleanup: async () => { order.push('cleanup'); } } : {}),
    };
    throw new Error('unexpected stage module ' + name);
  };
  return { loadStage, loaded };
}

test('binding mode, three (default): fastBind runs, then cleanup; the stage events come in order with ms', async () => {
  const order = [], reports = [], recs = [];
  const { loadStage } = stubStages(order);
  await runStage2Mode({
    mode: 'binding', config: {}, loadStage,
    report: r => reports.push(r), record: async r => recs.push(r),
  });
  assert.deepEqual(order, ['binding', 'cleanup']);
  assert.deepEqual(reports.map(r => [r.type, r.stage, r.state]), [
    ['stage', 'binding', 'start'], ['stage', 'binding', 'done'],
    ['stage', 'cleanup', 'start'], ['stage', 'cleanup', 'done'],
  ]);
  for (const r of reports.filter(r => r.state === 'done')) assert.equal(typeof r.ms, 'number');
  assert.deepEqual(recs.map(r => [r.kind, r.stage]), [['stage_done', 'binding'], ['stage_done', 'cleanup']]);
  assert.equal(typeof recs[0].ms, 'number');
});

test('binding mode reads BINDING_STAGES from the environment when config does not set it', async () => {
  const prev = process.env.BINDING_STAGES;
  try {
    process.env.BINDING_STAGES = 'cleanup-only';
    const order = [];
    const { loadStage, loaded } = stubStages(order);
    await runStage2Mode({ mode: 'binding', config: {}, loadStage });
    assert.deepEqual(order, ['whole-list']);
    assert.deepEqual(loaded, ['binding']);
  } finally {
    if (prev === undefined) delete process.env.BINDING_STAGES; else process.env.BINDING_STAGES = prev;
  }
});

test("binding mode, 'cleanup-only': runBinding runs once, no fastBind is loaded, and it is reported as the cleanup stage", async () => {
  const order = [], reports = [];
  const { loadStage, loaded } = stubStages(order);
  await runStage2Mode({ mode: 'binding', config: { bindingStages: 'cleanup-only' }, loadStage, report: r => reports.push(r), record: async () => {} });
  assert.deepEqual(order, ['whole-list']);
  assert.deepEqual(loaded, ['binding']);
  assert.deepEqual(reports.map(r => [r.stage, r.state]), [['cleanup', 'start'], ['cleanup', 'done']]);
});

test('binding mode, three: a missing export fails before any stage runs', async () => {
  const order = [];
  const { loadStage } = stubStages(order, { withCleanup: false });
  await assert.rejects(runStage2Mode({ mode: 'binding', config: { bindingStages: 'three' }, loadStage, report: () => {}, record: async () => {} }), /binding has no export runCleanup/);
  assert.deepEqual(order, []);
});

test('runPregraph, stage 1 skipped (job past extract): time_graph start and done are reported with ms', async () => {
  const job = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: {} };
  const client = { call: async name => {
    if (name === 'story_atom_next') return sc(job);
    throw new Error('unexpected ' + name);
  } };
  const reports = [], recs = [];
  await runPregraph({ client, project: 'p', stage1Only: true, config: { ...CONFIG, replicateToken: 'k' }, report: r => reports.push(r), record: async r => recs.push(r) });
  const tg = reports.filter(r => r.type === 'stage');
  assert.deepEqual(tg.map(r => [r.stage, r.state]), [['time_graph', 'start'], ['time_graph', 'done']]);
  assert.equal(typeof tg[1].ms, 'number');
  assert.deepEqual(recs.filter(r => r.kind === 'stage_done').map(r => r.stage), ['time_graph']);
});

test('runPregraph, stage 1 skipped with binding three: the six stage events arrive in order (time_graph, binding, cleanup)', async () => {
  const job = { stage: 'cleanup', job: 'cleanup_1', instructions: 'C', forms: {} };
  let nexts = 0;
  const client = { call: async name => {
    if (name === 'story_atom_next') return sc(nexts++ === 0 ? job : { done: true, stage: 'satisfied' });
    if (name === 'story_atom_submit') return sc({ accepted: true });
    throw new Error('unexpected ' + name);
  } };
  const order = [], reports = [], recs = [];
  const { loadStage } = stubStages(order);
  const config = { ...CONFIG, replicateToken: 'k', callModel: async () => ({ text: '{}' }), loadStage, bindingStages: 'three' };
  const r = await runPregraph({ client, project: 'p', stage2Mode: 'binding', config, report: e => reports.push(e), record: async e => recs.push(e) });
  assert.equal(r.done, true);
  assert.deepEqual(order, ['binding', 'cleanup']);
  const stages = reports.filter(e => e.type === 'stage');
  assert.deepEqual(stages.map(e => [e.stage, e.state]), [
    ['time_graph', 'start'], ['time_graph', 'done'],
    ['binding', 'start'], ['binding', 'done'],
    ['cleanup', 'start'], ['cleanup', 'done'],
  ]);
  assert.equal(stages.length, 6);
  for (const e of stages.filter(e => e.state === 'done')) assert.equal(typeof e.ms, 'number');
  assert.deepEqual(recs.filter(e => e.kind === 'stage_done').map(e => e.stage), ['time_graph', 'binding', 'cleanup']);
});
