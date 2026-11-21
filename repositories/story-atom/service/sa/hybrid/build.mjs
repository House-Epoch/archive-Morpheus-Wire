// The hybrid graph build as a durable engine run: kind 'pregraph_build' (so story_atom_run, the one-run-per-project guard,
// the provider task ledger, retry-failed and resume all work as they do for the legacy build), steps HYBRID_STEPS.
// work = stored source + time points -> hybrid waves (one runner, every call through callModel) -> writer into the store.
import { CONFIG } from './model-governor.mjs';
import { startEngineRun } from '../pregraph_runs.mjs';
import { setRunSteps, settled, listRuns, isLive } from '../runs.mjs';
// The one build's step sequence (Phase 3, Morpheus Wire Simplification Plan: this engine is the only graph build;
// the legacy rollback dispatch in hybrid/mode.mjs was retired and this constant lives with the build it names).
export const HYBRID_STEPS = Object.freeze(['roster', 'time_graph', 'grouped', 'culture_bind', 'enrich', 'l5', 'l6', 'staging', 'compile', 'write']);
import { loadHybridInput } from './input.mjs';
import { HYBRID_PROMPT_VERSION } from './engine.mjs';
import { markHybridBuilt } from './enrich.mjs';

// The sibling modules load on first use; tests pass stand-ins.
const defaults = {
  makeServiceRunner: async args => (await import('./runner.mjs')).makeServiceRunner(args),
  runHybrid: async args => (await import('./engine.mjs')).runHybrid(args),
  writeHybridGraph: async (...args) => (await import('./writer.mjs')).writeHybridGraph(...args),
};

// What a run shows as its stage is a documented step name, never an engine wave name (w0, w3_entity, w4b_l6...). Display only:
// the waves themselves are unchanged.
const WAVE_STEP = Object.freeze({ w0: 'roster', w1: 'time_graph', w2: 'culture_bind', w3: 'enrich', w4: 'l5', w4b: 'l6', w5: 'staging', compile: 'compile' });
export const stepOfWave = name => {
  const s = String(name ?? '');
  if (HYBRID_STEPS.includes(s)) return s;
  return WAVE_STEP[s] ?? WAVE_STEP[s.split('_')[0]] ?? 'compile';
};

const sum = (waves, key) => Object.values(waves ?? {}).reduce((a, w) => a + (Number(w?.[key]) || 0), 0);

export async function startHybridRun(store, user, project_id, { config = CONFIG, retryTaskKey = null, retryAll = false, kind = 'pregraph_build', before = null, deps = {}, recoveryOnly = false, recoveryOf = null } = {}) {
  const d = { ...defaults, ...deps };
  return startEngineRun(store, user, project_id, { config, kind, steps: [...HYBRID_STEPS], retryTaskKey, retryAll, recoveryOnly, recoveryOf,
    work: async ({ report, run, config: runConfig }) => {
      setRunSteps(run, HYBRID_STEPS);
      const prior = before ? await before({ run }) : null;
      const wave = name => report({ type: 'hybrid_wave', wave: stepOfWave(name) });
      await waitForIngest(store, project_id, runConfig);
      const input = await loadHybridInput(store, project_id);
      wave('roster');
      const runner = await d.makeServiceRunner({ config: runConfig, project_id, run, progress: wave, outDir: runConfig.hybridOutDir ?? null });   // hybridOutDir: calls.jsonl + metrics.json land there
      let graph;
      try { graph = await d.runHybrid({ input, runner }); }
      finally { await runner.close?.(); }
      wave('write');
      const written = await d.writeHybridGraph(store, project_id, graph, { input, run });
      const metrics = runner.metrics ?? graph?.metrics ?? {};
      const failed_calls = metrics.failed_calls ?? [];
      // calls that never got an answer: the run is blocked, and the next start gives each of them a new try
      if (!failed_calls.length) { await finishPass(store, project_id); await markHybridBuilt(store, project_id); }
      return { ...(prior ?? {}), hybrid: true, build: 'hybrid', prompt_version: HYBRID_PROMPT_VERSION, time_points: input.points.length, step_sequence: [...HYBRID_STEPS], written,
        wave_metrics: metrics.waves ?? {}, calls: sum(metrics.waves, 'calls'), failed: failed_calls.length, failed_calls,
        ...(metrics.rate ? { rate: { waits_429: metrics.rate.waits_429, waits_5xx: metrics.rate.waits_5xx, waited_ms: metrics.rate.waited_ms, concurrency: metrics.rate.configured, lowest_concurrency: metrics.rate.lowest } } : {}),
        cost_usd: Number(sum(metrics.waves, 'cost_usd').toFixed(4)), wall_ms: sum(metrics.waves, 'wall_ms'),
        ...(failed_calls.length ? { blocked: true, stage: 'hybrid_failed_calls' } : {}) };
    } });
}

/** A build started right after story_atom_start waits for the ingest still cutting the source; an ingest that failed stops it with the reason.
 * Only a running ingest is waited on, and only up to waitMaxMs (the legacy engine's contract, kept for the one build):
 * a live ingest that never finishes stops the build with PREGRAPH_WAIT_TIMEOUT instead of waiting forever. */
async function waitForIngest(store, project_id, config = {}) {
  const deadline = Date.now() + (config.waitMaxMs ?? 600000);
  for (;;) {
    const ingests = (await listRuns(store, project_id)).filter(r => r.kind === 'ingest_source');
    const running = ingests.find(r => r.status === 'running' && isLive(r.run));
    if (!running) {
      if (ingests[0]?.status === 'failed' && !(await store.list('sa_time_points', { project_id })).length) throw new Error('PREGRAPH_INGEST_FAILED');
      return;
    }
    if (Date.now() >= deadline) throw new Error('PREGRAPH_WAIT_TIMEOUT');
    await new Promise(r => setTimeout(r, config.waitPollMs ?? 500));
  }
}

/** The hybrid writes the whole graph in one pass, so the legacy cursor (story_atom_next) is complete: every window passed, living stage done. */
async function finishPass(store, project_id) {
  const tps = await store.list('sa_time_points', { project_id });
  const last = tps.reduce((m, t) => Math.max(m, t.order ?? 0), 0);
  const prior = (await store.get('sa_projects', { id: project_id }))?.graph_pass ?? {};   // merged, so graph_pass.hybrid survives
  await store.update('sa_projects', { id: project_id }, { graph_pass: { ...prior, extract_through: last, cleanup_through: last, l5_through: last, rehydrate: false, extract_done: [] },
    living_stage_completed_at: new Date().toISOString() });
}

/**
 * story_atom_addsource_build in hybrid mode: the new source is added at its confirmed place (Story Atom's own add_source), then
 * the whole story is built by the hybrid, because the hybrid reads the story as one piece. Calls whose input did not change
 * are read back from the provider task ledger and not paid again.
 */
export function startHybridAddSource(store, user, { project_id, context = null, ...source }, { config = CONFIG, deps, hybridDeps = {} } = {}) {
  return startHybridRun(store, user, project_id, { config, kind: 'addsource_build', deps: hybridDeps,
    before: async () => {
      const before = new Set((await store.list('sa_time_points', { project_id })).map(t => t.id));
      const { callTool } = await import('../tools.mjs');
      const added = await callTool({ store, deps }, user, 'story_atom_add_source', { project_id, ...source });
      await settled(added.run);
      const added_time_points = (await store.list('sa_time_points', { project_id })).filter(t => !before.has(t.id)).sort((a, b) => a.order - b.order).map(t => t.id);
      if (!added_time_points.length) throw new Error('NO_NEW_TIME_POINTS');
      return { added_time_points, ingest_run: added.run };
    } });
}
