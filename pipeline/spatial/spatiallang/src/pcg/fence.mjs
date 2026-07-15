/**
 * Deterministic, meter-based fence assembly planner.
 *
 * Controls are consumed in authored order.  Each returned primitive belongs to
 * one semantic root (`entityId === assemblyId`), allowing the compiler and
 * renderer to expose one selectable/labelled fence while retaining continuous
 * posts and rails.
 */

export const FENCE_ASSEMBLY_FORMAT = 'spatiallang-fence-assembly';
export const FENCE_MAX_POST_SPACING_M = 2;
export const FENCE_DEFAULT_HEIGHT_M = 1.2;
export const FENCE_DEFAULT_POST_SIZE_M = 0.1;
export const FENCE_DEFAULT_RAIL_HEIGHT_M = 0.08;
export const FENCE_DEFAULT_THICKNESS_M = 0.08;
/** Hard cap on sampled posts so pathological control lengths cannot explode. */
export const FENCE_MAX_POSTS = 4096;

const EPSILON = 1e-9;

function finitePoint(point, index) {
  if (!Array.isArray(point) || point.length !== 3 || point.some((value) => !Number.isFinite(Number(value)))) {
    throw new TypeError('Fence control ' + index + ' must contain three finite meter coordinates');
  }
  return point.map(Number);
}
function distance(left, right) {
  return Math.hypot(right[0] - left[0], right[1] - left[1], right[2] - left[2]);
}

function samePoint(left, right) {
  return distance(left, right) <= EPSILON;
}

function normalizeControls(controls, closed) {
  if (!Array.isArray(controls)) throw new TypeError('Fence controls must be an array');
  const points = [];
  controls.forEach((control, index) => {
    const point = finitePoint(control, index);
    if (!points.length || !samePoint(points.at(-1), point)) points.push(point);
  });
  let resolvedClosed = Boolean(closed);
  if (points.length > 1 && samePoint(points[0], points.at(-1))) {
    points.pop();
    resolvedClosed = true;
  }
  const minimum = resolvedClosed ? 3 : 2;
  if (points.length < minimum) {
    throw new RangeError('Fence requires at least ' + minimum + ' distinct controls');
  }
  return { points, closed: resolvedClosed };
}

function interpolate(left, right, t) {
  return [
    left[0] + (right[0] - left[0]) * t,
    left[1] + (right[1] - left[1]) * t,
    left[2] + (right[2] - left[2]) * t,
  ];
}

function pad(value, width = 3) {
  return String(value).padStart(width, '0');
}

function rotationMatrix([yawDeg = 0, pitchDeg = 0, rollDeg = 0]) {
  const radians = Math.PI / 180;
  const y = yawDeg * radians;
  const x = pitchDeg * radians;
  const z = -rollDeg * radians;
  const cy = Math.cos(y);
  const sy = Math.sin(y);
  const cx = Math.cos(x);
  const sx = Math.sin(x);
  const cz = Math.cos(z);
  const sz = Math.sin(z);
  // Renderer convention: Ry(yaw) * Rx(pitch) * Rz(-roll).
  return [
    [cy * cz + sy * sx * sz, -cy * sz + sy * sx * cz, sy * cx],
    [cx * sz, cx * cz, -sx],
    [-sy * cz + cy * sx * sz, sy * sz + cy * sx * cz, cy * cx],
  ];
}

/** Axis-aligned world bounds of one oriented fence primitive. */
export function fencePartBounds(part) {
  const matrix = rotationMatrix(part.rotation ?? [0, 0, 0]);
  const half = part.size.map((value) => value / 2);
  const extent = [0, 1, 2].map((row) =>
    Math.abs(matrix[row][0]) * half[0] +
    Math.abs(matrix[row][1]) * half[1] +
    Math.abs(matrix[row][2]) * half[2],
  );
  return {
    min: part.position.map((value, axis) => value - extent[axis]),
    max: part.position.map((value, axis) => value + extent[axis]),
  };
}

function assemblyBounds(parts) {
  const min = [Infinity, Infinity, Infinity];
  const max = [-Infinity, -Infinity, -Infinity];
  for (const part of parts) {
    const bounds = fencePartBounds(part);
    for (let axis = 0; axis < 3; axis += 1) {
      min[axis] = Math.min(min[axis], bounds.min[axis]);
      max[axis] = Math.max(max[axis], bounds.max[axis]);
    }
  }
  return {
    min,
    max,
    size: max.map((value, axis) => value - min[axis]),
    center: max.map((value, axis) => (value + min[axis]) / 2),
  };
}

function validatePositive(value, label) {
  const number = Number(value);
  if (!Number.isFinite(number) || number <= 0) throw new RangeError(label + ' must be a positive meter value');
  return number;
}

/**
 * @param {object} options
 * @param {string} options.assemblyId stable semantic root ID
 * @param {number[][]} options.controls ordered world-space meter coordinates
 * @param {boolean} [options.closed=false] connect final control to first
 * @param {number} [options.maxPostSpacingM=2] clamped to the 2 m contract
 * @param {number} [options.heightM=1.2]
 * @param {number} [options.postSizeM=0.1]
 * @param {number} [options.railHeightM=0.08]
 * @param {number} [options.thicknessM=0.08]
 */
export function planFenceAssembly({
  assemblyId,
  controls,
  closed = false,
  maxPostSpacingM = FENCE_MAX_POST_SPACING_M,
  heightM = FENCE_DEFAULT_HEIGHT_M,
  postSizeM = FENCE_DEFAULT_POST_SIZE_M,
  railHeightM = FENCE_DEFAULT_RAIL_HEIGHT_M,
  thicknessM = FENCE_DEFAULT_THICKNESS_M,
} = {}) {
  // Match SpatialLang ENTITY_ID (parser.mjs): segments allow underscores/hyphens.
  if (
    typeof assemblyId !== 'string' ||
    !/^[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)*$/u.test(assemblyId)
  ) {
    throw new TypeError('Fence assemblyId must be a stable lowercase identifier');
  }
  const normalized = normalizeControls(controls, closed);
  const height = validatePositive(heightM, 'Fence height');
  const postSize = Math.min(validatePositive(postSizeM, 'Fence post size'), height);
  const railHeight = Math.min(validatePositive(railHeightM, 'Fence rail height'), height / 3);
  const thickness = validatePositive(thicknessM, 'Fence thickness');
  const requestedSpacing = validatePositive(maxPostSpacingM, 'Fence post spacing');
  const spacingLimit = Math.min(FENCE_MAX_POST_SPACING_M, requestedSpacing);

  const controlSegments = [];
  const segmentCount = normalized.closed ? normalized.points.length : normalized.points.length - 1;
  let totalLengthM = 0;
  let totalSubdivisions = 0;
  for (let index = 0; index < segmentCount; index += 1) {
    const from = normalized.points[index];
    const to = normalized.points[(index + 1) % normalized.points.length];
    const lengthM = distance(from, to);
    if (!Number.isFinite(lengthM)) {
      throw new RangeError('Fence segment length must be finite');
    }
    if (lengthM <= EPSILON) continue;
    const subdivisions = Math.max(1, Math.ceil(lengthM / spacingLimit));
    if (!Number.isFinite(subdivisions) || subdivisions > FENCE_MAX_POSTS) {
      throw new RangeError('Fence segment requires too many posts; reduce path length or increase spacing');
    }
    totalSubdivisions += subdivisions;
    if (totalSubdivisions > FENCE_MAX_POSTS) {
      throw new RangeError('Fence assembly exceeds maximum post budget of ' + FENCE_MAX_POSTS);
    }
    controlSegments.push({ index, from, to, lengthM, subdivisions });
    totalLengthM += lengthM;
  }
  if (!controlSegments.length) throw new RangeError('Fence controls do not describe a nonzero path');
  if (!Number.isFinite(totalLengthM)) throw new RangeError('Fence total length must be finite');

  // Each control join is produced exactly once.  The repeated closing endpoint
  // is intentionally omitted and rails close back to post zero.
  const sampled = [[...controlSegments[0].from]];
  for (let segmentIndex = 0; segmentIndex < controlSegments.length; segmentIndex += 1) {
    const segment = controlSegments[segmentIndex];
    for (let step = 1; step <= segment.subdivisions; step += 1) {
      const isClosingEndpoint =
        normalized.closed &&
        segmentIndex === controlSegments.length - 1 &&
        step === segment.subdivisions;
      if (!isClosingEndpoint) {
        if (sampled.length >= FENCE_MAX_POSTS) {
          throw new RangeError('Fence assembly exceeds maximum post budget of ' + FENCE_MAX_POSTS);
        }
        sampled.push(interpolate(segment.from, segment.to, step / segment.subdivisions));
      }
    }
  }

  const posts = sampled.map((base, index) => ({
    id: assemblyId + '.post' + pad(index + 1),
    entityId: assemblyId,
    semanticId: 'mesh.architecture.fence',
    role: 'fence-post',
    shape: 'box',
    size: [postSize, height, postSize],
    position: [base[0], base[1] + height / 2, base[2]],
    rotation: [0, 0, 0],
    materialRole: 'post',
    routeIndex: index,
  }));

  const rails = [];
  const spans = [];
  const sampledSpanCount = normalized.closed ? sampled.length : sampled.length - 1;
  const railLevels = [height * 0.35, height * 0.75];
  let maximumActualSpacingM = 0;
  for (let index = 0; index < sampledSpanCount; index += 1) {
    const from = sampled[index];
    const to = sampled[(index + 1) % sampled.length];
    const dx = to[0] - from[0];
    const dy = to[1] - from[1];
    const dz = to[2] - from[2];
    const horizontal = Math.hypot(dx, dz);
    const spanM = Math.hypot(horizontal, dy);
    maximumActualSpacingM = Math.max(maximumActualSpacingM, spanM);
    const yaw = (Math.atan2(dx, dz) * 180) / Math.PI;
    const pitch = (-Math.atan2(dy, horizontal) * 180) / Math.PI;
    const midpoint = [(from[0] + to[0]) / 2, (from[1] + to[1]) / 2, (from[2] + to[2]) / 2];
    const span = {
      index,
      fromPostId: posts[index].id,
      toPostId: posts[(index + 1) % posts.length].id,
      from: [...from],
      to: [...to],
      lengthM: spanM,
      yaw,
      pitch,
    };
    spans.push(span);
    railLevels.forEach((level, levelIndex) => {
      rails.push({
        id: assemblyId + '.rail' + pad(index + 1) + (levelIndex === 0 ? '.low' : '.high'),
        entityId: assemblyId,
        semanticId: 'mesh.architecture.fence',
        role: 'fence-rail',
        shape: 'box',
        size: [thickness, railHeight, spanM],
        position: [midpoint[0], midpoint[1] + level, midpoint[2]],
        rotation: [yaw, pitch, 0],
        materialRole: 'rail',
        spanIndex: index,
        level: levelIndex === 0 ? 'low' : 'high',
      });
    });
  }

  const parts = [...posts, ...rails];
  const bounds = assemblyBounds(parts);
  const expectedPostCount = controlSegments.reduce((sum, segment) => sum + segment.subdivisions, 0) + (normalized.closed ? 0 : 1);
  const assertions = {
    withinSpacing: maximumActualSpacingM <= spacingLimit + EPSILON && spacingLimit <= FENCE_MAX_POST_SPACING_M,
    dedupedJoins: posts.length === expectedPostCount,
    continuousRails: spans.length === (normalized.closed ? posts.length : posts.length - 1),
    oneSemanticRoot: parts.every((part) => part.entityId === assemblyId),
    finiteBounds: [...bounds.min, ...bounds.max].every(Number.isFinite),
  };
  assertions.passed = Object.values(assertions).every(Boolean);

  return {
    format: FENCE_ASSEMBLY_FORMAT,
    formatVersion: '0.1.0',
    assemblyId,
    semanticId: 'mesh.architecture.fence',
    role: 'fence-assembly',
    closed: normalized.closed,
    controls: normalized.points.map((point) => [...point]),
    totalLengthM,
    spacingLimitM: spacingLimit,
    maximumActualSpacingM,
    heightM: height,
    posts,
    rails,
    spans,
    parts,
    bounds,
    assertions,
  };
}
