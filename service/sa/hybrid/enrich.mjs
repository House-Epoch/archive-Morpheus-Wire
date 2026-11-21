// Hybrid enrichment rerun (W5). story_atom_enrich_start reruns ONLY the hybrid back waves
// (w3 entity/prop/building, w4 l5_story/l5_frame/l5_interior, w4b l6_pre_storyboard, w5 staging + halo, compile) and rewrites the
// graph through writeHybridGraph, as a durable background run of kind 'enrichment' (story_atom_run polls it like the legacy one).
//
// The front waves (w0..w2) are not paid again: they are re-run with the build's own generation, so every answer comes back from
// the provider task ledger receipt (0 new calls) and only rebuilds the in-memory front state. The back waves then run at
//   generation + 1  when force is true  (new cache keys -> new calls), or
//   generation      when not forced     (same keys -> receipts).
// Nothing here checks or repairs a model answer; code only picks inputs, orders waves and persists the generation.
//
// The generation lives on sa_projects.graph_pass.hybrid = { front_generation, generation } (an existing jsonb column that pass.mjs
// preserves key by key). markHybridBuilt() is what the hybrid build calls once it has written its graph.
import { CONFIG, providerReady } from './model-governor.mjs';
import { startBackgroundRun, isLive } from '../runs.mjs';
import { createProviderTaskLedger } from '../provider_task_ledger.mjs';
import { readGraph } from '../reads.mjs';
import { ENGINE_KINDS } from '../pregraph_runs.mjs';
// ENRICH_KIND + countsOf lived in the legacy enrichment module (skills/sa-enrich/run/enrich.mjs) until Phase 3 of the
// Morpheus Wire Simplification Plan retired that engine; they are defined here now, with the hybrid enrichment that uses them.
export const ENRICH_KIND = 'enrichment';
const ENRICH_KINDS = Object.freeze(['characters', 'locations', 'wardrobe', 'state', 'action']);
export const countsOf = graph => {
  const counts = Object.fromEntries(ENRICH_KINDS.map(k => [k, 0]));
  for (const n of graph.nodes) if (!n.retired && n.kind in counts) counts[n.kind]++;
  return counts;
};

export const FRONT_WAVES = Object.freeze(['w0', 'w1', 'w2']);
export const BACK_WAVES = Object.freeze(['w3', 'w4', 'w4b', 'w5', 'compile']);
export const HYBRID_ENRICH_JOBS = BACK_WAVES.length + 1;   // the back waves + the write

const fail = code => { throw new Error(code); };

/** The hybrid generations stored on the project, or null when no hybrid build has run. */
export async function readHybridState(store, project_id) {
  const project = await store.get('sa_projects', { id: project_id });
  if (!project) fail('NO_SUCH_PROJECT');
  const h = project.graph_pass?.hybrid;
  if (h && Number.isInteger(h.generation)) return { front_generation: Number.isInteger(h.front_generation) ? h.front_generation : 0, generation: h.generation };
  // A hybrid pregraph run that finished before this marker existed still counts as a hybrid build (generation 0).
  const runs = await store.list('sa_runs', { project_id, kind: 'pregraph_build' }, { order: 'created_at.desc' });
  if (runs.find(r => r.status === 'done' && (r.result?.build === 'hybrid' || r.result?.hybrid))) return { front_generation: 0, generation: 0 };
  return null;
}

/** Record the generations on the project. Keeps every other graph_pass key. */
export async function writeHybridState(store, project_id, state) {
  const project = await store.get('sa_projects', { id: project_id });
  if (!project) fail('NO_SUCH_PROJECT');
  await store.update('sa_projects', { id: project_id }, { graph_pass: { ...(project.graph_pass ?? {}), hybrid: { ...(project.graph_pass?.hybrid ?? {}), ...state } } });
}

/** Called by the hybrid build after its write: generation 0 for both the front and the back. */
export const markHybridBuilt = (store, project_id, { front_generation = 0, generation = front_generation } = {}) =>
  writeHybridState(store, project_id, { front_generation, generation });

// calls = calls actually sent to the model; a call read back from a ledger receipt (replayed) is not counted
const sumCalls = metrics => Object.values(metrics?.waves ?? {}).reduce((a, w) => ({ calls: a.calls + (w.calls ?? 0) - (w.replayed ?? 0), failed: a.failed + (w.failed ?? 0), cost_usd: a.cost_usd + (w.cost_usd ?? 0) }), { calls: 0, failed: 0, cost_usd: 0 });

async function defaultDeps() {
  const [{ loadHybridInput }, { makeServiceRunner }, { runHybrid }, { writeHybridGraph }] = await Promise.all([
    import('./input.mjs'), import('./runner.mjs'), import('./engine.mjs'), import('./writer.mjs'),
  ]);
  return { loadHybridInput, makeServiceRunner, runHybrid, writeHybridGraph };
}

/**
 * The hybrid enrichment work: front state from receipts, back waves at the chosen generation, rewrite. Returns the run result
 * in the legacy shape ({enrichment: {...}}).
 */
export async function enrichHybridProject({ store, project_id, config = CONFIG, force = false, progress = async () => {}, run = null, deps = {} }) {
  const d = { ...(await defaultDeps().catch(() => ({}))), ...deps };
  const state = await readHybridState(store, project_id);
  if (!state) fail('HYBRID_BUILD_REQUIRED');
  const backGeneration = force ? state.generation + 1 : state.generation;
  if (backGeneration !== state.generation) await writeHybridState(store, project_id, { generation: backGeneration });   // a crash mid-run resumes this generation from receipts

  const providerTaskLedger = createProviderTaskLedger({ store, project_id, retryFailed: true });
  const runConfig = { ...config, providerTaskLedger };
  const counts_before = countsOf(await readGraph(store, project_id));
  const input = await d.loadHybridInput(store, project_id);

  const frontRunner = d.makeServiceRunner({ config: runConfig, project_id, run, generation: state.front_generation });
  const backRunner = d.makeServiceRunner({ config: runConfig, project_id, run, generation: backGeneration,
    progress: async wave => { const at = BACK_WAVES.indexOf(wave); if (at >= 0) await progress(at + 1, wave); } });
  try {
    await progress(0, 'front');
    const front = await d.runHybrid({ input, runner: frontRunner, waves: [...FRONT_WAVES] });
    const graph = await d.runHybrid({ input, runner: backRunner, waves: [...BACK_WAVES], from: front.front });   // from = the front result's `front` state, not the whole result
    await progress(BACK_WAVES.length, 'write');
    const written = await d.writeHybridGraph(store, project_id, graph, { input, run });
    const failures = await providerTaskLedger.failures();
    const counts_after = countsOf(await readGraph(store, project_id));
    const back = sumCalls(backRunner.metrics), frontCalls = sumCalls(frontRunner.metrics);
    return { enrichment: { mode: 'hybrid', waves: [...BACK_WAVES], generation: backGeneration, front_generation: state.front_generation, forced: force === true,
      front_calls: frontCalls.calls, calls: back.calls, failed_calls: back.failed + frontCalls.failed, cost_usd: back.cost_usd,
      counts_before, counts_after, written, kinds: graph.kinds,
      ...(failures.length ? { provider_task_failures: failures.map(({ task_key, call_type, generation, attempts, state: s, error }) => ({ task_key, call_type, generation, attempts, state: s, error })) } : {}) } };
  } finally {
    await Promise.allSettled([frontRunner.close?.(), backRunner.close?.()]);
  }
}

/** story_atom_enrich_start for hybrid mode. Same return shape as startEnrichment: {run, status, done}. */
export async function startHybridEnrichment(store, { project_id, force = false }, { config = CONFIG, deps = {} } = {}) {
  const runs = await store.list('sa_runs', { project_id, kind: ENRICH_KIND }, { order: 'created_at.desc' });
  const live = runs.find(r => r.status === 'running' && isLive(r.id));
  if (live) return { run: live.id, status: 'already_running', done: false };
  // One graph writer per project: a build or other engine run in flight owns the graph.
  const engine = (await store.list('sa_runs', { project_id }, { order: 'created_at.desc' })).find(r => ENGINE_KINDS.includes(r.kind) && r.status === 'running' && isLive(r.id));
  if (engine) return { run: engine.id, kind: engine.kind, status: 'already_running', done: false };
  if (!await readHybridState(store, project_id)) fail('HYBRID_BUILD_REQUIRED');
  if (runs[0]?.status === 'done' && runs[0].result?.enrichment?.mode === 'hybrid' && !force) return { run: runs[0].id, status: 'done', done: true };
  if (!providerReady(config).ok && !config.callModel) fail('PREGRAPH_PROVIDER_NOT_CONFIGURED');
  const started = await startBackgroundRun(store, { project_id, kind: ENRICH_KIND, jobs: HYBRID_ENRICH_JOBS,
    work: async ({ progress, run }) => enrichHybridProject({ store, project_id, config, force, progress, run, deps }) });
  return { run: started.run, status: 'running', done: false };
}

// story_atom_enrich_start calls startHybridEnrichment directly: the hybrid enrichment is the only enrichment
// (the legacy dispatch through hybrid/mode.mjs was retired in Phase 3 of the Morpheus Wire Simplification Plan).
