import { STICKER_REGISTRY } from './registry.js';
import { getStickerDimensions, getStickerPlanFootprint, type Frame, type Portal, type ScopeNode, type Sticker } from './schema.js';

export type Pt = [number, number];

export interface ObstacleBox {
  id: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  h: number;
  type: string;
  facing?: string;
  isSeating: boolean;
  isBed: boolean;
  isLeanable: boolean;
}

export interface WallSegment {
  frameId: string;
  edge: 'N' | 'S' | 'W' | 'E';
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export function isSeatingProp(sticker: Sticker): boolean {
  if (
    sticker.type.startsWith('FURN_CHAIR') ||
    sticker.type.startsWith('FURN_SOFA') ||
    sticker.type.startsWith('FURN_BENCH') ||
    sticker.type.startsWith('FURN_STOOL')
  ) {
    return true;
  }
  const def = STICKER_REGISTRY[sticker.type];
  if (def?.sockets?.some((sk: any) => sk.name && sk.name.startsWith('seat'))) return true;
  return false;
}

export function isBedProp(sticker: Sticker): boolean {
  if (sticker.type.startsWith('FURN_BED')) return true;
  const def = STICKER_REGISTRY[sticker.type];
  if (def?.sockets?.some((sk: any) => sk.name && (sk.name.startsWith('bed') || sk.name.startsWith('mattress')))) {
    return true;
  }
  return false;
}

export function isLeanableProp(sticker: Sticker): boolean {
  if (
    sticker.type.includes('COUNTER') ||
    sticker.type.includes('BAR') ||
    sticker.type.includes('RAILING') ||
    sticker.type === 'FURN_RECEPTION_DESK'
  ) {
    return true;
  }
  return false;
}

export function isSolidObstacle(sticker: Sticker): boolean {
  const { h } = getStickerDimensions(sticker);
  if (h < 0.25 || sticker.type.includes('RUG') || sticker.type.includes('DECAL')) return false;
  return true;
}

export function getScopeObstacles(scope: ScopeNode): ObstacleBox[] {
  const obstacles: ObstacleBox[] = [];
  for (const s of scope.stickers || []) {
    if (!isSolidObstacle(s)) continue;
    const { w, d, h } = getStickerPlanFootprint(s);
    obstacles.push({
      id: s.id,
      x1: +(s.x - w / 2).toFixed(3),
      y1: +(s.y - d / 2).toFixed(3),
      x2: +(s.x + w / 2).toFixed(3),
      y2: +(s.y + d / 2).toFixed(3),
      h,
      type: s.type,
      facing: s.facing,
      isSeating: isSeatingProp(s),
      isBed: isBedProp(s),
      isLeanable: isLeanableProp(s),
    });
  }
  return obstacles;
}

export function pointInBox(px: number, py: number, box: ObstacleBox, pad = 0): boolean {
  return px >= box.x1 - pad && px <= box.x2 + pad && py >= box.y1 - pad && py <= box.y2 + pad;
}

export function segmentsIntersect(
  ax: number,
  ay: number,
  bx: number,
  by: number,
  cx: number,
  cy: number,
  dx: number,
  dy: number
): boolean {
  const ccw = (p1x: number, p1y: number, p2x: number, p2y: number, p3x: number, p3y: number) =>
    (p3y - p1y) * (p2x - p1x) > (p2y - p1y) * (p3x - p1x);
  return (
    ccw(ax, ay, cx, cy, dx, dy) !== ccw(bx, by, cx, cy, dx, dy) &&
    ccw(ax, ay, bx, by, cx, cy) !== ccw(ax, ay, bx, by, dx, dy)
  );
}

export function distToSegment(px: number, py: number, x1: number, y1: number, x2: number, y2: number): number {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len2 = dx * dx + dy * dy || 1;
  const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / len2));
  return Math.hypot(px - (x1 + dx * t), py - (y1 + dy * t));
}

export function segmentIntersectsBox(ax: number, ay: number, bx: number, by: number, box: ObstacleBox, pad = 0): boolean {
  const x1 = box.x1 - pad;
  const y1 = box.y1 - pad;
  const x2 = box.x2 + pad;
  const y2 = box.y2 + pad;
  if ((ax >= x1 && ax <= x2 && ay >= y1 && ay <= y2) || (bx >= x1 && bx <= x2 && by >= y1 && by <= y2)) {
    return true;
  }
  return (
    segmentsIntersect(ax, ay, bx, by, x1, y1, x2, y1) ||
    segmentsIntersect(ax, ay, bx, by, x2, y1, x2, y2) ||
    segmentsIntersect(ax, ay, bx, by, x2, y2, x1, y2) ||
    segmentsIntersect(ax, ay, bx, by, x1, y2, x1, y1)
  );
}

/** Extract solid barrier wall segments for all interior room frames */
export function getScopeWallSegments(scope: ScopeNode): WallSegment[] {
  const walls: WallSegment[] = [];
  // Find outermost shell frame (if any) so we treat inner frames as solid room barriers
  const maxArea = Math.max(...(scope.frames || []).map((f) => f.w * f.d), 0);

  for (const f of scope.frames || []) {
    if (f.stroke === 'none' || f.enclosure === 'outdoor_deck' || f.isVerticalConnector || f.isLanding) continue;
    // Don't treat building perimeter shell as internal wall dividing rooms
    if (f.w * f.d >= maxArea * 0.95 && f.id.includes('shell')) continue;

    (['N', 'S', 'W', 'E'] as const).forEach((edge) => {
      const doors = (f.portals || [])
        .filter((p) => p.edge === edge && !/WINDOW/.test(p.type || ''))
        .map((p) => {
          const w = p.width ?? 1.2;
          return {
            start: Math.max(0, p.offset - w / 2),
            end: Math.min(edge === 'N' || edge === 'S' ? f.w : f.d, p.offset + w / 2),
          };
        })
        .sort((a, b) => a.start - b.start);

      const totalLen = edge === 'N' || edge === 'S' ? f.w : f.d;
      const solidIntervals: Array<{ start: number; end: number }> = [];
      let cursor = 0;
      for (const d of doors) {
        if (d.start > cursor + 0.05) solidIntervals.push({ start: cursor, end: d.start });
        cursor = Math.max(cursor, d.end);
      }
      if (cursor < totalLen - 0.05) solidIntervals.push({ start: cursor, end: totalLen });

      for (const inv of solidIntervals) {
        if (edge === 'N') walls.push({ frameId: f.id, edge, x1: +(f.x + inv.start).toFixed(2), y1: f.y, x2: +(f.x + inv.end).toFixed(2), y2: f.y });
        else if (edge === 'S') walls.push({ frameId: f.id, edge, x1: +(f.x + inv.start).toFixed(2), y1: f.y + f.d, x2: +(f.x + inv.end).toFixed(2), y2: f.y + f.d });
        else if (edge === 'W') walls.push({ frameId: f.id, edge, x1: f.x, y1: +(f.y + inv.start).toFixed(2), x2: f.x, y2: +(f.y + inv.end).toFixed(2) });
        else walls.push({ frameId: f.id, edge, x1: f.x + f.w, y1: +(f.y + inv.start).toFixed(2), x2: f.x + f.w, y2: +(f.y + inv.end).toFixed(2) });
      }
    });
  }
  return walls;
}

export function segmentHitsWall(ax: number, ay: number, bx: number, by: number, walls: WallSegment[]): WallSegment | null {
  for (const w of walls) {
    if (segmentsIntersect(ax, ay, bx, by, w.x1, w.y1, w.x2, w.y2)) return w;
  }
  return null;
}

/** If a point falls inside an obstacle box, push it outside to the nearest safe clearance boundary */
export function clampOutsideObstacles(pt: Pt, obstacles: ObstacleBox[], pad = 0.45): Pt {
  let [cx, cy] = pt;
  for (const obs of obstacles) {
    const x1 = obs.x1 - 0.02;
    const y1 = obs.y1 - 0.02;
    const x2 = obs.x2 + 0.02;
    const y2 = obs.y2 + 0.02;
    if (cx >= x1 && cx <= x2 && cy >= y1 && cy <= y2) {
      const dLeft = Math.abs(cx - (obs.x1 - pad));
      const dRight = Math.abs(obs.x2 + pad - cx);
      const dTop = Math.abs(cy - (obs.y1 - pad));
      const dBottom = Math.abs(obs.y2 + pad - cy);
      const minD = Math.min(dLeft, dRight, dTop, dBottom);
      if (minD === dLeft) cx = +(obs.x1 - pad).toFixed(2);
      else if (minD === dRight) cx = +(obs.x2 + pad).toFixed(2);
      else if (minD === dTop) cy = +(obs.y1 - pad).toFixed(2);
      else cy = +(obs.y2 + pad).toFixed(2);
    }
  }
  return [cx, cy];
}

/** Get a valid interaction approach point outside a solid prop facing it */
export function getInteractionApproachPoint(s: Sticker, pad = 0.5): { pt: Pt; headingDeg: number } {
  const { w, d } = getStickerDimensions(s);
  const facing = s.facing || 'S';
  let [px, py] = [s.x, s.y];
  let heading = 0;
  if (facing === 'N') {
    py = s.y - (d / 2 + pad);
    heading = 180;
  } else if (facing === 'S') {
    py = s.y + (d / 2 + pad);
    heading = 0;
  } else if (facing === 'W') {
    px = s.x - (w / 2 + pad);
    heading = 90;
  } else {
    px = s.x + (w / 2 + pad);
    heading = -90;
  }
  return { pt: [+px.toFixed(2), +py.toFixed(2)], headingDeg: heading };
}

/** Check whether a straight segment has clear line-of-sight avoiding obstacles & walls */
export function isLineOfSightClear(
  scope: ScopeNode,
  a: Pt,
  b: Pt,
  obstacles: ObstacleBox[],
  walls: WallSegment[],
  exemptIds: Set<string> = new Set(),
  pad = 0.35
): boolean {
  if (segmentHitsWall(a[0], a[1], b[0], b[1], walls)) return false;
  for (const obs of obstacles) {
    if (exemptIds.has(obs.id)) continue;
    if (segmentIntersectsBox(a[0], a[1], b[0], b[1], obs, pad)) return false;
  }
  return true;
}

/** Get doorway entry and threshold points for a portal on a frame */
export function portalWaypoints(f: Frame, p: Portal): [Pt, Pt, Pt] {
  const inset = 0.5;
  const off = p.offset;
  let cx = f.x, cy = f.y;
  if (p.edge === 'N') { cx += off; cy = f.y; return [[cx, cy + inset], [cx, cy], [cx, cy - inset]]; }
  if (p.edge === 'S') { cx += off; cy = f.y + f.d; return [[cx, cy - inset], [cx, cy], [cx, cy + inset]]; }
  if (p.edge === 'W') { cx = f.x; cy += off; return [[cx + inset, cy], [cx, cy], [cx - inset, cy]]; }
  cx = f.x + f.w; cy += off; return [[cx - inset, cy], [cx, cy], [cx + inset, cy]];
}

/**
 * Deterministic Drone Anti-Collision Pathfinding & Lookahead Navigation.
 * Proactively senses collisions before impact, constructs an analytical tangent & doorway transit graph,
 * and dynamically migrates paths around walls, doorways, and solid furniture with zero clipping.
 */
export function computeAntiCollisionPath(
  scope: ScopeNode,
  start: Pt,
  target: Pt,
  options: {
    actorRadius?: number;
    exemptIds?: Set<string>;
  } = {}
): Pt[] {
  const pad = options.actorRadius ?? 0.35;
  const walls = getScopeWallSegments(scope);
  const obstacles = getScopeObstacles(scope);

  // Exempt obstacles that start/target are docked with or sitting on
  const exemptIds = new Set<string>(options.exemptIds);
  for (const obs of obstacles) {
    if (pointInBox(start[0], start[1], obs, 0.05) && (obs.isSeating || obs.isBed)) {
      exemptIds.add(obs.id);
    }
    if (pointInBox(target[0], target[1], obs, 0.05) && (obs.isSeating || obs.isBed)) {
      exemptIds.add(obs.id);
    }
  }

  // 1. Target Safe Standoff: clamp target if placed on/inside walls or solid props
  let safeTarget: Pt = [...target];
  for (const w of walls) {
    if (distToSegment(safeTarget[0], safeTarget[1], w.x1, w.y1, w.x2, w.y2) < 0.35) {
      if (w.edge === 'E') safeTarget[0] += 0.5;
      else if (w.edge === 'W') safeTarget[0] -= 0.5;
      else if (w.edge === 'S') safeTarget[1] += 0.5;
      else safeTarget[1] -= 0.5;
    }
  }
  for (const obs of obstacles) {
    if (!exemptIds.has(obs.id) && pointInBox(safeTarget[0], safeTarget[1], obs, 0.02)) {
      safeTarget = clampOutsideObstacles(safeTarget, [obs], pad + 0.1);
      break;
    }
  }

  // 2. Direct line-of-sight lookahead check
  if (isLineOfSightClear(scope, start, safeTarget, obstacles, walls, exemptIds, pad)) {
    return [start, safeTarget];
  }

  // 3. Drone Path Migration Graph: corners, doorways, obstacles, and routes
  const rawPoints: Pt[] = [start, safeTarget];

  // Room frame corners (offset with safety margin)
  for (const f of scope.frames || []) {
    const fPad = 0.45;
    rawPoints.push([f.x - fPad, f.y - fPad]);
    rawPoints.push([f.x + f.w + fPad, f.y - fPad]);
    rawPoints.push([f.x + f.w + fPad, f.y + f.d + fPad]);
    rawPoints.push([f.x - fPad, f.y + f.d + fPad]);
  }

  // Doorway transit waypoints (approach, threshold, exit)
  for (const f of scope.frames || []) {
    for (const p of f.portals || []) {
      if (/WINDOW/.test(p.type || '')) continue;
      const [w1, w2, w3] = portalWaypoints(f, p);
      rawPoints.push([+w1[0].toFixed(2), +w1[1].toFixed(2)]);
      rawPoints.push([+w2[0].toFixed(2), +w2[1].toFixed(2)]);
      rawPoints.push([+w3[0].toFixed(2), +w3[1].toFixed(2)]);
    }
  }

  // Obstacle corners
  const cornerPad = pad + 0.08;
  for (const obs of obstacles) {
    const corners: Pt[] = [
      [obs.x1 - cornerPad, obs.y1 - cornerPad],
      [obs.x2 + cornerPad, obs.y1 - cornerPad],
      [obs.x2 + cornerPad, obs.y2 + cornerPad],
      [obs.x1 - cornerPad, obs.y2 + cornerPad],
    ];
    for (const [cx, cy] of corners) {
      if (cx <= 0.2 || cx >= scope.w - 0.2 || cy <= 0.2 || cy >= scope.d - 0.2) continue;
      const insideOther = obstacles.some((o) => o.id !== obs.id && pointInBox(cx, cy, o, pad * 0.8));
      if (!insideOther) rawPoints.push([+cx.toFixed(2), +cy.toFixed(2)]);
    }
  }

  // Authored routes (if any)
  for (const r of scope.routes || []) {
    for (const pt of r.points) rawPoints.push([+pt[0].toFixed(2), +pt[1].toFixed(2)]);
  }

  // Deduplicate points inside scope
  const keyOf = (p: Pt) => `${p[0].toFixed(2)},${p[1].toFixed(2)}`;
  const ptsMap = new Map<string, Pt>();
  for (const p of rawPoints) {
    if (p[0] >= 0.2 && p[0] <= scope.w - 0.2 && p[1] >= 0.2 && p[1] <= scope.d - 0.2) {
      ptsMap.set(keyOf(p), p);
    }
  }
  const nodes = Array.from(ptsMap.values());

  // 4. Build visibility graph edges
  const edges = new Map<string, Array<{ to: string; w: number }>>();
  const link = (u: Pt, v: Pt) => {
    const ku = keyOf(u);
    const kv = keyOf(v);
    if (ku === kv) return;
    const w = Math.hypot(u[0] - v[0], u[1] - v[1]);
    if (!edges.has(ku)) edges.set(ku, []);
    if (!edges.has(kv)) edges.set(kv, []);
    edges.get(ku)!.push({ to: kv, w });
    edges.get(kv)!.push({ to: ku, w });
  };

  for (let i = 0; i < nodes.length; i++) {
    for (let j = i + 1; j < nodes.length; j++) {
      const u = nodes[i];
      const v = nodes[j];
      const d = Math.hypot(u[0] - v[0], u[1] - v[1]);
      if (d > 22) continue;
      if (isLineOfSightClear(scope, u, v, obstacles, walls, exemptIds, pad)) {
        link(u, v);
      }
    }
  }

  // 5. Dijkstra from start to safeTarget
  const fromKey = keyOf(start);
  const toKey = keyOf(safeTarget);
  const dist = new Map<string, number>([[fromKey, 0]]);
  const prev = new Map<string, string>();
  const open = new Set([fromKey]);

  while (open.size) {
    let uKey: string | null = null;
    let uDist = Infinity;
    for (const k of open) {
      const d = dist.get(k) ?? Infinity;
      if (d < uDist) {
        uDist = d;
        uKey = k;
      }
    }
    if (!uKey) break;
    open.delete(uKey);
    if (uKey === toKey) break;

    for (const e of edges.get(uKey) || []) {
      const alt = uDist + e.w;
      if (alt < (dist.get(e.to) ?? Infinity)) {
        dist.set(e.to, alt);
        prev.set(e.to, uKey);
        open.add(e.to);
      }
    }
  }

  if (!dist.has(toKey)) {
    // If target is completely wall-blocked without reachable doors, halt at safe standoff distance
    return [start];
  }

  // Reconstruct path
  const rawPath: Pt[] = [];
  for (let curr: string | undefined = toKey; curr; curr = prev.get(curr)) {
    rawPath.unshift(ptsMap.get(curr)!);
  }

  // 6. Greedy string-pulling (shortcut any clear intermediate legs)
  if (rawPath.length <= 2) return rawPath;
  const smoothed: Pt[] = [rawPath[0]];
  let currIdx = 0;
  while (currIdx < rawPath.length - 1) {
    let furthest = currIdx + 1;
    for (let next = rawPath.length - 1; next > currIdx + 1; next--) {
      if (isLineOfSightClear(scope, rawPath[currIdx], rawPath[next], obstacles, walls, exemptIds, pad)) {
        furthest = next;
        break;
      }
    }
    smoothed.push(rawPath[furthest]);
    currIdx = furthest;
  }

  return smoothed;
}
