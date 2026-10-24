// Skill: graph-note. A thin wrapper over GraphNoteLoop (studio/skill/graph-note.mjs): grows the graph level by level after the MVG.

/** What a caller (Chat Lead, operator route) is told about the skill. */
export const GRAPH_NOTE = {
  name: 'graph-note',
  description: 'Grows a project graph after the MVG, level L1-L6, one gpt-6-luna extra-high agent. Start or resume the loop, read its status, or add a note or a source to its inbox.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$' },
      action: { type: 'string', enum: ['start', 'resume', 'status', 'note', 'source'] },
      text: { type: 'string', minLength: 1, description: 'Required for note and source.' },
      name: { type: 'string', maxLength: 200, description: 'Optional name of an added source.' },
      hold: { type: 'boolean', description: 'note/source before start: wait in the inbox; the first loop after start takes it in before level 1.' },
    },
    required: ['project_id', 'action'],
    additionalProperties: false,
  },
  output: 'start/resume/status: the loop status (project, running, current_level, queue, completed, failed, inbox, runs, last_error). note/source: { id } of the inbox item.',
};

const invalid = () => Object.assign(new Error('invalid_request'), { code: 'invalid_request' });

/** Runs one action on a GraphNoteLoop. Throws Error code 'invalid_request' on bad input. */
export async function graphNote(loop, { action, text, name, hold } = {}) {
  if (!loop || !['start', 'resume', 'status', 'note', 'source'].includes(action)) throw invalid();
  if (action === 'start' || action === 'resume') return loop.start();
  if (action === 'status') { await loop.ready; return loop.status(); }
  if (typeof text !== 'string' || !text.trim()) throw invalid();
  return { id: await loop.inbox({ kind: action, text, ...(typeof name === 'string' ? { name } : {}) }, { hold: hold === true }) };
}
