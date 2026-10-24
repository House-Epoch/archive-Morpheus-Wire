// Graph Binding, rounds 1 and 2 (stage2 mode 'binding').
// Round 1 binds identities inside a kind (characters, locations, props, time of day); round 2 binds the nodes that point at
// them (dialogue, action, wardrobe). Every model call is a DIRECT call (no Story Atom job loop); every binding call runs twice
// with identical input and a third tie-break call settles only what the two answers disagree on. Everything is written through
// story_atom_change. Nothing is ever retired, deleted, renamed or split: identities are expressed as born_from (characters) and
// same_as (every other kind), owners as spoken_by / done_by / involves / worn_by.
import { answerOf } from '../pregraph.mjs';
import { answersLogFor } from '../answers-log.mjs';
import {
  loadDefs, schemaBlock, rosterBlock, tieredCall, usageFields, S, idField, newVsReused, nameKey, loadPrompt, tier1Text,
  IDENTITY_REASON, prepareWrite, sendDeferredNotes, deferredForms, ENUM_BUDGET,
} from './schema.mjs';
// mentions.mjs imports this module too (a cycle with no top-level use on either side): mentionClass judges a name as a mention or a place
import { mentionClass as mentionClassOf } from './mentions.mjs';

export const CHUNK = 60;            // nodes per round 1 / wardrobe call
export const STRETCH = 40;          // time points per dialogue / action call
export const ROSTER_PAD = 2;        // time points of roster context around a stretch
export const WRITE_CHUNK = 150;     // semantic entries per story_atom_change
export const TOD_CHUNK = 200;       // time point writes per story_atom_change
export const EVIDENCE_WORDS = 150;  // word budget of one node's evidence (about 200 tokens)
export const READINGS = ['dawn', 'morning', 'midday', 'afternoon', 'late_afternoon', 'dusk', 'evening', 'night'];
const ATTEMPTS = 3;
const STOP = new Set(['the', 'a', 'an', 'of', 'int', 'ext', 'day', 'night', 'continuous', 'v', 'o', 's', 'cont', 'd']);
const ONE = { characters: 'person', locations: 'place', props: 'object', wardrobe: 'outfit' };
// Directive 72: model content that has no target id to be written on lands as this labelled notes text on the nearest valid node.
export const UNPLACED = 'binding (unplaced)';
/** The landing line: the label, the content, and the id it was for when that id is not in the graph. */
export const unplacedText = (line, was = '') => `${UNPLACED}: ${line}${was ? ` (for ${was}, not in the graph)` : ''}`;
const realGroups = list => list.filter(gr => gr.members.length);
const unplacedGroups = list => list.filter(gr => !gr.members.length);

// ---------------------------------------------------------------- call types, schema options, answer forms
// callType = binding_<kind> | binding_tiebreak_<kind> | binding_reconcile_<kind> (reconcile: characters, locations, props, wardrobe)
// | binding_mentions_<kind> (Round 1 mention calls, directive 53 / OVERRIDE 8: characters, locations; studio/skill/mentions.mjs).
const BASE_KINDS = ['characters', 'locations', 'props', 'time_of_day', 'dialogue', 'action', 'wardrobe'];
const SCHEMA_OPTS = {
  characters: { kinds: ['characters'], relations: [] },
  locations: { kinds: ['locations'], relations: ['same_as'] },
  props: { kinds: ['props'], relations: ['same_as'] },
  time_of_day: { kinds: ['time_of_day'], relations: ['same_as'], timePoint: true },
  dialogue: { kinds: ['dialogue', 'characters'], relations: ['spoken_by', 'same_as'] },
  action: { kinds: ['action', 'characters', 'props', 'locations'], relations: ['done_by', 'involves', 'same_as'] },
  wardrobe: { kinds: ['wardrobe', 'characters'], relations: ['same_as'] },
};
// Round 1 mention calls (directive 53 / OVERRIDE 8): pronouns and vague mentions resolved per time point (refers_to), in the Round 1 wave.
export const MENTION_KINDS = ['characters', 'locations'];
const MENTION_SCHEMA = {
  characters: { kinds: ['characters'], relations: ['refers_to'] },
  locations: { kinds: ['locations'], relations: ['refers_to'] },
};
// Directive 59: the place a location sits inside (the parent field), from the Round 1 location grouping and mention calls.
export const PARENT_DESC = 'the place this one sits inside: the id of an existing location, or the exact name of a new place the time point text names; null when the text does not show it';
const OWNER_KINDS = { dialogue: ['characters'], action: ['characters', 'props', 'locations'], wardrobe: ['characters'] };
const fill = (text, vars) => text.replace(/\{\{(\w+)\}\}/g, (whole, k) => (k in vars ? vars[k] : whole));
const parseCallType = callType => {
  const m = /^binding_(?:(tiebreak|reconcile|mentions)_)?(.+)$/.exec(callType);
  if (!m || !SCHEMA_OPTS[m[2]] || (m[1] === 'mentions' && !MENTION_SCHEMA[m[2]])) throw new Error('unknown binding call type ' + callType);
  return { variant: m[1] ?? '', kind: m[2] };
};

/**
 * The answer form (strict JSON schema) of one call type. ids = null -> every id field is a plain string (formatStatic, only used to
 * render Tier 1); ids = {of(kinds) -> snapshot ids, tps} -> id fields are enums of snapshot ids while they fit the budget (formatSent).
 */
export function answerFormat(defs, callType, ids = null) {
  const { variant, kind } = parseCallType(callType);
  const budget = { left: ENUM_BUDGET };
  const id = (kinds, d, nullable = false) => (ids ? idField(ids.of(kinds), d, budget, nullable) : nullable ? S.nstr(d) : S.str(d));
  const tp = d => (ids ? idField(ids.tps, d, budget) : S.str(d));
  const evidence = () => S.arr(S.str('time point id'));
  const group = (members, withEvidence) => S.obj({
    canonical: S.str('FULLEST NAME AS WRITTEN'), members: S.arr(members),
    ...(withEvidence ? { evidence: evidence() } : {}), why: S.str('one short line'),
  });
  const groups = (withEvidence = true) => S.arr(group(variant === 'reconcile' ? S.str('id of an item you join') : id([kind], `${kind} node id`), withEvidence));
  const own = () => id([kind], `${kind} node id`);
  const owners = d => S.arr(id(OWNER_KINDS[kind] ?? [], d));
  const continuations = () => S.arr(S.obj({ members: S.arr(own()) }));
  const parentItem = () => S.obj({
    node: own(), parent: S.nstr(PARENT_DESC),
    evidence: S.str('the exact source words that show it sits inside that place, or the name part (name_evidence) when the parent is one of its name matches; empty when none'), time_point: tp('time point id where the evidence is'),
  });
  if (variant === 'reconcile') return S.obj({ groups: groups() });
  if (variant === 'mentions') return S.obj({
    mentions: S.arr(S.obj({
      node: own(), time_point: tp('time point id of this mention'),
      refers_to: id([kind], `named ${kind} id the text shows this mention is; null when the text does not show it`, true),
      evidence: S.str('the exact source words that show it; empty when unresolved'),
      status: S.enum(['resolved', 'unresolved'], 'resolved only with evidence'),
      ...(kind === 'locations' ? { parent: S.nstr(PARENT_DESC), parent_evidence: S.str('the exact source words that show this mention sits inside that parent, or the name part (name_evidence) when the parent is one of its name matches; empty when none') } : {}),
    })),
  });
  switch (kind) {
    case 'locations': return S.obj({ groups: groups(), parents: S.arr(parentItem(), 'PARENTS: one entry per location that sits inside another place; [] when none') });
    case 'characters': case 'props': return S.obj({ groups: groups() });
    case 'time_of_day': {
      const reading = () => S.enum(defs.timeOfDay, 'time of day reading');
      return variant === 'tiebreak'
        ? S.obj({ readings: S.arr(S.obj({ time_point: tp('time point id'), reading: reading() })), groups: groups(false) })
        : S.obj({ changes: S.arr(S.obj({ from: tp('time point id where this reading starts'), reading: reading(), evidence: S.str('the exact source words that signal it') })), groups: groups(false) });
    }
    case 'dialogue': return S.obj({
      lines: S.arr(S.obj({ node: own(), speaker: id(['characters'], 'canonical character id', true), off_screen: S.bool(), evidence: evidence() })), continuations: continuations(),
    });
    case 'action': return S.obj({
      actions: S.arr(S.obj({ node: own(), done_by: owners('canonical character, prop or location id'), involves: owners('canonical id'), evidence: evidence() })), continuations: continuations(),
    });
    case 'wardrobe': return S.obj({
      wardrobe: S.arr(S.obj({ node: own(), worn_by: owners('canonical character id'), evidence: evidence() })), groups: groups(false),
    });
    default: throw new Error('no answer form for ' + callType);
  }
}

const tier1Cache = new WeakMap();
/** Tier 1 of one call type: schema block, the prompt with its static placeholders filled, the answer form. Identical on every call of that type. */
export function tier1For(defs, callType) {
  if (!tier1Cache.has(defs)) tier1Cache.set(defs, new Map());
  const cache = tier1Cache.get(defs);
  if (!cache.has(callType)) {
    const { variant, kind } = parseCallType(callType);
    const prompt = fill(loadPrompt(variant === 'mentions' ? `binding_mentions_${kind}` : variant ? `binding_${variant}` : `binding_${kind}`), { KIND: kind, ONE: ONE[kind] });
    cache.set(callType, tier1Text({ schema: schemaBlock(defs, variant === 'mentions' ? MENTION_SCHEMA[kind] : SCHEMA_OPTS[kind]), prompt, format: answerFormat(defs, callType, null) }));
  }
  return cache.get(callType);
}

const callTypesOf = () => [
  ...BASE_KINDS.flatMap(kind => [`binding_${kind}`, `binding_tiebreak_${kind}`]),
  ...Object.keys(ONE).map(kind => `binding_reconcile_${kind}`),
  ...MENTION_KINDS.map(kind => `binding_mentions_${kind}`),
];

/** {callType: Tier 1 text} for every call type. */
export function bindingTier1s(defs) {
  if (!defs) throw new Error('bindingTier1s needs the Story Atom definitions (await loadDefs())');
  return Object.fromEntries(callTypesOf().map(t => [t, tier1For(defs, t)]));
}
/** Same texts as bindingTier1s (the exact system message of each call type). */
export const bindingPrompts = defs => bindingTier1s(defs);

// ---------------------------------------------------------------- Tier 2: one snapshot per round
/** The round's snapshot read: roster text (Tier 2), ids by kind for the enums, existing ids / names for new-vs-reused. */
function makeSnap(defs, g, { kinds = null } = {}) {
  const nodes = [...g.nodes.values()].filter(n => !kinds || kinds.includes(n.kind)).map(({ id, kind, name }) => ({ id, kind, name }));
  const byKind = new Map();
  for (const n of nodes) { if (!byKind.has(n.kind)) byKind.set(n.kind, []); byKind.get(n.kind).push(n.id); }
  const formats = new Map();
  const snap = {
    tier2: rosterBlock(nodes, { canonOf: canonicalMap(g), defs }),
    ids: new Set(nodes.map(n => n.id)), names: new Set(nodes.map(n => nameKey(n.name)).filter(Boolean)),
    idsFor: { of: kinds => uniq(kinds.flatMap(k => byKind.get(k) ?? [])), tps: g.tps.map(t => t.id) },
    format: callType => { if (!formats.has(callType)) formats.set(callType, answerFormat(defs, callType, snap.idsFor)); return formats.get(callType); },
  };
  return snap;
}

/** What an answer pointed at (refs) and the canonical names it asks for that match no existing node (news), for new-vs-reused counts. */
function refsNews(decision, snap) {
  const refs = [], news = [];
  const d = decision ?? {};
  for (const gr of Array.isArray(d.groups) ? d.groups : []) {
    refs.push(...(Array.isArray(gr?.members) ? gr.members : []));
    if (typeof gr?.canonical === 'string' && !snap.names.has(nameKey(gr.canonical))) news.push(gr.canonical);
  }
  for (const e of [d.lines, d.actions, d.wardrobe].flatMap(l => (Array.isArray(l) ? l : []))) {
    if (!e || typeof e !== 'object') continue;
    refs.push(e.node, e.speaker, ...(Array.isArray(e.done_by) ? e.done_by : []), ...(Array.isArray(e.involves) ? e.involves : []), ...(Array.isArray(e.worn_by) ? e.worn_by : []));
  }
  for (const c of Array.isArray(d.continuations) ? d.continuations : []) refs.push(...(Array.isArray(c?.members) ? c.members : []));
  return { refs, news };
}

// ---------------------------------------------------------------- pure helpers
export const normName = s => String(s ?? '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
export const nameTokens = s => normName(s).split(' ').filter(t => t.length >= 3 && !STOP.has(t));
const longest = names => names.reduce((best, n) => (String(n ?? '').length > best.length ? String(n) : best), '');
const chunkOf = (arr, size) => Array.from({ length: Math.ceil(arr.length / size) }, (_, i) => arr.slice(i * size, (i + 1) * size));
const uniq = list => [...new Set(list)];

/**
 * Code pre-grouping, hints only. nodes: [{id, name, time_points}]. Union nodes that share a significant name token, or whose
 * name is a prefix/suffix fragment of another (len >= 2), or that share a time point and one name contains the other.
 * Returns arrays of ids (size >= 2) in input order.
 */
export function candidatesOf(nodes) {
  const parent = new Map(nodes.map(n => [n.id, n.id]));
  const find = x => { while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); } return x; };
  const union = (a, b) => { const ra = find(a), rb = find(b); if (ra !== rb) parent.set(rb, ra); };
  const byToken = new Map();
  for (const n of nodes) for (const t of new Set(nameTokens(n.name))) { if (!byToken.has(t)) byToken.set(t, []); byToken.get(t).push(n.id); }
  for (const ids of byToken.values()) for (let i = 1; i < ids.length; i++) union(ids[0], ids[i]);
  const norm = nodes.map(n => normName(n.name));
  const compact = norm.map(s => s.replace(/ /g, ''));
  const tps = nodes.map(n => new Set(n.time_points || []));
  for (let i = 0; i < nodes.length; i++) {
    for (let j = i + 1; j < nodes.length; j++) {
      if (find(nodes[i].id) === find(nodes[j].id)) continue;
      const [x, y] = compact[i].length <= compact[j].length ? [compact[i], compact[j]] : [compact[j], compact[i]];
      if (x.length >= 2 && y.length > x.length && (y.startsWith(x) || y.endsWith(x))) { union(nodes[i].id, nodes[j].id); continue; }
      if (norm[i] && norm[j] && (norm[i].includes(norm[j]) || norm[j].includes(norm[i])) && [...tps[i]].some(t => tps[j].has(t))) union(nodes[i].id, nodes[j].id);
    }
  }
  const groups = new Map();
  for (const n of nodes) { const r = find(n.id); if (!groups.has(r)) groups.set(r, []); groups.get(r).push(n.id); }
  return [...groups.values()].filter(g => g.length >= 2);
}

/**
 * Claims groups in list order (directive 69 b, send-back 1: nothing the model wrote is dropped). One membership per node: a member id
 * that is not in valid (not a node of the row, or invented) is kept as `unknown` text on its group; a member that an earlier group
 * already holds stays in that earlier group and is kept as `overlap` ({node, with: that group's canonical}) text on the node.
 * A group with fewer than two members and no text holds no content and is dropped; anything else is kept.
 */
export function claimGroups(list, valid, nameOf = id => id, home = [...valid][0] ?? null) {
  const holder = new Map(), out = [];
  for (const e of Array.isArray(list) ? list : []) {
    if (!e || typeof e !== 'object') continue;
    const members = [], unknown = [...(Array.isArray(e.unknown) ? e.unknown : [])], overlap = [...(Array.isArray(e.overlap) ? e.overlap : [])];
    const unplaced = [...(Array.isArray(e.unplaced) ? e.unplaced : [])];
    for (const raw of Array.isArray(e.members) ? e.members : []) {
      if (typeof raw !== 'string' || !valid.has(raw)) { unknown.push(typeof raw === 'string' ? raw : JSON.stringify(raw)); continue; }
      if (members.includes(raw) || overlap.some(o => o.node === raw)) continue;
      if (holder.has(raw)) { overlap.push({ node: raw, with: holder.get(raw).canonical }); continue; }
      members.push(raw);
    }
    // directive 72 (item 13): a name given to a group of one (or of none) is text on its member (the home node when there is none)
    const named = typeof e.canonical === 'string' && e.canonical.trim() ? e.canonical.trim() : null;
    if (named && members.length < 2 && !(members.length === 1 && normName(named) === normName(nameOf(members[0])))) {
      unplaced.push(members.length ? `group named "${named}" (only this member is in the group)` : `group named "${named}" (no member of this row)`);
    }
    if (members.length < 2 && !unknown.length && !overlap.length && !unplaced.length) continue;
    const canonical = named ?? longest(members.map(nameOf));
    const entry = {
      canonical, members, evidence: Array.isArray(e.evidence) ? e.evidence : [],
      ...(typeof e.why === 'string' ? { why: e.why } : {}),
      ...(unknown.length ? { unknown } : {}), ...(overlap.length ? { overlap } : {}), ...(unplaced.length ? { unplaced } : {}),
      home: e.home ?? home,
    };
    members.forEach(id => holder.set(id, entry));
    out.push(entry);
  }
  return out;
}

/**
 * Group list from a model answer: the answer's groups claimed against the valid ids (see claimGroups). Directive 72: a non-object group
 * entry, or a members value that is not a list, is kept as text on the home node (nothing is refused).
 */
export function normGroups(list, valid, nameOf = id => id, home = [...valid][0] ?? null) {
  const items = (Array.isArray(list) ? list : []).map(g => {
    if (g === null || g === undefined) return null;
    if (typeof g !== 'object' || Array.isArray(g)) return { members: [], evidence: [], unplaced: [`group entry: ${JSON.stringify(g)}`] };
    const unplaced = g.members !== undefined && g.members !== null && !Array.isArray(g.members) ? [`members: ${JSON.stringify(g.members)}`] : [];
    return {
      canonical: typeof g.canonical === 'string' ? g.canonical : undefined,
      members: Array.isArray(g.members) ? g.members : [],
      evidence: Array.isArray(g.evidence) ? g.evidence.map(x => (typeof x === 'string' ? x : JSON.stringify(x)))
        : (g.evidence == null ? [] : [typeof g.evidence === 'string' ? g.evidence : JSON.stringify(g.evidence)]),
      ...(typeof g.why === 'string' ? { why: g.why } : {}),
      ...(unplaced.length ? { unplaced } : {}),
    };
  });
  return claimGroups(items.filter(Boolean), valid, nameOf, home);
}

/** Map node -> first entry, for per-item answers ({node, ...}): the first entry of a node in the valid set (later ones: itemTextOf). */
export function normItems(list, valid) {
  const out = new Map();
  for (const e of Array.isArray(list) ? list : []) if (e && typeof e === 'object' && typeof e.node === 'string' && valid.has(e.node) && !out.has(e.node)) out.set(e.node, e);
  return out;
}

/**
 * Directive 72 (item 12): the item entries normItems does not hold as values, as text: a later entry for a node, an entry for a node outside
 * the valid set (text on home, the nearest valid node), a non-object entry (text on home). Returns [{node, unplaced: [line]}].
 */
export function itemTextOf(list, valid, home) {
  const out = [], first = new Set();
  for (const e of Array.isArray(list) ? list : []) {
    if (e === null || e === undefined || !home) continue;
    if (!e || typeof e !== 'object' || typeof e.node !== 'string' || !valid.has(e.node)) {
      out.push({ node: home, unplaced: [`entry for ${typeof e?.node === 'string' ? e.node : 'no node in this row'}: ${JSON.stringify(e)}`] });
      continue;
    }
    if (!first.has(e.node)) { first.add(e.node); continue; }   // the first entry of a node is its value (normItems)
    out.push({ node: e.node, unplaced: [`later entry for this node: ${JSON.stringify(e)}`] });
  }
  return out;
}

/** The raw item entries of an answer, unnormalised (every entry; a non-object one is kept as it is): the candidates of the parent writer. */
export const rawItemsOf = list => (Array.isArray(list) ? list : []).filter(e => e !== null && e !== undefined);

/**
 * Partition comparison of two group lists, restricted to nodes either grouped. A node is AGREED when its set of co-members is
 * identical in both answers, DISPUTED otherwise. Agreed groups keep the fuller canonical of the two.
 */
export function compareGroups(a, b) {
  const key = g => [...g.members].sort().join('\u0001');
  const co = list => { const m = new Map(); for (const g of list) { const k = key(g); for (const id of g.members) m.set(id, k); } return m; };
  const ca = co(a), cb = co(b), disputed = new Set();
  for (const id of new Set([...ca.keys(), ...cb.keys()])) if ((ca.get(id) ?? id) !== (cb.get(id) ?? id)) disputed.add(id);
  const agreed = a.filter(g => g.members.every(id => !disputed.has(id))).map(g => {
    const other = b.find(h => key(h) === key(g));
    return { ...g, canonical: longest([g.canonical, other?.canonical]) };
  });
  return { agreed, disputed };
}

/** Per-item comparison: an item is agreed when both answers give the same owner signature (sig(undefined) = no owner) or one of them gives none. */
export function compareItems(a, b, sig) {
  const agreed = [], disputed = new Set();
  for (const id of new Set([...a.keys(), ...b.keys()])) {
    const sa = a.has(id) ? sig(a.get(id)) : '', sb = b.has(id) ? sig(b.get(id)) : '';
    // A missing answer is not a disagreement: when one side gives an owner and the other leaves it out, the given one stands.
    if (sa !== sb && sa !== '' && sb !== '') disputed.add(id);
    else if (sa !== '' || sb !== '') agreed.push(sa !== '' ? a.get(id) : b.get(id));
  }
  return { agreed, disputed };
}

export function normReading(r) {
  const k = String(r ?? '').trim().toLowerCase().replace(/[\s-]+/g, '_');
  return READINGS.includes(k) ? k : null;
}

/**
 * Expand changes [{from, reading}] over the ordered time point ids: one reading per time point, from each change to the next. Directive 72
 * (item 17): a change at a time point not in the list, a reading word that is not a time of day, or a non-object entry is pushed to lost.
 */
export function expandReadings(changes, tpIds, lost = []) {
  const idx = new Map(tpIds.map((id, i) => [id, i]));
  const list = [];
  if (changes !== undefined && changes !== null && !Array.isArray(changes)) lost.push({ change: changes, why: 'changes is not a list' });
  for (const c of Array.isArray(changes) ? changes : []) {
    if (!c || typeof c !== 'object') { lost.push({ change: c, why: 'entry is not an object' }); continue; }
    if (!idx.has(c.from)) { lost.push({ change: c, why: 'time point is not in the story' }); continue; }
    const reading = normReading(c.reading);
    if (!reading) lost.push({ change: c, why: 'reading is not a time of day' });
    list.push({ i: idx.get(c.from), reading });
  }
  list.sort((x, y) => x.i - y.i);
  const out = new Map(), last = new Map();
  for (const c of list) last.set(c.i, c);   // same time point twice: the later entry wins
  const marks = [...last.values()];
  marks.forEach((c, k) => {
    if (!c.reading) return;
    const end = k + 1 < marks.length ? marks[k + 1].i : tpIds.length;
    for (let i = c.i; i < end; i++) out.set(tpIds[i], c.reading);
  });
  return out;
}

/** The node that carries the identity: the member whose normName equals the canonical name, else the longest-named member. */
export function pickCanonical(group, nodes) {
  const cn = normName(group.canonical);
  const hit = group.members.find(id => normName(nodes.get(id)?.name) === cn);
  if (hit) return hit;
  return group.members.reduce((best, id) => (String(nodes.get(id)?.name ?? '').length > String(nodes.get(best)?.name ?? '').length ? id : best), group.members[0]);
}

/** Start/end indices of stretches of `size` time points overlapping by 1 that hold at least one of the given indices. */
export function stretches(total, size = STRETCH, hasIdx = () => true) {
  const out = [];
  for (let s = 0; s < total; s += size - 1) {
    const e = Math.min(total - 1, s + size - 1);
    if (hasIdx(s, e)) out.push([s, e]);
    if (e >= total - 1) break;
  }
  return out;
}

function trimWords(text, limit, focus) {
  const words = String(text ?? '').replace(/\s+/g, ' ').trim().split(' ').filter(Boolean);
  if (words.length <= limit) return words.join(' ');
  const token = nameTokens(focus)[0] ?? normName(focus).split(' ')[0];
  let at = token ? words.findIndex(w => normName(w).includes(token)) : -1;
  const start = at < 0 ? 0 : Math.max(0, Math.min(words.length - limit, at - Math.floor(limit / 3)));
  return (start > 0 ? '... ' : '') + words.slice(start, start + limit).join(' ') + (start + limit < words.length ? ' ...' : '');
}

// ---------------------------------------------------------------- graph
/** story_atom_graph structuredContent -> indexed view. */
export function indexGraph(sc) {
  const tps = [...(sc?.time_points ?? [])].sort((a, b) => a.order - b.order);
  const tpIdx = new Map(tps.map((t, i) => [t.id, i]));
  const nodes = new Map();
  for (const n of sc?.nodes ?? []) {
    const own = uniq(n.time_points ?? []).filter(t => tpIdx.has(t)).sort((x, y) => tpIdx.get(x) - tpIdx.get(y));
    nodes.set(n.id, { ...n, time_points: own, idx: own.map(t => tpIdx.get(t)) });
  }
  const byKind = kind => [...nodes.values()].filter(n => n.kind === kind)
    .sort((a, b) => (a.idx[0] ?? Infinity) - (b.idx[0] ?? Infinity) || String(a.id).localeCompare(String(b.id)));
  return { tps, tpIdx, nodes, byKind, parents: sc?.parents ?? {}, semantic: sc?.semantic ?? [], raw: sc };
}

export const charParents = (g, id) => (g.parents[id] ?? []).filter(p => g.nodes.get(p)?.kind === 'characters');

/** id -> canonical id: a character's characters parent, any other kind's same_as target, else itself. */
export function canonicalMap(g) {
  const same = new Map();
  for (const s of g.semantic) if (s.relation === 'same_as' && !same.has(s.node)) same.set(s.node, s.target);
  const cache = new Map();
  return id => {
    if (cache.has(id)) return cache.get(id);
    let cur = id;
    const seen = new Set();
    while (!seen.has(cur)) {
      seen.add(cur);
      const n = g.nodes.get(cur);
      const next = n?.kind === 'characters' ? charParents(g, cur)[0] : same.get(cur);
      if (!next || !g.nodes.has(next)) break;
      cur = next;
    }
    cache.set(id, cur);
    return cur;
  };
}

/** Per node: {node, name, appears_in, first, last, description?, evidence:[{time_points, text}]}: first, middle, last appearance, neighbours merged. */
export function makeEvidence(g, { max = 3, radius = 1, words = EVIDENCE_WORDS } = {}) {
  const cache = new Map();
  return id => {
    if (cache.has(id)) return cache.get(id);
    const n = g.nodes.get(id);
    const own = n?.idx ?? [];
    let pick = own;
    if (own.length > max) pick = uniq(Array.from({ length: max }, (_, i) => own[Math.round(i * (own.length - 1) / (max - 1 || 1))]));
    const ranges = [];
    for (const i of pick) {
      const a = Math.max(0, i - radius), b = Math.min(g.tps.length - 1, i + radius), last = ranges.at(-1);
      if (last && a <= last[1] + 1) last[1] = Math.max(last[1], b); else ranges.push([a, b]);
    }
    const per = Math.max(20, Math.floor(words / Math.max(1, ranges.length)));
    const out = {
      node: id, name: n?.name, appears_in: own.length, first: n?.time_points?.[0], last: n?.time_points?.at(-1),
      ...(n?.description ? { description: String(n.description) } : {}),
      evidence: ranges.map(([a, b]) => {
        const parts = g.tps.slice(a, b + 1);
        return { time_points: parts.map(t => t.id), text: trimWords(parts.map(t => t.text).join(' '), per, n?.name) };
      }),
    };
    cache.set(id, out);
    return out;
  };
}

async function readGraph(ctx) {
  const reply = await ctx.client.call('story_atom_graph', { project_id: ctx.project });
  const sc = reply?.structuredContent;
  if (!sc || reply?.isError) throw new Error('story_atom_graph returned no graph');
  return indexGraph(sc);
}

// ---------------------------------------------------------------- model + write plumbing
const FORBIDDEN = /retire|delete|remove|rename|split/i;

const countsOf = forms => Object.fromEntries(Object.entries(forms ?? {}).map(([k, v]) => [k, Array.isArray(v) ? v.length : 1]));
const total = counts => Object.values(counts).reduce((n, x) => n + x, 0);

/**
 * Repair (shape only) and advisory pre-validation (schema.mjs prepareWrite) against the current graph, then send EVERYTHING
 * the model wrote: nothing is skipped, filtered or refused here. What does not fit a field goes as text in the node's notes.
 * Records one 'prevalidate' row. read = {sc} holding a story_atom_graph structuredContent just read by the caller (used once,
 * then dropped because the graph changes with every write); without it the graph is read here. Returns the write result
 * plus prevalidate_skipped (always 0) and notes_written.
 */
async function change(ctx, forms, { tally = null, read = null } = {}) {
  for (const key of Object.keys(forms)) if (FORBIDDEN.test(key)) throw new Error('binding never sends ' + key);
  let payload = forms, notesN = 0, deferred = [];
  try {
    const defs = ctx.defs ??= await loadDefs();
    let sc = read?.sc;
    if (read) read.sc = null;
    if (!sc) {
      const r = await ctx.client.call('story_atom_graph', { project_id: ctx.project });
      sc = r?.structuredContent;
      if (!sc || r?.isError) throw new Error('story_atom_graph returned no graph');
    }
    const prep = prepareWrite(defs, sc, forms, { label: 'Binding' });
    payload = prep.forms; notesN = prep.notes_written; deferred = prep.deferred;
    if (tally && prep.identity.length) {
      tally.identity += prep.identity.length;
      tally.reasons[IDENTITY_REASON] = (tally.reasons[IDENTITY_REASON] ?? 0) + prep.identity.length;
    }
    await ctx.record({
      kind: 'prevalidate', stage: tally?.stage ?? 'binding', mode: 'binding', project: ctx.project,
      sent: countsOf(forms), kept: countsOf(payload), skipped: 0, notes_written: notesN, reasons: prep.reasons, repairs: prep.repairs,
      advisory_count: prep.advisory.length, advisory_sample: prep.advisory.slice(0, 8), ...(prep.unattached.length ? { unattached: prep.unattached.slice(0, 20) } : {}),
      at: new Date().toISOString(),
    });
  } catch (error) {
    await ctx.record({ kind: 'binding_error', mode: 'binding', project: ctx.project, label: 'prevalidate', error: String(error.message).slice(0, 600) });
    payload = forms; notesN = 0; deferred = [];
  }
  const result = { written: 0, prevalidate_skipped: 0, notes_written: notesN, rejected: [] };
  if (total(countsOf(payload))) {
    try {
      const reply = await ctx.client.call('story_atom_change', { project_id: ctx.project, forms: payload });
      const sc = reply?.structuredContent ?? {};
      result.written = sc.written ?? 0;
      result.rejected = [...(Array.isArray(sc.rejected) ? sc.rejected : []), ...(Array.isArray(sc.rejected_kinds) ? sc.rejected_kinds : [])];
      if (reply?.isError) result.error = String(reply.content?.[0]?.text ?? 'refused').slice(0, 600);
    } catch (error) {
      result.error = String(error.message).slice(0, 600);
    }
  }
  if (deferred.length) {   // notes for nodes that had no entry in this write: their own change, fresh versions
    const d = await sendDeferredNotes(ctx.client, ctx.project, deferred);
    result.written += d.written; result.rejected.push(...Array.from({ length: d.rejected }, () => ({ deferred_notes: true })));
    if (d.error) result.error = result.error ?? d.error;
  }
  return result;
}

// skipped / prevalidate_skipped / unresolved are kept for the health tool and always read 0 now (nothing is dropped); notes_written counts the non-fitting items sent as text.
// unplaced: lines that had no node of their own and landed as labelled text on the nearest valid node (directive 72); unattached: no node to land on at all
const newTally = stage => ({ stage, written: 0, rejected: 0, sample: [], errors: [], skipped: 0, unresolved: 0, identity: 0, prevalidate_skipped: 0, notes_written: 0, unplaced: 0, reasons: {}, unattached: [] });
function add(t, r) {
  t.written += r.written; t.rejected += r.rejected.length;
  t.prevalidate_skipped += r.prevalidate_skipped ?? 0;
  t.notes_written += r.notes_written ?? 0;
  t.sample.push(...r.rejected.slice(0, 4));
  if (r.error) t.errors.push(r.error);
}
/** change() + add() into the tally. read: optional {sc} (see change). */
const send = async (ctx, tally, forms, read = null) => add(tally, await change(ctx, forms, { tally, read }));

async function recordWrite(ctx, round, name, tally, decision) {
  const row = {
    kind: 'binding_write', stage: `binding_${round}_${name}`, mode: 'binding', round, project: ctx.project,
    written: tally.written, rejected: tally.rejected, rejected_sample: tally.sample.slice(0, 8), errors: tally.errors.slice(0, 4),
    skipped: tally.skipped, identity: tally.identity, prevalidate_skipped: tally.prevalidate_skipped, notes_written: tally.notes_written, unplaced: tally.unplaced, reasons: tally.reasons,
    unresolved: tally.unresolved, unattached: tally.unattached.length, unattached_sample: tally.unattached.slice(0, 12), decision, at: new Date().toISOString(),
  };
  ctx.report?.({ type: 'binding_write', mode: 'binding', round, phase: name, written: tally.written, rejected: tally.rejected, unresolved: tally.unresolved, notes_written: tally.notes_written });
  await ctx.record(row);
}

/**
 * One direct tiered model call, up to 3 attempts while the answer does not parse to an object.
 * variant: '' | 'tiebreak' | 'reconcile'. Tier 1 = schema + instructions + answer form (static per call type), Tier 2 = the round's
 * snapshot roster (ctx.snap), Tier 3 = the call's body. The model row carries the cost fields of the LAST attempt (call_type,
 * response_format, cache_key, tier1_hash, tier2_hash); cached_tokens / uncached_tokens are summed over all attempts.
 */
async function callBinding(ctx, { round, kind, job, variant = '', body, snap: given = null, at = null }) {
  const { config, ask, record, project, signal } = ctx;
  const defs = ctx.defs ??= await loadDefs();
  const snap = given ?? (ctx.snap ??= makeSnap(defs, indexGraph({})));
  const callType = variant ? `binding_${variant}_${kind}` : `binding_${kind}`;
  const tier1 = tier1For(defs, callType), tier2 = snap.tier2, tier3 = JSON.stringify(body), format = snap.format(callType);
  const effort = config.bindingEffort ?? 'high';
  const started = new Date(), t0 = Date.now();
  let attempts = 0, input = 0, output = 0, reasoning = 0, cached = 0, uncached = 0, text = '', decision = null, outcome = 'unparsed';
  let fields = usageFields(null, callType, tier1, tier2);
  for (let i = 0; i < ATTEMPTS && !signal?.aborted; i++) {
    attempts++;
    let res;
    try {
      res = await tieredCall(ask, { callType, tier1, tier2, tier3, format, model: config.repairModel, effort, maxTokens: config.repairMaxTokens, signal, config, stage: `binding_r${round}`, job });
    } catch {
      outcome = 'failed';
      continue;
    }
    const out = res.out;
    fields = res.fields; cached += res.fields.cached_tokens; uncached += res.fields.uncached_tokens;
    input += out?.input ?? 0; output += out?.output ?? 0; reasoning += out?.reasoning ?? 0;
    text = String(out?.text ?? '');
    try {
      const parsed = answerOf(text);
      if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) { decision = parsed; outcome = 'answered'; break; }
      outcome = 'unparsed';
    } catch {
      outcome = 'unparsed';
    }
  }
  if (outcome === 'unparsed') {
    // directive 72 (item 18): the raw answer of a call that did not parse lands as text on the node the call is about (flushUnparsed)
    await record({ kind: 'binding_error', mode: 'binding', project, label: callType, error: `unparsed after ${attempts} attempts` });
    if (text.trim()) (ctx.unparsedText ??= []).push({ at, callType, job, text });
  }
  const { refs, news } = refsNews(decision, snap);
  await record({
    kind: 'model', stage: `binding_${round}_${kind}`, mode: 'binding', round, job,
    provider: config.provider, model: config.repairModel, effort, project,
    input_tokens: input, output_tokens: output, total_tokens: input + output, reasoning_tokens: reasoning,
    ...fields, cached_tokens: cached, uncached_tokens: uncached, ...newVsReused({ refs, news }, snap.ids, snap.names),
    ms: Date.now() - t0, attempts, outcome, raw: text.slice(0, 4000), decision,
    started_at: started.toISOString(), ended_at: new Date().toISOString(),
  });
  return decision;
}

async function guard(ctx, label, fn, fallback) {
  try { return await fn(); } catch (error) {
    await ctx.record({ kind: 'binding_error', mode: 'binding', project: ctx.project, label, error: String(error.message).slice(0, 600) });
    return fallback;
  }
}

/**
 * Directive 72 (item 18): the raw answers of calls that did not parse after three attempts land as labelled text on the node their call was
 * about (writeNotes lands it on the nearest valid node when that node is not in the graph). Written once, after the rounds, one writer.
 */
async function flushUnparsed(ctx) {
  const list = ctx.unparsedText ?? [];
  if (!list.length) return;
  ctx.unparsedText = [];
  const lines = new Map();
  for (const u of list) {
    const key = u.at ?? '';
    if (!lines.has(key)) lines.set(key, []);
    lines.get(key).push(`raw answer of ${u.callType} (${u.job}), not parsed after ${ATTEMPTS} attempts: ${u.text.replace(/\s+/g, ' ').trim()}`);
  }
  const tally = newTally('binding_unparsed');
  const g = await readGraph(ctx);   // a line on a node of the graph is labelled here; one for an absent node is labelled by writeNotes
  for (const [key, texts] of lines) if (g.nodes.has(key)) lines.set(key, texts.map(line => unplacedText(line)));
  await writeNotes(ctx, tally, lines);
  await recordWrite(ctx, 2, 'unparsed', tally, { calls: list.length });
}

// ---------------------------------------------------------------- doubled call + tie-break
/**
 * Directive 72 (items 1, 16): the disputed entries a tie-break did not settle. The first answer's entries stand (value); the second
 * answer's entries are text on their node (unplaced). `open` = the disputed node ids still open.
 */
const groupFallback = (listA, listB, open, home) => {
  const touch = list => list.filter(gr => gr.members.some(id => open.has(id)));
  return {
    value: touch(listA).map(gr => ({ ...gr })),
    unplaced: touch(listB).map(gr => ({
      canonical: gr.canonical, members: [], evidence: [], home: gr.members.find(id => open.has(id)) ?? home,
      unplaced: [`second answer groups these as "${gr.canonical}": ${gr.members.join(', ')}`],
    })),
  };
};
const itemFallback = (mapA, mapB, open) => [...open].flatMap(id => {
  if (!mapA.has(id)) return mapB.has(id) ? [{ node: id, unplaced: [`second answer: ${JSON.stringify(mapB.get(id))}`] }] : [];
  return mapB.has(id) ? [mapA.get(id), { node: id, unplaced: [`second answer: ${JSON.stringify(mapB.get(id))}`] }] : [mapA.get(id)];
});

/**
 * Run one binding call twice with identical input, compare, tie-break only what differs.
 * o: {round, kind, job, body, valid:Set, nameOf, evidenceOf, groupKeys:[], itemSpecs:{key: sig}, extra, home}
 * Returns {merged: {<groupKey>: [...], <itemKey>: [...]}, disputed, tiebreak, doubled}.
 */
async function resolveDoubled(ctx, o) {
  const groupKeys = o.groupKeys ?? [], itemSpecs = o.itemSpecs ?? {}, itemKeys = Object.keys(itemSpecs);
  const home = o.home ?? [...o.valid][0] ?? null;   // directive 72: the node the call is about; text that has no node of its own lands there
  const norm = d => {
    if (!d) return null;
    return {
      groups: Object.fromEntries(groupKeys.map(k => [k, normGroups(d[k], o.valid, o.nameOf, home)])),
      items: Object.fromEntries(itemKeys.map(k => [k, normItems(d[k], o.valid)])),
      texts: Object.fromEntries(itemKeys.map(k => [k, itemTextOf(d[k], o.valid, home)])),
      raw: Object.fromEntries(itemKeys.map(k => [k, rawItemsOf(d[k])])),
    };
  };
  const emit = n => ({
    ...Object.fromEntries(groupKeys.map(k => [k, n.groups[k]])),
    ...Object.fromEntries(itemKeys.map(k => [k, [...n.items[k].values(), ...n.texts[k]]])),
  });
  // every answer's entries for the item keys, unmerged (directive 59: the parent candidates of every answer count as votes)
  const allRaw = (...ns) => Object.fromEntries(itemKeys.map(k => [k, ns.flatMap(n => (n ? n.raw[k] : []))]));
  const [A, B] = (await Promise.all(['a', 'b'].map(s => callBinding(ctx, { round: o.round, kind: o.kind, job: `${o.job}_${s}`, body: o.body, at: home })))).map(norm);
  if (!A && !B) return { merged: emit(norm({})), raw: allRaw(), disputed: 0, tiebreak: false, doubled: false, failed: true };
  if (!A || !B) return { merged: emit(A ?? B), raw: allRaw(A ?? B), disputed: 0, tiebreak: false, doubled: false };

  const disputed = new Set(), open = {}, merged = {};
  for (const k of groupKeys) {
    const c = compareGroups(realGroups(A.groups[k]), realGroups(B.groups[k]));
    c.disputed.forEach(id => disputed.add(id));
    merged[k] = [...c.agreed, ...unplacedGroups(A.groups[k]), ...unplacedGroups(B.groups[k])];
    open[k] = c.disputed;
  }
  for (const k of itemKeys) {
    const c = compareItems(A.items[k], B.items[k], itemSpecs[k]);
    c.disputed.forEach(id => disputed.add(id));
    merged[k] = [...c.agreed, ...A.texts[k], ...B.texts[k]];
    open[k] = c.disputed;
  }
  if (!disputed.size) return { merged, raw: allRaw(A, B), disputed: 0, tiebreak: false, doubled: true };

  const touching = (n) => ({
    ...Object.fromEntries(groupKeys.map(k => [k, n.groups[k].filter(g => g.members.some(id => disputed.has(id))).map(({ canonical, members, evidence }) => ({ canonical, members, evidence }))])),
    ...Object.fromEntries(itemKeys.map(k => [k, [...n.items[k].values()].filter(e => disputed.has(e.node))])),
  });
  const ids = [...disputed];
  const decision = await callBinding(ctx, {
    round: o.round, kind: o.kind, job: `${o.job}_tiebreak`, variant: 'tiebreak', at: home,
    body: { disputed: ids.map(id => o.evidenceOf(id)), answer_a: touching(A), answer_b: touching(B), ...(o.extra ?? {}) },
  });
  const T = norm(decision);
  // directive 69 (b): the tie-break answer is written as given (its overlap with agreed nodes is not dropped; the writers keep both)
  for (const k of groupKeys) {
    const answered = new Set(T ? T.groups[k].flatMap(gr => gr.members) : []);
    const fb = groupFallback(A.groups[k], B.groups[k], new Set([...open[k]].filter(id => !answered.has(id))), home);   // directive 72 (item 1)
    merged[k] = [...merged[k], ...fb.value, ...fb.unplaced, ...(T ? T.groups[k] : [])];
  }
  for (const k of itemKeys) {
    const answered = new Set(T ? T.items[k].keys() : []);
    merged[k] = [...merged[k], ...itemFallback(A.items[k], B.items[k], [...open[k]].filter(id => !answered.has(id)))];
    if (T) merged[k] = [...merged[k], ...T.items[k].values(), ...T.texts[k]];
  }
  return { merged, raw: allRaw(A, B, T), disputed: disputed.size, tiebreak: true, doubled: true };
}

// ---------------------------------------------------------------- round 1: identity groups per kind
/** Chunk a row in story order (<= CHUNK), doubled calls per chunk, then one reconcile when chunked. Returns {groups, ...extra merged lists}. */
async function runChunkedRow(ctx, g, ev, { round, kind, nodes, rowSpec, itemKeys = [] }) {
  if (!nodes.length) return { groups: [], stats: { chunks: 0, disputed: 0 } };
  const nameOf = id => g.nodes.get(id)?.name ?? id;
  const validAll = new Set(nodes.map(n => n.id));   // directive 69 b: an id of the row in another chunk is written, not dropped
  const chunks = chunkOf(nodes, CHUNK);
  const results = await Promise.all(chunks.map((chunk, i) => {
    const spec = rowSpec(chunk, i);
    return resolveDoubled(ctx, {
      round, kind, job: chunks.length > 1 ? `${kind}_chunk${i + 1}` : kind,
      body: spec.body, valid: validAll, nameOf, evidenceOf: ev,
      groupKeys: ['groups'], itemSpecs: spec.itemSpecs ?? {}, extra: spec.extra, home: chunk[0]?.id ?? null,
    });
  }));
  const items = {};
  for (const k of itemKeys) items[k] = results.flatMap(r => r.merged[k] ?? []);
  const raw = Object.fromEntries(Object.keys(results[0]?.raw ?? {}).map(k => [k, results.flatMap(r => r.raw?.[k] ?? [])]));
  const chunkGroups = results.map(r => r.merged.groups ?? []);
  const stats = { chunks: chunks.length, disputed: results.reduce((n, r) => n + r.disputed, 0), tiebreaks: results.filter(r => r.tiebreak).length };
  const home = nodes[0].id;   // directive 72: the row's node, where text with no node of its own lands
  if (chunks.length === 1) return { groups: claimGroups(chunkGroups[0], validAll, nameOf, home), items, raw, stats };

  // ONE reconcile over the chunk results (not doubled)
  const rItems = [], grouped = new Set(), byId = new Map();
  chunkGroups.forEach((groups, i) => groups.forEach((gr, j) => {
    if (!gr.members.length) return;   // text only (directive 72): kept as text below, not sent to the reconcile
    const id = `group_${i + 1}_${j + 1}`;
    rItems.push({ id, canonical: gr.canonical, members: gr.members, evidence: ev(gr.members[0]).evidence });
    byId.set(id, { canonical: gr.canonical, members: gr.members });
    gr.members.forEach(m => grouped.add(m));
  }));
  for (const n of nodes) if (!grouped.has(n.id)) { rItems.push({ id: n.id, name: n.name, evidence: ev(n.id).evidence }); byId.set(n.id, { canonical: n.name, members: [n.id] }); }
  const candidates = candidatesOf(rItems.map(it => ({ id: it.id, name: it.canonical ?? it.name, time_points: uniq((it.members ?? [it.id]).flatMap(m => g.nodes.get(m)?.time_points ?? [])) })));
  const decision = await callBinding(ctx, { round, kind, job: `${kind}_reconcile`, variant: 'reconcile', body: { items: rItems, candidates }, at: home });
  const joins = normGroups(decision?.groups, new Set(byId.keys()), id => byId.get(id)?.canonical ?? id, home);
  const joinedItems = new Set(joins.flatMap(j => [...j.members, ...(j.overlap ?? []).map(o => o.node)]));
  const groups = [];
  chunkGroups.forEach((list, i) => list.forEach((gr, j) => { if (!joinedItems.has(`group_${i + 1}_${j + 1}`)) groups.push(gr); }));
  const expand = ids => uniq(ids.flatMap(id => byId.get(id)?.members ?? [id]));
  for (const j of joins) {
    groups.push({
      canonical: longest(j.members.map(id => byId.get(id).canonical)),
      members: expand(j.members),
      evidence: j.evidence, ...(j.why ? { why: j.why } : {}),
      ...(j.unknown ? { unknown: j.unknown } : {}),
      ...(j.overlap?.length ? { overlap: j.overlap.flatMap(o => expand([o.node]).map(node => ({ node, with: o.with }))) } : {}),
      ...(j.unplaced ? { unplaced: j.unplaced } : {}), home: j.home,
    });
  }
  stats.reconciled = joins.length;
  const final = claimGroups(groups, validAll, nameOf, home);   // one membership per node across chunks and reconciled joins
  stats.overlaps = final.reduce((n, gr) => n + (gr.overlap?.length ?? 0), 0);
  stats.unknown = final.reduce((n, gr) => n + (gr.unknown?.length ?? 0), 0);
  return { groups: final, items, raw, stats };
}

// directive 59: a location's parent is compared like an owner (the normalised parent text); disputed ones go to the one tie-break
const parentSig = e => normName(typeof e?.parent === 'string' ? e.parent : '');
// directive 64: every location gets its evidence before its parent is chosen (name evidence, context, wide window), in the same call
// directive 69 (c): no name merged or dropped in code. Every location name of the story is sent as existing_names; the model decides
// same-or-different (binding_locations.md). Parents: directive 69 (b), the answers are written as given (planParents).
const kindRow = (ctx, g, ev, kind) => runChunkedRow(ctx, g, ev, {
  round: 1, kind, nodes: g.byKind(kind),
  rowSpec: chunk => {
    const locEv = kind === 'locations' ? locationEvidence(g, ev, canonicalMap(g)) : null;
    const names = kind === 'locations' ? { existing_names: g.byKind('locations').map(n => ({ id: n.id, name: n.name })) } : {};
    return { body: { nodes: chunk.map(n => (locEv ? locEv(n.id) : ev(n.id))), candidates: candidatesOf(chunk), ...names }, ...(kind === 'locations' ? { itemSpecs: { parents: parentSig } } : {}) };
  },
  itemKeys: kind === 'locations' ? ['parents'] : [],
});

/** time_of_day: one call (doubled), changes expanded to one reading per time point, tie-break on disputed time points and nodes. */
async function todRow(ctx, g, ev) {
  const nodes = g.byKind('time_of_day');
  const home = nodes[0]?.id ?? null;   // directive 72: the row's node, where text with no node of its own lands
  // text for the record (directive 72): lines land on the node that cites the time point, else on home
  const lines = new Map();
  const noteOn = (id, line) => { if (!lines.has(id)) lines.set(id, []); lines.get(id).push(unplacedText(line)); };
  if (!g.tps.length) return { readings: new Map(), groups: [], stats: {}, lines, home };
  const citing = new Map(), citingId = new Map();
  for (const n of nodes) for (const t of n.time_points) if (!citing.has(t)) { citing.set(t, n.name); citingId.set(t, n.id); }
  const landAt = tp => citingId.get(tp) ?? home;
  const current = t => t.time_of_day ?? t.fields?.time_of_day ?? citing.get(t.id);
  const tpView = t => ({ id: t.id, text: t.text, ...(current(t) ? { time_of_day: current(t) } : {}) });
  const body = { time_points: g.tps.map(tpView), nodes: nodes.map(n => { const e = ev(n.id); return { node: n.id, name: n.name, appears_in: e.appears_in, first: e.first, last: e.last }; }) };
  const valid = new Set(nodes.map(n => n.id)), nameOf = id => g.nodes.get(id)?.name ?? id, tpIds = g.tps.map(t => t.id);
  const readingsOf = d => {
    const lost = [];
    const readings = expandReadings(d.changes, tpIds, lost);
    for (const l of lost) noteOn(home, `time of day change ${JSON.stringify(l.change)}: ${l.why}`);   // directive 72 (items 16, 17)
    return { readings, groups: normGroups(d.groups, valid, nameOf, home) };
  };
  const [dA, dB] = await Promise.all(['a', 'b'].map(s => callBinding(ctx, { round: 1, kind: 'time_of_day', job: `time_of_day_${s}`, body, at: home })));
  const A = dA ? readingsOf(dA) : null, B = dB ? readingsOf(dB) : null;
  if (!A && !B) return { readings: new Map(), groups: [], stats: { failed: true }, lines, home };
  if (!A || !B) { const S = A ?? B; return { readings: S.readings, groups: S.groups, stats: { doubled: false }, lines, home }; }

  const readings = new Map(), disputedTps = [];
  for (const id of tpIds) {
    const a = A.readings.get(id), b = B.readings.get(id);
    if (a === b) { if (a) readings.set(id, a); } else disputedTps.push(id);
  }
  const cg = compareGroups(realGroups(A.groups), realGroups(B.groups));
  let groups = [...cg.agreed, ...unplacedGroups(A.groups), ...unplacedGroups(B.groups)];
  const stats = { disputed_time_points: disputedTps.length, disputed_nodes: cg.disputed.size, tiebreak: false };
  if (disputedTps.length || cg.disputed.size) {
    stats.tiebreak = true;
    const answer = S => ({
      readings: disputedTps.filter(id => S.readings.has(id)).map(id => ({ time_point: id, reading: S.readings.get(id) })),
      groups: realGroups(S.groups).filter(gr => gr.members.some(id => cg.disputed.has(id))).map(({ canonical, members, evidence }) => ({ canonical, members, evidence })),
    });
    const decision = await callBinding(ctx, {
      round: 1, kind: 'time_of_day', job: 'time_of_day_tiebreak', variant: 'tiebreak', at: home,
      body: {
        disputed_time_points: disputedTps.map(id => tpView(g.tps[g.tpIdx.get(id)])),
        disputed_nodes: [...cg.disputed].map(id => ev(id)),
        answer_a: answer(A), answer_b: answer(B),
      },
    });
    const dset = new Set(disputedTps), settled = new Set();
    let answeredNodes = new Set();
    if (decision) {
      for (const r of Array.isArray(decision.readings) ? decision.readings : []) {
        const reading = normReading(r?.reading), tp = r?.time_point;
        // directive 72 (item 16): a reading for a disputed time point is written; any other is text on the node that cites its time point
        if (!tpIds.includes(tp)) noteOn(home, `tie-break reading ${JSON.stringify(r)}: time point is not in the story`);
        else if (!reading) noteOn(landAt(tp), `tie-break reads ${tp} as "${String(r?.reading ?? '')}": not a time of day reading`);
        else if (!dset.has(tp)) noteOn(landAt(tp), `tie-break reads ${tp} as ${reading}: not a disputed time point (the agreed reading stands)`);
        else { readings.set(tp, reading); settled.add(tp); }
      }
      const TG = normGroups(decision.groups, valid, nameOf, home);
      answeredNodes = new Set(TG.flatMap(gr => gr.members));
      groups = [...groups, ...TG];   // written as given, overlap with agreed nodes included
    }
    // directive 72 (item 1): what the tie-break left open: the first answer stands, the second answer is text on its node
    const fb = groupFallback(A.groups, B.groups, new Set([...cg.disputed].filter(id => !answeredNodes.has(id))), home);
    groups = [...groups, ...fb.value, ...fb.unplaced];
    for (const id of disputedTps) {
      if (settled.has(id)) continue;
      const a = A.readings.get(id), b = B.readings.get(id), value = a ?? b;
      if (value) readings.set(id, value);
      if (a && b && a !== b) noteOn(landAt(id), `second answer reads ${id} as ${b} (the first answer's ${a} stands)`);
    }
  }
  return { readings, groups, stats, lines, home };
}

// ---------------------------------------------------------------- writes
const factsFor = (map, node, fact) => { if (!map.has(node)) map.set(node, []); map.get(node).push(fact); };

/** Semantic facts for same_as groups: every member but the canonical points at the canonical. */
export function sameAsFacts(g, groups, map = new Map(), unattached = []) {
  for (const gr of groups) {
    const members = gr.members.filter(id => g.nodes.has(id));
    const missing = [...gr.members.filter(id => !g.nodes.has(id)), ...(gr.unknown ?? [])];   // not nodes of the graph: text on the group's node
    const target = members.length ? pickCanonical({ ...gr, members }, g.nodes) : null;
    // directive 72: text with no node of its own (absent node, or no member in the graph) lands on the group's home, the nearest valid node
    const home = target ?? (gr.home && g.nodes.has(gr.home) ? gr.home : null);
    const landed = (line, was = '') => {
      if (home) factsFor(map, home, { relation: UNPLACED, text_only: was ? `${line} (for ${was}, not in the graph)` : line });
      else unattached.push({ node: String(was), line, why: 'no node to land on' });
    };
    for (const o of gr.overlap ?? []) {
      if (g.nodes.has(o.node)) factsFor(map, o.node, { relation: 'same_as', text_only: `also in the group ${o.with}` });
      else landed(`also in the group ${o.with}`, String(o.node));
    }
    for (const line of gr.unplaced ?? []) landed(line);
    if (!target) { for (const id of missing) landed(`same_as group ${gr.canonical}`, String(id)); continue; }
    for (const id of missing) factsFor(map, target, { relation: 'same_as', text_only: String(id) });
    if (members.length < 2) continue;
    for (const id of members) {
      if (id === target) continue;
      // the reverse link already exists (a link now would close a loop): the grouping is sent as text in notes instead
      if (g.semantic.some(s => s.node === target && s.relation === 'same_as' && s.target === id)) { factsFor(map, id, { relation: 'same_as', text_only: target }); continue; }
      factsFor(map, id, { relation: 'same_as', target });
    }
  }
  return map;
}

const NL = '\n';
const notesOf = n => String(n?.fields?.notes ?? n?.notes ?? '');
/** True when the node's notes already hold this exact line. */
export const hasNote = (n, line) => notesOf(n).split(NL).some(l => l.trim() === String(line).trim());

/**
 * Sends notes lines (Map node id -> [line]) as level updates with fresh versions, in chunks. A line for a node that is not in the graph
 * (directive 72) lands as labelled text on home, the nearest valid node (else the first node of this batch that is in the graph); with
 * no node at all it is counted as unattached. Lines are counted in tally.notes_written; the landed ones also in tally.unplaced.
 */
async function writeNotes(ctx, tally, lines, home = null) {
  if (!lines.size) return;
  const g = await readGraph(ctx);
  const fallback = g.nodes.has(home) ? home : [...lines.keys()].find(id => g.nodes.has(id)) ?? null;
  const at = new Map();
  const put = (id, line) => { if (!at.has(id)) at.set(id, []); at.get(id).push(line); };
  for (const [id, list] of lines) {
    for (const line of list) {
      if (g.nodes.has(id)) put(id, line);
      else if (fallback) { put(fallback, unplacedText(line, id)); tally.unplaced++; }
      else tally.unattached.push({ node: String(id), line, why: 'no node to land on' });
    }
  }
  // a line the node already carries (e.g. the same owner text from an earlier loop) is not written twice
  const deferred = [...at].flatMap(([node, list]) => uniq(list).filter(line => !hasNote(g.nodes.get(node), line)).map(line => ({ node, line })));
  if (!deferred.length) return;
  tally.notes_written += deferred.length;
  const forms = deferredForms(g.raw, deferred);
  const read = { sc: g.raw };
  for (const [kind, list] of Object.entries(forms)) for (const part of chunkOf(list, WRITE_CHUNK)) await send(ctx, tally, { [kind]: part }, read);
}

/**
 * Read the graph fresh, turn facts (Map node -> [{relation, target, position?} | {relation, text_only}]) into semantic_relation
 * entries, chunks of 150 never splitting a node. A fact whose target does not resolve (or points at its own node, or is text_only)
 * is written as `<relation>: <target text>` in the source node's notes; a link that is already in the graph is not written twice.
 */
async function writeFacts(ctx, tally, build) {
  const g = await readGraph(ctx);
  const facts = build(g);
  const have = new Set(g.semantic.map(s => `${s.node}|${s.relation}|${s.target}`));
  const label = t => g.nodes.get(t)?.name ?? t;
  const perNode = [], noteLines = new Map();
  const noteOn = (id, line) => { if (!noteLines.has(id)) noteLines.set(id, []); noteLines.get(id).push(line); };
  const fallback = [...facts.keys()].find(id => g.nodes.has(id)) ?? null;   // directive 72: an absent node's facts land on the nearest valid node of this write
  for (const [id, list] of facts) {
    const n = g.nodes.get(id);
    if (!n) {
      for (const f of list) {
        const line = `${f.relation}: ${f.target ?? f.text_only ?? ''}`;
        if (fallback) { noteOn(fallback, unplacedText(line, id)); tally.unplaced++; }
        else tally.unattached.push({ node: id, line, why: 'no node to land on' });
      }
      continue;
    }
    const entries = [];
    for (const f of list) {
      if (f.text_only !== undefined) { noteOn(id, `${f.relation}: ${label(f.text_only)}`); continue; }
      const key = `${id}|${f.relation}|${f.target}`;
      if (!g.nodes.has(f.target) || id === f.target) { noteOn(id, `${f.relation}: ${label(f.target)}`); continue; }
      if (have.has(key)) continue;   // already in the graph: nothing to write twice
      have.add(key);
      entries.push({ node: id, expected_version: n.version, operation: 'add', relation: f.relation, target: f.target, time_points: f.time_points ?? n.time_points, ...(f.position ? { position: f.position } : {}) });
    }
    if (entries.length) perNode.push(entries);
  }
  let batch = [];
  const read = { sc: g.raw };   // the first batch reuses the read above; later batches read fresh
  const flush = async () => { if (batch.length) { await send(ctx, tally, { semantic_relation: batch }, read); batch = []; } };
  for (const entries of perNode) {
    if (batch.length && batch.length + entries.length > WRITE_CHUNK) await flush();
    batch.push(...entries);
  }
  await flush();
  await writeNotes(ctx, tally, noteLines);   // after the links: a level update moves the node's version
}

/**
 * Characters: one identity parent per group (a member that already is the parent, else a new node), every other member born_from it.
 * Differently named personas: the grouping the model gave is written as given (directive 69, no identity gate); it is counted in
 * tally.identity for the audit, never skipped.
 */
async function writeCharacterGroups(ctx, tally, groups) {
  if (!groups.length) return;
  let g = await readGraph(ctx);
  // directive 69 (b): the grouping is written as the model answered it (the same-persona rule is in binding_characters.md, no code split)
  const plan = [], fresh = [], noteLines = new Map();
  const noteOn = (id, line) => { if (!noteLines.has(id)) noteLines.set(id, []); noteLines.get(id).push(line); };
  for (const gr of groups) {
    const members = gr.members.filter(id => g.nodes.get(id)?.kind === 'characters');
    // directive 72: text with no node of its own lands on the group's home (its first member, else the nearest valid node)
    const home = members[0] ?? (gr.home && g.nodes.has(gr.home) ? gr.home : null);
    const landed = (line, was = '') => { if (home) { noteOn(home, unplacedText(line, was)); tally.unplaced++; } else tally.unattached.push({ node: String(was), line, why: 'no node to land on' }); };
    for (const o of gr.overlap ?? []) {
      if (g.nodes.has(o.node)) noteOn(o.node, `also grouped with ${o.with} (its first group holds it; text, not written twice)`);
      else landed(`also grouped with ${o.with} (its first group holds it; text, not written twice)`, String(o.node));
    }
    for (const u of gr.unknown ?? []) landed(`grouped with ${u} (not a node of the graph)`);
    for (const line of gr.unplaced ?? []) landed(line);
    let entry = null;
    if (members.length >= 2) {
      const cn = normName(gr.canonical);
      let parent = members.find(id => normName(g.nodes.get(id).name) === cn && !charParents(g, id).length);
      if (!parent) parent = uniq(members.flatMap(id => charParents(g, id))).find(p => normName(g.nodes.get(p).name) === cn);
      entry = { canonical: gr.canonical, members, parent };
      if (!parent) {
        fresh.push({ name: gr.canonical, description: 'Identity of: ' + members.map(id => g.nodes.get(id).name).join(', '), time_points: uniq(members.flatMap(id => g.nodes.get(id).time_points)) });
        entry.needsNew = true;
      }
      plan.push(entry);
    }
  }
  if (fresh.length) {
    const before = new Set(g.nodes.keys());
    await send(ctx, tally, { characters: fresh }, { sc: g.raw });
    g = await readGraph(ctx);
    for (const p of plan) {
      if (!p.needsNew) continue;
      const nn = [...g.nodes.values()].find(n => n.kind === 'characters' && !before.has(n.id) && n.name === p.canonical);
      if (nn) { p.parent = nn.id; before.add(nn.id); }
      else for (const id of p.members) noteOn(id, `born_from: ${p.canonical}`);   // the identity parent was not found after the write: the grouping stays as text
    }
  }
  const updates = [];
  for (const p of plan) {
    if (!p.parent) continue;
    for (const id of p.members) {
      if (id === p.parent) continue;
      const n = g.nodes.get(id), parents = g.parents[id] ?? [];
      if (parents.includes(p.parent)) continue;   // already linked: nothing to write twice
      updates.push({ node: id, expected_version: n.version, born_from: [...parents.filter(x => g.nodes.get(x)?.kind !== 'characters'), p.parent] });
    }
  }
  // notes ride on the node's own update when there is one (one entry per node, one version), else on a notes-only update
  const byNode = new Map(updates.map(u => [u.node, u]));
  for (const [id, list] of noteLines) {
    const n = g.nodes.get(id);
    if (!n) continue;
    const text = uniq(list).join('\n');
    tally.notes_written += uniq(list).length;
    if (byNode.has(id)) byNode.get(id).notes = text;
    else { const u = { node: id, expected_version: n.version, notes: text }; byNode.set(id, u); updates.push(u); }
  }
  const read = { sc: g.raw };
  for (const part of chunkOf(updates, WRITE_CHUNK)) await send(ctx, tally, { characters: part }, read);
}

// ---------------------------------------------------------------- places: the pyramid (directive 59)
const PLACE_NOTE = 'parent (Binding Round 1)';
const quoteOf = s => String(s ?? '').replace(/\s+/g, ' ').trim().slice(0, 300);

// ---------------------------------------------------------------- directive 64: the parent evidence of every place (v4)
// Evidence in the Round 1 location calls, all built in code: (a) name evidence (a slash or possessive name names its parts: 'THE LAST LIGHT /
// SIDE STAIRS' names THE LAST LIGHT, "JULIE'S BATHROOM" names JULIE), matched to existing location nodes; (b) the context of a place's
// moments (the locations and characters present at its time point and at +/-1..2 around it, and the notes on those nodes); (c) a wider
// source window (WIDE = 300 words, ~400 tokens) where the nearby text names no other location. The model still decides; the code only shows evidence.
export const NARROW = { before: 4, after: 1, words: 150 };   // ~200 tokens around a moment
export const WIDE = { before: 5, after: 2, words: 300 };     // ~400 tokens: only where the nearby text names no container
const POSSESSIVE = /^(.+?)['’]s\b/i;
const CONTEXT_SPAN = 2, CONTEXT_PICKS = 3, CONTEXT_LINES = 12, CONTEXT_NOTES = 4, NOTE_CHARS = 120, CHAIN_SPAN = 2;

/** The source window around time point index i: `cfg` words, the oldest moments dropped first past the word cap (the moment itself kept). */
export function windowAt(g, i, cfg = NARROW) {
  if (i === undefined || i < 0 || i >= g.tps.length) return [];
  const tp = g.tps[i].id;
  let parts = g.tps.slice(Math.max(0, i - cfg.before), Math.min(g.tps.length, i + cfg.after + 1));
  const count = list => list.reduce((n, t) => n + String(t.text ?? '').split(/\s+/).filter(Boolean).length, 0);
  while (parts.length > 1 && parts[0].id !== tp && count(parts) > cfg.words) parts = parts.slice(1);
  return parts;
}

/** True when the text names one of the names: the whole name, or at least half of its significant words (at least one). */
export function namesAny(text, names) {
  const w = ` ${normName(text)} `;
  return names.some(name => {
    const toks = nameTokens(name);
    if (!toks.length) return false;
    return w.includes(` ${normName(name)} `) || toks.filter(t => w.includes(` ${t} `)).length >= Math.max(1, Math.ceil(toks.length / 2));
  });
}

/** Parts of a slash name ('THE LAST LIGHT / SIDE STAIRS' -> two parts); a name without a slash is one part. */
export const nameParts = name => String(name ?? '').split('/').map(s => s.trim()).filter(Boolean);
export const hasNameEvidenceForm = name => String(name ?? '').includes('/') || POSSESSIVE.test(String(name ?? ''));

/**
 * Existing location candidates ({id, name}) one part of a name points at: a possessive part ("JULIE'S BATHROOM") at the owner's places
 * ("Julie's House"); any other part at a place that starts with it ("THE LAST LIGHT" -> THE LAST LIGHT BAR), or that holds all of its
 * words when it has two or more. Returns [{id, name, via}], via = 'possessive' | 'prefix' | 'words'.
 */
export function nameMatches(part, cands) {
  const text = String(part ?? '').trim();
  const pm = POSSESSIVE.exec(text);
  const owner = pm ? normName(pm[1]) : null;
  const key = normName(text).replace(/^the /, '');
  const toks = key.split(' ').filter(t => t.length >= 3 && !STOP.has(t));
  const out = [];
  for (const c of cands) {
    const nn = normName(c.name).replace(/^the /, '');
    let via = null;
    if (owner) { if (nn === owner || nn.startsWith(owner + ' s ')) via = 'possessive'; }
    else if (key && (nn === key || nn.startsWith(key + ' '))) via = 'prefix';
    else if (toks.length >= 2 && toks.every(t => nn.split(' ').includes(t))) via = 'words';
    if (via) out.push({ id: c.id, name: c.name, via });
  }
  return out;
}

// a whole place can hold the owner's rooms ("Julie's House" holds JULIE'S BATHROOM); a room name ("JULIE'S GARDEN BEDROOM") cannot
const BUILDING = new Set(['house', 'home', 'apartment', 'flat', 'residence', 'condo', 'loft', 'shop', 'office', 'hotel', 'motel', 'cabin', 'place']);
const containerEligible = name => {
  const s = String(name ?? '');
  if (s.includes('/')) return false;
  return !POSSESSIVE.test(s) || BUILDING.has(normName(s.replace(TIME_SUFFIX, '')).split(' ').at(-1));
};

/**
 * Name evidence of one place (canonical node id): [{part, id, name, via}]. A slash name 'A / B' is child B with parent candidate A: only
 * part A gives candidates, never B. A possessive part gives the owner's places. Places whose own name is a slash or possessive form are
 * never containers ('JULIE'S GARDEN BEDROOM' is not the parent of 'JULIE'S BATHROOM'). [] when the name has no such form.
 */
export function nameEvidenceOf(g, id, canon = x => x) {
  const n = g.nodes.get(id);
  if (!n || !hasNameEvidenceForm(n.name)) return [];
  const self = canon(id);
  const cands = uniq(g.byKind('locations').map(x => canon(x.id)))
    .filter(c => c !== self && g.nodes.has(c) && containerEligible(g.nodes.get(c).name))
    .map(c => ({ id: c, name: g.nodes.get(c).name }));
  const parts = nameParts(n.name);
  const usable = parts.length > 1 ? parts.slice(0, 1) : parts;
  return usable.flatMap(part => nameMatches(part, cands).map(m => ({ part, ...m })));
}

/**
 * The node chain that backs a possessive parent ("JULIE'S BATHROOM" in "Julie's House"): the owner's place is present within
 * +/-CHAIN_SPAN time points of one of the place's moments, or the owner is present there with no other place. Returns the chain text, or null.
 */
export function chainFor(g, id, parent) {
  const n = g.nodes.get(id), O = g.nodes.get(parent);
  const pm = n ? POSSESSIVE.exec(String(n.name ?? '')) : null;
  if (!pm || !O || id === parent) return null;
  const owner = normName(pm[1]), on = normName(O.name).replace(/^the /, '');
  if (!(on === owner || on.startsWith(owner + ' s '))) return null;   // only the owner's own places back a possessive name
  const locs = g.byKind('locations'), chars = g.byKind('characters');
  for (const i of n.idx) for (let d = -CHAIN_SPAN; d <= CHAIN_SPAN; d++) {
    const j = i + d;
    if (j >= 0 && j < g.tps.length && O.idx.includes(j)) return `"${n.name}" named at ${g.tps[i].id}; ${O.name} (${parent}) present at ${g.tps[j].id}`;
  }
  for (const i of n.idx) for (let d = -CHAIN_SPAN; d <= CHAIN_SPAN; d++) {
    const j = i + d;
    if (j < 0 || j >= g.tps.length) continue;
    const own = chars.find(c => normName(c.name) === owner && c.idx.includes(j));
    if (own && !locs.some(l => l.id !== id && l.idx.includes(j))) return `"${n.name}" named at ${g.tps[i].id}; ${own.name} (${own.id}) present at ${g.tps[j].id} with no other place there`;
  }
  return null;
}

/**
 * The context of some moments (indices into the time points): for each moment, the named locations and characters present at it and at
 * +/-1..2 around it (empty offsets dropped), and the notes on those nodes (CONTEXT_NOTES at most, trimmed). The node itself is left out.
 */
export function contextAt(g, indices, self = null) {
  const locs = g.byKind('locations'), chars = g.byKind('characters');
  const ref = n => `${n.id} ${n.name}`;
  const lines = [], noted = new Map();
  for (const p of indices) {
    if (p === undefined) continue;
    for (let d = -CONTEXT_SPAN; d <= CONTEXT_SPAN; d++) {
      const i = p + d;
      if (i < 0 || i >= g.tps.length) continue;
      const here = locs.filter(n => n.id !== self && n.idx.includes(i)), who = chars.filter(n => n.idx.includes(i));
      if (!here.length && !who.length) continue;
      lines.push({ abs: Math.abs(d), i, text: `${g.tps[i].id}: ${[...here, ...who].map(ref).join('; ')}` });
      for (const n of [...here, ...who]) if (!noted.has(n.id)) noted.set(n.id, n);
    }
  }
  const present = uniq(lines.sort((a, b) => a.abs - b.abs || a.i - b.i).slice(0, CONTEXT_LINES).sort((a, b) => a.i - b.i).map(l => l.text));
  const notes = [];
  for (const n of noted.values()) {
    const text = notesOf(n).replace(/\s+/g, ' ').trim();
    if (text && notes.length < CONTEXT_NOTES) notes.push(`${ref(n)}: ${text.slice(0, NOTE_CHARS)}`);
  }
  return { present, notes };
}

/** The moment indices a place is looked at by (its own, at most CONTEXT_PICKS evenly spread). */
export function pickIdx(n, max = CONTEXT_PICKS) {
  const own = n?.idx ?? [];
  if (own.length <= max) return own;
  return uniq(Array.from({ length: max }, (_, i) => own[Math.round(i * (own.length - 1) / (max - 1 || 1))]));
}

/** The parent chain of a place now in the graph: [{name, id}] from its parent up (at most 8, a loop is cut and shown). Evidence only. */
export function parentChainOf(g, id, canon = x => x) {
  const out = [], seen = new Set([canon(id)]);
  let cur = canon(id);
  for (let k = 0; k < 8; k++) {
    const p = g.nodes.get(cur)?.fields?.parent;
    if (typeof p !== 'string' || !g.nodes.has(p)) break;
    const pc = canon(p);
    out.push({ id: pc, name: g.nodes.get(pc)?.name ?? pc });
    if (seen.has(pc)) break;
    seen.add(pc); cur = pc;
  }
  return out;
}

/** Location evidence for one location in Round 1: the plain evidence, the name evidence, the context and, where the nearby text names no other place, the wide window. */
export function locationEvidence(g, ev, canon = x => x) {
  const named = g.byKind('locations').filter(n => !mentionClassOf(n.name));
  const kids = new Map();   // canonical place -> places whose parent it is (evidence: a parent that is one of these would make a loop)
  for (const n of g.byKind('locations')) {
    const p = g.nodes.get(n.id)?.fields?.parent;
    if (typeof p === 'string' && g.nodes.has(p)) { const pc = canon(p); if (!kids.has(pc)) kids.set(pc, []); kids.get(pc).push({ id: canon(n.id), name: n.name }); }
  }
  return id => {
    const picks = pickIdx(g.nodes.get(id));
    const others = named.filter(n => n.id !== id).map(n => n.name);
    let wide = null;
    for (const i of picks) {
      if (namesAny(windowAt(g, i).map(t => t.text).join(' '), others)) continue;
      wide = { time_point: g.tps[i].id, text: windowAt(g, i, WIDE).map(t => `[${t.id}] ${String(t.text ?? '').replace(/\s+/g, ' ').trim()}`).join('\n') };
      break;
    }
    // a possessive match carries its node chain (null when the graph does not back it): shown to the model as evidence, never written by code
    const name_evidence = nameEvidenceOf(g, id, canon).map(e => (e.via === 'possessive' ? { ...e, chain: chainFor(g, id, e.id) } : e));
    const self = canon(id);
    return { ...ev(id), name_evidence, context: contextAt(g, picks, id), parent_chain: parentChainOf(g, id, canon), inside_this: uniq((kids.get(self) ?? []).map(k => `${k.name} (${k.id})`)), ...(wide ? { wide } : {}) };
  };
}

// ---------------------------------------------------------------- directive 69 (c): names are never merged in code
// canonicalKey is a display / counting key only (familyStats). No write uses it: every location name of the story goes to the
// location call as existing_names, and the model decides same-or-different (binding_locations.md).
const SCENE_PREFIX = /^(?:int\s*\.?\s*\/\s*ext\.?|ext\s*\.?\s*\/\s*int\.?|int\.?|ext\.?)\s+/i;
const TIME_SUFFIX = /\s*[-–—]\s*(?:day|night|dusk|dawn|morning|afternoon|evening|continuous|cont'?d|later|sunrise|sunset|moments later|same time)\s*\.?$/i;
/** The display key of a place name: case-folded, scene-heading prefix and time-of-day suffix removed. Display and counting only. */
export function canonicalKey(name) {
  let s = String(name ?? '').normalize('NFKC').replace(/[’‘]/g, "'").trim();
  for (let k = 0; k < 3; k++) { const before = s; s = s.replace(SCENE_PREFIX, '').replace(TIME_SUFFIX, '').trim(); if (s === before) break; }
  return normName(s.replace(/['"`()[\],;:!?]+/g, ' '));
}

/** Before and after the name cleanup: the place name families (non-slash, non-mention locations) with more than one member. Counting only. */
export function familyStats(g) {
  const locs = g.byKind('locations').filter(n => !mentionClassOf(n.name) && !String(n.name ?? '').includes('/'));
  const count = keyOf => {
    const m = new Map();
    for (const n of locs) { const k = keyOf(n.name); if (k) m.set(k, [...(m.get(k) ?? []), n.name]); }
    const dup = [...m.values()].filter(v => v.length > 1);
    return { families: dup.length, members: dup.reduce((s, v) => s + v.length, 0), names: dup.map(v => uniq(v)) };
  };
  return { before: count(nameKey), after: count(canonicalKey) };
}

// ---------------------------------------------------------------- directive 69 (b): the parent of every place, as the model answered it
/**
 * planParents(cands, env), pure. cands: [{node, parent (text), evidence, time_point}] from every answer (grouping, tie-break, mentions).
 * Nothing is refused: a candidate with a parent claim is always placed or kept as text. One parent per place is the parent FIELD, not a
 * judgment by code: the answers that give a place a parent are ranked by votes (how many answers gave that parent), then by evidence
 * words; the top one's parent goes into the field with its evidence, and every other answer that gives a different parent is kept as
 * text on the place. Places are the canonical location nodes (env.placeOf). A node that is not a location of the graph is 'unplaced'
 * (listed for the record, there is no node to write on).
 * env: {placeOf(nodeId) -> place | null, existingParent(place) -> place | null, resolve(text) -> {id, also?} | {name}}.
 * Returns {placed: [{place, parent: {id}|{name}, cand, votes, others: [cand+votes], previous, also}], unplaced: [{cand, reason}]}.
 */
export function planParents(cands, env) {
  const placed = [], unplaced = [], groups = new Map(), votes = new Map(), claims = new Set();
  // directive 72 (item 14): a candidate that is not an object, or whose node or parent is not text, is unplaced with its JSON as text
  const asText = c => ({ node: '', parent: '', evidence: '', time_point: '', text: JSON.stringify(c) });
  for (const c of Array.isArray(cands) ? cands : []) {
    if (c === null || c === undefined) continue;
    if (typeof c !== 'object' || Array.isArray(c)) { unplaced.push({ cand: asText(c), reason: 'candidate is not an object' }); continue; }
    if (c.parent === undefined || c.parent === null || (typeof c.parent === 'string' && !c.parent.trim())) continue;   // no parent claimed: nothing to write
    if (typeof c.node !== 'string') { unplaced.push({ cand: asText(c), reason: 'node is not text' }); continue; }
    if (typeof c.parent !== 'string') { unplaced.push({ cand: { ...asText(c), node: c.node }, reason: 'parent is not text' }); continue; }
    const place = env.placeOf(c.node);
    if (!place) { unplaced.push({ cand: c, reason: 'node is not a location of the graph' }); continue; }
    const vk = place + '|' + normName(c.parent);
    votes.set(vk, (votes.get(vk) ?? 0) + 1);   // every answer that gave this parent is a vote ...
    const claim = [c.node, normName(c.parent), normName(c.evidence), c.time_point ?? ''].join('|');
    if (claims.has(claim)) continue;            // ... an identical claim is one candidate (one line of text, not two)
    claims.add(claim);
    if (!groups.has(place)) groups.set(place, []);
    groups.get(place).push(c);
  }
  for (const [place, list] of groups) {
    const items = list.map(c => ({ c, votes: votes.get(place + '|' + normName(c.parent)) ?? 1, words: normName(c.evidence).split(' ').filter(Boolean).length }));
    items.sort((a, b) => b.votes - a.votes || b.words - a.words);
    const top = items[0], r = env.resolve(top.c.parent);
    placed.push({
      place, parent: r.id ? { id: r.id } : { name: r.name }, cand: top.c, votes: top.votes, previous: env.existingParent(place), also: r.also ?? [],
      // directive 72 (item 15): every other candidate is text on the place: another parent, or the same parent with other evidence (the writer labels which)
      others: items.slice(1).map(x => ({ ...x.c, votes: x.votes })),
    });
  }
  return { placed, unplaced };
}

/** Depth of every place in a parent map (place -> parent place): a top-level place is depth 1. Pure; a cycle is -1 (reported, never looped). */
export function pyramidDepths(parentOf) {
  const depth = new Map();
  for (const start of parentOf.keys()) {
    let d = 1, cur = start;
    const seen = new Set([cur]);
    while (parentOf.has(cur)) { const p = parentOf.get(cur); if (seen.has(p)) { d = -1; break; } seen.add(p); cur = p; d++; }
    depth.set(start, d);
  }
  return depth;
}

/**
 * The env of planParents over one graph read (places = canonical location nodes, mention nodes included). resolve: the text names an
 * existing location by id, else by its exact name (the first of several with that name; the others go to the parent's notes), else it is
 * the name of a new place. Nothing is checked against the text or the time points: the model answered it, the notes keep the evidence.
 */
export function parentEnv(g) {
  const canon = canonicalMap(g);
  const locs = g.byKind('locations');
  const placeOf = id => (g.nodes.get(id)?.kind === 'locations' ? canon(id) : null);
  return {
    placeOf,
    existingParent: place => { const p = g.nodes.get(place)?.fields?.parent; return typeof p === 'string' && g.nodes.has(p) ? placeOf(p) : null; },
    resolve: text => {
      const t = String(text).trim();
      if (g.nodes.get(t)?.kind === 'locations') return { id: canon(t), also: [] };
      const byName = uniq(locs.filter(n => nameKey(n.name) === nameKey(t)).map(n => canon(n.id)));
      if (byName.length) return { id: byName[0], also: byName.slice(1) };
      return { name: t };
    },
  };
}

/**
 * Writes the parents of Round 1 (after the groups and the mentions, so places are canonical): planParents over the candidates, new named
 * places created first (one node per name, born_from the child's allowed parents), then one `parent` value per place (story_atom_change)
 * with the evidence line on the node. Candidates that are not the parent field, a previous parent that was replaced, and other names
 * the reference matched are kept as text on the place. Cycles are counted in stats (measure), never refused.
 */
export async function writeLocationParents(ctx, cands) {
  const tally = newTally('binding_1_parents');
  const stats = { candidates: cands.length, places: 0, placed: 0, new_places: 0, others_as_text: 0, also_named: 0, unplaced: 0, self_parents: 0, cycles: 0, notes_written: 0 };
  if (!cands.length) { await recordWrite(ctx, 1, 'parents', tally, { stats }); return stats; }
  ctx.defs ??= await loadDefs();
  let g = await readGraph(ctx);
  const plan = planParents(cands, parentEnv(g));
  stats.places = plan.placed.length;
  stats.unplaced = plan.unplaced.length;
  const quoteOfCand = c => (normName(c.evidence) ? `"${quoteOf(c.evidence)}"` : 'no evidence given');
  const atOf = c => (c.time_point ? ` at ${c.time_point}` : '');

  const newNames = uniq(plan.placed.filter(w => w.parent.name).map(w => w.parent.name));
  const newIds = new Map();
  if (newNames.length) {
    const allowed = ctx.defs.allowedParents('locations');
    const before = new Set(g.nodes.keys());
    const forms = newNames.map(name => {
      const w = plan.placed.find(x => x.parent.name === name), child = g.nodes.get(w.place);
      const bornFrom = (g.parents[w.place] ?? []).filter(x => allowed.includes(g.nodes.get(x)?.kind));
      return {
        name, description: `Named in the source as a place (Binding Round 1, parent of ${child?.name ?? w.place}): ${quoteOfCand(w.cand)}`,
        ...(w.cand.time_point ? { time_points: [w.cand.time_point] } : {}), ...(bornFrom.length ? { born_from: bornFrom } : {}),
      };
    });
    await send(ctx, tally, { locations: forms }, { sc: g.raw });
    g = await readGraph(ctx);
    for (const name of newNames) {
      const hit = [...g.nodes.values()].find(n => n.kind === 'locations' && !before.has(n.id) && n.name === name) ?? [...g.nodes.values()].find(n => n.kind === 'locations' && !before.has(n.id) && nameKey(n.name) === nameKey(name));
      if (hit) newIds.set(name, hit.id);
    }
    stats.new_places = newIds.size;
  }

  const lines = new Map(), entries = [], placed = [];
  const noteOn = (id, line) => { if (!lines.has(id)) lines.set(id, []); lines.get(id).push(line); };
  for (const w of plan.placed) {
    const parentId = w.parent.id ?? newIds.get(w.parent.name);
    if (!parentId || !g.nodes.get(w.place)) {   // the parent node could not be created: the answer stays as text on its own place
      noteOn(w.place, `${PLACE_NOTE} parent not written: ${w.parent.name ?? w.cand.parent} (new place not created) - ${quoteOfCand(w.cand)}${atOf(w.cand)}`);
      continue;
    }
    placed.push({ ...w, parentId });
  }
  stats.placed = placed.length;
  stats.self_parents = placed.filter(p => p.parentId === p.place).length;
  // the parent map after this write (a place without an answer keeps its parent): cycles are reported, never refused
  const canon = canonicalMap(g), parentOf = new Map();
  for (const n of g.byKind('locations')) { const p = g.nodes.get(n.id)?.fields?.parent; if (typeof p === 'string' && g.nodes.has(p)) parentOf.set(canon(n.id), canon(p)); }
  for (const p of placed) parentOf.set(p.place, p.parentId);
  stats.cycles = [...pyramidDepths(parentOf).values()].filter(d => d === -1).length;

  for (const p of placed) {
    const n = g.nodes.get(p.place), pn = g.nodes.get(p.parentId);
    const line = `${PLACE_NOTE}: ${pn?.name ?? p.parentId} (${p.parentId}) - ${quoteOfCand(p.cand)}${atOf(p.cand)}`;
    if (p.previous && p.previous !== p.parentId) noteOn(p.place, `${PLACE_NOTE} previous parent replaced: ${g.nodes.get(p.previous)?.name ?? p.previous} (${p.previous})`);
    stats.also_named += p.also.length;
    for (const a of p.also) noteOn(p.place, `${PLACE_NOTE} also named ${g.nodes.get(a)?.name ?? a} (${a}): the parent field took ${pn?.name ?? p.parentId}`);
    for (const o of p.others) {
      stats.others_as_text++;
      const same = normName(o.parent) === normName(p.cand.parent);
      noteOn(p.place, `${PLACE_NOTE} ${same ? 'further evidence for the same parent' : 'candidate, not the parent field'}: ${o.parent} (${o.votes} vote(s)) - ${quoteOfCand(o)}${atOf(o)}`);
    }
    entries.push({ node: p.place, expected_version: n.version, parent: p.parentId, ...(hasNote(n, line) ? {} : { notes: line }) });
  }
  // unplaced candidates: on their own node when it is a location, else (absent or not text) writeNotes lands them on the nearest valid node
  for (const u of plan.unplaced) { stats.others_as_text++; noteOn(u.cand.node, `${PLACE_NOTE} candidate (not written): ${u.cand.text ?? u.cand.parent} - ${quoteOfCand(u.cand)}${atOf(u.cand)}`); }
  const read = { sc: g.raw };
  for (const part of chunkOf(entries, WRITE_CHUNK)) await send(ctx, tally, { locations: part }, read);
  await writeNotes(ctx, tally, lines);
  stats.notes_written = tally.notes_written;
  stats.written = tally.written;
  stats.rejected = tally.rejected;
  await recordWrite(ctx, 1, 'parents', tally, {
    stats,
    placed: placed.map(p => ({ place: p.place, parent: p.parentId, time_point: p.cand.time_point, votes: p.votes, evidence: quoteOf(p.cand.evidence) })),
    others: plan.placed.flatMap(p => p.others.map(o => ({ place: p.place, parent_text: o.parent, time_point: o.time_point, votes: o.votes, evidence: quoteOf(o.evidence) }))),
    unplaced: plan.unplaced.map(u => ({ node: u.cand.node, parent_text: u.cand.parent, reason: u.reason })),
  });
  return stats;
}

// ---------------------------------------------------------------- round 1
async function runRound1(ctx) {
  const g = await readGraph(ctx);
  ctx.defs ??= await loadDefs();
  ctx.snap = makeSnap(ctx.defs, g);   // Tier 2 of every round 1 call (including tie-breaks and reconciles)
  const ev = makeEvidence(g);
  const M = await import('./mentions.mjs');
  const out = {};
  // one wave: grouping calls per kind and the mention calls (pronouns, vague mentions) for characters and locations, all in parallel
  const noMentions = { mentions: [], decisions: [], calls: 0, error: true };
  const [chars, locs, props, tod, charMentions, locMentions] = await Promise.all([
    guard(ctx, 'characters', () => kindRow(ctx, g, ev, 'characters'), { groups: [], stats: { error: true } }),
    guard(ctx, 'locations', () => kindRow(ctx, g, ev, 'locations'), { groups: [], stats: { error: true } }),
    guard(ctx, 'props', () => kindRow(ctx, g, ev, 'props'), { groups: [], stats: { error: true } }),
    guard(ctx, 'time_of_day', () => todRow(ctx, g, ev), { readings: new Map(), groups: [], stats: { error: true } }),
    guard(ctx, 'character mentions', () => M.mentionRow(ctx, g, 'characters'), noMentions),
    guard(ctx, 'location mentions', () => M.mentionRow(ctx, g, 'locations'), noMentions),
  ]);
  if (ctx.signal?.aborted) return out;
  const brief = groups => groups.map(({ canonical, members }) => ({ canonical, members }));
  // directive 69 (c): the groups are written as the model answered them; the name families are counted for the record only
  out.name_families = familyStats(g);
  // directive 69 (b) / 59: every parent answer of the wave (grouping answers, tie-break answers, location mention answers), as given
  const parentCands = [...(locs.raw?.parents ?? []), ...M.mentionParentCands(locMentions)];

  let t = newTally('binding_1_characters');
  await guard(ctx, 'write characters', () => writeCharacterGroups(ctx, t, chars.groups));
  await recordWrite(ctx, 1, 'characters', t, { groups: brief(chars.groups), stats: chars.stats });
  out.characters = { groups: chars.groups.length, written: t.written, rejected: t.rejected, stats: chars.stats };

  for (const [kind, row] of [['locations', locs], ['props', props]]) {
    t = newTally(`binding_1_${kind}`);
    await guard(ctx, 'write ' + kind, () => writeFacts(ctx, t, gg => sameAsFacts(gg, row.groups, undefined, t.unattached)));
    await recordWrite(ctx, 1, kind, t, { groups: brief(row.groups), stats: row.stats });
    out[kind] = { groups: row.groups.length, written: t.written, rejected: t.rejected, stats: row.stats };
  }

  t = newTally('binding_1_time_of_day');
  const entries = [...tod.readings].map(([time_point, time_of_day]) => ({ time_point, time_of_day }));
  await guard(ctx, 'write time_point', async () => {
    for (const part of chunkOf(entries, TOD_CHUNK)) await send(ctx, t, { time_point: part });
  });
  await guard(ctx, 'write time_of_day', () => writeFacts(ctx, t, gg => sameAsFacts(gg, tod.groups, undefined, t.unattached)));
  await guard(ctx, 'write time_of_day text', () => writeNotes(ctx, t, tod.lines ?? new Map(), tod.home ?? null));   // directive 72: unplaced readings, changes and tie-break text
  await recordWrite(ctx, 1, 'time_of_day', t, { readings: entries.length, groups: brief(tod.groups), stats: tod.stats });
  out.time_of_day = { readings: entries.length, groups: tod.groups.length, written: t.written, rejected: t.rejected, stats: tod.stats };

  // mentions after the groups, so every resolution points at the canonical identity; then what is still open is marked (extras)
  out.mentions = {};
  for (const [kind, row] of [['characters', charMentions], ['locations', locMentions]]) {
    out.mentions[kind] = await guard(ctx, `write ${kind} mentions`, () => M.writeMentions(ctx, kind, row), { error: true });
  }
  // after the mentions: places are canonical, so every parent lands on the one place it belongs to
  out.parents = await guard(ctx, 'write location parents', () => writeLocationParents(ctx, parentCands), { error: true });
  out.marked = await guard(ctx, 'mark unresolved', () => M.markUnresolved(ctx), { error: true });
  return out;
}

// ---------------------------------------------------------------- round 2
/** Canonical entities of the given kinds: canonId -> {node, kind, ids, idx:Set}. */
function canonicalEntities(g, canon, kinds) {
  const map = new Map();
  for (const n of g.nodes.values()) {
    if (!kinds.includes(n.kind)) continue;
    const c = canon(n.id);
    if (!map.has(c)) map.set(c, { node: c, kind: g.nodes.get(c)?.kind ?? n.kind, ids: [], idx: new Set() });
    const e = map.get(c);
    e.ids.push(n.id);
    n.idx.forEach(i => e.idx.add(i));
  }
  return map;
}

/** Roster for a window of time point indices: canonical entities with a member inside. */
function rosterIn(g, entities, lo, hi, withKind) {
  const out = [];
  for (const e of entities.values()) {
    let hit = e.kind === 'characters';   // characters are few: every canonical character is always on the roster
    if (!hit) for (const i of e.idx) if (i >= lo && i <= hi) { hit = true; break; }
    if (!hit) continue;
    out.push({
      node: e.node, name: g.nodes.get(e.node)?.name, ...(withKind ? { kind: e.kind } : {}),
      also_called: uniq(e.ids.filter(id => id !== e.node).map(id => g.nodes.get(id)?.name)).filter(Boolean),
    });
  }
  return out;
}

/**
 * Owner resolver over a roster: a returned owner may be a canonical id, a member id (-> canonical), or a name / also_called
 * string (normName match to the canonical's name or any member's name; a unique canonical only). resolve(raw) -> {id} | {reason}.
 */
function ownerResolver(g, canon, entities, rosterSet) {
  const byName = new Map();
  for (const e of entities.values()) {
    for (const id of uniq([e.node, ...e.ids])) {
      const k = normName(g.nodes.get(id)?.name);
      if (!k) continue;
      if (!byName.has(k)) byName.set(k, new Set());
      byName.get(k).add(e.node);
    }
  }
  const resolve = raw => {
    if (typeof raw !== 'string' || !raw.trim()) return { reason: 'not_a_string' };
    // directive 69 (b): a node of the row's kinds is the owner it names (the roster is a hint, not a gate); anything else is text
    if (g.nodes.has(raw)) { const c = canon(raw); return entities.has(c) || rosterSet.has(c) ? { id: c } : { reason: 'not_in_row_kinds' }; }
    const hit = byName.get(normName(raw));
    if (!hit) return { reason: 'unknown' };
    return hit.size === 1 ? { id: [...hit][0] } : { reason: 'ambiguous_name' };
  };
  const owners = ids => uniq((Array.isArray(ids) ? ids : []).map(x => resolve(x).id).filter(Boolean));
  owners.why = raw => resolve(raw).reason ?? null;
  return owners;
}

const sortedJoin = list => uniq(list).sort().join(',');
// An answer whose owners ALL fail to resolve must not vanish as "no owner": its signature is the owner text as written, so the answer
// survives the doubled-call comparison and is written as `<relation>: <text>` in notes.
const rawSig = raws => { const t = uniq((Array.isArray(raws) ? raws : [raws]).filter(x => x !== undefined && x !== null && String(x).trim() !== '').map(x => normName(typeof x === 'string' ? x : JSON.stringify(x)))); return t.length ? 'raw:' + t.sort().join(',') : ''; };

/** Dialogue / action: stretches of 40 time points, doubled + tie-break per stretch. Returns facts and counts. */
async function stretchRow(ctx, g, ev, canon, cfg) {
  const nodes = g.byKind(cfg.kind);
  const facts = new Map(), stats = { stretches: 0, disputed: 0, unresolved: 0, noted: 0, lines: 0, inherited: 0, noted_by_reason: {} };   // unresolved stays 0: an owner that does not resolve is written as text (noted)
  if (!nodes.length) return { facts, stats };
  const entities = canonicalEntities(g, canon, cfg.rosterKinds);
  const nameOf = id => g.nodes.get(id)?.name ?? id;
  const spans = stretches(g.tps.length, STRETCH, (s, e) => nodes.some(n => n.idx.some(i => i >= s && i <= e)));
  const results = await Promise.all(spans.map(async ([s, e], k) => {
    const inside = nodes.filter(n => n.idx.some(i => i >= s && i <= e));
    const source = g.tps.slice(s, e + 1).map(t => ({ id: t.id, text: t.text }));
    const roster = rosterIn(g, entities, s - ROSTER_PAD, e + ROSTER_PAD, cfg.kind === 'action');
    const rosterSet = new Set(roster.map(r => r.node));
    const owners = ownerResolver(g, canon, entities, rosterSet);
    const sig = cfg.sig(owners);
    const atOf = n => n.time_points.filter(t => { const i = g.tpIdx.get(t); return i >= s && i <= e; });
    const res = await resolveDoubled(ctx, {
      round: 2, kind: cfg.kind, job: `${cfg.kind}_${k + 1}`,
      body: { source, [cfg.bodyKey]: inside.map(n => ({ node: n.id, text: n.name, at: atOf(n) })), [cfg.rosterKey]: roster },
      valid: new Set(inside.map(n => n.id)), nameOf,
      evidenceOf: id => { const n = g.nodes.get(id); return { node: id, text: n.name, at: atOf(n), source: atOf(n).map(t => ({ id: t, text: g.tps[g.tpIdx.get(t)].text })) }; },
      groupKeys: ['continuations'], itemSpecs: { [cfg.itemKey]: sig }, extra: { [cfg.rosterKey]: roster }, home: inside[0]?.id ?? null,
    });
    return { res, owners };
  }));
  const taken = new Map(), seenSame = new Set();
  for (const { res, owners } of results) {
    stats.stretches++; stats.disputed += res.disputed;
    for (const e of res.merged[cfg.itemKey] ?? []) {
      // directive 72: the text entries (second answer, later or outside entries) are text on their node
      for (const line of e.unplaced ?? []) factsFor(facts, e.node, { relation: UNPLACED, text_only: line });
      for (const f of cfg.facts(e, owners, why => { stats.noted++; const r = why || 'unknown'; stats.noted_by_reason[r] = (stats.noted_by_reason[r] ?? 0) + 1; })) {
        const textOnly = f.text_only !== undefined;
        // directive 69 (b): every owner the model gave is written as given; the same owner again is a no-op, a different one is a second link
        const slot = textOnly ? `${e.node}|text|${f.relation}|${f.text_only}` : `${e.node}|${f.relation}|${f.target}`;
        if (taken.has(slot)) continue;
        // a second owner for a line is a second link (send-back 1 item 7): counted, never demoted to text
        if (f.relation === 'spoken_by' && (facts.get(e.node) ?? []).some(x => x.relation === 'spoken_by')) stats.second_owners = (stats.second_owners ?? 0) + 1;
        taken.set(slot, f.target); stats.lines++;
        factsFor(facts, e.node, f);
      }
    }
    for (const c of res.merged.continuations ?? []) {
      // directive 72: what a continuation carries beyond its links (text, members not in this stretch, a second membership) is text on its home node
      const at = c.home ?? c.members[0] ?? null;
      const extra = [...(c.unplaced ?? []), ...(c.unknown ?? []).map(u => `continuation member ${u} (not a node of this stretch)`), ...(c.overlap ?? []).map(o => `continuation also holds ${o.node} (its first group holds it)`)];
      if (at) for (const line of extra) factsFor(facts, at, { relation: UNPLACED, text_only: line });
      for (let i = 1; i < c.members.length; i++) {
        if (seenSame.has(c.members[i]) || c.members[i] === c.members[0]) continue;
        seenSame.add(c.members[i]);
        factsFor(facts, c.members[i], { relation: 'same_as', target: c.members[0] });
      }
    }
  }
  // A later piece of one continuous line / action with no owner of its own takes the first piece's owner.
  for (const { res } of results) {
    for (const c of res.merged.continuations ?? []) {
      const first = c.members[0];
      for (let i = 1; i < c.members.length; i++) {
        const m = c.members[i];
        if (m === first) continue;
        for (const rel of cfg.inherit) {
          const mine = facts.get(m) ?? [];
          if (mine.some(f => f.relation === rel)) continue;
          for (const f of (facts.get(first) ?? []).filter(x => x.relation === rel)) { factsFor(facts, m, { ...f }); stats.inherited++; }
        }
      }
    }
  }
  return { facts, stats };
}

const DIALOGUE = {
  kind: 'dialogue', inherit: ['spoken_by'], rosterKinds: ['characters'], rosterKey: 'characters', bodyKey: 'dialogue', itemKey: 'lines',
  sig: owners => e => { const o = owners([e?.speaker]); return o.length ? `${o[0]}|${e.off_screen === true}` : rawSig(e?.speaker); },
  facts: (e, owners, miss) => {
    if (e.speaker === undefined || e.speaker === null || e.speaker === '') return [];
    const o = owners([e.speaker]);
    if (!o.length) { miss(owners.why(e.speaker)); return [{ relation: 'spoken_by', text_only: String(e.speaker) }]; }
    return [{ relation: 'spoken_by', target: o[0], ...(e.off_screen === true ? { position: 'off_screen' } : {}) }];
  },
};
const ACTION = {
  kind: 'action', inherit: ['done_by'], rosterKinds: ['characters', 'props', 'locations'], rosterKey: 'roster', bodyKey: 'actions', itemKey: 'actions',
  sig: owners => e => { const d = owners(e?.done_by), i = owners(e?.involves); return d.length || i.length ? `${sortedJoin(d)}|${sortedJoin(i)}` : rawSig([...(Array.isArray(e?.done_by) ? e.done_by : []), ...(Array.isArray(e?.involves) ? e.involves : [])]); },
  facts: (e, owners, miss) => {
    const out = [];
    for (const [key, relation] of [['done_by', 'done_by'], ['involves', 'involves']]) {
      const raw = Array.isArray(e[key]) ? e[key] : [];
      const ok = owners(raw);
      raw.filter(id => !owners([id]).length).forEach(id => { miss(owners.why(id)); out.push({ relation, text_only: String(id) }); });
      for (const target of ok) out.push({ relation, target });   // a link to the node itself is written as text by writeFacts
    }
    return out;
  },
};

const worn = n => (n.fields?.worn_by ?? n.worn_by ?? []).map(x => (typeof x === 'string' ? x : x?.id ?? x?.node)).filter(Boolean);

/** Wardrobe: chunked like round 1, doubled; worn_by (level) per node, groups (same_as) after. */
async function wardrobeRow(ctx, g, ev, canon) {
  const nodes = g.byKind('wardrobe');
  const home = nodes[0]?.id ?? null;   // directive 72: the row's node, where text with no node of its own lands
  const entities = canonicalEntities(g, canon, ['characters']);
  const stats = { unresolved: 0, noted: 0, noted_by_reason: {} };   // unresolved stays 0: an owner that does not resolve is written as text (noted)
  const rosterOf = chunk => {
    const idx = chunk.flatMap(n => n.idx);
    return idx.length ? rosterIn(g, entities, Math.min(...idx) - ROSTER_PAD, Math.max(...idx) + ROSTER_PAD) : rosterIn(g, entities, 1, 0);
  };
  const rosters = new Map();
  const res = await runChunkedRow(ctx, g, ev, {
    round: 2, kind: 'wardrobe', nodes, itemKeys: ['wardrobe'],
    rowSpec: (chunk, i) => {
      const roster = rosterOf(chunk), set = new Set(roster.map(r => r.node));
      rosters.set(i, set);
      const owners = ownerResolver(g, canon, entities, set);
      chunk.forEach(n => rosters.set(n.id, { set, owners }));
      return { body: { nodes: chunk.map(n => ev(n.id)), characters: roster }, itemSpecs: { wardrobe: e => sortedJoin(owners(e?.worn_by)) || rawSig(e?.worn_by) }, extra: { characters: roster } };
    },
  });
  const updates = [];
  for (const e of res.items?.wardrobe ?? []) {   // no items when the row has no node
    // directive 72: a text entry (second answer, later or outside entry) lands as notes on its node
    if (Array.isArray(e.unplaced)) { stats.unplaced = (stats.unplaced ?? 0) + e.unplaced.length; updates.push({ node: e.node, notes: e.unplaced.map(line => unplacedText(line)).join('\n') }); continue; }
    const n = g.nodes.get(e.node);
    if (!n) { if (home) updates.push({ node: home, notes: unplacedText(`worn_by of ${e.node}: ${JSON.stringify(e.worn_by ?? null)}`) }); continue; }   // not in the graph: on the row's node
    const owners = (rosters.get(e.node) ?? { owners: ownerResolver(g, canon, entities, new Set()) }).owners;   // a node of the graph outside this chunk: resolved as given
    // a worn_by that is not a list is one value, written or kept as text like the others
    const raw = Array.isArray(e.worn_by) ? e.worn_by : e.worn_by === undefined || e.worn_by === null ? [] : [e.worn_by];
    const ok = owners(raw);
    const notes = [];
    for (const id of raw) if (!owners([id]).length) { stats.noted++; const why = owners.why(id) || 'unknown'; stats.noted_by_reason[why] = (stats.noted_by_reason[why] ?? 0) + 1; notes.push(`worn_by: ${typeof id === 'string' ? id : JSON.stringify(id)}`); }
    const merged = uniq([...worn(n), ...ok]);
    if (merged.length > worn(n).length || notes.length) updates.push({ node: n.id, ...(merged.length > worn(n).length ? { worn_by: merged } : {}), ...(notes.length ? { notes: notes.join('\n') } : {}) });
  }
  // one update per node (one entry per node in a write): the value and the text of a node ride together
  const byNode = new Map();
  for (const u of updates) {
    const cur = byNode.get(u.node);
    if (!cur) { byNode.set(u.node, { ...u }); continue; }
    if (u.worn_by) cur.worn_by = uniq([...(cur.worn_by ?? []), ...u.worn_by]);
    if (u.notes) cur.notes = [cur.notes, u.notes].filter(Boolean).join('\n');
  }
  return { updates: [...byNode.values()], groups: res.groups, home, stats: { ...res.stats, ...stats } };
}

async function runRound2(ctx) {
  const g = await readGraph(ctx);
  ctx.defs ??= await loadDefs();
  ctx.snap = makeSnap(ctx.defs, g);   // Tier 2 of every round 2 call (including tie-breaks and reconciles)
  const ev = makeEvidence(g), canon = canonicalMap(g);
  const [dlg, act, ward] = await Promise.all([
    guard(ctx, 'dialogue', () => stretchRow(ctx, g, ev, canon, DIALOGUE), { facts: new Map(), stats: { error: true } }),
    guard(ctx, 'action', () => stretchRow(ctx, g, ev, canon, ACTION), { facts: new Map(), stats: { error: true } }),
    guard(ctx, 'wardrobe', () => wardrobeRow(ctx, g, ev, canon), { updates: [], groups: [], stats: { error: true } }),
  ]);
  const out = {};
  if (ctx.signal?.aborted) return out;

  // level updates first (a level update must land in an earlier call than the semantic facts of the same node)
  let t = newTally('binding_2_levels');
  await guard(ctx, 'write worn_by', async () => {
    const fresh = await readGraph(ctx);
    // directive 72 (item 3): an update for a node that is not in the graph lands as text on the nearest valid node
    const absent = new Map();
    for (const u of ward.updates) if (!fresh.nodes.has(u.node)) absent.set(u.node, [...(absent.get(u.node) ?? []), ...[u.worn_by ? `worn_by: ${u.worn_by.join(', ')}` : null, u.notes].filter(Boolean)]);
    const entries = ward.updates.filter(u => fresh.nodes.has(u.node)).map(u => ({ node: u.node, expected_version: fresh.nodes.get(u.node).version, ...(u.worn_by ? { worn_by: u.worn_by } : {}), ...(u.notes ? { notes: u.notes } : {}) }));
    t.notes_written += entries.reduce((n, e) => n + (e.notes ? e.notes.split('\n').length : 0), 0);
    const read = { sc: fresh.raw };
    for (const part of chunkOf(entries, WRITE_CHUNK)) await send(ctx, t, { wardrobe: part }, read);
    if (absent.size) await writeNotes(ctx, t, absent, ward.home ?? null);
  });
  await recordWrite(ctx, 2, 'levels', t, { worn_by: ward.updates.length });
  out.levels = { worn_by: ward.updates.length, written: t.written, rejected: t.rejected };

  // then semantic facts from a fresh read (new versions)
  t = newTally('binding_2_semantic');
  t.unresolved = 0;   // nothing is dropped: an owner that does not resolve is written as notes text (stats.noted)
  await guard(ctx, 'write semantic', () => writeFacts(ctx, t, gg => {
    const all = new Map();
    for (const m of [dlg.facts, act.facts]) for (const [id, list] of m) for (const f of list) factsFor(all, id, f);
    return sameAsFacts(gg, ward.groups, all, t.unattached);
  }));
  await recordWrite(ctx, 2, 'semantic', t, { dialogue: dlg.stats, action: act.stats, wardrobe: ward.stats });
  out.semantic = { written: t.written, rejected: t.rejected, unresolved: t.unresolved, notes_written: t.notes_written, dialogue: dlg.stats, action: act.stats, wardrobe: ward.stats };
  return out;
}

// ---------------------------------------------------------------- entry
/**
 * ctx = {client, project, ask, config, record, report, signal}. Returns {round1, round2, mvg_ms}.
 * Order (OVERRIDE 8 = directive 58: one Round 1, one Round 2, no extra loops): Round 1 (grouping + mention calls in one parallel
 * wave; studio/skill/mentions.mjs resolves pronouns and vague mentions per time point, marks the rest as extras) -> Round 2
 * (dialogue, action, wardrobe owners) -> 'binding_loops_done' -> the MVG marker ('mvg'). Rows 'binding_loop' R0 (before
 * Binding), R1, R2 carry the counts (mentions.mjs emitLoop). No cost.
 */
export async function runBinding(input) {
  // directive 72b: answersFile (a binding run's records prefix, see answersFileOf) turns on the raw-answer log; logging only
  const config = input.answersFile && input.config && !input.config.answersLog ? { ...input.config, answersLog: answersLogFor(input.answersFile, input.project) } : input.config;
  const ctx = { ...input, config, mode: 'binding', record: input.record ?? (async () => {}), report: input.report ?? (() => {}) };
  const M = await import('./mentions.mjs');
  const row = (o) => guard(ctx, 'round row', () => M.emitLoop(ctx, o), null);
  const r0 = await row({ loop: 'R0', round: 0, label: 'before Binding (Time Graph output)' });
  const t0 = Date.now();
  const round1 = await runRound1(ctx);
  const t1 = Date.now();
  const r1 = await row({ loop: 'R1', round: 1, label: 'Binding Round 1 (groups + mentions + parents)', before: r0?.counts, wall_ms: t1 - t0, extra: { mentions: round1.mentions ?? null, parents: round1.parents ?? null } });
  if (ctx.signal?.aborted) return { round1, round2: null, mvg_ms: null };
  const round2 = await runRound2(ctx);
  await guard(ctx, 'flush unparsed answers', () => flushUnparsed(ctx), null);
  const t2 = Date.now();
  const r2 = await row({ loop: 'R2', round: 2, label: 'Binding Round 2 (dialogue, action, wardrobe owners)', before: r1?.counts, wall_ms: t2 - t1 });
  const final = r2?.row ?? r1?.row ?? null;
  const done = {
    project: ctx.project, r1_loops: 1, r2_loops: 1, marked: round1.marked?.marked ?? 0,
    unresolved_extras: final?.unresolved_extras ?? [], unresolved_locations: final?.unresolved_locations ?? [], at: new Date().toISOString(),
  };
  ctx.report({ type: 'binding_loops_done', ...done });
  await ctx.record({ kind: 'binding_loops_done', ...done });
  const mvg = { ms_round1: t1 - t0, ms_round2: t2 - t1, ms_total: t2 - t0 };
  ctx.report({ type: 'mvg', project: ctx.project, ...mvg });
  await ctx.record({ kind: 'mvg', project: ctx.project, ...mvg });
  return { round1, round2, mvg_ms: mvg.ms_total };
}

// Internals shared with the Round 1 mention calls (studio/skill/mentions.mjs).
export { readGraph, callBinding, makeSnap, writeCharacterGroups, writeFacts, writeNotes, send, newTally, recordWrite, guard, chunkOf, uniq };
