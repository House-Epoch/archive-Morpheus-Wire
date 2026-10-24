import test from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath, pathToFileURL } from 'node:url';
import path from 'node:path';
import { STAGE2_MODES, saLib, readOnly, withPass, callJob, runRound, runStage2Mode } from './stage2-modes.mjs';

const SA_ROOT = process.env.STAGE2_SA_ROOT || fileURLToPath(new URL('../../wt-sa', import.meta.url));
const CONFIG = { provider: 'test', repairModel: 'm-test', repairEffort: 'low', repairMaxTokens: 1000, stage2Rounds: 2 };

function fakeStore() {
  const calls = [];
  const rows = { sa_projects: [{ id: 'p1', name: 'one', graph_pass: { extract_through: 3 }, living_stage_completed_at: '2026-01-01' }, { id: 'p2', name: 'two', graph_pass: {}, living_stage_completed_at: '2026-01-01' }], sa_time_points: [{ id: 't1', order: 1 }] };
  const store = {
    kind: 'fake',
    async get(table, key) { calls.push(['get', table]); return rows[table]?.find(r => r.id === key.id) ?? null; },
    async list(table) { calls.push(['list', table]); return rows[table] ?? []; },
    async insert() { calls.push(['insert']); return {}; },
    async update() { calls.push(['update']); return {}; },
    async remove() { calls.push(['remove']); return {}; },
  };
  return { store, calls };
}

function ctxWith({ ask, reply }) {
  const sent = [], recs = [], reports = [];
  return {
    ctx: {
      mode: 'cloud-parallel', project: 'p1', config: CONFIG,
      client: { call: async (name, args) => { sent.push({ name, args }); return reply ?? { structuredContent: { written: 1, rejected: [], rejected_kinds: [] } }; } },
      ask, record: async r => { recs.push(r); }, report: r => { reports.push(r); },
    },
    sent, recs, reports,
  };
}

test('STAGE2_MODES lists the four modes', () => {
  assert.deepEqual(STAGE2_MODES, ['cloud', 'cloud-parallel', 'proposed4', 'binding']);
});

test('saLib loads Story Atom library exports and caches per root', async () => {
  const lib = await saLib(SA_ROOT);
  assert.equal(typeof lib.pass.issueJob, 'function');
  assert.equal(typeof lib.pass.CLEANUP_WINDOW, 'number');
  assert.equal(typeof lib.supabase.createSupabaseStore, 'function');
  assert.equal(await saLib(SA_ROOT), lib);
});

test('readOnly: insert, update and remove throw; reads and kind pass through', async () => {
  const { store, calls } = fakeStore();
  const ro = readOnly(store);
  assert.equal(ro.kind, 'fake');
  await assert.rejects(ro.insert('sa_nodes', {}), /stage2 store is read-only/);
  await assert.rejects(ro.update('sa_nodes', {}, {}), /stage2 store is read-only/);
  await assert.rejects(ro.remove('sa_nodes', {}), /stage2 store is read-only/);
  assert.equal((await ro.get('sa_projects', { id: 'p2' })).name, 'two');
  assert.equal((await ro.list('sa_time_points', {})).length, 1);
  assert.deepEqual(calls.filter(([m]) => m === 'insert' || m === 'update' || m === 'remove'), []);
});

test('withPass patches graph_pass and nulls living_stage_completed_at for the matching project only', async () => {
  const { store } = fakeStore();
  const gp = { extract_through: 9, cleanup_through: 9, l5_through: 9, rehydrate: false };
  const s = withPass(store, 'p1', gp);
  const p1 = await s.get('sa_projects', { id: 'p1' });
  assert.deepEqual(p1.graph_pass, gp);
  assert.equal(p1.living_stage_completed_at, null);
  assert.equal(p1.name, 'one');
  const p2 = await s.get('sa_projects', { id: 'p2' });
  assert.deepEqual(p2.graph_pass, {});
  assert.equal(p2.living_stage_completed_at, '2026-01-01');
  const listed = await s.list('sa_projects', {});
  assert.equal(listed.find(r => r.id === 'p1').living_stage_completed_at, null);
  assert.equal(listed.find(r => r.id === 'p2').living_stage_completed_at, '2026-01-01');
  assert.equal((await s.list('sa_time_points', {})).length, 1);
  await assert.rejects(s.insert('sa_projects', {}), /stage2 store is read-only/);
});

test('callJob writes every kind the answer carries (also one the job did not offer) with one story_atom_change call', async () => {
  const text = '{"forms":{"props":[{"name":"x"}],"bogus":[{}]}}';
  const { ctx, sent, recs } = ctxWith({ ask: async () => ({ text, input: 5, output: 7 }) });
  const r = await callJob({ pass: 'cleanup', round: 1, job: 'cleanup_t1', system: 'S', user: { a: 1 }, offered: ['props'], ctx });
  assert.equal(sent.length, 1);
  assert.equal(sent[0].name, 'story_atom_change');
  assert.deepEqual(sent[0].args, { project_id: 'p1', forms: { props: [{ name: 'x' }], bogus: [{}] } });
  assert.equal(recs.length, 1);
  assert.equal(recs[0].kind, 'model');
  assert.equal(recs[0].stage, 's2_cleanup');
  assert.deepEqual(recs[0].dropped_kinds, []);
  assert.equal(recs[0].outcome, 'answered');
  assert.equal(recs[0].attempts, 1);
  assert.equal(recs[0].entries, 2);
  assert.equal(recs[0].written, 1);
  assert.equal(recs[0].total_tokens, 12);
  assert.deepEqual(r, { written: 1, rejected: 0, input_tokens: 5, output_tokens: 7 });
});

test('callJob with an ask that always throws: 3 attempts, outcome failed, no write', async () => {
  let asks = 0;
  const { ctx, sent, recs } = ctxWith({ ask: async () => { asks++; throw new Error('boom'); } });
  const r = await callJob({ pass: 'l5_pass', round: 1, job: 'l5_pass_t1', system: 'S', user: 'u', offered: ['props'], ctx });
  assert.equal(asks, 3);
  assert.equal(sent.length, 0);
  assert.equal(recs[0].outcome, 'failed');
  assert.equal(recs[0].attempts, 3);
  assert.equal(recs[0].written, 0);
  assert.deepEqual(r, { written: 0, rejected: 0, input_tokens: 0, output_tokens: 0 });
});

test('callJob with a reply that has no JSON object: 3 attempts, outcome unparsed, the raw text is written as a labelled information note', async () => {
  let asks = 0;
  const { ctx, sent, recs } = ctxWith({ ask: async () => { asks++; return { text: 'no json here' }; } });
  await callJob({ pass: 'cleanup', round: 1, job: 'cleanup_t1', system: 'S', user: 'u', offered: ['props'], ctx });
  assert.equal(asks, 3);
  assert.equal(sent.length, 1);
  assert.equal(sent[0].name, 'story_atom_change');
  assert.deepEqual(sent[0].args.forms, { information: [{ name: 'graph note (unparsed): cleanup_t1', notes: 'no json here' }] });
  assert.equal(recs[0].outcome, 'unparsed');
  assert.equal(recs[0].entries, 1);
});

test('callJob records a refused write as outcome refused with the reply text', async () => {
  const reply = { isError: true, content: [{ type: 'text', text: 'WRONG STAGE' }], structuredContent: {} };
  const { ctx, recs } = ctxWith({ ask: async () => ({ text: '{"props":[{"name":"x"}]}' }), reply });
  await callJob({ pass: 'cleanup', round: 1, job: 'cleanup_t1', system: 'S', user: 'u', offered: ['props'], ctx });
  assert.equal(recs[0].outcome, 'refused');
  assert.equal(recs[0].refusal, 'WRONG STAGE');
});

test('callJob: a thrown story_atom_change is recorded as write_failed with written 0, and callJob still returns', async () => {
  const { ctx, recs } = ctxWith({ ask: async () => ({ text: '{"props":[{"name":"x"}]}' }) });
  ctx.client = { call: async () => { throw new Error('store timed out'); } };
  const r = await callJob({ pass: 'cleanup', round: 1, job: 'cleanup_t1', system: 'S', user: 'u', offered: ['props'], ctx });
  assert.equal(recs.length, 1);
  assert.equal(recs[0].outcome, 'write_failed');
  assert.equal(recs[0].refusal, 'store timed out');
  assert.equal(recs[0].written, 0);
  assert.deepEqual(r, { written: 0, rejected: 0, input_tokens: 0, output_tokens: 0 });
});

test('runRound: one failed write does not stop the other calls of the round', async () => {
  const { ctx, recs } = ctxWith({ ask: async () => ({ text: '{}' }) });
  const answers = { a: '{"props":[{"name":"bad"}]}', b: '{"props":[{"name":"ok"}]}' };
  ctx.ask = async ({ prompt }) => ({ text: answers[JSON.parse(prompt).job] });
  ctx.client = { call: async (name, args) => {
    if (args.forms.props[0].name === 'bad') throw new Error('row rejected by db');
    return { structuredContent: { written: 1, rejected: [] } };
  } };
  const jobs = [
    { job: 'a', system: 'S', user: { job: 'a' }, offered: ['props'] },
    { job: 'b', system: 'S', user: { job: 'b' }, offered: ['props'] },
  ];
  const t = await runRound(ctx, 'cleanup', 1, jobs);
  assert.equal(t.written, 1);
  assert.equal(recs.find(r => r.job === 'a').outcome, 'write_failed');
  assert.equal(recs.find(r => r.job === 'b').outcome, 'answered');
  assert.equal(recs.find(r => r.job === 'b').written, 1);
});

test('runRound returns null without calls when aborted', async () => {
  let asks = 0;
  const { ctx, recs, reports } = ctxWith({ ask: async () => { asks++; return { text: '{}' }; } });
  ctx.signal = { aborted: true };
  assert.equal(await runRound(ctx, 'cleanup', 1, [{ job: 'cleanup_t1', system: 'S', user: 'u', offered: [] }]), null);
  assert.equal(asks, 0);
  assert.equal(recs.length, 0);
  assert.equal(reports.length, 0);
});

test('runRound reports and records one line per round', async () => {
  const { ctx, recs, reports } = ctxWith({ ask: async () => ({ text: '{"props":[{"name":"x"}]}' }) });
  const jobs = [{ job: 'a', system: 'S', user: 'u', offered: ['props'] }, { job: 'b', system: 'S', user: 'u', offered: ['props'] }];
  const t = await runRound(ctx, 'cleanup', 1, jobs);
  assert.equal(t.calls, 2);
  assert.equal(t.written, 2);
  assert.equal(reports[0].type, 'stage2_pass');
  assert.equal(reports[0].calls, 2);
  const line = recs.find(r => r.kind === 'stage2_pass');
  assert.equal(line.written, 2);
  assert.equal(line.project, 'p1');
});

test('unknown mode throws; proposed4 runs its passes through the read-only store (empty graph: no jobs, no writes)', async () => {
  await assert.rejects(runStage2Mode({ mode: 'nope' }), /unknown stage2_mode/);
  const { store } = fakeStore();
  const empty = { ...store, list: async () => [] };
  const { ctx, sent, recs } = ctxWith({ ask: async () => ({ text: '{}' }) });
  ctx.store = empty;
  ctx.mode = 'proposed4';
  const r = await runStage2Mode(ctx);
  // characters 3 + props 2 + locations 2 + relationships 2 + speakers 2 + foundations 2 + l5 2 (stage2Rounds 2)
  assert.equal(r.rounds.length, 15);
  // The slice passes build no jobs on an empty graph; the whole-story passes (foundations, l5) always build one job per round.
  assert.deepEqual(r.rounds.filter(x => x.jobs > 0).map(x => x.pass + ':' + x.round), ['foundations:1', 'l5:1', 'foundations:2', 'l5:2']);
  // Empty answers ({}) write nothing: no story_atom_change call; only the model and round records.
  assert.equal(sent.length, 0);
  assert.equal(recs.filter(r => r.kind === 'model').length, 4);
  assert.ok(recs.every(r => r.kind === 'model' || r.kind === 'stage2_pass'));
});

test('cloud-parallel on the in-memory store: 2 windows of 35 time points, 2 rounds of each pass', async () => {
  const { createMemoryStore } = await import(pathToFileURL(path.join(path.resolve(SA_ROOT), 'service/sa/store/memory.mjs')).href);
  const store = createMemoryStore();
  await store.insert('sa_projects', { id: 'p1', owner_id: 'u1', name: 'bonus', graph_pass: { extract_through: 35, cleanup_through: 0, l5_through: 0, rehydrate: false }, living_stage_completed_at: null });
  for (let n = 1; n <= 35; n++) {
    await store.insert('sa_time_points', { project_id: 'p1', id: 'tp_' + String(n).padStart(4, '0'), order: n, text: `Line ${n} of the source.` });
  }
  const { ctx, sent, recs } = ctxWith({ ask: async () => ({ text: '{}' }) });
  ctx.store = store;
  await runStage2Mode({ ...ctx, mode: 'cloud-parallel' });
  const asked = recs.filter(r => r.kind === 'model').map(r => r.stage + ':' + r.round);
  const count = k => asked.filter(x => x === k).length;
  assert.equal(count('s2_cleanup:1'), 2);
  assert.equal(count('s2_cleanup:2'), 2);
  assert.equal(count('s2_l5_pass:1'), 2);
  assert.equal(count('s2_l5_pass:2'), 2);
  assert.equal(count('s2_living_stage:1'), 1);
  assert.equal(count('s2_living_stage:2'), 1);
  assert.equal(recs.filter(r => r.kind === 'stage2_pass').length, 6);
  assert.deepEqual(recs.filter(r => r.kind === 'model').map(r => r.job).filter(j => j.startsWith('cleanup_')).sort(), ['cleanup_tp_0001', 'cleanup_tp_0001', 'cleanup_tp_0031', 'cleanup_tp_0031']);
  assert.equal(sent.length, 0);
});
