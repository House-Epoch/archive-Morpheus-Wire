// Graph Binding (Stage 2 of the pregraph): Binding v2 "Clean Gold" (2026-10-25; EXP-004 + EXP-008, proven on test five).
// Round 1 binds identities inside a kind (characters, locations, time of day): names first (code merges, checked by one
// agent call), then one whole-list call per kind (places carry the code's evidence and read the source for at most two
// rounds), with the mention calls in the same wave. Props are not bound: they keep the Time Graph's nodes and links.
// Round 2 binds the nodes that point at identities (dialogue, action, wardrobe). Every model call is a DIRECT call, one per
// row or chunk; two full passes (R1 -> R2 -> R1 -> R2) are the check. Everything is written through story_atom_change. Nothing is ever retired, deleted, renamed or split: identities are expressed as born_from (characters) and
// same_as (every other kind), owners as spoken_by / done_by / involves / worn_by.
import { contextBlock } from './context-block.mjs';
import { answerOf } from '../pregraph.mjs';
import {
  loadDefs, schemaBlock, rosterBlock, tieredCall, usageFields, S, idField, newVsReused, nameKey, loadPrompt, tier1Text,
  identityConflict, identityNote, IDENTITY_REASON, prepareWrite, sendDeferredNotes, deferredForms, ENUM_BUDGET, castMention, cacheKey,
} from './schema.mjs';
// mentions.mjs imports this module too (a cycle with no top-level use on either side): mentionClass judges a name as a mention or a place
import { mentionClass as mentionClassOf } from './mentions.mjs';
import { bestName, bestMember, shortFormGroups, nameTier } from './names.mjs';
import { surnameMerges, placeMerges, joinMerges } from './merge-rules.mjs';
import { headingOnly, smallestFirst } from './places.mjs';
import { SLICE_TOOL, fullListBlock, toolLoop } from './slice-tool.mjs';
import { efficiencyLine, BINDING_ROOM, MICRO_ROOM } from './schema.mjs';

export const CHUNK = 60;            // nodes per round 1 / wardrobe call
export const STRETCH = 12;          // time points per dialogue / action call
export const ROSTER_PAD = 2;        // time points of roster context around a stretch
export const WRITE_CHUNK = 150;     // semantic entries per story_atom_change
export const TOD_CHUNK = 200;       // time point writes per story_atom_change
export const EVIDENCE_WORDS = 150;  // word budget of one node's evidence (about 200 tokens)
export const SLICE_LOG_CAP = 50;    // read_slices arguments kept on one model row
// round 1 kinds sent as ONE call holding the whole list (never chunked); the model reads the source through read_slices
const FULL_LIST_KINDS = new Set(['characters', 'locations']);
export const READINGS = ['dawn', 'morning', 'midday', 'afternoon', 'late_afternoon', 'dusk', 'evening', 'night'];
// Add Source (directive 62): with ctx.scope (a Set of time point ids) Binding works on those time points only. The rest of the
// graph stays as read-only context (candidates, rosters, identities); groups, readings, stretches and mentions outside it are not written.
const inScope = (ctx, id) => !ctx.scope || ctx.scope.has(id);
const scopedTps = (ctx, g) => g.tps.filter(t => inScope(ctx, t.id));
const touchesScope = (ctx, g, id) => !ctx.scope || (g.nodes.get(id)?.time_points ?? []).some(t => ctx.scope.has(t));
const scopedGroups = (ctx, g, groups) => ctx.scope ? groups.filter(gr => gr.members.some(m => touchesScope(ctx, g, m))) : groups;
const ATTEMPTS = 3;
const STOP = new Set(['the', 'a', 'an', 'of', 'int', 'ext', 'day', 'night', 'continuous', 'v', 'o', 's', 'cont', 'd']);
const ONE = { characters: 'person', locations: 'place', wardrobe: 'outfit' };

// ---------------------------------------------------------------- call types, schema options, answer forms
// callType = binding_<kind> | binding_reconcile_wardrobe (joins the wardrobe chunks; characters and locations are one whole-list call)
// | binding_mentions_<kind> (Round 1 mention calls, directive 53 / OVERRIDE 8: characters, locations; studio/skill/mentions.mjs)
// | binding_mergecheck_<kind> (EXP-004: the agents' check of the code merges before Round 1: characters, locations).
const BASE_KINDS = ['characters', 'locations', 'time_of_day', 'dialogue', 'action', 'wardrobe'];
const RECONCILE_KINDS = ['wardrobe'];
const SCHEMA_OPTS = {
  characters: { kinds: ['characters'], relations: [] },
  locations: { kinds: ['locations'], relations: ['same_as'] },
  time_of_day: { kinds: ['time_of_day'], relations: ['same_as'], timePoint: true },
  dialogue: { kinds: ['dialogue', 'characters'], relations: ['spoken_by', 'same_as'] },
  action: { kinds: ['action', 'characters', 'props', 'locations'], relations: ['done_by', 'involves', 'same_as'] },
  wardrobe: { kinds: ['wardrobe', 'characters'], relations: ['same_as'] },
};
// Round 1 mention calls (directive 53 / OVERRIDE 8): pronouns and vague mentions resolved per time point (refers_to), in the Round 1 wave.
export const MENTION_KINDS = ['characters', 'locations'];
export const MERGECHECK_KINDS = ['characters', 'locations'];
const MENTION_SCHEMA = {
  characters: { kinds: ['characters'], relations: ['refers_to'] },
  locations: { kinds: ['locations'], relations: ['refers_to'] },
};
// Directive 59: the place a location sits inside (the parent field), from the Round 1 location grouping and mention calls.
export const PARENT_DESC = 'the place this one sits physically inside: the id of an existing location, or the exact name of a new place the time point text names; null when the text does not show it, and null when this mention is itself a named place';
const OWNER_KINDS = { dialogue: ['characters'], action: ['characters', 'props', 'locations'], wardrobe: ['characters'] };
const fill = (text, vars) => text.replace(/\{\{(\w+)\}\}/g, (whole, k) => (k in vars ? vars[k] : whole));
const parseCallType = callType => {
  const m = /^binding_(?:(reconcile|mentions|mergecheck)_)?(.+)$/.exec(callType);
  if (!m || !SCHEMA_OPTS[m[2]] || (m[1] === 'mentions' && !MENTION_SCHEMA[m[2]]) || (m[1] === 'reconcile' && !RECONCILE_KINDS.includes(m[2])) || (m[1] === 'mergecheck' && !MERGECHECK_KINDS.includes(m[2]))) throw new Error('unknown binding call type ' + callType);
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
  if (variant === 'mergecheck') return S.obj({
    splits: S.arr(S.obj({ node: own(), evidence: S.str('the exact source words that show this member is a different one'), why: S.str('one short line') }),
      'SPLITS: one entry per member that is not the same as the rest of its merge; [] when every merge holds'),
  });
  if (variant === 'mentions') return S.obj({
    mentions: S.arr(S.obj({
      node: S.str('the mention id (node) from the input'), time_point: tp('time point id of this mention'),
      refers_to: id([kind], `named ${kind} id the text shows this mention is; null when the text does not show it`, true),
      evidence: S.str('the exact source words that show it; empty when unresolved'),
      status: S.enum(['resolved', 'unresolved'], 'resolved only with evidence'),
      ...(kind === 'characters' ? { in_scene: S.bool('true when this person is physically in this moment; false when only talked about, remembered or unresolved') } : {}),
      ...(kind === 'locations' ? { parent: S.nstr(PARENT_DESC), parent_evidence: S.str('the exact source words that show this mention sits inside that parent, or the name part (name_evidence) when the parent is one of its name matches; empty when none') } : {}),
    })),
  });
  switch (kind) {
    case 'locations': return S.obj({ groups: groups(), parents: S.arr(parentItem(), 'PARENTS: one entry per location that sits inside another place; [] when none') });
    // personas: two characters that are one person under different names (a persona and its alias); a link, never a group
    case 'characters': return S.obj({
      groups: groups(),
      personas: S.arr(S.obj({ a: own(), b: own(), evidence: S.str('the exact source words that show the two names are one person in two personas; empty when none') })),
    });
    case 'time_of_day': {
      const reading = () => S.enum(defs.timeOfDay, 'time of day reading');
      return S.obj({ changes: S.arr(S.obj({ from: tp('time point id where this reading starts'), reading: reading(), evidence: S.str('the exact source words that signal it') })), groups: groups(false) });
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
    cache.set(callType, tier1Text({ schema: schemaBlock(defs, variant === 'mentions' ? MENTION_SCHEMA[kind] : SCHEMA_OPTS[kind]), prompt: prompt + '\n\n' + efficiencyLine(BINDING_ROOM), format: answerFormat(defs, callType, null) }));
  }
  return cache.get(callType);
}

const callTypesOf = () => [
  ...BASE_KINDS.map(kind => `binding_${kind}`),
  ...RECONCILE_KINDS.map(kind => `binding_reconcile_${kind}`),
  ...MENTION_KINDS.map(kind => `binding_mentions_${kind}`),
  ...MERGECHECK_KINDS.map(kind => `binding_mergecheck_${kind}`),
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
const SNAP_ROSTER_KINDS = Object.freeze(['characters', 'locations', 'props', 'wardrobe', 'time_of_day']);
function makeSnap(defs, g, { kinds = null } = {}) {
  const nodes = [...g.nodes.values()].filter(n => !kinds || kinds.includes(n.kind)).map(({ id, kind, name }) => ({ id, kind, name }));
  const byKind = new Map();
  for (const n of nodes) { if (!byKind.has(n.kind)) byKind.set(n.kind, []); byKind.get(n.kind).push(n.id); }
  const formats = new Map();
  const snap = {
    tier2: rosterBlock(nodes, { canonOf: canonicalMap(g), defs, kinds: kinds ?? SNAP_ROSTER_KINDS }),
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
      // the model's canonical is one candidate among the member names: a description never wins over a name
      canonical: String(bestName([typeof g.canonical === 'string' ? g.canonical : '', ...members.map(nameOf)]) ?? '').trim(),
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

/** The node that carries the identity: the member whose normName equals the canonical name, else the strongest name (names.mjs bestMember). */
export function pickCanonical(group, nodes) {
  const cn = normName(group.canonical);
  const hit = group.members.find(id => normName(nodes.get(id)?.name) === cn);
  if (hit) return hit;
  return bestMember(group.members, id => nodes.get(id)?.name, id => nodes.get(id)?.time_points?.length ?? 0) ?? group.members[0];
}

/** The member names and their time point counts (bestName input): one count per name. */
const namesOf = (nodes, ids) => {
  const names = ids.map(id => nodes.get(id)?.name ?? id);
  const counts = new Map(ids.map(id => [nodes.get(id)?.name ?? id, nodes.get(id)?.time_points?.length ?? 0]));
  return { names, counts };
};

/**
 * Personas (answer `personas: [{a, b}]`): two different ids, each pair once. A persona pair is a link, never a group.
 * Returns [{a, b}] restricted to the valid ids.
 */
export function normPersonas(list, valid) {
  const seen = new Set(), out = [];
  for (const p of Array.isArray(list) ? list : []) {
    if (!p || typeof p !== 'object' || typeof p.a !== 'string' || typeof p.b !== 'string') continue;
    if (p.a === p.b || !valid.has(p.a) || !valid.has(p.b)) continue;
    const key = [p.a, p.b].sort().join('\u0001');
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ a: p.a, b: p.b });
  }
  return out;
}

/** Groups with a persona pair split: the second persona leaves the group; a group left with one member is dropped. */
export function splitPersonas(groups, personas) {
  let out = groups;
  for (const { a, b } of personas) {
    out = out.flatMap(gr => {
      if (!gr.members.includes(a) || !gr.members.includes(b)) return [gr];
      const members = gr.members.filter(id => id !== b);
      return members.length >= 2 ? [{ ...gr, members }] : [];
    });
  }
  return out;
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
  const flowAt = new Map();
  for (const n of sc?.nodes ?? []) {
    const m = /^(time_point_\d+) notes$/.exec(String(n?.name ?? ''));
    if (!m) continue;
    const text = String(n.fields?.notes ?? n.notes ?? '');
    const flow = /^scene_flow: (.+)$/m.exec(text)?.[1]?.trim(), beat = /^beat: (.+)$/m.exec(text)?.[1]?.trim();
    if (flow || beat) flowAt.set(m[1], { flow, beat });
  }
  const tps = [...(sc?.time_points ?? [])].sort((a, b) => a.order - b.order).map(t => {
    const fl = flowAt.get(t.id);
    if (!fl) return t;
    return {
      ...t,
      ...(t.scene_flow === undefined && fl.flow ? { scene_flow: fl.flow } : {}),
      ...(t.beat === undefined && fl.beat ? { beat: fl.beat } : {}),
    };
  });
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
 * variant: '' | 'reconcile' | 'mentions' | 'mergecheck'. Tier 1 = schema + instructions + answer form (static per call type), Tier 2 = the round's
 * snapshot roster (ctx.snap), Tier 3 = the call's body. The model row carries the cost fields of the LAST attempt (call_type,
 * response_format, cache_key, tier1_hash, tier2_hash); cached_tokens / uncached_tokens are summed over all attempts.
 */
async function callBinding(ctx, { round, kind, job, variant = '', body, snap: given = null, tools = null, listNodes = [] }) {
  const { config, ask, record, project, signal, context = null } = ctx;
  const defs = ctx.defs ??= await loadDefs();
  const snap = given ?? (ctx.snap ??= makeSnap(defs, indexGraph({})));
  const callType = variant ? `binding_${variant}_${kind}` : `binding_${kind}`;
  const tier1 = tier1For(defs, callType), tier2 = snap.tier2, format = snap.format(callType);
  // tools (the indexed graph): the whole list is the body and the source is read through read_slices, not sent in the body
  const tier3 = tools
    ? contextBlock(context) + fullListBlock(tools, listNodes) + listEvidence(kind, body) + '\n\nCANDIDATES (hints only): ' + JSON.stringify(body?.candidates ?? [])
    : (ctx.bucketGraph && listNodes.length)
      ? contextBlock(context) + fullListBlock(ctx.bucketGraph, listNodes) + '\n\nEVIDENCE (verbatim time-point slices loaded for each listed node; decide directly from this evidence):\n' + JSON.stringify(body?.nodes ?? []) + '\n\nCANDIDATES (hints only): ' + JSON.stringify(body?.candidates ?? [])
      : contextBlock(context) + JSON.stringify(body);
  const effort = config.bindingEffort ?? config.repairEffort ?? 'low';
  const started = new Date(), t0 = Date.now();
  let attempts = 0, input = 0, output = 0, reasoning = 0, cached = 0, uncached = 0, text = '', decision = null, outcome = 'unparsed';
  let fields = usageFields(null, callType, tier1, tier2);
  let toolRounds = 0;
  const readSlices = [];
  for (let i = 0; i < ATTEMPTS && !signal?.aborted; i++) {
    attempts++;
    let res;
    try {
      if (tools) {
        const loop = await toolLoop(ask, {
          callType, tier1, tier2, tier3, format, model: config.repairModel, effort, maxTokens: config.repairMaxTokens, signal, config, g: tools, maxRounds: toolRoundsOf(kind),
          onTool: ({ name, args }) => { if (name === 'read_slices' && readSlices.length < SLICE_LOG_CAP) readSlices.push(args); },
        });
        toolRounds += loop.rounds;
        res = { out: loop, fields: usageFields({ ...loop, cache_key: cacheKey(callType, tier1, tier2) }, callType, tier1, tier2) };
      } else res = await tieredCall(ask, { callType, tier1, tier2, tier3, format, model: config.repairModel, effort, maxTokens: config.repairMaxTokens, signal, config });
    } catch (e) {
      // The provider layer (governor.mjs) already retried what may be retried; a build abort ends Binding.
      if (e?.buildAbort) throw e;
      outcome = 'failed';
      break;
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
    ...(tools ? { tool_calls: toolRounds, read_slices: readSlices } : {}),
    started_at: started.toISOString(), ended_at: new Date().toISOString(),
  });
  return decision;
}

/**
 * EXP-008: the places whole-list call also carries the evidence the code builds for every place (rowSpec's body.nodes:
 * locationEvidence); the model reads source only for what that evidence does not settle. Characters get the list alone.
 */
function listEvidence(kind, body) {
  if (kind !== 'locations' || !Array.isArray(body?.nodes) || !body.nodes.length) return '';   // places only (Nik: places are the problem)
  return '\n\nEVIDENCE (loaded by the code, one entry per listed node: the verbatim source around its moments, its name evidence, the places and characters present, and a wider window where no other place is named). Decide from this evidence; call read_slices only for a node it does not settle.\n'
    + JSON.stringify(body.nodes);
}
/** EXP-008: read_slices rounds of a whole-list call: places 2 (their evidence is already in the body), characters 8. */
// No read-round cap (Nik 2026-11-02): the model reads until it can answer; the read_slices description says to read narrowly.
const toolRoundsOf = () => Infinity;

async function guard(ctx, label, fn, fallback) {
  try { return await fn(); } catch (error) {
    if (error?.buildAbort) throw error;
    await ctx.record({ kind: 'binding_error', mode: 'binding', project: ctx.project, label, error: String(error.message).slice(0, 600) });
    return fallback;
  }
}

// ---------------------------------------------------------------- one call per row or chunk
// Nik (FINAL): one call per row or chunk; the second full pass is the check (config.bindingPasses / BINDING_PASSES).
const passesOf = ctx => Math.max(1, Math.floor(Number(ctx.config?.bindingPasses ?? 2)) || 2);
/**
 * One binding call, its answer normalised to the row's ids.
 * o: {round, kind, job, body, valid:Set, nameOf, groupKeys:[], itemKeys:[], personas, tools, listNodes}
 * Returns {merged: {<groupKey>: [...], <itemKey>: [...], personas?}, raw: {<itemKey>: [...]}, failed?}.
 */
async function resolveOnce(ctx, o) {
  const groupKeys = o.groupKeys ?? [], itemKeys = o.itemKeys ?? [];
  const d = await callBinding(ctx, { round: o.round, kind: o.kind, job: o.job, body: o.body, tools: o.tools ?? null, listNodes: o.listNodes ?? [] });
  const a = d ?? {};
  const merged = {
    ...Object.fromEntries(groupKeys.map(k => [k, normGroups(a[k], o.valid, o.nameOf)])),
    ...Object.fromEntries(itemKeys.map(k => [k, [...normItems(a[k], o.valid).values()]])),
    ...(o.personas ? { personas: normPersonas(a.personas, o.valid) } : {}),
  };
  // the answer's entries for the item keys (directive 59: every parent candidate counts as a vote)
  const raw = Object.fromEntries(itemKeys.map(k => [k, merged[k]]));
  return d ? { merged, raw } : { merged, raw, failed: true };
}

// ---------------------------------------------------------------- round 1: inverted collision bucketing & identity groups per kind
export const COLLISION_BUCKET_MAX = 18;
const GENERIC_LOC_TOKENS = new Set([
  'room', 'chamber', 'area', 'station', 'center', 'facility', 'house', 'home', 'building',
  'district', 'site', 'base', 'field', 'office', 'lab', 'laboratory', 'door', 'front',
  'living', 'main', 'central', 'space', 'training',
]);

/**
 * Inverted Collision Bucketing (PLAN-010): partitions Round 1 characters or locations into small, self-contained
 * collision-closed buckets (<= maxBucket nodes) so every bucket runs in parallel at effort low with inline verbatim
 * time-point evidence (tools: null, zero multi-round read_slices tool loops).
 * - Characters: Inverted Lexical Token Index + Prefix/Substring/Co-Present Candidates, packed in story order.
 * - Locations: Dual-Axis Inverted Index:
 *   (1) Specific facility tokens + slash/possessive nameEvidenceOf,
 *   (2) Spatial-Temporal Scene-Window co-presence (sub-places and scene-local locations join their active upstream/co-present container),
 *   (3) Generic lexical candidate collisions, packed smallest-first in story order.
 */
export function buildCollisionBuckets(g, kind, nodes, maxBucket = COLLISION_BUCKET_MAX) {
  if (nodes.length <= maxBucket) return [kind === 'locations' ? smallestFirst(nodes) : nodes];
  const byId = new Map(nodes.map(n => [n.id, n]));
  const parent = new Map(nodes.map(n => [n.id, n.id]));
  const sz = new Map(nodes.map(n => [n.id, 1]));
  const find = x => { while (parent.get(x) !== x) { parent.set(x, parent.get(parent.get(x))); x = parent.get(x); } return x; };
  const union = (a, b, cap = maxBucket) => {
    if (!byId.has(a) || !byId.has(b)) return false;
    const ra = find(a), rb = find(b);
    if (ra === rb) return true;
    if ((sz.get(ra) + sz.get(rb)) > cap) return false;
    parent.set(rb, ra);
    sz.set(ra, sz.get(ra) + sz.get(rb));
    return true;
  };

  if (kind === 'locations') {
    const bySpecToken = new Map();
    for (const n of nodes) {
      for (const ev of nameEvidenceOf(g, n.id)) if (byId.has(ev.id)) union(n.id, ev.id);
      const toks = nameTokens(canonicalKey(n.name)).filter(t => !GENERIC_LOC_TOKENS.has(t));
      for (const t of new Set(toks)) { if (!bySpecToken.has(t)) bySpecToken.set(t, []); bySpecToken.get(t).push(n.id); }
    }
    for (const ids of bySpecToken.values()) {
      if (ids.length >= 2) for (let i = 1; i < ids.length; i++) union(ids[0], ids[i]);
    }
    const containers = nodes.filter(n => !isSubPlaceName(n.name));
    for (const n of nodes) {
      const firstIdx = n.idx?.[0];
      if (firstIdx === undefined) continue;
      let best = null, bestDist = Infinity;
      for (const c of containers) {
        if (c.id === n.id) continue;
        for (const ci of c.idx ?? []) {
          const d = firstIdx - ci;
          if (d >= -2 && d <= 8 && Math.abs(d) < bestDist) { bestDist = Math.abs(d); best = c.id; }
        }
      }
      if (best) union(n.id, best);
    }
    for (const grp of candidatesOf(nodes)) {
      for (let i = 1; i < grp.length; i++) union(grp[0], grp[i]);
    }
  } else {
    const byToken = new Map();
    for (const n of nodes) {
      for (const t of new Set(nameTokens(n.name))) { if (!byToken.has(t)) byToken.set(t, []); byToken.get(t).push(n.id); }
    }
    for (const ids of byToken.values()) {
      if (ids.length >= 2 && ids.length <= maxBucket) for (let i = 1; i < ids.length; i++) union(ids[0], ids[i]);
    }
    for (const grp of candidatesOf(nodes)) {
      for (let i = 1; i < grp.length; i++) union(grp[0], grp[i]);
    }
  }

  const comps = new Map();
  for (const n of nodes) { const r = find(n.id); if (!comps.has(r)) comps.set(r, []); comps.get(r).push(n); }
  const orderedComps = [...comps.values()].sort((a, b) => (a[0]?.idx?.[0] ?? 0) - (b[0]?.idx?.[0] ?? 0));
  const rawBuckets = [];
  let cur = [];
  for (const comp of orderedComps) {
    if (cur.length && cur.length + comp.length > maxBucket) { rawBuckets.push(cur); cur = []; }
    cur.push(...comp);
  }
  if (cur.length) rawBuckets.push(cur);
  if (rawBuckets.length > 1 && rawBuckets.at(-1).length <= 2 && rawBuckets.at(-2).length + rawBuckets.at(-1).length <= maxBucket + 2) {
    const tail = rawBuckets.pop();
    rawBuckets.at(-1).push(...tail);
  }
  return rawBuckets.map(b => (kind === 'locations' ? smallestFirst(b) : b));
}

/** Chunk a row in story order (<= CHUNK) or via Inverted Collision Buckets when config.collisionBuckets is enabled. */
async function runChunkedRow(ctx, g, ev, { round, kind, nodes, rowSpec, itemKeys = [] }) {
  if (!nodes.length) return { groups: [], personas: [], stats: { chunks: 0 } };
  const nameOf = id => g.nodes.get(id)?.name ?? id;
  const useBuckets = Boolean(ctx.config?.collisionBuckets) && FULL_LIST_KINDS.has(kind);
  const whole = !useBuckets && FULL_LIST_KINDS.has(kind);
  const maxBucket = Number(ctx.config?.collisionBucketMax) || COLLISION_BUCKET_MAX;
  if (useBuckets) ctx.bucketGraph = g;
  const chunks = useBuckets ? buildCollisionBuckets(g, kind, nodes, maxBucket) : whole ? [nodes] : chunkOf(nodes, CHUNK);
  const results = await Promise.all(chunks.map((chunk, i) => {
    const spec = rowSpec(chunk, i);
    const body = spec.body;
    return resolveOnce(ctx, {
      round, kind, job: chunks.length > 1 ? (useBuckets ? `${kind}_bucket${i + 1}` : `${kind}_chunk${i + 1}`) : kind,
      body, valid: new Set(chunk.map(n => n.id)), nameOf,
      groupKeys: ['groups'], itemKeys: spec.itemKeys ?? [],
      tools: whole ? g : null, listNodes: chunk, personas: kind === 'characters',
    });
  }));
  const items = {};
  for (const k of itemKeys) items[k] = results.flatMap(r => r.merged[k] ?? []);
  const raw = Object.fromEntries(Object.keys(results[0]?.raw ?? {}).map(k => [k, results.flatMap(r => r.raw?.[k] ?? [])]));
  const chunkGroups = results.map(r => r.merged.groups ?? []);
  const personas = results.flatMap(r => r.merged.personas ?? []);
  const stats = { chunks: chunks.length, ...(useBuckets ? { buckets: chunks.length, mode: 'inverted_collision_buckets' } : {}) };
  if (chunks.length === 1 || useBuckets) return { groups: chunkGroups.flat(), personas, items, raw, stats };

  // ONE reconcile over the chunk results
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
    const memberIds = uniq(j.members.flatMap(id => byId.get(id).members));
    const counts = new Map(memberIds.map(m => [nameOf(m), g.nodes.get(m)?.time_points?.length ?? 0]));
    groups.push({
      canonical: bestName(j.members.map(id => byId.get(id).canonical), counts),
      members: memberIds,
      evidence: j.evidence, ...(j.why ? { why: j.why } : {}),
    });
  }
  stats.reconciled = joins.length;
  return { groups, items, raw, stats };
}

// directive 64: every location gets its evidence before its parent is chosen (name evidence, context, wide window), in the same call
// directive 65: the same name family (canonical key) is one place in code, no model call: its non-canonical members are left out of the row
export const BINDING_STEPS = Object.freeze(['inverted_collision_binding', 'parallel_2_wave_micro']);

const WORLD_TOKENS = new Set(['earth', 'planet', 'planets', 'space', 'cosmos', 'universe', 'galaxy', 'dimension', 'dimensions', 'void']);
export function isWorldLocation(name, scale = '') {
  if (scale === 'world') return true;
  const nn = normName(name);
  if (!nn) return false;
  if (WORLD_TOKENS.has(nn)) return true;
  const toks = nn.split(' ');
  return toks.at(-1) === 'planet' || toks.at(-1) === 'dimension' || toks.at(-1) === 'dimensions' || nn === 'outer space';
}

/** Wave 2 token budget: snippets per target/candidate, words per snippet, and the candidate cap. */
export const CHAR_W2_MOMENTS = 2;
export const CHAR_W2_SNIPPET_WORDS = 50;
export const CHAR_W2_MAX_CANDIDATES = 25;

const windowTps = (g, centerIdx, before, after) =>
  g.tps.slice(Math.max(0, centerIdx - before), Math.min(g.tps.length - 1, centerIdx + after) + 1);

/** Prose window around a time point index: `[id] text` parts joined by spaces, clamped to the graph edges. */
export function proseWindowText(g, centerIdx, before = 3, after = 2) {
  return windowTps(g, centerIdx, before, after).map(t => `[${t.id}] ${t.text}`).join(' ');
}

/** Wave 2 name filter: the two normalised names share a token of length > 2, or one contains the other. */
export function charNameMatch(a, b) {
  const aNorm = normName(a?.name), bNorm = normName(b?.name);
  if (!aNorm || !bNorm) return false;
  const aTokens = new Set(aNorm.split(' ').filter(t => t.length > 2));
  const sharesToken = bNorm.split(' ').filter(t => t.length > 2).some(t => aTokens.has(t));
  return sharesToken || bNorm.includes(aNorm) || aNorm.includes(bNorm);
}

/**
 * Verbatim evidence snippets for a character node: for up to `moments` of node.idx (in order), the prose window
 * (one time point either side) cut to about `words` words, centred on the first whole-word, case-insensitive
 * occurrence of the node's name, or on the start of the node's own time point when the name is not in the window.
 * Returns [{ at: <time point id>, text }].
 */
export function charSnippets(g, node, { moments = CHAR_W2_MOMENTS, words = CHAR_W2_SNIPPET_WORDS } = {}) {
  const name = String(node?.name ?? '').replace(/\s+/g, ' ').trim();
  const nameRe = name ? new RegExp(`(?<![\\p{L}\\p{N}])${name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}(?![\\p{L}\\p{N}])`, 'iu') : null;
  const rawIndices = node?.idx ?? [];
  const scoredIndices = rawIndices.map(idx => {
    const tp = g.tps[idx];
    const text = String(tp?.text ?? '');
    let score = 0;
    if (idx === rawIndices[0]) score += 3;
    if ((tp?.cast?.length ?? 0) > 1) score += 2;
    if (/uniform|hair|mane|eyes|tall|worn|coat|dressed|father|mother|brother|sister|commander|captain|known as|called/i.test(text)) score += 4;
    return { idx, score };
  }).sort((a, b) => (b.score - a.score) || (a.idx - b.idx))
    .slice(0, moments)
    .sort((a, b) => a.idx - b.idx)
    .map(x => x.idx);

  const out = [];
  for (const idx of scoredIndices) {
    const lo = Math.max(0, idx - 1);
    const segs = windowTps(g, idx, 1, 1).map(t => String(t.text ?? '').replace(/\s+/g, ' ').trim());
    const flatWords = segs.flatMap(s => (s ? s.split(' ') : []));
    if (!flatWords.length) continue;
    const flat = flatWords.join(' ');
    const hit = nameRe ? nameRe.exec(flat) : null;
    const ownStart = segs.slice(0, idx - lo).reduce((n, s) => n + (s ? s.split(' ').length : 0), 0);
    const anchor = hit
      ? (hit.index === 0 ? 0 : flat.slice(0, hit.index).split(' ').length - 1)
      : ownStart;
    const W = Math.min(words, flatWords.length);
    let start = Math.max(0, anchor - Math.floor(W / 2));
    const end = Math.min(flatWords.length, start + W);
    start = Math.max(0, end - W);
    out.push({ at: g.tps[idx].id, text: flatWords.slice(start, end).join(' ') });
  }
  return out;
}

/**
 * Wave 2 candidate list when the name filter is too thin: name-filter matches first (original order), then the rest
 * ranked by (1) same non-empty wave-1 role as the target, (2) smallest story distance between any idx of target and
 * candidate (no idx last), (3) original order. Never the target, no duplicates, at most `limit`.
 */
export function rankCharCandidates(target, others, rolesById, limit = CHAR_W2_MAX_CANDIDATES) {
  const seen = new Set([target.id]);
  const pool = [];
  for (const o of others) {
    if (seen.has(o.id)) continue;
    seen.add(o.id);
    pool.push(o);
  }
  const matched = pool.filter(o => charNameMatch(target, o));
  const tRole = normName(rolesById.get(target.id));
  const gapOf = o => {
    let best = Infinity;
    for (const x of target.idx ?? []) for (const y of o.idx ?? []) best = Math.min(best, Math.abs(x - y));
    return best;
  };
  const rest = pool.map((o, i) => ({ o, i, same: Boolean(tRole) && normName(rolesById.get(o.id)) === tRole, gap: gapOf(o) }))
    .filter(x => !charNameMatch(target, x.o))
    .sort((a, b) => (Number(b.same) - Number(a.same))
      || (a.gap < b.gap ? -1 : a.gap > b.gap ? 1 : 0)
      || a.i - b.i);
  return [...matched, ...rest.map(x => x.o)].slice(0, limit);
}

const CHAR_WAVE1_SYSTEM = loadPrompt('binding_characters_wave1') + '\n\n' + efficiencyLine(MICRO_ROOM);
const CHAR_WAVE2_SYSTEM = loadPrompt('binding_characters_wave2') + '\n\n' + efficiencyLine(MICRO_ROOM);

/**
 * Step 3 for Characters: Parallel 2-Wave Micro Character Consolidation (`parallel_2_wave_micro`: Wave 1 Scene Stamp -> Wave 2 Surviving Root Reduce)
 * Runs sequentially after `inverted_collision_binding` (`prior Row`), resolving local nicknames/titles in Wave 1 and cross-scene strays in Wave 2.
 */
export async function runTwoWaveCharacters(ctx, g, ev, nodes, prior = null) {
  if (!nodes.length) return { groups: [], personas: [], items: {}, raw: {}, stats: { chunks: 0, step: 'parallel_2_wave_micro', mode: 'two_wave_microcalls' } };
  const { config, ask, record, project, signal } = ctx;
  const effort = config?.bindingEffort ?? config?.repairEffort ?? 'low';
  const byId = new Map(nodes.map(n => [n.id, n]));
  const nameOf = id => g.nodes.get(id)?.name ?? id;

  // Seed Union-Find from Step 2 (`inverted_collision_binding`) if provided
  const priorGroups = prior?.groups ?? [];
  const absorbedByPrior = new Set();
  for (const grp of priorGroups) {
    for (const m of (grp.members ?? []).slice(1)) absorbedByPrior.add(m);
  }

  const activeNodes = nodes.filter(n => !absorbedByPrior.has(n.id));
  const w1Format = { name: 'char_wave1_stamp', schema: S.obj({
    role: S.str('short role or descriptor of this character from the prose; empty if unknown'),
    same_as: S.nstr('id of nearby candidate that is the exact same individual person, or null'),
    persona_of: S.nstr('id of base candidate if this is an explicit alter-ego or persona disguise, or null'),
    evidence: S.str('exact quote from the prose window; empty when none'),
  }) };

  // Wave 1 (parallel_2_wave_micro_char_w1): 1 parallel micro-call per active character node
  const w1Results = await Promise.all(activeNodes.map(async n => {
    if (signal?.aborted) return { id: n.id, name: n.name, role: '', same_as: null, persona_of: null, evidence: '' };
    const centerIdx = n.idx?.[0] ?? 0;
    const prose = proseWindowText(g, centerIdx);
    const nameEvIds = new Set(nameEvidenceOf(g, n.id).map(e => e.id));
    const nNorm = normName(n.name);
    const nearby = activeNodes.filter(other => {
      if (other.id === n.id) return false;
      if (nameEvIds.has(other.id)) return true;
      if ((other.idx ?? []).some(oi => oi >= centerIdx - 6 && oi <= centerIdx + 4)) return true;
      const oNorm = normName(other.name);
      return Boolean(oNorm && nNorm && (oNorm.includes(nNorm) || nNorm.includes(oNorm)));
    }).map(other => ({ id: other.id, name: other.name, at: other.time_points?.[0] }));
    const validNearby = new Set(nearby.map(x => x.id));
    const t0 = Date.now(), started = new Date();
    let parsed = null, out = null;
    try {
      out = await ask({
        callType: 'binding_characters_wave1', model: config?.repairModel, system: CHAR_WAVE1_SYSTEM,
        prompt: JSON.stringify({ step: 'parallel_2_wave_micro_char_w1', target: { id: n.id, name: n.name, at: n.time_points?.[0] }, nearby_candidates: nearby, prose_window: prose }),
        responseFormat: { type: 'json_schema', json_schema: { name: w1Format.name, strict: true, schema: w1Format.schema } },
        cacheKey: cacheKey('binding_characters_wave1', CHAR_WAVE1_SYSTEM, ''),
        effort, signal, config,
      });
      parsed = answerOf(String(out?.text ?? ''));
    } catch (e) { if (e?.buildAbort) throw e; }
    await record({
      kind: 'model', stage: 'binding_1_characters', step: 'parallel_2_wave_micro_char_w1', mode: 'binding', round: 1, job: `char_w1_${n.id}`,
      callType: 'binding_characters_wave1', effort, model: config?.repairModel, provider: config?.provider ?? 'luna',
      duration_ms: Date.now() - t0, started_at: started.toISOString(), completed_at: new Date().toISOString(),
      ok: Boolean(parsed), parsed_ok: Boolean(parsed), project,
      usage: out?.usage ?? { input: out?.input ?? 0, output: out?.output ?? 0, cached: out?.cached ?? 0, uncached: out?.uncached ?? 0 }, cost: out?.cost ?? 0,
    });
    const sameAs = parsed?.same_as && validNearby.has(parsed.same_as) ? parsed.same_as : null;
    const personaOf = parsed?.persona_of && validNearby.has(parsed.persona_of) ? parsed.persona_of : null;
    return {
      id: n.id,
      name: n.name,
      role: parsed?.role || '',
      same_as: sameAs,
      persona_of: personaOf,
      evidence: parsed?.evidence || '',
      tp: n.time_points?.[0] ?? '',
    };
  }));

  // Intermediate Union-Find to find surviving character roots after Wave 1
  const uf1 = new Map(nodes.map(n => [n.id, n.id]));
  const find1 = x => {
    let r = x;
    while (uf1.get(r) !== r) r = uf1.get(r);
    let curr = x;
    while (curr !== r) { const nxt = uf1.get(curr); uf1.set(curr, r); curr = nxt; }
    return r;
  };
  const union1 = (a, b) => {
    const ra = find1(a), rb = find1(b);
    if (ra !== rb) uf1.set(rb, ra);
  };
  for (const grp of priorGroups) {
    const canon = grp.canonical_id || grp.members?.[0];
    for (const m of (grp.members ?? []).slice(1)) if (uf1.has(m)) union1(canon, m);
  }
  for (const r of w1Results) {
    if (r.same_as && uf1.has(r.id) && uf1.has(r.same_as)) union1(r.same_as, r.id);
  }
  const comp1 = new Map();
  for (const n of nodes) {
    const root = find1(n.id);
    if (!comp1.has(root)) comp1.set(root, []);
    comp1.get(root).push(n.id);
  }
  const countTp = id => g.nodes.get(id)?.time_points?.length ?? 0;
  const survivingRoots = [...comp1.values()].map(members => byId.get(bestMember(members, nameOf, countTp) ?? members[0])).filter(Boolean);
  const w1RolesById = new Map(w1Results.map(r => [r.id, r.role]));

  // Wave 2 format: cross-scene / surviving character root reduction
  const w2Format = { name: 'char_wave2_reduce', schema: S.obj({
    same_as: S.nstr('id of another surviving character root if they are the exact same individual across the story, or null'),
    persona_of: S.nstr('id of base character root if this is an alter-ego / persona, or null'),
    evidence: S.str('short quote or reason; empty when none'),
  }) };

  // Wave 2 (parallel_2_wave_micro_char_w2): 1 parallel micro-call per surviving root
  const w2Results = await Promise.all(survivingRoots.map(async r => {
    if (signal?.aborted) return { id: r.id, same_as: null, persona_of: null, evidence: '' };
    const rRole = w1RolesById.get(r.id) || '';

    let others = survivingRoots.filter(o => o.id !== r.id);
    if (others.length > CHAR_W2_MAX_CANDIDATES) {
      const matched = others.filter(o => charNameMatch(r, o));
      others = matched.length >= 5 ? matched : rankCharCandidates(r, others, w1RolesById, CHAR_W2_MAX_CANDIDATES);
    }
    const coLocsOf = node => [...new Set((node.idx ?? []).map(i => g.tps[i]?.location).filter(Boolean))].slice(0, 4);
    const coCastOf = node => [...new Set((node.idx ?? []).flatMap(i => g.tps[i]?.cast ?? []).filter(id => id !== node.id))].slice(0, 6);
    const candidatePayload = others.map(o => ({
      id: o.id,
      name: o.name,
      role: w1RolesById.get(o.id) || '',
      ...(o.fields?.appearance ? { appearance: o.fields.appearance } : {}),
      shared_locations: coLocsOf(o),
      shared_cast: coCastOf(o),
      moments: (o.time_points ?? []).slice(0, 3),
      snippets: charSnippets(g, o),
    }));
    if (!candidatePayload.length) return { id: r.id, same_as: null, persona_of: null, evidence: '' };
    const validRoots = new Set(candidatePayload.map(x => x.id));
    const mine = {
      id: r.id,
      name: r.name,
      role: rRole,
      ...(r.fields?.appearance ? { appearance: r.fields.appearance } : {}),
      shared_locations: coLocsOf(r),
      shared_cast: coCastOf(r),
      moments: (r.time_points ?? []).slice(0, 4),
      snippets: charSnippets(g, r),
    };
    const t0 = Date.now(), started = new Date();
    let parsed = null, out = null;
    try {
      out = await ask({
        callType: 'binding_characters_wave2', model: config?.repairModel, system: CHAR_WAVE2_SYSTEM,
        prompt: JSON.stringify({ step: 'parallel_2_wave_micro_char_w2', target: mine, candidate_roots: candidatePayload }),
        responseFormat: { type: 'json_schema', json_schema: { name: w2Format.name, strict: true, schema: w2Format.schema } },
        cacheKey: cacheKey('binding_characters_wave2', CHAR_WAVE2_SYSTEM, ''),
        effort, signal, config,
      });
      parsed = answerOf(String(out?.text ?? ''));
    } catch (e) { if (e?.buildAbort) throw e; }
    await record({
      kind: 'model', stage: 'binding_1_characters', step: 'parallel_2_wave_micro_char_w2', mode: 'binding', round: 1, job: `char_w2_${r.id}`,
      callType: 'binding_characters_wave2', effort, model: config?.repairModel, provider: config?.provider ?? 'luna',
      duration_ms: Date.now() - t0, started_at: started.toISOString(), completed_at: new Date().toISOString(),
      ok: Boolean(parsed), parsed_ok: Boolean(parsed), project,
      usage: out?.usage ?? { input: out?.input ?? 0, output: out?.output ?? 0, cached: out?.cached ?? 0, uncached: out?.uncached ?? 0 }, cost: out?.cost ?? 0,
    });
    const sameAs = parsed?.same_as && validRoots.has(parsed.same_as) ? parsed.same_as : null;
    const personaOf = parsed?.persona_of && validRoots.has(parsed.persona_of) ? parsed.persona_of : null;
    return {
      id: r.id,
      same_as: sameAs,
      persona_of: personaOf,
      evidence: parsed?.evidence || '',
    };
  }));

  // Final Union-Find: combine prior collision groups + Wave 1 + Wave 2
  const uf = new Map(nodes.map(n => [n.id, n.id]));
  const find = x => {
    let r = x;
    while (uf.get(r) !== r) r = uf.get(r);
    let curr = x;
    while (curr !== r) { const nxt = uf.get(curr); uf.set(curr, r); curr = nxt; }
    return r;
  };
  const union = (a, b) => {
    const ra = find(a), rb = find(b);
    if (ra !== rb) uf.set(rb, ra);
  };
  for (const grp of priorGroups) {
    const canon = grp.canonical_id || grp.members?.[0];
    for (const m of (grp.members ?? []).slice(1)) if (uf.has(m)) union(canon, m);
  }
  for (const r of [...w1Results, ...w2Results]) {
    if (r.same_as && uf.has(r.id) && uf.has(r.same_as)) union(r.same_as, r.id);
  }
  const compMap = new Map();
  for (const n of nodes) {
    const root = find(n.id);
    if (!compMap.has(root)) compMap.set(root, []);
    compMap.get(root).push(n.id);
  }
  const groups = [];
  for (const [root, rawMembers] of compMap.entries()) {
    if (rawMembers.length < 2) continue;
    const canonId = bestMember(rawMembers, nameOf, id => g.nodes.get(id)?.time_points?.length ?? 0) ?? root;
    const sorted = [...rawMembers].sort((a, b) => {
      if (a === canonId && b !== canonId) return -1;
      if (b === canonId && a !== canonId) return 1;
      if (a === root && b !== root) return -1;
      if (b === root && a !== root) return 1;
      return nameOf(b).length - nameOf(a).length;
    });
    groups.push({
      canonical: String(nameOf(canonId)).trim(),
      members: sorted,
      evidence: uniq(sorted.flatMap(m => g.nodes.get(m)?.time_points ?? [])).slice(0, 4),
      why: prior ? 'inverted_collision_binding + parallel_2_wave_micro_char' : 'parallel_2_wave_micro_char',
    });
  }

  // Collect personas from prior + Wave 1 + Wave 2
  const personas = [...(prior?.personas ?? [])];
  for (const r of [...w1Results, ...w2Results]) {
    if (r.persona_of && r.persona_of !== r.id && !r.same_as) {
      personas.push({ a: r.id, b: r.persona_of, notes: r.evidence || 'persona of' });
    }
  }

  const priorChunks = prior?.stats?.chunks ?? 0;
  const stats = {
    step: 'parallel_2_wave_micro',
    step_sequence: prior ? ['inverted_collision_binding', 'parallel_2_wave_micro'] : ['parallel_2_wave_micro'],
    collision_chunks: priorChunks,
    chunks: priorChunks + activeNodes.length + survivingRoots.length,
    wave1_calls: activeNodes.length,
    wave2_calls: survivingRoots.length,
    surviving_roots: survivingRoots.length,
    mode: prior ? 'inverted_collision_then_two_wave_micro' : 'two_wave_microcalls',
  };
  return { groups, personas, items: {}, raw: {}, stats };
}

const LOC_WAVE1_SYSTEM = loadPrompt('binding_locations_wave1') + '\n\n' + efficiencyLine(MICRO_ROOM);
const FLOW_SYSTEM = loadPrompt('binding_flow') + '\n\n' + efficiencyLine(MICRO_ROOM);
const PRESENCE_SYSTEM = loadPrompt('binding_presence') + '\n\n' + efficiencyLine(MICRO_ROOM);
export const FLOW_REACH = 4;
const LOC_WAVE2_SYSTEM = loadPrompt('binding_locations_wave2') + '\n\n' + efficiencyLine(MICRO_ROOM);
const LOC_WAVE3_SYSTEM = loadPrompt('binding_locations_wave3') + '\n\n' + efficiencyLine(MICRO_ROOM);

/**
 * Wave 3 (`parallel_2_wave_micro_w3`): the time points with no location. One micro call per stretch of consecutive ones, which reads the
 * prose around it and places each among the bound locations (no merged member, no planet). What the model leaves null stays without one.
 * Returns the { time_point, location } entries to write, in story order.
 */
/** What one time point sees of the source: the moments on either side of it. */
export function flowContext(tps, i, reach = FLOW_REACH) {
  return { before: tps.slice(Math.max(0, i - reach), i).map(t => t.text), this: { id: tps[i].id, text: tps[i].text }, after: tps.slice(i + 1, i + 1 + reach).map(t => t.text) };
}

/** Every time point at once, each in its own call, judges where it falls in the ongoing scene or event. */
export async function runFlowWave(ctx, g) {
  const { config, ask, record, project, signal } = ctx;
  const effort = config?.bindingEffort ?? config?.repairEffort ?? 'low';
  const format = { name: 'binding_flow', schema: S.obj({ flow: S.enum(['enter', 'ongoing', 'end'], 'where this moment falls in its scene or event'), beat: S.str('what is happening at this moment, in a few plain words') }) };
  const tps = scopedTps(ctx, g);
  const answers = await Promise.all(tps.map(async (tp, i) => {
    const t0 = Date.now(), started = new Date();
    let out = null, parsed = null;
    try {
      out = await ask({ callType: 'binding_flow', model: config?.repairModel, system: FLOW_SYSTEM, prompt: JSON.stringify(flowContext(tps, i)),
        responseFormat: { type: 'json_schema', json_schema: { name: format.name, strict: true, schema: format.schema } },
        cacheKey: cacheKey('binding_flow', FLOW_SYSTEM, ''), effort, signal, config });
      parsed = answerOf(String(out?.text ?? ''));
    } catch (e) { if (e?.buildAbort) throw e; }
    await record({ kind: 'model', stage: 'binding_1_flow', step: 'time_point_flow', mode: 'binding', round: 1, job: 'flow_' + tp.id,
      provider: config?.provider, model: config?.repairModel, effort, project,
      input_tokens: out?.input ?? 0, output_tokens: out?.output ?? 0, total_tokens: (out?.input ?? 0) + (out?.output ?? 0), reasoning_tokens: out?.reasoning ?? 0,
      ms: Date.now() - t0, attempts: 1, outcome: parsed ? 'answered' : 'failed', decision: parsed, started_at: started.toISOString(), ended_at: new Date().toISOString() });
    return parsed ? { time_point: tp.id, scene_flow: parsed.flow, beat: parsed.beat } : null;
  }));
  return { entries: answers.filter(Boolean), calls: tps.length };
}

export const PRESENCE_REACH = 20;
const MICRO_CALL_MS = 30000;

/** The story's places and people first and identical on every call, so the calls share a cached front, then the moments around this one. */
export function presenceContext(tps, i, places, people, reach = PRESENCE_REACH) {
  return { places, people, before: tps.slice(Math.max(0, i - reach), i).map(t => t.text), this: { id: tps[i].id, text: tps[i].text }, after: tps.slice(i + 1, i + 1 + reach).map(t => t.text) };
}

/** Every time point at once, each in its own call, says where it physically happens and who is physically there. */
export async function runPresenceWave(ctx, g) {
  const { config, ask, record, project, signal } = ctx;
  const effort = config?.bindingEffort ?? config?.repairEffort ?? 'low';
  const canon = canonicalMap(g);
  const listed = kind => g.byKind(kind).filter(n => canon(n.id) === n.id).map(n => ({ id: n.id, name: n.name }));
  const places = listed('locations'), people = listed('characters');
  const knownPlaces = new Set(places.map(n => n.id)), knownPeople = new Set(people.map(n => n.id));
  const format = { name: 'binding_presence', schema: S.obj({ location: S.nstr('id of the place where this moment physically happens, or null'), present: S.arr(S.str('id of a person physically there')), done: S.str('what happens at this moment, one short plain sentence with names, or empty') }) };
  const tps = scopedTps(ctx, g);
  const answers = await Promise.all(tps.map(async (tp, i) => {
    const t0 = Date.now(), started = new Date();
    let out = null, parsed = null;
    for (let attempt = 0; attempt < 2 && !parsed; attempt++) {
      const cut = new AbortController();
      const timer = setTimeout(() => cut.abort(new Error('micro call timed out')), config?.microCallMs ?? MICRO_CALL_MS);
      try {
        out = await ask({ callType: 'binding_presence', model: config?.repairModel, system: PRESENCE_SYSTEM, prompt: JSON.stringify(presenceContext(tps, i, places, people)),
          responseFormat: { type: 'json_schema', json_schema: { name: format.name, strict: true, schema: format.schema } },
          cacheKey: cacheKey('binding_presence', PRESENCE_SYSTEM, ''), effort, signal: signal ? AbortSignal.any([signal, cut.signal]) : cut.signal, config });
        parsed = answerOf(String(out?.text ?? ''));
      } catch (e) { if (e?.buildAbort || signal?.aborted) throw e; } finally { clearTimeout(timer); }
    }
    await record({ kind: 'model', stage: 'binding_3_presence', step: 'time_point_presence', mode: 'binding', round: 3, job: 'presence_' + tp.id,
      provider: config?.provider, model: config?.repairModel, effort, project,
      input_tokens: out?.input ?? 0, output_tokens: out?.output ?? 0, total_tokens: (out?.input ?? 0) + (out?.output ?? 0), reasoning_tokens: out?.reasoning ?? 0,
      ms: Date.now() - t0, attempts: 1, outcome: parsed ? 'answered' : 'failed', decision: parsed, started_at: started.toISOString(), ended_at: new Date().toISOString() });
    if (!parsed) return null;
    return { time_point: tp.id, ...(knownPlaces.has(parsed.location) ? { location: parsed.location } : {}), cast: (parsed.present ?? []).filter(id => knownPeople.has(id)), ...(parsed.done?.trim() ? { action: parsed.done.trim() } : {}) };
  }));
  return { entries: answers.filter(Boolean), calls: tps.length };
}

export async function runLocationlessWave(ctx, g, groups = []) {
  const { config, ask, record, project, signal } = ctx;
  const effort = config?.bindingEffort ?? config?.repairEffort ?? 'low';
  const absorbed = new Set(groups.flatMap(gr => (gr.members ?? []).slice(1)));
  const candidates = g.byKind('locations').filter(n => !absorbed.has(n.id) && !isWorldLocation(n.name)).map(n => ({ id: n.id, name: n.name }));
  const stretches = [];
  g.tps.forEach((t, i) => {
    if (t.location || !inScope(ctx, t.id)) return;
    const last = stretches.at(-1);
    if (last && last.at(-1) === i - 1) last.push(i);
    else stretches.push([i]);
  });
  if (!stretches.length || !candidates.length) return { entries: [], calls: 0 };
  const allowed = new Set(candidates.map(c => c.id));
  const near = t => (t ? { id: t.id, text: t.text, location: t.location ?? null, ...(t.scene_flow ? { scene_flow: t.scene_flow } : {}), ...(t.beat ? { beat: t.beat } : {}) } : null);
  const format = { name: 'loc_wave3_place', schema: S.obj({ placements: S.arr(S.obj({
    time_point: S.str('the time point id'),
    location: S.nstr('id of the candidate where this moment happens, or null'),
    evidence: S.str('exact short quote from the prose; empty when none'),
  })) }) };
  const answers = await Promise.all(stretches.map(async idxs => {
    if (signal?.aborted) return [];
    const inStretch = new Set(idxs.map(i => g.tps[i].id));
    const t0 = Date.now(), started = new Date();
    let parsed = null, out = null;
    try {
      out = await ask({
        callType: 'binding_locations_wave3', model: config?.repairModel, system: LOC_WAVE3_SYSTEM,
        prompt: JSON.stringify({ step: 'parallel_2_wave_micro_w3', before: near(g.tps[idxs[0] - 1]), time_points: idxs.map(i => ({ id: g.tps[i].id, text: g.tps[i].text, ...(g.tps[i].scene_flow ? { scene_flow: g.tps[i].scene_flow } : {}), ...(g.tps[i].beat ? { beat: g.tps[i].beat } : {}) })), after: near(g.tps[idxs.at(-1) + 1]), candidates }),
        responseFormat: { type: 'json_schema', json_schema: { name: format.name, strict: true, schema: format.schema } },
        cacheKey: cacheKey('binding_locations_wave3', LOC_WAVE3_SYSTEM, ''),
        effort, signal, config,
      });
      parsed = answerOf(String(out?.text ?? ''));
    } catch (e) { if (e?.buildAbort) throw e; }
    await record({
      kind: 'model', stage: 'binding_1_locations', step: 'parallel_2_wave_micro_w3', mode: 'binding', round: 1, job: 'loc_w3_' + g.tps[idxs[0]].id,
      provider: config?.provider, model: config?.repairModel, effort, project,
      input_tokens: out?.input ?? 0, output_tokens: out?.output ?? 0, total_tokens: (out?.input ?? 0) + (out?.output ?? 0), reasoning_tokens: out?.reasoning ?? 0,
      ms: Date.now() - t0, attempts: 1, outcome: parsed ? 'answered' : 'failed', decision: parsed,
      started_at: started.toISOString(), ended_at: new Date().toISOString(),
    });
    return (parsed?.placements ?? []).filter(p => inStretch.has(p?.time_point) && allowed.has(p?.location)).map(p => ({ time_point: p.time_point, location: p.location }));
  }));
  return { entries: answers.flat(), calls: stretches.length };
}

/**
 * Step 3: Parallel 2-Wave Micro Location Consolidation (`parallel_2_wave_micro`: Wave 1 Local Stamp -> Wave 2 Surviving Container Reduce)
 * Runs standalone or sequentially after `inverted_collision_binding` (`prior Row`), with Planetary Guard (`isWorldLocation`)
 * so planetary nodes (Earth, planet, space) never swallow buildings/districts into one giant bubble.
 */
export async function runTwoWaveLocations(ctx, g, ev, nodes, prior = null) {
  if (!nodes.length) return { groups: [], personas: [], items: { parents: [] }, raw: { parents: [] }, stats: { chunks: 0, step: 'parallel_2_wave_micro', mode: 'two_wave_microcalls' } };
  const { config, ask, record, project, signal } = ctx;
  const effort = config?.bindingEffort ?? config?.repairEffort ?? 'low';
  const byId = new Map(nodes.map(n => [n.id, n]));
  const nameOf = id => g.nodes.get(id)?.name ?? id;

  // Seed Union-Find and initial parents from Step 2 (`inverted_collision_binding`) if provided
  const priorGroups = prior?.groups ?? [];
  const priorParentsRaw = prior?.raw?.parents ?? prior?.items?.parents ?? [];
  const absorbedByPrior = new Set();
  for (const grp of priorGroups) {
    for (const m of (grp.members ?? []).slice(1)) absorbedByPrior.add(m);
  }
  // Filter out any world-as-parent from priorParents unless child is also world
  const priorParentById = new Map();
  for (const p of priorParentsRaw) {
    if (!p?.node || !p?.parent || p.node === p.parent) continue;
    const pName = g.nodes.get(p.parent)?.name ?? p.parent;
    const cName = nameOf(p.node);
    if (isWorldLocation(pName) && !isWorldLocation(cName)) continue;
    priorParentById.set(p.node, p);
  }

  const activeNodes = nodes.filter(n => !absorbedByPrior.has(n.id));
  const w1Format = { name: 'loc_wave1_stamp', schema: S.obj({
    scale: S.enum(['part', 'room', 'building', 'area', 'world'], 'spatial scale'),
    same_as: S.nstr('id of nearby candidate that is the exact same place, or null'),
    parent: S.nstr('id of nearby candidate that contains this place, or null'),
    evidence: S.str('exact quote from the prose window; empty when none'),
  }) };

  // Wave 1 (parallel_2_wave_micro_w1): 1 parallel micro-call per active location node
  const w1Results = await Promise.all(activeNodes.map(async n => {
    if (signal?.aborted) return { id: n.id, scale: 'building', same_as: null, parent: null, evidence: '' };
    const centerIdx = n.idx?.[0] ?? 0;
    const lo = Math.max(0, centerIdx - 3), hi = Math.min(g.tps.length - 1, centerIdx + 2);
    const prose = g.tps.slice(lo, hi + 1).map(t => `[${t.id}] ${t.text}`).join(' ');
    const nameEvIds = new Set(nameEvidenceOf(g, n.id).map(e => e.id));
    let activeUpstreamContainer = null;
    let bestUpstreamIdx = -1;
    for (const other of activeNodes) {
      if (other.id === n.id || isSubPlaceName(other.name) || isWorldLocation(other.name)) continue;
      for (const oi of other.idx ?? []) {
        if (oi <= centerIdx && oi >= bestUpstreamIdx) {
          bestUpstreamIdx = oi;
          activeUpstreamContainer = other.id;
        }
      }
    }
    const nearby = activeNodes.filter(other => other.id !== n.id && (
      nameEvIds.has(other.id) ||
      other.id === activeUpstreamContainer ||
      (other.idx ?? []).some(oi => oi >= centerIdx - 6 && oi <= centerIdx + 4)
    )).map(other => ({ id: other.id, name: other.name, at: other.time_points?.[0] }));
    const validNearby = new Set(nearby.map(x => x.id));
    const t0 = Date.now(), started = new Date();
    let parsed = null, out = null;
    try {
      out = await ask({
        callType: 'binding_locations_wave1', model: config?.repairModel, system: LOC_WAVE1_SYSTEM,
        prompt: JSON.stringify({ step: 'parallel_2_wave_micro_w1', target: { id: n.id, name: n.name, at: n.time_points?.[0] }, nearby_candidates: nearby, prose_window: prose }),
        responseFormat: { type: 'json_schema', json_schema: { name: w1Format.name, strict: true, schema: w1Format.schema } },
        cacheKey: cacheKey('binding_locations_wave1', LOC_WAVE1_SYSTEM, ''),
        effort, signal, config,
      });
      parsed = answerOf(String(out?.text ?? ''));
    } catch (e) { if (e?.buildAbort) throw e; }
    await record({
      kind: 'model', stage: 'binding_1_locations', step: 'parallel_2_wave_micro_w1', mode: 'binding', round: 1, job: `loc_w1_${n.id}`,
      provider: config?.provider, model: config?.repairModel, effort, project,
      input_tokens: out?.input ?? 0, output_tokens: out?.output ?? 0, total_tokens: (out?.input ?? 0) + (out?.output ?? 0), reasoning_tokens: out?.reasoning ?? 0,
      ms: Date.now() - t0, attempts: 1, outcome: parsed ? 'answered' : 'failed', decision: parsed,
      started_at: started.toISOString(), ended_at: new Date().toISOString(),
    });
    const scale = parsed?.scale || 'building';
    const same_as = validNearby.has(parsed?.same_as) && parsed.same_as !== n.id ? parsed.same_as : null;
    let parent = !same_as && validNearby.has(parsed?.parent) && parsed.parent !== n.id ? parsed.parent : (priorParentById.get(n.id)?.parent ?? null);
    if (parent && isWorldLocation(nameOf(parent)) && !isWorldLocation(n.name, scale)) parent = null;
    const evText = String(parsed?.evidence || priorParentById.get(n.id)?.evidence || '');
    return { id: n.id, scale, same_as, parent, evidence: evText, tp: n.time_points?.[0] ?? '' };
  }));

  const scaleById = new Map(w1Results.map(r => [r.id, r.scale]));
  const worldIds = new Set(nodes.filter(n => isWorldLocation(n.name, scaleById.get(n.id))).map(n => n.id));
  for (const r of w1Results) {
    if (r.parent && (worldIds.has(r.parent) || isWorldLocation(nameOf(r.parent))) && !worldIds.has(r.id)) r.parent = null;
  }

  // Surviving roots entering Wave 2: active nodes with neither same_as nor parent after inverted_collision_binding + Wave 1
  const survivingRoots = w1Results.filter(r => !r.same_as && !r.parent);
  const rootRoster = survivingRoots.map(r => {
    const n = byId.get(r.id);
    const tp0 = n?.idx?.[0] ?? 0;
    return { id: r.id, name: n?.name ?? r.id, scale: r.scale, is_world: worldIds.has(r.id), first_tp: n?.time_points?.[0], snippet: String(g.tps[tp0]?.text ?? '').slice(0, 140) };
  });
  const w2Format = { name: 'loc_wave2_reduce', schema: S.obj({
    same_as: S.nstr('id of another surviving root that is the exact same recurring place, or null'),
    parent: S.nstr('id of a non-world surviving container root that physically contains this place, or null'),
    evidence: S.str('short quote or reason; empty when none'),
  }) };

  // Wave 2 (parallel_2_wave_micro_w2): 1 parallel micro-call per surviving root (Planetary Guard excludes world nodes from non-world parent candidates)
  const w2Results = await Promise.all(survivingRoots.map(async r => {
    if (signal?.aborted || survivingRoots.length <= 1) return { id: r.id, same_as: null, parent: null, evidence: '', tp: r.tp };
    const mine = rootRoster.find(o => o.id === r.id);
    const others = rootRoster.filter(o => o.id !== r.id && (mine.is_world ? o.is_world : !o.is_world));
    if (!others.length) return { id: r.id, same_as: null, parent: null, evidence: '', tp: r.tp };
    const t0 = Date.now(), started = new Date();
    let parsed = null, out = null;
    try {
      out = await ask({
        callType: 'binding_locations_wave2', model: config?.repairModel, system: LOC_WAVE2_SYSTEM,
        prompt: JSON.stringify({ step: 'parallel_2_wave_micro_w2', target: mine, candidate_roots: others }),
        responseFormat: { type: 'json_schema', json_schema: { name: w2Format.name, strict: true, schema: w2Format.schema } },
        cacheKey: cacheKey('binding_locations_wave2', LOC_WAVE2_SYSTEM, ''),
        effort, signal, config,
      });
      parsed = answerOf(String(out?.text ?? ''));
    } catch (e) { if (e?.buildAbort) throw e; }
    await record({
      kind: 'model', stage: 'binding_1_locations', step: 'parallel_2_wave_micro_w2', mode: 'binding', round: 1, job: `loc_w2_${r.id}`,
      provider: config?.provider, model: config?.repairModel, effort, project,
      input_tokens: out?.input ?? 0, output_tokens: out?.output ?? 0, total_tokens: (out?.input ?? 0) + (out?.output ?? 0), reasoning_tokens: out?.reasoning ?? 0,
      ms: Date.now() - t0, attempts: 1, outcome: parsed ? 'answered' : 'failed', decision: parsed,
      started_at: started.toISOString(), ended_at: new Date().toISOString(),
    });
    const allowedSet = new Set(others.map(o => o.id));
    const same_as = allowedSet.has(parsed?.same_as) && parsed.same_as !== r.id ? parsed.same_as : null;
    let parent = !same_as && allowedSet.has(parsed?.parent) && parsed.parent !== r.id ? parsed.parent : null;
    if (parent && worldIds.has(parent) && !worldIds.has(r.id)) parent = null;
    return { id: r.id, same_as, parent, evidence: String(parsed?.evidence ?? ''), tp: r.tp };
  }));

  // Combine priorGroups (from inverted_collision_binding) + Wave 1 + Wave 2 same_as links via Union-Find
  const uf = new Map(nodes.map(n => [n.id, n.id]));
  const find = x => { while (uf.get(x) !== x) { uf.set(x, uf.get(uf.get(x))); x = uf.get(x); } return x; };
  const union = (a, b) => { const ra = find(a), rb = find(b); if (ra !== rb) uf.set(rb, ra); };
  for (const grp of priorGroups) {
    const canon = grp.members?.[0];
    if (!canon || !uf.has(canon)) continue;
    for (const m of grp.members.slice(1)) if (uf.has(m)) union(canon, m);
  }
  for (const r of [...w1Results, ...w2Results]) {
    if (r.same_as && uf.has(r.id) && uf.has(r.same_as)) union(r.same_as, r.id);
  }
  const compMap = new Map();
  for (const n of nodes) {
    const root = find(n.id);
    if (!compMap.has(root)) compMap.set(root, []);
    compMap.get(root).push(n.id);
  }
  const groups = [];
  for (const [root, rawMembers] of compMap.entries()) {
    if (rawMembers.length < 2) continue;
    const canonId = bestMember(rawMembers, nameOf, id => g.nodes.get(id)?.time_points?.length ?? 0) ?? root;
    const sorted = [...rawMembers].sort((a, b) => {
      if (a === canonId && b !== canonId) return -1;
      if (b === canonId && a !== canonId) return 1;
      if (a === root && b !== root) return -1;
      if (b === root && a !== root) return 1;
      return nameOf(b).length - nameOf(a).length;
    });
    groups.push({
      canonical: String(nameOf(canonId)).trim(),
      members: sorted,
      evidence: uniq(sorted.flatMap(m => g.nodes.get(m)?.time_points ?? [])).slice(0, 4),
      why: prior ? 'inverted_collision_binding + parallel_2_wave_micro' : 'parallel_2_wave_micro',
    });
  }

  // Combine priorParents + Wave 1 + Wave 2 parents (preventing 2-cycles A <-> B and enforcing Planetary Guard)
  const parentMap = new Map();
  for (const [id, p] of priorParentById.entries()) {
    if (worldIds.has(p.parent) && !worldIds.has(id)) continue;
    parentMap.set(id, p);
  }
  for (const r of [...w1Results, ...w2Results]) {
    if (!r.parent || r.same_as) continue;
    if ((worldIds.has(r.parent) || isWorldLocation(nameOf(r.parent))) && !worldIds.has(r.id)) continue;
    const other = parentMap.get(r.parent);
    if (other && other.parent === r.id) continue;
    parentMap.set(r.id, { node: r.id, parent: r.parent, evidence: r.evidence || nameOf(r.parent), time_point: r.tp || (g.nodes.get(r.id)?.time_points?.[0] ?? '') });
  }
  const parents = [...parentMap.values()];
  const priorChunks = prior?.stats?.chunks ?? 0;
  const stats = {
    step: 'parallel_2_wave_micro',
    step_sequence: prior ? ['inverted_collision_binding', 'parallel_2_wave_micro'] : ['parallel_2_wave_micro'],
    collision_chunks: priorChunks,
    chunks: priorChunks + activeNodes.length + survivingRoots.length,
    wave1_calls: activeNodes.length,
    wave2_calls: survivingRoots.length,
    surviving_roots: survivingRoots.length,
    world_nodes_guarded: [...worldIds],
    mode: prior ? 'inverted_collision_then_two_wave_micro' : 'two_wave_microcalls',
  };
  return { groups, personas: [], items: { parents }, raw: { parents }, stats };
}

const kindRow = async (ctx, g, ev, kind) => {
  const fam = ctx.config?.noCodeMerges ? { groups: [], drop: new Set(), stats: null } : await codeMerges(ctx, g, ev, kind);
  // Nik (pronouns vs names): identity work is keyed on names only; a pronoun / vague mention node never goes in (the mention calls resolve it).
  // Locations: a scene heading with no place in it is never listed; the rest go smallest and vaguest first.
  const listed = g.byKind(kind).filter(n => !fam.drop.has(n.id) && !(kind === 'characters' && castMention(n.name)) && !(kind === 'locations' && headingOnly(n.name)));
  const orderedNodes = kind === 'locations' ? smallestFirst(listed) : listed;
  // Step 2: Inverted Collision Binding (`inverted_collision_binding`)
  const collisionRow = await runChunkedRow(ctx, g, ev, {
    round: 1, kind, nodes: orderedNodes,
    rowSpec: chunk => {
      const locEv = kind === 'locations' ? locationEvidence(g, ev, canonicalMap(g)) : null;
      return { body: { nodes: chunk.map(n => (locEv ? locEv(n.id) : ev(n.id))), candidates: candidatesOf(chunk) }, ...(kind === 'locations' ? { itemKeys: ['parents'] } : {}) };
    },
    itemKeys: kind === 'locations' ? ['parents'] : [],
  });
  collisionRow.stats = { ...collisionRow.stats, step: 'inverted_collision_binding' };
  // Step 3: Parallel 2-Wave Micro (`parallel_2_wave_micro`) runs after Inverted Collision Binding for locations when enabled
  if (kind === 'locations' && ctx.config?.twoWaveLocations) {
    const microRow = await runTwoWaveLocations(ctx, g, ev, orderedNodes, collisionRow);
    if (fam.stats) microRow.stats = { ...microRow.stats, code_merges: fam.stats };
    return { ...microRow, groups: [...fam.groups, ...microRow.groups] };
  }
  // Step 3 for characters: Parallel 2-Wave Micro (`parallel_2_wave_micro`) runs after Inverted Collision Binding for characters when enabled!
  if (kind === 'characters' && ctx.config?.twoWaveCharacters) {
    const microRow = await runTwoWaveCharacters(ctx, g, ev, orderedNodes, collisionRow);
    if (fam.stats) microRow.stats = { ...microRow.stats, code_merges: fam.stats };
    const combinedGroups = [...fam.groups, ...microRow.groups];
    return { ...microRow, groups: splitPersonas(combinedGroups, microRow.personas ?? []) };
  }
  const groups = [...fam.groups, ...collisionRow.groups];
  if (fam.stats) collisionRow.stats = { ...collisionRow.stats, code_merges: fam.stats };
  return { ...collisionRow, groups: kind === 'characters' ? splitPersonas(groups, collisionRow.personas ?? []) : groups };
};

/**
 * EXP-004: deterministic merges first (Nik 2026-10-25), checked by the agents.
 * Today's code families (shortFormFamilies / nameFamilies) plus merge-rules.mjs (surnames; named place fragments) are joined, then ONE
 * mergecheck call sees every merge with each member's evidence and may split a member out (never add). Confirmed members leave the
 * row's list (the call sees one node per merge); a split member goes back on the list for the agents.
 */
async function codeMerges(ctx, g, ev, kind) {
  const base = kind === 'locations' ? nameFamilies(g) : kind === 'characters' ? shortFormFamilies(g) : { groups: [], drop: new Set() };
  if (!MERGECHECK_KINDS.includes(kind)) return { ...base, stats: null };
  const extra = kind === 'characters'
    ? surnameMerges(g.byKind('characters').filter(n => !castMention(n.name)), n => nameTier(n) <= 3)
    : placeMerges(g.byKind('locations').filter(n => !headingOnly(n.name)), { isVague: n => mentionClassOf(n) !== null, isPart: isSubPlaceName, keyOf: canonicalKey });
  const joined = joinMerges([...base.groups.map(gr => ({ target: gr.members[0], members: gr.members, rule: 'name family', why: [String(gr.evidence ?? '')] })), ...extra]);
  let splits = [], failed = false;
  if (joined.length) {
    const body = { merges: joined.map((m, i) => {
      const { names, counts } = namesOf(g.nodes, m.members);
      return { merge: `merge_${i + 1}`, canonical: bestName(names, counts), rules: m.rules, why: m.why.filter(Boolean).slice(0, 4), members: m.members.map(id => ev(id)) };
    }) };
    const d = await callBinding(ctx, { round: 1, kind, job: `${kind}_mergecheck`, variant: 'mergecheck', body });
    if (!d) failed = true;   // no answer: the merges stand, as today's families always did
    const valid = new Set(joined.flatMap(m => m.members));
    splits = (Array.isArray(d?.splits) ? d.splits : []).filter(s => typeof s?.node === 'string' && valid.has(s.node));
  }
  const out = new Set(splits.map(s => s.node));
  const groups = [], drop = new Set();
  for (const m of joined) {
    const members = m.members.filter(id => !out.has(id));
    if (members.length < 2) continue;
    const { names, counts } = namesOf(g.nodes, members);
    const canonical = bestName(names, counts);
    groups.push({ canonical, members, evidence: `code merge (${m.rules.join(', ')}), kept by the merge check` });
    const keep = pickCanonical({ canonical, members }, g.nodes);
    for (const id of members) if (id !== keep) drop.add(id);
  }
  return { groups, drop, stats: { merges: joined.length, from_rules: extra.length, split: out.size, groups: groups.length, dropped: drop.size, check_failed: failed,
    splits: splits.slice(0, 10).map(s => ({ node: s.node, name: g.nodes.get(s.node)?.name, why: String(s.why ?? '').slice(0, 160) })) } };
}

/** Personas: each pair of a persona answer is written as a notes line on BOTH nodes (Story Atom has no persona relation). */
async function writePersonas(ctx, tally, personas, g) {
  if (!personas?.length) return;
  const lines = new Map();
  const add = (id, line) => { if (!lines.has(id)) lines.set(id, []); lines.get(id).push(line); };
  for (const { a, b } of personas) {
    add(a, `persona of ${g.nodes.get(b)?.name ?? b} (${b})`);
    add(b, `persona of ${g.nodes.get(a)?.name ?? a} (${a})`);
  }
  await writeNotes(ctx, tally, lines);
}

/** time_of_day: one call; its changes are expanded to one reading per time point. */
async function todRow(ctx, g, ev) {
  const nodes = g.byKind('time_of_day');
  const tps = scopedTps(ctx, g);
  if (!tps.length) return { readings: new Map(), groups: [], stats: {} };
  const citing = new Map();
  for (const n of nodes) for (const t of n.time_points) if (!citing.has(t)) citing.set(t, n.name);
  const current = t => t.time_of_day ?? t.fields?.time_of_day ?? citing.get(t.id);
  const tpView = t => ({ id: t.id, text: t.text, ...(current(t) ? { time_of_day: current(t) } : {}) });
  const body = { time_points: tps.map(tpView), nodes: nodes.map(n => { const e = ev(n.id); return { node: n.id, name: n.name, appears_in: e.appears_in, first: e.first, last: e.last }; }) };
  const valid = new Set(nodes.map(n => n.id)), nameOf = id => g.nodes.get(id)?.name ?? id, tpIds = tps.map(t => t.id);
  const read = d => (d ? { readings: expandReadings(d.changes, tpIds), groups: normGroups(d.groups, valid, nameOf) } : null);
  const S = read(await callBinding(ctx, { round: 1, kind: 'time_of_day', job: 'time_of_day', body }));
  return S ? { readings: S.readings, groups: S.groups, stats: {} } : { readings: new Map(), groups: [], stats: { failed: true } };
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
  const canon = canonicalMap(g);
  const facts = build(g);
  const have = new Set(g.semantic.map(s => `${s.node}|${s.relation}|${s.target}`));
  const byNode = new Map();
  for (const s of g.semantic) {
    if (!byNode.has(s.node)) byNode.set(s.node, []);
    byNode.get(s.node).push(s);
  }
  const label = t => g.nodes.get(t)?.name ?? t;
  const perNode = [], noteLines = new Map();
  const noteOn = (id, line) => { if (!noteLines.has(id)) noteLines.set(id, []); noteLines.get(id).push(line); };
  const touched = new Set(facts.keys());
  for (const s of g.semantic) {
    if (['spoken_by', 'done_by', 'involves'].includes(s.relation) && canon(s.target) !== s.target) touched.add(s.node);
  }
  for (const id of touched) {
    const n = g.nodes.get(id);
    if (!n) continue;
    const list = [...(facts.get(id) ?? [])];
    const entries = [], prior = byNode.get(id) ?? [];
    // Upgrade or evict stale Stage 1 non-canonical or superseded speaker/doer links
    const canonSpeaker = list.find(f => f.relation === 'spoken_by' && f.text_only === undefined && g.nodes.has(f.target) && id !== f.target)?.target ?? null;
    for (const s of prior) {
      if (!['spoken_by', 'done_by', 'involves'].includes(s.relation)) continue;
      const cTarget = canon(s.target);
      const staleSpeaker = s.relation === 'spoken_by' && canonSpeaker && s.target !== canonSpeaker;
      const nonCanon = cTarget !== s.target && g.nodes.has(cTarget) && id !== cTarget;
      if (staleSpeaker || nonCanon) {
        entries.push({ node: id, expected_version: n.version, operation: 'remove', relation: s.relation, target: s.target, time_points: s.time_points?.length ? s.time_points : n.time_points, ...(s.position ? { position: s.position } : {}) });
        have.delete(`${id}|${s.relation}|${s.target}`);
        if (nonCanon && !staleSpeaker && !list.some(f => f.relation === s.relation && f.target === cTarget)) {
          list.push({ relation: s.relation, target: cTarget, time_points: s.time_points, ...(s.position ? { position: s.position } : {}) });
        }
      }
    }
    for (const f of list) {
      if (f.text_only !== undefined) { noteOn(id, `${f.relation}: ${label(f.text_only)}`); continue; }
      const target = ['spoken_by', 'done_by', 'involves'].includes(f.relation) ? canon(f.target) : f.target;
      const key = `${id}|${f.relation}|${target}`;
      if (!g.nodes.has(target) || id === target) { noteOn(id, `${f.relation}: ${label(target)}`); continue; }
      if (have.has(key)) continue;   // already in the graph: nothing to write twice
      have.add(key);
      entries.push({ node: id, expected_version: n.version, operation: 'add', relation: f.relation, target, time_points: f.time_points ?? n.time_points, ...(f.position ? { position: f.position } : {}) });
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
  for (let gr of groups) {
    // names only: a mention node is never a member, a survivor or the name of an identity (the name always wins)
    let members = gr.members.filter(id => g.nodes.get(id)?.kind === 'characters' && !castMention(g.nodes.get(id).name));
    if (castMention(gr.canonical)) {
      const named = members.map(id => String(g.nodes.get(id).name ?? '')).sort((a, b) => b.length - a.length)[0];
      if (!named) continue;
      gr = { ...gr, canonical: named };
    }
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

// ---------------------------------------------------------------- places: the pyramid (directive 59)
const PLACE_NOTE = 'parent (Binding Round 1)';
const quoteOf = s => String(s ?? '').replace(/\s+/g, ' ').trim().slice(0, 300);
const tokenKey = s => nameTokens(s).sort().join(' ');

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
  return !POSSESSIVE.test(s) || BUILDING.has(canonicalKey(s).split(' ').at(-1));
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

/** Parent candidates from possessive names with a node chain, built in code (the same claim check as the answers). */
export function possessiveCands(g, canon = x => x) {
  const out = [];
  for (const n of g.byKind('locations')) {
    if (mentionClassOf(n.name) || canon(n.id) !== n.id || !POSSESSIVE.test(String(n.name))) continue;
    for (const m of nameEvidenceOf(g, n.id, canon).filter(e => e.via === 'possessive')) {
      const chain = chainFor(g, n.id, m.id);
      if (chain) out.push({ node: n.id, parent: m.id, evidence: chain, time_point: g.tps[n.idx[0]]?.id ?? '', via: 'possessive chain' });
    }
  }
  return out;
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

/** Location evidence for one location in Round 1: the plain evidence, the name evidence, the context and, where the nearby text names no other place, the wide window. */
export function locationEvidence(g, ev, canon = x => x) {
  const named = g.byKind('locations').filter(n => !mentionClassOf(n.name));
  return id => {
    const picks = pickIdx(g.nodes.get(id));
    const others = named.filter(n => n.id !== id).map(n => n.name);
    let wide = null;
    for (const i of picks) {
      if (namesAny(windowAt(g, i).map(t => t.text).join(' '), others)) continue;
      wide = { time_point: g.tps[i].id, text: windowAt(g, i, WIDE).map(t => `[${t.id}] ${String(t.text ?? '').replace(/\s+/g, ' ').trim()}`).join('\n') };
      break;
    }
    // a possessive match carries its node chain (null when the graph does not back it): the answer may use it, the claim check takes it
    const name_evidence = nameEvidenceOf(g, id, canon).map(e => (e.via === 'possessive' ? { ...e, chain: chainFor(g, id, e.id) } : e));
    return { ...ev(id), name_evidence, context: contextAt(g, picks, id), ...(wide ? { wide } : {}) };
  };
}

// ---------------------------------------------------------------- directive 65: name cleanup in code, sub-places are children
const SCENE_PREFIX = /^(?:int\s*\.?\s*\/\s*ext\.?|ext\s*\.?\s*\/\s*int\.?|int\.?|ext\.?)\s+/i;
const TIME_SUFFIX = /\s*[-–—]\s*(?:day|night|dusk|dawn|morning|afternoon|evening|continuous|cont'?d|later|sunrise|sunset|moments later|same time)\s*\.?$/i;
/** The canonical key of a place name: case-folded, scene-heading prefix (INT. / EXT. / INT/EXT.) and time-of-day suffix (- NIGHT) removed, punctuation trimmed. */
export function canonicalKey(name) {
  let s = String(name ?? '').normalize('NFKC').replace(/[’‘]/g, "'").trim();
  for (let k = 0; k < 3; k++) { const before = s; s = s.replace(SCENE_PREFIX, '').replace(TIME_SUFFIX, '').trim(); if (s === before) break; }
  return normName(s.replace(/['"`()[\],;:!?]+/g, ' '));
}
/** The head word of a canonical key (its last word): 'side stairs' -> 'stairs'. */
const headOf = name => canonicalKey(name).split(' ').at(-1) ?? '';
/** Words that name a part of a bigger place: a booth is in the bar, the stairs are in the house. */
export const SUB_PLACE_WORDS = new Set(['booth', 'booths', 'counter', 'kitchen', 'stairs', 'steps', 'sidewalk', 'sidewalks', 'doorway', 'door', 'window',
  'aisle', 'stockroom', 'table', 'landing', 'bathroom', 'bedroom', 'attic', 'porch', 'corner', 'room', 'hallway', 'hall', 'garden', 'stoop', 'lobby',
  'alley', 'patio', 'balcony', 'stool', 'stools', 'outside']);
export const isSubPlaceName = name => SUB_PLACE_WORDS.has(headOf(name));
/**
 * True when a is a part of b: b's name is named in a's slash or possessive name ('THE LAST LIGHT / SIDE STAIRS' inside THE LAST LIGHT BAR),
 * or a is a part word (booth, kitchen, stairs, sidewalk) and b is not. Word overlap alone is never enough ('JULIE APARTMENT' and 'APARTMENT').
 */
export function isSubPlace(g, a, b, canon = x => x) {
  const na = g.nodes.get(a), nb = g.nodes.get(b);
  if (!na || !nb || a === b) return false;
  if (nameEvidenceOf(g, a, canon).some(e => e.id === canon(b))) return true;
  return isSubPlaceName(na.name) && !isSubPlaceName(nb.name) && canonicalKey(na.name) !== canonicalKey(nb.name);
}

/**
 * Same key = one family, no model call: non-slash location names with the same canonical key (scene-heading and time-of-day wording
 * removed) are one place. Returns the groups (same_as, canonical = the fullest name) and the members the model row leaves out.
 */
export function nameFamilies(g) {
  const byKey = new Map();
  for (const n of g.byKind('locations')) {
    if (mentionClassOf(n.name) || String(n.name ?? '').includes('/')) continue;
    const k = canonicalKey(n.name);
    if (k) byKey.set(k, [...(byKey.get(k) ?? []), n.id]);
  }
  const groups = [], drop = new Set();
  for (const [key, members] of byKey) {
    if (members.length < 2) continue;
    const { names, counts } = namesOf(g.nodes, members);
    const canonical = bestName(names, counts);
    groups.push({ canonical, members, evidence: `same place after name cleanup (key "${key}")` });
    const keep = pickCanonical({ canonical, members }, g.nodes);
    for (const id of members) if (id !== keep) drop.add(id);
  }
  return { groups, drop };
}

/**
 * Short-form characters (names.mjs shortFormGroups): one group per short form family, no model call. Canonical = bestName of the
 * member names; the members that are not the canonical node are left out of the round 1 character list, so the model sees one node.
 */
export function shortFormFamilies(g) {
  const nodes = g.byKind('characters').filter(n => !castMention(n.name));
  const groups = [], drop = new Set();
  for (const ids of shortFormGroups(nodes.map(n => ({ id: n.id, name: n.name })))) {
    const { names, counts } = namesOf(g.nodes, ids);
    const canonical = bestName(names, counts);
    groups.push({ canonical, members: ids, evidence: 'short form of the full name' });
    const keep = pickCanonical({ canonical, members: ids }, g.nodes);
    for (const id of ids) if (id !== keep) drop.add(id);
  }
  return { groups, drop };
}

/** Before and after the name cleanup: the place name families (non-slash, non-mention locations) with more than one member. */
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

/**
 * Same_as proposals between places whose names differ in key, where one is a part of the other (a sub-place): that member is written as
 * part_of the bigger place instead (a parent candidate with the group's evidence), not merged. Returns the groups without those members
 * and the parent candidates {node, parent, evidence, time_point}. Nothing is dropped: a group left with one member is gone, its text stays in the evidence.
 */
export function splitSubPlaces(g, groups, ev, canon = x => x) {
  const parents = [], out = [];
  for (const gr of groups) {
    const members = gr.members.filter(id => g.nodes.has(id));
    const keys = new Set(members.map(id => canonicalKey(g.nodes.get(id).name)));
    if (members.length < 2 || keys.size < 2) { out.push(gr); continue; }
    const subs = new Map();
    for (const a of members) {
      const big = members.find(b => b !== a && !subs.has(b) && isSubPlace(g, a, b, canon));
      if (big) subs.set(a, big);
    }
    if (!subs.size) { out.push(gr); continue; }
    for (const [sub, big] of subs) parents.push({ node: sub, parent: big, evidence: gr.evidence ?? '', time_point: ev(sub).first ?? '', via: 'same_as proposal' });
    const rest = members.filter(id => !subs.has(id));
    if (rest.length >= 2) out.push({ ...gr, members: rest });
  }
  return { groups: out, parents };
}

/**
 * The pyramid rule (directive 59), pure. cands: [{node, parent (text), evidence (text), time_point, ...}] from every answer.
 * env: {placeOf(nodeId) -> place id | null, existingParent(place) -> place id | null, tpOf(cand) -> time point id,
 *       resolve(text) -> {id: place id} | {name: new place name} | null}.
 * EXP-021 (EJ, 2026-10-26; vault Rule-No-Code-Checks): the graph is purely semantic and the model's parent lands as given. No
 * evidence, quote, self-parent or cycle check; each edge is written on the node the model named, to the node it named (no remap to
 * a merged identity); a later pass replaces an earlier
 * parent. A place holds one parent: when answers differ, the parent most answers gave is written and the others are text on the node.
 * Returns {winners: [{place, parent: {id}|{name}, cand, votes, tp}], losers: [{place, cand, votes, reason}]}.
 */
export function planPyramid(cands, env) {
  const winners = [], losers = [], groups = new Map(), votes = new Map(), claims = new Set();
  for (const c of Array.isArray(cands) ? cands : []) {
    if (!c || typeof c.node !== 'string' || typeof c.parent !== 'string' || !c.parent.trim()) continue;
    if (!env.placeOf(c.node)) continue;   // a location node
    const place = c.node;
    const vk = place + '|' + normName(c.parent);
    votes.set(vk, (votes.get(vk) ?? 0) + 1);   // every answer that gave this parent is a vote ...
    const claim = [c.node, normName(c.parent), normName(c.evidence), c.time_point ?? ''].join('|');
    if (claims.has(claim)) continue;            // ... but an identical claim is one candidate (one text line, not two)
    claims.add(claim);
    if (!groups.has(place)) groups.set(place, []);
    groups.get(place).push(c);
  }
  for (const [place, list] of groups) {
    const items = list.map(c => ({ c, votes: votes.get(place + '|' + normName(c.parent)) ?? 1 })).sort((a, b) => b.votes - a.votes);
    let wonText = null;
    for (const { c, votes: v } of items) {
      const rec = { place, cand: c, votes: v };
      if (wonText !== null && normName(c.parent) === wonText) continue;   // the same parent again: a vote for the written one
      if (wonText !== null) { losers.push({ ...rec, reason: 'one parent per place: the parent most answers gave was written' }); continue; }
      const named = !normName(c.evidence) && env.nameEvidence ? env.nameEvidence(c) : null;
      const cc = named ? { ...c, evidence: named } : c;
      const tp = env.tpOf ? env.tpOf(c) : c.time_point;
      const r = env.resolve(cc.parent, cc, tp);
      if (!r) { losers.push({ ...rec, reason: 'the parent name matches more than one place' }); continue; }
      wonText = normName(c.parent);
      if (r.name) { winners.push({ place, parent: { name: r.name }, cand: cc, votes: v, tp }); continue; }
      const pp = r.id;
      if (env.existingParent(place) !== pp) winners.push({ place, parent: { id: pp }, cand: cc, votes: v, tp });   // already its parent: nothing to write
    }
  }
  return { winners, losers };
}

/** Depth of every place in a parent map (place -> parent place): a top-level place is depth 1. Pure; used by the tests and the report. */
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

/** The env of planPyramid over one graph read (places = canonical location nodes, mention nodes included). */
export function parentEnv(g) {
  const canon = canonicalMap(g);
  const locs = g.byKind('locations');
  const placeOf = id => (g.nodes.get(id)?.kind === 'locations' ? canon(id) : null);
  return {
    placeOf,
    existingParent: place => { const p = g.nodes.get(place)?.fields?.parent; return typeof p === 'string' && g.nodes.has(p) ? p : null; },
    // the moment a claim is written at: the cited time point, else the node's first
    tpOf: c => (g.tpIdx.has(c.time_point) ? c.time_point : (g.nodes.get(c.node)?.time_points ?? [])[0] ?? c.time_point),
    // directive 64: the claimed parent is one of the place's name matches (a slash or possessive name); the match is the evidence
    nameEvidence: c => {
      const ev = nameEvidenceOf(g, c.node, canon);
      const t = String(c.parent ?? '').trim();
      const hit = ev.find(e => (g.nodes.has(t) && canon(t) === e.id) || nameKey(e.name) === nameKey(t));
      if (!hit) return null;
      // a possessive name is evidence only with its node chain (the owner's place, or the owner present, found in code)
      if (hit.via === 'possessive') return chainFor(g, c.node, hit.id);
      return `name "${hit.part}" names ${hit.name} (${hit.via})`;
    },
    resolve: text => {
      const t = String(text).trim();
      if (g.nodes.get(t)?.kind === 'locations') return { id: t };   // the node the model named
      const byName = uniq(locs.filter(n => nameKey(n.name) === nameKey(t)).map(n => canon(n.id)));
      if (byName.length === 1) return { id: byName[0] };
      if (byName.length > 1) return null;
      const tk = tokenKey(t);
      const byTokens = uniq(locs.filter(n => tk && tokenKey(n.name) === tk).map(n => canon(n.id)));
      if (byTokens.length === 1) return { id: byTokens[0] };
      if (byTokens.length > 1) return null;
      return { name: t };   // a place the model names that is not a node yet: a new place
    },
  };
}

/**
 * Writes the parents of Round 1 (after the groups and the mentions, so places are canonical): planPyramid over the candidates,
 * new named places created first (one node per name, born_from the child's allowed parents), then one `parent` value per place
 * (story_atom_change, with the evidence line on the node). Every loser is text on its own node (notes). Nothing is dropped.
 */
export async function writeLocationParents(ctx, cands) {
  const tally = newTally('binding_1_parents');
  const stats = { candidates: cands.length, places: 0, winners: 0, new_places: 0, losers: 0, refused: {}, placed: 0, notes_written: 0 };
  if (!cands.length) { await recordWrite(ctx, 1, 'parents', tally, { stats }); return stats; }
  ctx.defs ??= await loadDefs();
  let g = await readGraph(ctx);
  const plan = planPyramid(cands, parentEnv(g));
  stats.places = new Set(cands.map(c => c.node)).size;

  const newNames = uniq(plan.winners.filter(w => w.parent.name).map(w => w.parent.name));
  const newIds = new Map();
  if (newNames.length) {
    const allowed = ctx.defs.allowedParents('locations');
    const before = new Set(g.nodes.keys());
    const forms = newNames.map(name => {
      const w = plan.winners.find(x => x.parent.name === name), child = g.nodes.get(w.place);
      const bornFrom = (g.parents[w.place] ?? []).filter(x => allowed.includes(g.nodes.get(x)?.kind));
      return {
        name, notes: `Named in the source as a place (Binding Round 1, parent of ${child?.name ?? w.place}): "${quoteOf(w.cand.evidence)}"`,
        time_points: [w.tp], ...(bornFrom.length ? { born_from: bornFrom } : {}),
      };
    });
    await send(ctx, tally, { locations: forms }, { sc: g.raw });
    g = await readGraph(ctx);
    for (const name of newNames) {
      const hit = [...g.nodes.values()].find(n => n.kind === 'locations' && !before.has(n.id) && n.name === name);
      if (hit) newIds.set(name, hit.id);
    }
    stats.new_places = newIds.size;
  }

  const lines = new Map(), entries = [];
  const noteOn = (id, line) => { if (!lines.has(id)) lines.set(id, []); lines.get(id).push(line); };
  const placed = [];
  for (const w of plan.winners) {
    const parentId = w.parent.id ?? newIds.get(w.parent.name);
    const n = g.nodes.get(w.place);
    if (!parentId || !n) { plan.losers.push({ place: w.place, cand: w.cand, votes: w.votes, reason: 'new place was not created' }); continue; }
    placed.push({ place: w.place, parent: parentId, tp: w.tp, cand: w.cand, votes: w.votes });
  }
  stats.losers = plan.losers.length;
  for (const l of plan.losers) stats.refused[l.reason] = (stats.refused[l.reason] ?? 0) + 1;
  // a candidate that lost to a winner is text on its own node; a winner's evidence is on the node that carries the parent
  for (const l of plan.losers) {
    const tail = `${l.cand.parent} not kept (${l.reason})${normName(l.cand.evidence) ? ` - "${quoteOf(l.cand.evidence)}"` : ''}`;
    noteOn(l.cand.node, `${PLACE_NOTE} candidate: ${tail}`);
  }
  for (const p of placed) {
    const n = g.nodes.get(p.place), pn = g.nodes.get(p.parent);
    const line = `${PLACE_NOTE}: ${pn?.name ?? p.parent} (${p.parent}) - "${quoteOf(p.cand.evidence)}" at ${p.tp}`;
    entries.push({ node: p.place, expected_version: n.version, parent: p.parent, ...(hasNote(n, line) ? {} : { notes: line }) });
  }
  stats.winners = placed.length;
  stats.placed = entries.length;
  const read = { sc: g.raw };
  for (const part of chunkOf(entries, WRITE_CHUNK)) await send(ctx, tally, { locations: part }, read);
  await writeNotes(ctx, tally, lines);
  stats.notes_written = tally.notes_written;
  stats.written = tally.written;
  stats.rejected = tally.rejected;
  await recordWrite(ctx, 1, 'parents', tally, {
    stats,
    winners: placed.map(p => ({ place: p.place, parent: p.parent, time_point: p.tp, votes: p.votes, evidence: quoteOf(p.cand.evidence) })),
    losers: plan.losers.map(l => ({ node: l.cand.node, place: l.place, parent_text: l.cand.parent, reason: l.reason, votes: l.votes })),
  });
  return stats;
}

// ---------------------------------------------------------------- resume (RESUME-CONTRACT.md)
// ctx.checkpoint = {get(key), async set(key, val)} (studio/run-journal.mjs). Absent = today's behaviour exactly.
// Keys: binding.p<pass>.r<round>.answers | .w.<step> | .done, and binding.done. Stored values are plain JSON.
const SKIPPED = Symbol('skipped');
const rkey = (pass, round, tail) => `binding.p${pass}.r${round}.${tail}`;
/** Plain JSON for the checkpoint: a Map or Set becomes its entries array under a tag; unpackJson restores it. */
const packJson = v => JSON.parse(JSON.stringify(v, (_, x) => (x instanceof Map ? { __map: [...x] } : x instanceof Set ? { __set: [...x] } : x)));
function unpackJson(x) {
  if (Array.isArray(x)) return x.map(unpackJson);
  if (!x || typeof x !== 'object') return x;
  const keys = Object.keys(x);
  if (keys.length === 1 && keys[0] === '__map') return new Map(x.__map.map(([k, v]) => [unpackJson(k), unpackJson(v)]));
  if (keys.length === 1 && keys[0] === '__set') return new Set(x.__set.map(unpackJson));
  return Object.fromEntries(keys.map(k => [k, unpackJson(x[k])]));
}
/** A row that failed: its guard gave the fallback (stats.error or error: true). A failed row is never stored. */
const failedRow = r => r?.stats?.error === true || r?.error === true;
/** Re-runs of a failed row in this process after its first try (config.bindingRowRetries, default 2). */
const retriesOf = ctx => Math.max(0, Math.floor(Number(ctx.config?.bindingRowRetries ?? 2)) || 0);
/**
 * A model wave: specs = {name: () => row} run in parallel. Rows already stored under key are reused with no model call; only the
 * missing rows run. A failed row is run again in this process, only that row, up to retriesOf(ctx) times. After each attempt the
 * good rows are stored (a failed row is not, so a resume runs it again). Returns {rows, failed} with failed = the names of the rows
 * still failing after the retries; null when aborted.
 */
async function wave(ctx, key, specs) {
  const saved = ctx.checkpoint?.get(key) ?? {};
  const names = Object.keys(specs);
  const have = names.filter(n => saved[n] !== undefined);
  if (have.length) ctx.report?.({ type: 'step_skipped', key, rows: have });
  const rows = Object.fromEntries(have.map(n => [n, unpackJson(saved[n])]));
  let todo = names.filter(n => saved[n] === undefined);
  for (let attempt = 0; todo.length && attempt <= retriesOf(ctx); attempt++) {
    const ran = await Promise.all(todo.map(n => specs[n]()));
    todo.forEach((n, i) => { rows[n] = ran[i]; });
    if (ctx.signal?.aborted) return null;
    const good = names.filter(n => rows[n] !== undefined && !failedRow(rows[n]));
    if (good.length > have.length) await ctx.checkpoint?.set(key, packJson(Object.fromEntries(good.map(n => [n, rows[n]]))));
    todo = todo.filter(n => failedRow(rows[n]));
  }
  return { rows, failed: todo };
}
/** A round with a failed row is not finished: its write steps do not run, its .done key is not set, and runBinding stops (resume redoes the failed rows). */
const incompleteRound = (round, pass, failed) => new Error(`binding round ${round} (pass ${pass}) incomplete: ${failed.join(', ')} failed; resume the run to redo only those rows`);
/** One write step: skipped when its key is set; else it runs under guard and its key is set only when it did not throw. */
async function step(ctx, key, label, fn, failed = undefined) {
  if (ctx.checkpoint?.get(key) !== undefined) { ctx.report?.({ type: 'step_skipped', key }); return SKIPPED; }
  const r = await guard(ctx, label, async () => ({ value: await fn() }), null);
  if (!r) return failed;
  await ctx.checkpoint?.set(key, true);
  return r.value;
}
const kept = r => (r === SKIPPED ? null : r);   // a step skipped in this process has no counts here (its counts were in the earlier run)
/** A round: its stored result when its .done key is set (skipped), else it runs now. fresh = it ran in this process. */
async function roundOnce(ctx, key, run) {
  const stored = ctx.checkpoint?.get(key);
  if (stored !== undefined) { ctx.report?.({ type: 'step_skipped', key }); return { result: unpackJson(stored), fresh: false }; }
  return { result: await run(), fresh: true };
}
/** Round finished: its small result is stored under its .done key (never for an aborted run). */
async function markDone(ctx, key, result) {
  if (!ctx.signal?.aborted) await ctx.checkpoint?.set(key, packJson(result));
}

// ---------------------------------------------------------------- round 1
/** The second go over the time points, right after they go up: each one judges its neighbours, so every wave after this has the clue. */
async function presenceLast(ctx) {
  const t = newTally('binding_3_presence');
  let seen = null;
  const wrote = await step(ctx, 'binding.presence', 'time point presence', async () => {
    seen = await runPresenceWave(ctx, await readGraph(ctx));
    for (const part of chunkOf(seen.entries, TOD_CHUNK)) await send(ctx, t, { time_point: part });
  });
  if (wrote !== SKIPPED) await recordWrite(ctx, 3, 'presence', t, { moments: seen?.entries.length ?? 0, calls: seen?.calls ?? 0 });
}

async function flowFirst(ctx, pass) {
  const t = newTally('binding_1_flow');
  let flowed = null;
  const key = rkey(pass, 1, 'w.flow');
  const wrote = await step(ctx, key, 'time point flow', async () => {
    flowed = await runFlowWave(ctx, await readGraph(ctx));
    for (const part of chunkOf(flowed.entries, TOD_CHUNK)) await send(ctx, t, { time_point: part });
  });
  if (wrote !== SKIPPED) await recordWrite(ctx, 1, 'flow', t, { moments: flowed?.entries.length ?? 0, calls: flowed?.calls ?? 0 });
  return { moments: flowed?.entries.length ?? 0, calls: flowed?.calls ?? 0, written: t.written, rejected: t.rejected };
}

async function runRound1(ctx, pass) {
  const flow = pass === 1 && ctx.config?.timePointFlow ? await flowFirst(ctx, pass) : null;
  const g = await readGraph(ctx);
  ctx.defs ??= await loadDefs();
  ctx.snap = makeSnap(ctx.defs, g);   // Tier 2 of every round 1 call (including the mention and merge check calls)
  const ev = makeEvidence(g);
  const M = await import('./mentions.mjs');
  const out = flow ? { flow } : {};
  // one wave: grouping calls per kind and the mention calls (pronouns, vague mentions) for characters and locations, all in parallel
  const noMentions = { mentions: [], decisions: [], calls: 0, error: true };
  const wv = await wave(ctx, rkey(pass, 1, 'answers'), {
    chars: () => guard(ctx, 'characters', () => kindRow(ctx, g, ev, 'characters'), { groups: [], stats: { error: true } }),
    locs: () => guard(ctx, 'locations', () => kindRow(ctx, g, ev, 'locations'), { groups: [], stats: { error: true } }),
    tod: () => guard(ctx, 'time_of_day', () => todRow(ctx, g, ev), { readings: new Map(), groups: [], stats: { error: true } }),
    charMentions: () => guard(ctx, 'character mentions', () => M.mentionRow(ctx, g, 'characters'), noMentions),
    locMentions: () => guard(ctx, 'location mentions', () => M.mentionRow(ctx, g, 'locations'), noMentions),
  });
  if (!wv) return out;
  if (wv.failed.length) return { ...out, incomplete: wv.failed };
  const { chars, locs, tod, charMentions, locMentions } = wv.rows;
  for (const row of [chars, locs, tod]) row.groups = scopedGroups(ctx, g, row.groups);
  const brief = groups => groups.map(({ canonical, members }) => ({ canonical, members }));
  // EXP-021 (vault Rule-No-Code-Checks): the model's place groups are written as merged, and only the model's answers are parents;
  // code no longer splits a group into a parent (directive 65) or adds possessive-name parents of its own
  out.name_families = familyStats(g);
  // directive 59: every parent candidate of the wave (grouping answers, location mention answers)
  const parentCands = [...(locs.raw?.parents ?? []), ...M.mentionParentCands(locMentions)];

  const w = tail => rkey(pass, 1, 'w.' + tail);
  let t = newTally('binding_1_characters');
  const wrote = await step(ctx, w('characters'), 'write characters', () => writeCharacterGroups(ctx, t, chars.groups));
  const wrotePersonas = await step(ctx, w('personas'), 'write personas', () => writePersonas(ctx, t, chars.personas, g));
  if (wrote !== SKIPPED || wrotePersonas !== SKIPPED) await recordWrite(ctx, 1, 'characters', t, { groups: brief(chars.groups), personas: chars.personas?.length ?? 0, stats: chars.stats });
  out.characters = { groups: chars.groups.length, personas: chars.personas?.length ?? 0, written: t.written, rejected: t.rejected, stats: chars.stats };

  t = newTally('binding_1_locations');
  const wroteLocs = await step(ctx, w('locations'), 'write locations', () => writeFacts(ctx, t, gg => sameAsFacts(gg, locs.groups)));
  if (wroteLocs !== SKIPPED) await recordWrite(ctx, 1, 'locations', t, { groups: brief(locs.groups), stats: locs.stats });
  out.locations = { groups: locs.groups.length, written: t.written, rejected: t.rejected, stats: locs.stats };

  // Wave 3: the time points with no location are placed among the locations just bound (PREGRAPH_TWO_WAVE_LOCATIONS).
  if (ctx.config?.twoWaveLocations) {
    t = newTally('binding_1_locationless');
    let placed = null;
    const wroteW3 = await step(ctx, w('locationless'), 'place locationless time points', async () => {
      placed = await runLocationlessWave(ctx, g, locs.groups);
      for (const part of chunkOf(placed.entries, TOD_CHUNK)) await send(ctx, t, { time_point: part });
    });
    if (wroteW3 !== SKIPPED) await recordWrite(ctx, 1, 'locationless', t, { placed: placed?.entries.length ?? 0, calls: placed?.calls ?? 0 });
    out.locationless = { placed: placed?.entries.length ?? 0, calls: placed?.calls ?? 0, written: t.written, rejected: t.rejected };
  }

  t = newTally('binding_1_time_of_day');
  const entries = [...tod.readings].filter(([time_point]) => inScope(ctx, time_point)).map(([time_point, time_of_day]) => ({ time_point, time_of_day }));
  const wroteTp = await step(ctx, w('time_point'), 'write time_point', async () => {
    for (const part of chunkOf(entries, TOD_CHUNK)) await send(ctx, t, { time_point: part });
  });
  const wroteTod = await step(ctx, w('time_of_day'), 'write time_of_day', () => writeFacts(ctx, t, gg => sameAsFacts(gg, tod.groups)));
  if (wroteTp !== SKIPPED || wroteTod !== SKIPPED) await recordWrite(ctx, 1, 'time_of_day', t, { readings: entries.length, groups: brief(tod.groups), stats: tod.stats });
  out.time_of_day = { readings: entries.length, groups: tod.groups.length, written: t.written, rejected: t.rejected, stats: tod.stats };

  // mentions after the groups, so every resolution points at the canonical identity; then what is still open is marked (extras)
  out.mentions = {};
  for (const [kind, row] of [['characters', charMentions], ['locations', locMentions]]) {
    out.mentions[kind] = kept(await step(ctx, w(`mentions_${kind}`), `write ${kind} mentions`, () => M.writeMentions(ctx, kind, row), { error: true }));
  }
  // after the mentions: places are canonical, so every parent lands on the one place it belongs to
  out.parents = kept(await step(ctx, w('parents'), 'write location parents', () => writeLocationParents(ctx, parentCands), { error: true }));
  out.marked = kept(await step(ctx, w('marked'), 'mark unresolved', () => M.markUnresolved(ctx), { error: true }));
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


/** Dialogue / action: stretches of 40 time points, one call per stretch. Returns facts and counts. */
async function stretchRow(ctx, g, ev, canon, cfg) {
  const nodes = g.byKind(cfg.kind);
  const facts = new Map(), stats = { stretches: 0, unresolved: 0, noted: 0, lines: 0, inherited: 0, noted_by_reason: {} };   // unresolved stays 0: an owner that does not resolve is written as text (noted)
  if (!nodes.length) return { facts, stats };
  const entities = canonicalEntities(g, canon, cfg.rosterKinds);
  const nameOf = id => g.nodes.get(id)?.name ?? id;
  const spans = stretches(g.tps.length, STRETCH, (s, e) => nodes.some(n => n.idx.some(i => i >= s && i <= e)))
    .filter(([s, e]) => !ctx.scope || g.tps.slice(s, e + 1).some(t => ctx.scope.has(t.id)));
  const results = await Promise.all(spans.map(async ([s, e], k) => {
    // Add Source: a fact is written only at a time point in the scope; a node with none there in this stretch is not asked about
    const atOf = n => n.time_points.filter(t => { const i = g.tpIdx.get(t); return i >= s && i <= e && inScope(ctx, t); });
    const inside = nodes.filter(n => n.idx.some(i => i >= s && i <= e) && atOf(n).length > 0);
    const source = g.tps.slice(s, e + 1).map(t => ({ id: t.id, text: t.text }));
    const prevCtx = s > 0 ? g.tps.slice(Math.max(0, s - ROSTER_PAD), s).map(t => ({ id: t.id, text: t.text })) : [];
    const nextCtx = e < g.tps.length - 1 ? g.tps.slice(e + 1, Math.min(g.tps.length, e + 1 + ROSTER_PAD)).map(t => ({ id: t.id, text: t.text })) : [];
    const roster = rosterIn(g, entities, s - ROSTER_PAD, e + ROSTER_PAD, cfg.kind === 'action');
    const rosterSet = new Set(roster.map(r => r.node));
    const owners = ownerResolver(g, canon, entities, rosterSet);
    const res = await resolveOnce(ctx, {
      round: 2, kind: cfg.kind, job: `${cfg.kind}_${k + 1}`,
      body: { ...(prevCtx.length ? { prev_context: prevCtx } : {}), source, ...(nextCtx.length ? { next_context: nextCtx } : {}), [cfg.bodyKey]: inside.map(n => ({ node: n.id, text: n.name, at: atOf(n) })), [cfg.rosterKey]: roster },
      valid: new Set(inside.map(n => n.id)), nameOf,
      groupKeys: ['continuations'], itemKeys: [cfg.itemKey],
    });
    return { res, owners };
  }));
  const taken = new Map(), seenSame = new Set();
  for (const { res, owners } of results) {
    stats.stretches++;
    for (const e of res.merged[cfg.itemKey] ?? []) {
      for (const f of cfg.facts(e, owners, why => { stats.noted++; const r = why || 'unknown'; stats.noted_by_reason[r] = (stats.noted_by_reason[r] ?? 0) + 1; })) {
        const textOnly = f.text_only !== undefined;
        const slot = textOnly ? `${e.node}|text|${f.relation}|${f.text_only}` : f.relation === 'spoken_by' ? `${e.node}|spoken_by` : `${e.node}|${f.relation}|${f.target}`;
        if (taken.has(slot)) {
          // the same fact again is a no-op; a different speaker for a line that has one is kept as text, not dropped
          if (!textOnly && f.relation === 'spoken_by' && taken.get(slot) !== f.target) { factsFor(facts, e.node, { relation: 'spoken_by', text_only: nameOf(f.target) }); stats.lines++; }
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
  // A piece of one continuous line / action with no owner of its own takes the owner from whichever piece in the continuation has one.
  for (const { res } of results) {
    for (const c of res.merged.continuations ?? []) {
      for (const rel of cfg.inherit) {
        const donor = c.members.find(m => (facts.get(m) ?? []).some(x => x.relation === rel && x.text_only === undefined));
        if (!donor) continue;
        const donorFacts = (facts.get(donor) ?? []).filter(x => x.relation === rel && x.text_only === undefined);
        for (const m of c.members) {
          if (m === donor) continue;
          const mine = facts.get(m) ?? [];
          if (mine.some(f => f.relation === rel && f.text_only === undefined)) continue;
          for (const f of donorFacts) { factsFor(facts, m, { ...f }); stats.inherited++; }
        }
      }
    }
  }
  return { facts, stats };
}

const DIALOGUE = {
  kind: 'dialogue', inherit: ['spoken_by'], rosterKinds: ['characters'], rosterKey: 'characters', bodyKey: 'dialogue', itemKey: 'lines',
  facts: (e, owners, miss) => {
    if (e.speaker === undefined || e.speaker === null || e.speaker === '') return [];
    const o = owners([e.speaker]);
    if (!o.length) { miss(owners.why(e.speaker)); return [{ relation: 'spoken_by', text_only: String(e.speaker) }]; }
    return [{ relation: 'spoken_by', target: o[0], ...(e.off_screen === true ? { position: 'off_screen' } : {}) }];
  },
};
const ACTION = {
  kind: 'action', inherit: ['done_by', 'involves'], rosterKinds: ['characters', 'props', 'locations'], rosterKey: 'roster', bodyKey: 'actions', itemKey: 'actions',
  facts: (e, owners, miss) => {
    const out = [], doneTargets = new Set();
    for (const [key, relation] of [['done_by', 'done_by'], ['involves', 'involves']]) {
      const raw = Array.isArray(e[key]) ? e[key] : [];
      const ok = owners(raw);
      raw.filter(id => !owners([id]).length).forEach(id => { miss(owners.why(id)); out.push({ relation, text_only: String(id) }); });
      for (const target of ok) {
        if (relation === 'done_by') doneTargets.add(target);
        else if (doneTargets.has(target)) continue;   // an entity already in done_by is not redundantly duplicated in involves
        out.push({ relation, target });   // a link to the node itself is written as text by writeFacts
      }
    }
    return out;
  },
};

const worn = n => (n.fields?.worn_by ?? n.worn_by ?? []).map(x => (typeof x === 'string' ? x : x?.id ?? x?.node)).filter(Boolean);

/** Wardrobe: chunked like round 1, one call per chunk; worn_by (level) per node, groups (same_as) after. */
async function wardrobeRow(ctx, g, ev, canon) {
  const nodes = g.byKind('wardrobe').filter(n => touchesScope(ctx, g, n.id));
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
      return { body: { nodes: chunk.map(n => ev(n.id)), characters: roster }, itemKeys: ['wardrobe'] };
    },
  });
  const updates = [];
  for (const e of res.items?.wardrobe ?? []) {   // no items when the row has no node
    const n = g.nodes.get(e.node), r = rosters.get(e.node);
    if (!n || !r) continue;
    const raw = Array.isArray(e.worn_by) ? e.worn_by : [];
    const ok = r.owners(raw);
    const notes = [];
    for (const id of raw) if (!r.owners([id]).length) { stats.noted++; const why = r.owners.why(id) || 'unknown'; stats.noted_by_reason[why] = (stats.noted_by_reason[why] ?? 0) + 1; notes.push(`worn_by: ${typeof id === 'string' ? id : JSON.stringify(id)}`); }
    const merged = uniq([...worn(n), ...ok]);
    if (merged.length > worn(n).length || notes.length) updates.push({ node: n.id, ...(merged.length > worn(n).length ? { worn_by: merged } : {}), ...(notes.length ? { notes: notes.join('\n') } : {}) });
  }
  return { updates, groups: res.groups, stats: { ...res.stats, ...stats } };
}

async function runRound2(ctx, pass) {
  const g = await readGraph(ctx);
  ctx.defs ??= await loadDefs();
  ctx.snap = makeSnap(ctx.defs, g);   // Tier 2 of every round 2 call (including the wardrobe reconcile)
  const ev = makeEvidence(g), canon = canonicalMap(g);
  const out = {};
  const wv = await wave(ctx, rkey(pass, 2, 'answers'), {
    dlg: () => guard(ctx, 'dialogue', () => stretchRow(ctx, g, ev, canon, DIALOGUE), { facts: new Map(), stats: { error: true } }),
    act: () => guard(ctx, 'action', () => stretchRow(ctx, g, ev, canon, ACTION), { facts: new Map(), stats: { error: true } }),
    ward: () => guard(ctx, 'wardrobe', () => wardrobeRow(ctx, g, ev, canon), { updates: [], groups: [], stats: { error: true } }),
  });
  if (!wv) return out;
  if (wv.failed.length) return { ...out, incomplete: wv.failed };
  const { dlg, act, ward } = wv.rows;

  const w = tail => rkey(pass, 2, 'w.' + tail);
  // level updates first (a level update must land in an earlier call than the semantic facts of the same node)
  let t = newTally('binding_2_levels');
  const wroteLevels = await step(ctx, w('levels'), 'write worn_by', async () => {
    const fresh = await readGraph(ctx);
    const entries = ward.updates.filter(u => fresh.nodes.has(u.node)).map(u => ({ node: u.node, expected_version: fresh.nodes.get(u.node).version, ...(u.worn_by ? { worn_by: u.worn_by } : {}), ...(u.notes ? { notes: u.notes } : {}) }));
    const read = { sc: fresh.raw };
    for (const part of chunkOf(entries, WRITE_CHUNK)) await send(ctx, t, { wardrobe: part }, read);
  });
  t.notes_written += ward.updates.filter(u => u.notes).reduce((n, u) => n + u.notes.split('\n').length, 0);
  if (wroteLevels !== SKIPPED) await recordWrite(ctx, 2, 'levels', t, { worn_by: ward.updates.length });
  out.levels = { worn_by: ward.updates.length, written: t.written, rejected: t.rejected };

  // then semantic facts from a fresh read (new versions)
  t = newTally('binding_2_semantic');
  t.unresolved = 0;   // nothing is dropped: an owner that does not resolve is written as notes text (stats.noted)
  const wroteSemantic = await step(ctx, w('semantic'), 'write semantic', () => writeFacts(ctx, t, gg => {
    const all = new Map();
    for (const m of [dlg.facts, act.facts]) for (const [id, list] of m) for (const f of list) factsFor(all, id, f);
    return sameAsFacts(gg, ward.groups, all);
  }));
  if (wroteSemantic !== SKIPPED) await recordWrite(ctx, 2, 'semantic', t, { dialogue: dlg.stats, action: act.stats, wardrobe: ward.stats });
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
 * Resume (ctx.checkpoint, RESUME-CONTRACT.md): binding.done -> the stage ran, its 'mvg' is reported again and nothing else runs;
 * a round whose .done key is set is skipped and its stored result used; see wave / step above for answers and write steps.
 */
export async function runBinding(input) {
  const ctx = { ...input, mode: 'binding', record: input.record ?? (async () => {}), report: input.report ?? (() => {}) };
  const cp = ctx.checkpoint;
  const finished = cp?.get('binding.done');
  if (finished !== undefined) {
    ctx.report({ type: 'step_skipped', key: 'binding.done' });
    ctx.report({ type: 'mvg', project: ctx.project, ...finished });
    return { round1: null, round2: null, mvg_ms: finished.ms_total };
  }
  const M = await import('./mentions.mjs');
  const row = (o) => guard(ctx, 'round row', () => M.emitLoop(ctx, o), null);
  // Nik (FINAL): TWO full passes, R1 -> R2 -> R1 -> R2; each round reads the graph fresh, so the second R1 sees the
  // owners R2 wrote. Calls inside a round run in parallel. config.bindingPasses / BINDING_PASSES sets the count.
  const passes = passesOf(ctx);
  let prev = await row({ loop: 'R0', round: 0, label: 'before Binding (Time Graph output)' });
  const t0 = Date.now(), ms = { round1: 0, round2: 0 };
  let round1 = null, round2 = null, t = t0;
  for (let pass = 1; pass <= passes; pass++) {
    const tag = pass === 1 ? '' : ` (pass ${pass})`;
    const k1 = rkey(pass, 1, 'done');
    const r1 = await roundOnce(ctx, k1, () => runRound1(ctx, pass));
    round1 = r1.result;
    let now = Date.now(); ms.round1 += now - t;
    prev = await row({ loop: pass === 1 ? 'R1' : `R1.${pass}`, round: 1, label: `Binding Round 1 (groups + mentions + parents)${tag}`, before: prev?.counts, wall_ms: now - t,
      extra: { pass, mentions: round1.mentions ?? null, parents: round1.parents ?? null } }) ?? prev;
    t = now;
    if (round1.incomplete) throw incompleteRound(1, pass, round1.incomplete);
    if (r1.fresh) await markDone(ctx, k1, round1);
    if (ctx.signal?.aborted) return { round1, round2, mvg_ms: null };
    const k2 = rkey(pass, 2, 'done');
    const r2 = await roundOnce(ctx, k2, () => runRound2(ctx, pass));
    round2 = r2.result;
    now = Date.now(); ms.round2 += now - t;
    prev = await row({ loop: pass === 1 ? 'R2' : `R2.${pass}`, round: 2, label: `Binding Round 2 (dialogue, action, wardrobe owners)${tag}`, before: prev?.counts, wall_ms: now - t, extra: { pass } }) ?? prev;
    t = now;
    if (round2.incomplete) throw incompleteRound(2, pass, round2.incomplete);
    if (r2.fresh) await markDone(ctx, k2, round2);
    if (ctx.signal?.aborted) return { round1, round2, mvg_ms: null };
  }
  if (ctx.config?.timePointPresence) await presenceLast(ctx);
  t = Date.now();
  const final = prev?.row ?? null;
  const done = {
    project: ctx.project, r1_loops: passes, r2_loops: passes, passes, marked: round1.marked?.marked ?? 0,
    unresolved_extras: final?.unresolved_extras ?? [], unresolved_locations: final?.unresolved_locations ?? [], at: new Date().toISOString(),
  };
  ctx.report({ type: 'binding_loops_done', ...done });
  await ctx.record({ kind: 'binding_loops_done', ...done });
  const mvg = { ms_round1: ms.round1, ms_round2: ms.round2, ms_total: t - t0 };
  ctx.report({ type: 'mvg', project: ctx.project, ...mvg });
  await ctx.record({ kind: 'mvg', project: ctx.project, ...mvg });
  await cp?.set('binding.done', mvg);
  return { round1, round2, mvg_ms: mvg.ms_total };
}

// Internals shared with the Round 1 mention calls (studio/skill/mentions.mjs).
export { readGraph, callBinding, makeSnap, writeCharacterGroups, writeFacts, writeNotes, send, newTally, recordWrite, guard, chunkOf, uniq };
