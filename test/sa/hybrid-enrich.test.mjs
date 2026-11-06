// W5: hybrid enrichment rerun. No network: config.callModel is a counting fake; the hybrid engine/runner/writer are injected
// (the real ones are built by other workers) with a runner that reads answered calls from a receipt map, as the provider task
// ledger does, so the call counts show exactly which waves are paid again.
import test from 'node:test';
import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { settled, readRun } from '../../service/sa/runs.mjs';
import { startHybridEnrichment, startEnrichmentForMode, markHybridBuilt, readHybridState, BACK_WAVES, FRONT_WAVES } from '../../service/sa/hybrid/enrich.mjs';

async function project() {
  const store = createMemoryStore();
  const user = await createUser(store, { name: 'Nik' });
  const p = await createProject(store, { owner_id: user.id, name: 'Earl' });
  return { store, user: user.id, project_id: p.id };
}

// 3 jobs per wave; a call is paid once per cache key (the receipt), like the provider task ledger.
function harness() {
  const receipts = new Map();
  const paid = [];
  const seen = { runners: [], runs: [], writes: [] };
  const callModel = async ({ cacheKey }) => { paid.push(cacheKey); return { text: '{}' }; };
  const config = { callModel };
  const makeServiceRunner = ({ config: c, project_id, generation, progress }) => {
    seen.runners.push({ generation });
    const metrics = { waves: {} };
    const ask = async ({ wave }) => {
      const key = `hy-${project_id}-g${generation}-${wave}`;
      metrics.waves[wave] ??= { calls: 0, failed: 0, cost_usd: 0 };
      if (!receipts.has(key)) { await c.callModel({ cacheKey: key }); receipts.set(key, true); metrics.waves[wave].calls++; }
      return {};
    };
    return { ask, metrics, close: async () => {}, progress };
  };
  const runHybrid = async ({ runner, waves, from }) => {
    seen.runs.push({ waves, from: from ?? null, generation: seen.runners[seen.runners.length - 1].generation });
    for (const w of waves) { for (let j = 0; j < 3; j++) await runner.ask({ wave: w + '-' + j }); await runner.progress?.(w); }
    return { front: 'front-state', time_points: 3, people: [], places: [], nodes: [], kinds: { time: 1 }, tg: [], wardrobe_states: [], metrics: runner.metrics };
  };
  const deps = {
    buildMode: () => 'hybrid',
    loadHybridInput: async () => ({ source_id: 's', text: 't', points: [], marked: '' }),
    makeServiceRunner, runHybrid,
    writeHybridGraph: async (_s, _p, graph, o) => { seen.writes.push(graph.marker); return { nodes: 1, edges: 0, versions: 1, by_kind: {} }; },
  };
  return { config, deps, paid, seen, receipts };
}

// simulate the original hybrid build (generation 0): pay front + back once
async function built(h, project_id) {
  for (const w of [...FRONT_WAVES, ...BACK_WAVES]) for (let j = 0; j < 3; j++) h.receipts.set(`hy-${project_id}-g0-${w}-${j}`, true);
}
const frontCount = paid => paid.filter(k => /-g\d+-w[012]-/.test(k)).length;

async function runEnrich(p, h, force) {
  const started = await startHybridEnrichment(p.store, { project_id: p.project_id, force }, { config: h.config, deps: h.deps });
  await settled(started.run);
  return { started, view: await readRun(p.store, started.run) };
}

test('hybrid enrich requires a hybrid build first', async () => {
  const p = await project(); const h = harness();
  await assert.rejects(startHybridEnrichment(p.store, { project_id: p.project_id }, { config: h.config, deps: h.deps }), /HYBRID_BUILD_REQUIRED/);
});

test('force: 0 front calls, back calls at generation+1, generation persisted, kind enrichment', async () => {
  const p = await project(); const h = harness();
  await markHybridBuilt(p.store, p.project_id); await built(h, p.project_id);
  const { started, view } = await runEnrich(p, h, true);
  assert.equal(started.status, 'running');
  assert.equal(view.kind, 'enrichment');
  assert.equal(view.status, 'done', view.error);
  assert.equal(frontCount(h.paid), 0);
  assert.equal(h.paid.length, BACK_WAVES.length * 3);                       // N back calls, all new
  assert.ok(h.paid.every(k => k.includes('-g1-')));
  assert.deepEqual(h.seen.runs.map(r => r.waves), [FRONT_WAVES, BACK_WAVES]);
  assert.equal(h.seen.runs[1].from, 'front-state');                        // back waves start from the rebuilt front state
  assert.deepEqual(h.seen.runners.map(r => r.generation), [0, 1]);          // front at the build generation, back at +1
  assert.equal(h.seen.writes.length, 1);
  assert.equal(view.result.enrichment.calls, BACK_WAVES.length * 3);
  assert.equal(view.result.enrichment.front_calls, 0);
  assert.deepEqual(await readHybridState(p.store, p.project_id), { front_generation: 0, generation: 1 });
});

test('not forced: 0 calls (receipts), same generation, still rewrites', async () => {
  const p = await project(); const h = harness();
  await markHybridBuilt(p.store, p.project_id); await built(h, p.project_id);
  const { view } = await runEnrich(p, h, false);
  assert.equal(view.status, 'done', view.error);
  assert.equal(h.paid.length, 0);
  assert.deepEqual(h.seen.runners.map(r => r.generation), [0, 0]);
  assert.equal(h.seen.writes.length, 1);
  assert.deepEqual(await readHybridState(p.store, p.project_id), { front_generation: 0, generation: 0 });
  // a finished hybrid enrichment is not redone without force
  const again = await startHybridEnrichment(p.store, { project_id: p.project_id }, { config: h.config, deps: h.deps });
  assert.equal(again.status, 'done'); assert.equal(again.done, true);
});

test('second force uses generation 2, front still receipts', async () => {
  const p = await project(); const h = harness();
  await markHybridBuilt(p.store, p.project_id); await built(h, p.project_id);
  await runEnrich(p, h, true);
  h.paid.length = 0;
  const { view } = await runEnrich(p, h, true);
  assert.equal(view.status, 'done', view.error);
  assert.equal(frontCount(h.paid), 0);
  assert.ok(h.paid.length === BACK_WAVES.length * 3 && h.paid.every(k => k.includes('-g2-')));
});

test('legacy mode calls startEnrichment unchanged; hybrid mode does not', async () => {
  const p = await project(); const h = harness();
  const calls = [];
  const startEnrichment = async (...a) => { calls.push(a); return { run: 'legacy-run', status: 'running', done: false }; };
  const legacy = await startEnrichmentForMode(p.store, { project_id: p.project_id, force: true }, { config: { ...h.config, build: 'legacy' }, env: {}, deps: { ...h.deps, buildMode: undefined, startEnrichment } }).catch(e => e);
  if (legacy instanceof Error && !existsSync(new URL('../../service/sa/hybrid/mode.mjs', import.meta.url))) return;   // W1's mode.mjs not written yet
  assert.equal(legacy.run, 'legacy-run'); assert.equal(calls.length, 1); assert.equal(calls[0][1].force, true);
  const viaEnv = await startEnrichmentForMode(p.store, { project_id: p.project_id }, { config: h.config, env: { STORY_ATOM_BUILD: 'legacy' }, deps: { ...h.deps, buildMode: undefined, startEnrichment } });
  assert.equal(viaEnv.run, 'legacy-run'); assert.equal(calls.length, 2);
  await assert.rejects(startEnrichmentForMode(p.store, { project_id: p.project_id }, { config: h.config, deps: { ...h.deps, startEnrichment } }), /HYBRID_BUILD_REQUIRED/);
  assert.equal(calls.length, 2);
});

test('injected buildMode drives dispatch', async () => {
  const p = await project(); const h = harness();
  const calls = [];
  const startEnrichment = async () => { calls.push(1); return { run: 'legacy-run', status: 'running', done: false }; };
  const r = await startEnrichmentForMode(p.store, { project_id: p.project_id }, { config: h.config, deps: { ...h.deps, buildMode: () => 'legacy', startEnrichment } });
  assert.equal(r.run, 'legacy-run');
  await assert.rejects(startEnrichmentForMode(p.store, { project_id: p.project_id }, { config: h.config, deps: { ...h.deps, buildMode: () => 'hybrid', startEnrichment } }), /HYBRID_BUILD_REQUIRED/);
});
