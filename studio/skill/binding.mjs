// Graph Binding, rounds 1 and 2 (stage2 mode 'binding').
// Round 1 binds identities inside a kind (characters, locations, props, time of day); round 2 binds the nodes that point at
// them (dialogue, action, wardrobe). Every model call is a DIRECT call (no Story Atom job loop); every binding call runs twice
// with identical input and a third tie-break call settles only what the two answers disagree on. Everything is written through
// story_atom_change. Nothing is ever retired, deleted, renamed or split: identities are expressed as born_from (characters) and
// same_as (every other kind), owners as spoken_by / done_by / involves / worn_by.
import { readFileSync } from 'node:fs';
import { answerOf } from '../pregraph.mjs';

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
const TOD_TIEBREAK_SHAPE = '{"readings":[{"time_point":"time point id","reading":"night"}],"groups":[{"canonical":"FULLEST NAME AS WRITTEN","members":["time of day node ids, at least two"],"why":"one short line"}]}';

// ---------------------------------------------------------------- prompts
const promptFile = name => readFileSync(new URL(`./prompts/binding_${name}.md`, import.meta.url), 'utf8').trim();
const fill = (text, vars) => text.replace(/\{\{(\w+)\}\}/g, (whole, k) => (k in vars ? vars[k] : whole));
const shapeOf = system => system.split('\n').find(l => l.startsWith('{"')) ?? '';
const tiebreakSystem = (kind, system) => fill(promptFile('tiebreak'), { KIND: kind, SHAPE: kind === 'time_of_day' ? TOD_TIEBREAK_SHAPE : shapeOf(system) });
const reconcileSystem = kind => fill(promptFile('reconcile'), { KIND: kind, ONE: ONE[kind] });

/** {name: exact system text} for every call type (used to post the prompts to the board). */
export function bindingPrompts() {
  const out = {};
  for (const kind of ['characters', 'locations', 'props', 'time_of_day', 'dialogue', 'action', 'wardrobe']) {
    const system = promptFile(kind);
    out[`binding_${kind}`] = system;
    out[`binding_tiebreak_${kind}`] = tiebreakSystem(kind, system);
  }
  for (const kind of Object.keys(ONE)) out[`binding_reconcile_${kind}`] = reconcileSystem(kind);
  return out;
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
  return { tps, tpIdx, nodes, byKind, parents: sc?.parents ?? {}, semantic: sc?.semantic ?? [] };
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

async function change(ctx, forms) {
  for (const key of Object.keys(forms)) if (FORBIDDEN.test(key)) throw new Error('binding never sends ' + key);
  try {
    const reply = await ctx.client.call('story_atom_change', { project_id: ctx.project, forms });
    const sc = reply?.structuredContent ?? {};
    return {
      written: sc.written ?? 0,
      rejected: [...(Array.isArray(sc.rejected) ? sc.rejected : []), ...(Array.isArray(sc.rejected_kinds) ? sc.rejected_kinds : [])],
      ...(reply?.isError ? { error: String(reply.content?.[0]?.text ?? 'refused').slice(0, 600) } : {}),
    };
  } catch (error) {
    return { written: 0, rejected: [], error: String(error.message).slice(0, 600) };
  }
}

const newTally = () => ({ written: 0, rejected: 0, sample: [], errors: [], skipped: 0, unresolved: 0 });
function add(t, r) {
  t.written += r.written; t.rejected += r.rejected.length;
  t.sample.push(...r.rejected.slice(0, 4));
  if (r.error) t.errors.push(r.error);
}

async function recordWrite(ctx, round, name, tally, decision) {
  const row = {
    kind: 'binding_write', stage: `binding_${round}_${name}`, mode: 'binding', round, project: ctx.project,
    written: tally.written, rejected: tally.rejected, rejected_sample: tally.sample.slice(0, 8), errors: tally.errors.slice(0, 4),
    skipped: tally.skipped, unresolved: tally.unresolved, decision, at: new Date().toISOString(),
  };
  ctx.report?.({ type: 'binding_write', mode: 'binding', round, phase: name, written: tally.written, rejected: tally.rejected, unresolved: tally.unresolved });
  await ctx.record(row);
}

/** One direct model call, up to 3 attempts while the answer does not parse to an object. */
async function callBinding(ctx, { round, kind, job, system, body }) {
  const { config, ask, record, project, signal } = ctx;
  const effort = config.bindingEffort ?? 'high';
  const prompt = JSON.stringify(body);
  const started = new Date(), t0 = Date.now();
  let attempts = 0, input = 0, output = 0, reasoning = 0, text = '', decision = null, outcome = 'unparsed';
  for (let i = 0; i < ATTEMPTS && !signal?.aborted; i++) {
    attempts++;
    let out;
    try {
      out = await ask({ model: config.repairModel, system, prompt, effort, maxTokens: config.repairMaxTokens, signal, config });
    } catch {
      outcome = 'failed';
      continue;
    }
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
  await record({
    kind: 'model', stage: `binding_${round}_${kind}`, mode: 'binding', round, job,
    provider: config.provider, model: config.repairModel, effort, project,
    input_tokens: input, output_tokens: output, total_tokens: input + output, reasoning_tokens: reasoning,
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
 * o: {round, kind, job, system, tbSystem, body, valid:Set, nameOf, evidenceOf, groupKeys:[], itemSpecs:{key: sig}, extra}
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
  const [A, B] = (await Promise.all(['a', 'b'].map(s => callBinding(ctx, { round: o.round, kind: o.kind, job: `${o.job}_${s}`, system: o.system, body: o.body })))).map(norm);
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
    round: o.round, kind: o.kind, job: `${o.job}_tiebreak`, system: o.tbSystem,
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
async function runChunkedRow(ctx, g, ev, { round, kind, nodes, system, rowSpec, itemKeys = [] }) {
  if (!nodes.length) return { groups: [], stats: { chunks: 0, disputed: 0 } };
  const tbSystem = tiebreakSystem(kind, system);
  const nameOf = id => g.nodes.get(id)?.name ?? id;
  const chunks = chunkOf(nodes, CHUNK);
  const results = await Promise.all(chunks.map((chunk, i) => {
    const spec = rowSpec(chunk, i);
    return resolveDoubled(ctx, {
      round, kind, job: chunks.length > 1 ? `${kind}_chunk${i + 1}` : kind, system, tbSystem,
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
  const decision = await callBinding(ctx, { round, kind, job: `${kind}_reconcile`, system: reconcileSystem(kind), body: { items: rItems, candidates } });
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
  round: 1, kind, nodes: g.byKind(kind), system: promptFile(kind),
  rowSpec: chunk => ({ body: { nodes: chunk.map(n => ev(n.id)), candidates: candidatesOf(chunk) } }),
});

/** time_of_day: one call (doubled), changes expanded to one reading per time point, tie-break on disputed time points and nodes. */
async function todRow(ctx, g, ev) {
  const nodes = g.byKind('time_of_day');
  if (!g.tps.length) return { readings: new Map(), groups: [], stats: {} };
  const system = promptFile('time_of_day'), tbSystem = tiebreakSystem('time_of_day', system);
  const citing = new Map();
  for (const n of nodes) for (const t of n.time_points) if (!citing.has(t)) citing.set(t, n.name);
  const current = t => t.time_of_day ?? t.fields?.time_of_day ?? citing.get(t.id);
  const tpView = t => ({ id: t.id, text: t.text, ...(current(t) ? { time_of_day: current(t) } : {}) });
  const body = { time_points: g.tps.map(tpView), nodes: nodes.map(n => { const e = ev(n.id); return { node: n.id, name: n.name, appears_in: e.appears_in, first: e.first, last: e.last }; }) };
  const valid = new Set(nodes.map(n => n.id)), nameOf = id => g.nodes.get(id)?.name ?? id, tpIds = g.tps.map(t => t.id);
  const [A, B] = (await Promise.all(['a', 'b'].map(s => callBinding(ctx, { round: 1, kind: 'time_of_day', job: `time_of_day_${s}`, system, body })))).map(d =>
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
      round: 1, kind: 'time_of_day', job: 'time_of_day_tiebreak', system: tbSystem,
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
      if (g.semantic.some(s => s.node === target && s.relation === 'same_as' && s.target === id)) continue;   // would close a loop
      factsFor(map, id, { relation: 'same_as', target });
    }
  }
  return map;
}

/** Read the graph fresh, turn facts (Map node -> [{relation, target, position?}]) into semantic_relation entries, chunks of 150 never splitting a node. */
async function writeFacts(ctx, tally, build) {
  const g = await readGraph(ctx);
  const facts = build(g);
  const have = new Set(g.semantic.map(s => `${s.node}|${s.relation}|${s.target}`));
  const perNode = [];
  for (const [id, list] of facts) {
    const n = g.nodes.get(id);
    if (!n) continue;
    const entries = [];
    for (const f of list) {
      const key = `${id}|${f.relation}|${f.target}`;
      if (!g.nodes.has(f.target) || have.has(key) || id === f.target) { tally.skipped++; continue; }
      have.add(key);
      entries.push({ node: id, expected_version: n.version, operation: 'add', relation: f.relation, target: f.target, time_points: f.time_points ?? n.time_points, ...(f.position ? { position: f.position } : {}) });
    }
    if (entries.length) perNode.push(entries);
  }
  let batch = [];
  const flush = async () => { if (batch.length) { add(tally, await change(ctx, { semantic_relation: batch })); batch = []; } };
  for (const entries of perNode) {
    if (batch.length && batch.length + entries.length > WRITE_CHUNK) await flush();
    batch.push(...entries);
  }
  await flush();
}

/** Characters: one identity parent per group (a member that already is the parent, else a new node), every other member born_from it. */
async function writeCharacterGroups(ctx, tally, groups) {
  if (!groups.length) return;
  let g = await readGraph(ctx);
  const plan = [];
  const fresh = [];
  for (const gr of groups) {
    const members = gr.members.filter(id => g.nodes.get(id)?.kind === 'characters');
    if (members.length < 2) continue;
    const cn = normName(gr.canonical);
    let parent = members.find(id => normName(g.nodes.get(id).name) === cn && !charParents(g, id).length);
    if (!parent) parent = uniq(members.flatMap(id => charParents(g, id))).find(p => normName(g.nodes.get(p).name) === cn);
    const entry = { canonical: gr.canonical, members, parent };
    if (!parent) {
      fresh.push({ name: gr.canonical, description: 'Identity of: ' + members.map(id => g.nodes.get(id).name).join(', '), time_points: uniq(members.flatMap(id => g.nodes.get(id).time_points)) });
      entry.needsNew = true;
    }
    plan.push(entry);
  }
  if (fresh.length) {
    const before = new Set(g.nodes.keys());
    add(tally, await change(ctx, { characters: fresh }));
    g = await readGraph(ctx);
    for (const p of plan) {
      if (!p.needsNew) continue;
      const nn = [...g.nodes.values()].find(n => n.kind === 'characters' && !before.has(n.id) && n.name === p.canonical);
      if (nn) { p.parent = nn.id; before.add(nn.id); } else tally.unresolved++;
    }
  }
  const updates = [];
  for (const p of plan) {
    if (!p.parent) continue;
    for (const id of p.members) {
      if (id === p.parent) continue;
      const n = g.nodes.get(id), parents = g.parents[id] ?? [];
      if (parents.includes(p.parent)) { tally.skipped++; continue; }
      updates.push({ node: id, expected_version: n.version, born_from: [...parents.filter(x => g.nodes.get(x)?.kind !== 'characters'), p.parent] });
    }
  }
  for (const part of chunkOf(updates, WRITE_CHUNK)) add(tally, await change(ctx, { characters: part }));
}

// ---------------------------------------------------------------- round 1
async function runRound1(ctx) {
  const g = await readGraph(ctx);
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

  let t = newTally();
  await guard(ctx, 'write characters', () => writeCharacterGroups(ctx, t, chars.groups));
  await recordWrite(ctx, 1, 'characters', t, { groups: brief(chars.groups), stats: chars.stats });
  out.characters = { groups: chars.groups.length, written: t.written, rejected: t.rejected, stats: chars.stats };

  for (const [kind, row] of [['locations', locs], ['props', props]]) {
    t = newTally();
    await guard(ctx, 'write ' + kind, () => writeFacts(ctx, t, gg => sameAsFacts(gg, row.groups)));
    await recordWrite(ctx, 1, kind, t, { groups: brief(row.groups), stats: row.stats });
    out[kind] = { groups: row.groups.length, written: t.written, rejected: t.rejected, stats: row.stats };
  }

  t = newTally();
  const entries = [...tod.readings].map(([time_point, time_of_day]) => ({ time_point, time_of_day }));
  await guard(ctx, 'write time_point', async () => {
    for (const part of chunkOf(entries, TOD_CHUNK)) add(t, await change(ctx, { time_point: part }));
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

/** Dialogue / action: stretches of 40 time points, doubled + tie-break per stretch. Returns facts and counts. */
async function stretchRow(ctx, g, ev, canon, cfg) {
  const nodes = g.byKind(cfg.kind);
  const facts = new Map(), stats = { stretches: 0, disputed: 0, unresolved: 0, lines: 0, inherited: 0, skipped_by_reason: {} };
  if (!nodes.length) return { facts, stats };
  const system = promptFile(cfg.kind), tbSystem = tiebreakSystem(cfg.kind, system);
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
      round: 2, kind: cfg.kind, job: `${cfg.kind}_${k + 1}`, system, tbSystem,
      body: { source, [cfg.bodyKey]: inside.map(n => ({ node: n.id, text: n.name, at: atOf(n) })), [cfg.rosterKey]: roster },
      valid: new Set(inside.map(n => n.id)), nameOf,
      evidenceOf: id => { const n = g.nodes.get(id); return { node: id, text: n.name, at: atOf(n), source: atOf(n).map(t => ({ id: t, text: g.tps[g.tpIdx.get(t)].text })) }; },
      groupKeys: ['continuations'], itemSpecs: { [cfg.itemKey]: sig }, extra: { [cfg.rosterKey]: roster },
    });
    return { res, owners };
  }));
  const taken = new Set(), seenSame = new Set();
  for (const { res, owners } of results) {
    stats.stretches++; stats.disputed += res.disputed;
    for (const e of res.merged[cfg.itemKey] ?? []) {
      for (const f of cfg.facts(e, owners, why => { stats.unresolved++; const r = why || 'unknown'; stats.skipped_by_reason[r] = (stats.skipped_by_reason[r] ?? 0) + 1; })) {
        const slot = f.relation === 'spoken_by' ? `${e.node}|spoken_by` : `${e.node}|${f.relation}|${f.target}`;
        if (taken.has(slot)) continue;
        taken.add(slot); stats.lines++;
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
  return { facts, stats };
}

const DIALOGUE = {
  kind: 'dialogue', inherit: ['spoken_by'], rosterKinds: ['characters'], rosterKey: 'characters', bodyKey: 'dialogue', itemKey: 'lines',
  sig: owners => e => { const o = owners([e?.speaker]); return o.length ? `${o[0]}|${e.off_screen === true}` : ''; },
  facts: (e, owners, miss) => {
    if (e.speaker === undefined || e.speaker === null || e.speaker === '') return [];
    const o = owners([e.speaker]);
    if (!o.length) { miss(owners.why(e.speaker)); return []; }
    return [{ relation: 'spoken_by', target: o[0], ...(e.off_screen === true ? { position: 'off_screen' } : {}) }];
  },
};
const ACTION = {
  kind: 'action', inherit: ['done_by'], rosterKinds: ['characters', 'props', 'locations'], rosterKey: 'roster', bodyKey: 'actions', itemKey: 'actions',
  sig: owners => e => { const d = owners(e?.done_by), i = owners(e?.involves); return d.length || i.length ? `${sortedJoin(d)}|${sortedJoin(i)}` : ''; },
  facts: (e, owners, miss) => {
    const out = [];
    for (const [key, relation] of [['done_by', 'done_by'], ['involves', 'involves']]) {
      const raw = Array.isArray(e[key]) ? e[key] : [];
      const ok = owners(raw);
      raw.filter(id => !owners([id]).length).forEach(id => miss(owners.why(id)));
      for (const target of ok) if (target !== e.node) out.push({ relation, target });
    }
    return out;
  },
};

const worn = n => (n.fields?.worn_by ?? n.worn_by ?? []).map(x => (typeof x === 'string' ? x : x?.id ?? x?.node)).filter(Boolean);

/** Wardrobe: chunked like round 1, doubled; worn_by (level) per node, groups (same_as) after. */
async function wardrobeRow(ctx, g, ev, canon) {
  const nodes = g.byKind('wardrobe');
  const entities = canonicalEntities(g, canon, ['characters']);
  const stats = { unresolved: 0, skipped_by_reason: {} };
  const rosterOf = chunk => {
    const idx = chunk.flatMap(n => n.idx);
    return idx.length ? rosterIn(g, entities, Math.min(...idx) - ROSTER_PAD, Math.max(...idx) + ROSTER_PAD) : rosterIn(g, entities, 1, 0);
  };
  const rosters = new Map();
  const res = await runChunkedRow(ctx, g, ev, {
    round: 2, kind: 'wardrobe', nodes, system: promptFile('wardrobe'), itemKeys: ['wardrobe'],
    rowSpec: (chunk, i) => {
      const roster = rosterOf(chunk), set = new Set(roster.map(r => r.node));
      rosters.set(i, set);
      const owners = ownerResolver(g, canon, entities, set);
      chunk.forEach(n => rosters.set(n.id, { set, owners }));
      return { body: { nodes: chunk.map(n => ev(n.id)), characters: roster }, itemSpecs: { wardrobe: e => sortedJoin(owners(e?.worn_by)) }, extra: { characters: roster } };
    },
  });
  const updates = [];
  for (const e of res.items.wardrobe ?? []) {
    const n = g.nodes.get(e.node), r = rosters.get(e.node);
    if (!n || !r) continue;
    const raw = Array.isArray(e.worn_by) ? e.worn_by : [];
    const ok = r.owners(raw);
    for (const id of raw) if (!r.owners([id]).length) { stats.unresolved++; const why = r.owners.why(id) || 'unknown'; stats.skipped_by_reason[why] = (stats.skipped_by_reason[why] ?? 0) + 1; }
    const merged = uniq([...worn(n), ...ok]);
    if (merged.length > worn(n).length) updates.push({ node: n.id, worn_by: merged });
  }
  return { updates, groups: res.groups, stats: { ...res.stats, ...stats } };
}

async function runRound2(ctx) {
  const g = await readGraph(ctx);
  const ev = makeEvidence(g), canon = canonicalMap(g);
  const [dlg, act, ward] = await Promise.all([
    guard(ctx, 'dialogue', () => stretchRow(ctx, g, ev, canon, DIALOGUE), { facts: new Map(), stats: { error: true } }),
    guard(ctx, 'action', () => stretchRow(ctx, g, ev, canon, ACTION), { facts: new Map(), stats: { error: true } }),
    guard(ctx, 'wardrobe', () => wardrobeRow(ctx, g, ev, canon), { updates: [], groups: [], stats: { error: true } }),
  ]);
  const out = {};
  if (ctx.signal?.aborted) return out;

  // level updates first (a level update must land in an earlier call than the semantic facts of the same node)
  let t = newTally();
  await guard(ctx, 'write worn_by', async () => {
    const fresh = await readGraph(ctx);
    const entries = ward.updates.filter(u => fresh.nodes.has(u.node)).map(u => ({ node: u.node, expected_version: fresh.nodes.get(u.node).version, worn_by: u.worn_by }));
    for (const part of chunkOf(entries, WRITE_CHUNK)) add(t, await change(ctx, { wardrobe: part }));
  });
  await recordWrite(ctx, 2, 'levels', t, { worn_by: ward.updates.length });
  out.levels = { worn_by: ward.updates.length, written: t.written, rejected: t.rejected };

  // then semantic facts from a fresh read (new versions)
  t = newTally();
  t.unresolved = (dlg.stats.unresolved ?? 0) + (act.stats.unresolved ?? 0) + (ward.stats.unresolved ?? 0);
  await guard(ctx, 'write semantic', () => writeFacts(ctx, t, gg => {
    const all = new Map();
    for (const m of [dlg.facts, act.facts]) for (const [id, list] of m) for (const f of list) factsFor(all, id, f);
    return sameAsFacts(gg, ward.groups, all);
  }));
  await recordWrite(ctx, 2, 'semantic', t, { dialogue: dlg.stats, action: act.stats, wardrobe: ward.stats });
  out.semantic = { written: t.written, rejected: t.rejected, unresolved: t.unresolved, dialogue: dlg.stats, action: act.stats, wardrobe: ward.stats };
  return out;
}

// ---------------------------------------------------------------- entry
/** ctx = {client, project, ask, config, record, report, signal}. Returns {round1, round2, mvg_ms}. */
export async function runBinding(input) {
  const ctx = { ...input, mode: 'binding', record: input.record ?? (async () => {}), report: input.report ?? (() => {}) };
  const t0 = Date.now();
  const round1 = await runRound1(ctx);
  const t1 = Date.now();
  if (ctx.signal?.aborted) return { round1, round2: null, mvg_ms: null };
  const round2 = await runRound2(ctx);
  const t2 = Date.now();
  const mvg = { ms_round1: t1 - t0, ms_round2: t2 - t1, ms_total: t2 - t0 };
  ctx.report({ type: 'mvg', project: ctx.project, ...mvg });
  await ctx.record({ kind: 'mvg', project: ctx.project, ...mvg });
  return { round1, round2, mvg_ms: mvg.ms_total };
}
