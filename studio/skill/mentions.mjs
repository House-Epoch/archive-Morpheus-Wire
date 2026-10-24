// Graph Binding Round 1 mention calls for characters and locations (directive 53, AMEND 53b, OVERRIDE 8 = directive 58).
// No extra loops: the mention calls run in the Round 1 wave, in parallel with the grouping calls (binding.mjs runRound1).
//   1. MENTIONS: every time point of every mention node (pronoun or vague description, see mentionClass) goes to the model with a
//      verbatim source window around it (~200 tokens) and the named nodes of that kind present in the window. The model says which
//      named node it is, with the exact words that show it, or leaves it unresolved. Calls are small (MENTION_CHUNK) so they end
//      inside the Round 1 wave.
//   2. WRITES (after the Round 1 groups are written, so targets are canonicalised): a resolution is a time-scoped refers_to link
//      (mention node -> canonical identity, at that time point) plus the evidence as a notes line (the character absorbs that
//      mention). A mention node whose every time point refers to one identity is linked to it as a whole (born_from / same_as).
//   3. MARK: every mention node with time points still unresolved is marked on the node (notes): `unresolved: true` and, for
//      characters, `role: extra` (AMEND 53b: a mention without evidence is a background extra, never a main character).
// Per-round rows ('binding_loop' records R1 and R2, emitLoop) carry the counts; no cost is tracked (AMEND 55g).
// Nothing is deleted, renamed or split; every model write goes through story_atom_change and lands as a link or as text.
//
// DETECTOR (mentionClass): a node name is
//   'pronoun' when every word of it is a pronoun (he, him, his, she, her, I, you, they, them, we, it, here, there, ...);
//   'vague'   when, after an optional leading determiner (a, an, the, this, that, these, those, some, another, one, every, each,
//             all, any, his, her, their, my, your, our, its, no, other), no word starts with a capital letter except bare titles
//             (Commander, Master, Madame, Officer, ...): "a man", "the commander", "this room", "Commander", "men", "pavilion";
//             an ALL-CAPS name (a screenplay cue or heading) is judged by its words after a determiner: THE MAN, AN OLDER WOMAN are
//             vague, THE LAST LIGHT BAR is a name;
//   null      otherwise (a name: "Commander Zhao", "the Marshalling Commander Zhao", "Mei-er", "A-Qiao", "JULIE").
import {
  readGraph, callBinding, writeNotes, send, newTally, recordWrite, chunkOf, uniq, canonicalMap, charParents, writeFacts,
  windowAt, namesAny, contextAt, WIDE, parentChainOf, unplacedText,
} from './binding.mjs';
import { PRONOUNS, personalName } from './schema.mjs';

export const MENTION_CHUNK = 12;      // mentions per call: small calls, many in parallel, so the mention calls end inside the Round 1 wave
export const WINDOW = { before: 4, after: 1, words: 150 };   // ~200 tokens of source around a mention
const PLACE_POINTERS = ['here', 'there', 'inside', 'outside', 'upstairs', 'downstairs', 'this', 'that', 'everywhere', 'somewhere', 'nowhere'];
const POINTER_WORDS = new Set([...PRONOUNS, ...PLACE_POINTERS]);
const DETERMINERS = new Set(['a', 'an', 'the', 'this', 'that', 'these', 'those', 'some', 'another', 'one', 'every', 'each', 'all', 'any', 'his', 'her', 'their', 'my', 'your', 'our', 'its', 'no', 'other']);
const BARE_TITLES = new Set(['commander', 'master', 'madame', 'madam', 'mistress', 'merchant', 'officer', 'captain', 'general', 'marshal', 'magistrate', 'lord', 'lady', 'sir',
  'doctor', 'dr', 'mr', 'mrs', 'ms', 'miss', 'elder', 'sister', 'brother', 'aunt', 'auntie', 'uncle', 'father', 'mother', 'teacher', 'boss', 'chief', 'young', 'old']);

/** 'pronoun' | 'vague' | null (a name). See the DETECTOR note above. */
export function mentionClass(name) {
  const words = String(name ?? '').normalize('NFKC').trim().split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  if (!words.length) return 'vague';
  const low = words.map(w => w.toLowerCase());
  if (low.every(w => POINTER_WORDS.has(w))) return 'pronoun';
  if (words.some(w => /\p{Ll}/u.test(w)) === false && words.join('').length > 1) {   // ALL CAPS: judged by its words after a determiner
    const rest = DETERMINERS.has(low[0]) ? words.slice(1) : words;
    return rest.length && !personalName(rest.join(' ')).descriptor ? null : 'vague';
  }
  const rest = DETERMINERS.has(low[0]) ? words.slice(1) : words;
  const named = rest.some(w => /^\p{Lu}/u.test(w) && !BARE_TITLES.has(w.toLowerCase()));
  return named ? null : 'vague';
}

/** The mention view of one kind: nodes, canonical map, mention nodes with their open (unresolved) time points, counts. */
export function mentionState(g, kind) {
  const canon = canonicalMap(g);
  const nodes = g.byKind(kind);
  const refers = new Map();   // node -> Map(time point -> target)
  for (const s of g.semantic) {
    if (s.relation !== 'refers_to' || g.nodes.get(s.node)?.kind !== kind) continue;
    if (!refers.has(s.node)) refers.set(s.node, new Map());
    for (const t of s.time_points ?? []) refers.get(s.node).set(t, s.target);
  }
  const linked = id => canon(id) !== id;
  const mentions = [], counts = { nodes: nodes.length, identities: 0, pronoun_nodes: 0, vague_nodes: 0, open_pronoun_nodes: 0, open_vague_nodes: 0,
    mentions: 0, mentions_resolved: 0, mentions_open: 0, linked_mention_nodes: 0, mixed_mention_nodes: 0 };
  const roots = new Set();
  const open = new Map();
  for (const n of nodes) {
    roots.add(canon(n.id));
    const cls = mentionClass(n.name);
    if (!cls) continue;
    counts[cls + '_nodes']++;
    const own = n.time_points ?? [];
    counts.mentions += own.length;
    if (linked(n.id)) { counts.mentions_resolved += own.length; counts.linked_mention_nodes++; continue; }
    const r = refers.get(n.id) ?? new Map();
    const left = own.filter(t => !r.has(t));
    counts.mentions_resolved += own.length - left.length;
    counts.mentions_open += left.length;
    if (r.size && uniq([...r.values()].map(canon)).length > 1) counts.mixed_mention_nodes++;
    if (left.length) { counts['open_' + cls + '_nodes']++; open.set(n.id, left); for (const t of left) mentions.push({ node: n.id, time_point: t, cls }); }
  }
  counts.identities = [...roots].filter(id => g.nodes.get(id)?.kind === kind).length;
  mentions.sort((a, b) => (g.tpIdx.get(a.time_point) ?? 0) - (g.tpIdx.get(b.time_point) ?? 0) || a.node.localeCompare(b.node));
  return { kind, canon, nodes, refers, mentions, open, counts, linked };
}

/** The time points of the window around one time point (oldest dropped first past the word cap). */
function windowTps(g, tp, cfg = WINDOW) {
  return windowAt(g, g.tpIdx.get(tp), cfg);
}

const windowLines = tps => tps.map(t => `[${t.id}] ${String(t.text ?? '').replace(/\s+/g, ' ').trim()}`).join('\n');

/** The verbatim source around one time point: "[time_point_id] text" lines. */
export function windowFor(g, tp) {
  return windowLines(windowTps(g, tp));
}

/**
 * Directive 64 (location mentions): the window of one moment is the narrow one (~200 tokens) when it names another place; where the nearby
 * text names no place, the wide one (WIDE = 300 words, ~400 tokens). Returns {tps, wide}.
 */
export function locationWindow(g, tp, placeNames) {
  const narrow = windowTps(g, tp);
  if (namesAny(narrow.map(t => t.text).join(' '), placeNames)) return { tps: narrow, wide: false };
  return { tps: windowTps(g, tp, WIDE), wide: true };
}

const nameOf = (g, id) => g.nodes.get(id)?.name ?? id;
// a model value as one line of text: strings as they are, other values as JSON (directive 72: nothing the model wrote is shown as [object Object])
const asLine = v => (typeof v === 'string' ? v : v === undefined || v === null ? '' : JSON.stringify(v));
const quote = s => asLine(s).replace(/\s+/g, ' ').trim().slice(0, 300);
const shown = v => asLine(v).trim() || 'nothing';

/** Named (non-mention) nodes of the kind that appear in the window's time points: the evidence-backed candidates. */
function presentIn(g, kind, tps) {
  const want = new Set(tps.map(t => t.id));
  return g.byKind(kind).filter(n => !mentionClass(n.name) && (n.time_points ?? []).some(t => want.has(t))).map(n => ({ id: n.id, name: n.name }));
}

/**
 * The mention calls of one kind, from the graph read at the start of Round 1 (in parallel; called inside the Round 1 wave).
 * Returns {mentions, decisions, calls}.
 */
export async function mentionRow(ctx, g, kind) {
  const st = mentionState(g, kind);
  const chunks = chunkOf(st.mentions, MENTION_CHUNK);
  // directive 64: location mentions also get the context of their moment and the wide window where the nearby text names no place
  const placeNames = kind === 'locations' ? g.byKind('locations').filter(n => !mentionClass(n.name)).map(n => n.name) : [];
  const row = m => {
    const { tps, wide } = kind === 'locations' ? locationWindow(g, m.time_point, placeNames) : { tps: windowTps(g, m.time_point), wide: false };
    return {
      node: m.node, name: nameOf(g, m.node), time_point: m.time_point, window: windowLines(tps), present: presentIn(g, kind, tps),
      ...(kind === 'locations' ? { context: contextAt(g, [g.tpIdx.get(m.time_point)], m.node), parent_chain: parentChainOf(g, m.node, canonicalMap(g)), wide } : {}),
    };
  };
  const decisions = await Promise.all(chunks.map((chunk, i) => callBinding(ctx, {
    round: 1, kind, job: `${kind}_mentions${i + 1}`, variant: 'mentions',
    body: { mentions: chunk.map(row) }, at: chunk[0]?.node ?? null,
  })));
  return { mentions: st.mentions, decisions, calls: chunks.length };
}

/**
 * Directive 59: the parent candidates of one mention row (location mentions only): the first answer of each asked mention that
 * carries a parent, as {node, parent, evidence, time_point}. Same first-answer rule as writeMentions.
 */
export function mentionParentCands(row) {
  const asked = new Set((row?.mentions ?? []).map(m => `${m.node}|${m.time_point}`)), seen = new Set(), out = [];
  for (const d of Array.isArray(row?.decisions) ? row.decisions : []) {
    for (const m of Array.isArray(d?.mentions) ? d.mentions : []) {
      if (!m || typeof m !== 'object') continue;
      const key = `${m.node}|${m.time_point}`;
      if (!asked.has(key) || seen.has(key)) continue;
      seen.add(key);
      // no claim: null, or an empty text. A non-text parent is still a claim: planParents keeps it as text (directive 72)
      if (m.parent === undefined || m.parent === null || (typeof m.parent === 'string' && !m.parent.trim())) continue;
      out.push({ node: m.node, parent: m.parent, evidence: m.parent_evidence, time_point: m.time_point });
    }
  }
  return out;
}

/**
 * Write one kind's mention answers after the Round 1 groups: refers_to links + evidence notes, suggestions without evidence as text,
 * whole mention nodes linked to their one identity. Returns the stats.
 */
export async function writeMentions(ctx, kind, row) {
  const g = await readGraph(ctx), canon = canonicalMap(g);
  const asked = new Set(row.mentions.map(m => `${m.node}|${m.time_point}`));
  const isTarget = id => typeof id === 'string' && g.nodes.get(id)?.kind === kind && !mentionClass(g.nodes.get(id).name);
  const resolved = new Map(), unresolvedNotes = new Map();
  const tally = newTally(`binding_1_mentions_${kind}`);
  const noteOn = (map, id, line) => { if (!map.has(id)) map.set(id, []); map.get(id).push(line); };
  const stats = { calls: row.calls, failed_calls: row.decisions.filter(d => !d).length, asked: row.mentions.length, resolved: 0, unresolved: 0, unanswered: 0,
    no_evidence: 0, not_asked: 0, duplicates: 0, unplaced: 0, unattached: 0, links: { refers_to: 0, born_from: 0, same_as: 0 }, notes_written: 0 };
  // directive 69 (b), send-back 1: every answer is kept. One slot per (mention node, time point); the latest answer for a slot is the one
  // written, every earlier answer for the same slot is text on the node (superseded). An answer for a mention that was not asked is written
  // like an asked one when its node exists; a node that does not exist lands as text (directive 72, below).
  // directive 72 (items 8, 19): an answer for a node not in the graph, or one that is not an object, lands as text on the nearest valid
  // node: the live asked mention of its time point, else the first live asked mention, else the first node of the kind (none: unattached)
  const liveAsked = row.mentions.filter(m => g.nodes.has(m.node));
  const landAt = tp => liveAsked.find(m => m.time_point === tp)?.node ?? liveAsked[0]?.node ?? g.byKind(kind)[0]?.id ?? null;
  const answers = new Map();
  for (const d of row.decisions) {
    for (const m of Array.isArray(d?.mentions) ? d.mentions : []) {
      if (m === null || m === undefined) continue;
      if (typeof m !== 'object' || Array.isArray(m)) {
        const home = landAt(null);
        if (home) { stats.unplaced++; noteOn(unresolvedNotes, home, unplacedText(`mention answer that is not an object: ${JSON.stringify(m)}`)); }
        else { stats.unattached++; tally.unattached.push({ node: '', line: JSON.stringify(m), why: 'no node to land on' }); }
        continue;
      }
      const key = `${m.node}|${m.time_point}`;
      if (!answers.has(key)) answers.set(key, []);
      answers.get(key).push(m);
    }
  }
  for (const [key, list] of answers) {
    const m = list.at(-1);
    if (!g.nodes.has(m.node)) {
      for (const a of list) {
        const line = `mention ${a.time_point}: refers_to ${shown(a.refers_to)}${quote(a.evidence) ? ` - "${quote(a.evidence)}"` : ''}`;
        const home = landAt(a.time_point);
        if (home) { stats.unplaced++; noteOn(unresolvedNotes, home, unplacedText(line, String(a.node))); }
        else { stats.unattached++; tally.unattached.push({ node: String(a.node), line, why: 'no node to land on' }); }
      }
      continue;
    }
    if (!asked.has(key)) stats.not_asked++;
    for (const e of list.slice(0, -1)) {
      stats.duplicates++;
      noteOn(unresolvedNotes, m.node, `mention ${m.time_point}: earlier answer${typeof e.refers_to === 'string' && e.refers_to ? ` ${nameOf(g, e.refers_to)} (${e.refers_to})` : ': no reference'} - superseded by a later answer for this mention`);
    }
    {
      // directive 69 (b): the model's refers_to is written as answered, its evidence goes on the link's line (none is refused). The only
      // checks are routing: the target must be a named node of this kind (a link needs an existing node) and not the mention itself.
      const target = isTarget(m.refers_to) ? canon(m.refers_to) : null;
      const evidence = quote(m.evidence);
      if (target && target !== canon(m.node)) {
        resolved.set(key, { node: m.node, time_point: m.time_point, target, evidence, status: m.status });
        stats.resolved++;
        if (!evidence) stats.no_evidence++;
      } else {
        stats.unresolved++;
        if (typeof m.refers_to === 'string' && m.refers_to) {
          stats.no_evidence++;
          noteOn(unresolvedNotes, m.node, `mention ${m.time_point}: possibly ${nameOf(g, m.refers_to)} (${m.refers_to}) - not linked (not a named ${kind} node of the graph)${evidence ? `: "${evidence}"` : ''}`);
        } else if (m.refers_to !== undefined && m.refers_to !== null && m.refers_to !== '') {
          // directive 72: a reference that is not text is kept as text on the mention node
          noteOn(unresolvedNotes, m.node, `mention ${m.time_point}: refers_to ${shown(m.refers_to)} - not linked (not a text reference)`);
        }
      }
    }
  }
  stats.unanswered = [...asked].filter(k => !answers.has(k)).length;
  // resolved mentions: one refers_to link per (mention node, identity), time-scoped; the evidence as a notes line on the mention node
  if (resolved.size) {
    const per = new Map(), lines = new Map();
    for (const r of resolved.values()) {
      const k = `${r.node}|${r.target}`;
      if (!per.has(k)) per.set(k, { node: r.node, target: r.target, time_points: [] });
      per.get(k).time_points.push(r.time_point);
      noteOn(lines, r.node, `refers_to ${r.time_point}: ${nameOf(g, r.target)} (${r.target})${r.evidence ? ` - "${r.evidence}"` : ' - no evidence given'}${r.status === 'unresolved' ? ' (model status: unresolved)' : ''}`);
    }
    const entries = [];
    for (const e of per.values()) {
      const n = g.nodes.get(e.node);
      if (!n || !g.nodes.has(e.target)) continue;
      entries.push({ node: e.node, expected_version: n.version, operation: 'add', relation: 'refers_to', target: e.target, time_points: uniq(e.time_points) });
      stats.links.refers_to += uniq(e.time_points).length;
    }
    for (const part of chunkOf(entries, 150)) await send(ctx, tally, { semantic_relation: part });
    await writeNotes(ctx, tally, lines);
  }
  if (unresolvedNotes.size) await writeNotes(ctx, tally, unresolvedNotes);
  // whole mention nodes: every time point refers to one identity -> linked to it as a whole (it collapses into that identity)
  const fresh = await readGraph(ctx), now = mentionState(fresh, kind);
  const whole = [];
  for (const n of now.nodes) {
    if (!mentionClass(n.name) || now.linked(n.id) || now.open.has(n.id)) continue;
    const targets = uniq([...(now.refers.get(n.id)?.values() ?? [])].map(now.canon));
    if (targets.length === 1 && targets[0] !== n.id) whole.push({ node: n.id, target: targets[0] });
  }
  if (whole.length && kind === 'characters') {
    const entries = whole.map(w => {
      const n = fresh.nodes.get(w.node), parents = fresh.parents[w.node] ?? [];
      return { node: w.node, expected_version: n.version, born_from: uniq([...parents, w.target]), notes: `identity (Binding Round 1 mentions): every mention refers to ${nameOf(fresh, w.target)} (${w.target})` };
    });
    for (const part of chunkOf(entries, 150)) await send(ctx, tally, { characters: part });
    stats.links.born_from += entries.length;
  } else if (whole.length) {
    await writeFacts(ctx, tally, () => { const m = new Map(); for (const w of whole) m.set(w.node, [{ relation: 'same_as', target: w.target }]); return m; });
    stats.links.same_as += whole.length;
  }
  stats.whole_nodes_linked = whole.length;
  stats.written = tally.written;
  stats.rejected = tally.rejected;
  stats.notes_written = tally.notes_written;
  await recordWrite(ctx, 1, `mentions_${kind}`, tally, { stats, resolved: [...resolved.values()] });
  return stats;
}

/** Mark every mention node still unresolved after Round 1 (AMEND 53 / 53b); a line already on the node is not written twice. */
export async function markUnresolved(ctx) {
  const g = await readGraph(ctx);
  const lines = new Map();
  let marked = 0;
  for (const kind of ['characters', 'locations']) {
    for (const [id, left] of mentionState(g, kind).open) {
      const n = g.nodes.get(id), have = String(n.fields?.notes ?? n.notes ?? '');
      const list = [`unresolved: true (time points: ${left.join(', ')})`];
      if (kind === 'characters') list.push(`role: extra (background character at ${left.join(', ')}; the text does not show who this is)`);
      const fresh = list.filter(line => !have.includes(line));
      marked++;
      if (fresh.length) lines.set(id, fresh);
    }
  }
  const tally = newTally('binding_1_mark_unresolved');
  await writeNotes(ctx, tally, lines);
  await recordWrite(ctx, 1, 'mark_unresolved', tally, { marked });
  return { marked, written: tally.written, notes_written: tally.notes_written };
}

const LINK_KEYS = ['refers_to', 'born_from', 'same_as', 'parent'];
const wornOf = n => (n.fields?.worn_by ?? n.worn_by ?? []).map(x => (typeof x === 'string' ? x : x?.id ?? x?.node)).filter(Boolean);
const listOf = (g, st) => [...st.open].map(([id, left]) => ({ node: id, name: nameOf(g, id), class: mentionClass(nameOf(g, id)), time_points: left }));

/**
 * The counts a round row carries, read from the graph: node / identity counts per kind, pronoun / vague mention nodes (total and
 * still open), link totals (refers_to and same_as entries, characters with an identity parent, places with a parent), owner coverage
 * (dialogue with a spoken_by link, action with a done_by link, wardrobe with a wearer) and the open mentions (characters = extras).
 */
export function loopCounts(g) {
  const ch = mentionState(g, 'characters'), lo = mentionState(g, 'locations');
  const linkedBy = rel => new Set(g.semantic.filter(s => s.relation === rel && g.nodes.has(s.target)).map(s => s.node));
  const cover = (kind, has) => {
    const list = g.byKind(kind), w = list.filter(has).length;
    return { with: w, total: list.length, pct: list.length ? Number((100 * w / list.length).toFixed(1)) : null };
  };
  const spoken = linkedBy('spoken_by'), done = linkedBy('done_by'), wornRel = linkedBy('worn_by');
  return {
    character_nodes: ch.counts.nodes, location_nodes: lo.counts.nodes, character_identities: ch.counts.identities, location_identities: lo.counts.identities,
    pronoun_nodes_total: ch.counts.pronoun_nodes + lo.counts.pronoun_nodes, pronoun_nodes_open: ch.counts.open_pronoun_nodes + lo.counts.open_pronoun_nodes,
    vague_nodes_total: ch.counts.vague_nodes + lo.counts.vague_nodes, vague_nodes_open: ch.counts.open_vague_nodes + lo.counts.open_vague_nodes,
    mentions_total: ch.counts.mentions + lo.counts.mentions, mentions_open: ch.counts.mentions_open + lo.counts.mentions_open,
    links: {
      refers_to: g.semantic.filter(s => s.relation === 'refers_to').length, same_as: g.semantic.filter(s => s.relation === 'same_as').length,
      born_from: ch.nodes.filter(n => charParents(g, n.id).length).length, parent: lo.nodes.filter(n => n.fields?.parent).length,
    },
    owners: {
      dialogue: cover('dialogue', n => spoken.has(n.id)), action: cover('action', n => done.has(n.id)),
      wardrobe: cover('wardrobe', n => wornOf(n).length > 0 || wornRel.has(n.id)),
    },
    unresolved_extras: listOf(g, ch), unresolved_locations: listOf(g, lo),
  };
}

/**
 * One per-round row: read the graph, count, and emit the same object as report({type: 'binding_loop'}) and
 * record({kind: 'binding_loop'}) (record kind kept for the loops-table tool). loop: 'R0' (before Binding) | 'R1' | 'R2'.
 * merges = link counts this round added (graph after minus graph before). No cost fields (AMEND 55g). Returns {row, counts}.
 */
export async function emitLoop(ctx, { loop, round, label, before = null, wall_ms = 0, extra = {} }) {
  const counts = loopCounts(await readGraph(ctx));
  const merges = Object.fromEntries(LINK_KEYS.map(k => [k, before ? Math.max(0, counts.links[k] - before.links[k]) : 0]));
  const merges_total = LINK_KEYS.reduce((n, k) => n + merges[k], 0);
  const { links, ...shown } = counts;
  const row = {
    project: ctx.project, loop, round, label, ...shown, links, merges, merges_total, changed: merges_total > 0,
    wall_ms, ...extra, at: new Date().toISOString(),
  };
  ctx.report?.({ type: 'binding_loop', ...row });
  await ctx.record({ kind: 'binding_loop', ...row });
  return { row, counts };
}
