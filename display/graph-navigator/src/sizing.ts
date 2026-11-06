// Node sizing on the graph (Nik 2026-10-28; Cloud Studio ce20d69). Pure rules, no Pixi or DOM, so node tests cover them.
//
// - Connections set the order (Nik 2026-11-06): a node's natural size comes from its connection count, so a more-connected node
//   never draws smaller than a less-connected one, at any zoom. There is no fixed minimum for characters.
// - Free space scales every node up or down together: one shared scale from the gaps between nodes (the distance to the nearest
//   other node's edge), so nothing reorders when the view is crowded or sparse. The physics are unchanged.
// - Characters are circles around their picture, up to 512 px. Locations keep their picture's own aspect ratio, 512 px on the
//   long side at most.
// - Time points with media grow along the bottom in their native aspect ratio, up to 1024 px on the long side, sized by how many
//   time points share the width (the IN VIEW zoom) and by how crowded the graph above them is.
// - At equal connections, characters draw before locations before the rest, and root levels before expression.
// - Time point notes are working notes for the model and never appear on the navigator.
import { isCast } from './identities.ts';
import type { Level } from './types.ts';

export type SizeKind = 'cast' | 'place' | 'other';
export const isPlace = (t: string) => /(^|\.)(location|place|setting)$/i.test(t);
export const sizeKind = (t: string): SizeKind => isCast(t) ? 'cast' : isPlace(t) ? 'place' : 'other';

export const SIZE = {
  /** Radius of the largest node: a 512 px circle (characters) or 512 px on the long side (locations). */
  castMax: 256,
  /** Long side of a time point's media: 1K. */
  tpMax: 1024,
  /** The share of the free gap the shared scale lets nodes grow into. */
  share: 0.55,
  /** The shared scale never shrinks nodes below this fraction of their natural size. */
  minScale: 0.6,
} as const;

// Ties only: at the same connection count, characters draw before locations before the rest, and root levels before expression.
const KIND_RANK: Record<SizeKind, number> = { cast: 2, place: 1, other: 0 };
const LEVEL_RANK: Record<Level | 'T', number> = { L1: 3, L2: 2.5, L3: 2, L4: 1.5, L5: 1, L6: 0.5, U: 0, T: 0 };
const step = (k: number) => 10 + 9 * Math.sqrt(k);

export interface SizeInput { type: string; level: Level | 'T'; sdeg: number }
/**
 * A node's natural radius (Nik 2026-11-06): its connection count decides it, so more connections always means larger, at any
 * zoom. Kind (character, location, other) and hierarchy level only break ties between equal counts: they move a node less than
 * half way to the next count's size, so they can never reorder two different counts.
 */
export function naturalRadius(n: SizeInput): number {
  const s = Math.max(0, Math.floor(n.sdeg)), tie = (KIND_RANK[sizeKind(n.type)] * 4 + (LEVEL_RANK[n.level] ?? 0)) / 12;
  return step(s) + 0.4 * tie * (step(s + 1) - step(s));
}

/**
 * The one scale every in-view node is drawn at: natural radius x scale. Free space sets it (the gap each node has, over its
 * natural size, taken at the 40th percentile so a few crowded nodes do not shrink everything), between minScale and the scale at
 * which the largest node reaches `maxR`. One scale for all keeps the connection order at every zoom level.
 */
export function sharedScale(items: readonly { natural: number; gap: number | undefined }[], maxR: number = SIZE.castMax, fit = Infinity): number {
  if (!items.length) return 1;
  const hi = Math.max(SIZE.minScale, maxR / Math.max(...items.map(i => i.natural)));
  const want = items.map(i => i.gap === undefined || !Number.isFinite(i.gap) ? Infinity : i.gap * SIZE.share / i.natural).sort((a, b) => a - b);
  const k = want[Math.floor((want.length - 1) * 0.4)];
  return Math.max(SIZE.minScale, Math.min(hi, k, fit));
}

/** A node where it stands: sized nodes carry their natural radius; the rest (speech bubbles) a fixed reach. */
export interface Placed { x: number; y: number; natural?: number; r?: number }
/**
 * The largest shared scale at which no sized node touches another node or bubble (`pad` px apart). sharedScale takes it as a
 * ceiling, so growing never makes nodes overlap. A pair that already touches at the minimum scale is left to collision.
 */
export function fitScale(pts: readonly Placed[], pad = 6): number {
  let k = Infinity;
  for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) {
    const a = pts[i], b = pts[j], grow = (a.natural ?? 0) + (b.natural ?? 0);
    if (!grow) continue;
    const room = Math.hypot(a.x - b.x, a.y - b.y) - pad - (a.natural ? 0 : a.r ?? 0) - (b.natural ? 0 : b.r ?? 0);
    // A pair already touching at the minimum scale is for collision to part; it must not hold every node small.
    const kp = Math.max(0, room) / grow;
    if (kp >= SIZE.minScale) k = Math.min(k, kp);
  }
  return k;
}

export interface Extent { id: string; x: number; y: number; r: number }
/**
 * For each node, the free gap around it: the distance from its centre to the nearest other node's edge (that node's centre
 * minus its extent). A node alone has an infinite gap.
 */
export function freeGaps(points: readonly Extent[]): Map<string, number> {
  const out = new Map<string, number>();
  for (const a of points) {
    let d = Infinity;
    for (const o of points) if (o !== a) { const h = Math.hypot(o.x - a.x, o.y - a.y) - o.r; if (h < d) d = h; }
    out.set(a.id, Math.max(0, d));
  }
  return out;
}

/** A picture's aspect ratio (width / height), kept between 9:20 and 5:2; unknown pictures are 16:9. */
export const clampRatio = (ratio: number | null | undefined) =>
  typeof ratio === 'number' && Number.isFinite(ratio) && ratio > 0 ? Math.max(0.44, Math.min(2.5, ratio)) : 16 / 9;

/** A box in the picture's aspect ratio whose long side is `long`. */
export function aspectBox(ratio: number | null | undefined, long: number): { w: number; h: number } {
  const r = clampRatio(ratio);
  return r >= 1 ? { w: long, h: long / r } : { w: long * r, h: long };
}

/**
 * How tall the band of time point media along the bottom may be: up to 45% of the stage when the graph above is sparse, down to
 * a quarter when it is crowded.
 */
export const mediaBand = (stageH: number, freeNodes: number) => Math.max(0, stageH * (0.25 + 0.2 / (1 + Math.max(0, freeNodes) / 40)));

/**
 * A time point's media frame: native aspect ratio, as wide as its slot on the timeline allows (the slot is the stage width over
 * the time points in view, less a gap to its neighbours), no taller than the band, never past 1K on the long side and never
 * smaller than today's thumbnail.
 */
export function tpMediaSize(ratio: number | null | undefined, slot: number, band: number): { w: number; h: number } {
  const r = clampRatio(ratio);
  const today = Math.max(18, Math.min(Math.min(66, Math.max(22, slot * 0.7)), 54 * r));
  let w = Math.max(0, slot - 14);
  w = Math.min(w, band * r, r >= 1 ? SIZE.tpMax : SIZE.tpMax * r);
  w = Math.max(today, w);
  return { w, h: w / r };
}

/**
 * Where a neighbour of the selected node settles: on a ring around it (its own edge just clear of the selected node's edge), in
 * the direction it already lies, so a hierarchy gathers around the node instead of collapsing into it.
 */
export function ringTarget(sel: { x: number; y: number; r: number }, n: { x: number; y: number; r: number }, gap = 18): { x: number; y: number } {
  let dx = n.x - sel.x, dy = n.y - sel.y, d = Math.hypot(dx, dy);
  if (d < 1e-6) { dx = 0; dy = 1; d = 1; }
  const R = sel.r + n.r + gap;
  return { x: sel.x + (dx / d) * R, y: sel.y + (dy / d) * R };
}

const NOTE_TYPE = /(^|\.)(note|notes|tp_?note|time_?point_?notes?|explore_note)$/i;
const NOTE_LABEL = /^time[ _-]?point[ _-]?\d+\s+notes?$/i;
/** Time point notes are for the model only: never drawn, listed or counted on the navigator. */
export const isTimePointNote = (n: { type: string; label?: string }) => NOTE_TYPE.test(n.type || '') || NOTE_LABEL.test(String(n.label ?? '').trim());
