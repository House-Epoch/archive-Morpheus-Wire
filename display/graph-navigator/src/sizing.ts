// Node sizing on the graph (Nik 2026-10-28; Cloud Studio ce20d69). Pure rules, no Pixi or DOM, so node tests cover them.
//
// - A node's size follows the free space around it: the distance to the nearest other node's edge. A node takes a share of that
//   gap, so two neighbours never grow into each other and the layout keeps comfortable spacing. The physics are unchanged.
// - Characters win the space: up to a 512 px circle around their picture when nothing competes, never smaller than the plain dot
//   when crowded. More connections in view means larger.
// - Locations keep their picture's own aspect ratio, 512 px on the long side at most; they give way to characters.
// - Time points with media grow along the bottom in their native aspect ratio, up to 1024 px on the long side, sized by how many
//   time points share the width (the IN VIEW zoom) and by how crowded the graph above them is.
// - Size scales by hierarchy level: the root levels draw larger than the expression level.
// - Time point notes are working notes for the model and never appear on the navigator.
import { isCast } from './identities.ts';
import type { Level } from './types.ts';

export type SizeKind = 'cast' | 'place' | 'other';
export const isPlace = (t: string) => /(^|\.)(location|place|setting)$/i.test(t);
export const sizeKind = (t: string): SizeKind => isCast(t) ? 'cast' : isPlace(t) ? 'place' : 'other';

export const SIZE = {
  /** Radius of a pictured character: a 512 px circle. */
  castMax: 256,
  /** Half the long side of a pictured location: 512 px. */
  placeMax: 256,
  /** Long side of a time point's media: 1K. */
  tpMax: 1024,
  /** Radius cap of a node drawn as a plain dot (no picture). */
  dotMax: 40,
  /** The smallest pictured character or location (today's picture size). */
  frameMin: 22,
  /** The share of the free gap a node may grow into. Characters take the most, so they win the space. */
  share: { cast: 0.7, place: 0.45, other: 0.4 } as Record<SizeKind, number>,
} as const;

/** The root levels of the hierarchy draw larger; expression (L6) and unassigned stay at today's size. */
export const LEVEL_SCALE: Record<Level | 'T', number> = { L1: 1.4, L2: 1.3, L3: 1.2, L4: 1.1, L5: 1.05, L6: 1, U: 1, T: 1 };

/** Today's dot radius for a node with `sdeg` live connections: the floor a crowded node never goes below. */
export const baseRadius = (sdeg: number, level: Level | 'T' = 'U') => Math.min(30, 3 + 2.6 * Math.sqrt(Math.max(0, sdeg))) * (LEVEL_SCALE[level] ?? 1);

/** How important a node is, 0.45 (no live connections) to 1 (eight or more): scales how far it may grow. */
export const importance = (sdeg: number) => Math.min(1, 0.45 + Math.sqrt(Math.max(0, sdeg)) / 5);

export interface SizeInput { type: string; level: Level | 'T'; sdeg: number; act: boolean; pictured: boolean }

/**
 * The smallest and largest radius a node may take. `room` caps the largest (half the free height of the stage), never below the
 * smallest. Out-of-scope nodes keep today's faint dot.
 */
export function radiusRange(n: SizeInput, room = Infinity): { min: number; max: number } {
  if (!n.act) return { min: 2.6, max: 2.6 };
  const base = baseRadius(n.sdeg, n.level), kind = sizeKind(n.type);
  const min = n.pictured && kind !== 'other' ? Math.max(base, SIZE.frameMin) : base;
  const cap = !n.pictured ? Math.max(base, Math.min(SIZE.dotMax * (LEVEL_SCALE[n.level] ?? 1), base * 2))
    : kind === 'cast' ? SIZE.castMax * importance(n.sdeg)
    : kind === 'place' ? SIZE.placeMax * importance(n.sdeg)
    : Math.max(base, Math.min(SIZE.dotMax * (LEVEL_SCALE[n.level] ?? 1), base * 2));
  return { min, max: Math.max(min, Math.min(cap, room)) };
}

/** The radius a node wants: its share of the free gap around it, within its range. No gap known yet: as large as allowed. */
export function fitRadius(n: SizeInput, gap: number | undefined, room = Infinity): number {
  const { min, max } = radiusRange(n, room);
  if (gap === undefined || !Number.isFinite(gap)) return max;
  // More connections claim more of the gap too, so the busier of two crowded characters still draws larger.
  return Math.max(min, Math.min(max, gap * SIZE.share[sizeKind(n.type)] * (0.7 + 0.3 * importance(n.sdeg))));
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
