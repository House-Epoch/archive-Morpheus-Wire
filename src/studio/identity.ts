// Identity shaping for the page graph: folds name variants of one entity
// (born_from between same-type nodes, same_as) into a single canonical node, and
// nests "PLACE / AREA" places inside their parent place as sub-areas.
// Pure: no DOM, no React, never mutates its input.
import type { Graph } from '../vendor/graph-navigator/graph-navigator.js';

type GNodeT = Graph['nodes'][number];
type GEdgeT = Graph['edges'][number];

export type IdentityMember = { id: string; label: string; timepoints: string[] };
export type IdentityGroup = { canonical: string; label: string; type: string; members: IdentityMember[]; timepoints: string[] };
export type DisguiseLink = { node: string; of: string; timepoints: string[] };
export type AreaPresence = { node: string; timepoints: string[] };
/** A sub-area ("PLACE / AREA") keeps its own identity and is drawn inside its parent place. */
export type Area = { id: string; label: string; timepoints: string[]; members: IdentityMember[]; present: AreaPresence[] };
export type ShapeStats = { before: number; after: number; collapsed: Record<string, number>; nested: Record<string, number> };
export type Shaped = { graph: Graph; groups: Map<string, IdentityGroup>; areas: Map<string, Area[]>; disguises: DisguiseLink[]; stats: ShapeStats; canonicalOf: Map<string, string> };

export const NAMES_PROP = 'Also known as';

const DISGUISE = /disguise/i;
const DROP_KEYS = new Set(['version', 'stale']);
const SEP = '\u0000';

type Rel = { relation: string; target: string; time_points: string[] };

function relationsOf(n: GNodeT): Rel[] {
  const raw = (n.props as Record<string, unknown> | undefined)?._semantic_relations;
  if (!Array.isArray(raw)) return [];
  const out: Rel[] = [];
  for (const r of raw) {
    if (!r || typeof r !== 'object') continue;
    const o = r as Record<string, unknown>;
    if (typeof o.relation !== 'string' || typeof o.target !== 'string') continue;
    const tps = Array.isArray(o.time_points) ? o.time_points.filter((t): t is string => typeof t === 'string') : [];
    out.push({ relation: o.relation, target: o.target, time_points: tps });
  }
  return out;
}

function cleanProps(props: Record<string, unknown> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  if (!props) return out;
  for (const k of Object.keys(props)) {
    if (k.startsWith('_') || DROP_KEYS.has(k)) continue;
    const v = props[k];
    if (v === null || v === undefined || v === '') continue;
    out[k] = v;
  }
  return out;
}

// Words in a name, ignoring screenplay extensions such as (V.O.) or (CONT'D).
const nameWords = (label: string) => label.replace(/\([^)]*\)/g, ' ').split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w)).length;

const pairKey = (a: string, b: string) => (a < b ? a + SEP + b : b + SEP + a);

const isPlace = (type: string) => /(^|\.)LOCATION$/i.test(type);
const placeKey = (name: string) => name.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

export function shapeIdentities(g: Graph): Shaped {
  const nodes = g.nodes;
  const byId = new Map<string, GNodeT>();
  for (const n of nodes) byId.set(n.id, n);
  const tpIndex = new Map<string, number>();
  for (const t of g.timepoints) tpIndex.set(t.id, t.index);

  // time points per node, sorted by index
  const tpsOf = new Map<string, string[]>();
  for (const e of g.edges) {
    if (e.kind === 'time_point' && byId.has(e.source) && tpIndex.has(e.target)) {
      let a = tpsOf.get(e.source);
      if (!a) tpsOf.set(e.source, (a = []));
      if (!a.includes(e.target)) a.push(e.target);
    }
  }
  const byIndex = (a: string, b: string) => ((tpIndex.get(a) ?? 0) - (tpIndex.get(b) ?? 0)) || (a < b ? -1 : a > b ? 1 : 0);
  for (const a of tpsOf.values()) a.sort(byIndex);

  // disguise pairs (never merged)
  const disguisePairs = new Set<string>();
  const disguiseRaw: { node: string; of: string; timepoints: string[] }[] = [];
  const rels = new Map<string, Rel[]>();
  for (const n of nodes) {
    const rs = relationsOf(n);
    rels.set(n.id, rs);
    for (const r of rs) {
      if (DISGUISE.test(r.relation)) {
        disguisePairs.add(pairKey(n.id, r.target));
        disguiseRaw.push({ node: n.id, of: r.target, timepoints: r.time_points });
      }
    }
  }
  for (const e of g.edges) {
    if (e.kind && DISGUISE.test(e.kind)) {
      disguisePairs.add(pairKey(e.source, e.target));
      disguiseRaw.push({ node: e.source, of: e.target, timepoints: [] });
    }
  }

  // identity links as [child, parent]
  const links: [string, string][] = [];
  const addLink = (child: string, parent: string) => {
    if (child === parent) return;
    const a = byId.get(child), b = byId.get(parent);
    if (!a || !b || a.type !== b.type) return;
    if (disguisePairs.has(pairKey(child, parent))) return;
    links.push([child, parent]);
  };
  for (const e of g.edges) if (e.kind === 'born_from') addLink(e.source, e.target);
  for (const n of nodes) for (const r of rels.get(n.id)!) if (r.relation === 'same_as') addLink(n.id, r.target);

  // union-find
  const uf = new Map<string, string>();
  const find = (x: string): string => {
    let r = x;
    while (uf.get(r) !== r) r = uf.get(r)!;
    let c = x;
    while (c !== r) { const nx = uf.get(c)!; uf.set(c, r); c = nx; }
    return r;
  };
  for (const [c, p] of links) {
    if (!uf.has(c)) uf.set(c, c);
    if (!uf.has(p)) uf.set(p, p);
    const rc = find(c), rp = find(p);
    if (rc !== rp) uf.set(rc, rp);
  }

  const members = new Map<string, string[]>();
  for (const id of uf.keys()) {
    const r = find(id);
    let a = members.get(r);
    if (!a) members.set(r, (a = []));
    a.push(id);
  }
  const isChild = new Set<string>();
  const incoming = new Map<string, number>();
  const seenLink = new Set<string>();
  for (const [c, p] of links) {
    const k = c + SEP + p;
    if (seenLink.has(k)) continue;
    seenLink.add(k);
    isChild.add(c);
    incoming.set(p, (incoming.get(p) ?? 0) + 1);
  }

  const canonicalOf = new Map<string, string>();
  const groups = new Map<string, IdentityGroup>();
  const collapsed: Record<string, number> = {};
  const memberLabels = new Map<string, string[]>();

  for (const ids of members.values()) {
    // Fullest name wins (EVAN MERCER over EVAN (V.O.)); ties go to the Binding parent, then the most linked name.
    const score = (i: string) => [nameWords(byId.get(i)!.label), isChild.has(i) ? 0 : 1, incoming.get(i) ?? 0, tpsOf.get(i)?.length ?? 0, byId.get(i)!.label.length];
    let best = ids[0];
    for (const c of ids.slice(1)) {
      const a = score(c), b = score(best);
      let better = c < best;
      for (let k = 0; k < a.length; k++) if (a[k] !== b[k]) { better = a[k] > b[k]; break; }
      if (better) best = c;
    }
    const cn = byId.get(best)!;
    const ms: IdentityMember[] = ids
      .filter((i) => i !== best)
      .map((i) => ({ id: i, label: byId.get(i)!.label, timepoints: [...(tpsOf.get(i) ?? [])] }))
      .sort((a, b) => {
        const fa = a.timepoints.length ? tpIndex.get(a.timepoints[0])! : Infinity;
        const fb = b.timepoints.length ? tpIndex.get(b.timepoints[0])! : Infinity;
        if (fa !== fb) return fa < fb ? -1 : 1;
        return a.label < b.label ? -1 : a.label > b.label ? 1 : a.id < b.id ? -1 : 1;
      });
    for (const i of ids) canonicalOf.set(i, best);
    groups.set(best, { canonical: best, label: cn.label, type: cn.type, members: ms, timepoints: [...(tpsOf.get(best) ?? [])] });
    collapsed[cn.type] = (collapsed[cn.type] ?? 0) + ms.length;
    const seen = new Set<string>([cn.label.toLowerCase()]);
    const names: string[] = [];
    for (const m of ms) {
      const k = m.label.toLowerCase();
      if (!seen.has(k)) { seen.add(k); names.push(m.label); }
    }
    memberLabels.set(best, names);
  }
  for (const n of nodes) if (!canonicalOf.has(n.id)) canonicalOf.set(n.id, n.id);
  const identityOf = new Map(canonicalOf);
  const ident = (id: string) => identityOf.get(id) ?? id;

  // Sub-areas: a place named "PLACE / AREA" nests under the place known by any name as PLACE (longest match first).
  // It keeps its own identity (names, time points) but is drawn inside the parent place, which carries its links.
  const placeByName = new Map<string, string>();
  for (const n of nodes) {
    if (!isPlace(n.type)) continue;
    const k = placeKey(n.label), c = ident(n.id);
    if (!k) continue;
    const had = placeByName.get(k);
    placeByName.set(k, had === undefined || had === c ? c : ''); // two places share the name: ambiguous, never a parent
  }
  const areaParent = new Map<string, string>();
  for (const n of nodes) {
    if (!isPlace(n.type) || ident(n.id) !== n.id) continue;
    // The parent Story Atom's binding wrote (props.parent: a place's id, or its name) comes first (PLAN-010 D); the "PLACE / AREA"
    // name is the fallback for places that have none.
    const said = n.props?.parent;
    if (typeof said === 'string' && said.trim()) {
      const byNode = byId.get(said);
      const p = byNode && isPlace(byNode.type) ? ident(said) : placeByName.get(placeKey(said));
      if (p && p !== n.id) { areaParent.set(n.id, p); continue; }
    }
    const names = [n.label, ...(groups.get(n.id)?.members.map((m) => m.label) ?? [])];
    find: for (const name of names) {
      const parts = name.split('/').map((x) => x.trim()).filter(Boolean);
      for (let k = parts.length - 1; k >= 1; k--) {
        const p = placeByName.get(placeKey(parts.slice(0, k).join(' ')));
        if (p && p !== n.id) { areaParent.set(n.id, p); break find; }
      }
    }
  }
  const rootOf = (id: string) => {
    const seen = new Set<string>([id]);
    let r = id;
    for (let p = areaParent.get(r); p !== undefined; p = areaParent.get(r)) {
      if (seen.has(p)) return id; // sub-areas naming each other: leave them unnested
      seen.add(p); r = p;
    }
    return r;
  };
  const nested: Record<string, number> = {};
  const areas = new Map<string, Area[]>();
  const areaById = new Map<string, Area>();
  for (const c of areaParent.keys()) {
    const r = rootOf(c);
    if (r === c) continue;
    const n = byId.get(c)!;
    let list = areas.get(r);
    if (!list) areas.set(r, (list = []));
    const a: Area = { id: c, label: n.label, timepoints: [...(tpsOf.get(c) ?? [])], members: groups.get(c)?.members ?? [], present: [] };
    list.push(a);
    areaById.set(c, a);
    nested[n.type] = (nested[n.type] ?? 0) + 1;
  }
  const firstIndex = (a: Area) => Math.min(Infinity, ...[...a.timepoints, ...a.members.flatMap((m) => m.timepoints)].map((t) => tpIndex.get(t) ?? Infinity));
  for (const list of areas.values()) list.sort((a, b) => firstIndex(a) - firstIndex(b) || (a.label < b.label ? -1 : a.label > b.label ? 1 : 0));
  for (const [id, c] of canonicalOf) canonicalOf.set(id, rootOf(c));
  const canon = (id: string) => canonicalOf.get(id) ?? id;
  // Who is positioned at each sub-area, exactly as linked (never deduced).
  for (const n of nodes) {
    for (const r of rels.get(n.id)!) {
      if (r.relation !== 'positioned_at') continue;
      const a = areaById.get(ident(r.target));
      if (!a) continue;
      const who = canon(n.id);
      let p = a.present.find((x) => x.node === who);
      if (!p) a.present.push((p = { node: who, timepoints: [] }));
      for (const t of r.time_points) if (tpIndex.has(t) && !p.timepoints.includes(t)) p.timepoints.push(t);
    }
  }
  for (const a of areaById.values()) for (const p of a.present) p.timepoints.sort(byIndex);

  // output nodes (internal per-time-point pronoun mention scratchpads and validator reports are hidden from the visual graph)
  const isInternalScratchNode = (n: GNodeT) =>
    /^information_time_point_\d+_notes$/i.test(n.id) ||
    /^time_point_\d+\s+notes$/i.test(String(n.label ?? '')) ||
    n.id === 'information_validator';
  const outNodes: GNodeT[] = [];
  const outIds = new Set<string>();
  for (const n of nodes) {
    if (canon(n.id) !== n.id || isInternalScratchNode(n)) continue;
    const props = cleanProps(n.props as Record<string, unknown> | undefined);
    const names = memberLabels.get(n.id);
    if (names && names.length) props[NAMES_PROP] = names;
    outNodes.push({ ...n, props });
    outIds.add(n.id);
  }

  // output edges
  const exists = (id: string) => outIds.has(id) || tpIndex.has(id);
  const seenEdge = new Set<string>();
  const outEdges: GEdgeT[] = [];
  const push = (source: string, target: string, kind: string | undefined, rest?: GEdgeT) => {
    const s = canon(source), t = canon(target);
    if (s === t || !exists(s) || !exists(t)) return;
    const key = s + SEP + t + SEP + (kind ?? '');
    if (seenEdge.has(key)) return;
    seenEdge.add(key);
    outEdges.push(rest ? { ...rest, source: s, target: t } : { source: s, target: t, kind });
  };
  for (const e of g.edges) {
    if (e.kind && DISGUISE.test(e.kind)) continue;
    if (e.kind === 'born_from' && disguisePairs.has(pairKey(e.source, e.target))) continue;
    push(e.source, e.target, e.kind, e);
  }
  for (const n of nodes) {
    for (const r of rels.get(n.id)!) {
      if (r.relation === 'same_as' || DISGUISE.test(r.relation)) continue;
      push(n.id, r.target, r.relation);
    }
  }

  // disguises on canonical ids
  const dmap = new Map<string, DisguiseLink>();
  for (const d of disguiseRaw) {
    const s = canon(d.node), t = canon(d.of);
    if (s === t || !outIds.has(s) || !outIds.has(t)) continue;
    const key = s + SEP + t;
    let l = dmap.get(key);
    if (!l) dmap.set(key, (l = { node: s, of: t, timepoints: [] }));
    for (const tp of d.timepoints) if (!l.timepoints.includes(tp)) l.timepoints.push(tp);
  }
  const disguises = [...dmap.values()];
  for (const l of disguises) {
    l.timepoints.sort(byIndex);
    push(l.node, l.of, 'disguise_of');
  }

  // The navigator numbers time points by position (0..N-1); Story Atom's order starts at 1, which left an empty first slot.
  const timepoints = [...g.timepoints].sort((a, b) => a.index - b.index).map((t, i) => (t.index === i ? t : { ...t, index: i }));
  const graph: Graph = { ...g, timepoints, nodes: outNodes, edges: outEdges };
  return { graph, groups, areas, disguises, stats: { before: nodes.length, after: outNodes.length, collapsed, nested }, canonicalOf };
}
