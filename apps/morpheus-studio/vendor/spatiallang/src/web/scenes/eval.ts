/**
 * sceneStateAt(baked, t) — the whole of playback.
 *
 * Pure and deterministic: reads only the BakedScene (plain numbers), no clock, no randomness, no
 * world access. Scrubbing is calling it with any t; playing is calling it with t = frame / fps.
 */
import type { Shot } from '../viewport3d.js';
import { headingOf, type BakedScene, type Motion, type P3 } from './bake.js';

export interface ActorState extends P3 {
  headingDeg: number;
  pitchDeg?: number;
  bankDeg?: number;
  pose: string;
  walking: boolean;
  flying?: boolean;
  gaze?: string | P3;
}

export interface PropState extends P3 {
  headingDeg?: number;
  pitchDeg?: number;
  bankDeg?: number;
}

export interface SceneState {
  t: number;
  frame: number;
  actors: Record<string, ActorState>;
  props: Record<string, PropState>;
  /** Overrides active at t: the studio draws these over the frozen world */
  overrides: Array<{ ref: string; field: string; value: unknown }>;
  shot: { index: number; source: string; label?: string; shot: Shot | null; cut: boolean } | null;
}

const r3 = (v: number) => Math.round(v * 1000) / 1000;

/** Shortest-arc signed angle difference in degrees (-180..180) */
function angleDiffDeg(from: number, to: number): number {
  return ((((to - from) % 360) + 540) % 360) - 180;
}

function along(
  m: Motion,
  t: number,
): { p: P3; heading: number | null; pitchDeg: number; bankDeg: number; moving: boolean; flying: boolean } {
  const n = m.pts.length;
  const isFlight = m.kind === 'fly' || Boolean(m.arc && m.arc > 0.05) || m.pts.some((pt) => pt.z > 0.5);
  if (n === 1 || t <= m.t0) {
    return { p: m.pts[0], heading: null, pitchDeg: 0, bankDeg: 0, moving: false, flying: false };
  }
  if (t >= m.t1) {
    return {
      p: m.pts[n - 1],
      heading: n > 1 ? headingOf(m.pts[n - 2], m.pts[n - 1]) : null,
      pitchDeg: 0,
      bankDeg: 0,
      moving: false,
      flying: false,
    };
  }

  const total = m.cum[n - 1];
  const rawU = Math.max(0, Math.min(1, (t - m.t0) / Math.max(1e-6, m.t1 - m.t0)));
  // Apply smooth damping blend if configured
  const damp = Math.max(0, Math.min(1, m.damping ?? (isFlight ? 0.2 : 0)));
  const smoothU = rawU * rawU * (3 - 2 * rawU);
  const u = rawU * (1 - damp) + smoothU * damp;

  const d = u * total;
  let i = 1;
  while (i < n - 1 && m.cum[i] < d) i++;
  const a = m.pts[i - 1];
  const b = m.pts[i];
  const seg = m.cum[i] - m.cum[i - 1] || 1;
  const k = Math.max(0, Math.min(1, (d - m.cum[i - 1]) / seg));

  const arcH = m.arc ?? 0;
  const arcLift = arcH > 0 ? 4 * arcH * u * (1 - u) : 0;
  // Derivative of 4 * arcH * u * (1 - u) with respect to u is 4 * arcH * (1 - 2 * u)
  const arcSlopeZ = arcH > 0 && total > 0.1 ? (4 * arcH * (1 - 2 * u)) / total : 0;

  const baseZ = a.z + (b.z - a.z) * k;
  const x = r3(a.x + (b.x - a.x) * k);
  const y = r3(a.y + (b.y - a.y) * k);
  const z = r3(baseZ + arcLift);

  const horizSeg = Math.hypot(b.x - a.x, b.y - a.y);
  const segSlopeZ = horizSeg > 0.05 ? (b.z - a.z) / horizSeg : 0;
  const pitchDeg = isFlight
    ? r3(Math.max(-45, Math.min(45, (Math.atan2(segSlopeZ + arcSlopeZ, 1) * 180) / Math.PI)))
    : 0;

  let heading = headingOf(a, b);
  let bankDeg = 0;
  if (n > 2 && (m.bank || isFlight)) {
    const maxBank = m.bank ?? 18;
    const prevHeading = i > 1 ? headingOf(m.pts[i - 2], a) : heading;
    const nextHeading = i < n - 1 ? headingOf(b, m.pts[i + 1]) : heading;
    const turnDelta = angleDiffDeg(prevHeading, nextHeading);
    // Smoothly blend heading across waypoint corners and bank into the turn
    heading = prevHeading + angleDiffDeg(prevHeading, heading) * Math.min(1, k * 1.5);
    bankDeg = r3(Math.max(-maxBank, Math.min(maxBank, (turnDelta / 45) * maxBank * Math.sin(k * Math.PI))));
  }

  return {
    p: { x, y, z },
    heading,
    pitchDeg,
    bankDeg,
    moving: true,
    flying: isFlight,
  };
}

export function sceneStateAt(baked: BakedScene, tIn: number): SceneState {
  const t = Math.max(0, Math.min(baked.duration, tIn));
  const frame = Math.round(t * baked.fps);
  const actors: Record<string, ActorState> = {};
  const pos = (id: string) => actors[id];

  for (const a of Object.values(baked.actors)) {
    let p = a.start;
    let heading = a.startHeading;
    let pitchDeg = 0;
    let bankDeg = 0;
    let walking = false;
    let flying = false;
    for (const m of a.motions) {
      if (m.t0 > t) break;
      const s = along(m, t);
      p = s.p;
      if (s.heading !== null) heading = s.heading;
      if (s.moving) {
        pitchDeg = s.pitchDeg;
        bankDeg = s.bankDeg;
        if (m.kind === 'fly' || s.flying) flying = true;
        else if (m.kind === 'walk') walking = true;
      }
    }
    let pose = a.startPose;
    for (const ps of a.poses) if (ps.t <= t) pose = ps.base;
    actors[a.id] = {
      ...p,
      headingDeg: r3(heading),
      ...(pitchDeg ? { pitchDeg } : {}),
      ...(bankDeg ? { bankDeg } : {}),
      pose: flying ? 'FLY' : walking ? 'WALK' : pose,
      walking: walking || flying,
      ...(flying ? { flying: true } : {}),
    };
  }
  // Gaze second, so it can look at other actors' positions at the same t
  for (const a of Object.values(baked.actors)) {
    const g = [...a.gazes].reverse().find((x) => x.t <= t && t < x.until);
    if (!g) continue;
    const me = actors[a.id];
    const target = typeof g.target === 'string' ? pos(g.target) : g.target;
    if (!target) continue;
    me.gaze = g.target;
    if (!me.walking && (me.pose === 'IDLE_STAND' || /STAND|LEAN|WAVE/.test(me.pose))) me.headingDeg = r3(headingOf(me, target));
  }

  const props: Record<string, PropState> = {};
  for (const pr of baked.props) {
    if (pr.motion.t0 <= t) {
      const s = along(pr.motion, t);
      props[pr.ref] = {
        ...s.p,
        ...(s.heading !== null ? { headingDeg: r3(s.heading) } : {}),
        ...(s.pitchDeg ? { pitchDeg: s.pitchDeg } : {}),
        ...(s.bankDeg ? { bankDeg: s.bankDeg } : {}),
      };
    }
  }

  // Active overrides; for one ref+field the latest-starting one wins (a beat's change over the scene-wide setting)
  const winner = new Map<string, { from: number; ref: string; field: string; value: unknown }>();
  for (const o of baked.overrides) {
    const from = o.from ?? 0;
    if (from > t || (o.until != null && t >= o.until)) continue;
    const key = `${o.ref}|${o.field}`;
    if (!winner.has(key) || from >= winner.get(key)!.from) {
      winner.set(key, { from, ref: o.ref, field: o.field, value: o.resolved ?? o.value });
    }
  }
  const overrides = [...winner.values()].map(({ ref, field, value }) => ({ ref, field, value }));
  for (const o of overrides) if (o.field === 'at' && !props[o.ref]) props[o.ref] = o.value as P3;

  let shot: SceneState['shot'] = null;
  for (let i = 0; i < baked.shots.length; i++) {
    const s = baked.shots[i];
    if (s.t > t) break;
    shot = { index: i, source: s.source, label: s.label, shot: s.shot, cut: Math.round(s.t * baked.fps) === frame };
  }
  return { t: r3(t), frame, actors, props, overrides, shot };
}

/** Every frame of a scene, for determinism checks and contact sheets */
export function* sceneFrames(baked: BakedScene) {
  const n = Math.round(baked.duration * baked.fps);
  for (let f = 0; f <= n; f++) yield sceneStateAt(baked, f / baked.fps);
}
