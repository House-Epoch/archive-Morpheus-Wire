// Story Atom owns the graph build. The engine calls this service's own tools
// through a user-scoped adapter; no Homepage code or external MCP client is used.
import { CONFIG, providerReady, runPregraph } from '../../pregraph/pregraph.mjs';
import { ownedProject } from './projects.mjs';
import { startBackgroundRun, listRuns } from './runs.mjs';

const unwrap = result => result?.structuredContent ?? {};

export async function startPregraphRun(store, user, project_id, { config = CONFIG } = {}) {
  await ownedProject(store, user, project_id);
  const provider = providerReady(config);
  if (!provider.ok && !config.callModel) throw new Error('PREGRAPH_PROVIDER_NOT_CONFIGURED');
  // One graph writer per project: a second start returns the build already running (two would wait on each other
  // through story_atom_next and spend the model twice).
  const running = (await listRuns(store, project_id)).find(r => r.kind === 'pregraph_build' && r.status === 'running');
  if (running) return { run: running.run, status: 'running', done: false, already_running: true };

  return startBackgroundRun(store, {
    project_id,
    kind: 'pregraph_build',
    work: async ({ progress, run }) => {
      // Import lazily to avoid a tools <-> runner module cycle.
      const { TOOLS, callTool } = await import('./tools.mjs');
      const toolByName = new Map(TOOLS.map(tool => [tool.name, tool]));
      let step = 0;
      const client = { call: async (name, args) => {
        const tool = toolByName.get(name);
        if (!tool) throw new Error('PREGRAPH_TOOL_NOT_AVAILABLE');
        const invoke = () => callTool({ store, pregraphRunId: run }, user, name, args);
        const transactionalWrite = !tool.annotations.readOnlyHint && store.transaction && store.ownerOf
          && await store.ownerOf(project_id) === user;
        const result = transactionalWrite ? await store.transaction(project_id, invoke) : await invoke();
        return { structuredContent: result };
      } };
      const result = await runPregraph({
        client,
        project: project_id,
        config,
        report: event => {
          if (event.type === 'progress' || event.type === 'stage1_batch_saved' || event.type === 'stage2_mode_done') {
            progress(++step).catch(() => {});
          }
        },
      });

      // The engine's workflow result can end at a repair cursor. Confirm the
      // canonical graph status from Story Atom before reporting graph success.
      const canonical = unwrap(await client.call('story_atom_next', { project_id }));
      const graph_status = result.blocked ? 'blocked'
        : result.stopped ? 'stopped'
          : canonical.done === true || canonical.graph_done === true ? 'satisfied'
            : result.story_atom_stage === 'repair' ? 'repair'
              : 'unfinished';
      return { ...result, completion_scope: 'graph_workflow', graph_status };
    },
  });
}
