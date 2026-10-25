// Investigator (directives 61, 61b-61e): a background watcher with its OWN flag list, separate from the postman and the six level
// inboxes. It runs alongside the Graph Note mesh (graph-note-mesh.mjs) and never blocks it.
//   1. FLAGS: every node whose notes carry "unresolved: true" and not "investigated: true" (mentions.mjs markUnresolved), plus any
//      node Story Atom flags (story_atom_flags, best effort). The list grows only when a NEW flag appears; a node is queued once.
//      The watcher polls the graph on an interval and on every mesh change (notify()), and idles when the list is empty.
//   2. CALLS: one model call per flag, all in parallel (concurrency cap), fully async. Each call gets the evidence chain (61d):
//      (a) the widened source window around every time point of the flag (mentions.mjs widenedWindow: at least 200 tokens more on
//      each side of the mention window), (b) the related characters and locations (relatedFor): the ones on the same and the
//      neighbouring time points, the ones whose name (or identity member's name) is in the widened text, and for a location flag
//      the location of its time points and their part_of chain upward; capped, nearest first, (c) their notes and earlier versions,
//      (d) the user's notes that mention the flag's name.
//   3. ONE PASS (61e, directive 69): the answer closes the flag and is written AS GIVEN. attach -> a correction with the model's
//      relation, target_id and its full evidence chain (verified per step is recorded info only); open -> a correction that keeps
//      the node as it is, with the steps looked at and the reason. Code never checks or rewrites the model's answer; the evidence
//      rule lives in the prompt. An unparseable answer is a call error. The flag is closed by
//      the mark "investigated: true" on the node (written by the owning level). No retries, no re-queue.
//      A failed call closes the flag too (closed == in) with no correction, so the node stays open and is reported as an error.
//   4. WRITES: never direct. Every result goes into the mesh postbox as a correction whose hint_level is the owning level of the
//      flagged node, so that level's specialist writes it (one writer per level). Only the corrections reach the graph.
//   5. PURE BACKGROUND (61c): no chat lines, no UI, no progress, no report() events. The internal log is JSONL only:
//      <dir>/<project>.jsonl (flag in, call start, call end with the inputs counted and the parsed answer, correction, closed).
import { appendFileSync, mkdirSync } from 'node:fs';
import path from 'node:path';
import { answerOf } from '../pregraph.mjs';
import { schemaBlock, loadDefs, loadPrompt, tier1Text, tieredCall, S } from './schema.mjs';
import { readGraph, canonicalMap } from './binding.mjs';
import { mentionClass, widenedWindow, extraLine } from './mentions.mjs';

export const INV_DEFAULTS = { pollMs: 3000, concurrency: 8, effort: 'medium', relatedMax: 40, versionsMax: 4, logMax: 500 };
export const INVESTIGATOR_RELATIONS = ['refers_to', 'part_of', 'absorb'];
/** The kinds a flag can be attached to (directive 61d: characters and locations present in the scene). */
export const CAST_KINDS = new Set(['characters', 'locations']);
/** The Story Atom flag kinds that can enter the list (directive 65.5): content flags about a node. Every housekeeping kind never enters. */
export const CONTENT_FLAG_KINDS = new Set(['review_finding', 'state_evidence']);
const UNRESOLVED = 'unresolved: true', INVESTIGATED = 'investigated: true';
const ANCESTOR_DEPTH = 4;

const arr = v => Array.isArray(v) ? v : [];
const str = v => typeof v === 'string' ? v : '';
const uniq = list => [...new Set(list)];
const now = () => new Date().toISOString();
const norm = s => String(s ?? '').replace(/\s+/g, ' ').trim().toLowerCase();
const escapeRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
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
    }), 'the chain followed: mention -> scene -> who or where is present -> what the notes say; on open, the steps looked at'),
    reason: S.str('one or two lines; always given, on attach and on open'),
  }, 'one investigator decision');
}

/** The tier-1 text of the investigator call (schema first, then the instructions, then the answer form). */
export function investigatorTier1(defs) {
  return tier1Text({ schema: schemaBlock(defs, { title: 'STORY ATOM SCHEMA - ALL SIX LEVELS' }), prompt: loadPrompt('investigator'), format: investigatorFormat() });
}

/** True when the quote is verbatim (whitespace and case aside) in one of the texts. */
export const quoteIn = (quote, texts) => { const q = norm(quote); return q.length >= 3 && texts.some(t => norm(t).includes(q)); };

/**
 * The related candidates of one flag (directive 61d, lead decision):
 *   time    a character/location on the flag's time points or their neighbours (+-1);
 *   name    a character/location whose name, or the name of a node of its identity group (same_as / born_from), appears verbatim
 *           in the widened windows;
 *   scene   for a location flag: the locations on each of its own time points;
 *   part_of for a location flag: the part_of chain upward from those locations (depth ANCESTOR_DEPTH).
 * Nearest first (the time-point distance to the flag), capped at max. Returns [{node, why, dist}].
 */
export function relatedFor(g, node, windows, { max = INV_DEFAULTS.relatedMax } = {}) {
  const own = arr(node.time_points);
  const ownIdx = own.map(t => g.tpIdx.get(t)).filter(x => x !== undefined);
  const near = new Set();
  for (const i of ownIdx) for (const d of [-1, 0, 1]) { const t = g.tps[i + d]; if (t) near.add(t.id); }
  const distOf = tpIds => Math.min(Infinity, ...tpIds.map(t => { const i = g.tpIdx.get(t); return i === undefined || !ownIdx.length ? Infinity : Math.min(...ownIdx.map(o => Math.abs(i - o))); }));
  const found = new Map();
  const add = (n, why, dist) => {
    if (!n || n.id === node.id || mentionClass(n.name) || !CAST_KINDS.has(n.kind)) return;
    const e = found.get(n.id) ?? { node: n, why: new Set(), dist: Infinity };
    e.why.add(why); e.dist = Math.min(e.dist, dist); found.set(n.id, e);
  };
  const cast = [...g.nodes.values()].filter(n => CAST_KINDS.has(n.kind) && !mentionClass(n.name));
  // (time) on the flag's time points or their neighbours
  for (const n of cast) if (n.time_points.some(t => near.has(t))) add(n, 'time', distOf(n.time_points.filter(t => near.has(t))));
  // (name) names of the identity group, found verbatim in the windows (a window time point gives the distance)
  const canon = canonicalMap(g);
  const groups = new Map();
  for (const n of g.nodes.values()) { const c = canon(n.id); if (!groups.has(c)) groups.set(c, []); groups.get(c).push(n.name); }
  const winTps = uniq(windows.flatMap(w => w.time_points));
  const tpText = new Map(g.tps.map(t => [t.id, norm(t.text)]));
  for (const n of cast) {
    const names = uniq([n.name, ...(groups.get(canon(n.id)) ?? [])].map(norm)).filter(x => x.length >= 3);
    for (const name of names) {
      const re = new RegExp('(^|[^\\p{L}])' + escapeRe(name) + '([^\\p{L}]|$)', 'u');
      const hits = winTps.filter(t => re.test(tpText.get(t) ?? ''));
      if (hits.length) { add(n, 'name', distOf(hits)); break; }
    }
  }
  // (scene, part_of) for a location flag
  if (node.kind === 'locations') {
    const frontier = [];
    for (const n of cast) if (n.kind === 'locations' && n.time_points.some(t => own.includes(t))) { add(n, 'scene', distOf(n.time_points.filter(t => own.includes(t)))); frontier.push({ n, dist: 0 }); }
    const parentsOf = id => uniq([...g.semantic.filter(s => s.node === id && s.relation === 'part_of').map(s => s.target), ...arr(g.parents?.[id]), g.nodes.get(id)?.fields?.parent].filter(p => typeof p === 'string' && g.nodes.get(p)?.kind === 'locations'));
    let level = frontier;
    for (let depth = 0; depth < ANCESTOR_DEPTH && level.length; depth++) {
      const next = [];
      for (const { n, dist } of level) for (const p of parentsOf(n.id)) { const pn = g.nodes.get(p); add(pn, 'part_of', dist); if (pn && !next.some(x => x.n.id === p)) next.push({ n: pn, dist }); }
      level = next;
    }
  }
  return [...found.values()].sort((a, b) => a.dist - b.dist || b.why.size - a.why.size || a.node.id.localeCompare(b.node.id))
    .slice(0, max).map(e => ({ node: e.node, why: [...e.why], dist: e.dist }));
}

/** The open time points of an unresolved node: from its unresolved line (the form markUnresolved writes), else its own time points. */
export function openTimePoints(node) {
  const m = /unresolved: true \(time points: ([^)]*)\)/.exec(notesOf(node));
  return m ? m[1].split(',').map(x => x.trim()).filter(Boolean) : arr(node.time_points);
}

export class Investigator {
  /**
   * project, client (Story Atom: story_atom_graph, story_atom_flags, story_atom_node), ask (the model), config (repairModel,
   * repairMaxTokens, investigator: {...INV_DEFAULTS}), mesh (GraphNoteMesh: correction(), state.receipts), store (state save/load),
   * dir (the JSONL log folder; null = in memory only), signal (abort), sink (row writer; replaces the JSONL file when given).
   */
  constructor({ project, client, ask, config = {}, mesh = null, store = null, dir = null, signal = null, defs = null, sink = null }) {
    Object.assign(this, { project, client, ask, config, mesh, store, signal, defs });
    this.sink = sink;               // optional row writer (studio/state-supabase.mjs createSupabaseLogSink) used instead of the JSONL file
    this.cfg = { ...INV_DEFAULTS, ...(config.investigator ?? {}) };
    this.logFile = dir ? path.join(dir, project + '.jsonl') : null;
    this.flags = new Map();          // flag id (the node id) -> record, every flag ever seen in this project
    this.queue = [];                 // flag ids waiting for a call
    this.seen = new Set();           // flag ids ever queued: never queued twice
    this.counts = { in: 0, closed: 0, attach: 0, open: 0, error: 0, calls: 0 };
    this.timeline = [];              // the last cfg.logMax log rows, for the status route
    this.saFlags = { seen_by_kind: {}, filtered_by_kind: {}, entering: 0 };   // the last Story Atom flag scan (directive 65.5)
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
      flags: [...this.flags.values()].map(f => ({ id: f.id, name: f.name, kind: f.kind, status: f.status, decision: f.decision ?? null, target: f.target ?? null,
        relation: f.relation ?? null, error: f.error ?? null, reason: f.reason ?? null, chain: f.steps ?? [], inputs: f.inputs ?? null })),
      sa_flags: this.saFlags,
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
  /**
   * Story Atom's own flags (best effort; a failed read is logged once and never blocks the scan). Directive 65.5: ALL open flags are
   * counted by kind; only a content flag (CONTENT_FLAG_KINDS) on an open unresolved character or location enters the list. Every
   * housekeeping flag (empty_optional_field and the rest) is filtered out before any call is made.
   */
  async _storyAtomFlagNodes(g) {
    const seen = {}, filtered = {}, ids = [];
    try {
      const sc = (await this.client.call('story_atom_flags', { project_id: this.project }))?.structuredContent ?? {};
      for (const f of arr(Array.isArray(sc) ? sc : sc.flags ?? sc.open)) {
        const kind = str(f?.kind) || 'unknown';
        seen[kind] = (seen[kind] ?? 0) + 1;
        const node = g.nodes.get(f?.node ?? f?.node_id);
        const enters = CONTENT_FLAG_KINDS.has(kind) && node && CAST_KINDS.has(node.kind) && isOpenFlag(node);
        if (!enters) { filtered[kind] = (filtered[kind] ?? 0) + 1; continue; }
        ids.push(node.id);
      }
    } catch (e) { this._logOnce('sa_flags', { type: 'sa_flags_unavailable', error: String(e?.message ?? e).slice(0, 200) }); }
    this.saFlags = { seen_by_kind: seen, filtered_by_kind: filtered, entering: ids.length };
    return ids;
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
    // an answer that is not an object cannot be read at all: a call error (logged, the flag closes with the error), never a rewrite
    if (!answer || typeof answer !== 'object' || Array.isArray(answer)) throw new Error('answer not parseable');
    const verdict = this._verdict(answer, body);
    f.inputs = { windows: body.windows.length, window_chars: body.windows.reduce((n, w) => n + w.window.length, 0),
      window_tokens: body.windows.map(w => ({ time_point: w.time_point, base: w.tokens.base, left: w.tokens.left, right: w.tokens.right })),
      related: body.related.length, related_ids: body.related.slice(0, 30).map(r => ({ id: r.id, why: r.why })), versions: Object.keys(body.versions).length,
      user_notes: body.user_notes.length };
    this._log({ type: 'call_end', id: f.id, tokens: { input: out.input ?? null, output: out.output ?? null }, inputs: f.inputs,
      answer: { decision: answer?.decision ?? null, relation: answer?.relation ?? null, target_id: answer?.target_id ?? null, evidence_chain: arr(answer?.evidence_chain), reason: answer?.reason ?? null } });
    await this._post(f, verdict, g);
    this._close(f, verdict, answer);
  }

  async _dag() { return (this.defs ??= await loadDefs()); }
  _levelOfKind(kind) { return this.defs?.kinds?.[kind]?.level ?? null; }

  /** The evidence (61d): widened windows, related characters and locations, versions, user notes. */
  async _evidence(g, f) {
    const node = g.nodes.get(f.id);
    const own = arr(node.time_points);
    const windows = own.map(tp => { const w = widenedWindow(g, tp); return w && { time_point: tp, ...w }; }).filter(Boolean);
    const related = relatedFor(g, node, windows, { max: this.cfg.relatedMax });
    const relatedIds = new Set(related.map(r => r.node.id));
    const links = g.semantic.filter(s => s.node === node.id || relatedIds.has(s.node)).slice(0, 200)
      .map(s => ({ node: s.node, relation: s.relation, target: s.target }));
    const versions = await this._versions([node, ...related.slice(0, this.cfg.versionsMax).map(r => r.node)]);
    const userNotes = this._userNotes(node.name);
    return {
      flag: { id: node.id, kind: node.kind, name: node.name, description: str(node.description).slice(0, 600), notes: notesOf(node).slice(0, 400), time_points: own },
      windows: windows.map(w => ({ time_point: w.time_point, window: w.text, time_points: w.time_points, tokens: { base: w.base_tokens, left: w.left_tokens, right: w.right_tokens } })),
      related: related.map(({ node: n, why }) => ({ id: n.id, kind: n.kind, name: n.name, description: str(n.description).slice(0, 300), notes: notesOf(n).slice(0, 300),
        time_points: n.time_points.filter(t => windows.some(w => w.time_points.includes(t)) || own.includes(t)), why })),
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

  /**
   * Directive 69: the model's answer is written as given. attach -> its relation, target_id and every evidence step; anything
   * else closes as open. Code never checks the target or the quotes: steps carry verified (quote verbatim in the windows) as
   * RECORDED INFO only, and the write goes through with whatever the model gave.
   */
  _verdict(answer, body) {
    const a = answer && typeof answer === 'object' ? answer : {};
    const related = new Map(body.related.map(r => [r.id, r]));
    const texts = body.windows.map(w => w.window);
    // every step the model gave is kept (directive 69): a step with no quote is recorded as it is; a non-object element as raw
    const steps = arr(a.evidence_chain).map(s => s && typeof s === 'object'
      ? { time_point: str(s?.time_point), quote: str(s?.quote), step: str(s?.step), verified: quoteIn(str(s?.quote), texts) }
      : { raw: String(s) });
    const target = str(a.target_id);
    const reason = str(a.reason).slice(0, 300);
    if (a.decision === 'attach') {
      return { decision: 'attach', relation: str(a.relation), target, target_name: related.get(target)?.name ?? null, chain: steps, steps, reason };
    }
    return { decision: 'open', reason, chain: [], steps };
  }

  /** The correction into the mesh postbox: the owning level's specialist writes the link, and the mark closes the flag. */
  async _post(f, v, g) {
    if (!this.mesh) return;
    const trail = v.chain.map(s => s.raw !== undefined ? s.raw : `${s.time_point}: "${s.quote}"${s.step ? ' (' + s.step + ')' : ''}`).join(' | ');
    const text = v.decision === 'attach'
      ? `Investigator (flag ${f.id}): ${v.relation} ${v.target} "${v.target_name ?? ''}". Evidence: ${trail}. Write this link on ${f.id}. The flag is closed by the mark on ${f.id}.`
      : `Investigator (flag ${f.id}): the evidence does not support one target for "${f.name}"; it stays as it is (${f.kind} node). The flag is closed by the mark on ${f.id}.${v.reason ? ' ' + v.reason : ''}`;
    const level = this._levelOfKind(g.nodes.get(f.id)?.kind ?? f.kind) ?? 4;
    const node = g.nodes.get(f.id);
    // directive 66: a character closed as an extra is tagged; a character that attached is untagged; locations get no tag
    const extra = node?.kind !== 'characters' ? null
      : v.decision === 'open' ? { node: f.id, action: 'tag', line: extraLine(openTimePoints(node)) }
      : { node: f.id, action: 'untag' };
    f.extra = extra?.action ?? null;
    await this.mesh.correction({ text, hint_level: level, hint_kind: f.kind, about: uniq([f.id, ...(v.target ? [v.target] : [])]), mark: [f.id], extra });
    this._log({ type: 'correction', id: f.id, decision: v.decision, to_level: level });
  }

  _close(f, v) {
    f.status = 'closed'; f.closed_at = now();
    f.decision = v.decision; f.relation = v.relation ?? null; f.target = v.target ?? null;
    f.steps = v.steps; f.reason = v.reason;
    this.counts.closed++; this.counts[v.decision]++;
    this._log({ type: 'closed', id: f.id, name: f.name, decision: v.decision, relation: f.relation, target: f.target, steps: v.steps, reason: v.reason });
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
    if (this.sink) { this.sink(row); return; }
    if (!this.logFile) return;
    try { mkdirSync(path.dirname(this.logFile), { recursive: true }); appendFileSync(this.logFile, JSON.stringify(row) + '\n'); }
    catch { /* the log never blocks the watcher */ }
  }
  _logOnce(key, ev) { this._onceKeys ??= new Set(); if (this._onceKeys.has(key)) return; this._onceKeys.add(key); this._log(ev); }
}
