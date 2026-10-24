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
  output: 'start/resume/status: the mesh status { project, mode: "mesh", started, running, settled, running_levels, max_parallel, postman: {running, items}, postbox: [{id, type}], inboxes: {L1..L6: [{item, type, depth, delivery}]}, completed, failed, receipts, runs, last_error }. '
    + 'note/source/correction: { id } of the inbox item. '
    + 'receipt: { id, kind, seq, at, status: queued|routed|applied|failed, deliveries: [{id, level, fragment, status, applied, at}], ripples: [{id, level, from_level, fragment, status, applied, at, depth}], applied_at, receipt }.',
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
  return { id: await loop.inbox({ kind: action, text, ...(typeof name === 'string' ? { name } : {}) }) };
}
