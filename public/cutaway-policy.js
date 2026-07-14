/** Shared, renderer-independent camera cutaway policy. */

function finiteNumber(value, fallback = 0) {
  const number = Number(value);
  return Number.isFinite(number) ? number : fallback;
}

export function shotVisibility(shot) {
  return shot?.visibility ?? shot?.cutaway ?? null;
}

export function requestedFloorForShot(shot) {
  const visibility = shotVisibility(shot);
  return finiteNumber(visibility?.targetFloor, finiteNumber(visibility?.story, 1) - 1);
}

/**
 * Build the camera-facing wall plane from explicit metric camera metadata.
 * Room-specific WebGL code may replace this with measured wall bounds, while
 * deterministic soft rendering uses this envelope directly.
 */
export function buildEnvelopeWallCutaway(shot, anchorPositions = {}) {
  const visibility = shotVisibility(shot);
  if (!visibility?.hideOccludingNearWalls) return null;
  const roomId = visibility.targetRoomId ?? null;
  const targetId = visibility.targetId ?? shot?.target ?? null;
  const explicitCenter = visibility.cutawayCenterM;
  const anchor = Array.isArray(explicitCenter) && explicitCenter.length >= 2
    ? [finiteNumber(explicitCenter[0]), finiteNumber(shot?.look?.[1]), finiteNumber(explicitCenter[1])]
    : anchorPositions?.[roomId ?? targetId] ?? shot?.look ?? [0, 0, 0];
  const dx = finiteNumber(shot?.eye?.[0]) - finiteNumber(anchor?.[0]);
  const dz = finiteNumber(shot?.eye?.[2]) - finiteNumber(anchor?.[2]);
  const side = Math.abs(dx) > Math.abs(dz)
    ? (dx >= 0 ? 'e' : 'w')
    : (dz >= 0 ? 's' : 'n');
  const axis = side === 'e' || side === 'w' ? 0 : 2;
  const tangentAxis = axis === 0 ? 2 : 0;
  const envelope = visibility.roomEnvelopeM ?? visibility.targetEnvelopeM ?? [4.5, 4.5];
  const normalSpan = Math.max(0.01, finiteNumber(axis === 0 ? envelope[0] : envelope[1], 4.5));
  const tangentSpan = Math.max(0.01, finiteNumber(axis === 0 ? envelope[1] : envelope[0], 4.5));
  const sign = side === 'e' || side === 's' ? 1 : -1;
  const normalCenter = finiteNumber(anchor?.[axis]);
  const tangentCenter = finiteNumber(anchor?.[tangentAxis]);
  return {
    roomId,
    targetId,
    side,
    floor: requestedFloorForShot(shot),
    axis,
    tangentAxis,
    plane: normalCenter + sign * normalSpan / 2,
    normalThicknessM: 0.15,
    tangentMin: tangentCenter - tangentSpan / 2 - 0.35,
    tangentMax: tangentCenter + tangentSpan / 2 + 0.35,
  };
}

export function wallBoundsMatchCutaway(bounds, cutaway) {
  if (!cutaway || !Array.isArray(bounds?.min) || !Array.isArray(bounds?.max)) return false;
  const normalMin = finiteNumber(bounds.min[cutaway.axis]);
  const normalMax = finiteNumber(bounds.max[cutaway.axis]);
  const normalThickness = normalMax - normalMin;
  // A wall on the adjacent side may touch the cut plane at its endpoint but
  // spans the room along this axis. Only remove walls whose thin dimension is
  // normal to the selected plane.
  if (normalThickness > Math.max(0.5, finiteNumber(cutaway.normalThicknessM, 0.15) * 3)) return false;
  const normalCenter = (normalMin + normalMax) / 2;
  const normalTolerance = Math.max(
    0.75,
    (normalThickness + finiteNumber(cutaway.normalThicknessM, 0.15)) / 2 + 0.05,
  );
  const tangentMin = finiteNumber(bounds.min[cutaway.tangentAxis]);
  const tangentMax = finiteNumber(bounds.max[cutaway.tangentAxis]);
  const tangentOverlap = Math.min(tangentMax, cutaway.tangentMax) - Math.max(tangentMin, cutaway.tangentMin);
  return Math.abs(normalCenter - cutaway.plane) <= normalTolerance && tangentOverlap > 0.02;
}

/** True only for geometry intentionally removed by a compiled camera shot. */
export function primitiveHiddenForShotPolicy(primitive, shot, { cutaway = null, bounds = null } = {}) {
  const visibility = shotVisibility(shot);
  if (!visibility) return false;
  const requestedFloor = requestedFloorForShot(shot);
  const code = primitive.entityCode;
  const role = primitive.role;
  if (visibility.interior && Number.isFinite(primitive.floor) && primitive.floor > requestedFloor) return true;
  if (visibility.hideCeiling && (code === 'cov' || code === 'clg' || role === 'ceiling')) return true;
  if (visibility.hideCeiling && role === 'floor' && primitive.floor === requestedFloor + 1) return true;
  if (visibility.hideRoof && (code === 'rf' || role === 'roof')) return true;
  if (visibility.hideOccludingNearWalls && role === 'wall') {
    if (primitive.floor != null && primitive.floor !== requestedFloor) return false;
    // When the shot targets a specific room, only remove walls owned by that
    // room (or walls without ownership metadata). Adjacent-room coplanar walls
    // must stay so neighboring geometry remains readable.
    if (cutaway?.roomId) {
      const hasOwnership =
        primitive.roomId != null
        || Array.isArray(primitive.roomIds)
        || Array.isArray(primitive.wallOwners);
      const belongs =
        primitive.roomId === cutaway.roomId
        || primitive.roomIds?.includes(cutaway.roomId)
        || primitive.wallOwners?.some(({ roomId }) => roomId === cutaway.roomId);
      if (hasOwnership && !belongs) return false;
    }
    return wallBoundsMatchCutaway(bounds, cutaway);
  }
  return false;
}
