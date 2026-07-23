/**
 * SpatialLang v3.8 deterministic interiors.
 *
 * The solver deliberately works in integer room-local cells. World-space
 * coordinates are emitted only after a plan has passed overlap and clearance
 * validation, keeping the 0.25 m contract independent of platform floats.
 */

import { deriveSeed } from './prng.mjs';

export const INTERIOR_GRID_STEP_M = 0.25;
export const INTERIOR_SOLVER_ID = 'spatiallang.interior.anchor-first.0.3.0';
// Presentation-scale architectural defaults. The former 4.5 m envelope was
// technically habitable, but dense autofill made most rooms read as miniature
// sets. Five-meter rooms preserve ordinary furniture dimensions while adding
// circulation and negative space. Storey height remains the locked v3.8 3 m.
export const INTERIOR_STOREY_HEIGHT_M = 3;
export const INTERIOR_ROOM_ENVELOPE_M = 5;
export const INTERIOR_WALL_THICKNESS_M = 0.15;
export const INTERIOR_CLEAR_HEIGHT_M = 2.8;
export const INTERIOR_FLOOR_SLAB_THICKNESS_M = 0.12;
export const KITCHEN_WORK_TRIANGLE_BAND_M = Object.freeze({
  leg: Object.freeze([1, 4]),
  total: Object.freeze([4, 9]),
});

const WALL_MARGIN_M = 0.2;
const ENTRY_CLEARANCE_DEPTH_CELLS = 4;
const ENTRY_CLEARANCE_WIDTH_CELLS = 5;
const CARDINAL_ROTATIONS = Object.freeze([0, 90, 180, 270]);

const ROOM_RECIPES = Object.freeze({
  kit: Object.freeze([
    Object.freeze({
      child: 'cn1',
      code: 'cn',
      size: [1.8, 0.95, 0.7],
      anchor: true,
      mount: 'wall',
      wallAffinity: 8,
      cornerAffinity: 2,
      doorDistanceWeight: 1,
      frontClearanceM: 0.75,
    }),
    Object.freeze({
      child: 'ks1',
      code: 'ks',
      size: [1.2, 0.9, 0.65],
      mount: 'wall',
      relativeTo: 'cn1',
      idealDistanceM: 2,
      wallAffinity: 8,
      cornerAffinity: 1,
      doorDistanceWeight: 1,
      frontClearanceM: 0.6,
    }),
    Object.freeze({
      child: 'sv1',
      code: 'sv',
      size: [0.8, 0.95, 0.7],
      mount: 'wall',
      relativeTo: 'ks1',
      idealDistanceM: 1.75,
      wallAffinity: 8,
      cornerAffinity: 1,
      doorDistanceWeight: 1,
      frontClearanceM: 0.75,
    }),
    Object.freeze({
      child: 'fr1',
      code: 'fr',
      size: [0.9, 1.9, 0.85],
      mount: 'wall',
      relativeTo: 'sv1',
      idealDistanceM: 2,
      wallAffinity: 8,
      cornerAffinity: 3,
      doorDistanceWeight: 1,
      frontClearanceM: 0.75,
    }),
    Object.freeze({
      child: 'sc1',
      code: 'sc',
      size: [0.25, 0.35, 0.15],
      mount: 'wall',
      relativeTo: 'fr1',
      idealDistanceM: 1,
      elevationM: 1.75,
      wallAffinity: 8,
      cornerAffinity: 2,
      doorDistanceWeight: 1,
      frontClearanceM: 0.25,
    }),
    Object.freeze({
      child: 'ch1',
      code: 'ch',
      size: [0.6, 0.9, 0.6],
      relativeTo: 'cn1',
      idealDistanceM: 1.25,
      wallAffinity: 1,
      cornerAffinity: 0,
      doorDistanceWeight: 0,
      frontClearanceM: 0.5,
    }),
  ]),
  liv: Object.freeze([
    Object.freeze({
      child: 'sf1',
      code: 'sf',
      size: [2, 0.9, 0.9],
      anchor: true,
      mount: 'wall',
      wallAffinity: 8,
      cornerAffinity: 1,
      doorDistanceWeight: 1,
      frontClearanceM: 0.75,
    }),
    Object.freeze({
      child: 'tv1',
      code: 'tv',
      size: [1.3, 0.8, 0.12],
      mount: 'wall',
      relativeTo: 'sf1',
      idealDistanceM: 2.5,
      elevationM: 1,
      wallAffinity: 8,
      cornerAffinity: 0,
      doorDistanceWeight: 1,
      frontClearanceM: 0.25,
    }),
    Object.freeze({
      child: 'ct1',
      code: 'ct',
      size: [1.1, 0.45, 0.65],
      relativeTo: 'sf1',
      idealDistanceM: 1.25,
      wallAffinity: 0,
      cornerAffinity: 0,
      doorDistanceWeight: 0,
      frontClearanceM: 0.25,
    }),
    Object.freeze({
      child: 'et1',
      code: 'et',
      size: [0.55, 0.55, 0.55],
      relativeTo: 'sf1',
      idealDistanceM: 1.5,
      wallAffinity: 2,
      cornerAffinity: 4,
      doorDistanceWeight: 0,
      frontClearanceM: 0.25,
    }),
    Object.freeze({
      child: 'fl1',
      code: 'fl',
      size: [0.4, 1.6, 0.4],
      relativeTo: 'sf1',
      idealDistanceM: 1.5,
      wallAffinity: 5,
      cornerAffinity: 8,
      doorDistanceWeight: 1,
      frontClearanceM: 0.25,
    }),
  ]),
  bth: Object.freeze([
    Object.freeze({
      child: 'tl1',
      code: 'tl',
      size: [0.7, 0.8, 0.7],
      anchor: true,
      mount: 'wall',
      privacy: true,
      wallAffinity: 10,
      cornerAffinity: 6,
      doorDistanceWeight: 8,
      frontClearanceM: 0.75,
    }),
    Object.freeze({
      child: 'sk1',
      code: 'sk',
      size: [0.7, 0.9, 0.55],
      mount: 'wall',
      relativeTo: 'tl1',
      idealDistanceM: 1.5,
      wallAffinity: 8,
      cornerAffinity: 2,
      doorDistanceWeight: 3,
      frontClearanceM: 0.6,
    }),
    Object.freeze({
      child: 'mr1',
      code: 'mr',
      size: [0.9, 1.4, 0.08],
      mount: 'wall',
      relativeTo: 'sk1',
      idealDistanceM: 0.75,
      elevationM: 1,
      wallAffinity: 10,
      cornerAffinity: 1,
      doorDistanceWeight: 2,
      frontClearanceM: 0.25,
    }),
    Object.freeze({
      child: 'cb1',
      code: 'cb',
      size: [1.2, 1, 0.5],
      mount: 'wall',
      relativeTo: 'sk1',
      idealDistanceM: 1.25,
      elevationM: 1,
      wallAffinity: 8,
      cornerAffinity: 2,
      doorDistanceWeight: 2,
      frontClearanceM: 0.5,
    }),
  ]),
  off: Object.freeze([
    Object.freeze({
      child: 'dk1',
      code: 'dk',
      size: [1.4, 0.75, 0.7],
      anchor: true,
      mount: 'wall',
      wallAffinity: 8,
      cornerAffinity: 2,
      doorDistanceWeight: 1,
      frontClearanceM: 0.75,
    }),
    Object.freeze({
      child: 'mn1',
      code: 'mn',
      size: [0.65, 0.45, 0.12],
      mount: 'wall',
      relativeTo: 'dk1',
      idealDistanceM: 1,
      elevationM: 0.75,
      wallAffinity: 8,
      cornerAffinity: 0,
      doorDistanceWeight: 1,
      frontClearanceM: 0.25,
    }),
    Object.freeze({
      child: 'ch1',
      code: 'ch',
      size: [0.6, 0.9, 0.6],
      relativeTo: 'dk1',
      idealDistanceM: 1,
      wallAffinity: 0,
      cornerAffinity: 0,
      doorDistanceWeight: 0,
      frontClearanceM: 0.5,
    }),
    Object.freeze({
      child: 'sh1',
      code: 'sh',
      size: [1.2, 1.8, 0.4],
      mount: 'wall',
      relativeTo: 'dk1',
      idealDistanceM: 2,
      wallAffinity: 8,
      cornerAffinity: 3,
      doorDistanceWeight: 1,
      frontClearanceM: 0.5,
    }),
    Object.freeze({
      child: 'fl1',
      code: 'fl',
      size: [0.4, 1.6, 0.4],
      relativeTo: 'dk1',
      idealDistanceM: 1.5,
      wallAffinity: 5,
      cornerAffinity: 8,
      doorDistanceWeight: 1,
      frontClearanceM: 0.25,
    }),
  ]),
  rm: Object.freeze([
    Object.freeze({
      child: 'bd1',
      code: 'bd',
      size: [2, 0.55, 1.5],
      anchor: true,
      mount: 'wall',
      wallAffinity: 8,
      cornerAffinity: 4,
      doorDistanceWeight: 2,
      frontClearanceM: 0.75,
    }),
    Object.freeze({
      child: 'wr1',
      code: 'wr',
      size: [1.4, 2, 0.65],
      mount: 'wall',
      relativeTo: 'bd1',
      idealDistanceM: 2.5,
      wallAffinity: 8,
      cornerAffinity: 3,
      doorDistanceWeight: 1,
      frontClearanceM: 0.5,
    }),
    Object.freeze({
      child: 'et1',
      code: 'et',
      size: [0.55, 0.55, 0.55],
      relativeTo: 'bd1',
      idealDistanceM: 1.25,
      wallAffinity: 5,
      cornerAffinity: 3,
      doorDistanceWeight: 1,
      frontClearanceM: 0.25,
    }),
    Object.freeze({
      child: 'et2',
      code: 'et',
      size: [0.55, 0.55, 0.55],
      relativeTo: 'bd1',
      idealDistanceM: 1.25,
      wallAffinity: 5,
      cornerAffinity: 3,
      doorDistanceWeight: 1,
      frontClearanceM: 0.25,
    }),
    Object.freeze({
      child: 'fl1',
      code: 'fl',
      size: [0.4, 1.6, 0.4],
      relativeTo: 'bd1',
      idealDistanceM: 1.5,
      wallAffinity: 5,
      cornerAffinity: 8,
      doorDistanceWeight: 1,
      frontClearanceM: 0.25,
    }),
  ]),
});

function clamp(value, low, high) {
  return Math.max(low, Math.min(high, value));
}

function roundedMetric(value) {
  return Math.round(Number(value) * 10000) / 10000;
}

/**
 * Publish the exact relationship between a room's wall-center envelope, its
 * clear volume, and the conservative 0.25 m solver envelope.
 */
export function roomInteriorMetrics(
  size = [INTERIOR_ROOM_ENVELOPE_M, INTERIOR_FLOOR_SLAB_THICKNESS_M, INTERIOR_ROOM_ENVELOPE_M],
) {
  const widthM = Number(size?.[0]) || INTERIOR_ROOM_ENVELOPE_M;
  const depthM = Number(size?.[2]) || INTERIOR_ROOM_ENVELOPE_M;
  const halfWidthCells = Math.max(0, Math.floor((widthM / 2 - WALL_MARGIN_M) / INTERIOR_GRID_STEP_M));
  const halfDepthCells = Math.max(0, Math.floor((depthM / 2 - WALL_MARGIN_M) / INTERIOR_GRID_STEP_M));
  const solverCells = [halfWidthCells * 2 + 1, halfDepthCells * 2 + 1];
  const solverEnvelopeM = solverCells.map((cells) => roundedMetric(cells * INTERIOR_GRID_STEP_M));
  const clearEnvelopeM = [
    roundedMetric(Math.max(0, widthM - INTERIOR_WALL_THICKNESS_M)),
    roundedMetric(Math.max(0, depthM - INTERIOR_WALL_THICKNESS_M)),
  ];
  const usableAreaM2 = roundedMetric(clearEnvelopeM[0] * clearEnvelopeM[1]);
  const solverAreaM2 = roundedMetric(solverEnvelopeM[0] * solverEnvelopeM[1]);
  return {
    wallCenterEnvelopeM: [roundedMetric(widthM), roundedMetric(depthM)],
    clearEnvelopeM,
    clearHeightM: INTERIOR_CLEAR_HEIGHT_M,
    usableAreaM2,
    clearVolumeM3: roundedMetric(usableAreaM2 * INTERIOR_CLEAR_HEIGHT_M),
    solverEnvelopeM,
    solverAreaM2,
    solverCells,
    solverHalfExtentsCells: [halfWidthCells, halfDepthCells],
    wallThicknessM: INTERIOR_WALL_THICKNESS_M,
    wallMarginM: WALL_MARGIN_M,
    gridStepM: INTERIOR_GRID_STEP_M,
  };
}

export function snapToInteriorGrid(value) {
  return Math.round(Number(value) / INTERIOR_GRID_STEP_M) * INTERIOR_GRID_STEP_M;
}

function metersToCells(value, minimum = 1) {
  return Math.max(minimum, Math.ceil(Number(value) / INTERIOR_GRID_STEP_M));
}

function oddFootprintCells(value) {
  const cells = metersToCells(value);
  return cells % 2 === 0 ? cells + 1 : cells;
}

function rect(minX, maxX, minZ, maxZ) {
  return { minX, maxX, minZ, maxZ };
}

function rectArea(value) {
  return (value.maxX - value.minX + 1) * (value.maxZ - value.minZ + 1);
}

function rectIntersects(left, right) {
  return !(
    left.maxX < right.minX ||
    right.maxX < left.minX ||
    left.maxZ < right.minZ ||
    right.maxZ < left.minZ
  );
}

function rectInside(inner, outer) {
  return (
    inner.minX >= outer.minX &&
    inner.maxX <= outer.maxX &&
    inner.minZ >= outer.minZ &&
    inner.maxZ <= outer.maxZ
  );
}

function rectGap(left, right) {
  const dx = left.maxX < right.minX
    ? right.minX - left.maxX - 1
    : right.maxX < left.minX
      ? left.minX - right.maxX - 1
      : 0;
  const dz = left.maxZ < right.minZ
    ? right.minZ - left.maxZ - 1
    : right.maxZ < left.minZ
      ? left.minZ - right.maxZ - 1
      : 0;
  return dx + dz;
}

function orientedFootprint(template, rotation) {
  const width = oddFootprintCells(template.size[0]);
  const depth = oddFootprintCells(template.size[2]);
  return rotation === 90 || rotation === 270
    ? { width: depth, depth: width }
    : { width, depth };
}

function footprintRect(ix, iz, footprint) {
  const hx = (footprint.width - 1) / 2;
  const hz = (footprint.depth - 1) / 2;
  return rect(ix - hx, ix + hx, iz - hz, iz + hz);
}

function clearanceRect(footprint, rotation, depthCells) {
  if (rotation === 90) {
    return rect(footprint.maxX + 1, footprint.maxX + depthCells, footprint.minZ, footprint.maxZ);
  }
  if (rotation === 180) {
    return rect(footprint.minX, footprint.maxX, footprint.minZ - depthCells, footprint.minZ - 1);
  }
  if (rotation === 270) {
    return rect(footprint.minX - depthCells, footprint.minX - 1, footprint.minZ, footprint.maxZ);
  }
  return rect(footprint.minX, footprint.maxX, footprint.maxZ + 1, footprint.maxZ + depthCells);
}

function wallGaps(value, bounds) {
  return [
    value.minX - bounds.minX,
    bounds.maxX - value.maxX,
    value.minZ - bounds.minZ,
    bounds.maxZ - value.maxZ,
  ];
}

function normalizeEntry(entry, bounds, center) {
  const rawSide = String(entry?.side ?? 'w').toLowerCase();
  const side = ['n', 's', 'e', 'w'].includes(rawSide) ? rawSide : 'w';
  let offsetX = 0;
  let offsetZ = 0;
  if (Array.isArray(entry?.localGrid)) {
    offsetX = Math.round(entry.localGrid[0] ?? 0);
    offsetZ = Math.round(entry.localGrid[1] ?? 0);
  } else if (Array.isArray(entry?.position)) {
    offsetX = Math.round((entry.position[0] - center[0]) / INTERIOR_GRID_STEP_M);
    offsetZ = Math.round((entry.position[2] - center[2]) / INTERIOR_GRID_STEP_M);
  }
  if (side === 'w') offsetX = bounds.minX;
  if (side === 'e') offsetX = bounds.maxX;
  if (side === 'n') offsetZ = bounds.minZ;
  if (side === 's') offsetZ = bounds.maxZ;
  offsetX = clamp(offsetX, bounds.minX, bounds.maxX);
  offsetZ = clamp(offsetZ, bounds.minZ, bounds.maxZ);

  const halfWidth = Math.floor(ENTRY_CLEARANCE_WIDTH_CELLS / 2);
  let zone;
  if (side === 'w') {
    zone = rect(
      bounds.minX,
      bounds.minX + ENTRY_CLEARANCE_DEPTH_CELLS - 1,
      clamp(offsetZ - halfWidth, bounds.minZ, bounds.maxZ),
      clamp(offsetZ + halfWidth, bounds.minZ, bounds.maxZ),
    );
  } else if (side === 'e') {
    zone = rect(
      bounds.maxX - ENTRY_CLEARANCE_DEPTH_CELLS + 1,
      bounds.maxX,
      clamp(offsetZ - halfWidth, bounds.minZ, bounds.maxZ),
      clamp(offsetZ + halfWidth, bounds.minZ, bounds.maxZ),
    );
  } else if (side === 'n') {
    zone = rect(
      clamp(offsetX - halfWidth, bounds.minX, bounds.maxX),
      clamp(offsetX + halfWidth, bounds.minX, bounds.maxX),
      bounds.minZ,
      bounds.minZ + ENTRY_CLEARANCE_DEPTH_CELLS - 1,
    );
  } else {
    zone = rect(
      clamp(offsetX - halfWidth, bounds.minX, bounds.maxX),
      clamp(offsetX + halfWidth, bounds.minX, bounds.maxX),
      bounds.maxZ - ENTRY_CLEARANCE_DEPTH_CELLS + 1,
      bounds.maxZ,
    );
  }
  return { side, grid: [offsetX, offsetZ], clearance: zone };
}

function candidateScore({ template, ix, iz, footprint, clearance, bounds, entry, placed }) {
  const gaps = wallGaps(footprint, bounds).sort((a, b) => a - b);
  const wallDistance = gaps[0];
  const cornerDistance = gaps[0] + gaps[1];
  const doorDistance = Math.abs(ix - entry.grid[0]) + Math.abs(iz - entry.grid[1]);
  const maxSpan = (bounds.maxX - bounds.minX + 1) + (bounds.maxZ - bounds.minZ + 1);
  const obstacleRects = [entry.clearance, ...placed.map((item) => item.footprint)];
  const frontFreedom = obstacleRects.length
    ? Math.min(...obstacleRects.map((item) => rectGap(clearance, item)))
    : maxSpan;
  const frontClearance = rectArea(clearance) + Math.max(0, frontFreedom);
  let satellite = 0;
  if (template.relativeTo) {
    const anchor = placed.find((item) => item.child === template.relativeTo);
    if (anchor) {
      const actual = Math.abs(ix - anchor.grid[0]) + Math.abs(iz - anchor.grid[1]);
      const ideal = metersToCells(template.idealDistanceM ?? 1);
      satellite = Math.max(0, maxSpan - Math.abs(actual - ideal));
    }
  }
  const components = {
    wallSnap: Math.max(0, maxSpan - wallDistance),
    cornerBias: Math.max(0, maxSpan - cornerDistance),
    doorDistance,
    frontClearance,
    satellite,
  };
  const score =
    components.wallSnap * (template.wallAffinity ?? 0) * 100 +
    components.cornerBias * (template.cornerAffinity ?? 0) * 50 +
    components.doorDistance * (template.doorDistanceWeight ?? 0) * 25 +
    components.frontClearance * 10 +
    components.satellite * (template.relativeTo ? 60 : 0);
  return { score, components, wallDistance, cornerDistance, doorDistance };
}

function gridDistanceM(left, right) {
  return Math.hypot(left[0] - right[0], left[1] - right[1]) * INTERIOR_GRID_STEP_M;
}

function kitchenWorkflowCandidateValid(template, grid, placed) {
  if (template.child !== 'sv1' && template.child !== 'fr1') return true;
  const byChild = new Map(placed.map((item) => [item.child, item.grid]));
  const sink = byChild.get('ks1');
  if (!sink) return true;
  const legBand = KITCHEN_WORK_TRIANGLE_BAND_M.leg;
  const inLegBand = (value) => value >= legBand[0] && value <= legBand[1];
  if (template.child === 'sv1') return inLegBand(gridDistanceM(sink, grid));
  const stove = byChild.get('sv1');
  if (!stove) return true;
  const legs = [
    gridDistanceM(sink, stove),
    gridDistanceM(stove, grid),
    gridDistanceM(grid, sink),
  ];
  const total = legs.reduce((sum, value) => sum + value, 0);
  const totalBand = KITCHEN_WORK_TRIANGLE_BAND_M.total;
  return legs.every(inLegBand) && total >= totalBand[0] && total <= totalBand[1];
}

function enumerateCandidates({ roomId, template, bounds, entry, placed, seed, maximizePrivacy }) {
  const candidates = [];
  const clearanceDepth = metersToCells(template.frontClearanceM ?? 0.25);
  for (const rotation of CARDINAL_ROTATIONS) {
    const footprintSize = orientedFootprint(template, rotation);
    const hx = (footprintSize.width - 1) / 2;
    const hz = (footprintSize.depth - 1) / 2;
    for (let ix = bounds.minX + hx; ix <= bounds.maxX - hx; ix += 1) {
      for (let iz = bounds.minZ + hz; iz <= bounds.maxZ - hz; iz += 1) {
        const footprint = footprintRect(ix, iz, footprintSize);
        const clearance = clearanceRect(footprint, rotation, clearanceDepth);
        if (!rectInside(footprint, bounds) || !rectInside(clearance, bounds)) continue;
        const gaps = wallGaps(footprint, bounds);
        if (template.mount === 'wall' && Math.min(...gaps) !== 0) continue;
        if (rectIntersects(footprint, entry.clearance) || rectIntersects(clearance, entry.clearance)) continue;
        if (
          placed.some((item) =>
            rectIntersects(footprint, item.footprint) ||
            rectIntersects(footprint, item.frontClearance) ||
            rectIntersects(clearance, item.footprint),
          )
        ) continue;
        if (!kitchenWorkflowCandidateValid(template, [ix, iz], placed)) continue;
        const scored = candidateScore({ template, ix, iz, footprint, clearance, bounds, entry, placed });
        candidates.push({
          grid: [ix, iz],
          rotation,
          footprint,
          frontClearance: clearance,
          ...scored,
          tieBreak: deriveSeed(seed, roomId, template.child, ix, iz, rotation),
        });
      }
    }
  }
  candidates.sort((left, right) => {
    if (maximizePrivacy && left.doorDistance !== right.doorDistance) {
      return right.doorDistance - left.doorDistance;
    }
    if (left.score !== right.score) return right.score - left.score;
    if (left.tieBreak !== right.tieBreak) return left.tieBreak - right.tieBreak;
    if (left.grid[0] !== right.grid[0]) return left.grid[0] - right.grid[0];
    if (left.grid[1] !== right.grid[1]) return left.grid[1] - right.grid[1];
    return left.rotation - right.rotation;
  });
  return candidates;
}

function roomRecipe(roomType) {
  return ROOM_RECIPES[roomType] ?? ROOM_RECIPES.rm;
}

function arrangementForRoom(roomType) {
  if (roomType === 'kit') return 'dining-set';
  if (roomType === 'liv') return 'sofa-tv';
  if (roomType === 'rm') return 'bed-set';
  return null;
}

function roundedDistanceM(left, right) {
  const dx = left.grid[0] - right.grid[0];
  const dz = left.grid[1] - right.grid[1];
  return Math.round(Math.hypot(dx, dz) * INTERIOR_GRID_STEP_M * 1000) / 1000;
}

/** Sink/stove/fridge workflow evidence, calculated from integer-grid anchors. */
export function validateKitchenWorkTriangle(items = []) {
  const byChild = new Map(items.map((item) => [item.child, item]));
  const sink = byChild.get('ks1');
  const stove = byChild.get('sv1');
  const fridge = byChild.get('fr1');
  if (!sink || !stove || !fridge) {
    return {
      passed: false,
      anchors: ['ks1', 'sv1', 'fr1'],
      legsM: [],
      totalM: 0,
      bandM: KITCHEN_WORK_TRIANGLE_BAND_M,
      violations: ['missing-sink-stove-fridge-anchor'],
    };
  }
  const legsM = [
    roundedDistanceM(sink, stove),
    roundedDistanceM(stove, fridge),
    roundedDistanceM(fridge, sink),
  ];
  const totalM = Math.round(legsM.reduce((sum, value) => sum + value, 0) * 1000) / 1000;
  const legBand = KITCHEN_WORK_TRIANGLE_BAND_M.leg;
  const totalBand = KITCHEN_WORK_TRIANGLE_BAND_M.total;
  const legViolations = legsM
    .map((value, index) => ({ value, index }))
    .filter(({ value }) => value < legBand[0] || value > legBand[1])
    .map(({ index, value }) => 'leg-' + (index + 1) + '-out-of-band:' + value);
  const violations = [
    ...legViolations,
    ...(totalM < totalBand[0] || totalM > totalBand[1] ? ['total-out-of-band:' + totalM] : []),
  ];
  return {
    passed: violations.length === 0,
    anchors: [sink.id, stove.id, fridge.id],
    legsM,
    totalM,
    bandM: KITCHEN_WORK_TRIANGLE_BAND_M,
    violations,
  };
}

/**
 * Validate a room plan without trusting the solver's own counters.
 */
export function validateRoomInteriorPlan(plan) {
  const items = plan?.items ?? [];
  const bounds = plan?.metadata?.bounds;
  const entry = plan?.metadata?.entry;
  const overlapViolations = [];
  const clearanceViolations = [];
  const gridViolations = [];
  const boundaryViolations = [];

  for (const item of items) {
    if (!item.grid.every(Number.isInteger)) gridViolations.push(item.id + ':non-integer-grid');
    if (!rectInside(item.footprint, bounds) || !rectInside(item.frontClearance, bounds)) {
      boundaryViolations.push(item.id + ':outside-room');
    }
    if (rectIntersects(item.footprint, entry.clearance) || rectIntersects(item.frontClearance, entry.clearance)) {
      clearanceViolations.push(item.id + ':entry-clearance');
    }
  }
  for (let i = 0; i < items.length; i += 1) {
    for (let j = i + 1; j < items.length; j += 1) {
      const left = items[i];
      const right = items[j];
      if (rectIntersects(left.footprint, right.footprint)) {
        overlapViolations.push(left.id + '<->' + right.id);
      }
      if (
        rectIntersects(left.footprint, right.frontClearance) ||
        rectIntersects(right.footprint, left.frontClearance)
      ) {
        clearanceViolations.push(left.id + '<->' + right.id);
      }
    }
  }

  const toilet = items.find((item) => item.child === 'tl1');
  const privacy = plan?.metadata?.privacy;
  const halfBathPrivacy = !plan?.metadata?.halfBath || Boolean(
    toilet &&
    toilet.placement.mount === 'wall' &&
    toilet.placement.wallDistanceCells === 0 &&
    (!privacy?.requiresMaxDoorDistance || privacy.maximizedDoorDistance),
  );
  const kitchenWorkflow = plan?.roomType === 'kit'
    ? validateKitchenWorkTriangle(items)
    : { passed: true, violations: [] };
  const violations = [
    ...gridViolations,
    ...boundaryViolations,
    ...overlapViolations.map((value) => 'overlap:' + value),
    ...clearanceViolations.map((value) => 'clearance:' + value),
    ...(halfBathPrivacy ? [] : ['half-bath-privacy']),
    ...kitchenWorkflow.violations.map((value) => 'work-triangle:' + value),
  ];
  return {
    passed: violations.length === 0,
    integerGrid: gridViolations.length === 0,
    zeroOverlap: overlapViolations.length === 0,
    zeroClearanceViolations: clearanceViolations.length === 0,
    insideRoom: boundaryViolations.length === 0,
    halfBathPrivacy,
    kitchenWorkTriangle: kitchenWorkflow.passed,
    overlapViolations,
    clearanceViolations,
    gridViolations,
    boundaryViolations,
    violations,
  };
}

/**
 * Anchor-first deterministic room fill.
 */
export function planRoomInterior({
  roomId,
  roomType = 'rm',
  center = [0, 0, 0],
  size = [INTERIOR_ROOM_ENVELOPE_M, INTERIOR_FLOOR_SLAB_THICKNESS_M, INTERIOR_ROOM_ENVELOPE_M],
  entry = { side: 'w' },
  seed = 1,
  floor = 0,
  halfBath = roomType === 'bth',
} = {}) {
  if (!roomId) throw new TypeError('roomId is required');
  const resolvedType = ROOM_RECIPES[roomType] ? roomType : 'rm';
  const geometry = roomInteriorMetrics(size);
  const [halfWidth, halfDepth] = geometry.solverHalfExtentsCells;
  const bounds = rect(-halfWidth, halfWidth, -halfDepth, halfDepth);
  const resolvedCenter = [Number(center[0]) || 0, Number(center[1]) || 0, Number(center[2]) || 0];
  const resolvedEntry = normalizeEntry(entry, bounds, resolvedCenter);
  const aspect = Math.max(size[0], size[2]) / Math.max(INTERIOR_GRID_STEP_M, Math.min(size[0], size[2]));
  const placed = [];
  const recipe = [...roomRecipe(resolvedType)].sort((left, right) => Number(Boolean(right.anchor)) - Number(Boolean(left.anchor)));

  for (const template of recipe) {
    const maximizePrivacy = Boolean(halfBath && template.privacy && aspect > 2);
    const candidates = enumerateCandidates({
      roomId,
      template,
      bounds,
      entry: resolvedEntry,
      placed,
      seed,
      maximizePrivacy,
    });
    const selected = candidates[0];
    if (!selected) {
      const error = new Error('No legal 0.25m-grid placement for ' + roomId + '.' + template.child);
      error.code = 'INTERIOR_NO_FIT';
      error.roomId = roomId;
      error.child = template.child;
      throw error;
    }
    const id = roomId + '.' + template.child;
    placed.push({
      code: template.code,
      child: template.child,
      id,
      position: [
        roundedMetric(resolvedCenter[0] + selected.grid[0] * INTERIOR_GRID_STEP_M),
        resolvedCenter[1] + (template.elevationM ?? 0),
        roundedMetric(resolvedCenter[2] + selected.grid[1] * INTERIOR_GRID_STEP_M),
      ],
      size: [...template.size],
      rotation: [selected.rotation, 0, 0],
      grid: [...selected.grid],
      footprint: selected.footprint,
      frontClearance: selected.frontClearance,
      placement: {
        anchorFirst: Boolean(template.anchor),
        mount: template.mount ?? 'floor',
        wallDistanceCells: selected.wallDistance,
        cornerDistanceCells: selected.cornerDistance,
        doorDistanceCells: selected.doorDistance,
        score: selected.score,
        scoreComponents: selected.components,
        tieBreak: selected.tieBreak,
        candidateCount: candidates.length,
        elevationM: template.elevationM ?? 0,
      },
      role: 'furnishing',
      floor,
    });
  }

  const toilet = placed.find((item) => item.child === 'tl1');
  const toiletTemplate = recipe.find((item) => item.child === 'tl1');
  let privacy = null;
  if (toilet && halfBath) {
    const candidates = enumerateCandidates({
      roomId,
      template: toiletTemplate,
      bounds,
      entry: resolvedEntry,
      placed: [],
      seed,
      maximizePrivacy: aspect > 2,
    });
    const maximum = candidates.length ? Math.max(...candidates.map((candidate) => candidate.doorDistance)) : 0;
    privacy = {
      primaryItemId: toilet.id,
      wallMounted: toilet.placement.mount === 'wall' && toilet.placement.wallDistanceCells === 0,
      doorDistanceCells: toilet.placement.doorDistanceCells,
      maximumLegalDoorDistanceCells: maximum,
      requiresMaxDoorDistance: aspect > 2,
      maximizedDoorDistance: aspect <= 2 || toilet.placement.doorDistanceCells === maximum,
      strategy: aspect > 2 ? 'maximize-door-distance' : 'wall-and-corner-bias',
    };
  }

  const plan = {
    format: 'spatiallang-room-interior-plan',
    formatVersion: '0.1.0',
    solver: INTERIOR_SOLVER_ID,
    roomId,
    roomType: resolvedType,
    gridStepM: INTERIOR_GRID_STEP_M,
    items: placed,
    metadata: {
      floor,
      center: resolvedCenter,
      size: [...size],
      geometry,
      bounds,
      entry: resolvedEntry,
      halfBath: Boolean(halfBath),
      privacy,
      arrangementRecommendation: arrangementForRoom(resolvedType),
      workflow: resolvedType === 'kit' ? validateKitchenWorkTriangle(placed) : null,
      solveOrder: placed.map((item) => item.id),
      tieBreak: 'deriveSeed(seed,roomId,item,grid,rotation)',
      scoring: ['wall-snap', 'corner-bias', 'door-distance', 'front-clearance', 'satellite-distance'],
    },
  };
  plan.assertions = validateRoomInteriorPlan(plan);
  return plan;
}

function arrangementItem(arrangementId, code, child, grid, size, rotation = 0) {
  const footprint = footprintRect(grid[0], grid[1], orientedFootprint({ size }, rotation));
  return {
    code,
    child,
    id: arrangementId + '.' + child,
    grid: [...grid],
    position: [grid[0] * INTERIOR_GRID_STEP_M, 0, grid[1] * INTERIOR_GRID_STEP_M],
    size: [...size],
    rotation: [rotation, 0, 0],
    footprint,
  };
}

function finalizeArrangement(type, arrangementId, items) {
  const overlaps = [];
  for (let i = 0; i < items.length; i += 1) {
    for (let j = i + 1; j < items.length; j += 1) {
      if (rectIntersects(items[i].footprint, items[j].footprint)) {
        overlaps.push(items[i].id + '<->' + items[j].id);
      }
    }
  }
  return {
    format: 'spatiallang-arrangement-plan',
    formatVersion: '0.1.0',
    type,
    arrangementId,
    gridStepM: INTERIOR_GRID_STEP_M,
    items,
    assertions: {
      integerGrid: items.every((item) => item.grid.every(Number.isInteger)),
      zeroOverlap: overlaps.length === 0,
      overlaps,
      passed: overlaps.length === 0 && items.every((item) => item.grid.every(Number.isInteger)),
    },
  };
}

export function planDiningSet({ arrangementId = 'dining1' } = {}) {
  return finalizeArrangement('dining-set', arrangementId, [
    arrangementItem(arrangementId, 'tb', 'tb1', [0, 0], [1.5, 0.75, 0.9]),
    arrangementItem(arrangementId, 'ch', 'ch1', [-5, 0], [0.6, 0.9, 0.6], 90),
    arrangementItem(arrangementId, 'ch', 'ch2', [5, 0], [0.6, 0.9, 0.6], 270),
    arrangementItem(arrangementId, 'ch', 'ch3', [0, -4], [0.6, 0.9, 0.6], 0),
    arrangementItem(arrangementId, 'ch', 'ch4', [0, 4], [0.6, 0.9, 0.6], 180),
  ]);
}

export function planBedSet({ arrangementId = 'bed1' } = {}) {
  return finalizeArrangement('bed-set', arrangementId, [
    arrangementItem(arrangementId, 'bd', 'bd1', [0, 0], [2, 0.55, 1.5]),
    arrangementItem(arrangementId, 'et', 'et1', [-6, 0], [0.55, 0.55, 0.55]),
    arrangementItem(arrangementId, 'et', 'et2', [6, 0], [0.55, 0.55, 0.55]),
  ]);
}

export function planSofaTv({ arrangementId = 'living1' } = {}) {
  return finalizeArrangement('sofa-tv', arrangementId, [
    arrangementItem(arrangementId, 'sf', 'sf1', [0, -4], [2, 0.9, 0.9]),
    arrangementItem(arrangementId, 'tv', 'tv1', [0, 6], [1.2, 0.8, 0.15], 180),
  ]);
}

function gridDistance(left, right) {
  return Math.abs(left.col - right.col) + Math.abs(left.row - right.row);
}

function adjacentCells(cell, cells) {
  return cells.filter((candidate) => gridDistance(cell, candidate) === 1);
}

function modulePriority(kind) {
  if (kind === 'kit') return 0;
  if (kind === 'liv') return 1;
  if (kind === 'bth') return 2;
  return 3;
}

/**
 * Assign modules to grid cells with deterministic adjacency preferences.
 * When `useHall` is true, column neighbors are separated by a corridor and are
 * not treated as physically adjacent for wet-wall / kit-liv scoring.
 */
export function planFloorAssignments(
  modules,
  { columns, rows, seed = 1, floor = 0, reservedCells = [], useHall = false } = {},
) {
  const count = modules?.length ?? 0;
  const resolvedColumns = columns ?? Math.max(1, Math.ceil(Math.sqrt(Math.max(1, count))));
  const resolvedRows = rows ?? Math.max(1, Math.ceil(Math.max(1, count) / resolvedColumns));
  const reservedKeys = new Set(
    (reservedCells ?? []).map((cell) => Number(cell.col) + ',' + Number(cell.row)),
  );
  const cells = [];
  for (let row = 0; row < resolvedRows; row += 1) {
    for (let col = 0; col < resolvedColumns; col += 1) {
      if (!reservedKeys.has(col + ',' + row)) cells.push({ col, row });
    }
  }
  const physicalDistance = (left, right) => {
    if (useHall && left.col !== right.col) {
      return 10 + Math.abs(left.col - right.col) + Math.abs(left.row - right.row);
    }
    return gridDistance(left, right);
  };
  const priority = (kind) => {
    if (kind === 'kit') return 0;
    // With a hall, stack wet plumbing before living so kit/bth can share a wall.
    if (useHall && kind === 'bth') return 1;
    if (kind === 'liv') return useHall ? 2 : 1;
    if (kind === 'bth') return 2;
    return 3;
  };
  const ordered = (modules ?? [])
    .map((module, originalIndex) => ({ module, originalIndex }))
    .sort((left, right) =>
      priority(left.module.kind) - priority(right.module.kind) ||
      left.originalIndex - right.originalIndex,
    );
  const selected = [];
  const used = new Set();

  for (const item of ordered) {
    const available = cells.filter((cell) => !used.has(cell.col + ',' + cell.row));
    const wetPlaced = selected.filter((entry) => entry.module.kind === 'kit' || entry.module.kind === 'bth');
    const kitchens = selected.filter((entry) => entry.module.kind === 'kit');
    const scored = available.map((cell) => {
      // When a hall is present, only same-column neighbors share a wall.
      const physicalNeighbors = adjacentCells(cell, cells).filter((neighbor) =>
        !useHall || neighbor.col === cell.col,
      ).length;
      const centerPenalty =
        Math.abs(2 * cell.col - (resolvedColumns - 1)) +
        Math.abs(2 * cell.row - (resolvedRows - 1));
      let score = physicalNeighbors * 100 - centerPenalty * 10;
      if (item.module.kind === 'liv' && kitchens.length) {
        const distance = Math.min(...kitchens.map((entry) => physicalDistance(cell, entry)));
        score += distance === 1 ? 10000 : 2000 - distance * 200;
      }
      if (item.module.kind === 'bth' && wetPlaced.length) {
        const distance = Math.min(...wetPlaced.map((entry) => physicalDistance(cell, entry)));
        score += distance === 1 ? 9000 : 1800 - distance * 180;
      }
      if (item.module.kind === 'kit' && wetPlaced.length) {
        const distance = Math.min(...wetPlaced.map((entry) => physicalDistance(cell, entry)));
        score += distance === 1 ? 4000 : 800 - distance * 80;
      }
      return {
        ...cell,
        score,
        tieBreak: deriveSeed(seed, 'floor', floor, item.module.short, item.originalIndex, cell.col, cell.row),
      };
    });
    scored.sort((left, right) =>
      right.score - left.score ||
      left.tieBreak - right.tieBreak ||
      left.row - right.row ||
      left.col - right.col,
    );
    const choice = scored[0];
    if (!choice) throw new Error('Floor grid cannot fit all declared rooms');
    used.add(choice.col + ',' + choice.row);
    selected.push({
      module: item.module,
      originalIndex: item.originalIndex,
      col: choice.col,
      row: choice.row,
      score: choice.score,
      tieBreak: choice.tieBreak,
    });
  }

  selected.sort((left, right) => left.originalIndex - right.originalIndex);
  return {
    format: 'spatiallang-floor-assignment-plan',
    formatVersion: '0.1.0',
    floor,
    columns: resolvedColumns,
    rows: resolvedRows,
    reservedCells: (reservedCells ?? []).map((cell) => ({ col: Number(cell.col), row: Number(cell.row) })),
    seed,
    useHall: Boolean(useHall),
    assignments: selected,
    metadata: {
      integerGrid: true,
      reservedCellCount: reservedKeys.size,
      selection: 'kit-then-liv-then-wet-cluster-then-stable-source-order',
      tieBreak: 'deriveSeed',
      hallAware: Boolean(useHall),
    },
  };
}

function edgeKey(left, right) {
  return left < right ? left + '|' + right : right + '|' + left;
}

function wetConnected(wetRooms, wetWalls) {
  if (wetRooms.length <= 1) return true;
  const graph = new Map(wetRooms.map((room) => [room.id, new Set()]));
  for (const edge of wetWalls) {
    graph.get(edge.a)?.add(edge.b);
    graph.get(edge.b)?.add(edge.a);
  }
  const seen = new Set([wetRooms[0].id]);
  const queue = [wetRooms[0].id];
  while (queue.length) {
    const id = queue.shift();
    for (const target of graph.get(id) ?? []) {
      if (seen.has(target)) continue;
      seen.add(target);
      queue.push(target);
    }
  }
  return seen.size === wetRooms.length;
}

/**
 * Build the Gate 2 room adjacency/opening/wet-wall graph from assigned cells.
 */
export function buildFloorplanGraph(rooms, { floor = 0, hallId = null } = {}) {
  const liveRooms = [...(rooms ?? [])];
  const roomById = new Map(liveRooms.map((room) => [room.id, room]));
  const adjacency = [];
  for (let i = 0; i < liveRooms.length; i += 1) {
    for (let j = i + 1; j < liveRooms.length; j += 1) {
      const left = liveRooms[i];
      const right = liveRooms[j];
      if (Math.abs(left.col - right.col) + Math.abs(left.row - right.row) !== 1) continue;
      // With a useHall corridor, column neighbors are separated by the hallway
      // and must not be classified as sharing a wall.
      if (hallId && left.col !== right.col) continue;
      const wet = ['kit', 'bth'].includes(left.kind) && ['kit', 'bth'].includes(right.kind);
      adjacency.push({
        a: left.id,
        b: right.id,
        kinds: [left.kind, right.kind],
        sharedWall: true,
        wetWall: wet,
        preferred: new Set([left.kind, right.kind]).size === 2 &&
          [left.kind, right.kind].includes('kit') && [left.kind, right.kind].includes('liv'),
      });
    }
  }
  adjacency.sort((left, right) => edgeKey(left.a, left.b).localeCompare(edgeKey(right.a, right.b)));
  const wetWalls = adjacency.filter((edge) => edge.wetWall);
  const preferredKitLiv = adjacency.filter((edge) => edge.preferred);
  const openings = [];
  const openingKeys = new Set();
  const addOpening = (from, to, reason) => {
    const key = edgeKey(from, to);
    if (openingKeys.has(key)) return;
    openingKeys.add(key);
    openings.push({ from, to, reason });
  };
  for (const edge of preferredKitLiv) addOpening(edge.a, edge.b, 'kit-liv-preference');

  for (const room of liveRooms) {
    if (hallId) {
      addOpening(room.id, hallId, room.kind === 'bth' ? 'bath-to-hall' : 'room-to-hall');
      continue;
    }
    if (room.kind === 'bth') {
      const bedroom = adjacency
        .filter((edge) => edge.a === room.id || edge.b === room.id)
        .map((edge) => roomById.get(edge.a === room.id ? edge.b : edge.a))
        .find((candidate) => candidate?.kind === 'rm');
      addOpening(room.id, bedroom?.id ?? 'exterior', bedroom ? 'bath-to-bedroom' : 'bath-to-exterior');
    } else {
      addOpening(room.id, 'exterior', 'room-to-exterior');
    }
  }
  openings.sort((left, right) => edgeKey(left.from, left.to).localeCompare(edgeKey(right.from, right.to)));

  const kitchens = liveRooms.filter((room) => room.kind === 'kit');
  const living = liveRooms.filter((room) => room.kind === 'liv');
  const baths = liveRooms.filter((room) => room.kind === 'bth');
  const wetRooms = liveRooms.filter((room) => room.kind === 'kit' || room.kind === 'bth');
  const kitLivPreferred = kitchens.length === 0 || living.length === 0 || preferredKitLiv.length > 0;
  const bathNeverOpensToKitchen = openings.every((opening) => {
    const from = roomById.get(opening.from);
    const to = roomById.get(opening.to);
    return !(
      (from?.kind === 'bth' && to?.kind === 'kit') ||
      (from?.kind === 'kit' && to?.kind === 'bth')
    );
  });
  const wetWallClustered = baths.length === 0 || kitchens.length === 0 || wetConnected(wetRooms, wetWalls);
  const violations = [
    ...(kitLivPreferred ? [] : ['kit-liv-not-adjacent']),
    ...(bathNeverOpensToKitchen ? [] : ['bath-opens-to-kitchen']),
    ...(wetWallClustered ? [] : ['wet-wall-cluster-disconnected']),
  ];
  return {
    format: 'spatiallang-floorplan-graph',
    formatVersion: '0.1.0',
    floor,
    hallId,
    nodes: liveRooms.map((room) => ({ id: room.id, kind: room.kind, col: room.col, row: room.row })),
    adjacency,
    openings,
    wetWalls,
    assertions: {
      passed: violations.length === 0,
      kitLivPreferred,
      bathNeverOpensToKitchen,
      wetWallClustered,
      violations,
    },
  };
}
