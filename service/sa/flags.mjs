// FLAGS + FLAG BUCKET - shared contract rule 3 (every failure raises a flag), rule 10 (rejection = flag),
// rule 13 (losing write = flag). status: open | resolved | dismissed (NO = dismissed, never returns).
import { flagId } from './ids.mjs';

export const FLAG_KINDS = Object.freeze([
  'invalid_form',             // entry did not match its form (unknown field, wrong type, enum mismatch, bad reference)
  'empty_optional_field',     // write succeeded; optional fields left empty (rule 7)
  'disallowed_born_from',     // parent kind not allowed by the LEVEL DAG
  'born_from_cycle',          // edge would close a cycle
  'missing_time_point_link',  // no time point link, or a link to a time point that does not exist
  'missing_born_from',        // after the living stage: born_from empty or a parent that does not exist
  'write_conflict',           // first write wins: write against a stale node version
  'run_failed',               // a background run failed
  'source_rejected',          // upload could not be turned into plain text
]);

export async function raiseFlag(store, { project_id, source = 'system', kind, target = null, message }) {
  if (!FLAG_KINDS.includes(kind)) throw new Error('UNKNOWN_FLAG_KIND');
  if (!project_id) throw new Error('FLAG_NEEDS_PROJECT');
  for (let attempt = 0; attempt < 5; attempt++) {
    const existing = await store.list('sa_flags', { project_id });
    const next = existing.reduce((m, f) => Math.max(m, Number(f.id.slice(5)) || 0), 0) + 1;
    try {
      return await store.insert('sa_flags', { project_id, id: flagId(next), source, kind, target, message: String(message), status: 'open', resolved_at: null });
    } catch (e) { if (e.message !== 'CONFLICT') throw e; }   // a concurrent flag took the number; count again
  }
  throw new Error('FLAG_ID_EXHAUSTED');
}

export const openFlags = (store, project_id) => store.list('sa_flags', { project_id, status: 'open' }, { order: 'id.asc' });

// FLAG FORM answer: YES resolve, NO dismiss
export async function answerFlag(store, project_id, id, answer) {
  const status = answer === 'yes' ? 'resolved' : answer === 'no' ? 'dismissed' : null;
  if (!status) throw new Error('FLAG_ANSWER_YES_OR_NO');
  const row = await store.update('sa_flags', { project_id, id }, { status, resolved_at: new Date().toISOString() }, { status: 'open' });
  if (!row) throw new Error('NO_SUCH_OPEN_FLAG');
  return row;
}
