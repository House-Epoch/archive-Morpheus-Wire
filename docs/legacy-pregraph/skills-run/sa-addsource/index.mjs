// sa-addsource execution: add a source at a confirmed place in the story and build the graph for its new time points only,
// behind story_atom_addsource_build. Story Atom inserts the text (story_atom_add_source, service/sa/sources.mjs), then the
// pregraph engine runs scoped to the new time points (place reading, Time Graph, Binding), the rest of the graph as context.
import { CONFIG, PREGRAPH_STEPS, runPregraph } from '../../../pregraph/pregraph.mjs';
import { startEngineRun } from '../../../service/sa/pregraph_runs.mjs';
import { settled } from '../../../service/sa/runs.mjs';

export async function startAddSourceBuild(store, user, { project_id, context = null, ...source }, { config = CONFIG, deps } = {}) {
  return startEngineRun(store, user, project_id, { config, kind: 'addsource_build', steps: PREGRAPH_STEPS,
    work: async ({ client, report, config: runConfig }) => {
      const before = new Set((await store.list('sa_time_points', { project_id })).map(t => t.id));
      // The ingest goes through Story Atom's own tool handler, with the caller's upload dependencies.
      const { callTool } = await import('../../../service/sa/tools.mjs');
      const added = await callTool({ store, deps }, user, 'story_atom_add_source', { project_id, ...source });
      await settled(added.run);
      const scope = (await store.list('sa_time_points', { project_id })).filter(t => !before.has(t.id)).sort((a, b) => a.order - b.order).map(t => t.id);
      if (!scope.length) return { added_time_points: [], ingest_run: added.run, blocked: true, reason: 'NO_NEW_TIME_POINTS' };
      // The engine reads the scope as a Set of time point ids (binding: ctx.scope.has).
      const result = await runPregraph({ client, project: project_id, config: runConfig, report, scope: new Set(scope), ...(context ? { context } : {}) });
      return { ...result, added_time_points: scope, ingest_run: added.run };
    } });
}
