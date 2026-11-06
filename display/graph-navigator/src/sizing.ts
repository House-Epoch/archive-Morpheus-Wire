// Node sizing on the graph (Nik 2026-10-28, tiers 2026-11-06). Pure rules, no Pixi or DOM, so node tests cover them.
//
// - Kind first, connections second (Nik 2026-11-06): every kind sits in a prominence tier, character > dialogue > location >
//   action > prop > everything else. Each tier owns a band of sizes that never overlaps the next, so no node of a lower tier is
//   ever larger than a node of a higher tier at the same zoom. Within a tier, more connections means larger (a main character
//   still outsizes a walk-on). Everything else shrinks to small dots.
// - The rendered size is a node's area, given as the radius of a circle of the same area: a character's or a dot's radius, and
//   for a location picture or a speech bubble the radius of the circle its box matches (areaBox). So a wide, short bubble and a
//   round character compare by how much of the screen they take.
// - Free space scales every node up or down together: one shared scale from the gaps between nodes (the distance to the nearest
//   other node's edge), so nothing reorders when the view is crowded or sparse. The physics are unchanged.
// - Characters are circles around their picture, up to 512 px. Locations keep their picture's own aspect ratio.
// - Time points with media grow along the bottom in their native aspect ratio, up to 1024 px on the long side, sized by how many
//   time points share the width (the IN VIEW zoom) and by how crowded the graph above them is.
// - Time point notes are working notes for the model and never appear on the navigator.
import { isCast } from './identities.ts';
import type { Level } from './types.ts';

export const isPlace = (t: string) => /(^|\.)(location|place|setting)s?$/i.test(t);
export const isDialogueType = (t: string) => /(^|\.)dialogues?$/i.test(t);
export const isActionType = (t: string) => /(^|\.)actions?$/i.test(t);
export const isPropType = (t: string) => /(^|\.)props?$/i.test(t);

/** Prominence tiers, lowest first (Nik 2026-11-06): character > dialogue > location > action > prop > everything else. */
export const TIERS = ['other', 'prop', 'action', 'location', 'dialogue', 'character'] as const;
export type Tier = typeof TIERS[number];
/**
 * Extras (Nik 2026-11-06): a character present in under 5% of the story's time points, counted across the whole story, not only
 * in view. Exactly 5% is main cast. Julie's opening has 61 time points, so a character in 3 or fewer is an extra.
 */
export const EXTRA_SHARE = 0.05;
export const isExtra = (timePoints: number, total: number) => total > 0 && timePoints < EXTRA_SHARE * total;
/** A kind's tier; an extra draws at the action tier, below locations, so only the main cast competes for the largest sizes. */
export const tierOf = (t: string, extra = false): Tier =>
  isCast(t) ? (extra ? 'action' : 'character') : isDialogueType(t) ? 'dialogue' : isPlace(t) ? 'location' : isActionType(t) ? 'action' : isPropType(t) ? 'prop' : 'other';
export const tierRank = (t: string, extra = false) => TIERS.indexOf(tierOf(t, extra));

/**
 * Each tier's natural reach, [lowest, highest), at scale 1. The bands never overlap: a tier's highest is at most the next tier's
 * lowest. A node with no connections sits at its band's bottom and grows toward the top with every connection, never reaching it.
 */
export const TIER_BAND: Record<Tier, readonly [number, number]> = {
  other: [3, 6], prop: [7, 11], action: [12, 20], location: [24, 72], dialogue: [80, 90], character: [92, 300],
};

export const SIZE = {
  /** Radius of the largest node: a 512 px circle (characters) or 512 px on the long side (locations). */
  castMax: 256,
  /** Long side of a time point's media: 1K. */
  tpMax: 1024,
  /** The share of the free gap the shared scale lets nodes grow into. */
  share: 0.55,
  /** The shared scale never shrinks nodes below this fraction of their natural size. */
  minScale: 0.2,
  /** Every node keeps this much reach, in px, on top of its scaled size, so the smallest dots stay visible. */
  floor: 2,
  /** The most of the free stage area all nodes in view may cover together. */
  areaShare: 0.24,
} as const;

/** How many connections take a node half way up its tier's band. */
const HALF = 40;

export interface SizeInput { type: string; level?: Level | 'T'; connections: number; extra?: boolean }
/**
 * A node's natural reach (Nik 2026-11-06): its tier's band decides the range, its connections across the whole story where it
 * sits in it (so a lead outsizes a walk-on in every view, not only where the lead is busy). More
 * connections is always larger within a tier, and a lower tier is never larger than a higher one.
 */
export function naturalRadius(n: SizeInput): number {
  const [lo, hi] = TIER_BAND[tierOf(n.type, n.extra)], s = Math.max(0, Math.floor(n.connections));
  return lo + (hi - lo) * s / (s + HALF);
}

/** The size a node is drawn at, in px, at one shared scale: the order of natural sizes holds at every scale. */
export const drawnRadius = (natural: number, scale: number) => SIZE.floor + natural * Math.max(0, scale);

/**
 * A speech bubble's size: the size `want` that fills its place in the transcript (its time point's slot, so its line reads), but
 * never past the smallest character in view and never under its tier size at the shared scale. Tiers keep their order: the
 * bubble is at least the dialogue tier (above every location, action and prop) and at most the smallest character.
 */
export function dialogueSize(natural: number, scale: number, want: number, smallestCharacter = Infinity): number {
  return Math.max(drawnRadius(natural, scale), Math.min(smallestCharacter, want));
}

/** A box of aspect ratio `ratio` (width / height) with the area of a circle of radius `size`: its rendered size is `size`. */
export function areaBox(ratio: number, size: number): { w: number; h: number } {
  const h = Math.max(0, size) * Math.sqrt(Math.PI / ratio);
  return { w: h * ratio, h };
}
/** A shape's rendered size: the radius of the circle with its area. */
export const renderedSize = (box: { w: number; h: number } | { r: number }) => 'r' in box ? box.r : Math.sqrt(box.w * box.h / Math.PI);
/**
 * A location picture's frame: its own aspect ratio, the area its size gives it, and never past 512 px on the long side (a cap
 * only ever makes a location smaller, so it never outgrows a higher tier).
 */
export function frameBox(ratio: number | null | undefined, size: number): { w: number; h: number } {
  const b = areaBox(clampRatio(ratio), size), long = Math.max(b.w, b.h), cap = SIZE.castMax * 2;
  return long > cap ? { w: b.w * cap / long, h: b.h * cap / long } : b;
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

/**
 * The largest shared scale at which every node in view together (speech bubbles included) covers at most `share` of the free
 * stage area. Fewer nodes in view (zoomed in) leave each more room; more nodes (zoomed out) shrink them all alike.
 */
export function areaScale(naturals: readonly number[], area: number, share: number = SIZE.areaShare): number {
  const used = naturals.reduce((s, r) => s + Math.PI * r * r, 0);
  return used > 0 && area > 0 ? Math.sqrt(share * area / used) : Infinity;
}

/** The largest shared scale at which these characters, side by side, take at most `share` of the stage width. */
export function rowScale(naturals: readonly number[], width: number, share = 0.8): number {
  const across = naturals.reduce((s, r) => s + 2 * r, 0);
  return across > 0 && width > 0 ? share * width / across : Infinity;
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
