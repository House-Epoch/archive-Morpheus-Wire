// The stand-in cover's scene: a calm night in the Morpheus palette, drawn from a seed so every
// project has its own and keeps it. Pure data; CoverStandIn.tsx draws it.

/** The Morpheus mark's ramp, violet → periwinkle → cyan, over the night background. */
export const COVER_PALETTE = { night: '#0B0E14', violet: '#C4A6FF', periwinkle: '#B9C6FF', cyan: '#8DF0FF', star: '#EEF1FF' };

export const COVER_W = 200;
export const COVER_H = 300;

export type CoverFamily = 'tide' | 'dunes' | 'orbit';

export interface CoverGlow { cx: number; cy: number; r: number; color: string; opacity: number; dx: number; dy: number; dur: number; delay: number }
/** A silhouette band (hills, swells) with a lit crest; ``d`` is its fill, ``line`` its crest. */
export interface CoverBand { d: string; line: string; fill: string; rim: string; lineOpacity: number; dur: number }
export interface CoverStar { x: number; y: number; r: number; opacity: number; twinkle: number | null; delay: number }
export interface CoverRing { rx: number; ry: number; tilt: number; opacity: number; dur: number; reverse: boolean }
/** The silk ribbon of light across the sky, after the Morpheus mark's single line. */
export interface CoverRibbon { line: string; twin: string; width: number; opacity: number; dur: number }

export interface CoverScene {
  family: CoverFamily;
  sky: [string, string, string];
  ramp: [string, string, string];
  horizon: number;
  afterglow: { color: string; opacity: number };
  glows: CoverGlow[];
  stars: CoverStar[];
  ribbon: CoverRibbon;
  moon: { cx: number; cy: number; r: number } | null;
  rings: { cx: number; cy: number; items: CoverRing[] } | null;
  bands: CoverBand[];
}

/** FNV-1a: a stable 32-bit hash of the project id. */
export function hashSeed(seed: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < seed.length; i += 1) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return h >>> 0;
}

/** mulberry32: a small, fast, repeatable random stream. */
function stream(seed: number): () => number {
  let a = seed || 0x9e3779b9;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const r1 = (n: number) => Math.round(n * 10) / 10;

/** ``a`` moved toward ``b`` by ``t`` (0–1), as #rrggbb. */
export function mix(a: string, b: string, t: number): string {
  const channel = (hex: string, i: number) => parseInt(hex.slice(1 + i * 2, 3 + i * 2), 16);
  return `#${[0, 1, 2].map((i) => Math.round(channel(a, i) + (channel(b, i) - channel(a, i)) * t)
    .toString(16).padStart(2, '0')).join('')}`.toUpperCase();
}

/**
 * A wave across three widths (−200 to 400) that repeats every 200 units, so a band can drift
 * left by exactly one width forever without a seam. Catmull-Rom through the samples keeps it silk-smooth.
 */
function wave(base: number, terms: { amp: number; k: number; phase: number }[]): string {
  const points: [number, number][] = [];
  for (let x = -COVER_W; x <= COVER_W * 2; x += 10) {
    points.push([x, terms.reduce((sum, t) => sum + t.amp * Math.sin((2 * Math.PI * t.k * x) / COVER_W + t.phase), base)]);
  }
  let d = `M${r1(points[0][0])} ${r1(points[0][1])}`;
  for (let i = 0; i < points.length - 1; i += 1) {
    const [p0, p1, p2, p3] = [points[Math.max(0, i - 1)], points[i], points[i + 1], points[Math.min(points.length - 1, i + 2)]];
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    d += ` C${r1(c1[0])} ${r1(c1[1])} ${r1(c2[0])} ${r1(c2[1])} ${r1(p2[0])} ${r1(p2[1])}`;
  }
  return d;
}

// Deep skies, top to just above the horizon; the night itself is always the bottom.
const SKIES: [string, string][] = [['#1D1A45', '#141A36'], ['#121F3D', '#111A30'], ['#221A42', '#151634'], ['#0F2236', '#10192C']];
const FAMILIES: CoverFamily[] = ['tide', 'dunes', 'orbit'];

export function coverScene(seed: string): CoverScene {
  const rand = stream(hashSeed(seed || 'morpheus'));
  const between = (lo: number, hi: number) => lo + rand() * (hi - lo);
  const pick = <T,>(items: T[]) => items[Math.floor(rand() * items.length) % items.length];
  const harmonics = (amp: number) => [
    { amp, k: pick([1, 1, 2]), phase: between(0, Math.PI * 2) },
    { amp: amp * between(0.25, 0.5), k: pick([2, 3]), phase: between(0, Math.PI * 2) },
  ];

  const family = pick(FAMILIES);
  const { night, violet, periwinkle, cyan } = COVER_PALETTE;
  // The ramp keeps the mark's order; a seed only chooses which end leads.
  const ramp: [string, string, string] = rand() < 0.5 ? [violet, periwinkle, cyan] : [cyan, periwinkle, violet];
  const [top, low] = pick(SKIES);
  const sky: [string, string, string] = [top, low, night];

  // Where the land or sea meets the sky.
  const horizon = r1(family === 'tide' ? between(182, 200) : family === 'dunes' ? between(156, 176) : between(206, 222));

  const glows: CoverGlow[] = ramp.map((color, i) => ({
    cx: r1(between(16, 184)),
    cy: r1(i === 0 ? between(40, 100) : between(70, horizon)),
    r: r1(between(78, 120) - i * 10),
    color,
    opacity: r1(between(0.34, 0.5) - i * 0.06),
    dx: r1(between(-16, 16)),
    dy: r1(between(-9, 9)),
    dur: Math.round(between(40, 72)),
    delay: -Math.round(between(0, 40)),
  }));

  const stars: CoverStar[] = Array.from({ length: Math.round(between(30, 44)) }, (_, i) => ({
    x: r1(between(4, 196)),
    y: r1(Math.pow(rand(), 1.5) * (horizon - 30) + 6),
    r: r1(between(0.25, i % 9 === 0 ? 1.15 : 0.8)),
    opacity: r1(between(0.3, 0.9)),
    twinkle: i % 4 === 0 ? Math.round(between(5, 11)) : null,
    delay: -Math.round(between(0, 10)),
  }));

  // The ribbon rides the upper sky over the dunes, lower behind a moon or the rings.
  const ribbonBase = family === 'dunes' ? between(88, 118) : between(54, 92);
  const strand = harmonics(between(8, 15));
  const ribbon: CoverRibbon = {
    line: wave(ribbonBase, strand),
    // Its twin strand runs just beside it, slightly out of step, like the mark's double loop.
    twin: wave(ribbonBase + between(4, 8), strand.map((t, i) => ({ ...t, phase: t.phase + (i ? 0.9 : 0.35) }))),
    width: r1(between(18, 28)),
    opacity: r1(family === 'dunes' ? between(0.8, 1) : between(0.45, 0.7)),
    dur: Math.round(between(120, 170)),
  };

  const moon = family === 'orbit' ? null : rand() < (family === 'tide' ? 0.95 : 0.5)
    ? { cx: r1(between(46, 154)), cy: r1(between(58, horizon - 72)), r: r1(between(10, 17)) } : null;

  const rings = family === 'orbit' ? {
    cx: r1(between(86, 114)), cy: r1(between(112, 142)),
    items: Array.from({ length: 3 }, (_, i) => ({
      rx: r1(between(46, 62) + i * 15), ry: r1(between(15, 24) + i * 5), tilt: r1(between(-22, 22)),
      opacity: r1(0.9 - i * 0.2), dur: Math.round(between(90, 160)), reverse: i % 2 === 1,
    })),
  } : null;

  // Bands from the far one (high, misted with light, slow) to the near one (low, dark, a little quicker).
  const count = family === 'dunes' ? 4 : 5;
  const bands: CoverBand[] = Array.from({ length: count }, (_, i) => {
    const depth = i / (count - 1);
    const base = horizon + depth * (COVER_H - horizon - 40);
    const amp = (family === 'dunes' ? between(7, 14) : between(2.4, 6)) * (1 + depth * 0.5);
    const line = wave(base, harmonics(amp));
    const light = ramp[(i + 1) % 3];
    const fill = mix(mix(low, night, 0.35 + depth * 0.6), light, 0.16 * (1 - depth) + 0.03);
    return {
      line,
      d: `${line} L${COVER_W * 2} ${COVER_H + 10} L${-COVER_W} ${COVER_H + 10} Z`,
      fill,
      rim: mix(fill, light, 0.45 - depth * 0.15),
      lineOpacity: r1(0.4 + depth * 0.45),
      dur: Math.round(between(150, 220) - depth * 60),
    };
  });

  return { family, sky, ramp, horizon, afterglow: { color: ramp[2], opacity: r1(between(0.32, 0.5)) }, glows, stars, ribbon, moon, rings, bands };
}
