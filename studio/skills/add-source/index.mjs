// Skill: add-source (directive 62). Adds source to an EXISTING project: Story Atom appends the new text as time points, the
// pre-graph (Time Graph -> Graph Binding R1 + R2, studio/pregraph.mjs via preGraph) runs on those new time points only, then the
// result goes to the Graph Note inbox as a 'source' item pointing at them, so the postman sorts it to the levels.
import { preGraph } from '../pre-graph/index.mjs';

/** What a caller (Chat Lead, operator route) is told about the skill. */
export const ADD_SOURCE = {
  name: 'add-source',
  description: 'Adds new source to an existing project: runs the pre-graph (Time Graph, then Graph Binding) on the new time points only, with cast, location and time of day filled, and sends the result to the Graph Note inbox as a source. Spends provider budget.',
  input_schema: {
    type: 'object',
    properties: {
      project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' },
      text: { type: 'string', minLength: 1, description: 'The new source text (the added part only).' },
      name: { type: 'string', maxLength: 200, description: 'Optional name of the added source.' },
    },
    required: ['project_id', 'text'],
    additionalProperties: false,
  },
  output: 'Resolves to { project, new_time_points, status, done, mvg, inbox }. new_time_points: the ids appended for this source. inbox: the Graph Note inbox id (inbox_N), or null when no loop was given.',
};

const invalid = () => Object.assign(new Error('invalid_request'), { code: 'invalid_request' });
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

/** The project's time points as Story Atom's graph read gives them: [{id, text, order}] in order. */
async function timePointsOf(client, project) {
  const reply = await client.call('story_atom_graph', { project_id: project });
  const sc = reply?.structuredContent;
  if (!sc || reply?.isError) throw Object.assign(new Error('story_atom_graph returned no graph'), { code: 'graph_unavailable' });
  return [...(sc.time_points ?? [])].sort((a, b) => a.order - b.order);
}

/**
 * Location carry-over inside the scope (correction 1). Story Atom carries time of day forward ("holds until the next stated
 * change", time_points.mjs resolveTimeOfDay); location has no such rule, so a time point whose own text names no place stays
 * empty. Here the same rule is applied to location for the scope only: each in-scope time point with no location takes the
 * nearest earlier one that states one. A stated location is never overwritten. `tps` are [{id, order, location}].
 */
export function locationCarry(tps, scope) {
  const out = [];
  let last = null;
  for (const t of [...tps].sort((a, b) => a.order - b.order)) {
    if (t.location) last = t.location;
    else if (scope.has(t.id) && last) out.push({ time_point: t.id, location: last });
  }
  return out;
}

// Story Atom's window read refuses more than 96 time points (service/sa/reads.mjs MAX_SLICES * 4), so the project is read in parts.
const WINDOW_PART = 90;

/** Reads the project's time points with their location (story_atom_window, in parts), then writes the carried locations of the scope. */
async function carryLocations(client, project, newIds) {
  const ids = (await timePointsOf(client, project)).map(t => t.id);
  const tps = [];
  for (let i = 0; i < ids.length; i += WINDOW_PART) {
    const part = ids.slice(i, i + WINDOW_PART);
    const win = await client.call('story_atom_window', { project_id: project, from: part[0], to: part[part.length - 1] });
    if (win?.isError || !Array.isArray(win?.structuredContent?.time_points)) throw Object.assign(new Error('story_atom_window failed'), { code: 'location_read_failed' });
    // A window row names its time point as `time_point` (service/sa/reads.mjs readWindow), not `id`.
    tps.push(...win.structuredContent.time_points.map(t => ({ id: t.time_point, order: t.order, location: t.location ?? null })));
  }
  const writes = locationCarry(tps, new Set(newIds));
  if (writes.length) {
    const r = await client.call('story_atom_change', { project_id: project, forms: { time_point: writes } });
    if (r?.isError) throw Object.assign(new Error('story_atom_change refused the carried locations'), { code: 'location_carry_failed' });
  }
  return writes;
}

/**
 * Adds `text` to `project` and runs the pre-graph on the new part. `client.call(name, args)` calls Story Atom as the person.
 * `loop` (optional) is the project's Graph Note mesh: the result is posted to its inbox as a 'source' with the new time point ids.
 * `poll` (optional) tunes the wait for the new time points: `tries` (default 60) and `pollMs` (default 2000). `pregraphConfig` and
 * `run` are passed to preGraph unchanged (`run` is a test seam). Errors propagate; a source that yields no new time points throws 'add_source_no_time_points'.
 */
export async function addSource({ client, project, text, name, loop = null, report = () => {}, record = async () => {}, signal, poll = {}, pregraphConfig, run }) {
  if (!client || typeof client.call !== 'function') throw invalid();
  if (typeof project !== 'string' || !project) throw invalid();
  if (typeof text !== 'string' || !text.trim()) throw invalid();
  const known = new Set((await timePointsOf(client, project)).map(t => t.id));
  const added = await client.call('story_atom_add_source', { project_id: project, text });
  if (added?.isError) throw Object.assign(new Error('story_atom_add_source failed'), { code: 'add_source_failed' });
  // Story Atom cuts the text into new time points; the read shows them once they exist (polled, as the mesh's own source add does).
  const tries = poll.tries ?? 60, pollMs = poll.pollMs ?? 2000;
  let fresh = [];
  for (let i = 0; i < tries && !fresh.length; i++) {
    if (signal?.aborted) throw Object.assign(new Error('stopped'), { code: 'stopped' });
    fresh = (await timePointsOf(client, project)).filter(t => !known.has(t.id));
    if (!fresh.length) await wait(pollMs);
  }
  if (!fresh.length) throw Object.assign(new Error('add_source produced no new time points'), { code: 'add_source_no_time_points' });
  const newIds = fresh.map(t => t.id);
  report({ type: 'add_source_time_points', project, time_points: newIds });
  // The pre-graph on the new part only: Story Atom's cursor serves the new time points, Binding is scoped to them.
  const pg = await preGraph({ client, project, report, record, signal, stage2Mode: 'binding', scope: new Set(newIds), ...(pregraphConfig ? { config: pregraphConfig } : {}), ...(run ? { run } : {}) });
  // A failed carry is reported, and the source is still posted: nothing is dropped.
  let carried = [], carry_error = null;
  try { carried = await carryLocations(client, project, newIds); }
  catch (e) { carry_error = e.code ?? String(e.message ?? e).slice(0, 200); report({ type: 'add_source_location_carry_failed', error: carry_error }); }
  let inbox = null;
  if (loop) inbox = await loop.inbox({ kind: 'source', text, ...(name ? { name } : {}), time_points: newIds });
  return { project, new_time_points: newIds, status: pg.status, done: pg.done, mvg: pg.mvg, location_carried: carried, ...(carry_error ? { location_carry_error: carry_error } : {}), inbox };
}
