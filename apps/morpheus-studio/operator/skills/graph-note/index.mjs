// Skill: graph-note. A thin wrapper over GraphNoteMesh (studio/skill/graph-note-mesh.mjs; postman + six level specialists), also works with GraphNoteLoop (sequential mode).

/** What a caller (Chat Lead, operator route) is told about the skill. */
export const GRAPH_NOTE = {
  name: 'graph-note',
  description: 'Grows a project graph after the MVG with a postman and six parallel level specialists (L1-L6, medium effort). Start or resume the mesh, read its status, send a note, add a source or a correction, or read the receipt of an earlier item.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$' },
      action: { type: 'string', enum: ['start', 'resume', 'status', 'note', 'source', 'correction', 'receipt'] },
      text: { type: 'string', minLength: 1, description: 'Required for note, source and correction.' },
      name: { type: 'string', maxLength: 200, description: 'Optional name of an added source.' },
      id: { type: 'string', pattern: '^inbox_\\d+$', description: 'Receipt id (inbox_N), required for receipt.' },
    },
    required: ['project_id', 'action'],
    additionalProperties: false,
  },
  output: 'start/resume/status: the mesh status { project, mode: "mesh", started, running, settled, running_levels, max_parallel, postman: {running, items}, postbox: [{id, type}], inboxes: {L1..L6: [{item, type, depth, delivery?}]}, completed, failed: [{level, at, error, items}], receipts, runs, last_error }. '
    + 'settled = no task in flight and an empty postbox and inboxes. applied_rippling = every delivery applied, a ripple still queued or running (not final); applied = every delivery and every ripple applied or capped; failed = a delivery or ripple failed. '
    + 'note/source/correction: { id } of the inbox item (inbox_N). A correction is refused with code unsupported_kind on a loop without receipt() (sequential mode). A full inbox throws code inbox_full (HTTP 429). '
    + 'receipt: { id, kind, seq, at, status: queued|routed|applied_rippling|applied|failed, deliveries: [{id, level, fragment, status: queued|running|applied|failed|bounced, applied, at, pointer, via?}], ripples: [{id, level, from_level, fragment, status: queued|running|applied|failed|capped, applied, at, depth, pointer}], applied_at, receipt (text), unplaced?: [{from_level, level, text}] }. '
    + 'pointer: direct items {item, part, of, spans} (spans: [start, end] per fragment line in the item text, or null); ripples {item, from_level}. A capped ripple has id null. '
};

const ACTIONS = ['start', 'resume', 'status', 'note', 'source', 'correction', 'receipt'];
const invalid = () => Object.assign(new Error('invalid_request'), { code: 'invalid_request' });

/** Runs one action on a GraphNoteMesh (or a GraphNoteLoop). Throws Error code 'invalid_request' on bad input, 'not_found' for an unknown receipt. */
export async function graphNote(loop, { action, text, name, id } = {}) {
  if (!loop || !ACTIONS.includes(action)) throw invalid();
  if (action === 'start' || action === 'resume') {
    const status = await loop.start();
    // the project's Investigator runs alongside the mesh (directive 61b). It is one object per project (the server attaches it to the
    // loop); Investigator.start() is idempotent, so a second start never creates or starts a second watcher. Not awaited: the mesh never waits on it.
    loop.investigator?.start().catch(() => undefined);
    return status;
  }
  if (action === 'status') { await loop.ready; return loop.status(); }
  if (action === 'receipt') {
    if (typeof id !== 'string' || !/^inbox_\d+$/.test(id)) throw invalid();
    await loop.ready;
    if (typeof loop.receipt !== 'function') throw invalid();
    const r = loop.receipt(id);
    if (!r) throw Object.assign(new Error('not_found'), { code: 'not_found' });
    return r;
  }
  if (typeof text !== 'string' || !text.trim()) throw invalid();
  // the sequential loop (no receipt()) takes only note and source; a correction there is refused with a coded error
  if (action === 'correction' && typeof loop.receipt !== 'function') throw Object.assign(new Error('unsupported_kind'), { code: 'unsupported_kind', status: 400 });
  return { id: await loop.inbox({ kind: action, text, ...(typeof name === 'string' ? { name } : {}) }) };
}
