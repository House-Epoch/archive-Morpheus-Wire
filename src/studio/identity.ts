// Identity shaping for the page graph: folds name variants of one entity
// (born_from between same-type nodes, same_as) into a single canonical node.
// Pure: no DOM, no React, never mutates its input.
import type { Graph } from '../vendor/graph-navigator/graph-navigator.js';

type GNodeT = Graph['nodes'][number];
type GEdgeT = Graph['edges'][number];

export type IdentityMember = { id: string; label: string; timepoints: string[] };
export type IdentityGroup = { canonical: string; label: string; type: string; members: IdentityMember[]; timepoints: string[] };
export type DisguiseLink = { node: string; of: string; timepoints: string[] };
export type ShapeStats = { before: number; after: number; collapsed: Record<string, number> };
export type Shaped = { graph: Graph; groups: Map<string, IdentityGroup>; disguises: DisguiseLink[]; stats: ShapeStats; canonicalOf: Map<string, string> };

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
  const canon = (id: string) => canonicalOf.get(id) ?? id;

  // output nodes
  const outNodes: GNodeT[] = [];
  const outIds = new Set<string>();
  for (const n of nodes) {
    if (canon(n.id) !== n.id) continue;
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

  const graph: Graph = { ...g, nodes: outNodes, edges: outEdges };
  return { graph, groups, disguises, stats: { before: nodes.length, after: outNodes.length, collapsed }, canonicalOf };
}
