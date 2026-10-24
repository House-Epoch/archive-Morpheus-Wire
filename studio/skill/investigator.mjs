// Investigator (directives 61, 61b-61e): a background watcher with its OWN flag list, separate from the postman and the six level
// inboxes. It runs alongside the Graph Note mesh (graph-note-mesh.mjs) and never blocks it.
//   1. FLAGS: every node whose notes carry "unresolved: true" and not "investigated: true" (mentions.mjs markUnresolved), plus any
//      node Story Atom flags (story_atom_flags, best effort). The list grows only when a NEW flag appears; a node is queued once.
//      The watcher polls the graph on an interval and on every mesh change (notify()), and idles when the list is empty.
//   2. CALLS: one model call per flag, all in parallel (concurrency cap), fully async. Each call gets the evidence chain (61d):
//      (a) the widened source window (mentions.mjs WIDE) around every time point of the flag, (b) the related nodes on the same and
//      the neighbouring time points, with their notes and earlier versions, (c) the user's notes that mention the flag's name.
//   3. ONE PASS (61e): the answer closes the flag. attach (a verbatim quote backs it) -> a correction with the link and the evidence
//      chain; open -> a correction that keeps the node as it is and marks it "investigated: true". No retries, no re-queue.
//      A failed call closes the flag too (closed == in) with no correction, so the node stays open and is reported as an error.
//   4. WRITES: never direct. Every result goes into the mesh postbox as a correction whose hint_level is the owning level of the
//      flagged node, so that level's specialist writes it (one writer per level). Only the corrections reach the graph.
//   5. PURE BACKGROUND (61c): no chat lines, no UI, no progress, no report() events. The internal log is JSONL only:
//      <dir>/<project>.jsonl (flag in, call start, call end, result, closed).
import { appendFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';
import { answerOf } from '../pregraph.mjs';
import { schemaBlock, loadDefs, loadPrompt, tier1Text, tieredCall, S } from './schema.mjs';
import { readGraph } from './binding.mjs';
import { mentionClass, windowFor, WIDE } from './mentions.mjs';

export const INV_DEFAULTS = { pollMs: 3000, concurrency: 8, effort: 'medium', relatedMax: 40, versionsMax: 4, logMax: 500 };
export const INVESTIGATOR_RELATIONS = ['refers_to', 'part_of', 'absorb'];
const UNRESOLVED = 'unresolved: true', INVESTIGATED = 'investigated: true';

const arr = v => Array.isArray(v) ? v : [];
const str = v => typeof v === 'string' ? v : '';
const uniq = list => [...new Set(list)];
const now = () => new Date().toISOString();
const norm = s => String(s ?? '').replace(/\s+/g, ' ').trim().toLowerCase();
const notesOf = n => String(n?.fields?.notes ?? n?.notes ?? '');
/** A node the investigator must look at: an open unresolved line and no "investigated" line. */
export const isOpenFlag = n => notesOf(n).includes(UNRESOLVED) && !notesOf(n).includes(INVESTIGATED);

/** The answer form (schema-first, form-based, directive 61): one decision per flag, the chain it followed, the reason. */
export function investigatorFormat() {
  return S.obj({
    decision: S.enum(['attach', 'open'], 'attach only when the evidence backs one related node; otherwise open'),
    relation: S.enum([...INVESTIGATOR_RELATIONS, 'none'], 'refers_to | part_of | absorb when attach; none when open'),
    target_id: S.str('id of ONE related node the flag is attached to; empty when open'),
    evidence_chain: S.arr(S.obj({
      time_point: S.str('time point id'), quote: S.str('verbatim words from that time point window'), step: S.str('one line: what this step shows'),
    }), 'the chain followed: mention -> scene -> who or where is present -> what the notes say'),
    reason: S.str('one or two lines'),
  }, 'one investigator decision');
}

/** The tier-1 text of the investigator call (schema first, then the instructions, then the answer form). */
export function investigatorTier1(defs) {
  return tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - ALL SIX LEVELS' }), prompt: loadPrompt('investigator'), format: investigatorFormat() });
}

/** True when the quote is verbatim (whitespace and case aside) in one of the texts. */
export const quoteIn = (quote, texts) => { const q = norm(quote); return q.length >= 3 && texts.some(t => norm(t).includes(q)); };

export class Investigator {
  /**
   * project, client (Story Atom: story_atom_graph, story_atom_flags, story_atom_node), ask (the model), config (repairModel,
   * repairMaxTokens, investigator: {...INV_DEFAULTS}), mesh (GraphNoteMesh: correction(), state.receipts), store (state save/load),
   * dir (the JSONL log folder; null = in memory only), signal (abort).
   */
  constructor({ project, client, ask, config = {}, mesh = null, store = null, dir = null, signal = null, defs = null }) {
    Object.assign(this, { project, client, ask, config, mesh, store, signal, defs });
    this.cfg = { ...INV_DEFAULTS, ...(config.investigator ?? {}) };
    this.logFile = dir ? path.join(dir, project + '.jsonl') : null;
    this.flags = new Map();          // flag id (the node id) -> record, every flag ever seen in this project
    this.queue = [];                 // flag ids waiting for a call
    this.seen = new Set();           // flag ids ever queued: never queued twice
    this.counts = { in: 0, closed: 0, attach: 0, open: 0, error: 0, calls: 0 };
    this.timeline = [];              // the last cfg.logMax log rows, for the status route
    this.tasks = new Set();
    this.running = false;
    this.timer = null;
    this._polling = false;
    this._again = false;
    this._tier1 = null;
    this._saving = Promise.resolve();
    this.ready = this._load();
  }

  async _load() {
    const saved = await this.store?.load?.();
    if (!saved || saved.project !== this.project) return;
    this.seen = new Set(arr(saved.seen));
    this.counts = { ...this.counts, ...(saved.counts ?? {}) };
    for (const f of arr(saved.flags)) {
      // a call that was running when the process died is asked again from the queue (its flag was never closed)
      if (f.status === 'running') { f.status = 'queued'; this.queue.push(f.id); }
      this.flags.set(f.id, f);
    }
    for (const id of arr(saved.queue)) if (!this.queue.includes(id) && this.flags.get(id)?.status === 'queued') this.queue.push(id);
  }
  _save() {
    const snapshot = JSON.parse(JSON.stringify({ project: this.project, seen: [...this.seen], counts: this.counts, queue: [...this.queue], flags: [...this.flags.values()] }));
    this._saving = this._saving.then(() => this.store?.save?.(snapshot)).catch(() => undefined);
    return this._saving;
  }

  // ---------------------------------------------------------------- public API
  /** Starts the watcher (called when the Graph Note mesh starts). Idempotent. */
  async start() {
    await this.ready;
    if (this.running) return this.status();
    this.running = true;
    this.timer = setInterval(() => { this.poll().catch(e => this._log({ type: 'poll_failed', error: String(e?.message ?? e).slice(0, 300) })); }, this.cfg.pollMs);
    this.timer.unref?.();
    await this.poll();
    return this.status();
  }
  stop() { this.running = false; clearInterval(this.timer); this.timer = null; }
  /** A mesh change happened: look at the graph again now (coalesced; never runs two scans at once). */
  notify() { if (this.running) this.poll().catch(() => undefined); }
  /** Resolves when no call is in flight and the queue is empty. */
  async idle() {
    await this.ready;
    while (this._polling || this.tasks.size || this.queue.length) {
      if (this._polling) { await this._pollP.catch(() => undefined); continue; }
      if (this.tasks.size) { await Promise.allSettled([...this.tasks]); continue; }
      this._drain();
    }
    await this._saving;
  }

  status() {
    const settled = this.queue.length === 0 && this.tasks.size === 0;
    return {
      project: this.project, running: this.running, settled, queued: this.queue.length, in_flight: this.tasks.size,
      counts: { ...this.counts, open_flags: [...this.flags.values()].filter(f => f.status !== 'closed').length },
      flags: [...this.flags.values()].map(f => ({ id: f.id, name: f.name, kind: f.kind, status: f.status, decision: f.decision ?? null, target: f.target ?? null, relation: f.relation ?? null, error: f.error ?? null })),
      timeline: this.timeline.slice(-60),
    };
  }

  // ---------------------------------------------------------------- the watcher
  /** Reads the graph, queues the NEW flags, starts calls up to the cap. */
  poll() {
    if (this._polling) { this._again = true; return this._pollP; }
    this._polling = true;
    this._pollP = (async () => {
      try {
        do { this._again = false; await this._scan(); } while (this._again);
      } finally { this._polling = false; }
    })();
    return this._pollP;
  }
  async _scan() {
    const g = await readGraph({ client: this.client, project: this.project });
    const found = new Map();   // flag id -> {node, source}
    for (const n of g.nodes.values()) if (isOpenFlag(n)) found.set(n.id, { node: n, source: 'unresolved' });
    for (const id of await this._storyAtomFlagNodes(g)) if (!found.has(id)) found.set(id, { node: g.nodes.get(id), source: 'story_atom' });
    let added = 0;
    for (const [id, { node, source }] of found) {
      if (this.seen.has(id) || !node) continue;
      this.seen.add(id);
      const f = { id, name: node.name, kind: node.kind, time_points: node.time_points, source, status: 'queued', in_at: now() };
      this.flags.set(id, f); this.queue.push(id); this.counts.in++; added++;
      this._log({ type: 'flag_in', id, name: node.name, kind: node.kind, source, queued: this.queue.length });
    }
    if (added) await this._save();
    this._drain();
  }
  /** Story Atom's own flags, best effort: a read that fails is logged once per poll and never blocks the scan. */
  async _storyAtomFlagNodes(g) {
    try {
      const sc = (await this.client.call('story_atom_flags', { project_id: this.project }))?.structuredContent ?? {};
      return arr(Array.isArray(sc) ? sc : sc.flags).map(f => f?.node_id ?? f?.node ?? null).filter(id => typeof id === 'string' && g.nodes.has(id));
    } catch (e) { this._logOnce('sa_flags', { type: 'sa_flags_unavailable', error: String(e?.message ?? e).slice(0, 200) }); return []; }
  }
  _drain() {
    while (this.tasks.size < this.cfg.concurrency && this.queue.length) {
      const id = this.queue.shift();
      const f = this.flags.get(id);
      if (!f || f.status !== 'queued') continue;
      f.status = 'running';
      const task = this._investigate(f).catch(e => this._fail(f, e)).finally(() => { this.tasks.delete(task); this._drain(); this._save(); });
      this.tasks.add(task);
    }
  }

  // ---------------------------------------------------------------- one flag, one pass
  async _investigate(f) {
    this.counts.calls++;
    this._log({ type: 'call_start', id: f.id, name: f.name });
    const g = await readGraph({ client: this.client, project: this.project });
    const body = await this._evidence(g, f);
    const defs = await this._dag();
    const { out } = await tieredCall(this.ask, { callType: 'investigator', tier1: this._tier1 ??= investigatorTier1(defs), tier3: JSON.stringify(body),
      format: investigatorFormat(), model: this.config.repairModel, effort: this.cfg.effort, maxTokens: this.config.repairMaxTokens, signal: this.signal, config: this.config });
    if (!out) throw new Error('model call failed');
    const answer = answerOf(out.text);
    this._log({ type: 'call_end', id: f.id, tokens: { input: out.input ?? null, output: out.output ?? null } });
    const verdict = this._verdict(answer, body);
    await this._post(f, verdict, g);
    this._close(f, verdict, answer);
  }

  async _dag() { return (this.defs ??= await loadDefs()); }
  _levelOfKind(kind) { return this.defs?.kinds?.[kind]?.level ?? null; }

  /** The evidence chain (61d): widened windows, related nodes on the same and neighbouring time points, versions, user notes. */
  async _evidence(g, f) {
    const node = g.nodes.get(f.id);
    const own = arr(node.time_points);
    const windows = own.map(tp => ({ time_point: tp, window: windowFor(g, tp, WIDE) }));
    const near = new Set();
    for (const tp of own) { const i = g.tpIdx.get(tp); for (const d of [-1, 0, 1]) { const t = g.tps[i + d]; if (t) near.add(t.id); } }
    const related = [...g.nodes.values()]
      .filter(n => n.id !== node.id && !mentionClass(n.name) && n.time_points.some(t => near.has(t)))
      .map(n => ({ n, shared: n.time_points.filter(t => own.includes(t)).length }))
      .sort((a, b) => b.shared - a.shared || a.n.id.localeCompare(b.n.id)).slice(0, this.cfg.relatedMax).map(x => x.n);
    const links = g.semantic.filter(s => s.node === node.id || related.some(r => r.id === s.node)).slice(0, 200)
      .map(s => ({ node: s.node, relation: s.relation, target: s.target }));
    const versions = await this._versions([node, ...related.slice(0, this.cfg.versionsMax)]);
    const userNotes = this._userNotes(node.name);
    return {
      flag: { id: node.id, kind: node.kind, name: node.name, description: str(node.description).slice(0, 600), notes: notesOf(node).slice(0, 400), time_points: own },
      windows: windows.map(w => ({ time_point: w.time_point, window: w.window })),
      related: related.map(n => ({ id: n.id, kind: n.kind, name: n.name, description: str(n.description).slice(0, 300), notes: notesOf(n).slice(0, 300),
        time_points: n.time_points.filter(t => near.has(t)) })),
      links, versions, user_notes: userNotes,
    };
  }
  /** Earlier versions of a node from Story Atom (best effort; a failed read leaves the list empty for that node). */
  async _versions(nodes) {
    const out = {};
    for (const n of nodes) {
      try {
        const sc = (await this.client.call('story_atom_node', { project_id: this.project, node: n.id }))?.structuredContent ?? {};
        const list = arr(sc.versions ?? sc.node?.versions);
        if (list.length) out[n.id] = list.slice(-3).map(v => ({ version: v.version ?? null, description: str(v.description).slice(0, 300), notes: str(v.fields?.notes ?? '').slice(0, 200) }));
      } catch { /* no versions for this node */ }
    }
    return out;
  }
  /** The user's notes that mention the flag's name, as the mesh routed them (receipt fragments). */
  _userNotes(name) {
    const want = norm(name);
    if (!want || !this.mesh?.state?.receipts) return [];
    const out = [];
    for (const r of Object.values(this.mesh.state.receipts)) {
      for (const d of arr(r.deliveries)) if (norm(d.fragment).includes(want)) out.push({ item: r.id, kind: r.kind, fragment: str(d.fragment).slice(0, 300) });
    }
    return out.slice(0, 10);
  }

  /** attach only when the answer names one related node and at least one quote is verbatim in the window; anything else is open. */
  _verdict(answer, body) {
    const a = answer && typeof answer === 'object' ? answer : {};
    const related = new Map(body.related.map(r => [r.id, r]));
    const texts = body.windows.map(w => w.window);
    const chain = arr(a.evidence_chain).filter(s => s && typeof s.quote === 'string' && s.quote.trim());
    const backed = chain.filter(s => quoteIn(s.quote, texts));
    const target = str(a.target_id);
    if (a.decision === 'attach' && INVESTIGATOR_RELATIONS.includes(a.relation) && related.has(target) && backed.length) {
      return { decision: 'attach', relation: a.relation, target, target_name: related.get(target).name, chain: backed, reason: str(a.reason).slice(0, 300) };
    }
    return { decision: 'open', reason: str(a.reason).slice(0, 300), rejected: a.decision === 'attach' ? 'attach without a valid target or verbatim evidence' : null,
      chain: backed };
  }

  /** The correction into the mesh postbox: the owning level's specialist writes the link, and the investigated line. */
  async _post(f, v, g) {
    if (!this.mesh) return;
    const trail = v.chain.map(s => `${s.time_point}: "${s.quote}"${s.step ? ' (' + s.step + ')' : ''}`).join(' | ');
    const text = v.decision === 'attach'
      ? `Investigator (flag ${f.id}): ${v.relation} ${v.target} "${v.target_name}". Evidence: ${trail}. Write this link on ${f.id}, then add the line "investigated: true" to the notes of ${f.id}.`
      : `Investigator (flag ${f.id}): the evidence does not support one target for "${f.name}"; it stays as it is (${f.kind} node). Add the line "investigated: true" to the notes of ${f.id}.${v.reason ? ' ' + v.reason : ''}`;
    const level = this._levelOfKind(g.nodes.get(f.id)?.kind ?? f.kind) ?? 4;
    await this.mesh.correction({ text, hint_level: level, hint_kind: f.kind, about: uniq([f.id, ...(v.target ? [v.target] : [])]) });
    this._log({ type: 'correction', id: f.id, decision: v.decision, to_level: level });
  }

  _close(f, v, answer) {
    f.status = 'closed'; f.closed_at = now();
    f.decision = v.decision; f.relation = v.relation ?? null; f.target = v.target ?? null;
    f.chain = v.chain.map(s => ({ time_point: s.time_point, quote: s.quote })); f.reason = v.reason ?? str(answer?.reason).slice(0, 300);
    this.counts.closed++; this.counts[v.decision]++;
    this._log({ type: 'closed', id: f.id, name: f.name, decision: v.decision, relation: f.relation, target: f.target, chain: f.chain, rejected: v.rejected ?? null });
  }
  _fail(f, e) {
    // one pass: the flag closes on an error too (no retry); the node is left as it was and reported as an error
    f.status = 'closed'; f.closed_at = now(); f.decision = 'error'; f.error = String(e?.message ?? e).slice(0, 300);
    this.counts.closed++; this.counts.error++;
    this._log({ type: 'closed', id: f.id, name: f.name, decision: 'error', error: f.error });
  }

  // ---------------------------------------------------------------- the internal log (JSONL only)
  _log(ev) {
    const row = { at: now(), project: this.project, ...ev };
    this.timeline.push(row);
    if (this.timeline.length > this.cfg.logMax) this.timeline.splice(0, this.timeline.length - this.cfg.logMax);
    if (!this.logFile) return;
    try { mkdirSync(path.dirname(this.logFile), { recursive: true }); appendFileSync(this.logFile, JSON.stringify(row) + '\n'); }
    catch { /* the log never blocks the watcher */ }
  }
  _logOnce(key, ev) { this._onceKeys ??= new Set(); if (this._onceKeys.has(key)) return; this._onceKeys.add(key); this._log(ev); }
}
