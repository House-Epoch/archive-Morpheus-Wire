// Story Atom owns the graph build. The engine calls this service's own tools
// through a user-scoped adapter; no Homepage code or external MCP client is used.
// This file is the shared engine-run host: startEngineRun is the durable runner every graph build goes through
// (the hybrid build in service/sa/hybrid/, and the receipt-only recovery below). The legacy pregraph engine that
// also ran on it was retired in Phase 3 of the Morpheus Wire Simplification Plan (2026-11-10) and is preserved as
// documentation under docs/legacy-pregraph/. The file keeps its historical name to avoid import churn.
import { CONFIG, providerReady } from './hybrid/model-governor.mjs';
import { ownedProject } from './projects.mjs';
import { startBackgroundRun, listRuns, readRun, settled, isLive, interruptRun } from './runs.mjs';
import { graphReadback, persistenceError } from './graph_readback.mjs';
import { createProviderTaskLedger } from './provider_task_ledger.mjs';
import { createHash } from 'node:crypto';
import { addSource } from './sources.mjs';
import { segmentSourceIntoTokenSlices } from './token-slicer.mjs';
import { createMemoryStore } from './store/memory.mjs';
import { createUser, createProject } from './projects.mjs';
import { readGraph } from './reads.mjs';

const unwrap = result => result?.structuredContent ?? {};
// Every graph-engine run kind: one of them at a time per project.
export const ENGINE_KINDS = ['pregraph_build', 'pregraph_recovery', 'timegraph_build', 'graphbinding_build', 'addsource_build'];

/** The in-process client the engine calls Story Atom through: Story Atom's own tool handler, as the requesting user. */
export function engineClient(store, user, project_id, run) {
  return { call: async (name, args) => {
    // Import lazily to avoid a tools <-> runner module cycle.
    const { TOOLS, callTool } = await import('./tools.mjs');
    const tool = TOOLS.find(t => t.name === name);
    if (!tool) throw new Error('PREGRAPH_TOOL_NOT_AVAILABLE');
    const invoke = () => callTool({ store, pregraphRunId: run }, user, name, args);
    const transactionalWrite = !tool.annotations.readOnlyHint && store.transaction && store.ownerOf
      && await store.ownerOf(project_id) === user;
    const result = transactionalWrite ? await store.transaction(project_id, invoke) : await invoke();
    return { structuredContent: result };
  } };
}

/**
 * A graph-engine run for an owned project as a durable sa_runs record. work({client, report, run}) runs the engine;
 * its result gets graph_status from Story Atom's canonical story_atom_next readback. steps: the PLAN-010 step names the run covers.
 */
export async function startEngineRun(store, user, project_id, { config = CONFIG, kind, steps, work, retryTaskKey = null, retryAll = false, recoveryOnly = false, recoveryOf = null }) {
  await ownedProject(store, user, project_id);
  const provider = providerReady(config);
  if (!recoveryOnly && !provider.ok && !config.callModel) throw new Error('PREGRAPH_PROVIDER_NOT_CONFIGURED');
  // One graph writer per project: a second start returns the engine run already going (two would wait on each other
  // through story_atom_next and spend the model twice).
  // A 'running' row this process is not running is a dead build (a restart cut it off): it is marked interrupted, never handed
  // to the new start as the run going (2026-10-30: a retry polled a dead run forever).
  const engineRuns = (await listRuns(store, project_id)).filter(r => ENGINE_KINDS.includes(r.kind));
  for (const r of engineRuns) if (r.status === 'running' && !isLive(r.run) && await interruptRun(store, r)) Object.assign(r, { status: 'failed', error: 'RUN_INTERRUPTED' });
  const running = engineRuns.find(r => r.status === 'running');
  if (running) return { run: running.run, kind: running.kind, status: 'running', done: false, already_running: true };
  // Picking up an interrupted build: its provider calls cut off in flight lost their answers, so the new run may call each once
  // more (still within the ledger's two attempts); every answered call is read from its receipt, never paid again.
  const resumeOf = engineRuns[0]?.status === 'failed' && engineRuns[0].error === 'RUN_INTERRUPTED' ? engineRuns[0].run : null;
  // The last build stopped on calls that failed (blocked, or failed): this start gives each of them a new try, so one start
  // heals a long script's hundreds of failed calls (EJ 2026-11-05). Answered calls are still read from their receipts.
  const last = engineRuns[0];
  const retryOf = !recoveryOnly && !resumeOf && last && (last.status === 'failed' || last.result?.blocked || last.result?.provider_task_failures?.length) ? last.run : null;
  const retryFailed = !recoveryOnly && (retryAll || Boolean(retryOf) || Boolean(resumeOf));

  const started = await startBackgroundRun(store, {
    project_id,
    kind,
    work: async ({ progress, run }) => {
      const providerTaskLedger = createProviderTaskLedger({ store, project_id, retryTaskKey, retryFailed, recoveryOnly, reclaimInFlight: Boolean(resumeOf) });
      const runConfig = { ...config, providerTaskLedger };
      const client = engineClient(store, user, project_id, run);
      let step = 0, stage = 'stage1';
      const report = event => {
        if (!event || typeof event !== 'object') return;
        if (event.type === 'hybrid_wave') {   // the hybrid build: one progress tick per finished wave, the wave name as the stage
          stage = String(event.wave);
          progress(++step, stage).catch(() => {});
        } else if (event.type === 'stage2_mode' || (event.type === 'binding_loop' && event.loop === 'R0') || (event.type === 'binding_write' && event.round === 1)) {
          stage = 'binding_1';
          progress(++step, stage).catch(() => {});
        } else if ((event.type === 'binding_loop' && event.loop === 'R1') || (event.type === 'binding_write' && event.round === 2) || (event.type === 'progress' && String(event.stage || '').startsWith('binding_2_'))) {
          stage = 'binding_2';
          progress(++step, stage).catch(() => {});
        } else if ((event.type === 'binding_loop' && event.loop === 'R2') || event.type === 'binding_loops_done' || event.type === 'stage2_mode_done') {
          stage = 'complete';
          progress(++step, stage).catch(() => {});
        } else if (event.type === 'progress' || event.type === 'stage1_batch_saved') {
          progress(++step, stage).catch(() => {});
        }
      };
      let result;
      try {
        result = await work({ client, report, run, config: runConfig, providerTaskLedger });
      } catch (error) {
        const misses = await providerTaskLedger.failures();
        if (!recoveryOnly && error?.buildAbort) {
          // A governor abort (auth_failed, quota, budget): the provider refused and the build stopped at once, by
          // design. The run reads as blocked with the abort code, never as a finished graph (incident 2026-10-29;
          // the legacy engine shaped this same result, and the one hybrid engine keeps the contract).
          result = { done: false, blocked: true, abort: error.code, stage: `${stage}_governor_abort` };
        } else if (!recoveryOnly || !misses.length) throw error;
        else result = { done: false, blocked: true, stage: `${stage}_recovery_cache_incomplete`, error: 'TASK_RECOVERY_CACHE_MISS', provider_task_failures: misses };
      }
      const provider_task_failures = await providerTaskLedger.failures();
      const reclaimed = providerTaskLedger.reclaimed();
      const withTaskFailures = { ...result, ...(recoveryOf ? { recovery_of: recoveryOf } : {}), ...(resumeOf ? { resumed_from: resumeOf } : {}), ...(retryOf ? { retried_from: retryOf } : {}),
        ...(reclaimed ? { reclaimed_in_flight: reclaimed } : {}),
        ...(provider_task_failures.length ? { provider_task_failures: provider_task_failures.map(({ task_key, call_type, generation, attempts, total_attempts, state, error }) => ({ task_key, call_type, generation, attempts, total_attempts, state, error })) } : {}) };

      // The engine's workflow result can end at a repair cursor. Confirm the
      // canonical graph status from Story Atom before reporting graph success.
      const canonical = unwrap(await client.call('story_atom_next', { project_id }));
      const workflow_graph_status = withTaskFailures.blocked || withTaskFailures.provider_task_failures?.length ? 'blocked'
        : withTaskFailures.stopped ? 'stopped'
          : canonical.done === true || canonical.graph_done === true ? 'satisfied'
            : withTaskFailures.story_atom_stage === 'repair' ? 'repair'
              : 'unfinished';
      const readback = await graphReadback(store, user, project_id);
      const graph_status = workflow_graph_status !== 'satisfied' ? workflow_graph_status
        : readback.status === 'saved' ? 'satisfied'
          : readback.status === 'empty' ? 'empty' : 'persistence_pending';
      return { ...withTaskFailures, steps, completion_scope: 'graph_workflow', workflow_graph_status, graph_status, graph_readback: readback, ...persistenceError(readback) };
    },
  });
  return { ...started, kind, steps };
}

// The one graph build is startHybridRun (service/sa/hybrid/build.mjs), which runs on startEngineRun above.
// It is imported lazily wherever this module needs it, to keep the build <-> host module cycle one-directional.

/** Replay in an isolated memory store first, so missing receipts cannot leave partial graph writes in the owned project. */
async function preflightPregraphRecovery(store, project_id, { config, source_run_id, source_text, source_name }) {
  const shadow = createMemoryStore();
  const shadowUser = await createUser(shadow, { name: 'Recovery preflight' });
  const shadowProject = await createProject(shadow, { owner_id: shadowUser.id, name: 'Recovery preflight' });
  const [sources, timePoints, tasks] = await Promise.all([
    store.list('sa_sources', { project_id }), store.list('sa_time_points', { project_id }), store.list('sa_provider_tasks', { project_id }),
  ]);
  for (const row of sources) await shadow.insert('sa_sources', { ...row, project_id: shadowProject.id });
  for (const row of timePoints) await shadow.insert('sa_time_points', { ...row, project_id: shadowProject.id });
  for (const row of tasks) await shadow.insert('sa_provider_tasks', { ...row, project_id: shadowProject.id });
  if (source_text !== undefined) {
    const digest = createHash('sha256').update(source_text.replace(/\r\n?/g, '\n').trim()).digest('hex');
    const matching = sources.find(row => row.sha256 === digest);
    if (sources.length && (!matching || sources.length !== 1)) throw new Error('GRAPH_RECOVERY_SOURCE_CONFLICT');
    if (!sources.length) {
      const source = await addSource(shadow, { project_id: shadowProject.id, text: source_text, file_name: source_name, created_by: shadowUser.id });
      await segmentSourceIntoTokenSlices(shadow, shadowProject.id, source.id);
    } else if (!timePoints.length) await segmentSourceIntoTokenSlices(shadow, shadowProject.id, matching.id);
  }
  if (!(await shadow.list('sa_sources', { project_id: shadowProject.id })).length
    || !(await shadow.list('sa_time_points', { project_id: shadowProject.id })).length) throw new Error('GRAPH_RECOVERY_SOURCE_MISSING');

  const { startHybridRun } = await import('./hybrid/build.mjs');
  const started = await startHybridRun(shadow, shadowUser.id, shadowProject.id, { config, kind: 'pregraph_recovery', recoveryOnly: true, recoveryOf: source_run_id });
  await settled(started.run);
  const run = await readRun(shadow, started.run);
  if (run.status !== 'done' || run.graph_status !== 'satisfied' || run.graph_readback?.status !== 'saved') {
    const missingByCallType = (run.result?.provider_task_failures ?? []).reduce((counts, item) => {
      const key = item.call_type || 'unknown'; counts[key] = (counts[key] || 0) + 1; return counts;
    }, {});
    throw Object.assign(new Error('GRAPH_RECOVERY_CACHE_INCOMPLETE'), { recoveryDetails: {
      stage: run.result?.stage ?? null, missingTaskCount: run.result?.provider_task_failures?.length ?? 0, missingByCallType,
    } });
  }
  const graph = await readGraph(shadow, shadowProject.id);
  const nodeIds = new Set(graph.nodes.map(row => row.id));
  const timePointIds = new Set(graph.time_points.map(row => row.id));
  const invalidTimePoints = graph.nodes.some(node => (node.time_points ?? []).some(id => !timePointIds.has(id)));
  const invalidParents = Object.values(graph.parents).some(ids => ids.some(id => !nodeIds.has(id)));
  const invalidSemanticTargets = graph.semantic.some(item => !nodeIds.has(item.target) && !timePointIds.has(item.target));
  if (invalidTimePoints || invalidParents || invalidSemanticTargets) throw new Error('GRAPH_RECOVERY_REFERENCE_CHECK_FAILED');
  return { graph_counts: run.graph_readback.counts, provider_task_count: tasks.length };
}

/** Rebuild only from this project's durable source and succeeded provider-task receipts. */
export async function startPregraphRecoveryRun(store, user, project_id, { config = CONFIG, source_run_id, source_text, source_name = null } = {}) {
  const project = await ownedProject(store, user, project_id);
  if (typeof source_run_id !== 'string' || !/^pg_[0-9a-f-]+$/.test(source_run_id)) throw new Error('INVALID_RECOVERY_SOURCE_RUN');
  let readback = await graphReadback(store, user, project_id, { waitMs: 0 });
  let counts = readback.counts ?? {};
  if (readback.status !== 'empty' || Number(counts.edges) > 0
    || Number(await store.list('sa_workspaces', { project_id }).then(rows => rows.length)) > 0) {
    throw new Error('GRAPH_RECOVERY_STATE_NOT_EMPTY_OR_SOURCE_MISSING');
  }
  if (source_text !== undefined) {
    if (typeof source_text !== 'string' || !source_text.trim() || source_text.length > 600000) throw new Error('INVALID_RECOVERY_SOURCE');
    const digest = createHash('sha256').update(source_text.replace(/\r\n?/g, '\n').trim()).digest('hex');
    const sources = await store.list('sa_sources', { project_id });
    const source = sources.find(row => row.sha256 === digest);
    if (sources.length && (!source || sources.length !== 1)) throw new Error('GRAPH_RECOVERY_SOURCE_CONFLICT');
  }
  await preflightPregraphRecovery(store, project_id, { config, source_run_id, source_text, source_name });
  if (source_text !== undefined) {
    const sources = await store.list('sa_sources', { project_id });
    let source = sources[0];
    if (!source) source = await addSource(store, { project_id, text: source_text, file_name: source_name, created_by: user });
    await segmentSourceIntoTokenSlices(store, project_id, source.id);
    readback = await graphReadback(store, user, project_id, { waitMs: 0 });
    counts = readback.counts ?? {};
  }
  if (readback.status !== 'empty' || Number(counts.sources) < 1 || Number(counts.time_points) < 1) {
    throw new Error('GRAPH_RECOVERY_STATE_NOT_EMPTY_OR_SOURCE_MISSING');
  }
  const active = (await listRuns(store, project_id)).find(row => ENGINE_KINDS.includes(row.kind) && row.status === 'running');
  if (active) throw new Error('GRAPH_RECOVERY_ALREADY_RUNNING');
  const prior = { graph_pass: project.graph_pass ?? null, living_stage_completed_at: project.living_stage_completed_at ?? null };
  const reset = { graph_pass: { extract_through: 0, cleanup_through: 0, l5_through: 0, rehydrate: false }, living_stage_completed_at: null };
  const updateProject = patch => store.transaction
    ? store.transaction(project_id, () => store.update('sa_projects', { id: project_id }, patch))
    : store.update('sa_projects', { id: project_id }, patch);
  await updateProject(reset);
  try {
    const { startHybridRun } = await import('./hybrid/build.mjs');
    const started = await startHybridRun(store, user, project_id, { config, recoveryOnly: true, recoveryOf: source_run_id, kind: 'pregraph_recovery' });
    if (started.already_running || started.kind !== 'pregraph_recovery') throw new Error('GRAPH_RECOVERY_ALREADY_RUNNING');
    return { project_id, recovery_of: source_run_id, ...started };
  } catch (error) {
    await updateProject(prior);
    throw error;
  }
}
