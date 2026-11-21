// Skill: pre-graph. A thin wrapper over runPregraph (studio/pregraph.mjs): Time Graph -> Graph Binding R1 -> R2 = the minimum viable graph (MVG).
import { runPregraph } from '../../pregraph.mjs';

/** What a caller (Chat Lead, operator route) is told about the skill. */
export const PRE_GRAPH = {
  name: 'pre-graph',
  description: 'Builds the minimum viable graph (MVG) of a project: Time Graph, then Graph Binding R1 and R2, through Story Atom. Spends provider budget; the person approves first.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' },
      name: { type: 'string', minLength: 1, maxLength: 160, description: 'Name of a new project (with text).' },
      text: { type: 'string', minLength: 1, description: 'Source text of a new project (with name).' },
    },
    oneOf: [{ required: ['project_id'] }, { required: ['name', 'text'] }],
    additionalProperties: false,
  },
  output: 'Resolves to { project, mvg, done, status, result }. Workflow completion is distinct from canonical graph readback; mvg is true only when saved graph nodes are confirmed.',
};

/**
 * The run status the Studio route reports for a finished result. A build the engine aborted (r.abort: auth_failed,
 * quota_exhausted, budget_exhausted, model_not_allowed) is failed before anything else, even when the result says done.
 */
export const statusOf = r => r.blocked && r.abort ? 'failed'
  : r.done ? r.graph_status === 'satisfied' ? 'done' : r.graph_status === 'empty' ? 'graph_missing' : 'graph_unverified'
  : r.needs_repair ? 'needs_repair' : r.stage1_done ? 'stage1_done' : r.blocked ? 'blocked' : 'stopped';

/**
 * Runs the pregraph for `project` in binding mode. `client.call(name, args)` calls Story Atom as the person; `report(event)` gets
 * progress; `record(entry)` gets the cost log; `signal` aborts. `run` is injectable for tests. Errors propagate (the caller marks 'failed').
 */
export async function preGraph({ client, project, source, report = () => {}, record = async () => {}, signal, config, stage1Only, scope, context = null, checkpoint, run = runPregraph }) {
  if (!client || typeof client.call !== 'function') throw Object.assign(new Error('invalid_request'), { code: 'invalid_request' });
  if (typeof project !== 'string' || !project) throw Object.assign(new Error('invalid_request'), { code: 'invalid_request' });
  let mvg = false;
  const seen = e => { if (e?.type === 'mvg') mvg = true; return report(e); };
  const result = await run({ client, project, source, report: seen, record, signal, stage1Only, ...(scope ? { scope } : {}), ...(config ? { config } : {}), ...(context ? { context } : {}), ...(checkpoint ? { checkpoint } : {}) });
  return { project, mvg: mvg && result.graph_status === 'satisfied', done: Boolean(result.done) && !result.blocked, status: statusOf(result), result };
}
