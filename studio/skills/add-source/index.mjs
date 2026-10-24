// Skill: add-source (directives 62, 67, 69, 70, 70b, 71). Adds source to an EXISTING project in two calls the person drives:
//   1. suggestPlacement: a read-only agent (strongest model, reasoning effort high) reads the whole graph through Story Atom's
//      read tools and fills the form: WHEN (where it fits), WHERE (the neighbors' place, time of day, cast), RELATES (what it
//      continues), WHO (people and places already in the graph). Nothing is written.
//   2. submitPlacement: the person confirms the placement; the new part is then added, pre-graphed on its own time points and
//      sent to the Graph Note inbox as a source. Writes go through Story Atom and the postman only.
import { readFileSync } from 'node:fs';
import { callModel as defaultCallModel, CONFIG as PREGRAPH_CONFIG } from '../../pregraph.mjs';
import { preGraph } from '../pre-graph/index.mjs';

// The agent's brief: the prompt the code sends, verbatim (studio/skill/prompts/add_source_agent.md, schema at the top).
export const AGENT_PROMPT = readFileSync(new URL('../../skill/prompts/add_source_agent.md', import.meta.url), 'utf8');

/** What a caller (Chat Lead, operator route) is told about the skill. */
export const ADD_SOURCE = {
  name: 'add-source',
  description: 'Adds new source to an existing project in two steps. suggestPlacement reads the graph and fills the form (where the new text fits, its place and time of day, who is in it, what it continues); the person confirms the placement; submitPlacement adds the source at that point, runs the pre-graph on the new part and sends it to the Graph Note inbox. Spends provider budget.',
  input_schema: {
    suggest: {
      type: 'object',
      properties: {
        project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$', description: 'An existing Story Atom project.' },
        text: { type: 'string', minLength: 1, description: 'The new source text (the added part only).' },
      },
      required: ['project_id', 'text'],
      additionalProperties: false,
    },
    submit: {
      type: 'object',
      properties: {
        project_id: { type: 'string', pattern: '^project_[a-z0-9_]{1,160}$' },
        text: { type: 'string', minLength: 1 },
        name: { type: 'string', maxLength: 200, description: 'Optional name of the added source.' },
        confirmed_after: { type: ['string', 'null'], description: 'The time point the person confirmed the new text follows (null: it opens the story). Required: submit refuses without it.' },
      },
      required: ['project_id', 'text', 'confirmed_after'],
      additionalProperties: false,
    },
  },
  output: 'suggest resolves to { project, form, stats } and writes nothing. submit resolves to { project, new_time_points, status, done, mvg, location_carried, inbox }. inbox: the Graph Note inbox id (inbox_N), or null when no loop was given.',
};

const invalid = () => Object.assign(new Error('invalid_request'), { code: 'invalid_request' });
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const stopped = () => Object.assign(new Error('stopped'), { code: 'stopped' });

/** The project's time points as Story Atom's graph read gives them: [{id, text, order}] in order. */
async function timePointsOf(client, project) {
  const reply = await client.call('story_atom_graph', { project_id: project });
  const sc = reply?.structuredContent;
  if (!sc || reply?.isError) throw Object.assign(new Error('story_atom_graph returned no graph'), { code: 'graph_unavailable' });
  return [...(sc.time_points ?? [])].sort((a, b) => a.order - b.order);
}

/**
 * Location carry-over inside the scope. Story Atom carries time of day forward ("holds until the next stated change",
 * time_points.mjs resolveTimeOfDay); location has no such rule, so a time point whose own text names no place stays empty.
 * Here the same rule is applied to location for the scope only: each in-scope time point with no location takes the nearest
 * earlier one that states one. A stated location is never overwritten; this fills an empty field and rewrites no model output.
 * `tps` are [{id, order, location}].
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
 * Adds `text` to `project` (appended: Story Atom's add_source is the only placement it has) and runs the pre-graph on the new
 * part. `client.call(name, args)` calls Story Atom as the person. `loop` (optional) is the project's Graph Note mesh: the result
 * is posted to its inbox as a 'source' with the new time point ids. `poll` tunes the wait for the new time points: `tries`
 * (default 60) and `pollMs` (default 2000). `pregraphConfig` and `run` are passed to preGraph unchanged (`run` is a test seam).
 * Errors propagate; a source that yields no new time points throws 'add_source_no_time_points'.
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
    if (signal?.aborted) throw stopped();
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

// ---- the agent: read tools, the loop, the form -------------------------------------------------------------------------------

const objectSchema = (properties, required = []) => ({ type: 'object', properties, required, additionalProperties: false });

/** The read tools the agent may call (OpenAI function-tool shape). Read only: no write tool is offered. */
export const READ_TOOLS = [
  { type: 'function', function: { name: 'story_atom_find', description: 'Search the graph: query matches id, name or description; filter by kind, level (1-6) or a time point range (from and to are time point ids). Returns the verbatim source slices of the time points it touches.',
    parameters: objectSchema({ query: { type: 'string', maxLength: 300 }, kind: { type: 'string', maxLength: 60 }, level: { type: 'string', maxLength: 60 }, from: { type: 'string' }, to: { type: 'string' } }) } },
  { type: 'function', function: { name: 'story_atom_node', description: 'Read one node: its fields, born_from parents, children, notes and versions, and its verbatim source slices.',
    parameters: objectSchema({ node: { type: 'string', minLength: 1, maxLength: 200 } }, ['node']) } },
  { type: 'function', function: { name: 'story_atom_window', description: 'Read the time points from..to (time point ids; at most 96 time points in one call) with verbatim text, their time point fields and the nodes touching them.',
    parameters: objectSchema({ from: { type: 'string' }, to: { type: 'string' } }, ['from', 'to']) } },
  { type: 'function', function: { name: 'story_atom_source', description: 'The verbatim 25-word source slices for the given time point ids (at most 96).',
    parameters: objectSchema({ time_points: { type: 'array', items: { type: 'string' }, maxItems: 96 } }, ['time_points']) } },
];
const READ_NAMES = new Set(READ_TOOLS.map(t => t.function.name));

/** Pulls the node ids a read result shows (nodes lists in find and window, the node read itself), for the efficiency count. */
const nodeIdsIn = (name, args, out) => {
  const ids = [];
  if (name === 'story_atom_node' && args?.node) ids.push(args.node);
  for (const n of [...(out?.nodes ?? []), ...(out?.matches ?? [])]) if (n && (n.id ?? n.node)) ids.push(n.id ?? n.node);
  return ids;
};

/**
 * Runs one read tool call for the agent. A model call the tool layer refuses comes back to the model as its error text, so the
 * agent can correct its own query: nothing is dropped and nothing is written.
 */
async function runRead(client, project, name, args) {
  if (!READ_NAMES.has(name)) return { error: `unknown tool ${name}; read tools only: ${[...READ_NAMES].join(', ')}` };
  try {
    const reply = await client.call(name, { project_id: project, ...(args && typeof args === 'object' ? args : {}) });
    if (reply?.isError) return { error: String(reply?.content?.[0]?.text ?? 'tool error').slice(0, 500) };
    return reply?.structuredContent ?? reply;
  } catch (e) { return { error: String(e.message ?? e).slice(0, 500) }; }
}

/** The form out of the agent's final text: the one JSON object it was asked to reply with. Parsing only; the content is not checked. */
export function formOf(text) {
  const raw = String(text ?? '').trim();
  try { return JSON.parse(raw); } catch { /* fall through to the outermost object */ }
  const a = raw.indexOf('{'), b = raw.lastIndexOf('}');
  if (a >= 0 && b > a) { try { return JSON.parse(raw.slice(a, b + 1)); } catch { /* unreadable below */ } }
  throw Object.assign(new Error('form_unreadable'), { code: 'form_unreadable', reply: raw.slice(0, 500) });
}

/**
 * The placement suggestion: one agent with READ access to the whole graph fills the form. Nothing is written. `callModel` is the
 * provider call (studio/pregraph.mjs callModel, which takes tools); `config` is the provider config (repair model, key, base).
 * The loop runs until the model answers without a tool call; there is no call cap (the abort signal stops it).
 * Returns { project, form, stats }: stats counts the tool calls by tool, the distinct nodes read, the rounds and the wall times.
 */
export async function suggestPlacement({ client, project, text, config = PREGRAPH_CONFIG, callModel = defaultCallModel, report = () => {}, record = async () => {}, signal, effort = 'high' }) {
  if (!client || typeof client.call !== 'function') throw invalid();
  if (typeof project !== 'string' || !project) throw invalid();
  if (typeof text !== 'string' || !text.trim()) throw invalid();
  if (config.provider !== 'openai') throw Object.assign(new Error('agent_needs_openai_provider'), { code: 'provider_unavailable' });
  const model = config.repairModel;
  const messages = [{ role: 'system', content: AGENT_PROMPT }, { role: 'user', content: `PROJECT ${project}\n\nNEW TEXT (the added part only):\n${text}` }];
  const stats = { tool_calls: {}, nodes_read: 0, rounds: 0, agent_ms: 0 };
  const nodes = new Set();
  const started = Date.now();
  let final = null;
  for (;;) {
    if (signal?.aborted) throw stopped();
    stats.rounds++;
    const reply = await callModel({ model, messages, tools: READ_TOOLS, effort, config, signal });
    record({ stage: 'add_source_agent', round: stats.rounds, model, input: reply.input, output: reply.output, cached: reply.cached, reasoning: reply.reasoning });
    const calls = Array.isArray(reply.calls) ? reply.calls : [];
    messages.push({ role: 'assistant', content: reply.text || null, ...(calls.length ? { tool_calls: calls } : {}) });
    if (!calls.length) { final = reply.text; break; }
    for (const c of calls) {
      const name = c?.function?.name ?? '';
      let args = {};
      try { args = JSON.parse(c?.function?.arguments || '{}'); } catch { args = {}; }
      const out = await runRead(client, project, name, args);
      stats.tool_calls[name] = (stats.tool_calls[name] ?? 0) + 1;
      for (const id of nodeIdsIn(name, args, out)) nodes.add(id);
      report({ type: 'add_source_read', tool: name });
      messages.push({ role: 'tool', tool_call_id: c.id, content: JSON.stringify(out) });
    }
  }
  stats.nodes_read = nodes.size;
  stats.agent_ms = Date.now() - started;
  return { project, form: formOf(final), stats };
}

/**
 * The placement the person confirms. `confirmed_after` is required (the person's 'yes' to a time point, or null for the opening):
 * without it the submit is refused. Story Atom's add_source appends time points at the end; a confirmed placement at the end
 * (the last time point, or the story is empty) is added by addSource. A placement inside the story needs an insert primitive
 * that Story Atom does not have yet: it is refused as 'placement_unsupported' and nothing is written. The form is kept in the
 * result as the record of what the agent found.
 */
export async function submitPlacement({ client, project, text, name, loop = null, form = null, confirmed_after, report = () => {}, record = async () => {}, signal, poll, pregraphConfig, run }) {
  if (!client || typeof client.call !== 'function') throw invalid();
  if (typeof project !== 'string' || !project) throw invalid();
  if (typeof text !== 'string' || !text.trim()) throw invalid();
  if (confirmed_after === undefined) throw Object.assign(new Error('needs_placement_confirmation'), { code: 'needs_placement_confirmation' });
  const tps = await timePointsOf(client, project);
  const last = tps.at(-1)?.id ?? null;
  if (confirmed_after !== null && !tps.some(t => t.id === confirmed_after)) throw Object.assign(new Error('unknown_time_point'), { code: 'unknown_time_point' });
  if (confirmed_after !== last) throw Object.assign(new Error('placement_unsupported'), { code: 'placement_unsupported', confirmed_after, last });
  const result = await addSource({ client, project, text, name, loop, report, record, signal, poll, pregraphConfig, run });
  return { ...result, placement: { confirmed_after, form } };
}
