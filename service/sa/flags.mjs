// FLAGS + FLAG BUCKET - shared contract rule 3 (every failure raises a flag), rule 10 (rejection = flag),
// rule 13 (losing write = flag). status: open | resolved | dismissed (NO = dismissed, never returns).
// FLAG FORM (file 12): id · kind(enum) · node · message · status. The field is `node` on both sides of raise_flag.
import { flagId, isId } from './ids.mjs';

export const FLAG_KINDS = Object.freeze([
  'invalid_form',             // entry did not match its form (unknown field, wrong type, enum mismatch, bad reference)
  'empty_optional_field',     // write succeeded; optional fields left empty (rule 7)
  'disallowed_born_from',     // parent kind not allowed by the LEVEL DAG
  'born_from_cycle',          // edge would close a cycle
  'missing_time_point_link',  // no time point link, or a link to a time point that does not exist
  'missing_born_from',        // after the living stage: a given parent that does not exist or is retired (an empty born_from is allowed)
  'write_conflict',           // first write wins: write against a stale node version
  'run_failed',               // a background run failed
  'run_interrupted',          // a run was still `running` when the service restarted
  'source_rejected',          // upload could not be turned into plain text
  'frame_review',             // FRAME REVIEW asked to regenerate or edit a frame (frame_flag)
  'rebase',                   // a base changed; the REBASE FORM asks what to do with what was built on it
  'press_failed',             // a person's press (APPROVE, frame regenerate, REBASE) could not be handed to Morpheus Wire
  'press_refused',            // Morpheus Wire refused a paid action: no press, or verify_press said invalid (nothing paid)
  'state_evidence',           // possible state found (state hints >= 50%) or state evidence from a pass
  // Morpheus Wire system flags (raise_flag handoff)
  'provider_failure', 'link_failed', 'tagging_failed', 'story_atom_unreachable', 'dialogue_incomplete',
  'review_finding',           // an agent review found something the person should see
  'other',                    // any other kind Morpheus sends; the original kind is kept at the start of the message
]);
export const FLAG_SOURCES = Object.freeze(['system', 'user']);
export const FLAG_STATUSES = Object.freeze(['open', 'resolved', 'dismissed']);

export async function raiseFlag(store, { project_id, source = 'system', kind, node = null, message }) {
  if (!FLAG_KINDS.includes(kind)) throw new Error('UNKNOWN_FLAG_KIND');
  if (!FLAG_SOURCES.includes(source)) throw new Error('UNKNOWN_FLAG_SOURCE');
  if (!project_id) throw new Error('FLAG_NEEDS_PROJECT');
  for (let attempt = 0; attempt < 5; attempt++) {
    const existing = await store.list('sa_flags', { project_id });
    const next = existing.reduce((m, f) => Math.max(m, Number(f.id.slice(5)) || 0), 0) + 1;
    try {
      return await store.insert('sa_flags', { project_id, id: flagId(next), source, kind, node, message: String(message), status: 'open', resolved_at: null });
    } catch (e) { if (e.message !== 'CONFLICT') throw e; }   // a concurrent flag took the number; count again
  }
  throw new Error('FLAG_ID_EXHAUSTED');
}

// the same open flag (kind + node + message) is not raised twice, e.g. when the validator re-runs over a project
export async function raiseFlagOnce(store, flag) {
  const open = await store.list('sa_flags', { project_id: flag.project_id, status: 'open', kind: flag.kind });
  const same = open.find(f => (f.node ?? null) === (flag.node ?? null) && f.message === String(flag.message));
  return same || raiseFlag(store, flag);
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

// The FLAG FORM handed to the agent / widget. Code builds the id; a person or agent raises a `user` flag with it.
export const FLAG_FORM = Object.freeze({
  form: 'flag_form',
  fields: {
    kind: { type: 'enum', enum: FLAG_KINDS, required: true, description: 'What sort of problem this is.' },
    node: { type: 'text', description: 'The node or time point id the flag is about; empty for the whole project.' },
    message: { type: 'text', required: true, description: 'What is wrong or needs a decision, in plain words.' },
    status: { type: 'enum', enum: FLAG_STATUSES, description: 'Answering: resolved (YES) or dismissed (NO). Leave empty to raise a new flag.' },
  },
  how: 'One entry per flag. To raise one, fill kind, node and message. To answer one, give flag (its id) and status resolved or dismissed.',
});

/**
 * FLAG FORM submit: entries either raise a user flag {kind, node?, message} or answer one {flag, status}.
 * Returns {raised, answered, rejected}.
 */
export async function submitFlagForm(store, { project_id, entries }) {
  if (!Array.isArray(entries)) throw new Error('ENTRIES_MUST_BE_A_LIST');
  const raised = [], answered = [], rejected = [];
  for (const [index, e] of entries.entries()) {
    const problems = [];
    if (!e || typeof e !== 'object' || Array.isArray(e)) { rejected.push({ index, problems: ['entry must be an object of form fields'] }); continue; }
    for (const k of Object.keys(e)) if (!['flag', 'kind', 'node', 'message', 'status'].includes(k)) problems.push(k === 'id' ? 'id is built by code; leave it out' : `unknown field ${k}`);
    if (e.flag !== undefined) {
      if (!['resolved', 'dismissed'].includes(e.status)) problems.push('status must be resolved or dismissed to answer a flag');
      if (problems.length) { rejected.push({ index, problems }); continue; }
      try { answered.push((await answerFlag(store, project_id, e.flag, e.status === 'resolved' ? 'yes' : 'no')).id); }
      catch (err) { rejected.push({ index, problems: [err.message] }); }
      continue;
    }
    if (!FLAG_KINDS.includes(e.kind)) problems.push(`kind must be one of ${FLAG_KINDS.join(', ')}`);
    if (typeof e.message !== 'string' || !e.message.trim()) problems.push('message is required');
    if (e.node != null && e.node !== '' && !isId(e.node)) problems.push('node must be a node or time point id');
    if (e.status !== undefined && e.status !== 'open') problems.push('a new flag is open; leave status empty');
    if (problems.length) { rejected.push({ index, problems }); continue; }
    raised.push((await raiseFlag(store, { project_id, source: 'user', kind: e.kind, node: e.node || null, message: e.message.trim() })).id);
  }
  return { raised, answered, rejected };
}
