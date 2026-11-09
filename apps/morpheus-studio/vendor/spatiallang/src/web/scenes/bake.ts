/**
 * Bake a Scene against the frozen world (promoted from EXP-007).
 *
 * Baking resolves every ref and plans every walk ONCE, into plain numbers in the scene's anchor
 * coordinates. The result (BakedScene) is all `sceneStateAt` needs, so playback never touches the
 * world and never re-runs a pathfinder. The bake records the world hash it was made against; if
 * the world changes, the bake is stale and gets rebuilt (still deterministic: same world + same
 * scene = same bake).
 */
import { computeMultiScopePath } from '../../core/linter.js';
import { getInteractionApproachPoint, isBedProp, isSeatingProp, isSolidObstacle } from '../../core/navigation.js';
import { applyTransform, composeWorld, invertTransform, scopeToRootTransform, type PlanTransform } from '../../core/nesting.js';
import type { ScopeNode, Sticker } from '../../core/schema.js';
import { hallwayPath } from '../walk.js';
import { RIG_VIEWS, defaultDistance, viewOffset } from '../cameras.js';
import type { Shot } from '../viewport3d.js';
import { flattenScene, type Override, type Place, type Scene } from './schema.js';

export type Scopes = Record<string, ScopeNode>;
export interface P3 {
  x: number;
  y: number;
  z: number;
}
export interface Motion {
  t0: number;
  t1: number;
  pts: P3[];
  /** Cumulative 3D length at each point */
  cum: number[];
  kind: 'walk' | 'fly' | 'settle' | 'prop';
  arc?: number;
  bank?: number;
  damping?: number;
}
export interface BakedActor {
  id: string;
  name?: string;
  type: string;
  calloutId?: string;
  descriptor?: string;
  start: P3;
  startHeading: number;
  startPose: string;
  motions: Motion[];
  poses: Array<{ t: number; base: string; dur: number }>;
  gazes: Array<{ t: number; until: number; target: string | P3 }>;
  /** Scope the actor ends in (for chaining) */
  endScope: string;
}
export interface BakedShot {
  t: number;
  label?: string;
  source: string;
  shot: Shot | null;
}
export interface BakeIssue {
  severity: 'ERROR' | 'WARN';
  code: string;
  target: string;
  msg: string;
}
export interface BakedScene {
  id: string;
  at: string;
  duration: number;
  fps: number;
  worldHash: string;
  actors: Record<string, BakedActor>;
  props: Array<{ ref: string; from: P3; motion: Motion }>;
  overrides: Array<Override & { resolved?: P3; kind: string }>;
  shots: BakedShot[];
  /** Portals each walk passes, with the time it reaches them (for door-state lint) */
  portalCrossings: Array<{ actor: string; portal: string; scopeId: string; t: number }>;
  issues: BakeIssue[];
}

export const WALK_SPEED = 1.3;
const SETTLE = 0.8;
const r3 = (v: number) => Math.round(v * 1000) / 1000;

/** Fingerprint of the frozen world a bake was made against (FNV-1a, runs in the browser too) */
export function worldHash(scopes: Scopes): string {
  const text = JSON.stringify(scopes);
  let h1 = 0x811c9dc5;
  let h2 = 0x01000193;
  for (let i = 0; i < text.length; i++) {
    const c = text.charCodeAt(i);
    h1 = Math.imul(h1 ^ c, 0x01000193);
    h2 = Math.imul(h2 ^ c, 0x811c9dc5);
  }
  return ((h1 >>> 0).toString(16).padStart(8, '0') + (h2 >>> 0).toString(16).padStart(8, '0')).slice(0, 12);
}

/** Heading convention of the studio's walker: atan2(dx, dy) in degrees, S = 0 */
export const headingOf = (a: { x: number; y: number }, b: { x: number; y: number }) => (Math.atan2(b.x - a.x, b.y - a.y) * 180) / Math.PI;
const FACING_HEADING: Record<string, number> = { S: 0, E: 90, N: 180, W: -90 };

export interface Resolved {
  scopeId: string;
  id: string;
  kind: 'sticker' | 'actor' | 'pin' | 'frame' | 'portal' | 'scope';
  local: [number, number];
  p: P3;
  el: any;
  frame?: any;
}

/** Scene-space resolver over the frozen world */
export class SceneSpace {
  readonly composed: Map<string, PlanTransform>;
  readonly depth: Map<string, number>;
  constructor(readonly scopes: Scopes, readonly at: string) {
    const cw = composeWorld(scopes, at);
    this.composed = new Map(cw.map((c) => [c.scope.id, c.transform]));
    this.depth = new Map(cw.map((c) => [c.scope.id, c.depth]));
    if (scopes[at] && !this.composed.has(at)) this.composed.set(at, { a: 1, b: 0, c: 0, d: 1, e: 0, f: 0, z: 0 });
  }
  normalize(ref: string): { scopeId: string; id: string } {
    const [path, id = ''] = ref.split('#');
    if (!path) return { scopeId: this.at, id };
    return { scopeId: path.startsWith('/') ? path : `${this.at}/${path}`, id };
  }
  toAnchor(scopeId: string, x: number, y: number, dz = 0): P3 {
    const t = this.composed.get(scopeId)!;
    const [ax, ay] = applyTransform(t, x, y);
    return { x: r3(ax), y: r3(ay), z: r3(t.z + dz) };
  }
  resolve(ref: string): Resolved | { error: string } {
    const { scopeId, id } = this.normalize(ref);
    const sc = this.scopes[scopeId];
    if (!sc) return { error: `scope "${scopeId}" does not exist` };
    if (!this.composed.has(scopeId)) return { error: `scope "${scopeId}" is not part of the scene's world around "${this.at}"` };
    const out = (kind: Resolved['kind'], x: number, y: number, el: any, dz = 0, frame?: any): Resolved => ({
      scopeId,
      id,
      kind,
      local: [x, y],
      p: this.toAnchor(scopeId, x, y, dz),
      el,
      frame,
    });
    if (!id) return out('scope', sc.w / 2, sc.d / 2, sc);
    const st = sc.stickers?.find((s) => s.id === id);
    if (st) return out('sticker', st.x, st.y, st, 0);
    const ac = sc.actors?.find((a) => a.id === id);
    if (ac) return out('actor', ac.x, ac.y, ac, ac.z || 0);
    const pin = sc.lights?.find((p) => p.id === id);
    if (pin) return out('pin', pin.x, pin.y, pin, 0);
    for (const f of sc.frames || []) {
      if (f.id === id) return out('frame', f.x + f.w / 2, f.y + f.d / 2, f);
      const pt = f.portals?.find((p) => p.id === id || p.stitchId === id);
      if (pt) {
        const px = pt.edge === 'W' ? f.x : pt.edge === 'E' ? f.x + f.w : f.x + pt.offset;
        const py = pt.edge === 'N' ? f.y : pt.edge === 'S' ? f.y + f.d : f.y + pt.offset;
        return out('portal', px, py, pt, 0, f);
      }
    }
    return { error: `"${id}" not found in "${scopeId}"` };
  }
  /** Anchor -> composition-root coordinates (for comparing scenes with different anchors) */
  toRoot(p: P3): P3 {
    const t = scopeToRootTransform(this.scopes, this.at);
    const [x, y] = applyTransform(t, p.x, p.y);
    return { x: r3(x), y: r3(y), z: r3(p.z + t.z) };
  }
  fromRoot(p: P3): P3 {
    const t = invertTransform(scopeToRootTransform(this.scopes, this.at));
    const [x, y] = applyTransform(t, p.x, p.y);
    return { x: r3(x), y: r3(y), z: r3(p.z + t.z) };
  }
  /** Which composed scope a point is in (deepest whose footprint holds it at about that height) */
  scopeAt(p: P3): string {
    return this.scopeAtOrNull(p) ?? this.at;
  }
  scopeAtOrNull(p: P3): string | null {
    let best: string | null = null;
    let depth = -1;
    for (const [id, t] of this.composed) {
      const sc = this.scopes[id];
      if (!sc || Math.abs(t.z - p.z) > 1.5) continue;
      const [lx, ly] = applyTransform(invertTransform(t), p.x, p.y);
      if (lx < 0 || ly < 0 || lx > sc.w || ly > sc.d) continue;
      const d = this.depth.get(id) ?? 0;
      if (d > depth) [best, depth] = [id, d];
    }
    return best;
  }
}

function motionOf(
  pts: P3[],
  t0: number,
  t1: number,
  kind: Motion['kind'],
  extra?: { arc?: number; bank?: number; damping?: number },
): Motion {
  const clean = pts.filter(
    (p, i) => i === 0 || Math.hypot(p.x - pts[i - 1].x, p.y - pts[i - 1].y, p.z - pts[i - 1].z) > 0.02,
  );
  const cum = [0];
  for (let i = 1; i < clean.length; i++)
    cum.push(cum[i - 1] + Math.hypot(clean[i].x - clean[i - 1].x, clean[i].y - clean[i - 1].y, clean[i].z - clean[i - 1].z));
  return {
    t0,
    t1,
    pts: clean,
    cum,
    kind,
    ...(extra?.arc !== undefined ? { arc: extra.arc } : {}),
    ...(extra?.bank !== undefined ? { bank: extra.bank } : {}),
    ...(extra?.damping !== undefined ? { damping: extra.damping } : {}),
  };
}

/** Walk plan across the world's floors: engine picks the scope chain, hallways pick the line */
function planLeg(space: SceneSpace, fromScope: string, from: P3, to: { scopeId: string; p: P3; ref?: string }) {
  const local = (scopeId: string, p: P3): [number, number] => {
    const [x, y] = applyTransform(invertTransform(space.composed.get(scopeId)!), p.x, p.y);
    return [x, y];
  };
  if (fromScope === to.scopeId) {
    const sc = space.scopes[fromScope];
    const [a, b] = [local(fromScope, from), local(fromScope, to.p)];
    const dz = from.z - space.composed.get(fromScope)!.z;
    const hPath = hallwayPath(sc, a, b);
    const pts = hPath.map(([x, y]) => space.toAnchor(fromScope, x, y, dz));
    if (pts.length > 0) {
      pts[0] = from;
    }
    return { ok: true, pts, portals: [] as Array<{ portal: string; scopeId: string; at: number }> };
  }
  // Detached story vignettes are references, never walkable: hide them from the scope graph
  const walkable: Scopes = {};
  for (const [id, s] of Object.entries(space.scopes)) if (!s.detached || id === space.at) walkable[id] = s;
  const res = computeMultiScopePath(walkable, fromScope, local(fromScope, from), to.ref ?? [local(to.scopeId, to.p)[0], local(to.scopeId, to.p)[1]]);
  if (!res.reachable) return { ok: false, pts: [from, to.p], portals: [], reason: res.blockedReason };
  const pts: P3[] = [from];
  const portals: Array<{ portal: string; scopeId: string; at: number }> = [];
  res.segments.forEach((seg, i) => {
    if (!space.composed.has(seg.scopeId) || seg.waypoints.length < 2) return;
    const a = seg.waypoints[0];
    const b = seg.waypoints[seg.waypoints.length - 1];
    hallwayPath(space.scopes[seg.scopeId], a, b).forEach(([x, y]) => pts.push(space.toAnchor(seg.scopeId, x, y)));
    if (i < res.portalsTraversed.length) portals.push({ portal: res.portalsTraversed[i], scopeId: seg.scopeId, at: pts.length - 1 });
  });
  pts.push(to.p);
  return { ok: true, pts, portals };
}

export interface SceneLibrary {
  [id: string]: Scene;
}

/** Bake a scene. Never mutates `scopes` (callers can deep-freeze them to prove it). */
export function bakeScene(scopes: Scopes, scene: Scene, library: SceneLibrary = {}, seen = new Set<string>()): BakedScene {
  const issues: BakeIssue[] = [];
  const err = (code: string, target: string, msg: string, severity: 'ERROR' | 'WARN' = 'ERROR') => issues.push({ severity, code, target, msg });
  const space = new SceneSpace(scopes, scene.at);
  const baked: BakedScene = {
    id: scene.id,
    at: scene.at,
    duration: scene.duration,
    fps: scene.fps,
    worldHash: worldHash(scopes),
    actors: {},
    props: [],
    overrides: [],
    shots: [],
    portalCrossings: [],
    issues,
  };
  if (!scopes[scene.at]) {
    err('SCENE_AT_UNKNOWN', scene.at, `Scene "${scene.id}" is anchored at "${scene.at}", which does not exist.`);
    return baked;
  }

  // Previous scene in the story, for "@after" entry states
  let prev: BakedScene | null = null;
  if (scene.after) {
    if (!library[scene.after]) err('CHAIN_UNKNOWN', scene.after, `Scene "${scene.id}" plays after "${scene.after}", which is not in the scene library.`);
    else if (seen.has(scene.after)) err('CHAIN_CYCLE', scene.after, `Scene chain loops back to "${scene.after}".`);
    else prev = bakeScene(scopes, library[scene.after], library, new Set([...seen, scene.id]));
  }
  if (scene.next && !library[scene.next]) err('CHAIN_UNKNOWN', scene.next, `Scene "${scene.id}" continues to "${scene.next}", which is not in the scene library.`);

  const place = (pl: Place, what: string): { scopeId: string; p: P3; ref?: string; res?: Resolved } | null => {
    if (Array.isArray(pl)) {
      const p = { x: pl[0], y: pl[1], z: pl.length >= 3 ? Number(pl[2]) : 0 };
      return { scopeId: space.scopeAt(p), p };
    }
    const r = space.resolve(pl);
    if ('error' in r) {
      err('REF_UNKNOWN', pl, `${what}: ${r.error}.`);
      return null;
    }
    return { scopeId: r.scopeId, p: r.p, ref: `${r.scopeId}#${r.id}`, res: r };
  };

  // Cast: entry state
  const state: Record<string, { p: P3; scope: string; heading: number }> = {};
  for (const c of scene.cast) {
    if (baked.actors[c.id]) err('CAST_DUPLICATE', c.id, `Cast member "${c.id}" is listed twice.`);
    let start: P3 = { x: 0, y: 0, z: 0 };
    let scope = scene.at;
    if (c.ref) {
      const r = space.resolve(c.ref);
      if ('error' in r || r.kind !== 'actor') err('WORLD_ACTOR_UNKNOWN', c.ref, `Cast "${c.id}" stands in for world actor "${c.ref}", which ${'error' in r ? r.error : `is a ${r.kind}, not an actor`}.`);
      else [start, scope] = [r.p, r.scopeId];
    }
    if (c.at === '@after') {
      const pa = prev?.actors[c.id];
      if (!pa) err('CHAIN_ENTRY_MISSING', c.id, `Cast "${c.id}" enters "@after", but "${scene.after ?? '(no after)'}" has no such actor.`);
      else {
        const prevSpace = new SceneSpace(scopes, prev!.at);
        const end = endPose(pa, prev!.duration);
        start = space.fromRoot(prevSpace.toRoot(end));
        scope = space.composed.has(pa.endScope) ? pa.endScope : space.scopeAt(start);
      }
    } else if (c.at !== undefined) {
      const pl = place(c.at, `Cast "${c.id}" entry`);
      if (pl) {
        const explicitZ = c.z !== undefined ? c.z : Array.isArray(c.at) && c.at.length >= 3 ? Number(c.at[2]) : undefined;
        let entryP = { ...pl.p, z: explicitZ !== undefined ? explicitZ : Array.isArray(c.at) ? 0 : pl.p.z };
        let assignedPose = c.pose;
        if (pl.res?.kind === 'sticker') {
          const st = pl.res.el as Sticker;
          const isSeat = isSeatingProp(st);
          const isBed = isBedProp(st);
          if (isSeat && (!assignedPose || assignedPose === 'IDLE_STAND')) {
            assignedPose = 'SIT';
          } else if (isBed && (!assignedPose || assignedPose === 'IDLE_STAND')) {
            assignedPose = 'LIE_SUPINE';
          }
          const isSitting = /SIT/i.test(assignedPose ?? 'IDLE_STAND');
          const isLying = /LIE|SLEEP|RECLINE/i.test(assignedPose ?? 'IDLE_STAND');
          if (!((isSitting && isSeat) || (isLying && isBed))) {
            const app = getInteractionApproachPoint(st);
            entryP = space.toAnchor(pl.scopeId, app.pt[0], app.pt[1], 0);
          }
        } else if (Array.isArray(c.at)) {
          const scopeId = space.scopeAt({ ...pl.p, z: c.z ?? 0 });
          const sc = scopes[scopeId];
          if (sc?.stickers) {
            for (const st of sc.stickers) {
              const dx = st.x - entryP.x;
              const dy = st.y - entryP.y;
              if (Math.hypot(dx, dy) <= 0.45) {
                if (isSeatingProp(st) && (!assignedPose || assignedPose === 'IDLE_STAND')) {
                  assignedPose = 'SIT';
                  entryP.x = st.x;
                  entryP.y = st.y;
                  break;
                } else if (isBedProp(st) && (!assignedPose || assignedPose === 'IDLE_STAND')) {
                  assignedPose = 'LIE_SUPINE';
                  entryP.x = st.x;
                  entryP.y = st.y;
                  break;
                }
              }
            }
          }
        }
        c.pose = assignedPose;
        [start, scope] = [entryP, Array.isArray(c.at) ? space.scopeAt({ ...pl.p, z: c.z ?? 0 }) : pl.scopeId];
      }
    }
    const heading = FACING_HEADING[c.facing ?? 'S'];
    baked.actors[c.id] = {
      id: c.id,
      name: c.name,
      type: c.type,
      ...(c.calloutId ? { calloutId: c.calloutId } : {}),
      ...(c.descriptor ? { descriptor: c.descriptor } : {}),
      start,
      startHeading: heading,
      startPose: c.pose,
      motions: [],
      poses: [],
      gazes: [],
      endScope: scope,
    };
    state[c.id] = { p: start, scope, heading };
  }

  const propPositions = new Map<string, P3>();
  const flat = flattenScene(scene);
  for (const a of flat.actions) {
    if (a.kind === 'move' || (a.kind === 'fly' && a.ref && !a.actor)) {
      const refStr = a.ref!;
      const r = space.resolve(refStr);
      if ('error' in r) {
        err('REF_UNKNOWN', refStr, `${a.kind}: ${r.error}.`);
        continue;
      }
      if (r.kind !== 'sticker') err('MOVE_NOT_PROP', refStr, `${a.kind} targets a ${r.kind}; only props (stickers) move in a scene.`);
      const propKey = `${r.scopeId}#${r.id}`;
      const startPt =
        a.kind === 'fly' && a.from
          ? place(a.from, `Fly "${refStr}" from`)?.p ?? propPositions.get(propKey) ?? r.p
          : propPositions.get(propKey) ?? r.p;
      const waypoints: P3[] = [startPt];
      let curZ = startPt.z;
      for (const wp of [...(a.via ?? []), a.to]) {
        const pl = place(wp, `${a.kind} "${refStr}" target`);
        if (!pl) continue;
        const explicitZ = a.z !== undefined ? a.z : Array.isArray(wp) && wp.length >= 3 ? Number(wp[2]) : undefined;
        const nextZ = explicitZ !== undefined ? explicitZ : curZ;
        curZ = nextZ;
        waypoints.push({ ...pl.p, z: nextZ });
      }
      if (waypoints.length < 2) continue;
      const m0 = motionOf(waypoints, a.t, a.t, 'prop', { arc: a.arc, bank: a.bank, damping: a.damping });
      const length = m0.cum[m0.cum.length - 1];
      const dur =
        a.kind === 'fly'
          ? a.end !== undefined
            ? Math.max(0.1, a.end - a.t)
            : a.dur !== undefined
              ? a.dur
              : Math.max(0.5, length / (a.speed ?? 6.0))
          : a.dur;
      const m = { ...m0, t1: r3(a.t + dur) };
      baked.props.push({ ref: propKey, from: startPt, motion: m });
      propPositions.set(propKey, waypoints[waypoints.length - 1]);
      continue;
    }
    const actorId = a.actor || '';
    const actor = baked.actors[actorId];
    if (!actor) {
      err('CAST_UNKNOWN', actorId, `${a.kind} uses "${actorId}", who is not in the <Cast>.`);
      continue;
    }
    const st = state[actorId];
    if (a.kind === 'fly') {
      const startFrom = a.from ? place(a.from, `Fly "${actorId}" from`)?.p ?? st.p : st.p;
      const pts: P3[] = [startFrom];
      let curZ = startFrom.z;
      let scope = st.scope;
      for (const target of [...(a.via ?? []), a.to]) {
        const dest = place(target, `Fly "${actorId}"`);
        if (!dest) continue;
        const explicitZ = a.z !== undefined ? a.z : Array.isArray(target) && target.length >= 3 ? Number(target[2]) : undefined;
        const nextZ = explicitZ !== undefined ? explicitZ : dest.p.z || curZ;
        curZ = nextZ;
        const p3 = { ...dest.p, z: nextZ };
        pts.push(p3);
        scope = space.scopeAtOrNull(p3) ?? dest.scopeId ?? scope;
      }
      if (pts.length < 2) continue;
      const m0 = motionOf(pts, a.t, a.t, 'fly', {
        arc: a.arc ?? 0,
        bank: a.bank ?? 18,
        damping: a.damping ?? 0.22,
      });
      const length = m0.cum[m0.cum.length - 1];
      const end =
        a.end !== undefined
          ? a.end
          : a.dur !== undefined
            ? a.t + a.dur
            : a.t + Math.max(0.5, length / (a.speed ?? 4.0));
      const m = { ...m0, t1: r3(end) };
      actor.motions.push(m);
      const last = m.pts[m.pts.length - 1];
      st.heading = m.pts.length > 1 ? headingOf(m.pts[m.pts.length - 2], last) : st.heading;
      st.p = last;
      st.scope = scope;
      actor.endScope = scope;
    } else if (a.kind === 'walk') {
      let pts: P3[] = [st.p];
      // Start from the place the walker actually stands in (a door on a slot edge belongs to the room)
      let scope = space.scopeAtOrNull(st.p) ?? st.scope;
      let ok = true;
      const isAirborneWalk =
        (a.z !== undefined && Math.abs(a.z - st.p.z) > 0.5) ||
        (a.arc !== undefined && a.arc > 0.1) ||
        (Array.isArray(a.to) && a.to.length >= 3 && Math.abs(Number(a.to[2]) - st.p.z) > 0.5);
      const crossings: Array<{ portal: string; scopeId: string; idx: number }> = [];
      for (const target of [...(a.via ?? []), a.to]) {
        const dest = place(target, `Walk "${a.actor}"`);
        if (dest && dest.res?.kind === 'sticker' && !isAirborneWalk) {
          const stObj = dest.res.el as Sticker;
          if (!isSeatingProp(stObj) && !isBedProp(stObj)) {
            const app = getInteractionApproachPoint(stObj);
            dest.p = space.toAnchor(dest.scopeId, app.pt[0], app.pt[1], 0);
          }
        }
        if (dest && Array.isArray(target)) {
          const explicitZ = a.z !== undefined ? a.z : target.length >= 3 ? Number(target[2]) : pts[pts.length - 1].z;
          dest.p = { ...dest.p, z: explicitZ };
          dest.scopeId = space.scopeAt(dest.p);
        } else if (dest && a.z !== undefined) {
          dest.p = { ...dest.p, z: a.z };
        }
        if (!dest) {
          ok = false;
          break;
        }
        if (isAirborneWalk) {
          pts.push(dest.p);
          scope = dest.scopeId;
          continue;
        }
        const leg = planLeg(space, scope, pts[pts.length - 1], dest);
        if (!leg.ok) {
          err('WALK_UNREACHABLE', a.actor, `Walk of "${a.actor}" cannot reach ${JSON.stringify(target)}: ${(leg as any).reason}`);
          ok = false;
          break;
        }
        const base = pts.length - 1;
        leg.portals.forEach((pc) => crossings.push({ portal: pc.portal, scopeId: pc.scopeId, idx: base + pc.at }));
        pts = [...pts, ...leg.pts.slice(1)];
        scope = dest.scopeId;
      }
      if (!ok) continue;
      const m0 = motionOf(pts, a.t, a.t, isAirborneWalk ? 'fly' : 'walk', {
        arc: a.arc,
        bank: a.bank,
        damping: a.damping,
      });
      const length = m0.cum[m0.cum.length - 1];
      const end = a.end ?? a.t + length / (a.speed ?? WALK_SPEED);
      const m = { ...m0, t1: r3(end) };
      actor.motions.push(m);
      for (const c of crossings) {
        const k = Math.min(c.idx, m.cum.length - 1);
        baked.portalCrossings.push({ actor: a.actor, portal: c.portal, scopeId: c.scopeId, t: r3(a.t + (m.cum[k] / (length || 1)) * (end - a.t)) });
      }
      const last = m.pts[m.pts.length - 1];
      st.heading = m.pts.length > 1 ? headingOf(m.pts[m.pts.length - 2], last) : st.heading;
      st.p = last;
      st.scope = scope;
      actor.endScope = scope;
    } else if (a.kind === 'pose') {
      let basePose = a.base;
      if (a.on) {
        const seat = place(a.on, `Pose "${a.actor}" on`);
        if (seat) {
          let dest = { ...seat.p, z: st.p.z };
          if (seat.res?.kind === 'sticker') {
            const stObj = seat.res.el as Sticker;
            const isSeat = isSeatingProp(stObj);
            const isBed = isBedProp(stObj);
            if (isSeat && (!basePose || basePose === 'IDLE_STAND')) {
              basePose = 'SIT';
            } else if (isBed && (!basePose || basePose === 'IDLE_STAND')) {
              basePose = 'LIE_SUPINE';
            }
            const isSitting = /SIT/i.test(basePose);
            const isLying = /LIE|SLEEP|RECLINE/i.test(basePose);
            // An explicit pose put on a seat or bed (a library clip like WRITE_BRUSH) is performed there
            const performedOn = (isSeat || isBed) && Boolean(a.base) && a.base !== 'IDLE_STAND';
            if ((isSitting && isSeat) || (isLying && isBed) || performedOn) {
              dest = { ...seat.p, z: st.p.z };
            } else {
              // Never place the person on top of or inside non-interactable objects!
              // Stand in front of it at the interaction approach point!
              const app = getInteractionApproachPoint(stObj);
              dest = space.toAnchor(seat.scopeId, app.pt[0], app.pt[1], 0);
              st.heading = app.headingDeg;
            }
          }
          actor.motions.push(motionOf([st.p, dest], a.t, a.t + (a.dur ?? SETTLE), 'settle'));
          st.p = dest;
        }
      }
      actor.poses.push({ t: a.t, base: basePose, dur: a.dur ?? SETTLE });
    } else if (a.kind === 'gaze') {
      let target: string | P3 | null = null;
      if (baked.actors[a.at]) target = a.at;
      else {
        const g = place(a.at, `Gaze "${a.actor}"`);
        if (g) target = g.p;
      }
      if (target) actor.gazes.push({ t: a.t, until: a.until ?? scene.duration, target });
    }
  }
  for (const act of Object.values(baked.actors)) act.motions.sort((x, y) => x.t0 - y.t0);

  // Overrides: resolve and type-check, never apply
  for (const o of flat.overrides) {
    if (o.field === 'timeOfDay') {
      baked.overrides.push({ ...o, kind: 'env' });
      continue;
    }
    if (o.field === 'variant') {
      const sc = scopes[space.normalize(o.ref).scopeId];
      if (!sc) err('REF_UNKNOWN', o.ref, `Variant override: scope does not exist.`);
      else if (!sc.variants?.[o.value]) err('OVERRIDE_VARIANT_UNKNOWN', o.ref, `Scope has no <LayerVariant id="${o.value}">.`);
      baked.overrides.push({ ...o, kind: 'scope' });
      continue;
    }
    const r = space.resolve(o.ref);
    if ('error' in r) {
      err('REF_UNKNOWN', o.ref, `Override ${o.field}: ${r.error}.`);
      continue;
    }
    const want = { state: 'portal', on: 'pin', at: 'sticker' }[o.field];
    if (r.kind !== want) err('OVERRIDE_FIELD_MISMATCH', o.ref, `"${o.field}" overrides a ${want}, but "${o.ref}" is a ${r.kind}.`);
    let resolved: P3 | undefined;
    if (o.field === 'at') {
      const pl = place(o.value, `Prop override "${o.ref}"`);
      if (pl) resolved = { ...pl.p, z: r.p.z };
    }
    baked.overrides.push({ ...o, ref: `${r.scopeId}#${r.id}`, kind: r.kind, resolved });
  }

  // Shots: saved pins become fixed or follow shots; rig shots become follow shots
  for (const s of flat.shots) {
    if (s.camera) {
      const r = space.resolve(s.camera);
      if ('error' in r) {
        err('SHOT_UNKNOWN_CAMERA', s.camera, `Shot at t=${s.t}: ${r.error}.`);
        baked.shots.push({ t: s.t, label: s.label, source: s.camera, shot: null });
        continue;
      }
      const pin = r.el;
      if (r.kind !== 'pin' || !/CAMERA/.test(pin.type)) {
        err('SHOT_NOT_CAMERA', s.camera, `Shot at t=${s.t} uses a ${r.kind}${r.kind === 'pin' ? ` (${pin.type})` : ''}, not a camera pin.`);
        baked.shots.push({ t: s.t, label: s.label, source: s.camera, shot: null });
        continue;
      }
      let shot: Shot;
      if (pin.follow && pin.followOffset) shot = { kind: 'follow', subject: pin.follow, offset: pin.followOffset, fov: s.fov ?? pin.fov ?? 60 };
      else {
        const t = space.composed.get(r.scopeId)!;
        const yawRad = ((pin.yaw ?? 180) * Math.PI) / 180;
        const [fx, fy] = [-Math.sin(yawRad), -Math.cos(yawRad)];
        const yaw = (Math.atan2(-(t.a * fx + t.c * fy), -(t.b * fx + t.d * fy)) * 180) / Math.PI;
        const p = r.p;
        shot = { kind: 'fixed', x: p.x, y: p.y, z: r3((pin.elevationZ ?? pin.z ?? 1.65) + t.z), yaw: r3(yaw), pitch: pin.pitch ?? -10, fov: s.fov ?? pin.fov ?? 60 };
      }
      baked.shots.push({ t: s.t, label: s.label ?? pin.label, source: `${r.scopeId}#${r.id}`, shot });
    } else if (s.type) {
      // A framed shot: the studio solves the camera every frame from the live positions it names
      if (!s.on) err('SHOT_NO_SUBJECT', `t=${s.t}`, `A ${s.type} shot needs on="<cast id or #thing>".`);
      if (s.type === 'ots' && !s.over) err('SHOT_NO_SUBJECT', `t=${s.t}`, 'An ots shot needs over="<cast id>" (whose shoulder).');
      if (s.type === 'two' && !s.with) err('SHOT_NO_SUBJECT', `t=${s.t}`, 'A two shot needs with="<cast id>".');
      const lensFov = s.lens ? (2 * Math.atan(12 / s.lens) * 180) / Math.PI : undefined;
      baked.shots.push({
        t: s.t,
        label: s.label,
        source: `framed:${s.type}:${s.on ?? ''}`,
        shot: { kind: 'framed', type: s.type, on: s.on ?? '', over: s.over, with: s.with, side: s.side, dist: s.dist, height: s.height, fov: s.fov ?? lensFov, push: s.push, orbit: s.orbit, t0: s.t },
      });
    } else if (s.rig) {
      // The rig is keyed in its own scope on this scene's clock; the studio evaluates it per frame
      baked.shots.push({ t: s.t, label: s.label ?? s.rig, source: `camera_rig:${s.rig}`, shot: { kind: 'rig', id: s.rig, aim: s.aim } });
    } else if (s.follow) {
      const view = RIG_VIEWS.find((v) => v.name.toLowerCase() === (s.view ?? 'Chase').toLowerCase());
      if (!view) err('SHOT_UNKNOWN_VIEW', s.view ?? '', `Rig view "${s.view}" is not one of ${RIG_VIEWS.map((v) => v.name).join(', ')}.`);
      const offset = viewOffset(view ?? RIG_VIEWS[4], s.distance ?? defaultDistance('person'), 1.6);
      baked.shots.push({ t: s.t, label: s.label, source: `rig:${s.follow}:${view?.name ?? '?'}`, shot: { kind: 'follow', subject: s.follow, offset, fov: s.fov ?? 60 } });
    } else err('SHOT_EMPTY', `t=${s.t}`, 'A <Shot> needs type=, camera=, rig= or follow=.');
  }
  // Each framed shot knows when its cut ends, for its push or orbit
  baked.shots.forEach((b, i) => {
    if (b.shot && b.shot.kind === 'framed') b.shot.t1 = baked.shots[i + 1]?.t ?? baked.duration;
  });
  return baked;
}

/** Position of an actor at the end of a baked scene */
export function endPose(a: BakedActor, duration: number): P3 {
  let p = a.start;
  for (const m of a.motions) if (m.t0 <= duration) p = m.pts[m.pts.length - 1];
  return p;
}
