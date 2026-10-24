// Graph Binding, rounds 1 and 2 (stage2 mode 'binding').
// Round 1 binds identities inside a kind (characters, locations, props, time of day); round 2 binds the nodes that point at
// them (dialogue, action, wardrobe). Every model call is a DIRECT call (no Story Atom job loop); every binding call runs twice
// with identical input and a third tie-break call settles only what the two answers disagree on. Everything is written through
// story_atom_change. Nothing is ever retired, deleted, renamed or split: identities are expressed as born_from (characters) and
// same_as (every other kind), owners as spoken_by / done_by / involves / worn_by.
import { answerOf } from '../pregraph.mjs';
import {
  loadDefs, schemaBlock, rosterBlock, tieredCall, usageFields, S, idField, newVsReused, nameKey, loadPrompt, tier1Text,
  identityConflict, identityNote, IDENTITY_REASON, prepareWrite, sendDeferredNotes, deferredForms, ENUM_BUDGET,
} from './schema.mjs';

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

// ---------------------------------------------------------------- call types, schema options, answer forms
// callType = binding_<kind> | binding_tiebreak_<kind> | binding_reconcile_<kind> (reconcile: characters, locations, props, wardrobe)
// | binding_refine_<kind> (refinement passes, directive 53: characters, locations; studio/skill/refine.mjs).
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
// Refinement passes (directive 53): mentions resolved per time point (refers_to), identities linked (born_from / same_as), places nested (parent).
export const REFINE_KINDS = ['characters', 'locations'];
const REFINE_SCHEMA = {
  characters: { kinds: ['characters'], relations: ['refers_to'] },
  locations: { kinds: ['locations'], relations: ['same_as', 'refers_to'] },
};
const OWNER_KINDS = { dialogue: ['characters'], action: ['characters', 'props', 'locations'], wardrobe: ['characters'] };
const fill = (text, vars) => text.replace(/\{\{(\w+)\}\}/g, (whole, k) => (k in vars ? vars[k] : whole));
const parseCallType = callType => {
  const m = /^binding_(?:(tiebreak|reconcile|refine)_)?(.+)$/.exec(callType);
  if (!m || !SCHEMA_OPTS[m[2]] || (m[1] === 'refine' && !REFINE_SCHEMA[m[2]])) throw new Error('unknown binding call type ' + callType);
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
  if (variant === 'reconcile') return S.obj({ groups: groups() });
  if (variant === 'refine') {
    const mention = S.obj({
      node: own(), time_point: tp('time point id of this mention'),
      refers_to: id([kind], `canonical ${kind} id the text shows this mention is; null when the text does not show it`, true),
      evidence: S.str('the exact source words that show it; empty when unresolved'),
      status: S.enum(['resolved', 'unresolved'], 'resolved only with evidence'),
    });
    return S.obj({
      mentions: S.arr(mention), groups: groups(),
      ...(kind === 'locations' ? { parents: S.arr(S.obj({ node: own(), parent: id([kind], 'id of the place it sits inside'), evidence: S.str('the exact source words that show it') })) } : {}),
    });
  }
  switch (kind) {
    case 'characters': case 'locations': case 'props': return S.obj({ groups: groups() });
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
    const prompt = fill(loadPrompt(variant === 'refine' ? `binding_refine_${kind}` : variant ? `binding_${variant}` : `binding_${kind}`), { KIND: kind, ONE: ONE[kind] });
    cache.set(callType, tier1Text({ schema: schemaBlock(defs, variant === 'refine' ? REFINE_SCHEMA[kind] : SCHEMA_OPTS[kind]), prompt, format: answerFormat(defs, callType, null) }));
  }
  return cache.get(callType);
}

const callTypesOf = () => [
  ...BASE_KINDS.flatMap(kind => [`binding_${kind}`, `binding_tiebreak_${kind}`]),
  ...Object.keys(ONE).map(kind => `binding_reconcile_${kind}`),
  ...REFINE_KINDS.map(kind => `binding_refine_${kind}`),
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

/** Group list from a model answer: only valid ids, an id in at most one group, size >= 2 after filtering. */
export function normGroups(list, valid, nameOf = id => id) {
  const seen = new Set(), out = [];
  for (const g of Array.isArray(list) ? list : []) {
    if (!g || typeof g !== 'object') continue;
    const members = [];
    for (const id of Array.isArray(g.members) ? g.members : []) if (typeof id === 'string' && valid.has(id) && !seen.has(id) && !members.includes(id)) members.push(id);
    if (members.length < 2) continue;
    members.forEach(id => seen.add(id));
    out.push({
      canonical: typeof g.canonical === 'string' && g.canonical.trim() ? g.canonical.trim() : longest(members.map(nameOf)),
      members, evidence: Array.isArray(g.evidence) ? g.evidence.filter(x => typeof x === 'string') : [],
      ...(typeof g.why === 'string' ? { why: g.why } : {}),
    });
  }
  return out;
}

/** Map node -> first entry, for per-item answers ({node, ...}). */
export function normItems(list, valid) {
  const out = new Map();
  for (const e of Array.isArray(list) ? list : []) if (e && typeof e === 'object' && typeof e.node === 'string' && valid.has(e.node) && !out.has(e.node)) out.set(e.node, e);
  return out;
}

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

/** Expand changes [{from, reading}] over the ordered time point ids: one reading per time point, from each change to the next. */
export function expandReadings(changes, tpIds) {
  const idx = new Map(tpIds.map((id, i) => [id, i]));
  const list = [];
  for (const c of Array.isArray(changes) ? changes : []) if (c && idx.has(c.from)) list.push({ i: idx.get(c.from), reading: normReading(c.reading) });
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
const newTally = stage => ({ stage, written: 0, rejected: 0, sample: [], errors: [], skipped: 0, unresolved: 0, identity: 0, prevalidate_skipped: 0, notes_written: 0, reasons: {} });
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
    skipped: tally.skipped, identity: tally.identity, prevalidate_skipped: tally.prevalidate_skipped, notes_written: tally.notes_written, reasons: tally.reasons,
    unresolved: tally.unresolved, decision, at: new Date().toISOString(),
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
async function callBinding(ctx, { round, kind, job, variant = '', body, snap: given = null }) {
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
      res = await tieredCall(ask, { callType, tier1, tier2, tier3, format, model: config.repairModel, effort, maxTokens: config.repairMaxTokens, signal, config });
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

// ---------------------------------------------------------------- doubled call + tie-break
/**
 * Run one binding call twice with identical input, compare, tie-break only what differs.
 * o: {round, kind, job, body, valid:Set, nameOf, evidenceOf, groupKeys:[], itemSpecs:{key: sig}, extra}
 * Returns {merged: {<groupKey>: [...], <itemKey>: [...]}, disputed, tiebreak, doubled}.
 */
async function resolveDoubled(ctx, o) {
  const groupKeys = o.groupKeys ?? [], itemSpecs = o.itemSpecs ?? {};
  const norm = d => {
    if (!d) return null;
    return {
      groups: Object.fromEntries(groupKeys.map(k => [k, normGroups(d[k], o.valid, o.nameOf)])),
      items: Object.fromEntries(Object.keys(itemSpecs).map(k => [k, normItems(d[k], o.valid)])),
    };
  };
  const emit = n => ({ ...Object.fromEntries(groupKeys.map(k => [k, n.groups[k]])), ...Object.fromEntries(Object.keys(itemSpecs).map(k => [k, [...n.items[k].values()]])) });
  const [A, B] = (await Promise.all(['a', 'b'].map(s => callBinding(ctx, { round: o.round, kind: o.kind, job: `${o.job}_${s}`, body: o.body })))).map(norm);
  if (!A && !B) return { merged: emit(norm({})), disputed: 0, tiebreak: false, doubled: false, failed: true };
  if (!A || !B) return { merged: emit(A ?? B), disputed: 0, tiebreak: false, doubled: false };

  const disputed = new Set(), agreedNodes = {}, merged = {};
  for (const k of groupKeys) {
    const c = compareGroups(A.groups[k], B.groups[k]);
    c.disputed.forEach(id => disputed.add(id));
    merged[k] = c.agreed;
    agreedNodes[k] = new Set(c.agreed.flatMap(g => g.members));
  }
  for (const [k, sig] of Object.entries(itemSpecs)) {
    const c = compareItems(A.items[k], B.items[k], sig);
    c.disputed.forEach(id => disputed.add(id));
    merged[k] = c.agreed;
  }
  if (!disputed.size) return { merged, disputed: 0, tiebreak: false, doubled: true };

  const touching = (n) => ({
    ...Object.fromEntries(groupKeys.map(k => [k, n.groups[k].filter(g => g.members.some(id => disputed.has(id))).map(({ canonical, members, evidence }) => ({ canonical, members, evidence }))])),
    ...Object.fromEntries(Object.keys(itemSpecs).map(k => [k, [...n.items[k].values()].filter(e => disputed.has(e.node))])),
  });
  const ids = [...disputed];
  const decision = await callBinding(ctx, {
    round: o.round, kind: o.kind, job: `${o.job}_tiebreak`, variant: 'tiebreak',
    body: { disputed: ids.map(id => o.evidenceOf(id)), answer_a: touching(A), answer_b: touching(B), ...(o.extra ?? {}) },
  });
  const T = norm(decision);
  if (T) {
    for (const k of groupKeys) merged[k] = [...merged[k], ...T.groups[k].filter(g => !g.members.some(id => agreedNodes[k].has(id)))];
    for (const k of Object.keys(itemSpecs)) merged[k] = [...merged[k], ...[...T.items[k].values()].filter(e => disputed.has(e.node))];
  }
  return { merged, disputed: disputed.size, tiebreak: true, doubled: true };
}

// ---------------------------------------------------------------- round 1: identity groups per kind
/** Chunk a row in story order (<= CHUNK), doubled calls per chunk, then one reconcile when chunked. Returns {groups, ...extra merged lists}. */
async function runChunkedRow(ctx, g, ev, { round, kind, nodes, rowSpec, itemKeys = [] }) {
  if (!nodes.length) return { groups: [], stats: { chunks: 0, disputed: 0 } };
  const nameOf = id => g.nodes.get(id)?.name ?? id;
  const chunks = chunkOf(nodes, CHUNK);
  const results = await Promise.all(chunks.map((chunk, i) => {
    const spec = rowSpec(chunk, i);
    return resolveDoubled(ctx, {
      round, kind, job: chunks.length > 1 ? `${kind}_chunk${i + 1}` : kind,
      body: spec.body, valid: new Set(chunk.map(n => n.id)), nameOf, evidenceOf: ev,
      groupKeys: ['groups'], itemSpecs: spec.itemSpecs ?? {}, extra: spec.extra,
    });
  }));
  const items = {};
  for (const k of itemKeys) items[k] = results.flatMap(r => r.merged[k] ?? []);
  const chunkGroups = results.map(r => r.merged.groups ?? []);
  const stats = { chunks: chunks.length, disputed: results.reduce((n, r) => n + r.disputed, 0), tiebreaks: results.filter(r => r.tiebreak).length };
  if (chunks.length === 1) return { groups: chunkGroups[0], items, stats };

  // ONE reconcile over the chunk results (not doubled)
  const rItems = [], grouped = new Set(), byId = new Map();
  chunkGroups.forEach((groups, i) => groups.forEach((gr, j) => {
    const id = `group_${i + 1}_${j + 1}`;
    rItems.push({ id, canonical: gr.canonical, members: gr.members, evidence: ev(gr.members[0]).evidence });
    byId.set(id, { canonical: gr.canonical, members: gr.members });
    gr.members.forEach(m => grouped.add(m));
  }));
  for (const n of nodes) if (!grouped.has(n.id)) { rItems.push({ id: n.id, name: n.name, evidence: ev(n.id).evidence }); byId.set(n.id, { canonical: n.name, members: [n.id] }); }
  const candidates = candidatesOf(rItems.map(it => ({ id: it.id, name: it.canonical ?? it.name, time_points: uniq((it.members ?? [it.id]).flatMap(m => g.nodes.get(m)?.time_points ?? [])) })));
  const decision = await callBinding(ctx, { round, kind, job: `${kind}_reconcile`, variant: 'reconcile', body: { items: rItems, candidates } });
  const joins = normGroups(decision?.groups, new Set(byId.keys()), id => byId.get(id)?.canonical ?? id);
  const joinedItems = new Set(joins.flatMap(j => j.members));
  const groups = [];
  chunkGroups.forEach((list, i) => list.forEach((gr, j) => { if (!joinedItems.has(`group_${i + 1}_${j + 1}`)) groups.push(gr); }));
  for (const j of joins) {
    groups.push({
      canonical: longest(j.members.map(id => byId.get(id).canonical)),
      members: uniq(j.members.flatMap(id => byId.get(id).members)),
      evidence: j.evidence, ...(j.why ? { why: j.why } : {}),
    });
  }
  stats.reconciled = joins.length;
  return { groups, items, stats };
}

const kindRow = (ctx, g, ev, kind) => runChunkedRow(ctx, g, ev, {
  round: 1, kind, nodes: g.byKind(kind),
  rowSpec: chunk => ({ body: { nodes: chunk.map(n => ev(n.id)), candidates: candidatesOf(chunk) } }),
});

/** time_of_day: one call (doubled), changes expanded to one reading per time point, tie-break on disputed time points and nodes. */
async function todRow(ctx, g, ev) {
  const nodes = g.byKind('time_of_day');
  if (!g.tps.length) return { readings: new Map(), groups: [], stats: {} };
  const citing = new Map();
  for (const n of nodes) for (const t of n.time_points) if (!citing.has(t)) citing.set(t, n.name);
  const current = t => t.time_of_day ?? t.fields?.time_of_day ?? citing.get(t.id);
  const tpView = t => ({ id: t.id, text: t.text, ...(current(t) ? { time_of_day: current(t) } : {}) });
  const body = { time_points: g.tps.map(tpView), nodes: nodes.map(n => { const e = ev(n.id); return { node: n.id, name: n.name, appears_in: e.appears_in, first: e.first, last: e.last }; }) };
  const valid = new Set(nodes.map(n => n.id)), nameOf = id => g.nodes.get(id)?.name ?? id, tpIds = g.tps.map(t => t.id);
  const [A, B] = (await Promise.all(['a', 'b'].map(s => callBinding(ctx, { round: 1, kind: 'time_of_day', job: `time_of_day_${s}`, body })))).map(d =>
    d ? { readings: expandReadings(d.changes, tpIds), groups: normGroups(d.groups, valid, nameOf) } : null);
  if (!A && !B) return { readings: new Map(), groups: [], stats: { failed: true } };
  if (!A || !B) { const S = A ?? B; return { readings: S.readings, groups: S.groups, stats: { doubled: false } }; }

  const readings = new Map(), disputedTps = [];
  for (const id of tpIds) {
    const a = A.readings.get(id), b = B.readings.get(id);
    if (a === b) { if (a) readings.set(id, a); } else disputedTps.push(id);
  }
  const cg = compareGroups(A.groups, B.groups);
  let groups = cg.agreed;
  const stats = { disputed_time_points: disputedTps.length, disputed_nodes: cg.disputed.size, tiebreak: false };
  if (disputedTps.length || cg.disputed.size) {
    stats.tiebreak = true;
    const answer = S => ({
      readings: disputedTps.filter(id => S.readings.has(id)).map(id => ({ time_point: id, reading: S.readings.get(id) })),
      groups: S.groups.filter(gr => gr.members.some(id => cg.disputed.has(id))).map(({ canonical, members, evidence }) => ({ canonical, members, evidence })),
    });
    const decision = await callBinding(ctx, {
      round: 1, kind: 'time_of_day', job: 'time_of_day_tiebreak', variant: 'tiebreak',
      body: {
        disputed_time_points: disputedTps.map(id => tpView(g.tps[g.tpIdx.get(id)])),
        disputed_nodes: [...cg.disputed].map(id => ev(id)),
        answer_a: answer(A), answer_b: answer(B),
      },
    });
    if (decision) {
      const dset = new Set(disputedTps), agreedNodes = new Set(groups.flatMap(x => x.members));
      for (const r of Array.isArray(decision.readings) ? decision.readings : []) {
        const reading = normReading(r?.reading);
        if (reading && dset.has(r.time_point)) readings.set(r.time_point, reading);
      }
      groups = [...groups, ...normGroups(decision.groups, valid, nameOf).filter(x => !x.members.some(id => agreedNodes.has(id)))];
    }
  }
  return { readings, groups, stats };
}

// ---------------------------------------------------------------- writes
const factsFor = (map, node, fact) => { if (!map.has(node)) map.set(node, []); map.get(node).push(fact); };

/** Semantic facts for same_as groups: every member but the canonical points at the canonical. */
export function sameAsFacts(g, groups, map = new Map()) {
  for (const gr of groups) {
    const members = gr.members.filter(id => g.nodes.has(id));
    if (members.length < 2) continue;
    const target = pickCanonical({ ...gr, members }, g.nodes);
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
 * Sends notes lines (Map node id -> [line]) as level updates with fresh versions, in chunks. Only nodes that exist can carry a
 * line; the lines are counted in tally.notes_written.
 */
async function writeNotes(ctx, tally, lines) {
  if (!lines.size) return;
  const g = await readGraph(ctx);
  // a line the node already carries (e.g. the same owner text from an earlier loop) is not written twice
  const deferred = [...lines].filter(([id]) => g.nodes.has(id)).flatMap(([node, list]) => uniq(list).filter(line => !hasNote(g.nodes.get(node), line)).map(line => ({ node, line })));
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
  for (const [id, list] of facts) {
    const n = g.nodes.get(id);
    if (!n) continue;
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
 * Differently named personas are never linked (identity rule): such a member gets no link and a notes line on both nodes
 * (`Binding grouped with <name> (<id>); kept distinct: differently named persona`); it is counted in tally.identity, never skipped.
 */
async function writeCharacterGroups(ctx, tally, groups) {
  if (!groups.length) return;
  let g = await readGraph(ctx);
  const plan = [], fresh = [], conflicts = [], noteLines = new Map();
  const noteOn = (id, line) => { if (!noteLines.has(id)) noteLines.set(id, []); noteLines.get(id).push(line); };
  for (const gr of groups) {
    let members = gr.members.filter(id => g.nodes.get(id)?.kind === 'characters');
    const conflicting = members.filter(id => identityConflict(g.nodes.get(id).name, gr.canonical));
    let entry = null;
    if (conflicting.length) {
      members = members.filter(id => !conflicting.includes(id));
      tally.identity += conflicting.length;
      tally.reasons[IDENTITY_REASON] = (tally.reasons[IDENTITY_REASON] ?? 0) + conflicting.length;
    }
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
    if (conflicting.length) {
      const cn = normName(gr.canonical);
      const named = [...g.nodes.values()].filter(n => n.kind === 'characters' && normName(n.name) === cn && !conflicting.includes(n.id));
      conflicts.push({ canonical: gr.canonical, ids: conflicting, canonId: (named.find(n => gr.members.includes(n.id)) ?? named[0])?.id ?? null, entry });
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
  for (const c of conflicts) {
    const canonId = c.canonId ?? c.entry?.parent ?? null;
    for (const id of c.ids) {
      noteOn(id, identityNote('Binding', c.canonical, canonId));
      if (canonId) noteOn(canonId, identityNote('Binding', g.nodes.get(id)?.name ?? id, id));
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

// ---------------------------------------------------------------- round 1
async function runRound1(ctx) {
  const g = await readGraph(ctx);
  ctx.defs ??= await loadDefs();
  ctx.snap = makeSnap(ctx.defs, g);   // Tier 2 of every round 1 call (including tie-breaks and reconciles)
  const ev = makeEvidence(g);
  const out = {};
  const [chars, locs, props, tod] = await Promise.all([
    guard(ctx, 'characters', () => kindRow(ctx, g, ev, 'characters'), { groups: [], stats: { error: true } }),
    guard(ctx, 'locations', () => kindRow(ctx, g, ev, 'locations'), { groups: [], stats: { error: true } }),
    guard(ctx, 'props', () => kindRow(ctx, g, ev, 'props'), { groups: [], stats: { error: true } }),
    guard(ctx, 'time_of_day', () => todRow(ctx, g, ev), { readings: new Map(), groups: [], stats: { error: true } }),
  ]);
  if (ctx.signal?.aborted) return out;
  const brief = groups => groups.map(({ canonical, members }) => ({ canonical, members }));

  let t = newTally('binding_1_characters');
  await guard(ctx, 'write characters', () => writeCharacterGroups(ctx, t, chars.groups));
  await recordWrite(ctx, 1, 'characters', t, { groups: brief(chars.groups), stats: chars.stats });
  out.characters = { groups: chars.groups.length, written: t.written, rejected: t.rejected, stats: chars.stats };

  for (const [kind, row] of [['locations', locs], ['props', props]]) {
    t = newTally(`binding_1_${kind}`);
    await guard(ctx, 'write ' + kind, () => writeFacts(ctx, t, gg => sameAsFacts(gg, row.groups)));
    await recordWrite(ctx, 1, kind, t, { groups: brief(row.groups), stats: row.stats });
    out[kind] = { groups: row.groups.length, written: t.written, rejected: t.rejected, stats: row.stats };
  }

  t = newTally('binding_1_time_of_day');
  const entries = [...tod.readings].map(([time_point, time_of_day]) => ({ time_point, time_of_day }));
  await guard(ctx, 'write time_point', async () => {
    for (const part of chunkOf(entries, TOD_CHUNK)) await send(ctx, t, { time_point: part });
  });
  await guard(ctx, 'write time_of_day', () => writeFacts(ctx, t, gg => sameAsFacts(gg, tod.groups)));
  await recordWrite(ctx, 1, 'time_of_day', t, { readings: entries.length, groups: brief(tod.groups), stats: tod.stats });
  out.time_of_day = { readings: entries.length, groups: tod.groups.length, written: t.written, rejected: t.rejected, stats: tod.stats };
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
    if (!rosterSet.has(e.node)) continue;
    for (const id of uniq([e.node, ...e.ids])) {
      const k = normName(g.nodes.get(id)?.name);
      if (!k) continue;
      if (!byName.has(k)) byName.set(k, new Set());
      byName.get(k).add(e.node);
    }
  }
  const resolve = raw => {
    if (typeof raw !== 'string' || !raw.trim()) return { reason: 'not_a_string' };
    if (g.nodes.has(raw)) { const c = canon(raw); return rosterSet.has(c) ? { id: c } : { reason: 'not_in_roster' }; }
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

/**
 * Dialogue / action: stretches of 40 time points, doubled + tie-break per stretch. Returns facts, counts and the nodes whose owner
 * went to notes as text (noted). loop 2 (directive 54): only the nodes in `focus`; a line that already has a speaker keeps it and
 * a different speaker is written as text.
 */
async function stretchRow(ctx, g, ev, canon, cfg, { loop = 1, focus = null } = {}) {
  const nodes = g.byKind(cfg.kind).filter(n => !focus || focus.has(n.id));
  const facts = new Map(), noted = new Set(), stats = { stretches: 0, disputed: 0, unresolved: 0, noted: 0, lines: 0, inherited: 0, noted_by_reason: {} };   // unresolved stays 0: an owner that does not resolve is written as text (noted)
  if (!nodes.length) return { facts, stats, noted };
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
      round: 2, kind: cfg.kind, job: `${cfg.kind}_${k + 1}${loop > 1 ? `_loop${loop}` : ''}`,
      body: { source, [cfg.bodyKey]: inside.map(n => ({ node: n.id, text: n.name, at: atOf(n) })), [cfg.rosterKey]: roster },
      valid: new Set(inside.map(n => n.id)), nameOf,
      evidenceOf: id => { const n = g.nodes.get(id); return { node: id, text: n.name, at: atOf(n), source: atOf(n).map(t => ({ id: t, text: g.tps[g.tpIdx.get(t)].text })) }; },
      groupKeys: ['continuations'], itemSpecs: { [cfg.itemKey]: sig }, extra: { [cfg.rosterKey]: roster },
    });
    return { res, owners };
  }));
  const taken = new Map(), seenSame = new Set();
  if (loop > 1) for (const s of g.semantic) if (s.relation === 'spoken_by' && g.nodes.has(s.target)) taken.set(`${s.node}|spoken_by`, canon(s.target));
  for (const { res, owners } of results) {
    stats.stretches++; stats.disputed += res.disputed;
    for (const e of res.merged[cfg.itemKey] ?? []) {
      for (const f of cfg.facts(e, owners, why => { stats.noted++; noted.add(e.node); const r = why || 'unknown'; stats.noted_by_reason[r] = (stats.noted_by_reason[r] ?? 0) + 1; })) {
        const textOnly = f.text_only !== undefined;
        const slot = textOnly ? `${e.node}|text|${f.relation}|${f.text_only}` : f.relation === 'spoken_by' ? `${e.node}|spoken_by` : `${e.node}|${f.relation}|${f.target}`;
        if (taken.has(slot)) {
          // the same fact again is a no-op; a different speaker for a line that has one is kept as text, not dropped
          if (!textOnly && f.relation === 'spoken_by' && taken.get(slot) !== f.target) { factsFor(facts, e.node, { relation: 'spoken_by', text_only: nameOf(f.target) }); stats.lines++; noted.add(e.node); }
          continue;
        }
        taken.set(slot, f.target); stats.lines++;
        factsFor(facts, e.node, f);
      }
    }
    for (const c of res.merged.continuations ?? []) {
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
  return { facts, stats, noted };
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

/** Wardrobe: chunked like round 1, doubled; worn_by (level) per node, groups (same_as) after. loop 2: only the nodes in `focus`. */
async function wardrobeRow(ctx, g, ev, canon, { focus = null } = {}) {
  const nodes = g.byKind('wardrobe').filter(n => !focus || focus.has(n.id));
  const noted = new Set();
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
  for (const e of res.items?.wardrobe ?? []) {   // no items when the row has no node (loop 2 with nothing left to bind)
    const n = g.nodes.get(e.node), r = rosters.get(e.node);
    if (!n || !r) continue;
    const raw = Array.isArray(e.worn_by) ? e.worn_by : [];
    const ok = r.owners(raw);
    const notes = [];
    for (const id of raw) if (!r.owners([id]).length) { stats.noted++; noted.add(n.id); const why = r.owners.why(id) || 'unknown'; stats.noted_by_reason[why] = (stats.noted_by_reason[why] ?? 0) + 1; notes.push(`worn_by: ${typeof id === 'string' ? id : JSON.stringify(id)}`); }
    const merged = uniq([...worn(n), ...ok]);
    if (merged.length > worn(n).length || notes.length) updates.push({ node: n.id, ...(merged.length > worn(n).length ? { worn_by: merged } : {}), ...(notes.length ? { notes: notes.join('\n') } : {}) });
  }
  return { updates, groups: res.groups, stats: { ...res.stats, ...stats }, noted };
}

/**
 * Round 2 nodes still to bind in loop 2 (directive 54), from a fresh graph: dialogue without a spoken_by link, action without a
 * done_by link, wardrobe without a wearer, plus every node whose owner loop 1 wrote as text (noted).
 */
export function round2Focus(g, noted = {}) {
  const linked = rel => new Set(g.semantic.filter(s => s.relation === rel && g.nodes.has(s.target)).map(s => s.node));
  const spoken = linked('spoken_by'), done = linked('done_by'), wornRel = linked('worn_by');
  const pick = (kind, owned) => new Set(g.byKind(kind).filter(n => !owned(n) || noted[kind]?.has(n.id)).map(n => n.id));
  return {
    dialogue: pick('dialogue', n => spoken.has(n.id)), action: pick('action', n => done.has(n.id)),
    wardrobe: pick('wardrobe', n => worn(n).length > 0 || wornRel.has(n.id)),
  };
}

/** One Round 2 loop. loop 1 binds every dialogue / action / wardrobe node; loop 2 only the nodes in focus (round2Focus). */
async function runRound2(ctx, { loop = 1, focus = null } = {}) {
  const g = await readGraph(ctx);
  ctx.defs ??= await loadDefs();
  ctx.snap = makeSnap(ctx.defs, g);   // Tier 2 of every round 2 call (including tie-breaks and reconciles)
  const ev = makeEvidence(g), canon = canonicalMap(g);
  const none = () => ({ facts: new Map(), stats: { error: true }, noted: new Set() });
  const [dlg, act, ward] = await Promise.all([
    guard(ctx, 'dialogue', () => stretchRow(ctx, g, ev, canon, DIALOGUE, { loop, focus: focus?.dialogue }), none()),
    guard(ctx, 'action', () => stretchRow(ctx, g, ev, canon, ACTION, { loop, focus: focus?.action }), none()),
    guard(ctx, 'wardrobe', () => wardrobeRow(ctx, g, ev, canon, { focus: focus?.wardrobe }), { updates: [], groups: [], stats: { error: true }, noted: new Set() }),
  ]);
  const sfx = loop > 1 ? `_loop${loop}` : '';
  const out = { loop, noted: { dialogue: dlg.noted, action: act.noted, wardrobe: ward.noted }, ...(focus ? { focus: Object.fromEntries(Object.entries(focus).map(([k, v]) => [k, v.size])) } : {}) };
  if (ctx.signal?.aborted) return out;

  // level updates first (a level update must land in an earlier call than the semantic facts of the same node)
  let t = newTally(`binding_2_levels${sfx}`);
  await guard(ctx, 'write worn_by', async () => {
    const fresh = await readGraph(ctx);
    const entries = ward.updates.filter(u => fresh.nodes.has(u.node)).map(u => {
      const n = fresh.nodes.get(u.node), notes = (u.notes ?? '').split(NL).filter(line => line && !hasNote(n, line)).join(NL);
      return { node: u.node, expected_version: n.version, ...(u.worn_by ? { worn_by: u.worn_by } : {}), ...(notes ? { notes } : {}) };
    }).filter(e => e.worn_by || e.notes);
    const read = { sc: fresh.raw };
    for (const part of chunkOf(entries, WRITE_CHUNK)) await send(ctx, t, { wardrobe: part }, read);
  });
  t.notes_written += ward.updates.filter(u => u.notes).reduce((n, u) => n + u.notes.split('\n').length, 0);
  await recordWrite(ctx, 2, `levels${sfx}`, t, { loop, worn_by: ward.updates.length });
  out.levels = { worn_by: ward.updates.length, written: t.written, rejected: t.rejected };

  // then semantic facts from a fresh read (new versions)
  t = newTally(`binding_2_semantic${sfx}`);
  t.unresolved = 0;   // nothing is dropped: an owner that does not resolve is written as notes text (stats.noted)
  await guard(ctx, 'write semantic', () => writeFacts(ctx, t, gg => {
    const all = new Map();
    for (const m of [dlg.facts, act.facts]) for (const [id, list] of m) for (const f of list) factsFor(all, id, f);
    return sameAsFacts(gg, ward.groups, all);
  }));
  await recordWrite(ctx, 2, `semantic${sfx}`, t, { loop, dialogue: dlg.stats, action: act.stats, wardrobe: ward.stats });
  out.semantic = { written: t.written, rejected: t.rejected, unresolved: t.unresolved, notes_written: t.notes_written, dialogue: dlg.stats, action: act.stats, wardrobe: ward.stats };
  return out;
}

// ---------------------------------------------------------------- entry
/**
 * ctx = {client, project, ask, config, record, report, signal}. Returns {round1, refine, round2, round2_loops, mvg_ms}.
 * Order (directive 54 / AMEND 5b): Round 1 -> Round 1 loops (studio/skill/refine.mjs: characters + locations; config.refinePasses
 * = max, default 3, 0 = off; config.refineMinPasses = min, default 1; a loop that adds no link ends them) -> Round 2 loops
 * (config.round2Loops, default 2: loop 2 re-reads the graph and binds only what is still without an owner or was noted in loop 1)
 * -> 'binding_loops_done' -> the MVG marker ('mvg'). Every loop emits one 'binding_loop' record (refine.mjs emitLoop). No cost.
 */
export async function runBinding(input) {
  const ctx = { ...input, mode: 'binding', record: input.record ?? (async () => {}), report: input.report ?? (() => {}) };
  const maxR1 = Math.max(0, Math.floor(Number(ctx.config?.refinePasses ?? 3) || 0));
  const minR1 = Math.max(1, Math.floor(Number(ctx.config?.refineMinPasses ?? 1) || 1));
  const r2Loops = Math.max(1, Math.floor(Number(ctx.config?.round2Loops ?? 2) || 2));
  const R = await import('./refine.mjs');
  const t0 = Date.now();
  const round1 = await runRound1(ctx);
  const t1 = Date.now();
  if (ctx.signal?.aborted) return { round1, refine: null, round2: null, round2_loops: [], mvg_ms: null };
  const refine = maxR1 ? await guard(ctx, 'refine', () => R.runRefine(ctx, { maxPasses: maxR1, minPasses: Math.min(minR1, maxR1) }), { error: true }) : null;
  const t2 = Date.now();
  let prev = refine?.counts ?? await guard(ctx, 'loop counts', async () => R.loopCounts(await readGraph(ctx)), null);
  const round2_loops = [];
  let noted = null, last = null;
  for (let loop = 1; loop <= r2Loops; loop++) {
    if (ctx.signal?.aborted) break;
    const ts = Date.now();
    const focus = loop > 1 ? round2Focus(await readGraph(ctx), noted ?? {}) : null;
    const out = await runRound2(ctx, { loop, focus });
    round2_loops.push(out);
    noted = out.noted;
    const label = loop === 1 ? 'Binding Round 2 loop 1 (dialogue, action, wardrobe owners)' : `Binding Round 2 loop ${loop} (still without an owner or noted in loop ${loop - 1})`;
    const emitted = await guard(ctx, 'loop record', () => R.emitLoop(ctx, { loop: `R2.${loop}`, round: 2, pass: loop, label, before: prev, wall_ms: Date.now() - ts, extra: out.focus ? { focus: out.focus } : {} }), null);
    if (emitted) { prev = emitted.counts; last = emitted.row; }
  }
  const t3 = Date.now();
  const final = last ?? refine?.rows?.at(-1) ?? null;
  const done = {
    project: ctx.project, r1_loops: refine?.loops ?? 0, r1_stop: refine?.stop ?? (maxR1 ? 'error' : 'off'), r2_loops: round2_loops.length,
    marked: refine?.marked ?? 0, unresolved_extras: final?.unresolved_extras ?? [], unresolved_locations: final?.unresolved_locations ?? [], at: new Date().toISOString(),
  };
  ctx.report({ type: 'binding_loops_done', ...done });
  await ctx.record({ kind: 'binding_loops_done', ...done });
  const mvg = { ms_round1: t1 - t0, ms_r1_loops: t2 - t1, ms_round2: t3 - t2, ms_total: t3 - t0, r1_loops: done.r1_loops, r2_loops: done.r2_loops };
  ctx.report({ type: 'mvg', project: ctx.project, ...mvg });
  await ctx.record({ kind: 'mvg', project: ctx.project, ...mvg });
  return { round1, refine, round2: round2_loops[0] ?? null, round2_loops, mvg_ms: mvg.ms_total };
}

// Internals shared with the refinement passes (studio/skill/refine.mjs).
export { readGraph, callBinding, makeSnap, writeCharacterGroups, writeFacts, writeNotes, send, newTally, recordWrite, guard, chunkOf, uniq };
