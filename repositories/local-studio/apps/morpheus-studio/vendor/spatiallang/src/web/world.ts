import {
  applyTransform,
  composeWorld,
  placementChain,
  resolvePlacement,
  type ComposedScope,
} from '../core/nesting.js';
import type { ScopeNode } from '../core/schema.js';

/** Shared camera for the 2D board and the 3D viewport: both frame the same center and width */
export interface ViewState {
  /** Center of the view in active-scope meters */
  cx: number;
  cy: number;
  /** Meters visible across the panel width */
  span: number;
  /** 3D only: degrees clockwise from north-up */
  yaw: number;
  /** 3D only: degrees above the horizon (90 = straight down, matching the 2D board) */
  pitch: number;
}

export type Tier = number | 'all';
export type WallMode = 'up' | 'cutaway' | 'down';
export type Scopes = Record<string, ScopeNode>;

export const TOP_PITCH = 89.9;

export interface Level {
  z: number;
  label: string;
}

export interface Footprint {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

/** Human name for a scope path: uses custom title/label when set, otherwise f2 -> Floor 2, b1 -> Basement 1, ink_shop -> Ink shop */
export function placeName(scopes: Scopes, id: string): string {
  const sc = scopes[id];
  const rawTitle = sc?.title?.trim();
  if (
    rawTitle &&
    rawTitle !== id &&
    !rawTitle.startsWith('Scope /') &&
    !/^Scaffolded\s+(home|multiplex):/i.test(rawTitle)
  ) {
    return rawTitle;
  }
  const seg = id.split('/').filter(Boolean).pop() || 'World';
  const floor = seg.match(/^f(\d+)$/i);
  if (floor) return `Floor ${floor[1]}`;
  const base = seg.match(/^b(\d+)$/i);
  if (base) return `Basement ${base[1]}`;
  if (id === '/world') return 'World';
  const words = seg.replace(/_/g, ' ');
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function parentOf(scopes: Scopes, id: string): string | null {
  return resolvePlacement(scopes, id)?.parentId ?? scopes[id]?.parent ?? null;
}

/** Root -> active, following placements (falls back to declared parents for detached views) */
export function pathTo(scopes: Scopes, id: string): string[] {
  const out: string[] = [];
  const seen = new Set<string>();
  let cur: string | null = id;
  while (cur && scopes[cur] && !seen.has(cur)) {
    out.unshift(cur);
    seen.add(cur);
    cur = parentOf(scopes, cur);
  }
  return out;
}

export interface TreeNode {
  id: string;
  name: string;
  depth: number;
}

/** Depth-first outline of every place; floors are listed top floor first */
export function placeTree(scopes: Scopes): TreeNode[] {
  const kids: Record<string, string[]> = {};
  const roots: string[] = [];
  for (const id of Object.keys(scopes)) {
    const p = parentOf(scopes, id);
    if (p && scopes[p] && p !== id) (kids[p] ||= []).push(id);
    else roots.push(id);
  }
  const order = (a: string, b: string) => {
    const A = scopes[a];
    const B = scopes[b];
    if (A.tag === 'Floor' && B.tag === 'Floor') return (B.elevationZ ?? B.level ?? 0) - (A.elevationZ ?? A.level ?? 0);
    if (A.tag === 'Floor') return -1;
    if (B.tag === 'Floor') return 1;
    return placeName(scopes, a).localeCompare(placeName(scopes, b));
  };
  const out: TreeNode[] = [];
  const walk = (id: string, depth: number, seen: Set<string>) => {
    if (seen.has(id)) return;
    seen.add(id);
    out.push({ id, name: placeName(scopes, id), depth });
    for (const k of (kids[id] || []).sort(order)) walk(k, depth + 1, seen);
  };
  const seen = new Set<string>();
  for (const r of roots.sort(order)) walk(r, 0, seen);
  return out;
}

export interface WorldModel {
  active: ScopeNode;
  /** Every scope in the active scope's world, in active-scope coordinates */
  composed: ComposedScope[];
  /** Bound descendants of the active scope */
  descendants: ComposedScope[];
  /** Distinct heights among descendants, top first (empty when there is only one) */
  levels: Level[];
}

export function buildModel(scopes: Scopes, activeId: string): WorldModel | null {
  const active = scopes[activeId];
  if (!active) return null;
  const composed = composeWorld(scopes, activeId);
  if (!composed.some((c) => c.scope.id === activeId)) {
    composed.push({ scope: active, transform: { a: 1, b: 0, c: 0, d: 1, e: 0, f: 0, z: 0 }, filledSlots: new Set(), depth: 0 });
  }
  const descendants = composed.filter(
    (c) => c.scope.id !== activeId && placementChain(scopes, c.scope.id).some((p) => p.parentId === activeId)
  );

  const byZ = new Map<number, string>();
  for (const c of descendants) {
    const z = Math.round(c.transform.z * 10) / 10;
    if (c.scope.tag === 'Floor') byZ.set(z, placeName(scopes, c.scope.id));
    else if (!byZ.has(z)) byZ.set(z, `${z > 0 ? '+' : ''}${z} m`);
  }
  if (!byZ.has(0)) byZ.set(0, active.tag === 'Floor' ? placeName(scopes, activeId) : 'Ground');
  const levels = byZ.size > 1 ? [...byZ.entries()].map(([z, label]) => ({ z, label })).sort((a, b) => b.z - a.z) : [];

  return { active, composed, descendants, levels };
}

export const tierHeight = (tier: Tier) => (tier === 'all' ? 0 : tier);

/** 3D: everything when the whole stack is shown, otherwise nothing above the focused level */
export function visibleIn3D(model: WorldModel, tier: Tier): ComposedScope[] {
  if (tier === 'all') return model.composed;
  return model.composed.filter((c) => c.transform.z <= tier + 0.5);
}

/** 2D: the descendants that sit on the focused level */
export function slicesOn(model: WorldModel, tier: Tier): ComposedScope[] {
  const z = tierHeight(tier);
  return model.descendants.filter((c) => Math.abs(c.transform.z - z) < 0.5);
}

export function footprint(c: ComposedScope): Footprint {
  const pts = [
    applyTransform(c.transform, 0, 0),
    applyTransform(c.transform, c.scope.w, c.scope.d),
  ];
  return {
    x0: Math.min(pts[0][0], pts[1][0]),
    y0: Math.min(pts[0][1], pts[1][1]),
    x1: Math.max(pts[0][0], pts[1][0]),
    y1: Math.max(pts[0][1], pts[1][1]),
  };
}

/** The most specific place under a board point: a room before the floor that holds it */
export function placeAt(slices: ComposedScope[], x: number, y: number): ComposedScope | undefined {
  return slices
    .filter((c) => {
      const f = footprint(c);
      return x >= f.x0 && x <= f.x1 && y >= f.y0 && y <= f.y1;
    })
    .sort((a, b) => b.depth - a.depth)[0];
}

export function fitView(scope: ScopeNode, aspect: number, prev?: ViewState): ViewState {
  const span = Math.max(scope.w, scope.d * Math.max(0.2, aspect)) * 1.12;
  return { cx: scope.w / 2, cy: scope.d / 2, span, yaw: prev?.yaw ?? 0, pitch: prev?.pitch ?? TOP_PITCH };
}

/** Drag the content by (dx, dy) screen pixels; the view center moves the other way */
export function panView(v: ViewState, dx: number, dy: number, pxPerM: number, rotate: boolean): ViewState {
  const t = rotate ? (v.yaw * Math.PI) / 180 : 0;
  const c = Math.cos(t);
  const s = Math.sin(t);
  return {
    ...v,
    cx: v.cx - (dx * c + dy * s) / pxPerM,
    cy: v.cy - (-dx * s + dy * c) / pxPerM,
  };
}

/** Zoom by `factor` (<1 zooms in) keeping the board point (px, py) fixed when given */
export function zoomView(v: ViewState, factor: number, at?: { x: number; y: number }): ViewState {
  const span = Math.min(4000, Math.max(2, v.span * factor));
  if (!at) return { ...v, span };
  const k = span / v.span;
  return { ...v, span, cx: at.x - (at.x - v.cx) * k, cy: at.y - (at.y - v.cy) * k };
}

export interface Opening {
  x: number;
  y: number;
  w: number;
  d: number;
  kind: 'stair' | 'void';
}

/**
 * Where a floor slab is open: stair landings arriving from below, stairs that go down from this
 * floor, and marked voids (atrium frames, zones named as voids). Overlaps are merged.
 */
export function floorOpenings(scope: ScopeNode): Opening[] {
  const raw: Opening[] = [];
  for (const f of scope.frames || []) {
    const descending = f.isVerticalConnector && !f.isLanding && (f.toLevel ?? 0) < (f.fromLevel ?? 0);
    if (f.isLanding || f.fill === 'ceiling_cutout_void' || descending) raw.push({ x: f.x, y: f.y, w: f.w, d: f.d, kind: 'stair' });
    else if (f.enclosure === 'atrium_void') raw.push({ x: f.x, y: f.y, w: f.w, d: f.d, kind: 'void' });
  }
  for (const z of scope.zones || []) {
    if (z.shape === 'box' && z.w && z.d && /void|atrium/i.test(`${z.id} ${z.zoneType}`)) {
      raw.push({ x: z.x, y: z.y, w: z.w, d: z.d, kind: 'void' });
    }
  }
  // Keep openings inside the floor and merge any that touch, so the slab outline stays valid
  const clamp = (o: Opening): Opening => {
    const x0 = Math.max(0.05, o.x);
    const y0 = Math.max(0.05, o.y);
    const x1 = Math.min(scope.w - 0.05, o.x + o.w);
    const y1 = Math.min(scope.d - 0.05, o.y + o.d);
    return { ...o, x: x0, y: y0, w: x1 - x0, d: y1 - y0 };
  };
  const out = raw.map(clamp).filter((o) => o.w > 0.1 && o.d > 0.1);
  for (let merged = true; merged; ) {
    merged = false;
    for (let i = 0; i < out.length && !merged; i++) {
      for (let j = i + 1; j < out.length && !merged; j++) {
        const a = out[i];
        const b = out[j];
        if (a.x <= b.x + b.w && b.x <= a.x + a.w && a.y <= b.y + b.d && b.y <= a.y + a.d) {
          const x = Math.min(a.x, b.x);
          const y = Math.min(a.y, b.y);
          out[i] = { x, y, w: Math.max(a.x + a.w, b.x + b.w) - x, d: Math.max(a.y + a.d, b.y + b.d) - y, kind: a.kind === 'void' || b.kind === 'void' ? 'void' : 'stair' };
          out.splice(j, 1);
          merged = true;
        }
      }
    }
  }
  return out;
}

export type PlaceKind = 'world' | 'town' | 'building' | 'floor' | 'shop' | 'temple' | 'garden' | 'view' | 'room';

/** What kind of place a scope is, for its icon in the places list */
export function placeKind(scopes: Scopes, id: string): PlaceKind {
  const s = scopes[id];
  if (!s || id === '/world' || s.tag === 'World') return 'world';
  if (s.tag === 'Floor') return 'floor';
  if (s.detached) return 'view';
  const kids = Object.values(scopes).filter((c) => parentOf(scopes, c.id) === id);
  if (kids.some((k) => k.tag === 'Floor')) return 'building';
  if (kids.length >= 4 || s.w * s.d > 20000) return 'town';
  const words = `${id} ${s.title}`.toLowerCase();
  if (/temple|shrine|pagoda/.test(words)) return 'temple';
  if (/garden|flower|park|court/.test(words) && !/house|shop/.test(words)) return 'garden';
  if (/shop|stall|house|warehouse|apothecary|office|market|inn/.test(words) && parentOf(scopes, id) && scopes[parentOf(scopes, id)!]?.tag !== 'Floor') return 'shop';
  return 'room';
}
