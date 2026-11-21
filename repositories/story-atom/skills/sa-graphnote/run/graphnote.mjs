// sa-graphnote execution: graph notes behind Story Atom's own tools (skills/sa-graphnote/SKILL.md).
//   writeNote         - path (a), direct write: the caller's forms and note land through story_atom_change, exactly as given
//   startInboxItem    - path (b), inbox handoff: Postman (LLM) splits the item per level, each level specialist (LLM) writes
//   startInvestigation - the investigator (LLM), launched by the watcher for one flagged node; an attach becomes a
//                        correction in the inbox (never a direct write)
// The caller picks the path. Nothing here checks, filters or corrects a model answer: what the model returns is written as
// it returns it (Rule-No-Code-Checks); code only moves the answer into Story Atom's forms.
import { readFileSync } from 'node:fs';
import { CONFIG, callModel, answerOf } from '../../../service/sa/hybrid/model-governor.mjs';
import { loadDefs, schemaBlock, rosterBlock, tieredCall, tier1Text } from '../../../service/sa/shared/schema.mjs';
import { changeGraph } from '../../../service/sa/pass.mjs';
import { readGraph } from '../../../service/sa/reads.mjs';
import { startBackgroundRun } from '../../../service/sa/runs.mjs';
import { kindFromId } from '../../../service/sa/level_dag.mjs';
import { POSTMAN_FORMAT, SPECIALIST_FORMAT, INVESTIGATOR_FORMAT, GRAPH_NOTE_SCHEMA_VERSION } from './schema.mjs';

const prompt = name => readFileSync(new URL(`./prompts/${name}.md`, import.meta.url), 'utf8').replace(/\r\n/g, '\n').trim();
const LEVEL_NAMES = { 1: 'Root Atoms', 2: 'Story Foundations', 3: 'World and Events', 4: 'Entities and Narratives', 5: 'Narrative Development', 6: 'Expression' };
const arr = v => (Array.isArray(v) ? v : []);
const kindsOfLevel = (defs, level) => Object.keys(defs.kinds).filter(k => defs.kinds[k].level === level);
const levelMap = defs => 'LEVELS: ' + Object.keys(LEVEL_NAMES).map(n => `${n} ${LEVEL_NAMES[n]}: ${kindsOfLevel(defs, Number(n)).join(', ')}`).join(' | ');
const noteLineOf = (note, origin) => `graph_note (${note.kind}, ${origin.surface}${origin.request_id ? ' ' + origin.request_id : ''}): ${note.text}`;

async function ask(config, { callType, tier1, tier2 = '', body, format }) {
  const { out } = await tieredCall(config.callModel ?? callModel, { callType, tier1, tier2, tier3: JSON.stringify(body), format,
    model: config.repairModel, effort: config.graphNoteEffort ?? 'low', maxTokens: config.repairMaxTokens, config });
  return answerOf(out.text);
}

// ---------------------------------------------------------------- path (a): direct write
/** The caller's forms, plus the note as a notes line on every node it is about; with neither, Story Atom keeps the note as a loose node. */
export async function writeNote(store, user, { project_id, note, forms = {}, origin }) {
  const line = noteLineOf(note, origin);
  const all = { ...(forms && typeof forms === 'object' && !Array.isArray(forms) ? forms : {}) };
  const about = arr(note.about);
  const tps = arr(note.time_points);
  for (const node of about) (all[kindFromId(node) ?? 'graph_note'] ??= []).push({ node, notes: line, ...(tps.length ? { time_points: tps } : {}) });
  if (!about.length && !Object.keys(all).length) all.graph_note = [{ name: note.text.slice(0, 60), notes: line, ...(tps.length ? { time_points: tps } : {}) }];
  const result = await changeGraph(store, { project_id, forms: all, written_by: user });
  return { path: 'direct', schema_version: GRAPH_NOTE_SCHEMA_VERSION, project_id, request_id: origin.request_id ?? null, ...result, changed: result.written > 0 };
}

// ---------------------------------------------------------------- path (b): inbox, Postman, level specialists
const pairsToObject = list => Object.fromEntries(arr(list).map(p => [p.name, p.value]));

/** A specialist answer as Story Atom forms, entry for entry (unknown keys land in notes on Story Atom's side). */
export function specialistForms(answer) {
  const forms = {};
  const push = (kind, entry) => (forms[kind] ??= []).push(entry);
  for (const { kind, fields, item, ...rest } of arr(answer?.add)) push(kind, { ...rest, ...pairsToObject(fields) });
  for (const { node, add_description, add_born_from, fields, set_fields, set_description, item, ...rest } of arr(answer?.update)) {
    push(kindFromId(node) ?? 'graph_note', { node, ...rest, ...(add_description ? { notes: add_description } : {}), ...(arr(add_born_from).length ? { born_from: add_born_from } : {}),
      ...(set_description != null ? { description: set_description } : {}), ...pairsToObject(fields), ...pairsToObject(set_fields) });
  }
  for (const link of arr(answer?.links)) push('semantic_relation', link);
  return forms;
}

async function runSpecialist({ store, user, project_id, defs, config, level, items, graph }) {
  const kinds = kindsOfLevel(defs, level);
  const tier1 = tier1Text({ schema: schemaBlock(defs, { title: `STORY ATOM SCHEMA - LEVEL ${level}`, kinds }),
    prompt: prompt('specialist').replaceAll('{{LEVEL}}', String(level)).replaceAll('{{LEVEL_NAME}}', LEVEL_NAMES[level]) + '\n' + levelMap(defs), format: SPECIALIST_FORMAT });
  const aboutIds = new Set(items.flatMap(i => arr(i.about)));
  const about_nodes = graph.nodes.filter(n => aboutIds.has(n.id));
  const tpIds = new Set([...about_nodes.flatMap(n => arr(n.time_points)), ...items.flatMap(i => arr(i.time_points))]);
  const body = { items, about_nodes, neighbours: graph.nodes.filter(n => arr(graph.parents[n.id]).some(p => aboutIds.has(p)) || about_nodes.some(a => arr(graph.parents[a.id]).includes(n.id))),
    level_nodes_named: graph.nodes.filter(n => kinds.includes(n.kind) && items.some(i => String(i.fragment).toLowerCase().includes(String(n.name ?? '').toLowerCase()) && n.name)),
    time_points: graph.time_points.filter(t => tpIds.has(t.id)) };
  const answer = await ask(config, { callType: `graph_note_L${level}`, tier1, tier2: rosterBlock(graph.nodes, { defs }), body, format: SPECIALIST_FORMAT });
  const forms = specialistForms(answer);
  const write = Object.keys(forms).length ? await changeGraph(store, { project_id, forms, written_by: user }) : { written: 0, rejected: [], rejected_kinds: [] };
  return { level, written: write.written, rejected: write.rejected, receipts: arr(answer.receipts), bounce: arr(answer.bounce), notes: answer.notes ?? '' };
}

/** One inbox item through Postman and the level specialists. Returns the receipt stored on the run. */
export async function processInboxItem({ store, user, project_id, item, origin, config = CONFIG, itemId = 'inbox_1' }) {
  const defs = config.defs ?? await loadDefs();
  const graph = await readGraph(store, project_id);
  const tier2 = rosterBlock(graph.nodes, { defs });
  const postbox = [{ id: itemId, type: item.kind, text: item.text, about: arr(item.about), time_points: arr(item.time_points), ...(item.hint_level ? { hint_level: item.hint_level } : {}) }];
  const routed = await ask(config, { callType: 'graph_note_postman', tier1: tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - ALL SIX LEVELS' }), prompt: prompt('postman') + '\n' + levelMap(defs), format: POSTMAN_FORMAT }),
    tier2, body: { postbox }, format: POSTMAN_FORMAT });
  const deliveries = arr(routed.deliveries);
  const byLevel = new Map();
  for (const d of deliveries) {
    if (!byLevel.has(d.level)) byLevel.set(d.level, []);
    byLevel.get(d.level).push({ id: d.item, seq: 1, at: new Date().toISOString(), type: item.kind, fragment: d.fragment, about: arr(d.about), time_points: arr(item.time_points) });
  }
  const levels = [];
  for (const [level, items] of byLevel) levels.push(await runSpecialist({ store, user, project_id, defs, config, level, items, graph }));
  // A bounce goes once to the levels the specialist named (bounced_before), as the specialist gave them.
  for (const b of levels.flatMap(l => l.bounce.map(x => ({ ...x, from: l.level })))) {
    for (const level of arr(b.levels)) {
      const items = [{ id: b.item, seq: 2, at: new Date().toISOString(), type: 'bounce', fragment: item.text, about: arr(item.about), time_points: arr(item.time_points), bounced_before: true, why: b.why, bounced_from: b.from }];
      levels.push({ ...(await runSpecialist({ store, user, project_id, defs, config, level, items, graph: await readGraph(store, project_id) })), bounce_of: b.from });
    }
  }
  return { path: 'inbox', schema_version: GRAPH_NOTE_SCHEMA_VERSION, project_id, item_id: itemId, request_id: origin?.request_id ?? null, origin: origin ?? null,
    deliveries, none: arr(routed.none), levels, written: levels.reduce((n, l) => n + l.written, 0), changed: levels.some(l => l.written > 0) };
}

export async function startInboxItem(store, user, { project_id, item, origin }, { config = CONFIG } = {}) {
  const run = await startBackgroundRun(store, { project_id, kind: 'graph_note_inbox',
    work: async ({ run: id }) => processInboxItem({ store, user, project_id, item, origin, config, itemId: id }) });
  return { path: 'inbox', schema_version: GRAPH_NOTE_SCHEMA_VERSION, project_id, inbox_id: run.run, ...run, status: 'queued', request_id: origin.request_id ?? null,
    poll: 'story_atom_run {run}: result is the receipt (deliveries per level, what each level wrote, changed).' };
}

// ---------------------------------------------------------------- investigator (LLM check, launched by the watcher)
export async function investigate({ store, user, project_id, node, config = CONFIG }) {
  const defs = config.defs ?? await loadDefs();
  const graph = await readGraph(store, project_id);
  const flag = graph.nodes.find(n => n.id === node);
  if (!flag) throw new Error('NO_SUCH_NODE');
  const order = new Map(graph.time_points.map((t, i) => [t.id, i]));
  const near = new Set(arr(flag.time_points).flatMap(id => { const i = order.get(id); return i == null ? [] : [i - 1, i, i + 1]; }).filter(i => i >= 0 && i < graph.time_points.length).map(i => graph.time_points[i].id));
  const windows = graph.time_points.filter(t => near.has(t.id)).map(t => `[${t.id}] ${t.text}`);
  const related = graph.nodes.filter(n => n.id !== flag.id && arr(n.time_points).some(t => near.has(t)))
    .slice(0, 40).map(n => ({ id: n.id, kind: n.kind, name: n.name, description: n.description, notes: n.fields?.notes ?? '', shared: arr(n.time_points).filter(t => near.has(t)) }));
  const body = { flag: { id: flag.id, kind: flag.kind, name: flag.name, description: flag.description, notes: flag.fields?.notes ?? '', time_points: flag.time_points }, windows, related, versions: {}, user_notes: [] };
  const verdict = await ask(config, { callType: 'investigator', tier1: tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - ALL SIX LEVELS' }), prompt: prompt('investigator'), format: INVESTIGATOR_FORMAT }),
    body, format: INVESTIGATOR_FORMAT });
  let correction = null;
  if (verdict.decision === 'attach') {
    const text = `Investigator: ${flag.id} ${verdict.relation} ${verdict.target_id}. ${verdict.reason} Evidence: ` +
      arr(verdict.evidence_chain).map(e => `[${e.time_point}] "${e.quote}" (${e.step})`).join(' ');
    correction = await startInboxItem(store, user, { project_id, item: { text, kind: 'correction', about: [flag.id, verdict.target_id].filter(Boolean), time_points: flag.time_points, hint_level: flag.level },
      origin: { surface: 'sa_graphnote_investigator', request_id: flag.id } }, { config });
  }
  return { node: flag.id, ...verdict, correction_run: correction?.run ?? null };
}

export async function startInvestigation(store, user, { project_id, node }, { config = CONFIG } = {}) {
  return startBackgroundRun(store, { project_id, kind: 'graph_note_investigation', work: async () => investigate({ store, user, project_id, node, config }) });
}
