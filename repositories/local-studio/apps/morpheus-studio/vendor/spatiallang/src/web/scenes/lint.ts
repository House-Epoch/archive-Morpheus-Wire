/**
 * scene linter.
 *
 * Bake issues (unknown refs, unreachable walks, bad shots) + scene-level checks. The 4D temporal
 * collision check REUSES the engine's linter: the baked cast is resampled every 0.25 s into a
 * synthetic scope's <Timeline> pathings and handed to runSpatialLinter unchanged. A z-aware twin
 * runs beside it because the engine's check is plan-only (2D).
 */
import { runSpatialLinter } from '../../core/linter.js';
import type { ScopeNode } from '../../core/schema.js';
import { bakeScene, endPose, SceneSpace, worldHash, type BakedScene, type BakeIssue, type SceneLibrary, type Scopes } from './bake.js';
import { sceneStateAt } from './eval.js';
import { flattenScene, type Scene } from './schema.js';

const STEP = 0.25;

export interface SceneLintReport {
  scene: string;
  errors: number;
  warnings: number;
  issues: BakeIssue[];
  temporal: { engine2D: number; zAware: number };
}

export function lintScene(scopes: Scopes, scene: Scene, baked: BakedScene, library: SceneLibrary = {}): SceneLintReport {
  const issues: BakeIssue[] = [...baked.issues];
  const add = (severity: 'ERROR' | 'WARN', code: string, target: string, msg: string) => issues.push({ severity, code, target, msg });
  const flat = flattenScene(scene);

  if (baked.worldHash !== worldHash(scopes)) add('WARN', 'STALE_BAKE', scene.id, 'The world changed since this scene was baked; re-bake before playing.');

  // Time range
  for (const a of flat.actions) {
    if (a.t < 0 || a.t > scene.duration) add('ERROR', 'TIME_OUT_OF_RANGE', `${a.kind}@${a.t}`, `Action starts at t=${a.t}s, outside 0..${scene.duration}s.`);
  }
  for (const act of Object.values(baked.actors)) {
    for (const m of act.motions) {
      if (m.t1 > scene.duration + 1e-6) add('ERROR', 'TIME_OUT_OF_RANGE', act.id, `"${act.id}" is still moving at t=${m.t1.toFixed(1)}s, after the scene ends (${scene.duration}s).`);
      const len = m.cum[m.cum.length - 1];
      const speed = len / Math.max(1e-3, m.t1 - m.t0);
      if (m.kind === 'walk' && speed > 3) add('WARN', 'WALK_TOO_FAST', act.id, `"${act.id}" covers ${len.toFixed(1)} m in ${(m.t1 - m.t0).toFixed(1)} s (${speed.toFixed(1)} m/s).`);
    }
    const overlaps = act.motions.filter((m, i) => i > 0 && m.t0 < act.motions[i - 1].t1 - 1e-6);
    for (const m of overlaps) add('ERROR', 'ACTION_OVERLAP', act.id, `"${act.id}" starts a new move at t=${m.t0}s before the previous one ends.`);
  }

  // Shots
  if (!baked.shots.length || baked.shots[0].t > 0) add('WARN', 'SHOT_GAP', scene.id, 'No shot at t=0: the studio would open on whatever camera was last used.');
  baked.shots.forEach((s, i) => {
    if (s.shot?.kind === 'follow' && !baked.actors[s.shot.subject]) add('ERROR', 'SHOT_FOLLOW_NOT_IN_CAST', s.source, `Shot at t=${s.t}s follows "${s.shot.subject}", who is not in the cast.`);
    if (s.shot?.kind === 'fixed' && Object.keys(baked.actors).length) {
      const end = baked.shots[i + 1]?.t ?? scene.duration;
      const sh = s.shot;
      const hfov = Math.atan(Math.tan(((sh.fov / 2) * Math.PI) / 180) * (16 / 9));
      const seen = [s.t, (s.t + end) / 2, Math.max(s.t, end - 0.01)].some((t) =>
        Object.values(sceneStateAt(baked, t).actors).some((a) => {
          const dx = a.x - sh.x;
          const dy = a.y - sh.y;
          const dist = Math.hypot(dx, dy);
          if (dist > 250 || a.z + 1 - sh.z > 8) return false;
          const yaw = (sh.yaw * Math.PI) / 180;
          const [fx, fy] = [-Math.sin(yaw), -Math.cos(yaw)];
          const ang = Math.acos(Math.max(-1, Math.min(1, (dx * fx + dy * fy) / (dist || 1))));
          return dist < 1 || ang <= hfov;
        })
      );
      if (!seen) add('WARN', 'SHOT_MISSES_ACTION', s.source, `Fixed shot at t=${s.t}s (${s.label ?? s.source}) never has a cast member in frame.`);
    }
  });

  // Overrides: two overrides of one thing that disagree while both are active
  const ov = baked.overrides;
  for (let i = 0; i < ov.length; i++)
    for (let j = i + 1; j < ov.length; j++) {
      const [a, b] = [ov[i], ov[j]];
      if (a.ref !== b.ref || a.field !== b.field || JSON.stringify(a.value) === JSON.stringify(b.value)) continue;
      const lo = Math.max(a.from ?? 0, b.from ?? 0);
      const hi = Math.min(a.until ?? Infinity, b.until ?? Infinity);
      // Scene-wide + beat override is a deliberate change (later one wins); only flag same-start clashes
      if (lo < hi && (a.from ?? 0) === (b.from ?? 0)) add('WARN', 'OVERRIDE_CONFLICT', a.ref, `"${a.field}" of ${a.ref} is set to ${JSON.stringify(a.value)} and ${JSON.stringify(b.value)} at once.`);
    }

  // Doors: a walk through a portal that is LOCKED (in the world, or by override) at that moment
  for (const c of baked.portalCrossings) {
    const sc = scopes[c.scopeId];
    const portal = sc?.frames.flatMap((f) => f.portals || []).find((p) => p.id === c.portal || p.stitchId === c.portal);
    if (!portal) continue;
    const st = sceneStateAt(baked, c.t).overrides.find((o) => o.field === 'state' && o.ref === `${c.scopeId}#${portal.id}`);
    const state = (st?.value as string) ?? portal.state;
    if (state === 'LOCKED') add('ERROR', 'DOOR_LOCKED_ON_PATH', `${c.scopeId}#${portal.id}`, `"${c.actor}" walks through ${portal.id} at t=${c.t}s while it is LOCKED.`);
  }

  // 4D collisions, engine check reused verbatim on a synthetic scope
  const ids = Object.keys(baked.actors);
  const samples: Record<string, Array<{ x: number; y: number; z: number }>> = Object.fromEntries(ids.map((id) => [id, []]));
  for (let t = 0; t <= scene.duration + 1e-9; t += STEP) {
    const st = sceneStateAt(baked, t);
    for (const id of ids) samples[id].push(st.actors[id]);
  }
  const synthetic: ScopeNode = {
    id: `/scene/${scene.id}`,
    tag: 'Scope',
    title: scene.id,
    parent: null,
    w: 1,
    d: 1,
    heightZ: 3,
    unit: '1m',
    baseBiome: 'TEMPERATE_GRASSLAND',
    status: 'ACTIVE',
    regions: [],
    worldEdges: [],
    zones: [],
    routes: [],
    frames: [],
    stickers: [],
    actors: [],
    lights: [],
    timelines: [
      {
        id: scene.id,
        duration: scene.duration,
        fps: scene.fps,
        loop: false,
        tracks: [],
        cameraTracks: [],
        pathings: ids.map((id) => ({
          id: `${id}_pathing`,
          target: id,
          start: 0,
          end: (samples[id].length - 1) * STEP,
          mode: 'OFF_ROUTE_DIRECT' as const,
          waypoints: samples[id].map((p) => [p.x, p.y] as [number, number]),
        })),
      },
    ],
  };
  const engine = runSpatialLinter(synthetic, {}).issues.filter((i) => i.code === 'TEMPORAL_COLLISION');
  let zAware = 0;
  for (let i = 0; i < ids.length; i++)
    for (let j = i + 1; j < ids.length; j++) {
      const A = samples[ids[i]];
      const B = samples[ids[j]];
      for (let k = 0; k < A.length; k++) {
        if (Math.hypot(A[k].x - B[k].x, A[k].y - B[k].y) < 0.5 && Math.abs(A[k].z - B[k].z) < 1.5) {
          zAware++;
          add('ERROR', 'TEMPORAL_COLLISION', `${ids[i]} <-> ${ids[j]} @ t=${(k * STEP).toFixed(2)}s`, `"${ids[i]}" and "${ids[j]}" occupy the same spot at t=${(k * STEP).toFixed(2)}s (${A[k].x.toFixed(1)}, ${A[k].y.toFixed(1)}, z ${A[k].z.toFixed(1)}).`);
          break;
        }
      }
    }
  for (const e of engine) if (!issues.some((i) => i.code === 'TEMPORAL_COLLISION' && i.target.split(' @')[0] === e.target.split(' @')[0]))
    add('WARN', 'TEMPORAL_COLLISION_2D_ONLY', e.target, `${e.msg} (engine 2D check; different floors, so not a real collision)`);

  // Story continuity: an actor who appears in the previous scene should start where it ended
  if (scene.after && library[scene.after]) {
    const prev = bakeScene(scopes, library[scene.after], library);
    const prevSpace = new SceneSpace(scopes, prev.at);
    const space = new SceneSpace(scopes, scene.at);
    for (const c of scene.cast) {
      const pa = prev.actors[c.id];
      if (!pa || c.at === '@after') continue;
      const a = prevSpace.toRoot(endPose(pa, prev.duration));
      const b = space.toRoot(baked.actors[c.id].start);
      const gap = Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z);
      if (gap > 1.5) add('WARN', 'CHAIN_DISCONTINUITY', c.id, `"${c.id}" ends "${scene.after}" ${gap.toFixed(1)} m from where "${scene.id}" starts them; use at="@after".`);
    }
  }

  return {
    scene: scene.id,
    errors: issues.filter((i) => i.severity === 'ERROR').length,
    warnings: issues.filter((i) => i.severity === 'WARN').length,
    issues,
    temporal: { engine2D: engine.length, zAware },
  };
}
