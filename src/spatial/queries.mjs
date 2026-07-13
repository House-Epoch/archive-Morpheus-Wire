/**
 * Spatial truth for dist / vis / clr (ND-009).
 * Results are computed from compiled occupancy proxies — never from model output.
 * Optional shared spatial index (MCG-SPATIAL-INDEX) narrows occluder candidates.
 */

import {
  buildSpatialIndex,
  candidatePrimitives,
  querySegmentCandidates,
} from './index.mjs';

export const FACE_HEIGHT_M = 1.55;
export const ACTOR_RADIUS_M = 0.35;
export const CLR_HALF_WIDTH_M = ACTOR_RADIUS_M; // corridor half-width = actor radius

export { buildSpatialIndex, querySegmentCandidates, candidatePrimitives };

/**
 * Axis-aligned bounds in world space from a primitive (center + size/radius).
 */
export function primitiveBounds(primitive) {
  const cx = primitive.position[0];
  const cy = primitive.position[1];
  const cz = primitive.position[2];
  let hx;
  let hy;
  let hz;
  if (primitive.shape === 'sphere') {
    const r = primitive.radius ?? 0.5;
    hx = hy = hz = r;
  } else if (primitive.shape === 'cylinder' || primitive.shape === 'cone') {
    const r = primitive.radius ?? 0.5;
    const h = primitive.height ?? 1;
    hx = hz = r;
    hy = h / 2;
  } else {
    // box (and default): size is full extents
    const sx = primitive.size?.[0] ?? 1;
    const sy = primitive.size?.[1] ?? 1;
    const sz = primitive.size?.[2] ?? 1;
    hx = sx / 2;
    hy = sy / 2;
    hz = sz / 2;
  }
  return {
    id: primitive.entityId ?? primitive.id,
    min: [cx - hx, cy - hy, cz - hz],
    max: [cx + hx, cy + hy, cz + hz],
    opacity: primitive.opacity ?? 1,
    wireframe: Boolean(primitive.wireframe),
  };
}

/** Opaque occupancy: non-wireframe and opacity ≥ 0.99 (ND-009). */
export function isOpaqueOccluder(bounds) {
  if (!bounds) return false;
  if (bounds.wireframe) return false;
  return (bounds.opacity ?? 1) >= 0.99;
}

export function dist(leftPos, rightPos) {
  return Math.hypot(leftPos[0] - rightPos[0], leftPos[1] - rightPos[1], leftPos[2] - rightPos[2]);
}

/**
 * Segment vs AABB intersection (slab method).
 * Returns entry distance t in [0,1] or null.
 */
export function segmentHitsAabb(ax, ay, az, bx, by, bz, min, max) {
  const dx = bx - ax;
  const dy = by - ay;
  const dz = bz - az;
  let t0 = 0;
  let t1 = 1;

  const slabs = [
    [ax, dx, min[0], max[0]],
    [ay, dy, min[1], max[1]],
    [az, dz, min[2], max[2]],
  ];

  for (const [o, d, lo, hi] of slabs) {
    if (Math.abs(d) < 1e-12) {
      if (o < lo || o > hi) return null;
      continue;
    }
    let inv = 1 / d;
    let ta = (lo - o) * inv;
    let tb = (hi - o) * inv;
    if (ta > tb) {
      const tmp = ta;
      ta = tb;
      tb = tmp;
    }
    t0 = Math.max(t0, ta);
    t1 = Math.min(t1, tb);
    if (t0 > t1) return null;
  }
  return t0;
}

/**
 * Line-of-sight at face height. Endpoints (left/right entity ids) never occlude themselves.
 */
export function queryVis(left, right, primitives, options = {}) {
  const faceY = options.faceHeight ?? FACE_HEIGHT_M;
  const a = [left.position[0], faceY, left.position[2]];
  const b = [right.position[0], faceY, right.position[2]];
  const exclude = new Set([left.id, right.id]);

  let bestT = Infinity;
  let blocker = null;

  const index = options.spatialIndex ?? null;
  const candidates = index
    ? candidatePrimitives(index, querySegmentCandidates(index, a[0], a[1], a[2], b[0], b[1], b[2], 1))
    : primitives;

  for (const primitive of candidates) {
    const eid = primitive.entityId ?? primitive.id;
    if (exclude.has(eid)) continue;
    const bounds = primitiveBounds(primitive);
    if (!isOpaqueOccluder(bounds)) continue;
    const t = segmentHitsAabb(a[0], a[1], a[2], b[0], b[1], b[2], bounds.min, bounds.max);
    if (t == null) continue;
    // Ignore grazing endpoint-only hits outside the open segment
    if (t <= 1e-6 || t >= 1 - 1e-6) continue;
    if (t < bestT) {
      bestT = t;
      blocker = eid;
    }
  }

  if (blocker) {
    return { visible: false, blocker, faceHeightM: faceY };
  }
  return { visible: true, blocker: null, faceHeightM: faceY };
}

/**
 * Straight corridor clearance between anchors at ground (y of each anchor, typically 0-centered).
 * Uses a multi-sample capsule of half-width CLR_HALF_WIDTH_M.
 */
export function queryClr(left, right, primitives, options = {}) {
  const halfW = options.halfWidth ?? CLR_HALF_WIDTH_M;
  const a = [left.position[0], left.position[1], left.position[2]];
  const b = [right.position[0], right.position[1], right.position[2]];
  const meters = dist(a, b);
  const exclude = new Set([left.id, right.id]);

  const dx = b[0] - a[0];
  const dz = b[2] - a[2];
  const len = Math.hypot(dx, dz) || 1;
  // Perpendicular in XZ
  const px = (-dz / len) * halfW;
  const pz = (dx / len) * halfW;

  // Sample three parallel segments: center and ± half-width offsets
  const samples = [
    [a[0], a[1], a[2], b[0], b[1], b[2]],
    [a[0] + px, a[1], a[2] + pz, b[0] + px, b[1], b[2] + pz],
    [a[0] - px, a[1], a[2] - pz, b[0] - px, b[1], b[2] - pz],
  ];

  let bestT = Infinity;
  let blocker = null;

  const index = options.spatialIndex ?? null;
  const candidates = index
    ? candidatePrimitives(
        index,
        querySegmentCandidates(index, a[0], a[1], a[2], b[0], b[1], b[2], halfW + 1),
      )
    : primitives;

  for (const primitive of candidates) {
    const eid = primitive.entityId ?? primitive.id;
    if (exclude.has(eid)) continue;
    const bounds = primitiveBounds(primitive);
    if (!isOpaqueOccluder(bounds)) continue;
    for (const [ax, ay, az, bx, by, bz] of samples) {
      const t = segmentHitsAabb(ax, ay, az, bx, by, bz, bounds.min, bounds.max);
      if (t == null) continue;
      if (t <= 1e-6 || t >= 1 - 1e-6) continue;
      if (t < bestT) {
        bestT = t;
        blocker = eid;
      }
    }
  }

  if (blocker) {
    return { clear: false, blocker, meters, halfWidthM: halfW };
  }
  return { clear: true, blocker: null, meters, halfWidthM: halfW };
}

export function queryDist(left, right) {
  const meters = dist(left.position, right.position);
  return { meters };
}

export function runSpatialQuery(kind, left, right, primitives, options = {}) {
  if (kind === 'dist') return queryDist(left, right);
  if (kind === 'vis') return queryVis(left, right, primitives, options);
  if (kind === 'clr') return queryClr(left, right, primitives, options);
  throw new Error('Unknown spatial query ' + kind);
}
