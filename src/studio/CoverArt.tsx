import { useId, type ReactNode } from 'react';

/**
 * The generated cover for a project that has no image yet. Everything is derived from the title, so each project
 * gets its own motif, colours and layout, and renaming a project gives it a new cover. Quiet on purpose: dark
 * brand tones with thin line work, so a shelf of them reads calm and the title stays the main thing.
 */

const W = 200;
const H = 300;

/** Cool brand hues only (indigo, violet, orchid, blues, cyan, mint), so no cover drifts warm or muddy. */
const HUES = [228, 252, 276, 300, 216, 204, 182, 160];

/** A well-mixed 32-bit hash of the title. */
function hash(text: string): number {
  let h = 2166136261;
  for (const c of text.trim().toLowerCase()) h = Math.imul(h ^ c.charCodeAt(0), 16777619) >>> 0;
  h ^= h >>> 16; h = Math.imul(h, 2246822507) >>> 0; h ^= h >>> 13; h = Math.imul(h, 3266489909) >>> 0; h ^= h >>> 16;
  return h >>> 0;
}

/** A small seeded random source (mulberry32): the same title always draws the same cover. */
function seeded(seed: number): () => number {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const r1 = (n: number) => Math.round(n * 10) / 10;

type Draw = (rand: () => number, ink: string) => ReactNode;

/** Concentric rings from a point near the top. */
const rings: Draw = (rand, ink) => {
  const cx = W * (0.25 + rand() * 0.5), cy = H * (0.2 + rand() * 0.25), step = 12 + rand() * 10;
  return Array.from({ length: 16 }, (_, i) => (
    <circle key={i} cx={r1(cx)} cy={r1(cy)} r={r1(step * (i + 1))} fill="none" stroke={ink} strokeWidth={i % 3 === 0 ? 1.4 : 0.7} opacity={r1(0.9 - i * 0.045)} />
  ));
};

/** Parallel diagonals at a title-chosen angle, with a few heavier lines. */
const stripes: Draw = (rand, ink) => {
  const angle = [-35, -20, 20, 35, 55][Math.floor(rand() * 5)], gap = 9 + rand() * 7, heavy = 3 + Math.floor(rand() * 4);
  return (
    <g transform={`rotate(${angle} ${W / 2} ${H / 2})`}>
      {Array.from({ length: Math.ceil(500 / gap) }, (_, i) => {
        const x = -150 + i * gap;
        return <line key={i} x1={r1(x)} y1={-150} x2={r1(x)} y2={H + 150} stroke={ink} strokeWidth={i % heavy === 0 ? 1.6 : 0.6} opacity={i % heavy === 0 ? 0.8 : 0.45} />;
      })}
    </g>
  );
};

/** A dot grid that swells toward a focal point. */
const dots: Draw = (rand, ink) => {
  const fx = W * (0.25 + rand() * 0.5), fy = H * (0.15 + rand() * 0.3), gap = 14 + Math.floor(rand() * 5), out: ReactNode[] = [];
  for (let y = gap / 2; y < H; y += gap) for (let x = gap / 2; x < W; x += gap) {
    const d = Math.hypot(x - fx, y - fy), r = Math.max(0.9, 2.2 - d / 90);
    out.push(<circle key={x + ':' + y} cx={r1(x)} cy={r1(y)} r={r1(r)} fill={ink} opacity={r1(Math.max(0.4, 0.68 - d / 320))} />);
  }
  return out;
};

/** Stacked waves whose frequency and amplitude come from the title. */
const waves: Draw = (rand, ink) => {
  const freq = 1 + rand() * 2, amp = 6 + rand() * 12, phase = rand() * Math.PI * 2, gap = 11 + rand() * 6;
  return Array.from({ length: Math.ceil(H / gap) + 2 }, (_, i) => {
    const y0 = i * gap - gap, pts: string[] = [];
    for (let x = 0; x <= W; x += 8) pts.push(`${x},${r1(y0 + Math.sin((x / W) * Math.PI * 2 * freq + phase + i * 0.35) * amp)}`);
    return <polyline key={i} points={pts.join(' ')} fill="none" stroke={ink} strokeWidth={i % 4 === 0 ? 1.4 : 0.7} opacity={i % 4 === 0 ? 0.8 : 0.5} />;
  });
};

/** Truchet tiles: quarter arcs turned by the title's bits, a different maze for every name. */
const arcs: Draw = (rand, ink) => {
  const s = [25, 40, 50][Math.floor(rand() * 3)], out: ReactNode[] = [];
  for (let y = 0; y < H; y += s) for (let x = 0; x < W; x += s) {
    const d = rand() < 0.5
      ? `M${x + s / 2},${y} A${s / 2},${s / 2} 0 0 1 ${x},${y + s / 2} M${x + s},${y + s / 2} A${s / 2},${s / 2} 0 0 0 ${x + s / 2},${y + s}`
      : `M${x + s / 2},${y} A${s / 2},${s / 2} 0 0 0 ${x + s},${y + s / 2} M${x},${y + s / 2} A${s / 2},${s / 2} 0 0 1 ${x + s / 2},${y + s}`;
    out.push(<path key={x + ':' + y} d={d} fill="none" stroke={ink} strokeWidth={1.2} opacity={0.75} />);
  }
  return out;
};

/** A row of vertical bars like a soundwave, heights read from the title's letters. */
const bars: Draw = (rand, ink) => {
  const n = 14 + Math.floor(rand() * 8), w = W / n, mid = 70 + rand() * 60;
  return Array.from({ length: n }, (_, i) => {
    const h = 10 + rand() * 80;
    return <rect key={i} x={r1(i * w + w * 0.38)} y={r1(mid - h / 2)} width={r1(w * 0.24)} height={r1(h)} rx={r1(w * 0.12)} fill={ink} opacity={r1(0.3 + rand() * 0.35)} />;
  });
};

/** Nested frames drifting off-centre, like stacked film frames. */
const frames: Draw = (rand, ink) => {
  const dx = (rand() - 0.5) * 12, dy = (rand() - 0.5) * 10 - 4, rot = (rand() - 0.5) * 40;
  return (
    <g transform={`rotate(${r1(rot)} ${W / 2} ${H * 0.38})`}>
      {Array.from({ length: 9 }, (_, i) => {
        const w = 170 - i * 17, h = 230 - i * 23;
        return <rect key={i} x={r1(W / 2 - w / 2 + dx * i)} y={r1(H * 0.38 - h / 2 + dy * i)} width={w} height={h} rx={4} fill="none" stroke={ink} strokeWidth={i % 2 ? 0.7 : 1.3} opacity={r1(0.85 - i * 0.06)} />;
      })}
    </g>
  );
};

/** Arcs read busiest at shelf size, so they come up half as often as the others. */
const MOTIFS = [rings, rings, stripes, stripes, dots, dots, waves, waves, arcs, bars, bars, frames, frames];

/** The cover art for one title: a background, one motif fading out toward the foot, a soft glow, and a foot shade so the title reads. */
export function CoverArt({ title }: { title: string }) {
  const id = useId().replace(/[^a-zA-Z0-9_-]/g, '');
  const seed = hash(title || 'Untitled');
  const rand = seeded(seed);
  const hue = HUES[seed % HUES.length];
  // The accent sits two to four steps round the brand wheel, never on top of the base colour.
  const hue2 = HUES[(seed % HUES.length + 2 + ((seed >>> 8) % 3)) % HUES.length];
  const light = 18 + ((seed >>> 20) % 11);
  const motif = MOTIFS[(seed >>> 4) % MOTIFS.length];
  const ink = `hsl(${hue2} 80% 78% / 0.38)`;
  const glowX = r1(20 + rand() * 60), glowY = r1(10 + rand() * 35);
  return (
    <svg className="st-cover-art" viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={id + 'bg'} x1="0" y1="0" x2="0.35" y2="1">
          <stop offset="0" stopColor={`hsl(${hue} 46% ${light}%)`} />
          <stop offset="1" stopColor={`hsl(${(hue + 12) % 360} 40% 8%)`} />
        </linearGradient>
        <radialGradient id={id + 'glow'} cx={glowX + '%'} cy={glowY + '%'} r="60%">
          <stop offset="0" stopColor={`hsl(${hue2} 75% 62%)`} stopOpacity="0.32" />
          <stop offset="1" stopColor={`hsl(${hue2} 75% 62%)`} stopOpacity="0" />
        </radialGradient>
        <linearGradient id={id + 'foot'} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0.4" stopColor="#05070d" stopOpacity="0" />
          <stop offset="1" stopColor="#05070d" stopOpacity="0.92" />
        </linearGradient>
        <linearGradient id={id + 'fade'} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0.3" stopColor="#fff" />
          <stop offset="0.82" stopColor="#fff" stopOpacity="0.12" />
        </linearGradient>
        <mask id={id + 'mask'} maskUnits="userSpaceOnUse" x="0" y="0" width={W} height={H}>
          <rect width={W} height={H} fill={`url(#${id}fade)`} />
        </mask>
      </defs>
      <rect width={W} height={H} fill={`url(#${id}bg)`} />
      <rect width={W} height={H} fill={`url(#${id}glow)`} />
      <g mask={`url(#${id}mask)`}>{motif(rand, ink)}</g>
      <rect width={W} height={H} fill={`url(#${id}foot)`} />
    </svg>
  );
}
