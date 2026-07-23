/**
 * Shared spatial measurement contract.
 *
 * SpatialLang source sizes use wire order [width, depth, height]. Once decoded,
 * every runtime size uses world-axis order [width, height, depth] == [x, y, z].
 * One runtime/Scene IR unit is exactly one SI meter.
 */

export const SCENE_LINEAR_UNIT = 'm';
export const METERS_PER_SCENE_UNIT = 1;
export const POSITION_AXIS_ORDER = Object.freeze(['x', 'y', 'z']);
export const INTERNAL_SIZE_AXIS_ORDER = Object.freeze(['width', 'height', 'depth']);
export const WIRE_SIZE_AXIS_ORDER = Object.freeze(['width', 'depth', 'height']);
export const ENTITY_POSITION_ANCHOR = 'base-center';
export const PRIMITIVE_POSITION_ANCHOR = 'geometric-center';

const DEG = Math.PI / 180;

function isFiniteNumber(value) {
  return typeof value === 'number' && Number.isFinite(value);
}

export function isFiniteVector3(value) {
  return Array.isArray(value) && value.length === 3 && value.every(isFiniteNumber);
}

export function isPositiveSize3(value) {
  return isFiniteVector3(value) && value.every((component) => component > 0);
}

function assertPositiveSize3(value, label) {
  if (!isPositiveSize3(value)) {
    throw new TypeError(`${label} must be three finite positive meter values`);
  }
}

/** Convert source/wire [width, depth, height] into runtime [width, height, depth]. */
export function wireSizeToInternal(size) {
  assertPositiveSize3(size, 'wire size');
  return [size[0], size[2], size[1]];
}

/** Convert runtime [width, height, depth] back into source/wire order. */
export function internalSizeToWire(size) {
  assertPositiveSize3(size, 'internal size');
  return [size[0], size[2], size[1]];
}

/** Resolve a bottom/base-center entity anchor to a geometric primitive center. */
export function primitiveCenterFromBase(basePosition, internalSize) {
  if (!isFiniteVector3(basePosition)) throw new TypeError('base position must be three finite meter values');
  assertPositiveSize3(internalSize, 'internal size');
  return [basePosition[0], basePosition[1] + internalSize[1] / 2, basePosition[2]];
}

/** Recover the bottom/base-center anchor from a geometric primitive center. */
export function baseCenterFromPrimitive(primitivePosition, internalSize) {
  if (!isFiniteVector3(primitivePosition)) throw new TypeError('primitive position must be three finite meter values');
  assertPositiveSize3(internalSize, 'internal size');
  return [primitivePosition[0], primitivePosition[1] - internalSize[1] / 2, primitivePosition[2]];
}

/** Fresh additive Scene IR metadata so callers cannot mutate shared constants. */
export function sceneMeasurementMetadata() {
  return {
    units: SCENE_LINEAR_UNIT,
    metersPerUnit: METERS_PER_SCENE_UNIT,
    positionAxisOrder: [...POSITION_AXIS_ORDER],
    sizeAxisOrder: [...INTERNAL_SIZE_AXIS_ORDER],
    wireSizeAxisOrder: [...WIRE_SIZE_AXIS_ORDER],
    entityPositionAnchor: ENTITY_POSITION_ANCHOR,
    primitivePositionAnchor: PRIMITIVE_POSITION_ANCHOR,
  };
}

function matrixMultiply3(left, right) {
  return left.map((row, rowIndex) =>
    right[0].map((_, columnIndex) =>
      row.reduce((sum, value, innerIndex) => sum + value * right[innerIndex][columnIndex], 0),
    ),
  );
}

/**
 * Rotation matrix matching the renderer's normative order:
 * yaw (+Y), then pitch (+X), then roll (-Z), all authored in degrees.
 */
export function rotationMatrix(rotation = [0, 0, 0]) {
  const yaw = (isFiniteNumber(rotation?.[0]) ? rotation[0] : 0) * DEG;
  const pitch = (isFiniteNumber(rotation?.[1]) ? rotation[1] : 0) * DEG;
  const roll = -(isFiniteNumber(rotation?.[2]) ? rotation[2] : 0) * DEG;

  const cy = Math.cos(yaw);
  const sy = Math.sin(yaw);
  const cp = Math.cos(pitch);
  const sp = Math.sin(pitch);
  const cr = Math.cos(roll);
  const sr = Math.sin(roll);

  const yawMatrix = [
    [cy, 0, sy],
    [0, 1, 0],
    [-sy, 0, cy],
  ];
  const pitchMatrix = [
    [1, 0, 0],
    [0, cp, -sp],
    [0, sp, cp],
  ];
  const rollMatrix = [
    [cr, -sr, 0],
    [sr, cr, 0],
    [0, 0, 1],
  ];
  return matrixMultiply3(matrixMultiply3(yawMatrix, pitchMatrix), rollMatrix);
}

/**
 * Full local extents in runtime axis order. Explicit size is authoritative for
 * every shape, allowing non-uniform round primitives to retain their envelope.
 * Legacy radius/height fields remain supported when size is absent.
 */
export function primitiveLocalSize(primitive = {}) {
  if (isPositiveSize3(primitive.size)) return [...primitive.size];
  if (primitive.shape === 'sphere') {
    const radius = isFiniteNumber(primitive.radius) && primitive.radius > 0 ? primitive.radius : 0.5;
    return [radius * 2, radius * 2, radius * 2];
  }
  if (primitive.shape === 'cylinder' || primitive.shape === 'cone') {
    const radius = isFiniteNumber(primitive.radius) && primitive.radius > 0 ? primitive.radius : 0.5;
    const height = isFiniteNumber(primitive.height) && primitive.height > 0 ? primitive.height : 1;
    return [radius * 2, height, radius * 2];
  }
  return [1, 1, 1];
}

/**
 * Rotation-aware world AABB for a primitive. Explicit size is already the
 * final meter envelope. Legacy radius/height-only shapes apply scale on local
 * axes, followed by the renderer's yaw/pitch/roll transform.
 */
export function primitiveBounds(primitive = {}) {
  const center = isFiniteVector3(primitive.position) ? [...primitive.position] : [0, 0, 0];
  const hasAuthoritativeSize = isPositiveSize3(primitive.size);
  const localSize = primitiveLocalSize(primitive);
  // Full size is the final meter envelope. Scale remains a legacy geometry
  // transform for radius/height-only primitives and must not double-apply.
  const scale = !hasAuthoritativeSize && isFiniteVector3(primitive.scale)
    ? primitive.scale.map(Math.abs)
    : [1, 1, 1];
  const localHalf = localSize.map((component, index) => (component * scale[index]) / 2);
  const matrix = rotationMatrix(primitive.rotation);
  const halfSize = matrix.map((row) =>
    row.reduce((sum, component, index) => sum + Math.abs(component) * localHalf[index], 0),
  );
  const min = center.map((component, index) => component - halfSize[index]);
  const max = center.map((component, index) => component + halfSize[index]);
  const size = halfSize.map((component) => component * 2);

  return {
    id: primitive.entityId ?? primitive.id,
    min,
    max,
    center,
    size,
    halfSize,
    units: SCENE_LINEAR_UNIT,
    opacity: primitive.opacity ?? 1,
    wireframe: Boolean(primitive.wireframe),
  };
}

/** Aggregate visible primitive world bounds into an exact meter summary. */
export function summarizePrimitiveBounds(primitives = [], options = {}) {
  const visibleOnly = options.visibleOnly !== false;
  const measured = (Array.isArray(primitives) ? primitives : [])
    .filter((primitive) => !visibleOnly || primitive?.visible !== false)
    .map(primitiveBounds);

  if (!measured.length) {
    return {
      units: SCENE_LINEAR_UNIT,
      metersPerUnit: METERS_PER_SCENE_UNIT,
      empty: true,
      primitiveCount: 0,
      min: null,
      max: null,
      center: null,
      size: [0, 0, 0],
      diagonalM: 0,
      horizontalDiagonalM: 0,
      radiusM: 0,
    };
  }

  const min = [0, 1, 2].map((axis) => Math.min(...measured.map((bounds) => bounds.min[axis])));
  const max = [0, 1, 2].map((axis) => Math.max(...measured.map((bounds) => bounds.max[axis])));
  const size = max.map((component, axis) => component - min[axis]);
  const center = max.map((component, axis) => (component + min[axis]) / 2);
  const diagonalM = Math.hypot(...size);

  return {
    units: SCENE_LINEAR_UNIT,
    metersPerUnit: METERS_PER_SCENE_UNIT,
    empty: false,
    primitiveCount: measured.length,
    min,
    max,
    center,
    size,
    diagonalM,
    horizontalDiagonalM: Math.hypot(size[0], size[2]),
    radiusM: diagonalM / 2,
  };
}

export function summarizeSceneMeasurements(scene = {}) {
  return {
    ...sceneMeasurementMetadata(),
    bounds: summarizePrimitiveBounds(scene.primitives),
  };
}

function arraysEqual(left, right) {
  return Array.isArray(left) && left.length === right.length && left.every((value, index) => value === right[index]);
}

export function validateSceneMeasurementMetadata(scene = {}) {
  const issues = [];
  if (scene.units !== SCENE_LINEAR_UNIT) issues.push('units');
  if (scene.metersPerUnit !== METERS_PER_SCENE_UNIT) issues.push('metersPerUnit');
  if (!arraysEqual(scene.positionAxisOrder, POSITION_AXIS_ORDER)) issues.push('positionAxisOrder');
  if (!arraysEqual(scene.sizeAxisOrder, INTERNAL_SIZE_AXIS_ORDER)) issues.push('sizeAxisOrder');
  if (!arraysEqual(scene.wireSizeAxisOrder, WIRE_SIZE_AXIS_ORDER)) issues.push('wireSizeAxisOrder');
  if (scene.entityPositionAnchor !== ENTITY_POSITION_ANCHOR) issues.push('entityPositionAnchor');
  if (scene.primitivePositionAnchor !== PRIMITIVE_POSITION_ANCHOR) issues.push('primitivePositionAnchor');
  return issues;
}

export function validatePrimitiveMeasurement(primitive, index = 0) {
  const prefix = `primitives[${index}]`;
  const issues = [];
  if (!primitive || typeof primitive !== 'object') return [`${prefix}.object`];
  if (!isFiniteVector3(primitive.position)) issues.push(`${prefix}.position`);
  if (primitive.rotation != null && !isFiniteVector3(primitive.rotation)) issues.push(`${prefix}.rotation`);
  if (primitive.scale != null && !isPositiveSize3(primitive.scale)) issues.push(`${prefix}.scale`);

  if (primitive.size != null) {
    if (!isPositiveSize3(primitive.size)) issues.push(`${prefix}.size`);
  } else if (primitive.shape === 'sphere') {
    if (!isFiniteNumber(primitive.radius) || primitive.radius <= 0) issues.push(`${prefix}.radius`);
  } else if (primitive.shape === 'cylinder' || primitive.shape === 'cone') {
    if (!isFiniteNumber(primitive.radius) || primitive.radius <= 0) issues.push(`${prefix}.radius`);
    if (!isFiniteNumber(primitive.height) || primitive.height <= 0) issues.push(`${prefix}.height`);
  } else {
    issues.push(`${prefix}.size`);
  }
  return issues;
}

/** Validate all metric-bearing Scene IR fields without requiring a JSON schema. */
export function validateSceneMeasurements(scene = {}) {
  const issues = validateSceneMeasurementMetadata(scene);
  if (Array.isArray(scene.primitives)) {
    scene.primitives.forEach((primitive, index) => issues.push(...validatePrimitiveMeasurement(primitive, index)));
  }
  if (scene.anchorPositions && typeof scene.anchorPositions === 'object') {
    for (const [id, position] of Object.entries(scene.anchorPositions)) {
      if (!isFiniteVector3(position)) issues.push(`anchorPositions.${id}`);
    }
  }
  if (Array.isArray(scene.cameras)) {
    scene.cameras.forEach((camera, index) => {
      if (camera?.eye != null && !isFiniteVector3(camera.eye)) issues.push(`cameras[${index}].eye`);
      if (camera?.look != null && !isFiniteVector3(camera.look)) issues.push(`cameras[${index}].look`);
      if (camera?.fov != null && (!isFiniteNumber(camera.fov) || camera.fov <= 0 || camera.fov >= 180)) {
        issues.push(`cameras[${index}].fov`);
      }
    });
  }
  return { ok: issues.length === 0, issues };
}
