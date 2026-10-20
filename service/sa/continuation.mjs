// Continuation is task state, not whether the last write was accepted.
// Keep it first in model-visible JSON on both native MCP and the SDK bridge.
export function withContinuation(result) {
  const next = result.next && typeof result.next === 'object' ? result.next : result;
  const done = next.done === true;
  let instruction;
  if (done) instruction = 'SATISFIED. The server returned done: true after graph validation. The graphing loop is complete.';
  else if (next.status === 'running') instruction = 'NOT SATISFIED — continue the Story Atom skill loop. Ingestion is running; wait poll_after_ms (default 1500 ms), then call story_atom_next with this project_id. Do not start or ingest this source again.';
  else if (next.stage === 'ingest_failed') instruction = 'NOT SATISFIED — source ingestion failed. ' + next.recovery.instructions;
  else if (next.stage === 'waiting_for_source') instruction = 'NOT SATISFIED — source required. Add the user-approved source through Story Atom tools, then call story_atom_next. If no source is available, report the missing source; do not poll an empty project forever.';
  else if (next.stage === 'repair') instruction = 'NOT SATISFIED — continue the Story Atom skill loop. Repair the listed validation problems with story_atom_change, then call story_atom_next. An accepted write is not completion.';
  else instruction = 'NOT SATISFIED — continue the Story Atom skill loop now. Fill the returned job forms and call story_atom_submit with its project_id and job; repeat using each returned next job until the server returns done: true. Do not restart ingestion, skip jobs, or end with a progress summary.';
  if (!done && ((result.rejected?.length || 0) + (result.rejected_kinds?.length || 0))) {
    instruction += ' This submission has rejections: repair only the rejected entries with story_atom_change before the next job; do not replay accepted entries.';
  }
  if (!done) instruction += ' If the skill is unavailable in your context, call story_atom_skill and resume this same project. Honor an explicit user pause; on a genuine access or transport blocker report the blocker and resume point without claiming completion.';
  return { loop_status: done ? 'SATISFIED' : 'NOT SATISFIED', continuation: instruction, done, ...result };
}
