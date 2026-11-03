// LIVING STAGE — the graph as living memory after the pregraph is SATISFIED.
// Status gate: every living-stage call refuses until the pregraph is accepted (or, during
// add-source, until the rehydrate job is out). Server checks STRUCTURE only, never content.
import { readFileSync, writeFileSync, appendFileSync } from 'node:fs';
import { dirOf, bus, satisfiedOf } from './core.mjs';
import * as SM from './schema_mode.mjs';

const J = p => JSON.parse(readFileSync(p, 'utf8')), W = (p, o) => writeFileSync(p, JSON.stringify(o, null, 1));
const TP_WORDS = 25;
const GATE = 'Pregraph not finished — continue with story_atom_next.';

// living-stage type schema (spec §5). Canonical tag maps the plural living names onto the
// existing pregraph tags where one exists; pregraph tags all stay valid too.
export const LIVING = { time: 'L1', genre: 'L1', theme: 'L1', setting: 'L2', era: 'L2', principles: 'L2', tone: 'L2', world: 'L3', culture: 'L3', existence: 'L3', advancements: 'L3', events: 'L3', ambience: 'L3', character: 'L4', location: 'L4', prop: 'L4', faction: 'L4', narrative: 'L4', goal: 'L5', conflict: 'L5', arc: 'L5', plot: 'L5', perspective: 'L5', wardrobe: 'L5', relationship: 'L5', color: 'L6', media_style: 'L6', sound: 'L6', progression: 'L6', movement: 'L6', dialogue: 'L6' };
const TAG_LEVEL = Object.fromEntries(SM.TYPES.map(([t, l]) => [t, l]));
const CANON = t => SM.TYPES.some(([tag]) => tag === t) ? t : ({ principles: 'principle', advancements: 'advancement', events: 'event' }[t] || t);
const VALID_TYPES = new Set([...Object.keys(LIVING), ...SM.TYPES.map(([t]) => t)]);
export const SCHEMA = Object.fromEntries(['L1', 'L2', 'L3', 'L4', 'L5', 'L6'].map(l => [l, Object.keys(LIVING).filter(k => LIVING[k] === l)]));
const levelOfType = t => LIVING[t] || TAG_LEVEL[t] || null;
const slug = s => String(s ?? '').toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '');
// id -> type: pregraph tags first, then living tags (so time_* resolves even though it is new)
const typeOfId = id => { const t = SM.typeOf(id); if (t) return t; for (const k of Object.keys(LIVING)) if (id.startsWith(k + '_')) return k; return null; };
// <type>_<name>, lowercase snake_case — works for living types the pregraph normalizer doesn't know
const mkId = (ctype, id, label) => { let s = slug(id || ''); if (s.startsWith(ctype + '_')) s = s.slice(ctype.length + 1); if (!s) s = slug(label); return s ? `${ctype}_${s}` : null; };
const levelOfId = id => { const t = typeOfId(id); return t ? levelOfType(CANON(t)) : null; };
const inRange = (at, from, to) => !from && !to ? true : (at || []).some(t => (!from || t >= from) && (!to || t <= to));
const tpText = (st, ids) => { const m = new Map(st.tps.map(t => [t.id, t.text])); return [...new Set(ids)].filter(id => m.has(id)).map(id => ({ id, text: m.get(id) })); };

const live = g => g.live ||= { nodes: {}, edges: [], rev: 0, overlay: {}, suppressed: [], merges: [] };
// everything addressable: living nodes + overlays on top of the pregraph view (canon ids)
function index(g) {
  const v = g.layers ? SM.view(g) : { nodes: [] }, L = live(g), idx = new Map();
  for (const n of v.nodes) idx.set(n.id, { id: n.id, type: (n.props?.tag || String(n.type).split('.').pop()), label: n.label, notes: n.notes || '', at: n.props?.at || [], basis: 'source', evidence: [], pregraph: true });
  for (const n of Object.values(L.overlay)) idx.set(n.id, { ...idx.get(n.id), ...n, pregraph: true, overlaid: true });
  for (const id of L.suppressed) idx.delete(id);
  for (const m of L.merges) for (const mem of m.members) if (mem !== m.into) idx.delete(mem);
  for (const n of Object.values(L.nodes)) idx.set(n.id, n);
  return idx;
}
const gate = run => { const dir = dirOf(run), st = J(`${dir}/state.json`);
  if (satisfiedOf(st) === 'SATISFIED' || st.addsrc?.phase === 'rehydrate') return { dir, st };
  return { dir, st, refused: GATE }; };
// first living-stage contact on a SATISFIED run greets with the overview + PROMPT C
function greet(dir, st, out) {
  if (st.addsrc || st.liveGreeted) return out;
  st.liveGreeted = Date.now(); W(`${dir}/state.json`, st);
  return { ...out, welcome: overview(st, J(`${dir}/graph.json`)), prompt: SM.INSTR_C };
}
const clog = (dir, o) => appendFileSync(`${dir}/change-log.jsonl`, JSON.stringify({ at: new Date().toISOString(), ...o }) + '\n');

export function overview(st, g) {
  const idx = index(g), L = live(g);
  const byLevel = { L1: 0, L2: 0, L3: 0, L4: 0, L5: 0, L6: 0 }, byType = {};
  for (const n of idx.values()) { const l = levelOfType(CANON(typeOfId(n.id) || '')) || levelOfId(n.id); if (l) byLevel[l]++; const t = typeOfId(n.id) || n.type; if (t) byType[t] = (byType[t] || 0) + 1; }
  const appear = t => [...idx.values()].filter(n => typeOfId(n.id) === t || CANON(typeOfId(n.id) || '') === CANON(t))
    .map(n => ({ id: n.id, label: n.label, appearances: new Set(n.at).size })).sort((a, b) => b.appearances - a.appearances);
  const locs = appear('location').map(({ id }) => id);
  const parent = {}; for (const e of L.edges) { const r = String(e.relation).toLowerCase(); if (locs.includes(e.from) && locs.includes(e.to) && /^(inside|part_of)$/.test(r)) parent[e.from] = e.to; }
  if (g.layers) for (const e of SM.view(g).edges) { if (e.kind === 'inside' && locs.includes(e.source) && locs.includes(e.target) && !parent[e.source]) parent[e.source] = e.target; }
  const children = {}; for (const [c, p] of Object.entries(parent)) (children[p] ||= []).push(c);
  const tree = id => ({ id, label: idx.get(id)?.label || id, children: (children[id] || []).map(tree) });
  const tops = locs.filter(id => !parent[id]);
  return { run: st.run, title: st.name || null, time_points: st.tps.length, status: satisfiedOf(st),
    counts: { by_level: byLevel, by_type: byType },
    main_characters: appear('character').slice(0, 10), main_locations: appear('location').slice(0, 10),
    location_tree: tops.map(tree), schema: SCHEMA, prompt: SM.INSTR_C };
}

export function find(run, a = {}) {
  const { dir, st, refused } = gate(run); if (refused) return { rejected: refused };
  const g = J(`${dir}/graph.json`), q = String(a.query || '').toLowerCase();
  const nodes = [...index(g).values()].filter(n =>
    (!q || n.id.toLowerCase().includes(q) || String(n.label || '').toLowerCase().includes(q) || String(n.notes || '').toLowerCase().includes(q)) &&
    (!a.type || CANON(typeOfId(n.id) || '') === CANON(String(a.type).toLowerCase()) || String(n.type) === a.type) &&
    (!a.level || levelOfId(n.id) === String(a.level).toUpperCase()) &&
    inRange(n.at, a.from, a.to));
  const at = nodes.flatMap(n => n.at || []);
  return greet(dir, st, { nodes: nodes.map(n => ({ ...n, at: [...new Set(n.at || [])].sort() })), source: tpText(st, at) });
}

export function node(run, id) {
  const { dir, st, refused } = gate(run); if (refused) return { rejected: refused };
  const g = J(`${dir}/graph.json`), n = index(g).get(String(id || ''));
  if (!n) return { rejected: `No such node: ${id}` };
  const L = live(g), edges = L.edges.filter(e => e.from === n.id || e.to === n.id);
  if (g.layers) for (const e of SM.view(g).edges) if (e.source === n.id || e.target === n.id) edges.push({ from: e.source, to: e.target, relation: e.kind });
  return greet(dir, st, { node: { ...n, at: [...new Set(n.at || [])].sort() }, edges, source: tpText(st, n.at || []) });
}

export function win(run, from, to) {
  const { dir, st, refused } = gate(run); if (refused) return { rejected: refused };
  const g = J(`${dir}/graph.json`), tps = st.tps.filter(t => (!from || t.id >= from) && (!to || t.id <= to));
  const ids = new Set(tps.map(t => t.id));
  const nodes = [...index(g).values()].filter(n => (n.at || []).some(t => ids.has(t))).map(n => ({ ...n, at: n.at.filter(t => ids.has(t)) }));
  const L = live(g), edges = L.edges.filter(e => nodes.some(n => n.id === e.from) && nodes.some(n => n.id === e.to));
  return greet(dir, st, { time_points: tps.map(t => ({ id: t.id, text: t.text })), nodes, edges });
}

export function source(run, time_points) {
  const { dir, st, refused } = gate(run); if (refused) return { rejected: refused };
  const ids = Array.isArray(time_points) ? time_points.map(String) : [];
  return greet(dir, st, { source: tpText(st, ids) });
}

export function change(run, a = {}) {
  const { dir, st, refused } = gate(run); if (refused) return { rejected: refused };
  const g = J(`${dir}/graph.json`), L = live(g), idx = index(g), changed = [], before = { nodes: {}, edges: [] };
  const snap = id => { if (L.nodes[id]) before.nodes[id] = JSON.parse(JSON.stringify(L.nodes[id])); };
  const arr = x => (Array.isArray(x) ? x : []).filter(Boolean);

  // 1) new source text -> fresh ~25-token time points (existing ids never change)
  for (const item of arr(a.add_time_points)) {
    const text = typeof item === 'string' ? item : item?.text; if (!text || !String(text).trim()) continue;
    const words = String(text).split(/\s+/).filter(Boolean); let max = 0;
    for (const t of st.tps) { const n = parseInt(String(t.id).replace(/^T_/, ''), 10); if (n > max) max = n; }
    const added = [];
    for (let i = 0; i < words.length; i += TP_WORDS) { const id = 'T_' + String(++max).padStart(4, '0'); st.tps.push({ id, text: words.slice(i, i + TP_WORDS).join(' ') }); added.push(id); }
    changed.push(`added time points: ${added.join(', ')}`);
  }

  // 2) placements — order is a separate key; move within st.tps
  for (const p of arr(a.place_time_points)) {
    const id = String(p?.time_point || ''), i = st.tps.findIndex(t => t.id === id);
    if (i < 0) return { rejected: `Unknown time point: ${id}` };
    const anchor = String(p.before || p.after || '');
    if (anchor && !st.tps.some(t => t.id === anchor)) return { rejected: `Unknown time point: ${anchor}` };
    const [t] = st.tps.splice(i, 1);
    if (!anchor) st.tps.push(t);
    else { const k = st.tps.findIndex(x => x.id === anchor); st.tps.splice(p.after ? k + 1 : k, 0, t); }
    changed.push(`placed ${id} ${p.before ? 'before' : 'after'} ${anchor || 'end'}`);
  }

  // 3) nodes
  const hasL1 = [...idx.values()].some(n => levelOfId(n.id) === 'L1'), hasL2 = [...idx.values()].some(n => levelOfId(n.id) === 'L2');
  const tpset = new Set(st.tps.map(t => t.id));
  for (const x of arr(a.add_nodes)) {
    const type = String(x?.type || '').toLowerCase(), ctype = CANON(type);
    if (!LIVING[type] && !SM.TYPES.some(([t]) => t === type)) return { rejected: `Unknown type: ${x?.type}. Use a type from the schema.` };
    const level = levelOfType(type);
    if (level && level >= 'L3' && (!hasL1 || !hasL2)) return { rejected: 'No L1/L2 notes yet. Establish Root Atoms and Story Foundations first.' };
    const id = mkId(ctype, x?.id, x?.label); if (!id) return { rejected: `Bad id for node: ${x?.id || x?.label}` };
    if (idx.has(id) || L.nodes[id]) return { rejected: `${id} already exists. Extend it instead.` };
    const at = arr(x.at).map(String).filter(t => tpset.has(t)), missing = arr(x.at).map(String).filter(t => !tpset.has(t));
    if (missing.length) return { rejected: `Unknown time point: ${missing[0]}` };
    const basis = x?.basis === 'knowledge' ? 'knowledge' : 'source';
    if (x?.basis !== undefined && x.basis !== 'source' && x.basis !== 'knowledge') return { rejected: `Unknown basis: ${x.basis}. Use "source" or "knowledge".` };
    L.nodes[id] = { id, type: ctype, label: String(x?.label || '').trim() || id, notes: String(x?.notes || ''), at: [...new Set(at)].sort(), basis, ...(arr(x.evidence).length ? { evidence: arr(x.evidence).map(String) } : {}) };
    idx.set(id, L.nodes[id]); changed.push(`added node ${id}`);
  }
  for (const x of arr(a.update_nodes)) {
    const id = String(x?.id || ''), n = L.nodes[id];
    if (!n && !idx.has(id)) return { rejected: `No such node: ${id}` };
    const target = n || (L.overlay[id] ||= { ...(idx.get(id) || { id }), id, type: typeOfId(id) || idx.get(id)?.type, label: idx.get(id)?.label || id, notes: '', at: [], basis: 'source' });
    snap(id) || (before.nodes[id] = JSON.parse(JSON.stringify(target)));
    if (x.label !== undefined) target.label = String(x.label).trim() || target.label;
    if (x.notes !== undefined) target.notes = String(x.notes);
    if (x.basis !== undefined) { if (x.basis !== 'source' && x.basis !== 'knowledge') return { rejected: `Unknown basis: ${x.basis}. Use "source" or "knowledge".` }; target.basis = x.basis; }
    if (x.evidence !== undefined) target.evidence = arr(x.evidence).map(String);
    if (x.at !== undefined) { const bad = arr(x.at).map(String).filter(t => !tpset.has(t)); if (bad.length) return { rejected: `Unknown time point: ${bad[0]}` }; target.at = [...new Set(arr(x.at).map(String))].sort(); }
    changed.push(`updated node ${id}`);
  }
  for (const id of arr(a.remove_nodes).map(String)) {
    if (L.nodes[id]) { snap(id); delete L.nodes[id]; changed.push(`removed node ${id}`); }
    else if (idx.has(id) && !L.suppressed.includes(id)) { L.suppressed.push(id); changed.push(`removed node ${id}`); }
    else return { rejected: `No such node: ${id}` };
  }
  L.edges = L.edges.filter(e => !arr(a.remove_nodes).map(String).includes(e.from) && !arr(a.remove_nodes).map(String).includes(e.to));

  // 4) edges (free relation text; endpoints must exist)
  for (const x of arr(a.add_edges)) {
    const from = String(x?.from || ''), to = String(x?.to || ''), relation = String(x?.relation || '').trim();
    if (!idx.has(from)) return { rejected: `Edge points to a node that does not exist: ${from}` };
    if (!idx.has(to)) return { rejected: `Edge points to a node that does not exist: ${to}` };
    if (!relation) return { rejected: 'Edge needs a relation.' };
    if (from === to) return { rejected: `Edge points to itself: ${from}` };
    if (!L.edges.some(e => e.from === from && e.to === to && e.relation === relation)) { L.edges.push({ from, to, relation }); changed.push(`added edge ${from} -${relation}-> ${to}`); }
  }
  for (const x of arr(a.remove_edges)) {
    const i = L.edges.findIndex(e => e.from === String(x?.from) && e.to === String(x?.to) && e.relation === String(x?.relation));
    if (i >= 0) { before.edges.push(L.edges[i]); L.edges.splice(i, 1); changed.push(`removed edge ${x.from} -${x.relation}-> ${x.to}`); }
  }

  // 5) merges (need a reason; union into the target, members disappear)
  for (const m of arr(a.merges)) {
    if (!String(m?.reason || '').trim()) return { rejected: 'Merge needs a reason.' };
    const into = String(m.into || ''), mem = arr(m.members).map(String);
    if (!idx.has(into)) return { rejected: `Merge points to a node that does not exist: ${into}` };
    for (const id of mem) if (!idx.has(id)) return { rejected: `Merge points to a node that does not exist: ${id}` };
    const target = L.nodes[into] || (L.nodes[into] = { ...(idx.get(into) || { id: into }), id: into, at: idx.get(into)?.at || [], evidence: [] });
    snap(into) || (before.nodes[into] = JSON.parse(JSON.stringify(target)));
    for (const id of mem) {
      if (id === into) continue;
      const s = L.nodes[id] || idx.get(id);
      target.at = [...new Set([...(target.at || []), ...(s?.at || [])])].sort();
      target.evidence = [...new Set([...(target.evidence || []), ...(s?.evidence || [])])];
      if (L.nodes[id]) { snap(id); delete L.nodes[id]; }
      for (const e of L.edges) { if (e.from === id) e.from = into; if (e.to === id) e.to = into; }
    }
    L.merges.push({ into, members: [...new Set([into, ...mem])], reason: String(m.reason).trim(), at: new Date().toISOString() });
    changed.push(`merged ${mem.join(', ')} into ${into}`);
  }

  // commit
  L.rev++; W(`${dir}/graph.json`, g); W(`${dir}/state.json`, st);
  clog(dir, { tool: 'change', rev: L.rev, run, args: a, before, changed });
  bus.emit('update', { type: 'job-done', run, last: { tool: 'story_atom_change', changed: changed.length } });
  const out = { changed, revision: L.rev };
  if (a.done === true && st.addsrc?.phase === 'rehydrate') {
    st.addsrc = null; st.cursor++; st.liveGreeted = st.liveGreeted || false; W(`${dir}/state.json`, st);
    bus.emit('update', { type: 'stage-finished', run, stage: 'rehydrate' });
    out.satisfied = 'SATISFIED'; out.done = true;
  }
  return out;
}

export function addSource(run, text) {
  const dir = dirOf(run), st = J(`${dir}/state.json`);
  if (satisfiedOf(st) !== 'SATISFIED') return { rejected: GATE };
  if (st.addsrc) return { rejected: 'A source add is already in progress — finish its EXTRACT and REHYDRATE stages first.' };
  const words = String(text || '').split(/\s+/).filter(Boolean);
  if (!words.length) return { rejected: 'add_source needs story text.' };
  let max = 0; for (const t of st.tps) { const n = parseInt(String(t.id).replace(/^T_/, ''), 10); if (n > max) max = n; }
  const tp_ids = [];
  for (let i = 0; i < words.length; i += TP_WORDS) { const id = 'T_' + String(++max).padStart(4, '0'); st.tps.push({ id, text: words.slice(i, i + TP_WORDS).join(' ') }); tp_ids.push(id); }
  st.addsrc = { phase: 'extract', tp_ids, at: Date.now() };
  W(`${dir}/state.json`, st);
  clog(dir, { tool: 'add_source', run, tp_ids, words: words.length });
  return { run, status: 'UNSATISFIED', new_time_points: tp_ids, stage: 'EXTRACT', message: 'Stage 1 EXTRACT: call story_atom_next for each new time point, exactly like the pregraph Stage A. Then REHYDRATE.' };
}
