import { applyTransform, composeTransforms, invertTransform, scopeToRootTransform, type PlanTransform } from '../../core/nesting.js';
import { RIG_VIEWS, viewOffset } from '../cameras.js';
import type { ActorPose, MovedPropPose, Shot } from '../viewport3d.js';
import { walkPoseAt, type WalkPoint } from '../walk.js';
import type { Scopes } from '../world.js';
import type { BakedScene } from './bake.js';
import { sceneStateAt } from './eval.js';

/**
 * What the studio plays: a recorded scene, or the built-in visitor walk, expressed in the
 * coordinates of the place being viewed. The world itself never changes while it plays.
 */
export interface Playback {
  id: string;
  title: string;
  duration: number;
  /** Seconds the clock runs before it wraps (duration plus a short hold) */
  cycle: number;
  builtin: boolean;
  /** Beat marks for the scrubber */
  beats: Array<{ t: number; label?: string }>;
  /** Subject keys of the cast (`actor:<id>`) with display names and optional callout metadata */
  cast: Array<{ key: string; name: string; calloutId?: string; descriptor?: string }>;
  /** Director's cuts: when, what they are called, who/what they are about, and the rig they look through */
  shots: Array<{ t: number; label?: string; subjects?: string[]; rig?: string }>;
  /** Camera rigs the cuts look through */
  rigIds: string[];
  errors: number;
  /** Moved props by subject key (`<scope>#<id>`), in their own scope's plan coordinates */
  stateAt(t: number): {
    actors: Record<string, ActorPose>;
    shot: Shot | null;
    props?: Record<string, MovedPropPose>;
  };
}

export const actorKey = (castId: string) => `actor:${castId}`;
const HOLD = 2;

/** A baked scene seen from `activeId` (null when the scene is anchored in a different world) */
export function sceneToPlayback(scopes: Scopes, baked: BakedScene, title: string, activeId: string): Playback | null {
  if (!scopes[baked.at] || !scopes[activeId]) return null;
  const toRoot = scopeToRootTransform(scopes, baked.at);
  const viewRoot = scopeToRootTransform(scopes, activeId);
  const t: PlanTransform = composeTransforms(invertTransform(viewRoot), toRoot);
  const castIds = new Set(Object.keys(baked.actors));
  const subjectOf = (s: string) => (castIds.has(s) ? actorKey(s) : s);
  // A heading (atan2(dx, dy)) and a camera yaw (forward = -sin, -cos) both turn with the place
  const turnHeading = (deg: number) => {
    const r = (deg * Math.PI) / 180;
    const [sx, sy] = [Math.sin(r), Math.cos(r)];
    return (Math.atan2(t.a * sx + t.c * sy, t.b * sx + t.d * sy) * 180) / Math.PI;
  };
  const turnYaw = (deg: number) => {
    const r = (deg * Math.PI) / 180;
    const [fx, fy] = [-Math.sin(r), -Math.cos(r)];
    return (Math.atan2(-(t.a * fx + t.c * fy), -(t.b * fx + t.d * fy)) * 180) / Math.PI;
  };
  const toView = (shot: Shot | null): Shot | null => {
    if (!shot) return null;
    if (shot.kind === 'fixed') {
      const [x, y] = applyTransform(t, shot.x, shot.y);
      return { ...shot, x, y, z: shot.z + t.z, yaw: turnYaw(shot.yaw) };
    }
    if (shot.kind === 'follow') return { ...shot, subject: subjectOf(shot.subject) };
    return shot;
  };
  const shots = baked.shots.map((s) => ({ ...s, shot: toView(s.shot) }));
  // A prop is drawn inside its own scope, so its moves go from anchor coordinates back to that scope
  const propTransforms = new Map<string, PlanTransform>();
  const propTransform = (key: string) => {
    let pt = propTransforms.get(key);
    const scopeId = key.slice(0, key.lastIndexOf('#'));
    if (!pt && scopes[scopeId])
      propTransforms.set(key, (pt = composeTransforms(invertTransform(scopeToRootTransform(scopes, scopeId)), toRoot)));
    return pt;
  };
  return {
    id: baked.id,
    title,
    duration: baked.duration,
    cycle: baked.duration + HOLD,
    builtin: false,
    beats: baked.shots.map((s) => ({ t: s.t, label: s.label })),
    cast: Object.values(baked.actors).map((a) => ({
      key: actorKey(a.id),
      name: a.name || a.id.replace(/_/g, ' '),
      ...(a.calloutId ? { calloutId: a.calloutId } : {}),
      ...(a.descriptor ? { descriptor: a.descriptor } : {}),
    })),
    shots: shots.map((s) => ({
      t: s.t,
      label: s.label,
      subjects: shotSubjects(s.shot),
      rig: s.shot?.kind === 'rig' ? s.shot.id : undefined,
    })),
    rigIds: [...new Set(shots.flatMap((s) => (s.shot?.kind === 'rig' ? [s.shot.id] : [])))],
    errors: baked.issues.filter((i) => i.severity === 'ERROR').length,
    stateAt(time) {
      const st = sceneStateAt(baked, time);
      const actors: Record<string, ActorPose> = {};
      for (const [id, a] of Object.entries(st.actors)) {
        const [x, y] = applyTransform(t, a.x, a.y);
        let gazeTarget: string | { x: number; y: number; z: number } | undefined;
        if (typeof a.gaze === 'string') {
          gazeTarget = castIds.has(a.gaze) ? actorKey(a.gaze) : a.gaze;
        } else if (a.gaze && typeof a.gaze === 'object') {
          const [gx, gy] = applyTransform(t, a.gaze.x, a.gaze.y);
          gazeTarget = { x: gx, y: gy, z: a.gaze.z + t.z };
        }
        actors[actorKey(id)] = {
          x,
          y,
          z: a.z + t.z,
          headingDeg: turnHeading(a.headingDeg),
          pose: a.pose,
          walking: a.walking,
          ...(a.pitchDeg ? { pitchDeg: a.pitchDeg } : {}),
          ...(a.bankDeg ? { bankDeg: a.bankDeg } : {}),
          ...(a.flying ? { flying: true } : {}),
          ...(gazeTarget ? { gazeTarget } : {}),
        };
      }
      const props: Record<string, MovedPropPose> = {};
      for (const [key, p] of Object.entries(st.props ?? {})) {
        const pt = propTransform(key);
        if (pt) {
          const [x, y] = applyTransform(pt, p.x, p.y);
          props[key] = {
            x,
            y,
            ...(p.z !== undefined ? { z: p.z + pt.z } : {}),
            ...(p.headingDeg !== undefined ? { headingDeg: turnHeading(p.headingDeg) } : {}),
            ...(p.pitchDeg !== undefined ? { pitchDeg: p.pitchDeg } : {}),
            ...(p.bankDeg !== undefined ? { bankDeg: p.bankDeg } : {}),
          };
        }
      }
      return { actors, shot: st.shot ? shots[st.shot.index].shot : null, props };
    },
  };
}

/** Who or what a cut is about: the people and things it should show */
function shotSubjects(shot: Shot | null): string[] {
  if (!shot) return [];
  if (shot.kind === 'framed')
    return [shot.on, shot.type === 'ots' ? undefined : shot.over, shot.with].filter((x): x is string => Boolean(x));
  if (shot.kind === 'rig' && shot.aim) return [shot.aim];
  if (shot.kind === 'follow') return [shot.subject.replace(/^actor:/, '')];
  return [];
}

/** The visitor's looping walk through the building in view, as the default scene */
export function walkToPlayback(path: WalkPoint[]): Playback {
  const legs = path.slice(1).reduce((acc, p, i) => acc + Math.hypot(p.x - path[i].x, p.y - path[i].y, p.z - path[i].z), 0);
  const cycle = legs / 1.3 + 5;
  const key = actorKey('visitor');
  const chase = viewOffset(RIG_VIEWS.find((v) => v.name === 'Chase')!, 4.2, 1.5);
  return {
    id: '__visitor',
    title: 'Visitor walk',
    duration: cycle,
    cycle,
    builtin: true,
    beats: [{ t: 0, label: 'Arrive' }],
    cast: [{ key, name: 'Visitor' }],
    shots: [{ t: 0, label: 'Chase' }],
    rigIds: [],
    errors: 0,
    stateAt(time) {
      const p = walkPoseAt(path, time);
      return {
        actors: { [key]: { x: p.x, y: p.y, z: p.z, headingDeg: p.headingDeg, pose: 'IDLE_STAND', walking: p.walking } },
        shot: { kind: 'follow', subject: key, offset: chase, fov: 55 },
      };
    },
  };
}

/** Scene time shared by the model and the plan: play, pause, seek, and wrap at the cycle */
export class SceneClock {
  playing = true;
  private base = 0;
  private started = performance.now();

  constructor(public cycle = 1) {}

  time(): number {
    const raw = this.playing ? this.base + (performance.now() - this.started) / 1000 : this.base;
    return this.cycle > 0 ? ((raw % this.cycle) + this.cycle) % this.cycle : raw;
  }

  play() {
    if (this.playing) return;
    this.started = performance.now();
    this.playing = true;
  }

  pause() {
    if (!this.playing) return;
    this.base = this.time();
    this.playing = false;
  }

  seek(t: number) {
    this.base = Math.max(0, t);
    this.started = performance.now();
  }

  restart(cycle: number) {
    this.cycle = cycle;
    this.seek(0);
  }
}
