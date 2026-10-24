// Graph Note loop: after the minimum viable graph (Time Graph + Graph Binding) exists, grows the Story Atom graph one schema
// level at a time (1 Root Atoms .. 6 Expression), strictly in order and never two levels at once. One loop per project,
// async: the caller is never blocked. Conversation notes and added source arrive through inbox(); they are triaged at the
// next level boundary and the levels they touch are re-queued AHEAD of the rest. State is a JSON file, so a restart resumes.
// Append only: the loop never sends node_retire and never deletes, renames or rewrites anything.
import { readFile, writeFile, mkdir, rename } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { answerOf } from '../pregraph.mjs';
import { answerStage } from '../answers-log.mjs';
import { countTokens } from '../windows.mjs';
import { loadDefs, schemaBlock, rosterBlock, tieredCall, usageFields, S, idField, fieldSchema, ENUM_BUDGET, renderShape, newVsReused, nameKey, loadPrompt, tier1Text,
  prepareWrite, sendDeferredNotes, deferredForms, kindFieldNames } from './schema.mjs';

export const LEVEL_NAMES = { 1: 'Root Atoms', 2: 'Story Foundations', 3: 'World and Events', 4: 'Entities and Narratives', 5: 'Narrative Development', 6: 'Expression' };
export const RELATIONS = ['done_by', 'involves', 'held_by', 'positioned_at', 'spoken_by'];
export const PART_SIZE = 120;
const TIMES_OF_DAY = ['dawn', 'morning', 'midday', 'afternoon', 'late_afternoon', 'dusk', 'evening', 'night'];
const PLACE_KINDS = ['characters', 'locations', 'props', 'wardrobe'];
const RESERVED = new Set(['name', 'description', 'born_from', 'time_points', 'confidence', 'id', 'node', 'expected_version', 'kind', 'inferred', 'based_on']);
const DEFAULT_SA_ROOT = fileURLToPath(new URL('../../../wt-sa', import.meta.url));

const PLACE_KIND_LIST = PLACE_KINDS;
const INBOX_KINDS = ['characters', 'locations', 'props', 'wardrobe', 'dialogue', 'action', 'time_of_day'];
const INBOX_RELATIONS = ['spoken_by', 'done_by'];

const arr = v => Array.isArray(v) ? v : [];
const str = v => typeof v === 'string' ? v : '';
const norm = s => String(s ?? '').toLowerCase().replace(/\s+/g, ' ').trim();
const uniq = list => [...new Set(list)];
const isEmpty = v => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length);
const sleep = ms => new Promise(r => setTimeout(r, ms));
export const inferredPrefix = (d, basedOn) => d.inferred === true ? '[inferred from: ' + arr(basedOn ?? d.based_on).map(String).join(', ') + '] ' : '';

// Fields every kind has; the rest of a kind's form fields are its own (Story Atom forms.mjs fieldsOf).
const LEVEL_FIELDS = new Set(['name', 'description', 'born_from', 'time_points', 'confidence', 'notes']);
const kindFields = (dag, kind) => dag?.fieldsOf ? Object.keys(dag.fieldsOf(kind)).filter(f => !LEVEL_FIELDS.has(f)) : null;

/**
 * "kind: description | parents: a, b | fields: x, y" for every kind of the level, plus the link rules. Seen live (Julie run 1):
 * without the real field names the model invented fields (anchors, known_by, palette) and Story Atom refused the whole entry.
 */
export function buildSchemaLines(levelDag, level) {
  const lines = Object.entries(levelDag?.kinds ?? {}).filter(([, k]) => k.level === level).map(([kind, k]) => {
    const f = kindFields(levelDag, kind);
    return `${kind}: ${k.description ?? ''} | parents: ${arr(k.born_from).join(', ') || 'none'}${f ? ' | fields: ' + (f.join(', ') || 'none beyond name, description, born_from, time_points') : ''}`;
  });
  if (levelDag?.rules) lines.push('LINKS (relation: source kind -> target kinds; a link\'s time_points must be time points of its source node): ' +
    Object.entries(levelDag.rules).map(([r, x]) => `${r}: ${arr(x.from).join('|')} -> ${arr(x.to).join('|')}`).join('; '));
  return lines.join('\n');
}
/** Story Atom's level DAG, read at runtime from the Story Atom checkout (STAGE2_SA_ROOT), with its form fields and link rules. */
export async function loadLevelDag(root = process.env.STAGE2_SA_ROOT || DEFAULT_SA_ROOT) {
  const dir = path.resolve(root);
  const dag = JSON.parse(await readFile(path.join(dir, 'config', 'level_dag.json'), 'utf8'));
  try {
    const [forms, sem] = await Promise.all([import(pathToFileURL(path.join(dir, 'service/sa/forms.mjs')).href), import(pathToFileURL(path.join(dir, 'service/sa/semantics.mjs')).href)]);
    dag.fieldsOf = forms.fieldsOf;
    dag.rules = Object.fromEntries(Object.entries(sem.SEMANTIC_RULES).filter(([r]) => RELATIONS.includes(r)));
  } catch { /* fields and rules are guidance; the loop still runs without them */ }
  return dag;
}
/**
 * Entry fields as a kind's form takes them: known fields kept; anything else the model wrote (an unknown field, a shared field
 * given inside `fields`, an internal _x field) is returned as text lines `field: value` for the node's notes. Only empty values
 * are left out. Returns {keep, extra: [line]}.
 */
export function fitFields(dag, kind, fields) {
  const allowed = kindFields(dag, kind), keep = {}, extra = [];
  for (const [k, v] of Object.entries(fields && typeof fields === 'object' ? fields : {})) {
    if (isEmpty(v)) continue;
    if (!RESERVED.has(k) && !k.startsWith('_') && (!allowed || allowed.includes(k))) keep[k] = v;
    else extra.push(k.replace(/_/g, ' ') + ': ' + (typeof v === 'string' ? v : JSON.stringify(v)));
  }
  return { keep, extra };
}
const joinNotes = (...parts) => parts.flat().filter(x => typeof x === 'string' && x.trim()).join('\n');
// Content with no node to attach to (an update of a node that is not there, a link with no node at either end, an unplaced
// placement): a note-only information node carrying the text as given (L4 owns information). Labelled, never silent.
export const infoForm = text => ({ name: ('graph note (unplaced): ' + String(text).replace(/\s+/g, ' ')).slice(0, 120), notes: String(text) });
const asT = v => typeof v === 'string' ? v : JSON.stringify(v);
// A placement's words as text lines (cast, locations, props, dialogue, action, time of day); the raw placement when it has none.
const placementLines = p => {
  const lines = [...arr(p?.characters).map(x => 'cast: ' + asT(x)), ...arr(p?.locations).map(x => 'location: ' + asT(x)), ...arr(p?.props).map(x => 'props: ' + asT(x)),
    ...arr(p?.dialogue).map(x => 'dialogue: ' + asT(x)), ...arr(p?.action).map(x => 'action: ' + asT(x))];
  if (p?.time_of_day) lines.push('time of day: ' + asT(p.time_of_day));
  return lines.length ? lines : [asT(p ?? null)];
};
export const unattachedText = x => x?.type === 'link' ? 'link with no node at either end: ' + asT(x.item) : 'update of ' + asT(x?.item?.node ?? null) + ' (no such node): ' + asT(x?.item);


// ---------------------------------------------------------------- level kinds, relations and answer forms (generated from Story Atom's defs)
export const levelKinds = (defs, L) => Object.entries(defs.kinds).filter(([, k]) => k.level === L).map(([k]) => k);
export const levelRelations = (defs, L) => {
  const ks = levelKinds(defs, L);
  return Object.entries(defs.rules).filter(([, x]) => arr(x.from).some(k => ks.includes(k))).map(([r]) => r);
};
function unionFields(defs, kinds) {
  const out = {};
  for (const k of kinds) for (const f of kindFieldNames(defs, k)) if (!out[f]) out[f] = fieldSchema(defs.fieldsOf(k)[f], { nullable: true });
  return out;
}
/** The level answer form. ids = snapshot ids (id fields become enums while within budget) or null (static: plain strings, for the Tier 1 text). */
export function levelFormat(defs, L, ids = null) {
  const budget = { left: ENUM_BUDGET }, kinds = levelKinds(defs, L), rels = levelRelations(defs, L);
  const id = d => ids ? idField(ids, d, budget) : S.str(d);
  const idList = d => S.arr(ids ? idField(ids, undefined, budget) : S.str(), d);
  const fields = () => S.obj(unionFields(defs, kinds), 'only the own fields listed for the kind in the schema; null for the others');
  const node = id('existing node id');
  const target = id('existing target node id');
  const linkNode = id('source node id');
  return S.obj({
    add: S.arr(S.obj({
      kind: S.enum(kinds, 'one of the kinds of this level'), name: S.str('node name as the source writes it'), description: S.str('what this node is, from the evidence'),
      time_points: S.arr(S.str(), 'time point ids'), born_from: S.arr(S.str(), 'existing node ids, or names of nodes added earlier in this reply'),
      fields: fields(), inferred: S.bool('true when inferred, not stated'), based_on: S.arr(S.str(), 'node ids, time point ids, inbox ids'),
    })),
    update: S.arr(S.obj({
      node, add_description: S.nstr('one line to append'), add_born_from: idList('parent node ids to add'),
      fields: fields(), inferred: S.bool('true when inferred, not stated'), based_on: S.arr(S.str(), 'node ids, time point ids, inbox ids'),
    })),
    links: S.arr(S.obj({
      node: linkNode, relation: rels.length ? S.enum(rels, 'relation') : S.str('relation (none exists at this level; leave links empty)'), target,
      time_points: S.arr(S.str(), 'time point ids of the source node'), position: S.nstr('source wording, for positioned_at and spoken_by'),
      inferred: S.bool('true when inferred, not stated'), based_on: S.arr(S.str(), 'node ids, time point ids, inbox ids'),
    })),
    notes: S.str('one or two plain lines on what this level still lacks'),
  });
}
export function inboxFormat(defs, ids = null) {
  const budget = { left: ENUM_BUDGET };
  const idList = d => S.arr(ids ? idField(ids, undefined, budget) : S.str(), d);
  return S.obj({
    items: S.arr(S.obj({ inbox: S.str('inbox id'), levels: S.arr(S.int(), 'schema levels 1-6 it touches'), about: idList('existing node ids it is about'), why: S.str('one line') })),
    placements: S.arr(S.obj({
      time_point: S.str('new time point id'), characters: idList('existing character ids'), locations: idList('existing location ids'), props: idList('existing prop ids'),
      new_nodes: S.arr(S.obj({ kind: S.enum(PLACE_KIND_LIST, 'node kind'), name: S.str('as written') })),
      dialogue: S.arr(S.obj({ text: S.str('exact words'), speaker: ids ? idField(ids, 'speaker character id', budget, true) : S.nstr('speaker character id'), off_screen: S.bool('speaker not seen') })),
      action: S.arr(S.obj({ text: S.str('what happens'), done_by: idList('doer ids') })),
      time_of_day: S.enum(defs.timeOfDay, 'time of day', true), inferred: S.bool('true when inferred, not stated'), based_on: S.arr(S.str(), 'node ids, time point ids'),
    })),
  });
}
/** Tier 1 text of one level call type: schema block first, then the instructions, then the answer form. Byte-identical for the same defs. */
export function levelTier1(defs, L) {
  const prompt = loadPrompt('graph_note_level').replaceAll('{{LEVEL}}', String(L)).replaceAll('{{LEVEL_NAME}}', LEVEL_NAMES[L]);
  return tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - LEVEL ' + L, kinds: levelKinds(defs, L), relations: levelRelations(defs, L) }), prompt, format: levelFormat(defs, L) });
}
export function inboxTier1(defs) {
  return tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - INBOX', kinds: INBOX_KINDS.filter(k => defs.kinds[k]), relations: INBOX_RELATIONS }),
    prompt: loadPrompt('graph_note_inbox'), format: inboxFormat(defs) });
}
/** {graph_note_L1 .. graph_note_L6, graph_note_inbox: tier 1 text}. */
export function graphNoteTier1s(defs) {
  const out = {};
  for (let L = 1; L <= 6; L++) out['graph_note_L' + L] = levelTier1(defs, L);
  out.graph_note_inbox = inboxTier1(defs);
  return out;
}

export function indexOf(graph) {
  const byId = new Map(), byKindName = new Map(), byName = new Map();
  for (const n of arr(graph?.nodes)) {
    byId.set(n.id, n);
    byKindName.set(n.kind + '|' + norm(n.name), n);
    const k = norm(n.name);
    byName.set(k, byName.has(k) ? null : n); // null = ambiguous
  }
  return { byId, byKindName, byName };
}
export const resolveNode = (ix, ref) => ix.byId.get(ref) ?? ix.byName.get(norm(ref)) ?? null;

/**
 * A model decision as Story Atom writes, against the graph as read: new nodes by kind (forms), updates (raw, merged later
 * against fresh versions) and links (raw, resolved later). A "new" node whose name already exists in its kind becomes an update.
 * NOTHING is dropped: a second add of a name written earlier in the reply rides as text in that node's notes; fields that do not fit,
 * unknown time points and unresolved parents are left to repairForms (shape) which sends them as notes; items with no node to attach
 * to (an update for a node that does not exist, a link without ends) are returned in `unattached` for the record. A nameless add or an add of an
 * unknown kind is sent as a note-only entry (all its fields as `field: value` lines).
 * Identity (differently named personas) is applied when the forms are written (prepareWrite), so `identity` is 0 here.
 */
export function toForms(decision, graph, { kinds, dag, relations } = {}) {
  const d = decision && typeof decision === 'object' ? decision : {};
  const ix = indexOf(graph);
  const forms = {}, updates = [], links = [], skipped = { add: 0, update: 0, link: 0 }, unattached = [];
  let inferred = 0, added = 0;
  const earlier = new Map(); // normalised name of a node added earlier in this reply -> its entry
  const validKind = kind => dag?.kinds ? !!dag.kinds[kind] : (kinds ? kinds.has(kind) : !!kind);
  for (const a of arr(d.add)) {
    const kind = str(a?.kind), name = str(a?.name).trim();
    if (!name || !validKind(kind)) {
      // no name, or a kind Story Atom does not have: still sent, every field as a `field: value` line in notes (Story Atom keeps an unknown kind as a free-text node)
      const lines = Object.entries(a && typeof a === 'object' ? a : {}).filter(([k, v]) => k !== 'kind' && !isEmpty(v)).map(([k, v]) => k + ': ' + (typeof v === 'string' ? v : JSON.stringify(v)));
      const label = name || str(a?.description).trim().slice(0, 80) || (kind ? kind + ' (unnamed)' : 'unnamed note');
      (forms[kind || 'information'] ||= []).push({ name: label, notes: lines.join('\n') });
      continue;
    }
    if (a.inferred === true) inferred++;
    const dup = ix.byKindName.get(kind + '|' + norm(name));
    if (dup) { updates.push({ node: dup.id, add_description: str(a.description), add_born_from: arr(a.born_from), fields: a.fields, inferred: a.inferred, based_on: a.based_on, converted: true }); continue; }
    const first = earlier.get(kind + '|' + norm(name));
    if (first) {   // the same name twice in one reply: the second one's words are kept as text on the first
      const { keep: kept2, extra } = fitFields(dag, kind, a.fields), more = [...extra, ...Object.entries(kept2).map(([k, v]) => k.replace(/_/g, " ") + ": " + (typeof v === "string" ? v : JSON.stringify(v)))];
      first.notes = joinNotes(first.notes, 'Also written: ' + (inferredPrefix(a) + str(a.description)).trim(), more);
      continue;
    }
    const { keep, extra } = fitFields(dag, kind, a.fields);
    // a non-string parent is written as its text: it resolves to a node, or lands as a notes line when it does not
    const entry = { name, description: inferredPrefix(a) + str(a.description), time_points: arr(a.time_points), born_from: arr(a.born_from).map(x => typeof x === 'string' ? x : JSON.stringify(x)) };
    const notes = joinNotes(extra);
    if (notes) entry.notes = notes;
    if (a.inferred === true) entry.confidence = 0.5;
    else if (typeof a.confidence === 'number' && a.confidence >= 0 && a.confidence <= 1) entry.confidence = a.confidence;
    Object.assign(entry, keep);
    (forms[kind] ||= []).push(entry);
    earlier.set(kind + '|' + norm(name), entry);
    added++;
  }
  for (const u of arr(d.update)) {
    const node = ix.byId.get(str(u?.node)) ?? ix.byName.get(norm(u?.node)) ?? null;
    if (!node) { unattached.push({ type: 'update', item: u }); continue; }
    if (u.inferred === true) inferred++;
    updates.push({ ...u, node: node.id });
  }
  for (const l of arr(d.links)) {
    if (!str(l?.node) || !str(l?.target) || !str(l?.relation)) { unattached.push({ type: 'link', item: l }); continue; }
    if (l.inferred === true) inferred++;
    links.push({ node: l.node, relation: l.relation, target: l.target, time_points: arr(l.time_points), position: l.position, inferred: l.inferred === true });
  }
  return { forms, updates, links, skipped, inferred, added, identity: 0, unattached };
}

/**
 * Append-only update entry for a node as read ({id, version, description, fields, born_from}): the description gets the new
 * line appended, born_from is unioned, fields are filled where empty and list fields unioned. Whatever does not fit goes as text
 * to the node's notes (an unknown field, a value for a field that already holds another, a parent that is not a node, a
 * differently named persona). No identity gate in code (directive 69): a model link between personas is written as the model gave it.
 * null when nothing changes.
 */
export function mergeUpdate(existing, update, valid = null, dag = null, { nameOf = null, counts = null } = {}) {
  const entry = { node: existing.id, expected_version: existing.version };
  let changed = false;
  const lines = [];
  const { keep, extra } = fitFields(dag, existing.kind, update.fields);
  lines.push(...extra);
  const add = str(update.add_description).trim();
  if (add) {
    const text = inferredPrefix(update) + add, have = str(existing.description);
    if (!have.includes(add)) { entry.description = have ? have + ' ' + text : text; changed = true; }
  }
  const have = arr(existing.born_from);
  const more = [];
  for (const raw of arr(update.add_born_from)) {
    const x = typeof raw === 'string' ? raw : JSON.stringify(raw);   // a non-string parent is written as its text (resolves, or lands as a notes line)
    if (x === existing.id) continue;   // itself: nothing to say
    const p = nameOf?.(x);
    if (valid && !valid.has(x)) { lines.push('born_from: ' + x); continue; }
    // no identity gate here (directive 69): whether two differently named personas are one identity is a prompt rule, the model's link is written
    more.push(x);
  }
  const union = uniq([...have, ...more]);
  if (union.length > have.length) { entry.born_from = union; changed = true; }
  for (const [k, v] of Object.entries(keep)) {
    const ev = existing.fields?.[k];
    if (Array.isArray(v)) {
      const base = Array.isArray(ev) ? ev : isEmpty(ev) ? [] : [ev];
      const u = uniq([...base, ...v]);
      if (u.length > base.length) { entry[k] = u; changed = true; }
    } else if (isEmpty(ev)) { entry[k] = v; changed = true; }
    else if (JSON.stringify(ev) !== JSON.stringify(v)) { entry[k] = v; changed = true; lines.push(k.replace(/_/g, ' ') + ' (replaced, previous value): ' + (typeof ev === 'string' ? ev : JSON.stringify(ev))); }   // latest wins: the new value is written, the old one stays as text
  }
  if (lines.length) { entry.notes = lines.join('\n'); changed = true; if (counts) counts.notes = (counts.notes ?? 0) + lines.length; }
  return changed ? entry : null;
}

/**
 * Semantic entries for raw links against a fresh graph. Nothing is dropped: a link whose target (or source) is not a node, that
 * points at its own node, or whose source has no time points is returned as a notes line `<relation>: <target text>` on the source
 * node (or on the target, as the inverse, when only that one resolves); a link already in the graph is not written twice. A relation
 * Story Atom does not allow for the two kinds, and time points outside the source node, become notes when the forms are written
 * (prepareWrite). Returns {entries, skipped: 0, notes: [{node, line}], unattached: [link]}.
 */
export function linkEntries(links, graph, rules = null) {
  const ix = indexOf(graph);
  const have = new Set(arr(graph?.semantic).map(s => s.node + '|' + s.relation + '|' + s.target));
  const entries = [], notes = [], unattached = [];
  for (const l of links) {
    const src = resolveNode(ix, l.node), tgt = resolveNode(ix, l.target);
    if (!src) { if (tgt) notes.push({ node: tgt.id, line: `${l.relation} (inverse): ${str(l.node)}` }); else unattached.push(l); continue; }
    if (!tgt || src.id === tgt.id) { notes.push({ node: src.id, line: `${l.relation}: ${tgt ? tgt.name : str(l.target)}` }); continue; }
    if (have.has(src.id + '|' + l.relation + '|' + tgt.id)) continue;   // already in the graph
    const tps = arr(l.time_points).length ? arr(l.time_points) : arr(src.time_points);
    if (!tps.length) { notes.push({ node: src.id, line: `${l.relation}: ${tgt.name}` }); continue; }
    have.add(src.id + '|' + l.relation + '|' + tgt.id);
    entries.push({ node: src.id, expected_version: src.version, operation: 'add', relation: l.relation, target: tgt.id, time_points: tps,
      ...(typeof l.position === 'string' && l.position && ['positioned_at', 'spoken_by'].includes(l.relation) ? { position: l.position.slice(0, 500) } : {}) });
  }
  return { entries, skipped: 0, notes, unattached };
}

/** canonOf(id) for a graph read: follows character born_from to a character parent, else same_as, up to 10 steps. */
export function canonOfGraph(graph) {
  const byId = new Map(arr(graph?.nodes).map(n => [n.id, n]));
  return id => {
    let cur = id;
    for (let i = 0; i < 10; i++) {
      const n = byId.get(cur);
      if (!n) break;
      let next = n.kind === 'characters' ? arr(n.born_from).find(p => byId.get(p)?.kind === 'characters') : null;
      next ??= arr(graph.semantic).find(x => x.node === cur && x.relation === 'same_as')?.target;
      if (!next || next === cur || !byId.has(next)) break;
      cur = next;
    }
    return cur;
  };
}
/** The other node of a persona kept distinct (mergeUpdate counts.deferred): its notes line rides on its own update entry in upd. */
export function attachDeferred(upd, counts, ix, stats) {
  for (const d of counts.deferred ?? []) {
    const node = ix.byId.get(d.node);
    if (!node) continue;
    let entry = upd.find(e => e.node === d.node);
    if (!entry) { entry = { node: d.node, expected_version: node.version }; upd.push(entry); }
    entry.notes = [entry.notes, d.line].filter(Boolean).join('\n'); stats.notes_written++;
  }
}

/** JSON state in <dir>/<project>.json, written atomically. */
export function fileStateStore(dir, project) {
  const file = path.join(dir, project + '.json');
  return {
    file,
    async load() { try { return JSON.parse(await readFile(file, 'utf8')); } catch { return null; } },
    async save(state) { await mkdir(dir, { recursive: true }); const tmp = file + '.tmp'; await writeFile(tmp, JSON.stringify(state, null, 1), 'utf8'); await rename(tmp, file); },
  };
}

const freshState = project => ({ project, started: false, queue: [], inbox: [], inbox_seq: 0, completed: [], failed: [], current: null, runs: 0, last_error: null });

/**
 * What the sequential loop and the parallel mesh (graph-note-mesh.mjs) share: Story Atom access (graph read, one change with
 * repair + prevalidate, links, added source) and the model ask with its retries. Subclasses set project, client, ask, config,
 * record, report, signal, defs. ctx = {stage, level, stats} of the write (the loop keeps one in this._ctx; the mesh passes one
 * per level batch because its levels run in parallel).
 */
export class GraphNoteBase {
  _emit(event, extra = {}) { try { this.report({ type: 'graph_note', event, ...extra }); } catch { /* reporting never blocks */ } }
  _stopped() { return this.signal?.aborted === true; }

  // ---------------------------------------------------------------- Story Atom access
  async _call(name, args) {
    const reply = await this.client.call(name, { project_id: this.project, ...args });
    if (reply?.isError) throw new Error(name + ': ' + (reply?.content?.map?.(c => c.text).join(' ') || 'error').slice(0, 400));
    return reply?.structuredContent ?? {};
  }
  async _graph() {
    const g = await this._call('story_atom_graph', {});
    const parents = g.parents ?? {};
    return { time_points: arr(g.time_points), nodes: arr(g.nodes).map(n => ({ ...n, born_from: arr(parents[n.id]) })), parents, semantic: arr(g.semantic), counts: g.counts ?? {} };
  }
  /**
   * One story_atom_change; node_retire is never sent. The forms are repaired (shape only) and checked against the graph for
   * information (Story Atom's own checks), then EVERYTHING is sent: nothing is skipped or filtered here. What does not fit a field is
   * text in the node's notes; notes for nodes that have no entry in this write follow in their own change.
   * graph: a read taken after the last write (reused), else it is read here. Returns {written, rejected, notes_written}.
   */
  async _change(forms, graph = null, ctx = this._ctx) {
    if ('node_retire' in forms) throw new Error('node_retire is never sent');
    const count = f => Object.values(f).reduce((n, l) => n + arr(l).length, 0);
    const total = count(forms);
    if (!total) return { written: 0, rejected: 0, notes_written: 0 };
    const defs = await this._dag();
    const read = graph ?? await this._graph();
    const prep = prepareWrite(defs, read, forms, { label: 'Graph Note' });
    const kept = count(prep.forms);
    const { stage, level, stats } = ctx ?? {};
    if (stats) {
      stats.identity = (stats.identity ?? 0) + prep.identity.length;
      stats.notes_written = (stats.notes_written ?? 0) + prep.notes_written;
      if (prep.unattached.length) (stats.unattached ||= []).push(...prep.unattached);
    }
    try {
      await this.record({ kind: 'prevalidate', stage, project: this.project, ...(level ? { level } : {}), sent: total, kept, skipped: 0, notes_written: prep.notes_written, reasons: prep.reasons, repairs: prep.repairs,
        advisory_count: prep.advisory.length, advisory_sample: prep.advisory.slice(0, 8), ...(prep.unattached.length ? { unattached: prep.unattached.slice(0, 20) } : {}) });
    } catch { /* recording never blocks */ }
    let written = 0, rejected = 0;
    if (kept) {
      const sc = await this._call('story_atom_change', { forms: prep.forms });
      written = Number(sc.written) || 0; rejected = arr(sc.rejected).length;
    }
    if (prep.deferred.length) {
      const d = await sendDeferredNotes(this.client, this.project, prep.deferred);
      written += d.written; rejected += d.rejected;
    }
    return { written, rejected, notes_written: prep.notes_written };
  }
  async _dag() { return this.defs ??= await loadDefs(); }

  /**
   * One tiered model call with its retries: once on a transport failure; and when reasoning spent the whole output budget with
   * no answer (live Julie L4: 32768/32768 reasoning), once more at the same effort with twice the budget (onSpent(res, maxTokens)
   * is awaited first). Returns {res, error, maxTokens, budgetRetry}; res null = no answer.
   */
  async _askModel(stage, { tier1, tier2, tier3, format }, { effort, onSpent = null, job = null } = {}) {
    const config = this.config;
    let res = null, error = '', maxTokens = config.repairMaxTokens, budgetRetry = false;
    for (let attempt = 1; attempt <= 2 && !res; attempt++) {
      try { res = await tieredCall(this.ask, { callType: stage, tier1, tier2, tier3, format, model: config.repairModel, effort, maxTokens, signal: this.signal, config, stage: answerStage(stage), job }); }
      catch (e) { error = String(e?.message ?? e); if (!e?.transport || this._stopped()) break; } // one retry, on transport failure only
    }
    const spent = o => o && !/\{/.test(String(o.text ?? '')) && Number(o.reasoning) > 0 && Number(o.reasoning) >= Number(o.output) * 0.98;
    if (spent(res?.out) && !this._stopped()) {
      if (onSpent) await onSpent(res, maxTokens);
      maxTokens = maxTokens * 2; budgetRetry = true; res = null;
      try { res = await tieredCall(this.ask, { callType: stage, tier1, tier2, tier3, format, model: config.repairModel, effort, maxTokens, signal: this.signal, config, stage: answerStage(stage), job }); }
      catch (e) { error = String(e?.message ?? e); }
    }
    return { res, error, maxTokens, budgetRetry };
  }

  _compact(n) {
    const tps = arr(n.time_points);
    return { id: n.id, kind: n.kind, name: n.name, description: str(n.description).slice(0, 200), time_points: { count: tps.length, first: tps[0] ?? null, last: tps[tps.length - 1] ?? null } };
  }
  _levelOf(defs, n) { return n.level ?? defs.kinds?.[n.kind]?.level; }

  /**
   * Writes raw links, one per source node per round, at most 8 rounds. Nothing is dropped: a link that does not fit a relation, or
   * is left over after the last round, becomes a notes line on its source node; a link with no node at either end is recorded in
   * stats.unattached and returned, so the caller can keep it (the mesh forwards it to L4). Returns the links with no node at either end.
   */
  async _writeLinks(links, stats, ctx = this._ctx) {
    let rest = links;
    const lines = [], unattachedLinks = [];
    for (let round = 0; rest.length && round < 8; round++) {
      const graph = await this._graph();
      const { entries, notes, unattached } = linkEntries(rest, graph, (await this._dag()).rules);
      if (round === 0) { lines.push(...notes); unattachedLinks.push(...unattached); if (unattached.length) (stats.unattached ||= []).push(...unattached.map(item => ({ type: 'link', item }))); }
      const now = [], later = [], seen = new Set();
      for (const e of entries) (seen.has(e.node) ? later : now).push(e), seen.add(e.node);
      if (!now.length) { rest = []; break; }
      const w = await this._change({ semantic_relation: now }, graph, ctx);
      stats.links += w.written; stats.rejected += w.rejected;
      rest = later.map(e => ({ node: e.node, relation: e.relation, target: e.target, time_points: e.time_points, position: e.position }));
    }
    for (const l of rest) lines.push({ node: l.node, line: `${l.relation}: ${str(l.target)}` });   // more links from one source than the 8 rounds allow: text on that node
    if (lines.length) {   // links that do not fit a relation: text on the source node, after the links (a level update moves the node's version)
      const graph = await this._graph();
      const forms = deferredForms(graph, lines);
      stats.notes_written = (stats.notes_written ?? 0) + lines.length;
      if (Object.keys(forms).length) { const w = await this._change(forms, graph, ctx); stats.rejected += w.rejected; }
    }
    return unattachedLinks;
  }

  async _addSource(it) {
    const before = await this._graph();
    const known = new Set(before.time_points.map(t => t.id));
    const res = await this._call('story_atom_add_source', { text: it.text });
    const tries = this.config.addSourceTries ?? 60, wait = this.config.addSourcePollMs ?? 2000, nap = this.config.sleep ?? sleep;
    if (res.run) {
      for (let i = 0; i < tries; i++) {
        const r = await this._call('story_atom_run', { run: res.run }).catch(() => ({}));
        if (r.done === true || (r.status && r.status !== 'running')) break;
        await nap(wait);
      }
    }
    let added = [];
    for (let i = 0; i < 3 && !added.length; i++) {
      added = (await this._graph()).time_points.filter(t => !known.has(t.id));
      if (!added.length) await nap(wait);
    }
    if (!added.length) throw new Error('add_source produced no new time points');
    it.time_points = added.map(t => t.id);
    return added;
  }
}

export class GraphNoteLoop extends GraphNoteBase {
  constructor({ project, client, ask, config = {}, record = async () => {}, report = () => {}, store, levelDag = null, defs = null, signal }) {
    super();
    Object.assign(this, { project, client, ask, config, record, report, store, signal });
    this.levelDag = levelDag;   // kept for compatibility; Story Atom's own definitions (defs) drive kinds, fields and relations
    this.defs = defs;
    this._snap = null;
    this._ctx = { stage: null, level: null, stats: null };
    this.state = freshState(project);
    this.running = false;
    this._saving = Promise.resolve();
    this.ready = this._load();
  }

  async _load() {
    const saved = await this.store?.load?.();
    if (saved && saved.project === this.project) {
      this.state = { ...freshState(this.project), ...saved };
      // a level that was running when the process died goes back to the front of the queue
      if (this.state.current) { this.state.queue.unshift(this.state.current); this.state.current = null; }
      this.state.queue.sort((a, b) => a.level - b.level);
    }
  }
  _save() {
    const snapshot = JSON.stringify(this.state);
    this._saving = this._saving.then(() => this.store?.save?.(JSON.parse(snapshot))).catch(() => undefined);
    return this._saving;
  }

  /** Starts (or resumes) the loop. Idempotent. Returns at once; the work runs in the background. */
  async start() {
    await this.ready;
    const s = this.state;
    if (!s.started) {
      s.started = true;
      for (let level = 1; level <= 6; level++) if (!s.queue.some(q => q.level === level)) s.queue.push({ level, reason: 'mvg_full_pass', inbox: [] });
      await this._save();
    } else {
      // A failed level with no later completion goes back on the queue (start() is the retry; completed levels never re-run).
      const lastDone = L => Math.max(0, ...s.completed.filter(c => c.level === L).map(c => Date.parse(c.at) || 0));
      const retry = [...new Set(s.failed.filter(f => (Date.parse(f.at) || 0) > lastDone(f.level)).map(f => f.level))]
        .filter(L => !s.queue.some(q => q.level === L) && s.current?.level !== L);
      if (retry.length) {
        for (const level of retry) s.queue.push({ level, reason: 'retry_failed', inbox: [] });
        s.queue.sort((a, b) => a.level - b.level);
        await this._save();
      }
    }
    this._kick();
    return this.status();
  }

  /** Adds a conversation note or added source; wakes the loop if idle. Returns the inbox id. */
  async inbox(item) {
    await this.ready;
    const kind = item?.kind === 'source' ? 'source' : item?.kind === 'note' ? 'note' : null;
    const text = str(item?.text);
    if (!kind || !text.trim()) throw new Error('invalid_inbox_item');
    const s = this.state;
    if (s.inbox.filter(i => i.status === 'pending' || i.status === 'triaged').length >= (this.config.inboxMax ?? 50)) throw new Error('inbox_full');
    const id = 'inbox_' + (++s.inbox_seq);
    s.inbox.push({ id, kind, text, ...(item.name ? { name: String(item.name).slice(0, 200) } : {}), status: 'pending', levels: [], pending_levels: [], at: new Date().toISOString() });
    await this._save();
    this._emit('inbox_added', { inbox: [id] });
    this._kick();
    return id;
  }

  status() {
    const s = this.state;
    return { project: this.project, running: this.running, current_level: s.current?.level ?? null, queue: s.queue.map(q => ({ ...q })), completed: s.completed.map(c => ({ ...c })),
      failed: s.failed.map(f => ({ ...f })), inbox: s.inbox.map(({ text, ...rest }) => ({ ...rest, text: text.length > 300 ? text.slice(0, 300) + '...' : text })), runs: s.runs, last_error: s.last_error };
  }
  /** Resolves when the loop is idle (for tests and shutdown). */
  async idle() { await this.ready; while (this.running) await this._done; await this._saving; }

  _kick() {
    if (this.running) return;
    this.running = true;
    const done = this._loop().catch(e => { this.running = false; this.state.last_error = String(e?.message ?? e).slice(0, 600); }).then(() => this._save());
    this._done = done;
  }

  async _loop() {
    for (;;) {
      if (this._stopped()) { this.running = false; return; }
      const pending = this.state.inbox.filter(i => i.status === 'pending');
      if (pending.length) { await this._handleInbox(pending); continue; }
      const item = this.state.queue.shift();
      if (!item) { this.running = false; return; } // set in the same tick as the empty check, so a late inbox() always wakes the loop
      await this._runLevel(item);
    }
  }

  _tier1(defs, stage) { return (this._tier1s ??= graphNoteTier1s(defs))[stage]; }

  /**
   * One tiered model call (Tier 1 static per call type, Tier 2 the snapshot, Tier 3 this call's input). The cost row carries the
   * call type, cached/uncached tokens, response format, cache key, tier hashes and new vs reused node counts.
   */
  async _model(stage, { tier1, tier2, tier3, format, snap = null }) {
    const config = this.config, effort = config.graphNoteEffort ?? 'xhigh';
    const t0 = Date.now();
    // The spent call (reasoning used the whole budget, no answer) is recorded on its own row before the retry.
    const onSpent = (spentRes, maxTokens) => this.record({ kind: 'model', stage, project: this.project, provider: config.provider, model: config.repairModel, effort,
      input_tokens: spentRes.out.input, output_tokens: spentRes.out.output, total_tokens: spentRes.out.input + spentRes.out.output, reasoning_tokens: spentRes.out.reasoning,
      ms: Date.now() - t0, outcome: 'budget_spent', max_tokens: maxTokens, ...(spentRes.fields ?? {}) });
    const { res, error, maxTokens, budgetRetry } = await this._askModel(stage, { tier1, tier2, tier3, format }, { effort, onSpent });
    const out = res?.out ?? null;
    const ms = Date.now() - t0;
    let decision = null, parseError = null;
    if (out) { try { decision = answerOf(out.text); } catch (e) { parseError = e; } }
    const system = tier1, prompt = [tier2, tier3].filter(Boolean).join('\n\n');
    const input = out?.input ?? countTokens(system) + countTokens(prompt), output = out?.output ?? (out ? countTokens(out.text) : 0);
    const d = decision && typeof decision === 'object' ? decision : {};
    const refs = [...arr(d.update).flatMap(u => [u?.node, ...arr(u?.add_born_from)]), ...arr(d.links).flatMap(l => [l?.node, l?.target]), ...arr(d.add).flatMap(a => arr(a?.born_from)), ...arr(d.items).flatMap(i => arr(i?.about))];
    const news = [...arr(d.add).map(a => a?.name), ...arr(d.placements).flatMap(p => arr(p?.new_nodes).map(n => n?.name))];
    const counts = newVsReused({ refs, news }, snap?.idSet ?? new Set(), snap?.names ?? new Set());
    await this.record({ kind: 'model', stage, project: this.project, provider: config.provider, model: config.repairModel, effort,
      input_tokens: input, output_tokens: output, total_tokens: input + output, ...(out?.reasoning !== undefined ? { reasoning_tokens: out.reasoning } : {}), ms,
      outcome: out ? 'answered' : 'failed', ...(out ? {} : { reason: error.slice(0, 300) }), ...(budgetRetry ? { budget_retry: true, max_tokens: maxTokens } : {}), ...(res?.fields ?? usageFields(null, stage, tier1, tier2)), ...counts });
    if (!out) throw new Error('model call failed: ' + error);
    if (parseError) throw parseError;
    return { decision, tokens: input + output, ms };
  }

  // ---------------------------------------------------------------- one level
  /**
   * Tier 2: the graph snapshot (roster, source, graph below the level). Built once at a level start and reused by every part
   * of the level and by inbox calls; rebuilt only when the graph is rewritten (inbox source add).
   */
  _snapshot(L, graph, defs) {
    const canonOf = canonOfGraph(graph);
    const below = graph.nodes.filter(n => this._levelOf(defs, n) < L).map(n => this._compact(n));
    const canonical = {};
    for (const n of graph.nodes.filter(n => n.kind === 'characters')) {
      canonical[n.id] = { born_from: arr(n.born_from), same_as: graph.semantic.filter(x => x.node === n.id && x.relation === 'same_as').map(x => x.target) };
    }
    const text = rosterBlock(graph.nodes.map(n => ({ id: n.id, kind: n.kind, name: n.name })), { defs, canonOf })
      + '\n\nSOURCE (time points of the story):\n' + graph.time_points.map(t => `[${t.id}] ${t.text}`).join('\n')
      + '\n\nGRAPH BELOW THIS LEVEL (as of the snapshot):\n' + JSON.stringify({ nodes: below, canonical });
    const ids = graph.nodes.map(n => n.id);
    return this._snap = { level: L, text, versions: new Map(graph.nodes.map(n => [n.id, n.version])), ids, idSet: new Set(ids), names: new Set(graph.nodes.map(n => nameKey(n.name))) };
  }
  /** Tier 3 of a level call: this part's nodes as they are now, what changed since the snapshot, the inbox items. */
  _levelBody(L, graph, defs, partIds, inbox, snap) {
    const here = graph.nodes.filter(n => this._levelOf(defs, n) === L && (!partIds[n.kind] || partIds[n.kind].has(n.id)));
    const changes = graph.nodes.filter(n => snap.versions.get(n.id) !== n.version).map(n => this._compact(n));
    return { level: L, level_nodes: here, changes_since_snapshot: changes,
      inbox: inbox.map(i => i.kind === 'source' ? { id: i.id, kind: 'source', name: i.name ?? null, note: 'added source, see the later time points' } : { id: i.id, kind: 'note', text: i.text.slice(0, 8000) }) };
  }

  async _runLevel(item) {
    const L = item.level, s = this.state;
    s.current = item; s.runs++;
    await this._save();
    this._emit('level_start', { level: L, reason: item.reason });
    const t0 = Date.now();
    // skipped / prevalidate_skipped / identity_skipped stay in the record and always read 0 (nothing is dropped); identity counts groupings kept distinct, notes_written the items sent as text
    const stats = { tokens: 0, added: 0, updated: 0, links: 0, rejected: 0, inferred: 0, skipped: 0, prevalidate_skipped: 0, identity_skipped: 0, identity: 0, notes_written: 0, unattached: [], notes: [] };
    this._ctx = { stage: 'graph_note_L' + L, level: L, stats };
    let error = null;
    try {
      const dag = await this._dag();
      const first = await this._graph();
      this._snapshot(L, first, dag);   // Tier 2, built once for the whole level
      const size = this.config.graphNotePartSize ?? PART_SIZE;
      const kindsHere = levelKinds(dag, L);
      const idsByKind = {};
      for (const k of kindsHere) idsByKind[k] = first.nodes.filter(n => n.kind === k).map(n => n.id);
      const parts = Math.max(1, ...kindsHere.map(k => Math.ceil(idsByKind[k].length / size)));
      for (let p = 0; p < parts; p++) {
        if (this._stopped()) throw new Error('aborted');
        const partIds = {};
        for (const k of kindsHere) if (idsByKind[k].length > size) partIds[k] = new Set(idsByKind[k].slice(p * size, (p + 1) * size));
        await this._part(L, dag, partIds, new Set(kindsHere), stats, parts > 1 ? { part: p + 1, of: parts } : null);
      }
      s.completed.push({ level: L, at: new Date().toISOString(), reason: item.reason });
      this._emit('level_done', { level: L, added: stats.added, updated: stats.updated, links: stats.links });
    } catch (e) {
      error = String(e?.message ?? e).slice(0, 600);
      s.failed.push({ level: L, at: new Date().toISOString(), error });
      s.last_error = error;
      this._emit('level_failed', { level: L, error });
    }
    s.current = null;
    this._settleInbox(L);
    await this._save();
    try {
      await this.record({ kind: 'graph_note_level', level: L, project: this.project, tokens: stats.tokens, ms: Date.now() - t0, added: stats.added, updated: stats.updated, links: stats.links,
        rejected: stats.rejected, inferred: stats.inferred, skipped: stats.skipped, prevalidate_skipped: stats.prevalidate_skipped, identity_skipped: stats.identity_skipped, identity: stats.identity, notes_written: stats.notes_written,
        ...(stats.unattached.length ? { unattached: stats.unattached.length, unattached_sample: stats.unattached.slice(0, 20) } : {}), notes: stats.notes.join(' ').slice(0, 1000), ...(error ? { error } : {}) });
    } catch { /* recording never blocks */ }
  }

  async _part(L, defs, partIds, kinds, stats, partInfo) {
    let graph = await this._graph();
    const inbox = this.state.inbox.filter(i => i.status === 'triaged' && arr(i.pending_levels).includes(L));
    const snap = this._snap;
    const body = this._levelBody(L, graph, defs, partIds, inbox, snap);
    if (partInfo) body.part = partInfo;
    const stage = 'graph_note_L' + L;
    const { decision, tokens } = await this._model(stage, { tier1: this._tier1(defs, stage), tier2: snap.text, tier3: JSON.stringify(body), format: levelFormat(defs, L, snap.ids), snap });
    stats.tokens += tokens;
    if (decision.notes) stats.notes.push(String(decision.notes).slice(0, 400));
    const plan = toForms(decision, graph, { kinds, dag: defs, relations: levelRelations(defs, L) });
    stats.inferred += plan.inferred; stats.unattached.push(...plan.unattached);
    // (1) new nodes; an update of a node that is not there, or a link with no fields, is an information node with its text as given
    for (const x of plan.unattached) (plan.forms.information ||= []).push(infoForm(unattachedText(x)));
    const w1 = await this._change(plan.forms, graph);
    stats.added += w1.written; stats.rejected += w1.rejected;
    // (2) updates, against fresh versions
    graph = await this._graph();
    const ix = indexOf(graph), valid = new Set(graph.nodes.map(n => n.id));
    const upd = [], counts = {};
    for (const u of plan.updates) {
      const node = ix.byId.get(u.node);
      const entry = node && mergeUpdate(node, u, valid, defs, { nameOf: id => ix.byId.get(id), counts });
      if (entry) upd.push(entry);   // null = nothing new to write (the text is already there)
    }
    stats.identity += counts.identity ?? 0; stats.notes_written += counts.notes ?? 0;
    attachDeferred(upd, counts, ix, stats);   // the other node of a persona kept distinct: its line rides on its own update
    if (upd.length) {
      const byKind = {};
      for (const e of upd) (byKind[ix.byId.get(e.node).kind] ||= []).push(e);
      const w2 = await this._change(byKind, graph);
      stats.updated += w2.written; stats.rejected += w2.rejected;
    }
    // (3) links, against fresh versions, one link per source node per call; a link with no node at either end is an information node
    const lost = await this._writeLinks(plan.links, stats);
    if (lost.length) { const w3 = await this._change({ information: lost.map(l => infoForm(unattachedText({ type: 'link', item: l }))) }, await this._graph()); stats.added += w3.written; stats.rejected += w3.rejected; }
  }
  // ---------------------------------------------------------------- inbox
  _settleInbox(L) {
    for (const i of this.state.inbox) {
      if (i.status !== 'triaged') continue;
      i.pending_levels = arr(i.pending_levels).filter(x => x !== L);
      if (!i.pending_levels.length) { i.status = 'applied'; i.applied_at = new Date().toISOString(); }
    }
  }

  async _handleInbox(items) {
    const s = this.state;
    try {
      const ids = items.map(i => i.id);
      let newTps = [];
      for (const it of items.filter(i => i.kind === 'source')) newTps.push(...await this._addSource(it));
      const defs = await this._dag();
      const stats = { prevalidate_skipped: 0, identity_skipped: 0, identity: 0, notes_written: 0, unattached: [] };
      this._ctx = { stage: 'graph_note_inbox', level: null, stats };
      const graph = await this._graph();
      // Tier 2 is reused from the running level until the graph is rewritten by an added source (then rebuilt)
      const snap = items.some(i => i.kind === 'source') || !this._snap ? this._snapshot(7, graph, defs) : this._snap;
      const tpSet = new Set(newTps.map(t => t.id));
      const body = {
        inbox: items.map(i => i.kind === 'source' ? { id: i.id, kind: 'source', name: i.name ?? null, time_points: i.time_points ?? [] } : { id: i.id, kind: 'note', text: i.text.slice(0, 8000) }),
        new_time_points: newTps.map(t => ({ id: t.id, order: t.order, text: t.text })),
        counts: graph.counts,
      };
      const { decision } = await this._model('graph_note_inbox', { tier1: this._tier1(defs, 'graph_note_inbox'), tier2: snap.text, tier3: JSON.stringify(body), format: inboxFormat(defs, snap.ids), snap });
      const levels = new Set();
      for (const it of items) {
        const row = arr(decision.items).find(r => r?.inbox === it.id);
        const lv = arr(row?.levels), badLevels = lv.filter(n => !(Number.isInteger(Number(n)) && Number(n) >= 1 && Number(n) <= 6));
        const badAbout = arr(row?.about).filter(x => typeof x !== 'string');
        it.levels = uniq(lv.map(Number).filter(n => Number.isInteger(n) && n >= 1 && n <= 6)).sort((a, b) => a - b);
        it.about = arr(row?.about).filter(x => typeof x === 'string');
        // values that are not levels or ids are kept as text in why, never silently dropped
        const notUnderstood = [...badLevels, ...badAbout].map(x => JSON.stringify(x));
        it.why = str(row?.why).slice(0, 300) + (notUnderstood.length ? ' (not understood, kept as text: ' + notUnderstood.join(', ') + ')' : '');
      }
      const placements = arr(decision.placements);
      await this._landUnplaced(placements.filter(p => !tpSet.has(p?.time_point)));   // no new time point to place on: its words land as notes or information
      await this._applyPlacements(placements.filter(p => tpSet.has(p?.time_point)));
      for (const it of items) { it.status = 'triaged'; it.triaged_at = new Date().toISOString(); it.pending_levels = [...it.levels]; for (const l of it.levels) levels.add(l); }
      this._requeue([...levels].sort((a, b) => a - b), ids);
      for (const it of items) if (!it.pending_levels.length) { it.status = 'applied'; it.applied_at = new Date().toISOString(); }
    } catch (e) {
      const error = String(e?.message ?? e).slice(0, 600);
      for (const it of items) { it.status = 'failed'; it.error = error; }
      s.last_error = error;
      this._emit('inbox_failed', { inbox: items.map(i => i.id), error });
    }
    await this._save();
  }

  /**
   * The inbox jumps ahead of other work (it is handled at the next level boundary), but levels still run upward: the queue
   * is kept in level order so every level is built on the finished level below. A level already queued carries the inbox
   * ids too, it is not duplicated.
   */
  _requeue(levels, ids) {
    if (!levels.length) return;
    const s = this.state, reason = 'inbox:' + ids.join(',');
    for (const level of levels) {
      const q = s.queue.find(x => x.level === level);
      if (q) { q.reason = q.reason + ';' + reason; q.inbox = uniq([...arr(q.inbox), ...ids]); }
      else s.queue.push({ level, reason, inbox: [...ids] });
    }
    s.queue.sort((a, b) => a.level - b.level);
    this._emit('inbox_requeued', { levels, inbox: ids });
  }

  /**
   * A placement whose time point is not a new one: its words (cast, locations, props, dialogue, action, time of day) are notes on
   * that time point when it is in the graph, else one information node. Counted in stats.unattached; nothing is dropped.
   */
  async _landUnplaced(placements) {
    if (!placements.length) return;
    const graph = await this._graph(), tps = new Set(arr(graph.time_points).map(t => t.id));   // time points are a list of their own in the graph read
    const tpEntries = [], info = [];
    for (const p of placements) {
      const lines = placementLines(p), tp = str(p?.time_point);
      if (this._ctx?.stats) (this._ctx.stats.unattached ||= []).push({ type: 'placement', item: p });   // counted
      if (tps.has(tp)) tpEntries.push({ time_point: tp, notes: lines.map(l => 'graph note (unplaced): ' + l).join('\n') });
      else info.push(infoForm(lines.join(' | ')));
    }
    const forms = {};
    if (tpEntries.length) forms.time_point = tpEntries;
    if (info.length) forms.information = info;
    if (Object.keys(forms).length) await this._change(forms, graph);
  }

  async _applyPlacements(placements) {
    if (!placements.length) return;
    let graph = await this._graph();
    let ix = indexOf(graph);
    // new nodes for names that match nothing
    const forms = {}, seen = new Set();
    for (const p of placements) for (const n of arr(p.new_nodes)) {
      const kind = str(n?.kind), name = str(n?.name).trim();
      if (!PLACE_KINDS.includes(kind) || !name) { this._ctx.stats?.unattached?.push({ type: 'placement_new_node', item: n }); continue; }   // no kind or name to build a node from: recorded
      if (ix.byKindName.has(kind + '|' + norm(name)) || seen.has(kind + '|' + norm(name))) continue;   // the node exists: nothing to write twice
      seen.add(kind + '|' + norm(name));
      (forms[kind] ||= []).push({ name, description: inferredPrefix(p) + 'Added with new source.', time_points: [p.time_point], born_from: [] });
    }
    await this._change(forms, graph);
    graph = await this._graph(); ix = indexOf(graph);
    const idOf = (kind, name) => ix.byKindName.get(kind + '|' + norm(name))?.id;
    const ok = id => typeof id === 'string' && ix.byId.has(id);
    const tpEntries = [], dialogue = [], action = [], pendingLinks = [];
    // a reference is an id, or else a name of a node of the given kind (any kind when kind is null); null when no node has it
    const refK = (x, kind) => ok(x) ? x : (kind ? ix.byKindName.get(kind + '|' + norm(x))?.id : ix.byName.get(norm(x))?.id) ?? null;
    for (const p of placements) {
      const tp = p.time_point;
      const news = kind => arr(p.new_nodes).filter(n => n?.kind === kind).map(n => idOf(kind, str(n.name))).filter(Boolean);
      const cast = uniq([...arr(p.characters).map(x => refK(x, 'characters')).filter(Boolean), ...news('characters')]);
      const locs = uniq([...arr(p.locations).map(x => refK(x, 'locations')).filter(Boolean), ...news('locations')]);
      const props = uniq([...arr(p.props).map(x => refK(x, 'props')).filter(Boolean), ...news('props')]);
      const e = { time_point: tp };
      // what does not resolve to a node (a second location, an unknown time of day) is text in notes
      const lines = [
        ...arr(p.characters).filter(x => !refK(x, 'characters')).map(x => 'cast: ' + String(x)), ...arr(p.locations).filter(x => !refK(x, 'locations')).map(x => 'location: ' + String(x)),
        ...arr(p.props).filter(x => !refK(x, 'props')).map(x => 'props: ' + String(x)), ...locs.slice(1).map(x => 'location: ' + (ix.byId.get(x)?.name ?? x)),
        ...(p.time_of_day && !TIMES_OF_DAY.includes(p.time_of_day) ? ['time_of_day: ' + String(p.time_of_day)] : []),
        ...arr(p.new_nodes).filter(n => !(PLACE_KINDS.includes(str(n?.kind)) && str(n?.name).trim())).map(n => 'graph note (unplaced): new node with no kind or name: ' + asT(n)),
      ];
      if (cast.length) e.cast = cast;
      if (locs.length) e.location = locs[0];
      if (props.length) e.props = props;
      if (TIMES_OF_DAY.includes(p.time_of_day)) e.time_of_day = p.time_of_day;
      if (lines.length) e.notes = lines.join('\n');
      if (Object.keys(e).length > 1) tpEntries.push(e);
      for (const d of arr(p.dialogue)) {
        const text = str(d?.text).trim(); if (!text) continue;   // no words: nothing to write
        const name = text.slice(0, 120), speaker = refK(d.speaker, 'characters');
        dialogue.push({ name, description: inferredPrefix(p) + text, time_points: [tp], born_from: speaker ? [speaker] : [], ...(d.speaker && !speaker ? { notes: 'spoken_by: ' + String(d.speaker) } : {}) });
        if (speaker) pendingLinks.push({ kind: 'dialogue', name, tp, relation: 'spoken_by', target: speaker, position: d.off_screen === true ? 'off_screen' : undefined });
      }
      for (const a of arr(p.action)) {
        const text = str(a?.text).trim(); if (!text) continue;   // no words: nothing to write
        const name = text.slice(0, 120), doers = arr(a.done_by).map(x => refK(x, null)).filter(Boolean), unknown = arr(a.done_by).filter(x => !refK(x, null));
        action.push({ name, description: inferredPrefix(p) + text, time_points: [tp], born_from: uniq([...doers, ...locs.slice(0, 1)]),
          ...(unknown.length ? { notes: unknown.map(x => 'done_by: ' + String(x)).join('\n') } : {}) });
        for (const who of doers) pendingLinks.push({ kind: 'action', name, tp, relation: 'done_by', target: who });
      }
    }
    await this._change({ ...(dialogue.length ? { dialogue } : {}), ...(action.length ? { action } : {}) }, graph);
    if (tpEntries.length) await this._change({ time_point: tpEntries });
    graph = await this._graph(); ix = indexOf(graph);
    const raw = [], recorded = this._ctx?.stats ?? {}, orphans = [], lostInfo = [];
    for (const l of pendingLinks) {
      const src = graph.nodes.find(n => n.kind === l.kind && norm(n.name) === norm(l.name) && arr(n.time_points).includes(l.tp));
      if (src) raw.push({ node: src.id, relation: l.relation, target: l.target, time_points: [l.tp], position: l.position });
      // the node it hangs on is not in the graph: the link is written as a note on its target (never silent); no target node = recorded
      else if (ok(l.target)) orphans.push({ node: l.target, line: `${l.relation}: ${l.name} (its ${l.kind} node is not in the graph)` });
      else { (recorded.unattached ||= []).push({ type: 'link', item: l }); lostInfo.push(infoForm(unattachedText({ type: 'link', item: l }))); }   // no node at either end: information
    }
    if (orphans.length) { const g = await this._graph(); const forms = deferredForms(g, orphans); if (Object.keys(forms).length) await this._change(forms, g); }
    const left = await this._writeLinks(raw, { links: 0, rejected: 0, skipped: 0, updated: 0, notes_written: 0 });
    for (const item of left) { (recorded.unattached ||= []).push({ type: 'link', item }); lostInfo.push(infoForm(unattachedText({ type: 'link', item }))); }
    if (lostInfo.length) await this._change({ information: lostInfo }, await this._graph());
  }
}
