// FLAGS + FLAG BUCKET - shared contract rule 3 (every failure raises a flag), rule 10 (rejection = flag),
// rule 13 (losing write = flag). status: open | resolved | dismissed (NO = dismissed, never returns).
// FLAG FORM (file 12): id · kind(enum) · node · message · status. The field is `node` on both sides of raise_flag.
import { flagId, isId } from './ids.mjs';
import { asText, noteLine } from './notes.mjs';

export const FLAG_KINDS = Object.freeze([
  'invalid_form',             // entry did not match its form (unknown field, wrong type, enum mismatch, bad reference)
  'empty_optional_field',     // write succeeded; optional fields left empty (rule 7)
  'disallowed_born_from',     // parent kind not allowed by the LEVEL DAG
  'born_from_cycle',          // edge would close a cycle
  'missing_time_point_link',  // no time point link, or a link to a time point that does not exist
  'missing_born_from',        // after the living stage: born_from empty or a parent that does not exist
  'write_conflict',           // first write wins: write against a stale node version
  'run_failed',               // a background run failed
  'run_interrupted',          // a run was still `running` when the service restarted
  'source_rejected',          // upload could not be turned into plain text
  'frame_review',             // FRAME REVIEW asked to regenerate or edit a frame (frame_flag)
  'rebase',                   // a base changed; the REBASE FORM asks what to do with what was built on it
  'press_failed',             // a person's press (APPROVE, frame regenerate, REBASE) could not be handed to Morpheus Wire
  'press_refused',            // Morpheus Wire refused a paid action: no press, or verify_press said invalid (nothing paid)
  'state_evidence',           // possible state found (state hints >= 50%) or state evidence from a pass
  'ambiguous_name',           // a name the build met points at two nodes; it was left unresolved (WP1)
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
    // the highest id only (ids are zero-padded, so the descending top row is the largest): reading every flag of the
    // project on each raise made a save that raises one notice per node quadratic
    const [top] = await store.list('sa_flags', { project_id }, { order: 'id.desc', limit: 1 });
    const next = (top ? Number(top.id.slice(5)) || 0 : 0) + 1;
    try {
      return await store.insert('sa_flags', { project_id, id: flagId(next), source, kind, node, message: String(message), status: 'open', resolved_at: null });
    } catch (e) { if (e.message !== 'CONFLICT') throw e; }   // a concurrent flag took the number; count again
  }
  throw new Error('FLAG_ID_EXHAUSTED');
}

// the same open flag (kind + node + message) is not raised twice, e.g. when the validator re-runs over a project
export async function raiseFlagOnce(store, flag) {
  // the node is part of the query: a save raising one notice per node would otherwise read every open flag of the kind each time
  const open = await store.list('sa_flags', { project_id: flag.project_id, status: 'open', kind: flag.kind, node: flag.node ?? null });
  const same = open.find(f => f.message === String(flag.message));
  return same || raiseFlag(store, flag);
}

export const openFlags = (store, project_id) => store.list('sa_flags', { project_id, status: 'open' }, { order: 'id.asc' });

// STATE EVIDENCE raise path (state-suggest only): one open state_evidence flag per cast. While it is open its message is
// refreshed in place, so a re-run never stacks flags; a dismissed flag with the same message never returns (NO is final).
// returns {flag, action: raised | updated | unchanged | dismissed}; flag is null when dismissed.
export async function raiseStateEvidence(store, { project_id, node, message }) {
  const where = { project_id, kind: 'state_evidence', node };
  const open = (await store.list('sa_flags', { ...where, status: 'open' }, { order: 'id.asc' }))[0];
  if (open) {
    if (open.message === String(message)) return { flag: open, action: 'unchanged' };
    const row = await store.update('sa_flags', { project_id, id: open.id }, { message: String(message) }, { status: 'open' });
    return { flag: row, action: 'updated' };
  }
  if ((await store.list('sa_flags', { ...where, status: 'dismissed' })).some(f => f.message === String(message)))
    return { flag: null, action: 'dismissed' };
  const flag = await raiseFlag(store, { project_id, source: 'system', kind: 'state_evidence', node, message });
  return { flag, action: 'raised' };
}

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
  how: 'One entry per flag. To raise one, fill kind, node and message. To answer one, give flag (its id) and status resolved or dismissed. The fields guide: an unknown kind is stored as `other` with your kind at the start of the message; nothing is refused.',
});

/**
 * FLAG FORM submit: entries either raise a user flag {kind, node?, message} or answer one {flag, status}.
 * Nothing is refused: an unknown kind is stored as kind `other` with the original kind at the start of the message, a
 * missing message gets a placeholder, unknown fields and an unusable node are appended to the message, and an answer that
 * cannot be applied (unknown or closed flag, status not resolved/dismissed) is stored as a new flag carrying that text.
 * Returns {raised, answered, rejected, notes_added}.
 */
export async function submitFlagForm(store, { project_id, entries }) {
  const list = Array.isArray(entries) ? entries : entries === undefined || entries === null ? [] : [entries];
  const raised = [], answered = [], rejected = [], notes_added = [];
  const raise = (index, kind, node, message, extra) => (async () => {
    const message_ = [message, ...extra].join(extra.length ? ' | ' : '');
    raised.push((await raiseFlag(store, { project_id, source: 'user', kind, node, message: message_ })).id);
    if (extra.length) notes_added.push({ index, notes: extra });
  })();
  for (const [index, e] of list.entries()) {
    const extra = [];
    if (!e || typeof e !== 'object' || Array.isArray(e)) { await raise(index, 'other', null, e === undefined || e === null ? PLACEHOLDER : asText(e), []); continue; }
    for (const [k, v] of Object.entries(e)) if (!['flag', 'kind', 'node', 'message', 'status'].includes(k)) extra.push(noteLine(k, v));
    const said = typeof e.message === 'string' && e.message.trim() ? e.message.trim() : e.message === undefined || e.message === null || e.message === '' ? null : asText(e.message);
    if (e.flag !== undefined) {
      if (['resolved', 'dismissed'].includes(e.status)) {
        try { answered.push((await answerFlag(store, project_id, e.flag, e.status === 'resolved' ? 'yes' : 'no')).id); if (extra.length) notes_added.push({ index, notes: extra }); continue; }
        catch { /* not an open flag: stored as a flag below */ }
      }
      extra.unshift(noteLine('flag', e.flag), ...(e.status !== undefined ? [noteLine('status', e.status)] : []));
      await raise(index, 'other', null, `answer: ${said || PLACEHOLDER}`, extra);
      continue;
    }
    const given = typeof e.kind === 'string' ? e.kind.trim() : '';
    const known = FLAG_KINDS.includes(given);
    if (e.status !== undefined && e.status !== 'open') extra.push(noteLine('status', e.status));
    let node = null;
    if (e.node != null && e.node !== '') { if (isId(e.node)) node = e.node; else extra.push(noteLine('node', e.node)); }
    const text = said || PLACEHOLDER;
    const message = known ? text : `${given || (e.kind === undefined ? 'other' : asText(e.kind))}: ${text}`;
    await raise(index, known ? given : 'other', node, message, extra);
  }
  return { raised, answered, rejected, notes_added };
}
const PLACEHOLDER = '(no message given)';
