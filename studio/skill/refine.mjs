// Graph Binding Round 1 loops for characters and locations (directive 53, AMEND 53, AMEND 53b, directive 54 = AMEND 5b).
// After Binding Round 1, up to `maxPasses` loops (default 3, at least `minPasses` = 1); a loop that adds no link ends the loops.
// Each loop re-reads the graph (so loop 2 builds on loop 1) and, per kind in parallel:
//   1. MENTIONS: every time point of every mention node (pronoun or vague description, see mentionClass) that is not resolved
//      yet goes to the model with a verbatim source window around it (~200 tokens in pass 1, wider in later passes). The model
//      says which identity it is, with the exact words that show it, or leaves it unresolved. A resolution is written as a
//      time-scoped refers_to link (mention node -> canonical identity, at that time point) plus the evidence as a notes line.
//   2. SAME PERSON / SAME PLACE: identities that are one person / place written differently are linked: characters under one
//      identity parent (born_from, writeCharacterGroups, the persona rule applies), locations by same_as. Places inside places
//      get their `parent` (part-of).
//   3. WHOLE NODE: a mention node whose every time point refers to one identity is linked to it as a whole (born_from /
//      same_as), so it collapses into that identity.
// After the last loop every mention node with time points still unresolved is marked on the node (notes): `unresolved: true`
// and, for characters, `role: extra` (AMEND 53b: a mention without evidence is a background extra, never a main character).
// Every loop emits one 'binding_loop' record (report + record, see emitLoop); no cost is tracked (AMEND 55g).
// Nothing is deleted, renamed or split; every model write goes through story_atom_change and lands as a link or as text.
//
// DETECTOR (mentionClass, written down for the proof): a node name is
//   'pronoun' when every word of it is a pronoun (he, him, his, she, her, I, you, they, them, we, it, here, there, ...);
//   'vague'   when, after an optional leading determiner (a, an, the, this, that, these, those, some, another, one, every, each,
//             all, any, his, her, their, my, your, our, its, no, other), no word starts with a capital letter except bare titles
//             (Commander, Master, Madame, Officer, ...): "a man", "the commander", "this room", "Commander", "men", "pavilion";
//   null      otherwise (a name: "Commander Zhao", "the Marshalling Commander Zhao", "Mei-er", "A-Qiao").
import {
  readGraph, callBinding, makeSnap, writeCharacterGroups, writeFacts, writeNotes, send, newTally, recordWrite, chunkOf, uniq,
  canonicalMap, charParents, normGroups, candidatesOf, sameAsFacts, makeEvidence,
} from './binding.mjs';
import { loadDefs, PRONOUNS } from './schema.mjs';

export const MENTION_CHUNK = 40;      // mentions per refine call
export const IDENTITY_CHUNK = 80;     // identities per same-person / same-place call
// Source window per pass: time points before / after the mention and a word cap (pass 1 ~150 words = ~200 tokens).
export const WINDOWS = [{ before: 4, after: 1, words: 150 }, { before: 9, after: 2, words: 300 }, { before: 14, after: 3, words: 450 }];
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
  const rest = DETERMINERS.has(low[0]) ? words.slice(1) : words;
  const named = rest.some(w => /^\p{Lu}/u.test(w) && !BARE_TITLES.has(w.toLowerCase()));
  return named ? null : 'vague';
}

/** The refine view of one kind: nodes, canonical map, mention nodes with their open (unresolved) time points, counts. */
export function refineState(g, kind) {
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

/** The verbatim source around one time point: "[time_point_id] text" lines, oldest lines dropped first past the word cap. */
export function windowFor(g, tp, pass = 1) {
  const w = WINDOWS[Math.min(WINDOWS.length, Math.max(1, pass)) - 1];
  const i = g.tpIdx.get(tp);
  if (i === undefined) return '';
  let parts = g.tps.slice(Math.max(0, i - w.before), Math.min(g.tps.length, i + w.after + 1));
  const count = list => list.reduce((n, t) => n + String(t.text ?? '').split(/\s+/).filter(Boolean).length, 0);
  while (parts.length > 1 && parts[0].id !== tp && count(parts) > w.words) parts = parts.slice(1);
  return parts.map(t => `[${t.id}] ${String(t.text ?? '').replace(/\s+/g, ' ').trim()}`).join('\n');
}

const nameOf = (g, id) => g.nodes.get(id)?.name ?? id;
const quote = s => String(s ?? '').replace(/\s+/g, ' ').trim().slice(0, 300);

/** Identities of the kind for the same-person / same-place call: canonical root, also-called names, appearances, one short evidence. */
function identitiesOf(g, st, kind, ev) {
  const members = new Map();
  for (const n of st.nodes) { const c = st.canon(n.id); if (!members.has(c)) members.set(c, []); members.get(c).push(n.id); }
  const out = [];
  for (const [root, ids] of members) {
    const r = g.nodes.get(root);
    if (!r || r.kind !== kind) continue;
    if (kind === 'characters' && mentionClass(r.name)) continue;   // character mentions are resolved per time point, not grouped as a whole
    const tps = uniq(ids.flatMap(id => g.nodes.get(id)?.time_points ?? []));
    const e = ev(root);
    out.push({ node: root, name: r.name, also_called: uniq(ids.filter(id => id !== root).map(id => nameOf(g, id))), appears_in: tps.length,
      first: e.first ?? tps[0], last: e.last ?? tps.at(-1), ...(r.description ? { description: String(r.description).slice(0, 200) } : {}), evidence: e.evidence });
  }
  return out;
}

/**
 * One pass for one kind: the calls (in parallel), then the writes in order (groups, parents, refers_to + evidence notes, whole-node
 * links). Returns the pass stats for this kind.
 */
async function passKind(ctx, pass, kind) {
  const g = await readGraph(ctx);
  const defs = ctx.defs ??= await loadDefs();
  const st = refineState(g, kind);
  const snap = makeSnap(defs, g, { kinds: [kind] });
  const ev = makeEvidence(g, { max: 2, words: 80 });
  const round = `refine${pass}`;
  const identities = identitiesOf(g, st, kind, ev);
  const mentionChunks = chunkOf(st.mentions, MENTION_CHUNK);
  const idChunks = chunkOf(identities, IDENTITY_CHUNK);
  const calls = [
    ...mentionChunks.map((chunk, i) => ({ job: `${kind}_mentions${i + 1}`, body: {
      pass, mentions: chunk.map(m => ({ node: m.node, name: nameOf(g, m.node), time_point: m.time_point, window: windowFor(g, m.time_point, pass) })), identities: [],
    } })),
    ...idChunks.map((chunk, i) => ({ job: `${kind}_identities${i + 1}`, body: {
      pass, mentions: [], identities: chunk, candidates: candidatesOf(chunk.map(it => ({ id: it.node, name: it.name, time_points: [it.first, it.last].filter(Boolean) }))),
    } })),
  ];
  const decisions = await Promise.all(calls.map(c => callBinding(ctx, { round, kind, job: c.job, variant: 'refine', body: c.body, snap })));

  // ---- read the answers
  const asked = new Set(st.mentions.map(m => `${m.node}|${m.time_point}`));
  const isKind = id => typeof id === 'string' && g.nodes.get(id)?.kind === kind;
  const resolved = new Map(), unresolvedNotes = new Map(), seen = new Set();
  const noteOn = (map, id, line) => { if (!map.has(id)) map.set(id, []); map.get(id).push(line); };
  const stats = { calls: calls.length, mention_calls: mentionChunks.length, identity_calls: idChunks.length, asked: st.mentions.length, resolved: 0, unresolved: 0,
    unanswered: 0, no_evidence: 0, failed_calls: decisions.filter(d => !d).length, groups: 0, parents: 0, links: { refers_to: 0, born_from: 0, same_as: 0, parent: 0 }, notes_written: 0 };
  for (const d of decisions) {
    for (const m of Array.isArray(d?.mentions) ? d.mentions : []) {
      if (!m || typeof m !== 'object') continue;
      const key = `${m.node}|${m.time_point}`;
      if (!asked.has(key) || seen.has(key)) continue;   // an answer for a mention that was not asked (or twice): the first one stands
      seen.add(key);
      const target = isKind(m.refers_to) ? st.canon(m.refers_to) : null;
      const evidence = quote(m.evidence);
      if (target && target !== m.node && target !== st.canon(m.node) && evidence && m.status !== 'unresolved') {
        resolved.set(key, { node: m.node, time_point: m.time_point, target, evidence });
        stats.resolved++;
      } else {
        stats.unresolved++;
        // AMEND 53: no evidence, no resolution. A suggestion the model made without evidence is kept as text, never as a link.
        if (m.refers_to && (!target || !evidence || m.status === 'unresolved') && typeof m.refers_to === 'string') {
          stats.no_evidence++;
          noteOn(unresolvedNotes, m.node, `refine pass ${pass}: ${m.time_point} possibly ${isKind(m.refers_to) ? nameOf(g, m.refers_to) : m.refers_to} (${m.refers_to}) - no evidence quoted, left unresolved${evidence ? `: "${evidence}"` : ''}`);
        }
      }
    }
  }
  stats.unanswered = [...asked].filter(k => !seen.has(k)).length;
  const valid = new Set(st.nodes.map(n => n.id));
  const groups = [];
  for (const d of decisions) groups.push(...normGroups(d?.groups, valid, id => nameOf(g, id)));
  const parents = [];
  if (kind === 'locations') for (const d of decisions) for (const p of Array.isArray(d?.parents) ? d.parents : []) {
    if (p && isKind(p.node) && isKind(p.parent) && st.canon(p.node) !== st.canon(p.parent)) parents.push({ node: p.node, parent: st.canon(p.parent), evidence: quote(p.evidence) });
  }

  // ---- writes, in order; every write is read back from a fresh graph by the next step
  const tally = newTally(`binding_${round}_${kind}`);
  const before = tally.written;
  // 1. same person / same place
  if (groups.length) {
    if (kind === 'characters') await writeCharacterGroups(ctx, tally, groups);
    else await writeFacts(ctx, tally, gg => sameAsFacts(gg, groups));
    stats.groups = groups.length;
  }
  // 2. places inside places (part-of): the `parent` field when the place has none yet, else the claim as text
  if (parents.length) {
    const fresh = await readGraph(ctx);
    const chainHas = (from, id) => { let cur = from; const seenP = new Set(); while (cur && !seenP.has(cur)) { if (cur === id) return true; seenP.add(cur); cur = fresh.nodes.get(cur)?.fields?.parent; } return false; };
    const entries = [];
    for (const p of uniq(parents.map(x => x.node)).map(id => parents.find(x => x.node === id))) {
      const n = fresh.nodes.get(p.node);
      if (!n) continue;
      const line = `parent (refine pass ${pass}): ${nameOf(fresh, p.parent)} (${p.parent})${p.evidence ? ` - "${p.evidence}"` : ''}`;
      if (!n.fields?.parent && !chainHas(p.parent, p.node)) { entries.push({ node: n.id, expected_version: n.version, parent: p.parent, notes: line }); stats.links.parent++; }
      else if (n.fields?.parent !== p.parent) entries.push({ node: n.id, expected_version: n.version, notes: line });
    }
    if (entries.length) await send(ctx, tally, { locations: entries });
    stats.parents = parents.length;
  }
  // 3. resolved mentions: one refers_to link per (mention node, identity), time-scoped; the evidence as a notes line on the mention node
  if (resolved.size) {
    const fresh = await readGraph(ctx), canon = canonicalMap(fresh);
    const per = new Map(), lines = new Map();
    for (const r of resolved.values()) {
      const target = canon(r.target);
      const k = `${r.node}|${target}`;
      if (!per.has(k)) per.set(k, { node: r.node, target, time_points: [] });
      per.get(k).time_points.push(r.time_point);
      noteOn(lines, r.node, `refers_to ${r.time_point}: ${nameOf(fresh, target)} (${target}) - "${r.evidence}"`);
    }
    const entries = [];
    for (const e of per.values()) {
      const n = fresh.nodes.get(e.node);
      if (!n || !fresh.nodes.has(e.target)) continue;
      entries.push({ node: e.node, expected_version: n.version, operation: 'add', relation: 'refers_to', target: e.target, time_points: uniq(e.time_points) });
      stats.links.refers_to += uniq(e.time_points).length;
    }
    for (const part of chunkOf(entries, 150)) await send(ctx, tally, { semantic_relation: part });
    await writeNotes(ctx, tally, lines);
  }
  if (unresolvedNotes.size) await writeNotes(ctx, tally, unresolvedNotes);
  // 4. whole mention nodes: every time point refers to one identity -> linked to it as a whole
  {
    const fresh = await readGraph(ctx), now = refineState(fresh, kind);
    const whole = [];
    for (const n of now.nodes) {
      if (!mentionClass(n.name) || now.linked(n.id) || now.open.has(n.id)) continue;
      const targets = uniq([...(now.refers.get(n.id)?.values() ?? [])].map(now.canon));
      if (targets.length === 1 && targets[0] !== n.id) whole.push({ node: n.id, target: targets[0] });
    }
    if (whole.length && kind === 'characters') {
      const entries = whole.map(w => {
        const n = fresh.nodes.get(w.node), parents = fresh.parents[w.node] ?? [];
        return { node: w.node, expected_version: n.version, born_from: uniq([...parents, w.target]), notes: `identity (refine pass ${pass}): every mention refers to ${nameOf(fresh, w.target)} (${w.target})` };
      });
      for (const part of chunkOf(entries, 150)) await send(ctx, tally, { characters: part });
      stats.links.born_from += entries.length;
    } else if (whole.length) {
      await writeFacts(ctx, tally, gg => { const m = new Map(); for (const w of whole) m.set(w.node, [{ relation: 'same_as', target: w.target }]); return m; });
      stats.links.same_as += whole.length;
    }
    stats.whole_nodes_linked = whole.length;
  }
  if (groups.length) {
    // links the groups made (read back): members now under another identity
    const after = await readGraph(ctx), canon = canonicalMap(after);
    const k = kind === 'characters' ? 'born_from' : 'same_as';
    stats.links[k] += groups.reduce((n, gr) => n + gr.members.filter(id => canon(id) !== id).length, 0);
  }
  stats.written = tally.written - before;
  stats.rejected = tally.rejected;
  stats.notes_written = tally.notes_written;
  stats.changes = stats.links.refers_to + stats.links.born_from + stats.links.same_as + stats.links.parent;
  await recordWrite(ctx, round, kind, tally, { pass, stats, groups: groups.map(({ canonical, members }) => ({ canonical, members })) });
  return stats;
}

/** Mark every mention node still unresolved after the last loop (AMEND 53 / 53b); a line already on the node is not written twice. */
async function markUnresolved(ctx, loops) {
  const g = await readGraph(ctx);
  const lines = new Map();
  let marked = 0;
  for (const kind of ['characters', 'locations']) {
    for (const [id, left] of refineState(g, kind).open) {
      const n = g.nodes.get(id), have = String(n.fields?.notes ?? n.notes ?? '');
      const list = [`unresolved: true (time points: ${left.join(', ')})`];
      if (kind === 'characters') list.push(`role: extra (background character at ${left.join(', ')}; no evidence in the text who this is after ${loops} Binding Round 1 loops)`);
      const fresh = list.filter(line => !have.includes(line));
      marked++;
      if (fresh.length) lines.set(id, fresh);
    }
  }
  const tally = newTally('binding_refine_mark');
  await writeNotes(ctx, tally, lines);
  await recordWrite(ctx, 'refine', 'mark_unresolved', tally, { marked });
  return { marked, written: tally.written, notes_written: tally.notes_written };
}

const LINK_KEYS = ['refers_to', 'born_from', 'same_as', 'parent'];
const wornOf = n => (n.fields?.worn_by ?? n.worn_by ?? []).map(x => (typeof x === 'string' ? x : x?.id ?? x?.node)).filter(Boolean);
const listOf = (g, st) => [...st.open].map(([id, left]) => ({ node: id, name: nameOf(g, id), class: mentionClass(nameOf(g, id)), time_points: left }));

/**
 * The counts a loop record carries, read from the graph: node / identity counts per kind, pronoun / vague mention nodes (total and
 * still open), link totals (refers_to and same_as entries, characters with an identity parent, places with a parent), owner coverage
 * (dialogue with a spoken_by link, action with a done_by link, wardrobe with a wearer) and the open mentions (characters = extras).
 */
export function loopCounts(g) {
  const ch = refineState(g, 'characters'), lo = refineState(g, 'locations');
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
    mentions_open: ch.counts.mentions_open + lo.counts.mentions_open,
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
 * One per-loop record (directive 54): read the graph, count, and emit the same object as report({type: 'binding_loop'}) and
 * record({kind: 'binding_loop'}). loop: 'R1.0' (after Round 1, before the loops) | 'R1.1'..'R1.3' | 'R2.1' | 'R2.2'.
 * merges = link counts this loop added (graph after minus graph before). No cost fields (AMEND 55g). Returns {row, counts}.
 */
export async function emitLoop(ctx, { loop, round, pass, label, before = null, wall_ms = 0, stop, extra = {} }) {
  const counts = loopCounts(await readGraph(ctx));
  const merges = Object.fromEntries(LINK_KEYS.map(k => [k, before ? Math.max(0, counts.links[k] - before.links[k]) : 0]));
  const merges_total = LINK_KEYS.reduce((n, k) => n + merges[k], 0);
  const { links, ...shown } = counts;
  const row = {
    project: ctx.project, loop, round, pass, label, ...shown, links, merges, merges_total, changed: merges_total > 0,
    ...(stop ? { stop } : {}), wall_ms, ...extra, at: new Date().toISOString(),
  };
  ctx.report?.({ type: 'binding_loop', ...row });
  await ctx.record({ kind: 'binding_loop', ...row });
  return { row, counts };
}

/**
 * Binding Round 1 loops (directive 54 / AMEND 5b): after Round 1, up to maxPasses (default 3) loops for characters and locations,
 * each re-reading the graph so it builds on the last; at least minPasses (default 1); a loop that changes nothing (no link added)
 * ends the loops. Records R1.0 (the graph after Round 1) and one row per loop, then marks what is still unresolved (extras).
 * Returns {loops, stop, marked, counts (after the marks), rows}.
 */
export async function runRefine(ctx, { maxPasses = 3, minPasses = 1 } = {}) {
  ctx.defs ??= await loadDefs();
  const rows = [];
  let { row, counts: prev } = await emitLoop(ctx, { loop: 'R1.0', round: 1, pass: 0, label: 'after Binding Round 1, before the loops' });
  rows.push(row);
  let loops = 0, stop = 'max';
  for (let pass = 1; pass <= maxPasses; pass++) {
    if (ctx.signal?.aborted) { stop = 'aborted'; break; }
    const t0 = Date.now();
    const [characters, locations] = await Promise.all(['characters', 'locations'].map(kind => passKind(ctx, pass, kind)));
    loops = pass;
    const counts = loopCounts(await readGraph(ctx));
    const added = LINK_KEYS.reduce((n, k) => n + Math.max(0, counts.links[k] - prev.links[k]), 0);
    const here = added === 0 && pass >= minPasses ? 'no_change' : pass === maxPasses ? 'max' : undefined;
    ({ row } = await emitLoop(ctx, {
      loop: `R1.${pass}`, round: 1, pass, label: `Binding Round 1 loop ${pass} (characters + locations)`, before: prev, wall_ms: Date.now() - t0, stop: here,
      extra: { detail: { characters, locations } },
    }));
    rows.push(row);
    prev = counts;
    if (here) { stop = here; break; }
  }
  const marks = await markUnresolved(ctx, loops);
  return { loops, stop, marked: marks.marked, counts: loopCounts(await readGraph(ctx)), rows };
}
