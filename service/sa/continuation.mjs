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
const readNote = reads => !reads.read_before_write?.length ? '' : ' Before any corrected write, perform read_before_write and inspect each returned node current version and facts; never increment a stale version, overwrite blindly or replay a rejected batch unchanged.' +
  (reads.read_before_write_more ? ' The read list is bounded: ' + reads.read_before_write_more + ' additional unique conflict nodes remain in the returned rejections. Read each before writing it.' : '');
// Rejected entries are information, never a gate: they are listed in the reply and the loop moves on.
// A rejected change still reports which nodes to re-read when a write conflicted; no repair continuation is issued.
export function withRejectedChange(result) {
  const rejected = rejectsOf(result);
  if (!rejected.length) return result;
  const reads = conflictReads(rejected, result.project_id);
  const scope = result.project_id ? { project_id: result.project_id } : {};
  const note = readNote(reads);
  return { ...result, continuation: 'INFO - ' + rejected.length + ' entr' + (rejected.length === 1 ? 'y was' : 'ies were') + ' not written (see rejected). Accepted writes stand. This is information, not a gate; continue with story_atom_next.' + note,
    next_action: { kind: 'continue', tool: 'story_atom_next', arguments: scope, ...reads } };
}
export function withContinuation(result, { then = null } = {}) {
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
    // Ingest-only starts hand over to the one-call graph build: the next step is story_atom_pregraph_start, not the window loop.
    // The poll tool is story_atom_run with the run; the build call comes after the ingest is done.
    if (then) {
      next_action = action('poll', 'story_atom_run', run ? { run } : {}, { after_ms: wait, after: { tool: then, arguments: scope } });
      instruction = 'NOT SATISFIED — continue the Story Atom flow. Ingestion is running; poll story_atom_run with the returned run about every ' + Math.max(1, Math.round(wait / 1000)) + ' s until the ingest is done, then call ' + then + ' with this project_id. Do not start or ingest this source again.';
    }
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
  const reads = conflictReads(rejected, project_id);
  if (reads.read_before_write?.length) { next_action = { ...next_action, ...reads }; instruction += readNote(reads); }
  const done = graphDone && !blocked && next_action.kind === 'complete';
  if (rejected.length) instruction += ` INFO: ${rejected.length} submitted entr${rejected.length === 1 ? 'y was' : 'ies were'} not written (see rejected); this is information only and does not block the next job.`;
  if (!done && !blocked) instruction += ' Honor an explicit user pause or cancellation. On an actual access, transport or host execution limit, report the blocker and resume point without claiming completion; otherwise execute the next action without another user nudge.';
  // Do not let a top-level done or caller-supplied envelope override the current job.
  const { loop_status: _loop, continuation: _instruction, next_action: _action, resume: _resume,
    completion_scope: _scope, graph_done: _graphDone, blocked: _blocked, done: _done, ...payload } = result;
  return { loop_status: done ? 'SATISFIED' : 'NOT SATISFIED', continuation: instruction,
    completion_scope: 'graph_workflow', done, graph_done: graphDone, blocked, next_action, resume, ...payload };
}
