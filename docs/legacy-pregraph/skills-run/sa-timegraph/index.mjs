// sa-timegraph execution: the Time Graph alone (Stage 1 of the pregraph engine), behind story_atom_timegraph_start.
// The engine code is shared in pregraph/ (pregraph.mjs, windows.mjs, time-graph-owners.mjs, prompt skill/prompts/time_graph.md).
import { CONFIG, runPregraph } from '../../../pregraph/pregraph.mjs';
import { startEngineRun } from '../../../service/sa/pregraph_runs.mjs';

export async function startTimeGraphRun(store, user, project_id, { config = CONFIG } = {}) {
  return startEngineRun(store, user, project_id, { config, kind: 'timegraph_build', steps: ['time_graph'],
    work: ({ client, report, config: runConfig }) => runPregraph({ client, project: project_id, config: runConfig, report, stage1Only: true }) });
}
