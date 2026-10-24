// Skill: add-source (directives 62, 67, 69, 70b, 70d, 71; correction.wadd.6 V2). Adds source to an EXISTING project in two calls the
// person drives:
//   1. suggestPlacement: ONE model call, no tools (placement prompt V2, bench 2026-10-23). The timeline index (id, place, time of
//      day, cast, one-line summary) and the new text go in; the placement form comes back. Nothing is written.
//   2. submitPlacement: the person confirms the placement (after time point N, or another one); the source is inserted after that
//      exact time point (story_atom_add_source after_time_point), the pre-graph runs on the new part with the form as its context,
//      and the source and the form's relations go to the Graph Note inbox. Writes go through Story Atom and the postman only.
import { readFileSync } from 'node:fs';
import { callModel as defaultCallModel, CONFIG as PREGRAPH_CONFIG } from '../../pregraph.mjs';
import { preGraph } from '../pre-graph/index.mjs';

// The placement prompt (V2), verbatim: studio/skill/prompts/add_source_agent.md. The code sends it unchanged as the system message.
export const AGENT_PROMPT = readFileSync(new URL('../../skill/prompts/add_source_agent.md', import.meta.url), 'utf8');

/** The placement form (bench V2): flat keys, the structured output the model is held to. */
export const PLACEMENT_FORM = {
  type: 'object', additionalProperties: false, required: ['after_time_point', 'reason', 'evidence', 'who', 'per_new_time_point', 'relations'],
  properties: {
    after_time_point: { type: ['string', 'null'] },
    reason: { type: 'string' },
    evidence: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['time_point', 'quote'], properties: { time_point: { type: ['string', 'null'] }, quote: { type: 'string' } } } },
    who: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['mention', 'node_id', 'why'], properties: { mention: { type: 'string' }, node_id: { type: 'string' }, why: { type: 'string' } } } },
    per_new_time_point: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['place', 'time_of_day'], properties: { place: { type: ['string', 'null'] }, time_of_day: { type: ['string', 'null'] } } } },
    relations: { type: 'array', items: { type: 'object', additionalProperties: false, required: ['to_node_id', 'kind', 'why'], properties: { to_node_id: { type: 'string' }, kind: { type: 'string' }, why: { type: 'string' } } } },
  },
};
export const PLACEMENT_RESPONSE_FORMAT = { type: 'json_schema', json_schema: { name: 'placement_form', strict: true, schema: PLACEMENT_FORM } };

/** What a caller (Chat Lead, operator route) is told about the skill. */
export const ADD_SOURCE = {
  name: 'add-source',
  description: 'Adds new source to an existing project in two steps. suggestPlacement reads the timeline index and the new text in one model call and fills the form (the time point it follows, why, who is in it, its place and time of day, what it continues). The person confirms the placement; submitPlacement inserts the source after that exact time point, runs the pre-graph on it and sends it to the Graph Note inbox. Spends provider budget.',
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
        confirmed_after: { type: ['string', 'null'], description: 'The time point the person confirmed the new text follows. Absent: nothing is written and the suggestion is returned. null is refused (no insert before the first time point).' },
      },
      required: ['project_id', 'text'],
      additionalProperties: false,
    },
  },
  output: 'suggest resolves to { project, form, stats } and writes nothing. submit resolves to { project, new_time_points, after_time_point, status, done, mvg, context_sent, inbox, relation_notes, placement }; without confirmed_after it resolves to { status: "needs placement confirmation", suggested, placement_written: false }.',
};

const invalid = () => Object.assign(new Error('invalid_request'), { code: 'invalid_request' });
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
const stopped = () => Object.assign(new Error('stopped'), { code: 'stopped' });

// Story Atom's window read refuses more than 96 time points (service/sa/reads.mjs MAX_SLICES * 4), so the project is read in parts.
const WINDOW_PART = 90;

/** The project's time points as Story Atom's graph read gives them: [{id, text, order}] in order. */
async function timePointsOf(client, project) {
  const reply = await client.call('story_atom_graph', { project_id: project });
  const sc = reply?.structuredContent;
  if (!sc || reply?.isError) throw Object.assign(new Error('story_atom_graph returned no graph'), { code: 'graph_unavailable' });
  return [...(sc.time_points ?? [])].sort((a, b) => a.order - b.order);
}

const castOf = t => (t.cast ?? []).map(c => (typeof c === 'string' ? c : (c?.node ?? c?.name ?? ''))).filter(Boolean);
const summaryOf = t => String(t.text ?? '').replace(/\s+/g, ' ').trim().split(' ').slice(0, 15).join(' ');

/** One timeline line, the bench V2 index: id | place | time of day | cast | the first 15 words. */
export const timelineLine = t => `${t.id} | place ${t.location ?? '-'} | time ${t.time_of_day ?? '-'} | cast ${castOf(t).join(', ') || '-'} | ${summaryOf(t)}`;

/** The timeline index of the project as the model sees it: every time point, in order, read through Story Atom (graph, then windows). */
export async function timelineIndex(client, project) {
  const ids = (await timePointsOf(client, project)).map(t => t.id);
  const rows = [];
  for (let i = 0; i < ids.length; i += WINDOW_PART) {
    const part = ids.slice(i, i + WINDOW_PART);
    const win = await client.call('story_atom_window', { project_id: project, from: part[0], to: part[part.length - 1] });
    if (win?.isError || !Array.isArray(win?.structuredContent?.time_points)) throw Object.assign(new Error('story_atom_window failed'), { code: 'index_read_failed' });
    // A window row names its time point as `time_point` (service/sa/reads.mjs readWindow), not `id`.
    rows.push(...win.structuredContent.time_points.map(t => ({ id: t.time_point, order: t.order, text: t.text, location: t.location ?? null, time_of_day: t.time_of_day ?? null, cast: t.cast ?? [] })));
  }
  return { lines: rows.map(timelineLine), windows: Math.ceil(ids.length / WINDOW_PART), count: rows.length };
}

/**
 * Adds `text` to `project` and runs the pre-graph on the new part. `after_time_point` is the confirmed time point the text follows:
 * Story Atom places the new time points between it and the next one, existing time points untouched. Absent, the text is appended.
 * `context` (the form, as text) is the pre-graph's context block (Time Graph and Binding). `loop` (optional) is the project's Graph
 * Note mesh: the source goes to its inbox with the new time point ids, and each relation of the form goes to it as a note.
 * `client.call(name, args)` calls Story Atom as the person. `poll` tunes the wait for the new time points: `tries` (default 60) and
 * `pollMs` (default 2000). `pregraphConfig` and `run` are passed to preGraph unchanged (`run` is a test seam). Errors propagate; no
 * new time points throws 'add_source_no_time_points'.
 */
export async function addSource({ client, project, text, name, after_time_point = null, context = null, form = null, loop = null, report = () => {}, record = async () => {}, signal, poll = {}, pregraphConfig, run }) {
  if (!client || typeof client.call !== 'function') throw invalid();
  if (typeof project !== 'string' || !project) throw invalid();
  if (typeof text !== 'string' || !text.trim()) throw invalid();
  const known = new Set((await timePointsOf(client, project)).map(t => t.id));
  const added = await client.call('story_atom_add_source', { project_id: project, text, ...(after_time_point ? { after_time_point } : {}) });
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
  report({ type: 'add_source_time_points', project, time_points: newIds, after_time_point });
  // The pre-graph on the new part only, with the form as its context block (absent context: prompts unchanged).
  const pg = await preGraph({ client, project, report, record, signal, stage2Mode: 'binding', scope: new Set(newIds), context, ...(pregraphConfig ? { config: pregraphConfig } : {}), ...(run ? { run } : {}) });
  let inbox = null, relation_notes = [];
  if (loop) {
    inbox = await loop.inbox({ kind: 'source', text, ...(name ? { name } : {}), time_points: newIds });
    for (const r of form?.relations ?? []) relation_notes.push(await loop.inbox({ kind: 'note', text: relationNote(r) }));
  }
  return { project, new_time_points: newIds, after_time_point, status: pg.status, done: pg.done, mvg: pg.mvg, context_sent: Boolean(context), inbox, relation_notes };
}

/** One form relation as the note the mesh's postman routes (the form's words, nothing added). */
export const relationNote = r => `Relation from the placed source: ${r.kind} ${r.to_node_id}. ${r.why ?? ''}`.trim();

/**
 * The form as the pre-graph's context block: plain lines. Formatting only: each field of the form is written as the model gave it.
 * Null when the form holds nothing.
 */
export function contextOf(form) {
  if (!form || typeof form !== 'object') return null;
  const lines = [];
  if (form.after_time_point !== undefined || form.reason) lines.push(`Placement: after ${form.after_time_point ?? 'the opening'}. ${form.reason ?? ''}`.trim());
  for (const e of form.evidence ?? []) lines.push(`Evidence: ${e.time_point ?? '-'} "${e.quote ?? ''}"`);
  for (const w of form.who ?? []) lines.push(`Who: ${w.mention} -> ${w.node_id} (${w.why ?? ''})`);
  (form.per_new_time_point ?? []).forEach((p, i) => lines.push(`New time point ${i + 1}: place ${p.place ?? 'open'}; time of day ${p.time_of_day ?? 'open'}`));
  for (const r of form.relations ?? []) lines.push(`Relation: ${r.kind} ${r.to_node_id} (${r.why ?? ''})`);
  return lines.length ? lines.join('\n') : null;
}

/** The read tools (OpenAI function-tool shape). Kept for the placement bench (V3, which used them); the production suggest passes no tools. */
export const READ_TOOLS = [
  { type: 'function', function: { name: 'story_atom_find', description: 'Search the graph: query matches id, name or description; filter by kind, level (1-6) or a time point range (from and to are time point ids). Returns the verbatim source slices of the time points it touches.',
    parameters: { type: 'object', properties: { query: { type: 'string', maxLength: 300 }, kind: { type: 'string', maxLength: 60 }, level: { type: 'string', maxLength: 60 }, from: { type: 'string' }, to: { type: 'string' } }, additionalProperties: false } } },
  { type: 'function', function: { name: 'story_atom_node', description: 'Read one node: its fields, born_from parents, children, notes and versions, and its verbatim source slices.',
    parameters: { type: 'object', properties: { node: { type: 'string', minLength: 1, maxLength: 200 } }, required: ['node'], additionalProperties: false } } },
  { type: 'function', function: { name: 'story_atom_window', description: 'Read the time points from..to (time point ids; at most 96 time points in one call) with verbatim text, their time point fields and the nodes touching them.',
    parameters: { type: 'object', properties: { from: { type: 'string' }, to: { type: 'string' } }, required: ['from', 'to'], additionalProperties: false } } },
  { type: 'function', function: { name: 'story_atom_source', description: 'The verbatim 25-word source slices for the given time point ids (at most 96).',
    parameters: { type: 'object', properties: { time_points: { type: 'array', items: { type: 'string' }, maxItems: 96 } }, required: ['time_points'], additionalProperties: false } } },
];

/**
 * The form out of the model's reply: the one JSON object it was asked to reply with. Parsing only; the content is not checked.
 */
export function formOf(text) {
  const raw = String(text ?? '').trim();
  try { return JSON.parse(raw); } catch { /* fall through to the outermost object */ }
  const a = raw.indexOf('{'), b = raw.lastIndexOf('}');
  if (a >= 0 && b > a) { try { return JSON.parse(raw.slice(a, b + 1)); } catch { /* unreadable below */ } }
  throw Object.assign(new Error('form_unreadable'), { code: 'form_unreadable', reply: raw.slice(0, 500) });
}

/**
 * The placement suggestion (correction.wadd.6, V2): ONE model call, no tools. The input is built the way the bench V2 was: the
 * timeline index (every time point: id, place, time of day, cast, summary) and the new text. Structured output: the placement form.
 * Nothing is written. `callModel` is the provider call (studio/pregraph.mjs callModel); `config` the provider config.
 * Returns { project, form, stats }: stats counts the model calls, the index windows read, the index lines, the tokens and the wall time.
 */
export async function suggestPlacement({ client, project, text, config = PREGRAPH_CONFIG, callModel = defaultCallModel, record = async () => {}, signal, effort = 'high' }) {
  if (!client || typeof client.call !== 'function') throw invalid();
  if (typeof project !== 'string' || !project) throw invalid();
  if (typeof text !== 'string' || !text.trim()) throw invalid();
  if (config.provider !== 'openai') throw Object.assign(new Error('agent_needs_openai_provider'), { code: 'provider_unavailable' });
  if (signal?.aborted) throw stopped();
  const started = Date.now();
  const index = await timelineIndex(client, project);
  const model = config.repairModel;
  const user = `TIMELINE (number | place | time of day | cast | summary; the new text is not in it)\n${index.lines.join('\n')}\n\nNEW TEXT (the added part only):\n${text}`;
  const messages = [{ role: 'system', content: AGENT_PROMPT }, { role: 'user', content: user }];
  const reply = await callModel({ model, messages, responseFormat: PLACEMENT_RESPONSE_FORMAT, effort, config, signal, callType: 'add_source_suggest' });
  record({ stage: 'add_source_suggest', model, input: reply.input, output: reply.output, cached: reply.cached, reasoning: reply.reasoning });
  return { project, form: formOf(reply.text), stats: { model_calls: 1, tool_calls: {}, index_windows: index.windows, index_lines: index.count, input_tokens: reply.input ?? null, output_tokens: reply.output ?? null, reasoning_tokens: reply.reasoning ?? null, agent_ms: Date.now() - started } };
}

/**
 * The placement the person confirms (directive 70b, correction.wadd.5 C2). `confirmed_after` absent: nothing is written, the result
 * is { status: 'needs placement confirmation', suggested, placement_written: false }. Given (a time point): Story Atom inserts the
 * source after exactly that time point; the user's value is used even if it differs from the suggestion. null (before the first time
 * point) has no insert in Story Atom and is refused as 'opening_placement_unsupported'. An unknown time point is refused first.
 */
export async function submitPlacement({ client, project, text, name, loop = null, form = null, confirmed_after, report = () => {}, record = async () => {}, signal, poll, pregraphConfig, run }) {
  if (!client || typeof client.call !== 'function') throw invalid();
  if (typeof project !== 'string' || !project) throw invalid();
  if (typeof text !== 'string' || !text.trim()) throw invalid();
  const suggested = form?.after_time_point ?? null;
  if (confirmed_after === undefined) return { status: 'needs placement confirmation', suggested: form ?? null, placement_written: false, new_time_points: [] };
  if (confirmed_after === null) throw Object.assign(new Error('opening_placement_unsupported'), { code: 'opening_placement_unsupported' });
  if (typeof confirmed_after !== 'string' || !confirmed_after) throw invalid();
  const tps = await timePointsOf(client, project);
  if (!tps.some(t => t.id === confirmed_after)) throw Object.assign(new Error('unknown_time_point'), { code: 'unknown_time_point', confirmed_after });
  const result = await addSource({ client, project, text, name, after_time_point: confirmed_after, context: contextOf(form), form, loop, report, record, signal, poll, pregraphConfig, run });
  return { ...result, placement: { confirmed_after, suggested, differs_from_suggestion: suggested !== null && suggested !== confirmed_after, form } };
}
