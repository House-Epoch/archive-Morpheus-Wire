// Graph Binding Round 1 mention calls for characters and locations (directive 53, AMEND 53b, OVERRIDE 8 = directive 58).
// No extra loops: the mention calls run in the Round 1 wave, in parallel with the grouping calls (binding.mjs runRound1).
//   1. MENTIONS: every time point of every mention node (pronoun or vague description, see mentionClass) goes to the model with a
//      verbatim source window around it (~200 tokens) and the named nodes of that kind present in the window. The model says which
//      named node it is, with the exact words that show it, or leaves it unresolved. Calls are small (MENTION_CHUNK) so they end
//      inside the Round 1 wave.
//   2. WRITES (after the Round 1 groups are written, so targets are canonicalised): a resolution is a time-scoped refers_to link
//      (mention node -> canonical identity, at that time point) plus the evidence as a notes line (the character absorbs that
//      mention). A mention node whose every time point refers to one identity is linked to it as a whole (born_from / same_as).
//      A character the model answers is in the scene (in_scene) also joins that time point's cast, which is what boards read.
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
  windowAt, namesAny, contextAt, WIDE,
} from './binding.mjs';
import { PRONOUNS, personalName } from './schema.mjs';
import { normName } from '../windows.mjs';
import { encode } from 'gpt-tokenizer/encoding/o200k_base';

export const MENTION_CHUNK = 12;      // mentions per call: small calls, many in parallel, so the mention calls end inside the Round 1 wave
export const WINDOW = { before: 4, after: 1, words: 150 };   // ~200 tokens of source around a mention
const PLACE_POINTERS = ['here', 'there', 'inside', 'outside', 'upstairs', 'downstairs', 'this', 'that', 'everywhere', 'somewhere', 'nowhere'];
const POINTER_WORDS = new Set([...PRONOUNS, ...PLACE_POINTERS]);
const DETERMINERS = new Set(['a', 'an', 'the', 'this', 'that', 'these', 'those', 'some', 'another', 'one', 'every', 'each', 'all', 'any', 'his', 'her', 'their', 'my', 'your', 'our', 'its', 'no', 'other']);
// Descriptors that are not names even when capitalised in ALL CAPS ('An older MAN'): 'man', 'woman' and the like.
const BARE_TITLES = new Set(['man', 'men', 'woman', 'women', 'boy', 'girl', 'guy', 'kid', 'child', 'commander', 'master', 'madame', 'madam', 'mistress', 'merchant', 'officer', 'captain', 'general', 'marshal', 'magistrate', 'lord', 'lady', 'sir',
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

// TIME POINT MENTIONS (Nik, pronouns vs names): the Time Graph never makes a cast node of a pronoun or vague mention; it keeps it on
// the time point's notes node (`time_point_0633 notes`, kind information) as the line `mentions: ["he","the man"]`. The mention calls
// resolve each one; a resolution is ABSORBED into the named character (its time points and owner links move onto it) and leaves the
// line `mention resolved: "he" -> Mr. Grant (character_mr_grant): "<evidence>"` on that notes node. Without evidence it stays an
// open mention marked `role: extra ("he" at time_point_0633; ...)`, never a character of its own.
export const TP_MENTION_PREFIX = 'mention:';
const tpKey = (tp, text) => `${TP_MENTION_PREFIX}${tp}:${normName(text)}`;
export const resolvedLine = (text, name, id, evidence) => `mention resolved: "${text}" -> ${name} (${id}): "${evidence}"`;
export const tpExtraLine = (text, tp) => `role: extra ("${text}" at ${tp}; the text does not show who this is)`;
/** Every time point mention of the graph: [{node: key, time_point, text, notes_node, resolved}]. */
export function tpMentions(g) {
  const out = [];
  for (const n of g.byKind('information')) {
    const m = /^(time_point_\d+) notes$/.exec(String(n.name ?? ''));
    if (!m || !g.tpIdx.has(m[1])) continue;
    const tp = m[1], texts = [], done = new Set();
    for (const line of String(n.fields?.notes ?? n.notes ?? '').split('\n')) {
      let x;
      if ((x = /^mentions: (.*)$/.exec(line))) {
        let list; try { list = JSON.parse(x[1]); } catch { list = [x[1]]; }
        for (const t of [].concat(list)) if (typeof t === 'string' && normName(t) && !texts.some(y => normName(y) === normName(t))) texts.push(t.trim());
      } else if ((x = /^mention resolved: "(.*?)" -> /.exec(line))) done.add(normName(x[1]));
    }
    for (const text of texts) out.push({ node: tpKey(tp, text), time_point: tp, text, notes_node: n.id, resolved: done.has(normName(text)) });
  }
  return out;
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
  const linked = id => canon(id) !== id || (kind === 'locations' && Boolean(g.nodes.get(id)?.fields?.parent));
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
  // time point mentions (characters only): counted with the mentions; the open ones are asked like any mention
  const tpm = kind === 'characters' ? tpMentions(g) : [];
  counts.tp_mentions = tpm.length; counts.tp_mentions_resolved = tpm.filter(m => m.resolved).length; counts.tp_mentions_open = tpm.length - counts.tp_mentions_resolved;
  counts.mentions += tpm.length; counts.mentions_resolved += counts.tp_mentions_resolved; counts.mentions_open += counts.tp_mentions_open;
  for (const m of tpm) if (!m.resolved) mentions.push({ node: m.node, time_point: m.time_point, cls: mentionClass(m.text) ?? 'vague', text: m.text, notes_node: m.notes_node });
  mentions.sort((a, b) => (g.tpIdx.get(a.time_point) ?? 0) - (g.tpIdx.get(b.time_point) ?? 0) || a.node.localeCompare(b.node));
  return { kind, canon, nodes, refers, mentions, open, counts, linked, tpm };
}

/** The time points of the window around one time point (oldest dropped first past the word cap). */
function windowTps(g, tp, cfg = WINDOW) {
  return windowAt(g, g.tpIdx.get(tp), cfg);
}

const windowLines = tps => tps.map(t => `[${t.id}] ${String(t.text ?? '').replace(/\s+/g, ' ').trim()}`).join('\n');

/** The verbatim source around one time point: "[time_point_id] text" lines. */
export function windowFor(g, tp, win = WINDOW) {
  return windowLines(windowTps(g, tp, win));
}

/** The screenplay heading a moment plays under, from the nearest time point at or before it that holds one; null in prose. */
export function sceneHeadingOf(g, tp) {
  for (let i = g.tpIdx.get(tp) ?? -1; i >= 0; i--) {
    const found = String(g.tps[i]?.text ?? '').match(/\b(?:INT|EXT)\.(?:\/(?:INT|EXT)\.)?(?:\s+[A-Z0-9'&/.,\-]+(?=\s|$))+/g);
    if (found) return found[found.length - 1].trim();
  }
  return null;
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

/** Widening per side for the investigator (directive 61d): each side of the mention window grows by at least this many tokens. */
export const WIDEN_TOKENS = 200;
const tokensOf = text => encode(text).length;

/**
 * The investigator's widened source window around one time point: the mention window (WINDOW) plus at least WIDEN_TOKENS more
 * tokens on EACH side (whole time points; the last one may overshoot). Returns {text, time_points, base_tokens, left_tokens,
 * right_tokens, chars} so the log shows the real widths. null when the time point is not in the source.
 */
export function widenedWindow(g, tp, widen = WIDEN_TOKENS) {
  const i = g.tpIdx.get(tp);
  if (i === undefined) return null;
  const n = g.tps.length, text = t => String(t.text ?? '').replace(/\s+/g, ' ').trim();
  const bLo = Math.max(0, i - WINDOW.before), bHi = Math.min(n - 1, i + WINDOW.after);
  const side = (a, b) => (a > b ? 0 : tokensOf(g.tps.slice(a, b + 1).map(text).join('\n')));
  let lo = bLo, hi = bHi;
  while (lo > 0 && side(lo, bLo - 1) < widen) lo--;
  while (hi < n - 1 && side(bHi + 1, hi) < widen) hi++;
  const parts = g.tps.slice(lo, hi + 1);
  const body = parts.map(t => `[${t.id}] ${text(t)}`).join('\n');
  return {
    text: body, time_points: parts.map(t => t.id), base_tokens: side(bLo, bHi), left_tokens: side(lo, bLo - 1), right_tokens: side(bHi + 1, hi),
    chars: body.length,
  };
}

const nameOf = (g, id) => g.nodes.get(id)?.name ?? id;
const quote = s => String(s ?? '').replace(/\s+/g, ' ').trim().slice(0, 300);

const BARE_GENERIC_HEADS = new Set([
  'man', 'woman', 'person', 'people', 'figure', 'figures', 'stranger', 'voice', 'shadow',
  'someone', 'anyone', 'nobody', 'everyone', 'group', 'crowd', 'pair', 'couple', 'two', 'three',
  'place', 'room', 'building', 'space', 'area', 'spot', 'somewhere', 'inside', 'outside', 'here', 'there'
]);

export function isTarget(g, kind, id) {
  if (typeof id !== 'string') return false;
  const n = g.nodes.get(id);
  if (!n || n.kind !== kind) return false;
  const cls = mentionClass(n.name);
  if (!cls) return true;
  if (cls === 'pronoun') return false;
  const words = String(n.name ?? '').trim().toLowerCase()
    .replace(/^(?:the|a|an|this|that|these|those|some|another|his|her|their|my|our)\s+/i, '')
    .split(/\s+/).filter(Boolean);
  if (words.length >= 2) return true;
  if (words.length === 1 && !BARE_GENERIC_HEADS.has(words[0])) return true;
  return false;
}

/** Named (non-mention) nodes of the kind that appear in the window's time points: the evidence-backed candidates. */
function presentIn(g, kind, tps, anchorTp = null) {
  const want = new Set(tps.map(t => t.id));
  const hit = g.byKind(kind).filter(n => isTarget(g, kind, n.id) && (n.time_points ?? []).some(t => want.has(t))).map(n => ({ id: n.id, name: n.name }));
  if (kind === 'locations' && anchorTp && g.tpIdx.has(anchorTp)) {
    const idx = g.tpIdx.get(anchorTp);
    const seen = new Set(hit.map(x => x.id));
    // Scene-Window Location Anchor: include the nearest upstream named scene location(s) established at or before this time point
    let bestJ = -1;
    for (const n of g.byKind('locations')) {
      if (!isTarget(g, 'locations', n.id)) continue;
      for (const j of n.idx ?? []) {
        if (j <= idx && j >= bestJ) bestJ = j;
      }
    }
    if (bestJ >= 0) {
      for (const n of g.byKind('locations')) {
        if (isTarget(g, 'locations', n.id) && !seen.has(n.id) && (n.idx ?? []).some(j => j >= bestJ - 2 && j <= idx)) {
          seen.add(n.id);
          hit.push({ id: n.id, name: n.name });
        }
      }
    }
  }
  return hit;
}

const keyOf = m => `${m.node}|${m.time_point}`;

/** The first answer per asked mention key (the first-answer rule of writeMentions). */
export function answersOf(row) {
  const asked = new Set(row.mentions.map(keyOf)), out = new Map();
  for (const d of Array.isArray(row?.decisions) ? row.decisions : []) {
    for (const m of Array.isArray(d?.mentions) ? d.mentions : []) {
      if (!m || typeof m !== 'object') continue;
      const key = keyOf(m);
      if (asked.has(key) && !out.has(key)) out.set(key, m);
    }
  }
  return out;
}

/** An answer resolves a mention when it names a named node of the kind, with evidence, and is not marked unresolved (writeMentions' rule). */
export const resolves = (g, kind, m) => isTarget(g, kind, m?.refers_to) && !!quote(m.evidence) && m.status !== 'unresolved' && m.refers_to !== m.node;

/** Named (non-mention) character cues of a window: ALL-CAPS speaker cues such as "JULIE:" or "JULIE (V.O.):", as "[time_point] NAME". */
export function cuesIn(tps) {
  const out = [];
  for (const t of tps) {
    for (const x of String(t.text ?? '').matchAll(/(?:^|\s)([A-Z][A-Z .'-]{1,40}?)(?:\s*\([^)]*\))?:\s/g)) {
      const line = `[${t.id}] ${x[1].trim()}`;
      if (x[1].trim() && !out.includes(line)) out.push(line);
    }
  }
  return out.slice(0, 20);
}

/** The nearest named character that spoke or acted (spoken_by / done_by) at or before time point index i: {id, name, time_point} or null. */
export function lastNamedActor(g, i) {
  let best = null;
  for (const s of g.semantic) {
    if (s.relation !== 'spoken_by' && s.relation !== 'done_by') continue;
    if (g.nodes.get(s.target)?.kind !== 'characters' || mentionClass(g.nodes.get(s.target).name)) continue;
    for (const t of s.time_points ?? []) {
      const j = g.tpIdx.get(t);
      if (j !== undefined && j <= i && (!best || j > best.j)) best = { j, id: s.target, name: nameOf(g, s.target), time_point: t };
    }
  }
  return best ? { id: best.id, name: best.name, time_point: best.time_point } : null;
}

/** One mention row of the second (wide) pass: the widened window, the speaker cues in it, the named characters present at this time point and the 2 before it, the last named actor. */
function wideRow(g, kind, m) {
  const i = g.tpIdx.get(m.time_point) ?? 0;
  const wide = widenedWindow(g, m.time_point);
  const tps = wide ? wide.time_points.map(id => g.tps[g.tpIdx.get(id)]) : windowTps(g, m.time_point, WIDE);
  const recent = g.tps.slice(Math.max(0, i - 2), i + 1);
  return {
    node: m.node, name: m.text ?? nameOf(g, m.node), time_point: m.time_point, window: wide ? wide.text : windowLines(tps),
    cues: cuesIn(tps), present: presentIn(g, kind, recent, m.time_point), characters_present: presentIn(g, 'characters', recent),
    last_named_actor: lastNamedActor(g, i), wide: true,
    ...(kind === 'locations' && sceneHeadingOf(g, m.time_point) ? { scene_heading: sceneHeadingOf(g, m.time_point) } : {}),
    ...(g.tps[i]?.scene_flow ? { scene_flow: g.tps[i].scene_flow } : {}),
    ...(g.tps[i]?.beat ? { beat: g.tps[i].beat } : {}),
  };
}

/**
 * Second pass (Binding Round 1, mentions): every mention the first pass left unresolved (no answer, or an answer without a named
 * node and evidence) goes once more with the wide window, the speaker cues, the characters present at its time point and the 2 before,
 * and the last named actor. Only still-open mentions are sent. Returns {decisions, calls, asked}.
 */
export async function secondPass(ctx, g, kind, row) {
  const first = answersOf(row);
  const open = row.mentions.filter(m => !resolves(g, kind, first.get(keyOf(m))));
  const chunks = chunkOf(open, MENTION_CHUNK);
  const decisions = await Promise.all(chunks.map((chunk, i) => callBinding(ctx, {
    round: 1, kind, job: `${kind}_mentions_wide${i + 1}`, variant: 'mentions',
    body: { pass: 'second', mentions: chunk.map(m => wideRow(g, kind, m)) },
  })));
  return { decisions, calls: chunks.length, asked: open.length };
}

/**
 * Merge the second pass into the first: for each mention whose first answer does not resolve it, the second pass's answer for that
 * mention replaces it (the name wins when the wide pass finds it). Answers the first pass never asked about are appended. The result
 * has the same shape as mentionRow: {mentions, decisions, calls}.
 */
export function mergePasses(g, kind, row, second) {
  const first = answersOf(row), over = new Map();
  for (const d of Array.isArray(second?.decisions) ? second.decisions : []) {
    for (const m of Array.isArray(d?.mentions) ? d.mentions : []) {
      if (m && typeof m === 'object' && !over.has(keyOf(m))) over.set(keyOf(m), m);
    }
  }
  const decisions = row.decisions.map(d => {
    if (!d || !Array.isArray(d.mentions)) return d;
    return { ...d, mentions: d.mentions.map(m => {
      if (!m || typeof m !== 'object' || first.get(keyOf(m)) !== m || resolves(g, kind, m)) return m;
      return over.get(keyOf(m)) ?? m;
    }) };
  });
  const appended = [...over].filter(([k]) => !first.has(k)).map(([, m]) => m);
  if (appended.length) decisions.push({ mentions: appended });
  return { mentions: row.mentions, decisions, calls: (row.calls ?? 0) + (second?.calls ?? 0) };
}

/**
 * The mention calls of one kind, from the graph read at the start of Round 1 (in parallel; called inside the Round 1 wave).
 * First pass: the narrow window per mention. Second pass (secondPass): the still-open mentions once more, with the wide window.
 * Returns {mentions, decisions, calls}.
 */
export async function mentionRow(ctx, g, kind) {
  const st = mentionState(g, kind);
  const mentions = st.mentions.filter(m => !ctx.scope || ctx.scope.has(m.time_point));   // Add Source: only the scope's mentions
  const chunks = chunkOf(mentions, MENTION_CHUNK);
  // directive 64: location mentions also get the context of their moment and the wide window where the nearby text names no place
  const placeNames = kind === 'locations' ? g.byKind('locations').filter(n => !mentionClass(n.name)).map(n => n.name) : [];
  const row = m => {
    const { tps, wide } = kind === 'locations' ? locationWindow(g, m.time_point, placeNames) : { tps: windowTps(g, m.time_point), wide: false };
    return {
      node: m.node, name: m.text ?? nameOf(g, m.node), time_point: m.time_point, window: windowLines(tps), present: presentIn(g, kind, tps, m.time_point),
      ...(kind === 'locations' ? { context: contextAt(g, [g.tpIdx.get(m.time_point)], m.node), wide, ...(sceneHeadingOf(g, m.time_point) ? { scene_heading: sceneHeadingOf(g, m.time_point) } : {}) } : {}),
      ...(g.tps[g.tpIdx.get(m.time_point)]?.scene_flow ? { scene_flow: g.tps[g.tpIdx.get(m.time_point)].scene_flow } : {}),
      ...(g.tps[g.tpIdx.get(m.time_point)]?.beat ? { beat: g.tps[g.tpIdx.get(m.time_point)].beat } : {}),
    };
  };
  const decisions = await Promise.all(chunks.map((chunk, i) => callBinding(ctx, {
    round: 1, kind, job: `${kind}_mentions${i + 1}`, variant: 'mentions',
    body: { mentions: chunk.map(row) },
  })));
  const first = { mentions, decisions, calls: chunks.length };
  const second = await secondPass(ctx, g, kind, first);
  return mergePasses(g, kind, first, second);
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
      if (typeof m.parent === 'string' && m.parent.trim()) out.push({ node: m.node, parent: m.parent, evidence: m.parent_evidence, time_point: m.time_point });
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
  const resolved = new Map(), unresolvedNotes = new Map(), seen = new Set(), tpResolved = [], inScene = [];
  const tpAsked = new Map(row.mentions.filter(m => m.text).map(m => [`${m.node}|${m.time_point}`, m]));
  const noteOn = (map, id, line) => { if (!map.has(id)) map.set(id, []); map.get(id).push(line); };
  const stats = { calls: row.calls, failed_calls: row.decisions.filter(d => !d).length, asked: row.mentions.length, resolved: 0, unresolved: 0, unanswered: 0,
    no_evidence: 0, links: { refers_to: 0, born_from: 0, same_as: 0 }, notes_written: 0 };
  for (const d of row.decisions) {
    for (const m of Array.isArray(d?.mentions) ? d.mentions : []) {
      if (!m || typeof m !== 'object') continue;
      const key = `${m.node}|${m.time_point}`;
      if (!asked.has(key) || seen.has(key)) continue;   // an answer for a mention that was not asked (or twice): the first one stands
      seen.add(key);
      const target = isTarget(g, kind, m.refers_to) ? canon(m.refers_to) : null;
      const evidence = quote(m.evidence);
      if (target && tpAsked.has(key) && evidence && m.status !== 'unresolved') {
        tpResolved.push({ ...tpAsked.get(key), target, evidence });
        if (m.in_scene === true) inScene.push({ time_point: m.time_point, target });
        stats.resolved++;
      } else if (target && !tpAsked.has(key) && target !== canon(m.node) && evidence && m.status !== 'unresolved') {
        resolved.set(key, { node: m.node, time_point: m.time_point, target, evidence });
        if (m.in_scene === true) inScene.push({ time_point: m.time_point, target });
        stats.resolved++;
      } else {
        stats.unresolved++;
        // AMEND 53: no evidence, no resolution. A suggestion the model made without evidence is kept as text, never as a link.
        if (typeof m.refers_to === 'string' && m.refers_to) {
          stats.no_evidence++;
          noteOn(unresolvedNotes, tpAsked.get(key)?.notes_node ?? m.node, `mention ${m.time_point}: possibly ${nameOf(g, m.refers_to)} (${m.refers_to}) - not resolved (no evidence or not a named ${kind} node)${evidence ? `: "${evidence}"` : ''}`);
        }
      }
    }
  }
  stats.unanswered = [...asked].filter(k => !seen.has(k)).length;
  const tally = newTally(`binding_1_mentions_${kind}`);
  // resolved mentions: one refers_to link per (mention node, identity), time-scoped; the evidence as a notes line on the mention node
  if (resolved.size) {
    const per = new Map(), lines = new Map();
    for (const r of resolved.values()) {
      const k = `${r.node}|${r.target}`;
      if (!per.has(k)) per.set(k, { node: r.node, target: r.target, time_points: [] });
      per.get(k).time_points.push(r.time_point);
      noteOn(lines, r.node, `refers_to ${r.time_point}: ${nameOf(g, r.target)} (${r.target}) - "${r.evidence}"`);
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
  if (tpResolved.length) stats.absorbed = await absorbTpMentions(ctx, tally, tpResolved);
  if (inScene.length) stats.cast_time_points = await joinCast(ctx, tally, g, canon, inScene);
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

/** Resolved mentions the model answers are in the scene join their time point's cast; the cast already there stays. */
async function joinCast(ctx, tally, g, canon, list) {
  const add = new Map();
  for (const r of list) { if (!add.has(r.time_point)) add.set(r.time_point, []); add.get(r.time_point).push(r.target); }
  const entries = [];
  for (const [time_point, ids] of add) {
    const have = g.tps[g.tpIdx.get(time_point)]?.cast ?? [], fresh = uniq(ids).filter(id => !have.some(h => canon(h) === id));
    if (fresh.length) entries.push({ time_point, cast: [...have, ...fresh] });
  }
  for (const part of chunkOf(entries, 150)) await send(ctx, tally, { time_point: part });
  return entries.length;
}

const OWNER_LINE = /^(spoken_by|done_by|held_by|worn_by): (.*)$/;
/**
 * Absorb resolved time point mentions into their named character (the name is the winner): the character gains the time point,
 * every owner the Time Graph left as text for that mention at that time point (`spoken_by: he` on the line's node) becomes a link to
 * the character, and the evidence is a notes line on the character and on the time point's notes node.
 */
async function absorbTpMentions(ctx, tally, list) {
  let g = await readGraph(ctx);
  const out = { mentions: list.length, time_points_added: 0, owner_links: 0 };
  const add = new Map();
  for (const r of list) { if (!add.has(r.target)) add.set(r.target, new Set()); add.get(r.target).add(r.time_point); }
  const chars = [];
  for (const [id, tps] of add) {
    const n = g.nodes.get(id);
    if (!n) continue;
    const have = new Set(n.time_points ?? []), fresh = [...tps].filter(t => !have.has(t));
    if (!fresh.length) continue;
    out.time_points_added += fresh.length;
    chars.push({ node: id, expected_version: n.version, time_points: [...have, ...fresh].sort((a, b) => (g.tpIdx.get(a) ?? 0) - (g.tpIdx.get(b) ?? 0)) });
  }
  for (const part of chunkOf(chars, 150)) await send(ctx, tally, { characters: part });
  g = await readGraph(ctx);
  const semantic = [], worn = new Map();
  for (const r of list) {
    for (const n of g.nodes.values()) {
      if (!['dialogue', 'action', 'props', 'wardrobe'].includes(n.kind) || !(n.time_points ?? []).includes(r.time_point)) continue;
      for (const line of String(n.fields?.notes ?? n.notes ?? '').split('\n')) {
        const x = OWNER_LINE.exec(line);
        if (!x || normName(x[2]) !== normName(r.text)) continue;
        if (x[1] === 'worn_by') { if (!worn.has(n.id)) worn.set(n.id, new Set()); worn.get(n.id).add(r.target); }
        else semantic.push({ node: n.id, expected_version: n.version, operation: 'add', relation: x[1], target: r.target, time_points: [r.time_point] });
      }
    }
  }
  const wornForms = [...worn].map(([id, ids]) => {
    const n = g.nodes.get(id), cur = (n.fields?.worn_by ?? []).map(x => (typeof x === 'string' ? x : x?.id)).filter(Boolean);
    return { node: id, expected_version: n.version, worn_by: uniq([...cur, ...ids]) };
  });
  out.owner_links = semantic.length + wornForms.length;
  for (const part of chunkOf(wornForms, 150)) await send(ctx, tally, { wardrobe: part });
  for (const part of chunkOf(semantic, 150)) await send(ctx, tally, { semantic_relation: part });
  const lines = new Map(), noteOn = (id, line) => { if (!lines.has(id)) lines.set(id, []); lines.get(id).push(line); };
  for (const r of list) {
    const name = g.nodes.get(r.target)?.name ?? r.target;
    noteOn(r.notes_node, resolvedLine(r.text, name, r.target, r.evidence));
    noteOn(r.target, `absorbs mention "${r.text}" at ${r.time_point}: "${r.evidence}"`);
  }
  await writeNotes(ctx, tally, lines);
  return out;
}

/** The extra tag of a character left open (directive 66): the same notes line Binding writes; `left` = its open time points. */
export const extraLine = left => `role: extra (background character at ${left.join(', ')}; the text does not show who this is)`;
export const ROLE_EXTRA = /^role: extra\b/;

/** Mark every mention node still unresolved after Round 1 (AMEND 53 / 53b); a line already on the node is not written twice. */
export async function markUnresolved(ctx) {
  const g = await readGraph(ctx);
  const lines = new Map();
  let marked = 0;
  for (const kind of ['characters', 'locations']) {
    for (const [id, open] of mentionState(g, kind).open) {
      const left = ctx.scope ? open.filter(t => ctx.scope.has(t)) : open;   // Add Source: an extra is marked only at a scope time point
      if (!left.length) continue;
      const n = g.nodes.get(id), have = String(n.fields?.notes ?? n.notes ?? '');
      const list = [`unresolved: true (time points: ${left.join(', ')})`];
      if (kind === 'characters') list.push(extraLine(left));
      const fresh = list.filter(line => !have.includes(line));
      marked++;
      if (fresh.length) lines.set(id, fresh);
    }
  }
  // time point mentions still open: an extra on their time point (never a character of its own)
  for (const m of tpMentions(g)) {
    if (m.resolved || (ctx.scope && !ctx.scope.has(m.time_point))) continue;
    const n = g.nodes.get(m.notes_node), line = tpExtraLine(m.text, m.time_point);
    marked++;
    if (String(n.fields?.notes ?? n.notes ?? '').includes(line)) continue;
    lines.set(m.notes_node, [...(lines.get(m.notes_node) ?? []), line]);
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
    tp_mentions: ch.counts.tp_mentions, tp_mentions_resolved: ch.counts.tp_mentions_resolved, tp_mentions_open: ch.counts.tp_mentions_open,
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
