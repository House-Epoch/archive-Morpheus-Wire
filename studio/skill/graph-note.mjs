// Graph Note loop: after the minimum viable graph (Time Graph + Graph Binding) exists, grows the Story Atom graph one schema
// level at a time (1 Root Atoms .. 6 Expression), strictly in order and never two levels at once. One loop per project,
// async: the caller is never blocked. Conversation notes and added source arrive through inbox(); they are triaged at the
// next level boundary and the levels they touch are re-queued AHEAD of the rest. State is a JSON file, so a restart resumes.
// Append only: the loop never sends node_retire and never deletes, renames or rewrites anything.
import { readFile, writeFile, mkdir, rename } from 'node:fs/promises';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { answerOf } from '../pregraph.mjs';
import { countTokens } from '../windows.mjs';

const PROMPTS = new URL('./prompts/', import.meta.url);
const prompt = name => readFileSync(new URL(name + '.md', PROMPTS), 'utf8').trim();
export const LEVEL_NAMES = { 1: 'Root Atoms', 2: 'Story Foundations', 3: 'World and Events', 4: 'Entities and Narratives', 5: 'Narrative Development', 6: 'Expression' };
export const RELATIONS = ['done_by', 'involves', 'held_by', 'positioned_at', 'spoken_by'];
export const PART_SIZE = 120;
const TIMES_OF_DAY = ['dawn', 'morning', 'midday', 'afternoon', 'late_afternoon', 'dusk', 'evening', 'night'];
const PLACE_KINDS = ['characters', 'locations', 'props', 'wardrobe'];
const RESERVED = new Set(['name', 'description', 'born_from', 'time_points', 'confidence', 'id', 'node', 'expected_version', 'kind', 'inferred', 'based_on']);
const DEFAULT_SA_ROOT = fileURLToPath(new URL('../../../wt-sa', import.meta.url));

const arr = v => Array.isArray(v) ? v : [];
const str = v => typeof v === 'string' ? v : '';
const norm = s => String(s ?? '').toLowerCase().replace(/\s+/g, ' ').trim();
const uniq = list => [...new Set(list)];
const isEmpty = v => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const inferredPrefix = (d, basedOn) => d.inferred === true ? '[inferred from: ' + arr(basedOn ?? d.based_on).map(String).join(', ') + '] ' : '';

// Fields every kind has; the rest of a kind's form fields are its own (Story Atom forms.mjs fieldsOf).
const LEVEL_FIELDS = new Set(['name', 'description', 'born_from', 'time_points', 'confidence']);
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
/** Entry fields as a kind's form takes them: known fields kept, internal (_x) dropped, any other field folded into the description. */
function fitFields(dag, kind, fields) {
  const allowed = kindFields(dag, kind), keep = {}, extra = [];
  for (const [k, v] of Object.entries(fields && typeof fields === 'object' ? fields : {})) {
    if (RESERVED.has(k) || k.startsWith('_') || isEmpty(v)) continue;
    if (!allowed || allowed.includes(k)) keep[k] = v;
    else extra.push(k.replace(/_/g, ' ') + ': ' + (typeof v === 'string' ? v : JSON.stringify(v)));
  }
  return { keep, extra: extra.join('; ') };
}

function indexOf(graph) {
  const byId = new Map(), byKindName = new Map(), byName = new Map();
  for (const n of arr(graph?.nodes)) {
    byId.set(n.id, n);
    byKindName.set(n.kind + '|' + norm(n.name), n);
    const k = norm(n.name);
    byName.set(k, byName.has(k) ? null : n); // null = ambiguous
  }
  return { byId, byKindName, byName };
}
const resolveNode = (ix, ref) => ix.byId.get(ref) ?? ix.byName.get(norm(ref)) ?? null;

/**
 * A model decision as Story Atom writes, against the graph as read: new nodes by kind (forms), updates (raw, merged later
 * against fresh versions) and links (raw, resolved later). A "new" node whose name already exists in its kind becomes an update.
 */
export function toForms(decision, graph, { kinds, dag } = {}) {
  const d = decision && typeof decision === 'object' ? decision : {};
  const ix = indexOf(graph), tpIds = new Set(arr(graph?.time_points).map(t => t.id));
  const forms = {}, updates = [], links = [], skipped = { add: 0, update: 0, link: 0 };
  let inferred = 0, added = 0;
  const earlier = new Map(); // normalised name of a node added earlier in this reply -> exact name
  const bornFrom = list => uniq(arr(list).map(x => {
    if (ix.byId.has(x)) return x;
    const hit = ix.byName.get(norm(x));
    if (hit) return hit.id;
    return earlier.get(norm(x)) ?? null;
  }).filter(Boolean));
  for (const a of arr(d.add)) {
    const kind = str(a?.kind), name = str(a?.name).trim();
    if (!name || (kinds && !kinds.has(kind))) { skipped.add++; continue; }
    if (a.inferred === true) inferred++;
    const dup = ix.byKindName.get(kind + '|' + norm(name));
    if (dup) { updates.push({ node: dup.id, add_description: str(a.description), add_born_from: arr(a.born_from), fields: a.fields, inferred: a.inferred, based_on: a.based_on, converted: true }); continue; }
    if (earlier.has(norm(name))) { skipped.add++; continue; }
    const { keep, extra } = fitFields(dag, kind, a.fields);
    const entry = { name, description: inferredPrefix(a) + str(a.description) + (extra ? ' (' + extra + ')' : ''), time_points: arr(a.time_points).filter(t => tpIds.has(t)), born_from: bornFrom(a.born_from) };
    if (a.inferred === true) entry.confidence = 0.5;
    else if (typeof a.confidence === 'number' && a.confidence >= 0 && a.confidence <= 1) entry.confidence = a.confidence;
    Object.assign(entry, keep);
    (forms[kind] ||= []).push(entry);
    earlier.set(norm(name), name);
    added++;
  }
  for (const u of arr(d.update)) {
    const node = ix.byId.get(str(u?.node));
    if (!node) { skipped.update++; continue; }
    if (u.inferred === true) inferred++;
    updates.push({ ...u, node: node.id });
  }
  for (const l of arr(d.links)) {
    if (!RELATIONS.includes(l?.relation) || !str(l.node) || !str(l.target)) { skipped.link++; continue; }
    if (l.inferred === true) inferred++;
    links.push({ node: l.node, relation: l.relation, target: l.target, time_points: arr(l.time_points), position: l.position, inferred: l.inferred === true });
  }
  return { forms, updates, links, skipped, inferred, added };
}

/**
 * Append-only update entry for a node as read ({id, version, description, fields, born_from}): the description gets the new
 * line appended, born_from is unioned, fields are filled only where empty and list fields unioned. null when nothing changes.
 */
export function mergeUpdate(existing, update, valid = null, dag = null) {
  const entry = { node: existing.id, expected_version: existing.version };
  let changed = false;
  const { keep, extra } = fitFields(dag, existing.kind, update.fields);
  const add = [str(update.add_description).trim(), extra].filter(Boolean).join(' ');
  if (add) {
    const text = inferredPrefix(update) + add, have = str(existing.description);
    if (!have.includes(add)) { entry.description = have ? have + ' ' + text : text; changed = true; }
  }
  const have = arr(existing.born_from);
  const more = uniq(arr(update.add_born_from).filter(x => typeof x === 'string' && (!valid || valid.has(x)) && x !== existing.id));
  const union = uniq([...have, ...more]);
  if (union.length > have.length) { entry.born_from = union; changed = true; }
  for (const [k, v] of Object.entries(keep)) {
    const ev = existing.fields?.[k];
    if (Array.isArray(v)) {
      const base = Array.isArray(ev) ? ev : isEmpty(ev) ? [] : [ev];
      const u = uniq([...base, ...v]);
      if (u.length > base.length) { entry[k] = u; changed = true; }
    } else if (isEmpty(ev)) { entry[k] = v; changed = true; }
  }
  return changed ? entry : null;
}

/** Semantic entries for raw links against a fresh graph; invalid or already present links are skipped (counted). */
export function linkEntries(links, graph, rules = null) {
  const ix = indexOf(graph), tpIds = new Set(arr(graph?.time_points).map(t => t.id));
  const have = new Set(arr(graph?.semantic).map(s => s.node + '|' + s.relation + '|' + s.target));
  const entries = [];
  let skipped = 0;
  for (const l of links) {
    const src = resolveNode(ix, l.node), tgt = resolveNode(ix, l.target);
    if (!src || !tgt || src.id === tgt.id || have.has(src.id + '|' + l.relation + '|' + tgt.id)) { skipped++; continue; }
    // Story Atom refuses a relation outside its rule for the source/target kinds (41 refusals live); it is skipped and counted here.
    const rule = rules?.[l.relation];
    if (rule && (!arr(rule.from).includes(src.kind) || !arr(rule.to).includes(tgt.kind))) { skipped++; continue; }
    // A link's time points must be the source node's own; others are dropped, none left = all of the source's.
    const own = new Set(arr(src.time_points));
    let tps = arr(l.time_points).filter(t => tpIds.has(t) && own.has(t));
    if (!tps.length) tps = arr(src.time_points).filter(t => tpIds.has(t));
    if (!tps.length) { skipped++; continue; }
    have.add(src.id + '|' + l.relation + '|' + tgt.id);
    entries.push({ node: src.id, expected_version: src.version, operation: 'add', relation: l.relation, target: tgt.id, time_points: tps,
      ...(typeof l.position === 'string' && l.position && ['positioned_at', 'spoken_by'].includes(l.relation) ? { position: l.position.slice(0, 500) } : {}) });
  }
  return { entries, skipped };
}

/** JSON state in <dir>/<project>.json, written atomically. */
export function fileStateStore(dir, project) {
  const file = path.join(dir, project + '.json');
  return {
    file,
    async load() { try { return JSON.parse(await readFile(file, 'utf8')); } catch { return null; } },
    async save(state) { await mkdir(dir, { recursive: true }); const tmp = file + '.tmp'; await writeFile(tmp, JSON.stringify(state, null, 1)); await rename(tmp, file); },
  };
}

const freshState = project => ({ project, started: false, queue: [], inbox: [], inbox_seq: 0, completed: [], failed: [], current: null, runs: 0, last_error: null });

export class GraphNoteLoop {
  constructor({ project, client, ask, config = {}, record = async () => {}, report = () => {}, store, levelDag = null, signal }) {
    Object.assign(this, { project, client, ask, config, record, report, store, signal });
    this.levelDag = levelDag;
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
  _emit(event, extra = {}) { try { this.report({ type: 'graph_note', event, ...extra }); } catch { /* reporting never blocks */ } }

  /** Starts (or resumes) the loop. Idempotent. Returns at once; the work runs in the background. */
  async start() {
    await this.ready;
    const s = this.state;
    if (!s.started) {
      s.started = true;
      for (let level = 1; level <= 6; level++) if (!s.queue.some(q => q.level === level)) s.queue.push({ level, reason: 'mvg_full_pass', inbox: [] });
      await this._save();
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
  _stopped() { return this.signal?.aborted === true; }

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
  /** One story_atom_change; node_retire is never sent. Returns {written, rejected}. */
  async _change(forms) {
    if ('node_retire' in forms) throw new Error('node_retire is never sent');
    const total = Object.values(forms).reduce((n, l) => n + arr(l).length, 0);
    if (!total) return { written: 0, rejected: 0 };
    const sc = await this._call('story_atom_change', { forms });
    return { written: Number(sc.written) || 0, rejected: arr(sc.rejected).length };
  }
  async _dag() { return this.levelDag ??= await loadLevelDag(); }

  async _model(stage, system, body) {
    const config = this.config;
    const prompt = JSON.stringify(body);
    const t0 = Date.now();
    let out = null, error = '';
    for (let attempt = 1; attempt <= 2 && !out; attempt++) {
      try { out = await this.ask({ model: config.repairModel, system, prompt, effort: config.graphNoteEffort ?? 'xhigh', maxTokens: config.repairMaxTokens, signal: this.signal, config }); }
      catch (e) { error = String(e?.message ?? e); if (!e?.transport || this._stopped()) break; } // one retry, on transport failure only
    }
    const ms = Date.now() - t0;
    const input = out?.input ?? countTokens(system) + countTokens(prompt), output = out?.output ?? (out ? countTokens(out.text) : 0);
    await this.record({ kind: 'model', stage, project: this.project, provider: config.provider, model: config.repairModel, effort: config.graphNoteEffort ?? 'xhigh',
      input_tokens: input, output_tokens: output, total_tokens: input + output, ...(out?.reasoning !== undefined ? { reasoning_tokens: out.reasoning } : {}), ms, outcome: out ? 'answered' : 'failed', ...(out ? {} : { reason: error.slice(0, 300) }) });
    if (!out) throw new Error('model call failed: ' + error);
    return { decision: answerOf(out.text), tokens: input + output, ms };
  }

  // ---------------------------------------------------------------- one level
  _compact(n) {
    const tps = arr(n.time_points);
    return { id: n.id, kind: n.kind, name: n.name, description: str(n.description).slice(0, 200), time_points: { count: tps.length, first: tps[0] ?? null, last: tps[tps.length - 1] ?? null } };
  }
  _levelBody(L, graph, dag, partIds, inbox) {
    const levelOf = n => n.level ?? dag.kinds?.[n.kind]?.level;
    const below = graph.nodes.filter(n => levelOf(n) < L).map(n => this._compact(n));
    const here = graph.nodes.filter(n => levelOf(n) === L && (!partIds[n.kind] || partIds[n.kind].has(n.id)));
    const canonical = {};
    for (const n of graph.nodes.filter(n => n.kind === 'characters')) {
      canonical[n.id] = { born_from: arr(n.born_from), same_as: graph.semantic.filter(s => s.node === n.id && s.relation === 'same_as').map(s => s.target) };
    }
    return { level: L, schema: buildSchemaLines(dag, L), graph: { below, level_nodes: here }, canonical, source: graph.time_points.map(t => `[${t.id}] ${t.text}`),
      inbox: inbox.map(i => i.kind === 'source' ? { id: i.id, kind: 'source', name: i.name ?? null, note: 'added source, see the later time points' } : { id: i.id, kind: 'note', text: i.text.slice(0, 8000) }) };
  }

  async _runLevel(item) {
    const L = item.level, s = this.state;
    s.current = item; s.runs++;
    await this._save();
    this._emit('level_start', { level: L, reason: item.reason });
    const t0 = Date.now();
    const stats = { tokens: 0, added: 0, updated: 0, links: 0, rejected: 0, inferred: 0, skipped: 0, notes: [] };
    let error = null;
    try {
      const dag = await this._dag();
      const first = await this._graph();
      const size = this.config.graphNotePartSize ?? PART_SIZE;
      const kindsHere = Object.entries(dag.kinds ?? {}).filter(([, k]) => k.level === L).map(([k]) => k);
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
        rejected: stats.rejected, inferred: stats.inferred, notes: stats.notes.join(' ').slice(0, 1000), ...(error ? { error } : {}) });
    } catch { /* recording never blocks */ }
  }

  async _part(L, dag, partIds, kinds, stats, partInfo) {
    let graph = await this._graph();
    const inbox = this.state.inbox.filter(i => i.status === 'triaged' && arr(i.pending_levels).includes(L));
    const system = prompt('graph_note_level').replaceAll('{{LEVEL}}', String(L)).replaceAll('{{LEVEL_NAME}}', LEVEL_NAMES[L]).replaceAll('{{SCHEMA}}', buildSchemaLines(dag, L));
    const body = this._levelBody(L, graph, dag, partIds, inbox);
    if (partInfo) body.part = partInfo;
    const { decision, tokens } = await this._model('graph_note_L' + L, system, body);
    stats.tokens += tokens;
    if (decision.notes) stats.notes.push(String(decision.notes).slice(0, 400));
    const plan = toForms(decision, graph, { kinds, dag });
    stats.inferred += plan.inferred; stats.skipped += plan.skipped.add + plan.skipped.update + plan.skipped.link;
    // (1) new nodes
    const w1 = await this._change(plan.forms);
    stats.added += w1.written; stats.rejected += w1.rejected;
    // (2) updates, against fresh versions
    graph = await this._graph();
    const ix = indexOf(graph), valid = new Set(graph.nodes.map(n => n.id));
    const upd = [];
    for (const u of plan.updates) {
      const node = ix.byId.get(u.node);
      const entry = node && mergeUpdate(node, u, valid, dag);
      if (entry) upd.push(entry); else stats.skipped++;
    }
    if (upd.length) {
      const byKind = {};
      for (const e of upd) (byKind[ix.byId.get(e.node).kind] ||= []).push(e);
      const w2 = await this._change(byKind);
      stats.updated += w2.written; stats.rejected += w2.rejected;
    }
    // (3) links, against fresh versions, one link per source node per call
    await this._writeLinks(plan.links, stats);
  }
  async _writeLinks(links, stats) {
    let rest = links;
    for (let round = 0; rest.length && round < 8; round++) {
      const graph = await this._graph();
      const { entries, skipped } = linkEntries(rest, graph, (await this._dag()).rules);
      if (round === 0) stats.skipped += skipped;
      const now = [], later = [], seen = new Set();
      for (const e of entries) (seen.has(e.node) ? later : now).push(e), seen.add(e.node);
      if (!now.length) break;
      const w = await this._change({ semantic_relation: now });
      stats.links += w.written; stats.rejected += w.rejected;
      rest = later.map(e => ({ node: e.node, relation: e.relation, target: e.target, time_points: e.time_points, position: e.position }));
    }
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
      let graph = await this._graph();
      const dag = await this._dag();
      const people = graph.nodes.filter(n => ['characters', 'locations', 'props', 'wardrobe'].includes(n.kind)).map(n => ({ id: n.id, kind: n.kind, name: n.name }));
      const tpSet = new Set(newTps.map(t => t.id));
      const body = {
        inbox: items.map(i => i.kind === 'source' ? { id: i.id, kind: 'source', name: i.name ?? null, time_points: i.time_points ?? [] } : { id: i.id, kind: 'note', text: i.text.slice(0, 8000) }),
        new_time_points: newTps.map(t => ({ id: t.id, order: t.order, text: t.text })),
        graph: { counts: graph.counts, nodes: people, levels: Object.fromEntries(Object.entries(LEVEL_NAMES)) },
      };
      void dag;
      const { decision } = await this._model('graph_note_inbox', prompt('graph_note_inbox'), body);
      const levels = new Set();
      for (const it of items) {
        const row = arr(decision.items).find(r => r?.inbox === it.id);
        it.levels = uniq(arr(row?.levels).map(Number).filter(n => Number.isInteger(n) && n >= 1 && n <= 6)).sort((a, b) => a - b);
        it.about = arr(row?.about).filter(x => typeof x === 'string');
        it.why = str(row?.why).slice(0, 300);
      }
      await this._applyPlacements(arr(decision.placements).filter(p => tpSet.has(p?.time_point)));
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

  async _applyPlacements(placements) {
    if (!placements.length) return;
    let graph = await this._graph();
    let ix = indexOf(graph);
    // new nodes for names that match nothing
    const forms = {}, seen = new Set();
    for (const p of placements) for (const n of arr(p.new_nodes)) {
      const kind = str(n?.kind), name = str(n?.name).trim();
      if (!PLACE_KINDS.includes(kind) || !name || ix.byKindName.has(kind + '|' + norm(name)) || seen.has(kind + '|' + norm(name))) continue;
      seen.add(kind + '|' + norm(name));
      (forms[kind] ||= []).push({ name, description: inferredPrefix(p) + 'Added with new source.', time_points: [p.time_point], born_from: [] });
    }
    await this._change(forms);
    graph = await this._graph(); ix = indexOf(graph);
    const idOf = (kind, name) => ix.byKindName.get(kind + '|' + norm(name))?.id;
    const ok = id => typeof id === 'string' && ix.byId.has(id);
    const tpEntries = [], dialogue = [], action = [], pendingLinks = [];
    for (const p of placements) {
      const tp = p.time_point;
      const news = kind => arr(p.new_nodes).filter(n => n?.kind === kind).map(n => idOf(kind, str(n.name))).filter(Boolean);
      const cast = uniq([...arr(p.characters).filter(ok), ...news('characters')]);
      const locs = uniq([...arr(p.locations).filter(ok), ...news('locations')]);
      const props = uniq([...arr(p.props).filter(ok), ...news('props')]);
      const e = { time_point: tp };
      if (cast.length) e.cast = cast;
      if (locs.length) e.location = locs[0];
      if (props.length) e.props = props;
      if (TIMES_OF_DAY.includes(p.time_of_day)) e.time_of_day = p.time_of_day;
      if (Object.keys(e).length > 1) tpEntries.push(e);
      for (const d of arr(p.dialogue)) {
        const text = str(d?.text).trim(); if (!text) continue;
        const name = text.slice(0, 120), speaker = ok(d.speaker) ? d.speaker : null;
        dialogue.push({ name, description: inferredPrefix(p) + text, time_points: [tp], born_from: speaker ? [speaker] : [] });
        if (speaker) pendingLinks.push({ kind: 'dialogue', name, tp, relation: 'spoken_by', target: speaker, position: d.off_screen === true ? 'off_screen' : undefined });
      }
      for (const a of arr(p.action)) {
        const text = str(a?.text).trim(); if (!text) continue;
        const name = text.slice(0, 120), doers = arr(a.done_by).filter(ok);
        action.push({ name, description: inferredPrefix(p) + text, time_points: [tp], born_from: uniq([...doers.filter(id => ix.byId.get(id).kind === 'characters'), ...locs.slice(0, 1)]) });
        for (const who of doers) pendingLinks.push({ kind: 'action', name, tp, relation: 'done_by', target: who });
      }
    }
    await this._change({ ...(dialogue.length ? { dialogue } : {}), ...(action.length ? { action } : {}) });
    if (tpEntries.length) await this._change({ time_point: tpEntries });
    graph = await this._graph(); ix = indexOf(graph);
    const raw = pendingLinks.map(l => {
      const src = graph.nodes.find(n => n.kind === l.kind && norm(n.name) === norm(l.name) && arr(n.time_points).includes(l.tp));
      return src ? { node: src.id, relation: l.relation, target: l.target, time_points: [l.tp], position: l.position } : null;
    }).filter(Boolean);
    await this._writeLinks(raw, { links: 0, rejected: 0, skipped: 0 });
  }
}
