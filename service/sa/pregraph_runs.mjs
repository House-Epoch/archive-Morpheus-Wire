// Story Atom owns the graph build. The engine calls this service's own tools
// through a user-scoped adapter; no Homepage code or external MCP client is used.
// startPregraphRun is Nik's (PR #41); startEngineRun is its runner, shared by the sa-* skills
// (skills/sa-timegraph, skills/sa-graphbinding, skills/sa-addsource).
import { CONFIG, PREGRAPH_STEPS, providerReady, runPregraph } from '../../pregraph/pregraph.mjs';
import { ownedProject } from './projects.mjs';
import { startBackgroundRun, listRuns } from './runs.mjs';
import { graphReadback } from './graph_readback.mjs';
import { createProviderTaskLedger } from './provider_task_ledger.mjs';

const unwrap = result => result?.structuredContent ?? {};
// Every graph-engine run kind: one of them at a time per project.
export const ENGINE_KINDS = ['pregraph_build', 'timegraph_build', 'graphbinding_build', 'addsource_build'];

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
export async function startEngineRun(store, user, project_id, { config = CONFIG, kind, steps, work, retryTaskKey = null }) {
  await ownedProject(store, user, project_id);
  const provider = providerReady(config);
  if (!provider.ok && !config.callModel) throw new Error('PREGRAPH_PROVIDER_NOT_CONFIGURED');
  // One graph writer per project: a second start returns the engine run already going (two would wait on each other
  // through story_atom_next and spend the model twice).
  const running = (await listRuns(store, project_id)).find(r => ENGINE_KINDS.includes(r.kind) && r.status === 'running');
  if (running) return { run: running.run, kind: running.kind, status: 'running', done: false, already_running: true };

  const started = await startBackgroundRun(store, {
    project_id,
    kind,
    work: async ({ progress, run }) => {
      const providerTaskLedger = createProviderTaskLedger({ store, project_id, retryTaskKey });
      const runConfig = { ...config, providerTaskLedger };
      const client = engineClient(store, user, project_id, run);
      let step = 0, stage = 'stage1';
      const report = event => {
        if (!event || typeof event !== 'object') return;
        if (event.type === 'stage2_mode' || (event.type === 'binding_loop' && event.loop === 'R0') || (event.type === 'binding_write' && event.round === 1)) {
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
      const result = await work({ client, report, run, config: runConfig, providerTaskLedger });
      const provider_task_failures = await providerTaskLedger.failures();
      const withTaskFailures = { ...result,
        ...(provider_task_failures.length ? { provider_task_failures: provider_task_failures.map(({ task_key, generation, attempts, total_attempts, state, error }) => ({ task_key, generation, attempts, total_attempts, state, error })) } : {}) };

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
      return { ...withTaskFailures, steps, completion_scope: 'graph_workflow', workflow_graph_status, graph_status, graph_readback: readback };
    },
  });
  return { ...started, kind, steps };
}

export async function startPregraphRun(store, user, project_id, { config = CONFIG, retryTaskKey = null } = {}) {
  return startEngineRun(store, user, project_id, { config, kind: 'pregraph_build', steps: PREGRAPH_STEPS,
    retryTaskKey,
    work: async ({ client, report, config: runConfig }) => {
      // Stage 2 is sa-graphbinding's execution (runPregraph -> runBinding); its per-step stats read the same way.
      const { bindingStepStats } = await import('../../skills/sa-graphbinding/run/index.mjs');
      const { binding_round1, ...result } = await runPregraph({ client, project: project_id, config: runConfig, report });
      return { ...result, step_sequence: [...PREGRAPH_STEPS],
        step_stats: { time_graph: { time_points: result.time_points ?? null, stage1: result.stage1 ?? null }, ...bindingStepStats(binding_round1) } };
    } });
}
