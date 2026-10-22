// Continuation is task state, not whether the last write was accepted.
// Keep this bounded contract first in model-visible JSON on native MCP and SDK.
import { isId } from './ids.mjs';
const rejectsOf = result => [
  ...(Array.isArray(result.rejected) ? result.rejected : []),
  ...(Array.isArray(result.rejected_kinds) ? result.rejected_kinds : []),
];
const MAX_CONFLICT_READS = 12;
const conflictReads = (rejected, project_id) => {
  if (typeof project_id !== 'string' || !project_id) return {};
  const nodes = [...new Set(rejected
    .filter(r => Array.isArray(r.problems) && r.problems.some(p => p?.kind === 'write_conflict' || p?.code === 'semantic_source_update_requires_reread'))
    .map(r => r.node)
    .filter(isId))];
  if (!nodes.length) return {};
  return {
    read_before_write: nodes.slice(0, MAX_CONFLICT_READS).map(node => ({
      tool: 'story_atom_node', arguments: { project_id, node },
    })),
    ...(nodes.length > MAX_CONFLICT_READS ? { read_before_write_more: nodes.length - MAX_CONFLICT_READS } : {}),
  };
};
function repairContinuation(rejected, project_id) {
  const scope = project_id ? { project_id } : {};
  const next_action = {
    kind: 'repair_forms', tool: 'story_atom_change', arguments: scope,
    requires: ['corrected_forms'], only_rejected_entries: rejected.length > 0,
    ...conflictReads(rejected, project_id),
    after: { tool: 'story_atom_next', arguments: scope },
  };
  let instruction = rejected.length
    ? 'NOT SATISFIED — repair only the rejected entries from this submission with story_atom_change; preserve accepted writes. Then call story_atom_next on the same project. Rejections are not completion, even when the remaining graph currently validates.'
    : 'NOT SATISFIED — continue the Story Atom skill loop. Repair the listed validation problems with story_atom_change, then call story_atom_next. An accepted write is not completion.';
  if (next_action.read_before_write?.length) {
    instruction += ' Before any corrected write, perform read_before_write and inspect each returned node\'s current version and facts. Use the current returned version only after reconciling your intended change; never increment a stale version, overwrite blindly or replay a rejected batch unchanged.';
    if (next_action.read_before_write_more) instruction += ' The read list is bounded: ' + next_action.read_before_write_more + ' additional unique conflict nodes remain in the returned rejections. Read each before writing it.';
  }
  return { next_action, instruction };
}
// A rejected living-stage change needs repair guidance, but its receipt does not
// validate the whole graph. Preserve success shape and make no graph-status claim.
export function withRejectedChange(result) {
  const rejected = rejectsOf(result);
  if (!rejected.length) return result;
  const { next_action, instruction } = repairContinuation(rejected, result.project_id);
  return { ...result, continuation: instruction, next_action };
}
export function withContinuation(result) {
  const current = result.next && typeof result.next === 'object' ? result.next : result;
  const project_id = current.project_id || result.project_id;
  const run = current.run || result.run;
  const job = typeof current.job === 'string' ? current.job : null;
  const scope = project_id ? { project_id } : {};
  const rejected = rejectsOf(result);
  const graphDone = current.done === true;
  const resume = { ...scope, ...(run ? { run } : {}), stage: current.stage || (current.status === 'running' ? 'ingest' : null), job };
  const action = (kind, tool = null, args = {}, extra = {}) => ({ kind, tool, arguments: args, ...extra });
  let next_action, instruction, blocked = false;
  if (current.status === 'paused' || current.stage === 'paused') {
    blocked = true;
    next_action = action('paused', null, {}, { reason: 'explicit_pause' });
    instruction = 'PAUSED — honor the explicit pause. Keep the saved resume point and wait for a request to resume.';
  } else if (current.stage === 'ingest_failed') {
    blocked = true;
    const retrySource = current.recovery?.retry_source === true;
    next_action = retrySource
      ? action('recover_source', 'story_atom_add_source', scope, {
        retry_source: true, requires: ['complete_original_source'], blocked_on: 'complete_original_source',
      })
      : action('recover_source', 'story_atom_run', run ? { run } : {}, {
        retry_source: false, requires: ['storage_or_processing_repair'], blocked_on: 'storage_or_processing_repair',
      });
    instruction = 'NOT SATISFIED — source ingestion failed. ' +
      (current.recovery?.instructions || 'Inspect the saved run and source state before retrying. Do not re-ingest or create a replacement project.');
    if (retrySource) instruction += ' The next action requires the complete original or losslessly converted source before submission. Do not retry with missing input or re-ingest a successfully stored source.';
  } else if (current.stage === 'waiting_for_source') {
    blocked = true;
    next_action = action('provide_source', 'story_atom_add_source', scope, { requires: ['user_approved_source'] });
    instruction = 'NOT SATISFIED — source required. Add the user-approved source through Story Atom tools, then call story_atom_next. If no source is available, report the missing source; do not poll an empty project forever.';
  } else if (current.status === 'running') {
    const wait = Number.isFinite(current.poll_after_ms) ? Math.max(0, current.poll_after_ms) : 1500;
    next_action = action('poll', 'story_atom_next', scope, { after_ms: wait });
    instruction = 'NOT SATISFIED — continue the Story Atom skill loop. Ingestion is running; wait poll_after_ms (default 1500 ms), then call story_atom_next with this project_id. Do not start or ingest this source again.';
  } else if (rejected.length || current.stage === 'repair') {
    ({ next_action, instruction } = repairContinuation(rejected, project_id));
  } else if (graphDone) {
    next_action = action('complete');
    instruction = 'SATISFIED. The server returned done: true after graph validation. The graphing loop is complete; open review flags and media readiness still require their own checks.';
  } else if (job) {
    next_action = action('submit_forms', 'story_atom_submit', { ...scope, job }, { requires: ['filled_forms'] });
    instruction = 'NOT SATISFIED — continue the Story Atom skill loop now. Fill the returned job forms and call story_atom_submit with its project_id and job; use each returned next job directly until done: true. Do not restart ingestion, skip jobs, request a user nudge or end with a progress summary.';
  } else {
    blocked = true;
    next_action = action('inspect_state', 'story_atom_next', scope, { reason: 'no_actionable_job' });
    instruction = 'NOT SATISFIED — no actionable job was returned. Inspect the same project with story_atom_next once; if no job or recovery is available, report the actual blocker and saved resume point. Do not invent a job, re-ingest or poll without progress forever.';
  }
  const done = graphDone && !rejected.length && !blocked && next_action.kind === 'complete';
  if (!done && !blocked) instruction += ' Honor an explicit user pause or cancellation. On an actual access, transport or host execution limit, report the blocker and resume point without claiming completion; otherwise execute the next action without another user nudge.';
  // Do not let a top-level done or caller-supplied envelope override the current job.
  const { loop_status: _loop, continuation: _instruction, next_action: _action, resume: _resume,
    completion_scope: _scope, graph_done: _graphDone, blocked: _blocked, done: _done, ...payload } = result;
  return { loop_status: done ? 'SATISFIED' : 'NOT SATISFIED', continuation: instruction,
    completion_scope: 'graph_workflow', done, graph_done: graphDone, blocked, next_action, resume, ...payload };
}
