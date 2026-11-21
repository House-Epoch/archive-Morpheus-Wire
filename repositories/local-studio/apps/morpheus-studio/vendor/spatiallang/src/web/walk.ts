import { computeMultiScopePath } from '../core/linter.js';
import { computeAntiCollisionPath } from '../core/navigation.js';
import { applyTransform, resolvePlacement } from '../core/nesting.js';
import type { Frame, ScopeNode } from '../core/schema.js';
import type { Scopes, WorldModel } from './world.js';

/** A visitor walking through a building: plan route, stair choice, and pose along the loop */

export interface WalkPoint {
  x: number;
  y: number;
  z: number;
}

export interface WalkPose extends WalkPoint {
  headingDeg: number;
  walking: boolean;
}

type Pt = [number, number];

const WALK_SPEED = 1.3;
const WALK_PAUSE = 2.5;

const isDoor = (type: string) => !/WINDOW/.test(type);

/** Point on a frame's first door, `inset` meters inside it (negative = outside) */
function doorPoint(f: Pick<Frame, 'x' | 'y' | 'w' | 'd' | 'portals'>, inset: number): Pt | null {
  const p = (f.portals || []).find((pt) => isDoor(pt.type));
  if (!p) return null;
  switch (p.edge) {
    case 'N':
      return [f.x + p.offset, f.y + inset];
    case 'S':
      return [f.x + p.offset, f.y + f.d - inset];
    case 'W':
      return [f.x + inset, f.y + p.offset];
    default:
      return [f.x + f.w - inset, f.y + p.offset];
  }
}

function routeSegments(scope: ScopeNode): Array<[Pt, Pt]> {
  return (scope.routes || []).flatMap((r) => r.points.slice(1).map((p, i) => [r.points[i], p] as [Pt, Pt]));
}

function project(p: Pt, [a, b]: [Pt, Pt]): { pt: Pt; t: number; dist: number } {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len2 = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2));
  const pt: Pt = [a[0] + dx * t, a[1] + dy * t];
  return { pt, t, dist: Math.hypot(p[0] - pt[0], p[1] - pt[1]) };
}

/** Distance from a point to the nearest hallway (Infinity when the floor has none) */
function hallwayDistance(scope: ScopeNode, p: Pt): number {
  return Math.min(Infinity, ...routeSegments(scope).map((s) => project(p, s).dist));
}

/**
 * Which way a flight climbs: from its south end up to its north end, or the reverse. It climbs
 * toward whichever end meets a hallway upstairs; a tie keeps the authored south-to-north climb.
 */
export function stairClimbsNorth(lower: ScopeNode, upper: ScopeNode, f: Frame): boolean {
  const cx = f.x + f.w / 2;
  const southEnd: Pt = [cx, f.y + f.d + 0.4];
  const northEnd: Pt = [cx, f.y - 0.4];
  const north = hallwayDistance(lower, southEnd) + hallwayDistance(upper, northEnd);
  const south = hallwayDistance(lower, northEnd) + hallwayDistance(upper, southEnd);
  return !(south < north - 0.5);
}

/** Shortest deterministic walk between two points avoiding obstacles and routing through hallways/doors */
export function hallwayPath(scope: ScopeNode, a: Pt, b: Pt): Pt[] {
  const segs = routeSegments(scope);
  if (!segs.length) return computeAntiCollisionPath(scope, a, b);

  const near = (p: Pt) => segs.map((s, i) => ({ ...project(p, s), i })).sort((x, y) => x.dist - y.dist)[0];
  const pa = near(a);
  const pb = near(b);

  // Nodes along each hallway: its ends, where other hallways meet it, and the two entry points
  const keyOf = (p: Pt) => `${p[0].toFixed(2)},${p[1].toFixed(2)}`;
  const onSeg: Array<Array<{ t: number; key: string; pt: Pt }>> = segs.map(() => []);
  const add = (i: number, pt: Pt) => onSeg[i].push({ t: project(pt, segs[i]).t, pt, key: keyOf(pt) });
  segs.forEach(([p0, p1], i) => {
    add(i, p0);
    add(i, p1);
    segs.forEach(([q0, q1], j) => {
      if (i === j) return;
      for (const q of [q0, q1]) {
        const pr = project(q, segs[i]);
        if (pr.dist < 1.5) {
          add(i, pr.pt);
          add(j, pr.pt);
        }
      }
    });
  });
  add(pa.i, pa.pt);
  add(pb.i, pb.pt);

  const pts = new Map<string, Pt>();
  const edges = new Map<string, Array<{ to: string; w: number }>>();
  const link = (u: { key: string; pt: Pt }, v: { key: string; pt: Pt }) => {
    if (u.key === v.key) return;
    const w = Math.hypot(u.pt[0] - v.pt[0], u.pt[1] - v.pt[1]);
    if (!edges.has(u.key)) edges.set(u.key, []);
    if (!edges.has(v.key)) edges.set(v.key, []);
    edges.get(u.key)!.push({ to: v.key, w });
    edges.get(v.key)!.push({ to: u.key, w });
  };
  for (const nodes of onSeg) {
    nodes.sort((x, y) => x.t - y.t).forEach((n) => pts.set(n.key, n.pt));
    nodes.slice(1).forEach((n, k) => link(nodes[k], n));
  }

  // Dijkstra over a graph of a few dozen nodes
  const from = keyOf(pa.pt);
  const to = keyOf(pb.pt);
  const dist = new Map<string, number>([[from, 0]]);
  const prev = new Map<string, string>();
  const open = new Set([from]);
  while (open.size) {
    const u = [...open].sort((x, y) => dist.get(x)! - dist.get(y)!)[0];
    open.delete(u);
    if (u === to) break;
    for (const e of edges.get(u) || []) {
      const d = dist.get(u)! + e.w;
      if (d < (dist.get(e.to) ?? Infinity)) {
        dist.set(e.to, d);
        prev.set(e.to, u);
        open.add(e.to);
      }
    }
  }
  if (!dist.has(to)) return computeAntiCollisionPath(scope, a, b);
  const chain: Pt[] = [];
  for (let k: string | undefined = to; k; k = prev.get(k)) chain.unshift(pts.get(k)!);
  const viaHalls = [a, ...chain, b];
  // Step straight across when that is shorter and no wall stands in the way
  const length = (ps: Pt[]) => ps.slice(1).reduce((acc, p, i) => acc + Math.hypot(p[0] - ps[i][0], p[1] - ps[i][1]), 0);
  return !crossesWall(scope, a, b) && length([a, b]) <= length(viaHalls) ? [a, b] : viaHalls;
}

/** Does the straight line a-b pass through a walled room it doesn't start or end in? */
function crossesWall(scope: ScopeNode, a: Pt, b: Pt): boolean {
  const inside = (p: Pt, f: Frame) => p[0] > f.x && p[0] < f.x + f.w && p[1] > f.y && p[1] < f.y + f.d;
  const steps = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 0.25);
  return (scope.frames || []).some((f) => {
    if (f.stroke === 'none' || f.enclosure === 'outdoor_deck' || f.isVerticalConnector || f.isLanding) return false;
    if (inside(a, f) || inside(b, f)) return false;
    for (let i = 1; i < steps; i++) {
      const k = i / steps;
      if (inside([a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k], f)) return true;
    }
    return false;
  });
}

/**
 * A visitor's walk through the first multi-storey building in view: in through its front door,
 * along each floor's hallways, up every flight the engine's route takes, and into the first room
 * on the top floor. Points are in active-scope meters with z as floor height.
 */
export function planWalk(scopes: Scopes, model: WorldModel): WalkPoint[] | null {
  const entry = (id: string) => model.composed.find((c) => c.scope.id === id);
  const floorsOf = (id: string) =>
    Object.values(scopes)
      .filter((s) => s.tag === 'Floor' && resolvePlacement(scopes, s.id)?.parentId === id && entry(s.id))
      .sort((a, b) => entry(a.id)!.transform.z - entry(b.id)!.transform.z);

  const building = model.composed.find((c) => floorsOf(c.scope.id).length >= 2);
  if (!building) return null;
  const floors = floorsOf(building.scope.id);
  const ground = floors.find((f) => Math.abs(entry(f.id)!.transform.z - building.transform.z) < 0.5) ?? floors[0];
  const top = floors[floors.length - 1];
  if (ground.id === top.id) return null;

  // Front door: the building's slot door in its parent, else the middle of its south side
  const B = building.scope;
  const placement = resolvePlacement(scopes, B.id);
  const slot = placement?.slotId ? scopes[placement.parentId]?.frames.find((f) => f.id === placement.slotId) : undefined;
  const asBuilding = slot && { ...slot, x: 0, y: 0, w: B.w, d: B.d };
  const inside: Pt = (asBuilding && doorPoint(asBuilding, 1)) || [B.w / 2, B.d - 1];
  const outside: Pt = (asBuilding && doorPoint(asBuilding, -8)) || [B.w / 2, B.d + 8];

  const goal =
    top.frames.find((f) => f.childScope && !f.isVerticalConnector && doorPoint(f, 1)) ??
    top.frames.find((f) => !f.isVerticalConnector && !f.isLanding);
  if (!goal) return null;

  // The engine decides which floors and flights connect; the hallways decide the walking line
  const route = computeMultiScopePath(scopes, ground.id, inside, `${top.id}#${goal.id}`);
  if (!route.reachable || !route.segments.length) return null;

  const toActive = (scopeId: string, [x, y]: Pt, lift = 0): WalkPoint => {
    const t = entry(scopeId)!.transform;
    const [ax, ay] = applyTransform(t, x, y);
    return { x: ax, y: ay, z: t.z + lift };
  };

  const pts: WalkPoint[] = [toActive(B.id, outside)];
  let here: Pt = inside;
  route.segments.forEach((seg, i) => {
    const sc = scopes[seg.scopeId];
    if (!sc || !entry(sc.id)) return;
    const nextId = route.segments[i + 1]?.scopeId;
    const upper = nextId ? scopes[nextId] : undefined;
    const stair = upper && sc.frames.find((f) => f.isVerticalConnector && !f.isLanding && f.childScope === upper.id);
    if (stair && upper) {
      const north = stairClimbsNorth(sc, upper, stair);
      const cx = stair.x + stair.w / 2;
      const bottom: Pt = [cx, north ? stair.y + stair.d + 0.4 : stair.y - 0.4];
      const topEnd: Pt = [cx, north ? stair.y - 0.4 : stair.y + stair.d + 0.4];
      hallwayPath(sc, here, bottom).forEach((p) => pts.push(toActive(sc.id, p)));
      // The climb ends at the next floor's height, still in this floor's plan coordinates
      pts.push(toActive(sc.id, topEnd, entry(upper.id)!.transform.z - entry(sc.id)!.transform.z));
      here = topEnd;
    } else {
      const outsideDoor = doorPoint(goal, -1.2) ?? [goal.x + goal.w / 2, goal.y + goal.d / 2];
      hallwayPath(sc, here, outsideDoor).forEach((p) => pts.push(toActive(sc.id, p)));
      const inDoor = doorPoint(goal, 1.5);
      if (inDoor) pts.push(toActive(sc.id, inDoor));
      pts.push(toActive(sc.id, [goal.x + goal.w / 2, goal.y + goal.d / 2]));
    }
  });
  return pts.filter((p, i) => i === 0 || Math.hypot(p.x - pts[i - 1].x, p.y - pts[i - 1].y, p.z - pts[i - 1].z) > 0.05);
}

/** Where the walker is `t` seconds into its looping walk (pausing briefly at each end) */
export function walkPoseAt(path: WalkPoint[], t: number): WalkPose {
  const legs = path.slice(1).map((p, i) => Math.hypot(p.x - path[i].x, p.y - path[i].y, p.z - path[i].z));
  const total = legs.reduce((a, b) => a + b, 0);
  const cycle = total / WALK_SPEED + WALK_PAUSE * 2;
  const tt = (((t % cycle) + cycle) % cycle) - WALK_PAUSE;
  if (tt < 0) return { ...path[0], headingDeg: headingOf(path[0], path[1]), walking: false };
  let dist = tt * WALK_SPEED;
  for (let i = 0; i < legs.length; i++) {
    if (dist <= legs[i]) {
      const a = path[i];
      const b = path[i + 1];
      const k = legs[i] ? dist / legs[i] : 0;
      return { x: a.x + (b.x - a.x) * k, y: a.y + (b.y - a.y) * k, z: a.z + (b.z - a.z) * k, headingDeg: headingOf(a, b), walking: true };
    }
    dist -= legs[i];
  }
  const end = path[path.length - 1];
  return { ...end, headingDeg: headingOf(path[path.length - 2], end), walking: false };
}

function headingOf(a: WalkPoint, b: WalkPoint): number {
  return (Math.atan2(b.x - a.x, b.y - a.y) * 180) / Math.PI;
}
