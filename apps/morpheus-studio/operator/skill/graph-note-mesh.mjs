// Graph Note mesh (directive 55): a POSTMAN plus six LEVEL SPECIALISTS. After the minimum viable graph exists, items arrive in
// one postbox (user notes, added source, corrections; change reports and bounces from the specialists). The postman (one
// cached call type, graph_note_postman) reads a batch and drops each item, split per level, into the inbox of every level it
// belongs to. Each level L1..L6 has its own inbox and its own watcher: when its inbox has items and its specialist is idle, the
// specialist (graph_note_L<n>) takes ALL items as one batch; when it finishes and its inbox has items it fires again; empty
// inbox = idle. The six specialists run in parallel. Only the specialist of a level writes nodes of that level's kinds; links
// may point anywhere. After writing, a specialist posts a change report to the postman, which delivers ripples to the levels
// that depend on the change (capped per origin note). Every user item gets a receipt. Model calls run in parallel; the Story
// Atom write phase of each batch is serialized (one write lock), so parallel specialists never race on node versions.
// Latest note wins: a replaced description/field value is overwritten on the node (no "Earlier version" lines in its notes); the
// prior value stays readable in Story Atom's node versions (directive 57). No cost rows (directive 55g): operational events only, through report().
import { answerOf } from '../pregraph.mjs';
import { ROLE_EXTRA } from './mentions.mjs';   // the extra tag Binding writes (directive 66)
import { schemaBlock, rosterBlock, S, idField, ENUM_BUDGET, loadPrompt, tier1Text } from './schema.mjs';
import { GraphNoteBase, LEVEL_NAMES, PART_SIZE, levelKinds, levelRelations, levelFormat, toForms, mergeUpdate, indexOf, resolveNode, fitFields,
  inferredPrefix, canonOfGraph, attachDeferred } from './graph-note.mjs';

export const LEVELS = [1, 2, 3, 4, 5, 6];
export const MESH_DEFAULTS = { postmanWindowMs: 1500, rippleCap: 2, rippleDepth: 3, effort: 'medium', inboxMax: 50, timePointsPerNode: 12, timePointsMax: 80, hopsMax: 3, postmanTries: 3 };
const USER_TYPES = ['note', 'source', 'correction'];

const arr = v => Array.isArray(v) ? v : [];
const str = v => typeof v === 'string' ? v : '';
const uniq = list => [...new Set(list)];
const isEmpty = v => v === undefined || v === null || v === '' || (Array.isArray(v) && !v.length);
const sleep = ms => new Promise(r => setTimeout(r, ms));
const now = () => new Date().toISOString();
const clone = x => JSON.parse(JSON.stringify(x));
const asText = v => typeof v === 'string' ? v : JSON.stringify(v);
const validLevel = x => { const n = Number(x); return Number.isInteger(n) && n >= 1 && n <= 6 ? n : null; };
/**
 * Character offsets of each non-empty line of a fragment inside the original item text, found by code (exact indexOf, in order).
 * A line that is not verbatim in the text gets null and the rest still resolve; no line is dropped. text.slice(s, e) === line.
 */
export function spansOf(text, fragment) {
  const src = str(text), spans = [];
  let cursor = 0;
  for (const raw of str(fragment).split('\n')) {
    const line = raw.trim();
    if (!line) continue;
    let at = src.indexOf(line, cursor);
    if (at < 0) at = src.indexOf(line);
    if (at < 0) { spans.push(null); continue; }
    spans.push([at, at + line.length]); cursor = at + line.length;
  }
  return spans;
}

// ---------------------------------------------------------------- answer forms and Tier 1 texts (generated from Story Atom's defs)
/** "LEVELS: 1 Root Atoms: time, space, ... | 2 ..." from the defs. */
export const levelMap = defs => 'LEVELS: ' + LEVELS.map(L => `${L} ${LEVEL_NAMES[L]}: ${levelKinds(defs, L).join(', ')}`).join(' | ');

/** The postman's answer form. ids = roster ids (about becomes an enum while within budget) or null (static, for Tier 1). */
export function postmanFormat(defs, ids = null) {
  const budget = { left: ENUM_BUDGET };
  const idList = d => S.arr(ids ? idField(ids, undefined, budget) : S.str(), d);
  return S.obj({
    deliveries: S.arr(S.obj({
      item: S.str('postbox item id'), level: S.int('schema level 1-6 this fragment belongs to'),
      fragment: S.str('the part of the item for this level, in the item\'s own words'), about: idList('existing node ids the fragment is about'), why: S.str('one line'),
    })),
    none: S.arr(S.obj({ item: S.str('postbox item id'), why: S.str('one line: why no level needs it') })),
  });
}
/**
 * A specialist's answer form: the level form (graph-note.mjs levelFormat) plus item on add/update, update.set_description and
 * update.set_fields (REPLACE: the user's note wins), bounce and receipts.
 */
export function specialistFormat(defs, L, ids = null) {
  const f = levelFormat(defs, L, ids);
  const add = f.properties.add.items, upd = f.properties.update.items;
  const item = () => S.nstr('id of the batch item this entry applies; null for the full pass');
  add.properties.item = item(); add.required.push('item');
  upd.properties.item = item();
  upd.properties.set_description = S.nstr('REPLACES the description (the note wins over the script; code keeps the old text in notes); null to keep it');
  upd.properties.set_fields = { ...clone(upd.properties.fields), description: 'REPLACES these field values (code keeps the old values in notes); null for the others' };
  upd.required.push('item', 'set_description', 'set_fields');
  f.properties.bounce = S.arr(S.obj({ item: S.str('batch item id'), why: S.str('one line'), levels: S.arr(S.int(), 'levels 1-6 it belongs to instead') }), 'items that do not belong to this level (once per item)');
  f.properties.receipts = S.arr(S.obj({ item: S.str('batch item id'), applied: S.str('one line: what was written for it') }));
  f.required.push('bounce', 'receipts');
  return f;
}
export function postmanTier1(defs) {
  return tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - ALL SIX LEVELS' }), prompt: loadPrompt('graph_note_postman') + '\n' + levelMap(defs), format: postmanFormat(defs) });
}
export function specialistTier1(defs, L) {
  const prompt = loadPrompt('graph_note_specialist').replaceAll('{{LEVEL}}', String(L)).replaceAll('{{LEVEL_NAME}}', LEVEL_NAMES[L]);
  return tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - LEVEL ' + L, kinds: levelKinds(defs, L), relations: levelRelations(defs, L) }),
    prompt: prompt + '\n' + levelMap(defs), format: specialistFormat(defs, L) });
}
/** {graph_note_postman, graph_note_L1 .. graph_note_L6: Tier 1 text}. Byte-identical for the same defs. */
export function meshTier1s(defs) {
  const out = { graph_note_postman: postmanTier1(defs) };
  for (const L of LEVELS) out['graph_note_L' + L] = specialistTier1(defs, L);
  return out;
}
/** Tier 2 of every mesh call: the roster (id | canonical name) grouped by kind, each kind header with its level. */
export function meshRoster(graph, defs) {
  return rosterBlock(arr(graph.nodes).map(n => ({ id: n.id, kind: n.kind, name: n.name })), { defs, canonOf: canonOfGraph(graph) })
    .replace(/^\[([a-z_]+)\]$/gm, (m, k) => `[${k}] level ${defs.kinds?.[k]?.level ?? '?'}`);
}

/**
 * Replacement of descriptions / field values (set_description, set_fields), latest note wins. cands: [{node, field, value, seq,
 * label, at, item}] for ONE node (field 'description' or a field name); node as read; prov: {field: {seq, label, at}} (who set the
 * current value; none = the script). Per field the highest seq wins. The node holds only the current value: nothing is written to its
 * notes; a replaced or losing value stays readable in Story Atom's node versions (directive 57). Returns {set: {field: value}, prov: {field: winner}}.
 */
export function resolveReplacements(node, cands, prov = {}) {
  const byField = new Map();
  for (const c of cands) { if (!byField.has(c.field)) byField.set(c.field, []); byField.get(c.field).push(c); }
  const set = {}, won = {};
  for (const [field, list] of byField) {
    list.sort((a, b) => a.seq - b.seq);
    const winner = list.at(-1);
    const current = field === 'description' ? node.description : node.fields?.[field];
    const p = prov[field];
    if (JSON.stringify(current ?? null) === JSON.stringify(winner.value)) continue;   // already the value
    if (p && p.seq > winner.seq) continue;   // a newer note already set it: the older one is not written
    set[field] = winner.value;
    won[field] = { seq: winner.seq, label: winner.label, at: winner.at, item: winner.item };
  }
  return { set, prov: won };
}

const freshMesh = project => ({
  project, mode: 'mesh', started: false, seq: 0, user_seq: 0, post_seq: 0, delivery_seq: 0,
  postbox: [], postman: null, inboxes: Object.fromEntries(LEVELS.map(L => [L, []])), running: Object.fromEntries(LEVELS.map(L => [L, null])),
  receipts: {}, ripple_counts: {}, provenance: {}, completed: [], failed: [], max_parallel: 0, runs: 0, last_error: null, postman_log: [],
});
const POSTMAN_LOG_MAX = 20;
// Events after which the graph may have changed: the Investigator (investigator.mjs) looks at the graph again (directive 61b).
const CHANGE_EVENTS = new Set(['specialist_done', 'settled']);
const INVESTIGATED = 'investigated: true';   // the line an investigator closure leaves on the flagged node (directive 61e)

export class GraphNoteMesh extends GraphNoteBase {
  constructor({ project, client, ask, config = {}, report = () => {}, store, defs = null, signal, onChange = null }) {
    super();
    Object.assign(this, { project, client, ask, config, report, store, signal, defs, onChange });
    this.record = async () => {};   // directive 55g: the mesh writes no cost rows
    this.state = freshMesh(project);
    this._busy = { postman: false, ...Object.fromEntries(LEVELS.map(L => [L, false])) };
    this._tasks = new Set();
    this._inFlight = 0;
    this._saving = Promise.resolve();
    this._writeLock = Promise.resolve();
    this._settled = true;
    this.ready = this._load();
  }
  opt(k) { return this.config[k] ?? MESH_DEFAULTS[k]; }
  _emit(event, extra = {}) { super._emit(event, extra); if (CHANGE_EVENTS.has(event)) { try { this.onChange?.(event); } catch { /* a change hook never blocks the mesh */ } } }

  async _load() {
    const saved = await this.store?.load?.();
    if (!saved || saved.project !== this.project) return;
    const s = this.state = { ...freshMesh(this.project), ...saved };
    for (const L of LEVELS) s.inboxes[L] = arr(s.inboxes[L]);
    // a batch that was running when the process died goes back to the front of its inbox; the postman's batch to the postbox
    for (const L of LEVELS) if (arr(s.running?.[L]).length) { s.inboxes[L].unshift(...s.running[L]); s.running[L] = null; }
    if (arr(s.postman).length) { s.postbox.unshift(...s.postman); s.postman = null; }
    for (const r of Object.values(s.receipts)) {
      for (const d of [...r.deliveries, ...r.ripples]) if (d.status === 'running') d.status = 'queued';
      this._refreshReceipt(r);
    }
    // Restored work (postbox, level inboxes, ripples, a leftover postman batch) waits for an explicit start(): constructing the
    // mesh (a status read after a restart) never spends model calls on its own (incident 2026-10-29).
  }
  _save() {
    const snapshot = JSON.stringify(this.state);
    this._saving = this._saving.then(() => this.store?.save?.(JSON.parse(snapshot))).catch(() => undefined);
    return this._saving;
  }
  _locked(fn) { const run = this._writeLock.then(() => fn()); this._writeLock = run.catch(() => undefined); return run; }
  _runningLevels() { return LEVELS.filter(L => this._busy[L]); }
  _hasWork() { const s = this.state; return s.postbox.length > 0 || LEVELS.some(L => s.inboxes[L].length > 0); }

  // ---------------------------------------------------------------- public API
  /** Starts (or resumes) the mesh. First time: a full_pass into all six level inboxes. Later: failed batches go back to their inbox. */
  async start() {
    await this.ready;
    const s = this.state;
    this._requeuePostman();
    if (!s.started) {
      s.started = true;
      for (const L of LEVELS) s.inboxes[L].push(this._levelItem({ item: 'full_pass', type: 'full_pass', fragment: 'Full pass: grow this level from the graph and the source.', origin_notes: ['full_pass'], direct: false, depth: 0 }, L));
      await this._save();
    } else {
      const retry = s.failed.filter(f => !f.retried);
      for (const f of retry) {
        f.retried = true;
        if (f.level === 'postman') { this._restorePostmanItems(f.items); continue; }
        s.inboxes[f.level].unshift(...f.items.map(i => ({ ...i })));
        for (const i of f.items) this._markDelivery(i, { status: 'queued' });
      }
      if (retry.length) await this._save();
    }
    this._pump();
    return this.status();
  }

  /** A user note, added source or correction into the postbox. Returns its id (inbox_N); its receipt is receipt(id). */
  async inbox(item) {
    await this.ready;
    const kind = USER_TYPES.includes(item?.kind) ? item.kind : null;
    const text = str(item?.text);
    if (!kind || !text.trim()) throw new Error('invalid_inbox_item');
    const s = this.state;
    if (Object.values(s.receipts).filter(r => r.status === 'queued' || r.status === 'routed' || r.status === 'applied_rippling').length >= this.opt('inboxMax'))
      throw Object.assign(new Error('inbox_full'), { code: 'inbox_full', status: 429 });
    const id = 'inbox_' + (++s.user_seq), seq = ++s.seq, at = now();
    s.postbox.push({ id, type: kind, seq, at, text, ...(item.name ? { name: String(item.name).slice(0, 200) } : {}), ...(arr(item.time_points).length ? { time_points: arr(item.time_points).map(String) } : {}), origin_notes: [id], direct: true, depth: 0, bounces: 0, hops: 0 });
    s.receipts[id] = { id, kind, seq, at, status: 'queued', deliveries: [], ripples: [], applied_at: null, receipt: '' };
    await this._save();
    this._emit('inbox_added', { item: id, kind });
    this._pump();
    return id;
  }

  /** A correction from the Investigator (investigator.mjs): straight into the postbox, routed by the postman to hint_level. No receipt. */
  async correction({ text, hint_level, hint_kind = null, about = [], mark = [], extra = null }) {
    await this.ready;
    if (!str(text).trim() || !validLevel(hint_level)) throw new Error('invalid_correction');
    this._post({ type: 'correction', text, hint_level: validLevel(hint_level), hint_kind, about: arr(about), mark: arr(mark).filter(x => typeof x === 'string'), extra: extra && typeof extra.node === 'string' ? extra : null, from_level: 'investigator', origin_notes: [], direct: false, depth: 0 });
    await this._save();
    this._pump();
  }

  receipt(id) { const r = this.state.receipts[id]; return r ? clone(r) : null; }

  status() {
    const s = this.state;
    const view = i => ({ item: i.item, type: i.type, depth: i.depth, ...(i.delivery ? { delivery: i.delivery } : {}) });
    return {
      project: this.project, mode: 'mesh', started: s.started, running: this._tasks.size > 0, settled: this._tasks.size === 0 && !this._hasWork(),
      running_levels: this._runningLevels(), max_parallel: s.max_parallel,
      postman: { running: this._busy.postman, items: arr(s.postman).map(i => i.id) },
      postbox: s.postbox.map(i => ({ id: i.id, type: i.type })),
      inboxes: Object.fromEntries(LEVELS.map(L => ['L' + L, s.inboxes[L].map(view)])),
      completed: s.completed.map(c => ({ ...c })), failed: s.failed.map(({ items, ...f }) => ({ ...f, items: arr(items).map(i => i.item) })),
      receipts: Object.values(s.receipts).map(clone), runs: s.runs, last_error: s.last_error,
    };
  }

  /** Resolves when the postbox, the postman and all six inboxes/specialists are empty/idle (settled). */
  async idle() {
    await this.ready;
    while (this._tasks.size) await Promise.allSettled([...this._tasks]);
    await this._saving;
  }

  // ---------------------------------------------------------------- watchers
  _pump() {
    if (this._stopped()) return;
    const s = this.state;
    this._requeuePostman();
    if (!this._busy.postman && s.postbox.length) this._spawn('postman', () => this._runPostman());
    for (const L of LEVELS) if (!this._busy[L] && s.inboxes[L].length) this._spawn(L, () => this._runSpecialist(L));
  }
  _spawn(key, fn) {
    this._busy[key] = true;
    this._settled = false;
    const task = (async () => {
      try { await fn(); }
      catch (e) { this.state.last_error = String(e?.message ?? e).slice(0, 600); this._emit('task_failed', { task: key === 'postman' ? 'postman' : 'L' + key, error: this.state.last_error }); }
      finally { this._busy[key] = false; }
    })().then(() => {
      this._tasks.delete(task);
      this._pump();
      if (!this._tasks.size && !this._hasWork() && !this._settled) { this._settled = true; this._emit('settled', {}); this._save(); }
    });
    this._tasks.add(task);
  }

  _ask(stage, { tier1, tier2, tier3, format }) {
    return (async () => {
      this._inFlight++;
      try {
        const { res, error } = await this._askModel(stage, { tier1, tier2, tier3, format }, { effort: this.config.graphNoteEffort ?? this.opt('effort') });
        if (!res?.out) throw new Error('model call failed: ' + error);
        return answerOf(res.out.text);
      } finally { this._inFlight--; }
    })();
  }
  _tier1(defs, stage) { return (this._tier1s ??= meshTier1s(defs))[stage]; }

  // ---------------------------------------------------------------- items, deliveries, receipts
  _post(item) {
    const s = this.state;
    const it = { id: 'post_' + (++s.post_seq), seq: ++s.seq, at: now(), bounces: 0, hops: 0, depth: 0, direct: false, origin_notes: [], ...item };
    s.postbox.push(it);
    return it;
  }
  _levelItem(base, L) {
    const s = this.state;
    return { delivery: 'dl_' + (++s.delivery_seq), level: L, seq: base.seq ?? ++s.seq, at: base.at ?? now(), about: [], why: '', bounces: 0, hops: 0, ...base };
  }
  _receiptsOf(item) { return arr(item.origin_notes).map(id => this.state.receipts[id]).filter(Boolean); }
  _markDelivery(li, patch) {
    for (const r of this._receiptsOf(li)) {
      for (const d of [...r.deliveries, ...r.ripples]) if (d.id === li.delivery) Object.assign(d, patch);
      this._refreshReceipt(r);
    }
  }
  /** The receipt text follows its deliveries and ripples: rebuilt on every status change once the receipt is applied, failed or applied_rippling. */
  _refreshReceipt(r) { if (r.status === 'applied' || r.status === 'failed' || r.status === 'applied_rippling') r.receipt = this._receiptText(r); }
  _receiptText(r) {
    const failed = r.status === 'failed', rippling = r.status === 'applied_rippling';
    const done = r.deliveries.filter(d => d.status !== 'bounced');
    const rip = r.ripples.length ? ' Ripples: ' + r.ripples.map(x => `L${x.level} ${x.status}`).join(', ') + '.' : '';
    const open = r.ripples.filter(d => d.status === 'queued' || d.status === 'running');
    const waiting = open.length ? open.map(x => `L${x.level} ${x.status}`).join(', ') : 'changes not yet routed';
    const tail = rippling ? ` Deliveries applied. Ripples still in flight: ${waiting}. Not applied yet.` : ` ${failed ? 'Failed' : 'Applied'} at ${r.applied_at}.`;
    const held = r.held?.length ? ' Held, not written (a ripple only links or updates existing nodes): ' + r.held.map(h => `L${h.level} ${h.reason}: ${h.text}`).join(' | ') + '.' : '';
    return `${r.kind[0].toUpperCase() + r.kind.slice(1)} ${r.id} (seq ${r.seq}, ${r.at}) was routed to ${uniq(done.map(d => 'L' + d.level)).join(', ') || 'no level'}. `
      + done.map(d => `L${d.level} ${d.status}: ${d.applied || d.fragment.slice(0, 160)}`).join(' ') + rip + held + tail;
  }
  /**
   * One delivery of a postbox item into a level inbox. A change report's delivery is a ripple and obeys the ripple cap.
   * slot = {part, of}: this delivery's place among the deliveries the postman made for the item in one answer.
   */
  _deliver(post, level, fragment, about, why, slot = { part: 1, of: 1 }) {
    const s = this.state, at = now();
    if (post.type === 'change_report') {
      const depth = (post.depth ?? 0) + 1, pointer = { item: post.id, from_level: post.level };
      const open = arr(post.origin_notes).filter(o => {
        const cap = o === 'full_pass' ? 1 : this.opt('rippleCap');
        return depth <= this.opt('rippleDepth') && (s.ripple_counts[o]?.[level] ?? 0) < cap;
      });
      if (!open.length) {
        for (const r of this._receiptsOf(post)) { r.ripples.push({ id: null, level, from_level: post.level, fragment, status: 'capped', applied: null, at, depth, pointer }); this._refreshReceipt(r); }
        this._emit('capped', { item: post.id, level, depth, origin_notes: post.origin_notes });
        return null;
      }
      for (const o of open) { s.ripple_counts[o] ??= {}; s.ripple_counts[o][level] = (s.ripple_counts[o][level] ?? 0) + 1; }
      const li = this._levelItem({ item: post.id, type: 'ripple', from_level: post.level, fragment, about, why, origin_notes: open, direct: false, depth, seq: post.seq, at: post.at, pointer }, level);
      s.inboxes[level].push(li);
      for (const r of this._receiptsOf(li)) { r.ripples.push({ id: li.delivery, level, from_level: post.level, fragment, status: 'queued', applied: null, at, depth, pointer }); this._refreshReceipt(r); }
      this._emit('delivered', { item: post.id, level, depth, type: 'ripple' });
      return li;
    }
    const type = post.type === 'bounce' ? (post.original_type ?? 'correction') : post.type;
    const source_text = post.source_text ?? str(post.text ?? post.fragment);   // the whole postbox item: the pointer's spans are offsets into it
    const pointer = { item: post.type === 'bounce' ? post.original_item : post.id, part: slot.part, of: slot.of, spans: spansOf(source_text, fragment) };
    const li = this._levelItem({ item: pointer.item, type, fragment, about, why, origin_notes: arr(post.origin_notes), direct: post.direct === true,
      depth: post.depth ?? 0, bounces: post.bounces ?? 0, hops: post.hops ?? 0, seq: post.seq, at: post.at, pointer, source_text,
      ...(post.time_points ? { time_points: post.time_points } : {}), ...(post.hint_kind ? { hint_kind: post.hint_kind } : {}), ...(arr(post.mark).length ? { mark: post.mark } : {}), ...(post.extra ? { extra: post.extra } : {}) }, level);
    if (post.type === 'bounce' || (post.origin_seq !== undefined)) { li.seq = post.origin_seq ?? li.seq; li.at = post.origin_at ?? li.at; }
    s.inboxes[level].push(li);
    for (const r of this._receiptsOf(li)) {
      const list = li.direct ? r.deliveries : r.ripples;
      list.push({ id: li.delivery, level, fragment, status: 'queued', applied: null, at, pointer, ...(post.type !== r.kind || post.id !== r.id ? { via: post.id } : {}) });
      if (r.status === 'queued') r.status = 'routed';
    }
    this._emit('delivered', { item: li.item, level, depth: li.depth, type });
    return li;
  }
  /**
   * The receipt status after its deliveries settle. Anything still carrying the receipt (a note or source, or a change report,
   * ripple or correction on its way anywhere in the mesh) keeps it open. A direct item still on its way leaves the status alone.
   * Once no direct item is pending and every delivery is settled: a failed delivery or ripple makes it 'failed' (final); a ripple
   * still queued or running, or a change report not yet routed, makes it 'applied_rippling' (not final); otherwise 'applied'
   * (final). Capped ripples count as final.
   */
  _checkReceipts(ids) {
    const s = this.state;
    const carrying = id => [...s.postbox, ...arr(s.postman), ...LEVELS.flatMap(L => [...s.inboxes[L], ...arr(s.running[L])])]
      .filter(i => arr(i.origin_notes).includes(id));
    for (const id of uniq(ids)) {
      const r = s.receipts[id];
      if (!r || r.status === 'applied' || r.status === 'failed') continue;
      const pending = carrying(id);
      if (pending.some(i => i.direct)) continue;
      if (!r.deliveries.length || r.deliveries.some(d => d.status === 'queued' || d.status === 'running')) continue;
      const failed = r.deliveries.some(d => d.status === 'failed') || r.ripples.some(d => d.status === 'failed');
      const rippling = pending.length > 0 || r.ripples.some(d => d.status === 'queued' || d.status === 'running');
      const next = failed ? 'failed' : rippling ? 'applied_rippling' : 'applied';
      if (next === r.status) continue;
      r.status = next;
      r.applied_at = next === 'applied_rippling' ? null : now();
      this._refreshReceipt(r);
      this._emit(next === 'applied_rippling' ? 'receipt_rippling' : 'receipt_applied', { id, status: next });
    }
  }

  // ---------------------------------------------------------------- the postman
  _postView(i, graph) {
    const tps = new Map(graph.time_points.map(t => [t.id, t.text]));
    const base = { item: i.id, type: i.type, seq: i.seq, at: i.at };
    if (i.type === 'change_report') return { ...base, from_level: i.level, depth: i.depth, origin_notes: i.origin_notes, changed_count: arr(i.changed).length, changed: arr(i.changed).slice(0, 60) };
    if (i.type === 'bounce') return { ...base, original_item: i.original_item, from_level: i.from_level, fragment: str(i.fragment).slice(0, 8000), why: i.why ?? '', suggested_levels: arr(i.levels) };
    if (i.type === 'source') return { ...base, name: i.name ?? null, time_points: arr(i.time_points).map(id => ({ id, text: tps.get(id) ?? '' })), ...(i.source_error || !arr(i.time_points).length ? { text: i.text.slice(0, 8000) } : {}) };
    return { ...base, text: str(i.text ?? i.fragment).slice(0, 8000), ...(i.hint_level ? { hint_level: i.hint_level, hint_kind: i.hint_kind ?? null } : {}), ...(i.from_level ? { from_level: i.from_level } : {}), ...(arr(i.about).length ? { about: i.about } : {}) };
  }
  _fallbackLevels(i) {
    if (i.hint_level && validLevel(i.hint_level)) return [validLevel(i.hint_level)];
    if (i.type === 'bounce') { const l = arr(i.levels).map(validLevel).filter(x => x && x !== i.from_level); if (l.length) return uniq(l); }
    return LEVELS;
  }
  async _runPostman() {
    const s = this.state;
    const wait = this.opt('postmanWindowMs');
    if (wait > 0) await (this.config.sleep ?? sleep)(wait);   // the batch window: everything that lands meanwhile rides along
    if (this._stopped()) return;
    const batch = s.postbox.splice(0);
    if (!batch.length) return;
    s.postman = batch; s.runs++;
    try { await this._postmanBatch(batch); }
    catch (e) { this._postmanFailed(batch, e); }
  }

  /** A batch the postman could not finish (any throw before its deliveries) goes back to the postbox; after postmanTries it is recorded in s.failed. */
  _postmanFailed(batch, e) {
    const s = this.state;
    const error = String(e?.message ?? e).slice(0, 600);
    s.last_error = error;
    s.postman = null;
    for (const i of batch) i.postman_tries = (i.postman_tries ?? 0) + 1;
    const retry = batch.filter(i => i.postman_tries < this.opt('postmanTries'));
    const capped = batch.filter(i => i.postman_tries >= this.opt('postmanTries'));
    if (retry.length) s.postbox.unshift(...retry);
    if (capped.length) {
      s.failed.push({ level: 'postman', at: now(), error, items: capped.map(i => ({ ...i })) });
      const kept = new Set(retry.flatMap(i => arr(i.origin_notes)));
      for (const id of uniq(capped.flatMap(i => arr(i.origin_notes)))) {
        const r = s.receipts[id];
        if (!r || kept.has(id) || r.status === 'applied' || r.status === 'failed') continue;
        r.status = 'failed'; r.applied_at = now(); this._refreshReceipt(r);
      }
    }
    this._emit(capped.length ? 'postman_capped' : 'postman_retry', { items: batch.map(i => i.id), tries: Math.max(0, ...batch.map(i => i.postman_tries)), error });
  }
  /** Puts back a batch left in s.postman (a previous run died or threw outside its try). Never touches a batch that is running now. */
  _requeuePostman() {
    const s = this.state;
    if (this._busy.postman || !arr(s.postman).length) return;
    s.postbox.unshift(...s.postman); s.postman = null;
  }
  /** Failed postman items from s.failed go back to the postbox with a fresh try count; their receipts are queued again. */
  _restorePostmanItems(items) {
    const s = this.state;
    s.postbox.unshift(...items.map(i => ({ ...i, postman_tries: 0 })));
    for (const id of uniq(items.flatMap(i => arr(i.origin_notes)))) {
      const r = s.receipts[id];
      if (r && r.status === 'failed') { r.status = 'queued'; r.applied_at = null; r.receipt = ''; }
    }
  }
  async _postmanBatch(batch) {
    const s = this.state;
    await this._save();
    this._emit('postman_start', { items: batch.map(i => i.id) });
    for (const it of batch.filter(i => i.type === 'source' && !arr(i.time_points).length)) {
      try { await this._addSource(it); } catch (e) { it.source_error = String(e?.message ?? e).slice(0, 300); this._emit('source_failed', { item: it.id, error: it.source_error }); }
    }
    const defs = await this._dag();
    const graph = await this._graph();
    const ids = graph.nodes.map(n => n.id), idSet = new Set(ids);
    const tier1 = this._tier1(defs, 'graph_note_postman'), tier2 = meshRoster(graph, defs), format = postmanFormat(defs, ids);
    const byId = new Map(batch.map(i => [i.id, i]));
    const got = new Map(batch.map(i => [i.id, []]));   // item id -> [{level, fragment, about, why}]
    const take = d => {
      for (const x of arr(d?.deliveries)) {
        const it = byId.get(str(x?.item)), level = validLevel(x?.level);
        if (!it || !level) continue;
        const list = got.get(it.id), same = list.find(y => y.level === level);
        const about = arr(x.about).filter(a => idSet.has(a));
        if (same) { same.fragment = [same.fragment, str(x.fragment)].filter(Boolean).join('\n'); same.about = uniq([...same.about, ...about]); }   // one delivery per level
        else list.push({ level, fragment: str(x.fragment), about, why: str(x.why).slice(0, 300) });
      }
    };
    const must = i => i.type !== 'change_report';
    /** The raw answer as the postman gave it (fragment, about, why; none), kept as postman_log and as a postman_answer event. */
    const record = (call, d) => {
      const a = { at: now(), run: s.runs, call, items: batch.map(i => i.id),
        deliveries: arr(d?.deliveries).map(x => ({ item: str(x?.item), level: x?.level ?? null, fragment: str(x?.fragment), about: arr(x?.about), why: str(x?.why) })),
        none: arr(d?.none).map(x => ({ item: str(x?.item), why: str(x?.why) })) };
      s.postman_log = [...arr(s.postman_log), a].slice(-POSTMAN_LOG_MAX);
      this._emit('postman_answer', { run: a.run, call, deliveries: a.deliveries, none: a.none });
    };
    const askPostman = async (call, args) => { const d = await this._ask('graph_note_postman', args); record(call, d); take(d); s.last_error = null; };   // a good answer clears the last error
    try { await askPostman(1, { tier1, tier2, tier3: JSON.stringify({ items: batch.map(i => this._postView(i, graph)) }), format }); }
    catch (e) { s.last_error = String(e?.message ?? e).slice(0, 600); this._emit('postman_failed', { items: batch.map(i => i.id), error: s.last_error }); }
    let missing = batch.filter(i => must(i) && !got.get(i.id).length);
    if (missing.length) {   // re-sent once: these must be delivered
      try {
        await askPostman(2, { tier1, tier2, format,
          tier3: JSON.stringify({ must_deliver: true, instruction: 'Each of these items MUST get at least one delivery to the level it most likely belongs to. Do not list them under none.', items: missing.map(i => this._postView(i, graph)) }) });
      } catch (e) { s.last_error = String(e?.message ?? e).slice(0, 600); this._emit('postman_failed', { items: missing.map(i => i.id), error: s.last_error }); }
      missing = batch.filter(i => must(i) && !got.get(i.id).length);
    }
    for (const i of missing) {   // still nothing: delivered to every candidate level, nothing dropped
      const text = str(i.text ?? i.fragment);
      for (const level of this._fallbackLevels(i)) got.get(i.id).push({ level, fragment: text, about: arr(i.about).filter(a => idSet.has(a)), why: 'fallback: the postman named no level' });
      this._emit('postman_fallback', { item: i.id, levels: got.get(i.id).map(d => d.level) });
    }
    let deliveries = 0;
    for (const i of batch) {
      const all = got.get(i.id);
      const list = all.filter(d => !(i.type === 'bounce' && d.level === i.from_level && all.length > 1));   // never back to the level that bounced it, unless it is the only one
      list.forEach((d, k) => { if (this._deliver(i, d.level, d.fragment || str(i.text ?? i.fragment), d.about, d.why, { part: k + 1, of: list.length })) deliveries++; });
      if (i.type === 'change_report' && !all.length) this._emit('change_settled', { item: i.id, level: i.level });
    }
    s.postman = null;
    this._checkReceipts(batch.flatMap(i => arr(i.origin_notes)));
    await this._save();
    this._emit('postman_done', { items: batch.map(i => i.id), deliveries });
  }

  // ---------------------------------------------------------------- the level specialists
  _full(n) { return { id: n.id, kind: n.kind, name: n.name, description: n.description ?? '', fields: n.fields ?? {}, born_from: arr(n.born_from), time_points: arr(n.time_points) }; }
  _itemsView(batch) {
    const seen = new Map();
    for (const i of batch) {
      const v = seen.get(i.item);
      if (v) { if (i.fragment && !v.fragment.includes(i.fragment)) v.fragment += '\n' + i.fragment; v.about = uniq([...v.about, ...arr(i.about)]); if (i.pointer) v.pointers.push(i.pointer); continue; }
      seen.set(i.item, { item: i.item, type: i.type, seq: i.seq, at: i.at, fragment: str(i.fragment).slice(0, 8000), about: arr(i.about), why: i.why ?? '', pointers: i.pointer ? [i.pointer] : [],
        ...(i.from_level ? { from_level: i.from_level } : {}), ...(i.time_points ? { time_points: i.time_points } : {}), ...(i.hint_kind ? { write_as_kind: i.hint_kind } : {}),
        ...(i.bounces ? { bounced_before: true } : {}) });
    }
    return [...seen.values()];
  }
  /** Tier 3 for item batches: only the affected part of the graph. */
  _affectedBody(L, graph, defs, items) {
    const byId = new Map(graph.nodes.map(n => [n.id, n])), tps = new Map(graph.time_points.map(t => [t.id, t.text]));
    const about = uniq(items.flatMap(i => i.about)).filter(id => byId.has(id));
    const aboutSet = new Set(about), near = new Map();
    const nb = (id, how) => { if (!aboutSet.has(id) && byId.has(id) && !near.has(id)) near.set(id, { ...this._compact(byId.get(id)), how }); };
    for (const id of about) {
      for (const p of arr(byId.get(id).born_from)) nb(p, 'parent of ' + id);
      for (const n of graph.nodes) if (arr(n.born_from).includes(id)) nb(n.id, 'child of ' + id);
      for (const x of graph.semantic) { if (x.node === id) nb(x.target, x.relation + ' target of ' + id); if (x.target === id) nb(x.node, x.relation + ' source to ' + id); }
    }
    const text = items.map(i => i.fragment).join('\n').toLowerCase();
    const named = graph.nodes.filter(n => this._levelOf(defs, n) === L && !aboutSet.has(n.id) && str(n.name).trim().length >= 3 && text.includes(str(n.name).trim().toLowerCase()));
    const per = this.opt('timePointsPerNode'), max = this.opt('timePointsMax');
    const cited = uniq([...items.flatMap(i => arr(i.time_points)), ...[...about, ...named.map(n => n.id)].flatMap(id => arr(byId.get(id).time_points).slice(0, per))]).slice(0, max);
    return { level: L, mode: 'items', items, about_nodes: about.map(id => this._full(byId.get(id))), neighbours: [...near.values()], level_nodes_named: named.map(n => this._full(n)),
      links: graph.semantic.filter(x => aboutSet.has(x.node) || aboutSet.has(x.target)).map(x => ({ node: x.node, relation: x.relation, target: x.target })),
      time_points: cited.map(id => ({ id, text: tps.get(id) ?? '' })) };
  }
  /** Tier 3 for a full pass: this level's nodes in parts of PART_SIZE, the compact graph below the level, the time points. */
  _fullBodies(L, graph, defs, items) {
    const size = this.config.graphNotePartSize ?? PART_SIZE, kinds = levelKinds(defs, L);
    const idsByKind = Object.fromEntries(kinds.map(k => [k, graph.nodes.filter(n => n.kind === k).map(n => n.id)]));
    const parts = Math.max(1, ...kinds.map(k => Math.ceil(idsByKind[k].length / size)));
    const below = graph.nodes.filter(n => this._levelOf(defs, n) < L).map(n => this._compact(n));
    const time_points = graph.time_points.map(t => ({ id: t.id, text: t.text }));
    const bodies = [];
    for (let p = 0; p < parts; p++) {
      const partIds = {};
      for (const k of kinds) if (idsByKind[k].length > size) partIds[k] = new Set(idsByKind[k].slice(p * size, (p + 1) * size));
      const here = graph.nodes.filter(n => this._levelOf(defs, n) === L && (!partIds[n.kind] || partIds[n.kind].has(n.id))).map(n => this._full(n));
      bodies.push({ level: L, mode: 'full_pass', ...(parts > 1 ? { part: { part: p + 1, of: parts } } : {}), items, level_nodes: here, graph_below: below, time_points });
    }
    return bodies;
  }

  async _runSpecialist(L) {
    const s = this.state;
    const batch = s.inboxes[L].splice(0);
    if (!batch.length) return;
    s.running[L] = batch;
    for (const i of batch) this._markDelivery(i, { status: 'running' });
    const running_levels = this._runningLevels();
    s.max_parallel = Math.max(s.max_parallel, running_levels.length);
    await this._save();
    this._emit('specialist_start', { level: L, items: batch.map(i => i.item), running_levels });
    const stage = 'graph_note_L' + L;
    const stats = { added: 0, updated: 0, links: 0, rejected: 0, inferred: 0, identity: 0, notes_written: 0, unattached: [], converted: 0, bounced: 0, held: 0 };
    const ctx = { stage, level: L, stats };
    const acc = { changed: new Map(), receipts: new Map(), bounced: new Set() };
    try {
      const defs = await this._dag();
      const graph = await this._graph();
      const items = this._itemsView(batch);
      const tier1 = this._tier1(defs, stage), tier2 = meshRoster(graph, defs), format = specialistFormat(defs, L, graph.nodes.map(n => n.id));
      const bodies = batch.some(i => i.type === 'full_pass') ? this._fullBodies(L, graph, defs, items) : [this._affectedBody(L, graph, defs, items)];
      for (const body of bodies) {
        if (this._stopped()) throw new Error('aborted');
        const decision = await this._ask(stage, { tier1, tier2, tier3: JSON.stringify(body), format });
        await this._locked(() => this._apply(L, defs, batch, decision, ctx, acc));
      }
      const changed = [...acc.changed.values()];
      const origin_notes = uniq(batch.flatMap(i => arr(i.origin_notes)));
      if (changed.length) {
        this._post({ type: 'change_report', level: L, items: uniq(batch.map(i => i.item)), origin_notes, depth: Math.max(0, ...batch.map(i => i.depth ?? 0)), changed });
        this._emit('change_report', { level: L, changed: changed.length, origin_notes });
      }
      for (const i of batch) {
        if (acc.bounced.has(i.delivery)) continue;
        this._markDelivery(i, { status: 'applied', applied: acc.receipts.get(i.item) ?? (changed.length ? `L${L}: ${stats.added} added, ${stats.updated} updated, ${stats.links} linked` : `L${L}: nothing new to write`), done_at: now() });
      }
      s.completed.push({ level: L, at: now(), items: uniq(batch.map(i => i.item)), added: stats.added, updated: stats.updated, links: stats.links, converted: stats.converted, bounced: stats.bounced, notes_written: stats.notes_written });
      s.last_error = null;   // the batch went through: its earlier error is no longer the current one
    } catch (e) {
      const error = String(e?.message ?? e).slice(0, 600);
      s.failed.push({ level: L, at: now(), error, items: batch.map(i => ({ ...i })) });
      s.last_error = error;
      for (const i of batch) if (!acc.bounced.has(i.delivery)) this._markDelivery(i, { status: 'failed', applied: error });
      this._emit('specialist_failed', { level: L, error });
    }
    s.running[L] = null;
    this._checkReceipts(batch.flatMap(i => arr(i.origin_notes)));
    await this._save();
    this._emit('specialist_done', { level: L, items: batch.map(i => i.item), running_levels: this._runningLevels(), added: stats.added, updated: stats.updated, links: stats.links });
  }

  /** A correction postbox item for content this level cannot own (another level's node, nothing to attach to). */
  _forward(L, batch, { level, kind, text, about = [], item = null }, stats) {
    const from = batch.filter(i => i.item === item);
    const src = from.length ? from : batch;
    const hops = Math.max(0, ...src.map(i => i.hops ?? 0)) + 1;
    const origin_notes = uniq(src.flatMap(i => arr(i.origin_notes)));
    if (hops > this.opt('hopsMax')) {   // forwarded too often: kept on the receipt and in the event log, never written by a non-owner
      for (const r of origin_notes.map(id => this.state.receipts[id]).filter(Boolean)) (r.unplaced ||= []).push({ from_level: L, level, text });
      this._emit('unplaced', { level: L, to_level: level, origin_notes, text: text.slice(0, 300) });
      return;
    }
    const top = src.reduce((a, b) => (b.seq > a.seq ? b : a), src[0]);
    this._post({ type: 'correction', text, hint_level: level, hint_kind: kind, about, from_level: L, origin_notes, direct: src.some(i => i.direct), depth: Math.max(0, ...src.map(i => i.depth ?? 0)),
      hops, origin_seq: top?.seq, origin_at: top?.at });
    stats.converted++;
    this._emit('converted', { level: L, to_level: level, kind, origin_notes });
  }

  /** Writes one specialist decision: own-level adds, updates (replace = latest note wins), links; the rest is forwarded. */
  async _apply(L, defs, batch, decision, ctx, acc) {
    const d = decision && typeof decision === 'object' ? decision : {};
    const stats = ctx.stats;
    const g0 = await this._graph();
    const ix0 = indexOf(g0);
    const levelOfKind = k => defs.kinds?.[k]?.level ?? null;
    const view = new Map();
    for (const i of batch) { const v = view.get(i.item); if (!v || i.seq > v.seq) view.set(i.item, i); }
    const describe = (lead, o) => [lead, ...Object.entries(o && typeof o === 'object' ? o : {}).filter(([k, v]) => !['kind', 'node', 'item'].includes(k) && !isEmpty(v)).map(([k, v]) => k.replace(/_/g, ' ') + ': ' + asText(v))].join('\n');
    // Ripples do not invent (directive 65): a ripple may only link or update existing nodes. Its creates, and any write marked inferred,
    // are not written; the text is kept on the receipts of the notes behind it (nothing silently lost).
    const sourcesOf = item => { const src = batch.filter(i => i.item === str(item)); return src.length ? src : batch; };
    const fromRipple = item => { const src = sourcesOf(item); return src.length > 0 && src.every(i => i.type === 'ripple'); };
    const holdRipple = (item, text, reason) => {
      const held = { level: L, reason, text: text.slice(0, 1200) };
      for (const id of uniq(sourcesOf(item).flatMap(i => arr(i.origin_notes)))) { const r = this.state.receipts[id]; if (r) { (r.held ||= []).push(held); this._refreshReceipt(r); } }
      stats.held++;
      this._emit('ripple_held', { level: L, item: str(item) || null, reason });
    };
    // (0) receipts and bounces
    for (const r of arr(d.receipts)) if (view.has(str(r?.item)) && str(r.applied).trim()) acc.receipts.set(r.item, `L${L}: ${str(r.applied).trim().slice(0, 400)}`);
    for (const b of arr(d.bounce)) {
      for (const li of batch.filter(i => i.item === str(b?.item) && !acc.bounced.has(i.delivery))) {
        if (li.type === 'full_pass' || li.type === 'ripple') continue;   // a ripple's content is already in the graph: nothing to send back
        acc.bounced.add(li.delivery); stats.bounced++;
        this._markDelivery(li, { status: 'bounced', applied: `L${L} bounced: ${str(b.why).slice(0, 200)}` });
        const carry = { origin_notes: li.origin_notes, direct: li.direct, depth: li.depth ?? 0, hops: li.hops ?? 0, origin_seq: li.seq, origin_at: li.at, about: li.about, source_text: li.source_text };
        if (!(li.bounces > 0)) {
          this._post({ type: 'bounce', original_item: li.item, original_type: li.type, from_level: L, fragment: li.fragment, why: str(b.why).slice(0, 300), levels: arr(b.levels).map(validLevel).filter(Boolean), bounces: 1, ...carry });
          this._emit('bounced', { item: li.item, level: L, to: 'postman' });
        } else {   // a second bounce: the owner of information (L4) writes it as an information node
          this._post({ type: 'correction', text: li.fragment, hint_level: 4, hint_kind: 'information', from_level: L, bounces: li.bounces + 1, ...carry });
          this._emit('bounced', { item: li.item, level: L, to: 'L4_information' });
        }
      }
    }
    // (1) split own-level from other-level content
    const ownAdds = [], ownUpd = [];
    for (const a of arr(d.add)) {
      const text = describe(`Add ${a?.kind || 'node'} "${str(a?.name)}"`, a);
      if (fromRipple(a?.item)) { holdRipple(a?.item, text, 'create not written: a ripple adds no node'); continue; }
      const lk = levelOfKind(str(a?.kind));
      if (lk === L) ownAdds.push(a);
      else this._forward(L, batch, { level: lk ?? 4, kind: lk ? a.kind : 'information', text, item: a?.item }, stats);
    }
    for (const u of arr(d.update)) {
      if (u?.inferred === true && fromRipple(u?.item)) { holdRipple(u.item, describe(`Update "${str(u?.node)}"`, u), 'inferred write not written'); continue; }
      const n = resolveNode(ix0, str(u?.node));
      if (n && this._levelOf(defs, n) === L) { ownUpd.push(u); continue; }
      if (n) this._forward(L, batch, { level: this._levelOf(defs, n), kind: n.kind, text: describe(`Update ${n.kind} ${n.id} "${n.name}"`, u), about: [n.id], item: u?.item }, stats);
      else this._forward(L, batch, { level: 4, kind: 'information', text: describe(`About "${str(u?.node)}" (no such node)`, u), item: u?.item }, stats);
    }
    // Links carry no item: a batch with a ripple in it cannot attribute an inferred link, so it is held (never written).
    const links = arr(d.links).filter(l => {
      if (l?.inferred !== true || !batch.some(i => i.type === 'ripple')) return true;
      holdRipple(null, describe(`Link "${str(l?.node)}" ${str(l?.relation)} "${str(l?.target)}"`, l), 'inferred link not written');
      return false;
    });
    const plan = toForms({ add: ownAdds, update: ownUpd, links }, g0, { dag: defs, relations: levelRelations(defs, L) });
    stats.inferred += plan.inferred;
    for (const x of plan.unattached) this._forward(L, batch, { level: 4, kind: 'information', text: describe(x.type === 'link' ? 'Link with no node at either end' : 'Unattached ' + x.type, x.item), item: x.item?.item }, stats);
    // (2) new nodes
    const w1 = await this._change(plan.forms, g0, ctx);
    stats.added += w1.written; stats.rejected += w1.rejected;
    // (3) updates against fresh versions: replacements first (latest note wins), then the append-only merge
    const g1 = await this._graph();
    const ix = indexOf(g1), valid = new Set(g1.nodes.map(n => n.id));
    const labelOf = li => { const o = arr(li?.origin_notes).find(x => this.state.receipts[x]); return o ? { label: o, at: this.state.receipts[o].at, seq: this.state.receipts[o].seq } : { label: 'script', at: li?.at ?? now(), seq: 0 }; };
    const byNode = new Map();
    for (const u of plan.updates) { if (!byNode.has(u.node)) byNode.set(u.node, []); byNode.get(u.node).push(u); }
    const upd = [], counts = {};
    for (const [id, list] of byNode) {
      const n = ix.byId.get(id);
      if (!n) continue;
      const cands = [];
      for (const u of list) {
        const who = labelOf(view.get(str(u.item)) ?? (view.size === 1 ? [...view.values()][0] : null));   // no item named: the only item of the batch
        if (typeof u.set_description === 'string' && u.set_description.trim()) cands.push({ field: 'description', value: inferredPrefix(u) + u.set_description.trim(), ...who, item: u.item ?? null });
        const { keep, extra } = fitFields(defs, n.kind, u.set_fields);
        for (const [k, v] of Object.entries(keep)) cands.push({ field: k, value: v, ...who, item: u.item ?? null });
        if (extra.length) u.fields = { ...(u.fields ?? {}), ...Object.fromEntries(Object.entries(u.set_fields ?? {}).filter(([k, v]) => !isEmpty(v) && !(k in keep))) };   // not a field of the kind: text, via the merge
      }
      const prov = this.state.provenance[id] ?? {};
      const rep = resolveReplacements(n, cands, prov);
      const virtual = { ...n, description: 'description' in rep.set ? rep.set.description : n.description, fields: { ...(n.fields ?? {}), ...Object.fromEntries(Object.entries(rep.set).filter(([k]) => k !== 'description')) } };
      let entry = null;
      for (const u of list) {
        const e = mergeUpdate({ ...virtual, version: n.version }, { add_description: u.add_description, add_born_from: u.add_born_from, fields: u.fields, inferred: u.inferred, based_on: u.based_on }, valid, defs, { nameOf: x => ix.byId.get(x), counts });
        if (!e) continue;
        if ('description' in e) virtual.description = e.description;
        for (const [k, v] of Object.entries(e)) if (!['node', 'expected_version', 'description', 'born_from', 'notes'].includes(k)) virtual.fields[k] = v;
        if (e.born_from) virtual.born_from = e.born_from;
        entry = { ...(entry ?? {}), ...e, notes: [entry?.notes, e.notes].filter(Boolean).join('\n') || undefined };
      }
      if (Object.keys(rep.set).length) {   // replacements overwrite the current value; no notes line is written for them (directive 57)
        entry ??= { node: id, expected_version: n.version };
        if ('description' in rep.set && !('description' in entry)) entry.description = rep.set.description;
        for (const [k, v] of Object.entries(rep.set)) if (k !== 'description' && !(k in entry)) entry[k] = v;
        if (Object.keys(rep.prov).length) this.state.provenance[id] = { ...prov, ...rep.prov };
      }
      if (entry) { if (!entry.notes) delete entry.notes; upd.push(entry); }
    }
    stats.identity += counts.identity ?? 0; stats.notes_written += counts.notes ?? 0;
    // (3b) investigator closures (directives 61e, 66), in this level's own write: the flagged nodes of this level get the
    // investigated line; a character closed as an extra gets the role: extra line (the form Binding writes), a character that
    // attached loses its role: extra line (replace_notes: the notes text is replaced whole, nothing else dropped).
    const closing = new Map();
    for (const id of uniq(batch.flatMap(i => arr(i.mark)))) closing.set(id, { mark: true, extra: null, line: null });
    for (const i of batch) if (i.extra) { const t = closing.get(i.extra.node) ?? { mark: false, extra: null, line: null }; t.extra = i.extra.action === 'tag' ? 'tag' : 'untag'; t.line = str(i.extra.line) || null; closing.set(i.extra.node, t); }
    for (const [id, t] of closing) {
      const n = ix.byId.get(id);
      if (!n || this._levelOf(defs, n) !== L) continue;
      const e = upd.find(x => x.node === id);
      const current = String(n.fields?.notes ?? n.notes ?? '').split('\n').map(x => x.trim()).filter(Boolean);
      const hasExtra = current.some(l => ROLE_EXTRA.test(l));
      const adds = [...(e?.notes ? String(e.notes).split('\n').map(x => x.trim()).filter(Boolean) : []), ...(t.mark ? [INVESTIGATED] : [])];
      if (t.extra === 'untag' && hasExtra) {
        // replace: the current lines without the extra tag, plus this closing's own lines (the whole notes text is sent)
        const next = uniq([...current.filter(l => !ROLE_EXTRA.test(l)), ...adds]);
        const entry = e ?? { node: id, expected_version: n.version };
        if (!e) upd.push(entry);
        entry.notes = next.join('\n'); entry.replace_notes = true;
        stats.extra_removed = (stats.extra_removed ?? 0) + 1;
      } else {
        const tag = t.extra === 'tag' && !hasExtra && t.line ? [t.line] : [];
        if (tag.length) stats.extra_tagged = (stats.extra_tagged ?? 0) + 1;
        const appended = uniq([...adds, ...tag]).filter(l => !current.includes(l));
        if (!appended.length) { if (!e && t.mark) stats.investigated = (stats.investigated ?? 0) + 1; continue; }
        if (e) e.notes = appended.join('\n');
        else upd.push({ node: id, expected_version: n.version, notes: appended.join('\n') });
      }
      stats.investigated = (stats.investigated ?? 0) + (t.mark ? 1 : 0);
    }
    attachDeferred(upd, counts, ix, stats);
    if (upd.length) {
      const byKind = {};
      for (const e of upd) (byKind[ix.byId.get(e.node).kind] ||= []).push(e);
      const w2 = await this._change(byKind, g1, ctx);
      stats.updated += w2.written; stats.rejected += w2.rejected;
    }
    // (4) links (pointers; they may point to any level's nodes)
    await this._writeLinks(plan.links, stats, ctx);
    // (5) what changed, for the change report
    const g2 = await this._graph();
    const before = new Map(g0.nodes.map(n => [n.id, n]));
    const had = new Set(g0.semantic.map(x => x.node + '|' + x.relation + '|' + x.target));
    const nameOf = id => g2.nodes.find(n => n.id === id)?.name ?? id;
    for (const n of g2.nodes) {
      const o = before.get(n.id);
      if (!o) { acc.changed.set(n.id, { id: n.id, kind: n.kind, name: n.name, change: 'added', summary: str(n.description).slice(0, 200) }); continue; }
      const diff = [o.description !== n.description ? 'description' : null, JSON.stringify(arr(o.born_from)) !== JSON.stringify(arr(n.born_from)) ? 'born_from' : null,
        ...Object.keys({ ...(o.fields ?? {}), ...(n.fields ?? {}) }).filter(k => JSON.stringify(o.fields?.[k] ?? null) !== JSON.stringify(n.fields?.[k] ?? null))].filter(Boolean);
      if (diff.length && !acc.changed.has(n.id)) acc.changed.set(n.id, { id: n.id, kind: n.kind, name: n.name, change: 'updated', summary: 'changed: ' + diff.join(', ') + (diff.includes('description') ? ' -> ' + str(n.description).slice(0, 160) : '') });
    }
    for (const x of g2.semantic) {
      if (had.has(x.node + '|' + x.relation + '|' + x.target) || acc.changed.has(x.node)) continue;
      const n = g2.nodes.find(y => y.id === x.node);
      acc.changed.set(x.node, { id: x.node, kind: n?.kind ?? null, name: n?.name ?? x.node, change: 'linked', summary: `${x.relation} -> ${nameOf(x.target)}` });
    }
  }
}
