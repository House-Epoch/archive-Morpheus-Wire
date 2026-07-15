/**
 * Shared spatial index over collision proxies (Gate E / MCG-SPATIAL-INDEX).
 * Uniform grid broadphase used by vis/clr to avoid O(n) full scans on large scenes.
 */

import { primitiveBounds, isOpaqueOccluder } from './queries.mjs';

export const DEFAULT_CELL_SIZE_M = 8;

/**
 * Build an AABB occupancy index from Scene IR primitives.
 */
export function buildSpatialIndex(primitives = [], options = {}) {
  const cellSize = options.cellSizeM ?? DEFAULT_CELL_SIZE_M;
  /** @type {Map<string, number[]>} cell key → primitive indices */
  const cells = new Map();
  const entries = [];

  for (let i = 0; i < primitives.length; i += 1) {
    const p = primitives[i];
    const bounds = primitiveBounds(p);
    const opaque = isOpaqueOccluder(bounds);
    entries.push({ index: i, primitive: p, bounds, opaque });
    // Default: index opaque occluders only (vis/clr candidates).
    if (options.opaqueOnly !== false && !opaque) continue;

    const minCx = Math.floor(bounds.min[0] / cellSize);
    const maxCx = Math.floor(bounds.max[0] / cellSize);
    const minCz = Math.floor(bounds.min[2] / cellSize);
    const maxCz = Math.floor(bounds.max[2] / cellSize);
    for (let cz = minCz; cz <= maxCz; cz += 1) {
      for (let cx = minCx; cx <= maxCx; cx += 1) {
        const key = cx + ',' + cz;
        if (!cells.has(key)) cells.set(key, []);
        cells.get(key).push(i);
      }
    }
  }

  return {
    format: 'spatiallang-spatial-index',
    formatVersion: '0.1.1',
    cellSizeM: cellSize,
    primitiveCount: primitives.length,
    indexedCount: entries.filter((e) => e.opaque || options.opaqueOnly === false).length,
    cellCount: cells.size,
    cells,
    entries,
  };
}

/**
 * Collect candidate primitive indices that may intersect a world-space AABB.
 */
export function queryAabbCandidates(index, min, max) {
  if (!index?.cells) return [];
  const cellSize = index.cellSizeM;
  const minCx = Math.floor(min[0] / cellSize);
  const maxCx = Math.floor(max[0] / cellSize);
  const minCz = Math.floor(min[2] / cellSize);
  const maxCz = Math.floor(max[2] / cellSize);
  const seen = new Set();
  const out = [];
  for (let cz = minCz; cz <= maxCz; cz += 1) {
    for (let cx = minCx; cx <= maxCx; cx += 1) {
      const list = index.cells.get(cx + ',' + cz);
      if (!list) continue;
      for (const i of list) {
        if (seen.has(i)) continue;
        seen.add(i);
        out.push(i);
      }
    }
  }
  return out;
}

/**
 * Candidates along a segment (expanded by padding) for ray/corridor tests.
 */
export function querySegmentCandidates(index, ax, ay, az, bx, by, bz, pad = 0.5) {
  const min = [
    Math.min(ax, bx) - pad,
    Math.min(ay, by) - pad,
    Math.min(az, bz) - pad,
  ];
  const max = [
    Math.max(ax, bx) + pad,
    Math.max(ay, by) + pad,
    Math.max(az, bz) + pad,
  ];
  return queryAabbCandidates(index, min, max);
}

/**
 * Resolve candidate indices to primitives (opaque only by default).
 */
export function candidatePrimitives(index, indices, { opaqueOnly = true } = {}) {
  const out = [];
  for (const i of indices) {
    const e = index.entries[i];
    if (!e) continue;
    if (opaqueOnly && !e.opaque) continue;
    out.push(e.primitive);
  }
  return out;
}
