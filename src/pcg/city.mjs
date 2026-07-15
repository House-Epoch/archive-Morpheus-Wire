/**
 * Deterministic settlement planner.
 *
 * The planner is deliberately layered: streets are solved first, parcels and
 * population-sensitive buildings front those streets, and independent seed
 * streams add infrastructure and natural context. The compiler remains the
 * owner of entity materialization.
 */

import { deriveSeed, seeded } from './prng.mjs';

export const CITY_CONTEXT_EXTENT_M = 1609.344;
export const CITY_BASE_SPACING = 5;
export const CITY_MIN_GAP = 2.5;
export const CITY_COORDINATE_GRID_M = 0.25;

const ROAD_TIER_ORDER = Object.freeze(['lane', 'local', 'collector', 'arterial', 'urban', 'metro']);
const ROAD_WIDTH_M = Object.freeze({
  lane: 4,
  local: 6,
  collector: 8,
  arterial: 10,
  urban: 12,
  metro: 14,
});

// Secondary district massing is deliberately capped.  It makes a dense
// regional overview read as a city without turning the bounded preview stock
// into a literal census or consuming the low-RAM scene budget.
export const CITY_MAX_DISTRICT_FILL = 72;
const MORPHOLOGIES = Object.freeze(['rural', 'suburban', 'urban']);

/**
 * Normative v3.8 settlement population curve.
 *
 * Counts are bounded preview stock rather than a literal census. Spatial
 * extent, vacant land, road hierarchy, and building form are solved separately.
 */
export const POP_TO_STOCK_CURVE = Object.freeze([
  Object.freeze({ pop: 50, hs: 4, sy: 0, pz: 0, dn: 2, lotM: 32, roadTier: 'lane' }),
  Object.freeze({ pop: 200, hs: 8, sy: 0, pz: 1, dn: 3, lotM: 28, roadTier: 'local' }),
  Object.freeze({ pop: 5_000, hs: 32, sy: 0, pz: 2, dn: 6, lotM: 20, roadTier: 'collector' }),
  Object.freeze({ pop: 50_000, hs: 48, sy: 4, pz: 4, dn: 9, lotM: 14, roadTier: 'arterial' }),
  Object.freeze({ pop: 500_000, hs: 56, sy: 16, pz: 6, dn: 14, lotM: 10, roadTier: 'urban' }),
  Object.freeze({ pop: 5_000_000, hs: 64, sy: 28, pz: 8, dn: 18, lotM: 8, roadTier: 'metro' }),
]);

function clamp(value, minimum, maximum) {
  return Math.max(minimum, Math.min(maximum, value));
}

function quantize(value, step = CITY_COORDINATE_GRID_M) {
  return Math.round(Number(value) / step) * step;
}

function rounded(value, places = 6) {
  const scale = 10 ** places;
  return Math.round(Number(value) * scale) / scale;
}

function interpolateInteger(left, right, population, key) {
  const span = right.pop - left.pop;
  if (span <= 0) return left[key];
  const offset = population - left.pop;
  return left[key] + Math.floor(((right[key] - left[key]) * offset + Math.floor(span / 2)) / span);
}

/** Derive bounded preview stock from settlement population. */
export function deriveSettlementStock(population, overrides = {}) {
  const pop = Number(population);
  if (!Number.isSafeInteger(pop) || pop < 1 || pop > 100_000_000) {
    const error = new Error('R settlement argument pop is out of range');
    error.code = 'MCG310';
    throw error;
  }
  let left = POP_TO_STOCK_CURVE[0];
  let right = POP_TO_STOCK_CURVE.at(-1);
  if (pop <= left.pop) right = left;
  else if (pop >= right.pop) left = right;
  else {
    for (let index = 1; index < POP_TO_STOCK_CURVE.length; index += 1) {
      if (pop <= POP_TO_STOCK_CURVE[index].pop) {
        left = POP_TO_STOCK_CURVE[index - 1];
        right = POP_TO_STOCK_CURVE[index];
        break;
      }
    }
  }
  const value = (key) => (left === right ? left[key] : interpolateInteger(left, right, pop, key));
  const derived = {
    pop,
    hs: value('hs'),
    sy: value('sy'),
    pz: value('pz'),
    dn: value('dn'),
    lotM: value('lotM'),
    roadTier: left === right || pop - left.pop < right.pop - pop ? left.roadTier : right.roadTier,
  };
  for (const key of ['hs', 'sy', 'pz', 'dn']) {
    if (overrides[key] !== undefined && overrides[key] !== null) derived[key] = Number(overrides[key]);
  }
  return Object.freeze(derived);
}

function integerArg(args, key, fallback, maximum = 100) {
  const value = args?.[key];
  if (value === undefined || value === null || value === 'auto') return fallback;
  const number = Number(value);
  if (!Number.isSafeInteger(number) || number < 0 || number > maximum) {
    const error = new Error('R city argument ' + key + ' is out of range');
    error.code = 'MCG310';
    throw error;
  }
  return number;
}

function tierIndex(tier) {
  return Math.max(0, ROAD_TIER_ORDER.indexOf(tier));
}

function lowerTier(tier) {
  return ROAD_TIER_ORDER[Math.max(0, tierIndex(tier) - 1)];
}

function inferredRoadTier(density) {
  if (density >= 17) return 'metro';
  if (density >= 13) return 'urban';
  if (density >= 9) return 'arterial';
  if (density >= 5) return 'collector';
  if (density >= 2) return 'local';
  return 'lane';
}

// Population gives the settlement its baseline stock; an explicit density
// modifier must also change its land-use intensity, lot size, and capacity.
// Keep this adjustment bounded so an authored density remains a control, not a
// request for an unbounded census preview.
function densityAdjustedRoadTier(populationTier, densityDelta) {
  const shift = clamp(Math.trunc(densityDelta / 4), -2, 2);
  return ROAD_TIER_ORDER[clamp(tierIndex(populationTier) + shift, 0, ROAD_TIER_ORDER.length - 1)];
}

function densityAdjustedStock(populationStock, args, density) {
  const densityDelta = density - populationStock.dn;
  const intensityScale = clamp(1 + densityDelta * 0.015, 0.65, 1.35);
  const towerScale = clamp(1 + densityDelta * 0.025, 0.45, 1.55);
  const towerShift = populationStock.pop >= 1_000 ? Math.trunc(densityDelta / 5) : 0;
  const plazaScale = clamp(1 + densityDelta * 0.01, 0.75, 1.25);
  const fallback = {
    hs: clamp(Math.round(populationStock.hs * intensityScale), 0, 80),
    sy: clamp(Math.round(populationStock.sy * towerScale) + towerShift, 0, 40),
    pz: clamp(Math.round(populationStock.pz * plazaScale), 0, 12),
  };
  return {
    hs: integerArg(args, 'hs', fallback.hs, 80),
    sy: integerArg(args, 'sy', fallback.sy, 40),
    pz: integerArg(args, 'pz', fallback.pz, 12),
    roadTier: densityAdjustedRoadTier(populationStock.roadTier, densityDelta),
    lotM: quantize(clamp(populationStock.lotM - densityDelta * 1.25, 8, 42), 1),
  };
}

function inferredMorphology(density) {
  if (density <= 3) return 'rural';
  if (density <= 8) return 'suburban';
  return 'urban';
}

function morphologyArg(args, density) {
  const value = args?.morph;
  if (value === undefined || value === null || value === 'auto') return inferredMorphology(density);
  const morphology = String(value);
  if (MORPHOLOGIES.includes(morphology)) return morphology;
  const error = new Error('R city argument morph is out of range');
  error.code = 'MCG310';
  throw error;
}

function defaultFillLevel(density) {
  // Rural and ordinary suburban settlements stay deliberately sparse.  A
  // high-density default gets enough broad, low-detail fabric for the skyline
  // and street hierarchy to remain legible in overview snapshots.
  if (density >= 15) return 2;
  if (density >= 9) return 1;
  return 0;
}

function districtFillTarget(fillLevel, density, morphology) {
  if (fillLevel <= 0) return 0;
  const densityBase = density <= 3
    ? 4
    : density <= 8
      ? 10
      : density <= 12
        ? 18
        : density <= 16
          ? 28
          : 36;
  const morphologyMultiplier = morphology === 'rural' ? 0.62 : morphology === 'suburban' ? 0.82 : 1;
  const levelMultiplier = fillLevel === 1 ? 1 : fillLevel === 2 ? 1.55 : 2.05;
  const levelAllowance = fillLevel === 1 ? 0 : fillLevel === 2 ? 4 : 8;
  return clamp(
    Math.round(densityBase * morphologyMultiplier * levelMultiplier + levelAllowance),
    0,
    CITY_MAX_DISTRICT_FILL,
  );
}

function pointKey(point) {
  return quantize(point[0]) + ',' + quantize(point[1]);
}

function pointToSegmentDistance(x, z, start, end) {
  const dx = end[0] - start[0];
  const dz = end[1] - start[1];
  const denominator = dx * dx + dz * dz;
  if (denominator <= 1e-9) return Math.hypot(x - start[0], z - start[1]);
  const t = clamp(((x - start[0]) * dx + (z - start[1]) * dz) / denominator, 0, 1);
  return Math.hypot(x - (start[0] + dx * t), z - (start[1] + dz * t));
}

function segmentProjection(x, z, road) {
  const dx = road.b[0] - road.a[0];
  const dz = road.b[1] - road.a[1];
  const denominator = dx * dx + dz * dz;
  const t = denominator <= 1e-9
    ? 0
    : clamp(((x - road.a[0]) * dx + (z - road.a[1]) * dz) / denominator, 0, 1);
  return {
    t,
    point: [road.a[0] + dx * t, road.a[1] + dz * t],
    distance: Math.hypot(x - (road.a[0] + dx * t), z - (road.a[1] + dz * t)),
  };
}

function createSeedStreams(seed, ruleId) {
  return Object.freeze({
    roads: deriveSeed(seed, 'settlement', ruleId, 'roads'),
    density: deriveSeed(seed, 'settlement', ruleId, 'density'),
    parcels: deriveSeed(seed, 'settlement', ruleId, 'parcels'),
    buildings: deriveSeed(seed, 'settlement', ruleId, 'buildings'),
    massing: deriveSeed(seed, 'settlement', ruleId, 'massing'),
    districtFill: deriveSeed(seed, 'settlement', ruleId, 'district-fill'),
    infrastructure: deriveSeed(seed, 'settlement', ruleId, 'infrastructure'),
    terrain: deriveSeed(seed, 'settlement', ruleId, 'terrain'),
    vegetation: deriveSeed(seed, 'settlement', ruleId, 'vegetation'),
  });
}

function buildDensityField({ basePosition, density, extentM, seed, massingSeed }) {
  const rng = seeded(seed);
  const count = clamp(2 + Math.floor(density / 5), 2, 6);
  const centers = [{
    id: 'core1',
    x: quantize(basePosition[0] + (rng() - 0.5) * 36),
    z: quantize(basePosition[2] + (rng() - 0.5) * 36),
    radiusM: quantize(150 + density * 12, 1),
    strength: rounded(0.72 + density / 50),
  }];
  for (let index = 1; index < count; index += 1) {
    const angle = rng() * Math.PI * 2;
    const distance = extentM * (0.11 + rng() * 0.19);
    centers.push({
      id: 'core' + (index + 1),
      x: quantize(basePosition[0] + Math.cos(angle) * distance),
      z: quantize(basePosition[2] + Math.sin(angle) * distance),
      radiusM: quantize(105 + density * 8 + rng() * 90, 1),
      strength: rounded(0.42 + rng() * 0.34),
    });
  }
  // A district owns a small set of coherent massing biases.  Individual lots
  // still receive independent jitter below, but nearby structures share a
  // recognizable width/depth/height family rather than reading as cloned
  // random boxes.
  const massingByCore = new Map(centers.map((center) => {
    const profileRng = seeded(deriveSeed(massingSeed ?? seed, 'core-massing', center.id));
    const profile = Object.freeze({
      id: center.id,
      frontageScale: rounded(0.84 + profileRng() * 0.38),
      depthScale: rounded(0.84 + profileRng() * 0.36),
      heightScale: rounded(0.82 + profileRng() * 0.46),
      heightBias: rounded(-0.18 + profileRng() * 0.36),
      towerBias: rounded(0.82 + profileRng() * 0.42),
    });
    return [center.id, profile];
  }));
  const nearestCenter = (x, z) => {
    let best = centers[0];
    let bestDistance = Infinity;
    for (const center of centers) {
      const distanceSquared = (x - center.x) ** 2 + (z - center.z) ** 2;
      if (distanceSquared < bestDistance || (distanceSquared === bestDistance && center.id < best.id)) {
        best = center;
        bestDistance = distanceSquared;
      }
    }
    return best;
  };
  const sample = (x, z) => {
    let value = 0.035 + density / 100;
    for (const center of centers) {
      const distanceSquared = (x - center.x) ** 2 + (z - center.z) ** 2;
      value += center.strength * Math.exp(-distanceSquared / (2 * center.radiusM ** 2));
    }
    return clamp(value, 0, 1);
  };
  const nearestCore = (x, z) => nearestCenter(x, z).id;
  const profileFor = (x, z) => massingByCore.get(nearestCore(x, z));
  return {
    centers: Object.freeze(centers.map((center) => Object.freeze({
      ...center,
      massing: massingByCore.get(center.id),
    }))),
    sample,
    nearestCore,
    profileFor,
  };
}

function disclosureRadius(disclosure) {
  const size = disclosure?.size ?? [10, 5, 10];
  return Math.hypot(Number(size[0] ?? 10), Number(size[2] ?? 10)) / 2;
}

const PROTECTED_ZONE_ROAD_CLEARANCE_M = 3;
const MIN_PROTECTED_ZONE_RADIUS_M = 24;

function zoneCandidateIsClear(zone, disclosures, roads) {
  const disclosureConflict = disclosures.some((item) => {
    const position = item.position ?? zone.center;
    return Math.hypot(position[0] - zone.center[0], position[2] - zone.center[2])
      < Math.max(zone.radiusM[0], zone.radiusM[1]) + disclosureRadius(item) + 20;
  });
  return !disclosureConflict && !roads.some((road) => roadCrossesZone(zone, road));
}

function buildNaturalZones({ root, basePosition, extentM, density, seed, disclosures, roads = [] }) {
  const rng = seeded(seed);
  const zoneCount = density <= 3 ? 6 : density <= 8 ? 5 : 4;
  const zones = [];
  for (let index = 0; index < zoneCount; index += 1) {
    const type = index === 0 || (index > 1 && index % 3 === 0) ? 'barren' : index % 2 === 0 ? 'meadow' : 'greenbelt';
    const initialAngle = (index / zoneCount) * Math.PI * 2 + (rng() - 0.5) * 0.5;
    const radial = extentM * (0.29 + rng() * 0.12);
    const initialRadiusX = quantize(75 + rng() * 115 + (density <= 3 ? 45 : 0), 1);
    const initialRadiusZ = quantize(65 + rng() * 105 + (density <= 3 ? 35 : 0), 1);
    let angle = initialAngle;
    let radiusX = initialRadiusX;
    let radiusZ = initialRadiusZ;
    let accepted = null;
    for (let attempt = 0; attempt < 16; attempt += 1) {
      const x = quantize(basePosition[0] + Math.cos(angle) * radial);
      const z = quantize(basePosition[2] + Math.sin(angle) * radial);
      const candidate = { center: [x, basePosition[1], z], radiusM: [radiusX, radiusZ] };
      if (zoneCandidateIsClear(candidate, disclosures, roads)) {
        accepted = candidate;
        break;
      }
      angle += 0.43;
      // Dense blocks can only preserve a protected pocket between streets.
      // Shrink deterministically rather than allowing a road to cut through it.
      if (attempt > 0 && attempt % 4 === 3) {
        radiusX = quantize(Math.max(density >= 9 ? 42 : 58, radiusX * 0.78), 1);
        radiusZ = quantize(Math.max(density >= 9 ? 42 : 52, radiusZ * 0.78), 1);
      }
    }

    // Do not trade a protected natural area for a road clash. A compact,
    // deterministic reserve search preserves coverage where a broad zone cannot
    // fit; if the network genuinely leaves no corridor-clear pocket, omit the
    // zone rather than emitting invalid protected geometry.
    if (!accepted) {
      const reserveScales = [0.68, 0.52, 0.38, 0.28];
      const reserveRadials = [0.18, 0.28, 0.38, 0.48];
      for (const scale of reserveScales) {
        if (accepted) break;
        const compactRadiusX = quantize(Math.max(MIN_PROTECTED_ZONE_RADIUS_M, initialRadiusX * scale), 1);
        const compactRadiusZ = quantize(Math.max(MIN_PROTECTED_ZONE_RADIUS_M, initialRadiusZ * scale), 1);
        for (let slot = 0; slot < 24; slot += 1) {
          const reserveAngle = initialAngle + (slot * 2.399963229728653) + index * 0.31;
          const reserveRadial = extentM * reserveRadials[(slot + index) % reserveRadials.length];
          const candidate = {
            center: [
              quantize(basePosition[0] + Math.cos(reserveAngle) * reserveRadial),
              basePosition[1],
              quantize(basePosition[2] + Math.sin(reserveAngle) * reserveRadial),
            ],
            radiusM: [compactRadiusX, compactRadiusZ],
          };
          if (!zoneCandidateIsClear(candidate, disclosures, roads)) continue;
          accepted = candidate;
          break;
        }
      }
    }

    if (!accepted) continue;
    zones.push(Object.freeze({
      id: root + '.zone' + (index + 1),
      type,
      center: Object.freeze([...accepted.center]),
      radiusM: Object.freeze([...accepted.radiusM]),
      occupied: false,
      vegetationDensity: type === 'barren' ? 0.02 : type === 'meadow' ? 0.32 : 0.68,
      protected: true,
    }));
  }
  return Object.freeze(zones);
}

function zoneContains(zone, x, z, margin = 0) {
  const rx = Math.max(1, zone.radiusM[0] + margin);
  const rz = Math.max(1, zone.radiusM[1] + margin);
  return ((x - zone.center[0]) / rx) ** 2 + ((z - zone.center[2]) / rz) ** 2 <= 1;
}

function roadCrossesZone(zone, road) {
  // The zone is elliptical, but its enclosing circle gives a conservative
  // corridor test: no road that could intersect the ellipse can pass this
  // check. Unlike segment sampling it cannot miss a narrow diagonal crossing.
  const zoneRadius = Math.max(zone.radiusM[0], zone.radiusM[1]);
  const corridorRadius = (road.width ?? ROAD_WIDTH_M.local) / 2 + PROTECTED_ZONE_ROAD_CLEARANCE_M;
  return pointToSegmentDistance(zone.center[0], zone.center[2], road.a, road.b) < zoneRadius + corridorRadius;
}

function buildRoadNetwork({ root, basePosition, extentM, density, roadTier, morphology, seed, disclosures = [] }) {
  const rng = seeded(seed);
  const segments = [];
  const dedupe = new Set();
  const authoredCenterClearance = disclosures.reduce((largest, disclosure) => {
    const position = disclosure?.position;
    if (!Array.isArray(position)) return largest;
    const distance = Math.hypot(position[0] - basePosition[0], position[2] - basePosition[2]);
    const clearance = disclosureRadius(disclosure) + ROAD_WIDTH_M.local / 2 + 6;
    return distance <= clearance ? Math.max(largest, clearance) : largest;
  }, 0);
  const centerAngle = ((Number(seed) >>> 0) % 360) * Math.PI / 180;
  const centerShift = authoredCenterClearance > 0 ? authoredCenterClearance + 28 : 0;
  const center = [
    quantize(basePosition[0] + Math.cos(centerAngle) * centerShift),
    quantize(basePosition[2] + Math.sin(centerAngle) * centerShift),
  ];
  const half = extentM / 2;
  const bounds = {
    minX: quantize(center[0] - half),
    maxX: quantize(center[0] + half),
    minZ: quantize(center[1] - half),
    maxZ: quantize(center[1] + half),
  };
  const add = (start, end, tier = roadTier, kind = 'street') => {
    const a = [quantize(start[0]), quantize(start[1])];
    const b = [quantize(end[0]), quantize(end[1])];
    const length = Math.hypot(b[0] - a[0], b[1] - a[1]);
    if (length < 6) return;
    const key = [pointKey(a), pointKey(b)].sort().join('|');
    if (dedupe.has(key)) return;
    dedupe.add(key);
    segments.push({ a, b, tier, kind });
  };
  const splitAt = (segment, point) => {
    const index = segments.indexOf(segment);
    if (index < 0) return point;
    const t = segmentProjection(point[0], point[1], segment).t;
    if (t <= 0.015) return segment.a;
    if (t >= 0.985) return segment.b;
    const attachment = [quantize(point[0]), quantize(point[1])];
    const first = { a: segment.a, b: attachment, tier: segment.tier, kind: segment.kind };
    const second = { a: attachment, b: segment.b, tier: segment.tier, kind: segment.kind };
    segments.splice(index, 1, first, second);
    dedupe.add([pointKey(first.a), pointKey(first.b)].sort().join('|'));
    dedupe.add([pointKey(second.a), pointKey(second.b)].sort().join('|'));
    return attachment;
  };

  let pattern;
  if (morphology === 'rural') {
    pattern = 'rural-branching';
    const points = [-1, -0.56, 0, 0.56, 1].map((factor, index) => [
      center[0] + factor * half,
      center[1] + (index === 0 || index === 4 ? 0 : (rng() - 0.5) * 120),
    ]);
    for (let index = 1; index < points.length; index += 1) add(points[index - 1], points[index], roadTier, 'spine');
    for (let index = 1; index <= 3; index += 1) {
      const direction = index % 2 === 0 ? -1 : 1;
      const length = 260 + rng() * 300;
      add(points[index], [points[index][0] + (rng() - 0.5) * 180, points[index][1] + direction * length], lowerTier(roadTier), 'rural-branch');
    }
    add(points[2], [points[2][0] + (rng() - 0.5) * 70, bounds.minZ], lowerTier(roadTier), 'cross-route');
    add(points[2], [points[2][0] + (rng() - 0.5) * 70, bounds.maxZ], lowerTier(roadTier), 'cross-route');
  } else if (morphology === 'suburban') {
    pattern = 'suburban-organic';
    const topology = rng() < 0.5 ? 'branching' : 'loop';
    if (topology === 'loop') {
      const vertexCount = 10 + Math.floor(rng() * 4);
      const radiusX = 215 + density * 10 + rng() * 45;
      const radiusZ = 190 + density * 9 + rng() * 55;
      const phase = (rng() - 0.5) * (Math.PI / vertexCount);
      const ring = [];
      for (let index = 0; index < vertexCount; index += 1) {
        const angle = phase + (index / vertexCount) * Math.PI * 2;
        const radialJitter = 0.9 + rng() * 0.2;
        ring.push([
          center[0] + Math.cos(angle) * radiusX * radialJitter,
          center[1] + Math.sin(angle) * radiusZ * radialJitter,
        ]);
      }
      for (let index = 0; index < ring.length; index += 1) {
        add(ring[index], ring[(index + 1) % ring.length], lowerTier(roadTier), 'neighborhood-loop');
      }
      const connectorOffset = Math.floor(rng() * vertexCount);
      const extremeIndex = (axis, direction) => ring.reduce((best, point, index) => (
        point[axis] * direction > ring[best][axis] * direction ? index : best
      ), 0);
      const anchorIndices = new Set([
        extremeIndex(0, 1),
        extremeIndex(1, 1),
        extremeIndex(0, -1),
        extremeIndex(1, -1),
      ]);
      for (const index of anchorIndices) {
        add(center, ring[index], roadTier, 'collector-spoke');
        const dx = ring[index][0] - center[0];
        const dz = ring[index][1] - center[1];
        const scale = Math.max(Math.abs(dx) / half, Math.abs(dz) / half) || 1;
        add(ring[index], [center[0] + dx / scale, center[1] + dz / scale], roadTier, 'arterial');
      }
      const connectorCount = 1 + Math.floor(rng() * 3);
      for (let offset = 0; offset < connectorCount; offset += 1) {
        const index = (connectorOffset + 1 + offset * 2) % vertexCount;
        add(center, ring[index], lowerTier(roadTier), 'local-connector');
      }
    } else {
      // Distorted arms retain naturally sparse branching without silently
      // reverting every suburban seed to a looped cul-de-sac pattern.
      const phase = (rng() - 0.5) * 0.22;
      for (let arm = 0; arm < 4; arm += 1) {
        const angle = phase + arm * (Math.PI / 2) + (rng() - 0.5) * 0.12;
        const direction = [Math.cos(angle), Math.sin(angle)];
        const normal = [-direction[1], direction[0]];
        const innerDistance = 155 + rng() * 65;
        const outerDistance = 365 + rng() * 95;
        const inner = [
          center[0] + direction[0] * innerDistance,
          center[1] + direction[1] * innerDistance,
        ];
        const outer = [
          center[0] + direction[0] * outerDistance,
          center[1] + direction[1] * outerDistance,
        ];
        const boundaryScale = half / Math.max(Math.abs(direction[0]), Math.abs(direction[1]));
        const boundary = [
          center[0] + direction[0] * boundaryScale,
          center[1] + direction[1] * boundaryScale,
        ];
        const branchDirection = rng() < 0.5 ? -1 : 1;
        const branchLength = 120 + rng() * 110;
        const branch = [
          inner[0] + direction[0] * (35 + rng() * 55) + normal[0] * branchDirection * branchLength,
          inner[1] + direction[1] * (35 + rng() * 55) + normal[1] * branchDirection * branchLength,
        ];
        add(center, inner, roadTier, 'collector-spoke');
        add(inner, outer, lowerTier(roadTier), 'neighborhood-branch');
        add(outer, boundary, roadTier, 'arterial');
        add(inner, branch, lowerTier(roadTier), 'cul-de-sac');
      }
    }
  } else {
    pattern = 'urban-warped-grid';
    const baseInteriorCount = clamp(3 + Math.floor((density - 9) / 3), 3, 6);
    const xInteriorCount = clamp(baseInteriorCount + Math.floor(rng() * 3) - 1, 2, 7);
    const zInteriorCount = clamp(baseInteriorCount + Math.floor(rng() * 3) - 1, 2, 7);
    const xs = [bounds.minX];
    const zs = [bounds.minZ];
    for (let index = 1; index <= xInteriorCount; index += 1) {
      const ratio = index / (xInteriorCount + 1);
      xs.push(quantize(bounds.minX + extentM * ratio + (rng() - 0.5) * 34));
    }
    for (let index = 1; index <= zInteriorCount; index += 1) {
      const ratio = index / (zInteriorCount + 1);
      zs.push(quantize(bounds.minZ + extentM * ratio + (rng() - 0.5) * 34));
    }
    xs.push(bounds.maxX);
    zs.push(bounds.maxZ);
    xs.sort((left, right) => left - right);
    zs.sort((left, right) => left - right);
    const middleX = Math.floor((xs.length - 1) / 2);
    const middleZ = Math.floor((zs.length - 1) / 2);
    for (let zi = 0; zi < zs.length; zi += 1) {
      const tier = Math.abs(zi - middleZ) <= 1 ? roadTier : lowerTier(roadTier);
      for (let xi = 1; xi < xs.length; xi += 1) add([xs[xi - 1], zs[zi]], [xs[xi], zs[zi]], tier, Math.abs(zi - middleZ) <= 1 ? 'arterial' : 'urban-street');
    }
    for (let xi = 0; xi < xs.length; xi += 1) {
      const tier = Math.abs(xi - middleX) <= 1 ? roadTier : lowerTier(roadTier);
      for (let zi = 1; zi < zs.length; zi += 1) add([xs[xi], zs[zi - 1]], [xs[xi], zs[zi]], tier, Math.abs(xi - middleX) <= 1 ? 'arterial' : 'urban-street');
    }
  }

  // Core topology is generated before disclosure access. Route any core
  // segment around fixed authored footprints so a keyed landmark never lands
  // under a road merely because it occupies the settlement origin.
  for (const disclosure of [...disclosures].sort((left, right) => String(left.id).localeCompare(String(right.id)))) {
    const position = disclosure?.position;
    if (!Array.isArray(position) || position.length < 3) continue;
    const rerouted = [];
    for (const segment of segments) {
      const width = ROAD_WIDTH_M[segment.tier] ?? ROAD_WIDTH_M.local;
      const clearance = disclosureRadius(disclosure) + width / 2 + 3;
      const projection = segmentProjection(position[0], position[2], segment);
      if (projection.distance + 1e-6 >= clearance) {
        rerouted.push(segment);
        continue;
      }
      const dx = segment.b[0] - segment.a[0];
      const dz = segment.b[1] - segment.a[1];
      const length = Math.hypot(dx, dz);
      if (length < clearance * 3) {
        // Very short local links are safer to omit; the access pass below
        // reconnects the disclosure to the remaining network.
        continue;
      }
      const ux = dx / length;
      const uz = dz / length;
      const side = String(disclosure.id).split('').reduce((sum, char) => sum + char.charCodeAt(0), 0) % 2 ? 1 : -1;
      const nx = -uz * side;
      const nz = ux * side;
      const along = Math.min(length * 0.22, clearance * 1.5);
      const offset = clearance * 1.5;
      const before = [
        quantize(projection.point[0] - ux * along + nx * offset),
        quantize(projection.point[1] - uz * along + nz * offset),
      ];
      const after = [
        quantize(projection.point[0] + ux * along + nx * offset),
        quantize(projection.point[1] + uz * along + nz * offset),
      ];
      rerouted.push(
        { ...segment, b: before, kind: segment.kind + '-detour' },
        { ...segment, a: before, b: after, kind: segment.kind + '-detour' },
        { ...segment, a: after, kind: segment.kind + '-detour' },
      );
    }
    segments.splice(0, segments.length, ...rerouted);
  }

  // Fixed authored landmarks must have physical as well as semantic access.
  // The regional network is solved before parcels, so a small local spur joins
  // each remote disclosure to its nearest backbone without moving the authored
  // building or imposing a uniform street grid around it.
  for (const disclosure of [...disclosures].sort((left, right) => String(left.id).localeCompare(String(right.id)))) {
    const position = disclosure?.position ?? basePosition;
    if (!Array.isArray(position) || position.length < 3 || !segments.length) continue;
    let nearest = null;
    for (const segment of segments) {
      const projection = segmentProjection(position[0], position[2], segment);
      if (!nearest || projection.distance < nearest.distance) nearest = { segment, ...projection };
    }
    if (!nearest) continue;
    const clearance = disclosureRadius(disclosure) + (ROAD_WIDTH_M.local / 2) + 3;
    if (nearest.distance <= clearance + 2) continue;
    const dx = position[0] - nearest.point[0];
    const dz = position[2] - nearest.point[1];
    const distance = Math.hypot(dx, dz) || 1;
    const attachment = splitAt(nearest.segment, nearest.point);
    const endpoint = [
      attachment[0] + (dx / distance) * Math.max(6, distance - clearance),
      attachment[1] + (dz / distance) * Math.max(6, distance - clearance),
    ];
    add(attachment, endpoint, lowerTier(roadTier), 'disclosure-access');
  }

  const nodesByKey = new Map();
  const nodeFor = (point) => {
    const key = pointKey(point);
    if (!nodesByKey.has(key)) {
      nodesByKey.set(key, {
        id: root + '.jn' + (nodesByKey.size + 1),
        position: [point[0], basePosition[1], point[1]],
        roadIds: [],
      });
    }
    return nodesByKey.get(key);
  };

  const roads = segments.map((segment, index) => {
    const from = nodeFor(segment.a);
    const to = nodeFor(segment.b);
    const dx = segment.b[0] - segment.a[0];
    const dz = segment.b[1] - segment.a[1];
    const length = rounded(Math.hypot(dx, dz));
    const yaw = rounded((Math.atan2(dx, dz) * 180) / Math.PI);
    const id = root + '.rd' + (index + 1);
    const width = ROAD_WIDTH_M[segment.tier] ?? ROAD_WIDTH_M.local;
    from.roadIds.push(id);
    to.roadIds.push(id);
    const connects = [from.id, to.id];
    const normal = length > 0 ? Object.freeze([-dz / length, dx / length]) : Object.freeze([1, 0]);
    const pathPoints = Object.freeze([
      Object.freeze([segment.a[0], basePosition[1], segment.a[1]]),
      Object.freeze([segment.b[0], basePosition[1], segment.b[1]]),
    ]);
    const labelPrefix = segment.kind === 'arterial' || segment.kind === 'spine'
      ? 'Arterial Road'
      : segment.kind === 'collector-spoke'
        ? 'Collector Road'
        : segment.kind === 'disclosure-access'
          ? 'Access Street'
          : 'Street';
    return {
      id,
      a: segment.a,
      b: segment.b,
      tier: segment.tier,
      kind: segment.kind,
      width,
      length,
      yaw,
      normal,
      connects,
      pathPoints,
      entity: {
        code: 'rd',
        id,
        position: [quantize((segment.a[0] + segment.b[0]) / 2), basePosition[1], quantize((segment.a[1] + segment.b[1]) / 2)],
        size: [width, 0.08, length],
        rotation: [yaw, 0, 0],
        label: labelPrefix + ' ' + (index + 1),
        aliases: index === 0 ? ['main-road'] : [],
        role: 'road',
        connects,
        pathPoints,
        roadClass: segment.kind,
        roadTier: segment.tier,
        roadKind: segment.kind,
      },
    };
  });

  const nodes = [...nodesByKey.values()].map((node) => Object.freeze({
    ...node,
    roadIds: Object.freeze([...node.roadIds].sort()),
    degree: node.roadIds.length,
  }));
  return { pattern, morphology, bounds, roads, nodes };
}

function buildParcelCandidates({ roads, densityField, zones, density, lotM, seed }) {
  const candidates = [];
  const spacing = clamp(lotM ?? (37 - density), 16, 42);
  for (const road of roads) {
    const usableSamples = clamp(Math.floor(road.length / spacing), 1, 36);
    for (let index = 1; index <= usableSamples; index += 1) {
      const t = index / (usableSamples + 1);
      const point = [
        road.a[0] + (road.b[0] - road.a[0]) * t,
        road.a[1] + (road.b[1] - road.a[1]) * t,
      ];
      for (const side of [-1, 1]) {
        const localRng = seeded(deriveSeed(seed, road.id, index, side));
        const provisionalOffset = road.width / 2 + 11 + (density <= 3 ? 6 : 2);
        const x = quantize(point[0] + road.normal[0] * side * provisionalOffset);
        const z = quantize(point[1] + road.normal[1] * side * provisionalOffset);
        if (zones.some((zone) => zoneContains(zone, x, z, 8))) continue;
        const localDensity = densityField.sample(x, z);
        const score = localDensity * (0.76 + density / 100) + localRng() * 0.24;
        candidates.push({
          id: 'parcel-candidate-' + (candidates.length + 1),
          road,
          point: [quantize(point[0]), quantize(point[1])],
          normal: road.normal,
          side,
          t: rounded(t),
          localDensity: rounded(localDensity),
          clusterId: densityField.nearestCore(x, z),
          massing: densityField.profileFor(x, z),
          score: rounded(score),
          tie: localRng(),
        });
      }
    }
  }
  candidates.sort((left, right) => right.score - left.score || left.tie - right.tie || left.id.localeCompare(right.id));
  return { candidates, spacing };
}

const HOUSE_ARCHETYPES = Object.freeze([
  Object.freeze([18, 4.5, 14]),
  Object.freeze([16, 5.5, 12]),
  Object.freeze([14, 7, 11]),
  Object.freeze([12, 9, 10]),
  Object.freeze([10, 12, 9]),
  Object.freeze([9, 16, 8]),
]);
const TOWER_ARCHETYPES = Object.freeze([
  Object.freeze([18, 28, 18]),
  Object.freeze([16, 42, 16]),
  Object.freeze([14, 58, 14]),
  Object.freeze([13, 76, 13]),
  Object.freeze([12, 94, 12]),
]);
const PLAZA_ARCHETYPES = Object.freeze([
  Object.freeze([20, 0.08, 20]),
  Object.freeze([26, 0.08, 26]),
  Object.freeze([34, 0.08, 34]),
]);

function buildingSize(code, density, localDensity, seed, massing = null) {
  const rng = seeded(seed);
  const profile = massing ?? {
    frontageScale: 1,
    depthScale: 1,
    heightScale: 1,
    heightBias: 0,
    towerBias: 1,
  };
  const normalized = clamp(density / 20 * 0.68 + localDensity * 0.32 + profile.heightBias * 0.2, 0, 1);
  const breadthJitter = 0.9 + rng() * 0.22;
  const depthJitter = 0.9 + rng() * 0.22;
  const heightJitter = 0.86 + rng() * 0.3;
  if (code === 'sy') {
    const index = clamp(Math.floor(normalized * TOWER_ARCHETYPES.length + rng() * 0.62), 0, TOWER_ARCHETYPES.length - 1);
    const base = TOWER_ARCHETYPES[index];
    return [
      quantize(clamp(base[0] * profile.frontageScale * breadthJitter, 9, 27), 0.25),
      quantize(clamp(base[1] * profile.heightScale * profile.towerBias * heightJitter, 22, 142), 0.25),
      quantize(clamp(base[2] * profile.depthScale * depthJitter, 9, 27), 0.25),
    ];
  }
  if (code === 'pz') {
    const index = clamp(Math.floor((1 - normalized) * PLAZA_ARCHETYPES.length + rng() * 0.45), 0, PLAZA_ARCHETYPES.length - 1);
    const base = PLAZA_ARCHETYPES[index];
    return [
      quantize(clamp(base[0] * profile.frontageScale * breadthJitter, 16, 44), 0.25),
      base[1],
      quantize(clamp(base[2] * profile.depthScale * depthJitter, 16, 44), 0.25),
    ];
  }
  const index = clamp(Math.floor(normalized * HOUSE_ARCHETYPES.length + rng() * 0.62), 0, HOUSE_ARCHETYPES.length - 1);
  const base = HOUSE_ARCHETYPES[index];
  return [
    quantize(clamp(base[0] * profile.frontageScale * breadthJitter, 9, 25), 0.25),
    quantize(clamp(base[1] * profile.heightScale * heightJitter, 4.25, 24), 0.25),
    quantize(clamp(base[2] * profile.depthScale * depthJitter, 8, 22), 0.25),
  ];
}

function districtFillSize(code, density, localDensity, seed, massing) {
  const base = buildingSize(code, density, localDensity, seed, massing);
  const rng = seeded(deriveSeed(seed, 'district-envelope'));
  if (code === 'sy') {
    return [
      quantize(clamp(base[0] * (0.95 + rng() * 0.15), 9, 28), 0.25),
      quantize(clamp(base[1] * (0.9 + rng() * 0.2), 22, 150), 0.25),
      quantize(clamp(base[2] * (0.95 + rng() * 0.15), 9, 28), 0.25),
    ];
  }
  // Secondary fabric reads as blocks and apartment courts in an overview,
  // while retaining the catalog's normal `hs` building semantic.
  return [
    quantize(clamp(base[0] * (1.05 + rng() * 0.26), 9, 30), 0.25),
    quantize(clamp(base[1] * (1.1 + rng() * 0.45), 4.25, 30), 0.25),
    quantize(clamp(base[2] * (1.05 + rng() * 0.26), 8, 27), 0.25),
  ];
}

function modulesOverlap(position, size, modules) {
  return modules.some((module) => {
    const minimum = (Math.max(size[0], size[2]) + Math.max(module.size[0], module.size[2])) / 2 + CITY_MIN_GAP;
    return Math.hypot(position[0] - module.position[0], position[2] - module.position[2]) < minimum;
  });
}

function collidesOtherRoad(position, size, assignedRoad, roads) {
  // A circumscribed footprint is conservative across every yaw. The former
  // minor-axis shortcut let rotated rectangular buildings cut through a
  // neighboring corridor in ring and warped-grid plans.
  const footprintRadius = Math.hypot(size[0], size[2]) / 2;
  for (const road of roads) {
    if (road.id === assignedRoad.id) continue;
    const clearance = footprintRadius + road.width / 2 + 1.5;
    if (pointToSegmentDistance(position[0], position[2], road.a, road.b) < clearance) return true;
  }
  return false;
}

function footprintSupportForRoad(size, yawDegrees, road) {
  const angle = yawDegrees * Math.PI / 180;
  const localX = [Math.cos(angle), -Math.sin(angle)];
  const localZ = [Math.sin(angle), Math.cos(angle)];
  const dx = road.b[0] - road.a[0];
  const dz = road.b[1] - road.a[1];
  const length = Math.hypot(dx, dz) || 1;
  const normal = [-dz / length, dx / length];
  return (
    Math.abs(localX[0] * normal[0] + localX[1] * normal[1]) * size[0] / 2 +
    Math.abs(localZ[0] * normal[0] + localZ[1] * normal[1]) * size[2] / 2
  );
}

function clearsRoadCorridors(position, size, yaw, roads, gapM = 1) {
  return roads.every((road) => (
    pointToSegmentDistance(position[0], position[2], road.a, road.b) + 1e-6 >=
    road.width / 2 + footprintSupportForRoad(size, yaw, road) + gapM
  ));
}

function footprintAxes(yawDegrees = 0) {
  const angle = yawDegrees * Math.PI / 180;
  return [
    [Math.cos(angle), -Math.sin(angle)],
    [Math.sin(angle), Math.cos(angle)],
  ];
}

function projectedFootprintHalfExtent(size, axes, axis) {
  return (
    Math.abs(axes[0][0] * axis[0] + axes[0][1] * axis[1]) * size[0] / 2 +
    Math.abs(axes[1][0] * axis[0] + axes[1][1] * axis[1]) * size[2] / 2
  );
}

function footprintsOverlap(left, right, gapM = 0) {
  const leftAxes = footprintAxes(left.yaw);
  const rightAxes = footprintAxes(right.rotation?.[0] ?? right.yaw ?? 0);
  const delta = [right.position[0] - left.position[0], right.position[2] - left.position[2]];
  for (const axis of [...leftAxes, ...rightAxes]) {
    const centerDistance = Math.abs(delta[0] * axis[0] + delta[1] * axis[1]);
    const required =
      projectedFootprintHalfExtent(left.size, leftAxes, axis) +
      projectedFootprintHalfExtent(right.size, rightAxes, axis) +
      gapM;
    if (centerDistance + 1e-6 >= required) return false;
  }
  return true;
}

function clearsFootprintObstacles(position, size, yaw, obstacles, gapM = 0.75) {
  const candidate = { position, size, yaw };
  return obstacles.every((obstacle) => !footprintsOverlap(candidate, obstacle, gapM));
}

function roadsidePosition({
  road,
  roads,
  baseY,
  t = 0.5,
  side = 1,
  size,
  yaw = road.yaw,
  gapM = 1,
  obstacles = [],
  obstacleGapM = 0.75,
}) {
  const sides = side < 0 ? [-1, 1] : [1, -1];
  const alongOffsetsM = [0, 4, -4, 8, -8, 16, -16, 28, -28];
  const outwardOffsetsM = [0, 2, 4, 8, 16, 32, 64, 128, 256];
  const assignedSupport = footprintSupportForRoad(size, yaw, road);
  for (const outward of outwardOffsetsM) {
    for (const candidateSide of sides) {
      for (const alongOffset of alongOffsetsM) {
        const candidateT = clamp(t + alongOffset / Math.max(1, road.length), 0.04, 0.96);
        const point = [
          road.a[0] + (road.b[0] - road.a[0]) * candidateT,
          road.a[1] + (road.b[1] - road.a[1]) * candidateT,
        ];
        const offset = road.width / 2 + assignedSupport + gapM + outward;
        const position = [
          quantize(point[0] + road.normal[0] * candidateSide * offset),
          baseY,
          quantize(point[1] + road.normal[1] * candidateSide * offset),
        ];
        if (
          clearsRoadCorridors(position, size, yaw, roads, gapM) &&
          clearsFootprintObstacles(position, size, yaw, obstacles, obstacleGapM)
        ) return position;
      }
    }
  }
  return null;
}

function nearestRoad(position, roads) {
  let best = null;
  for (const road of roads) {
    const projection = segmentProjection(position[0], position[2], road);
    if (!best || projection.distance < best.distance) best = { road, ...projection };
  }
  return best;
}

function createDisclosureModule(disclosure, root, basePosition) {
  if (!disclosure?.id || !String(disclosure.id).startsWith(root + '.')) return null;
  const code = disclosure.code === 'sy' || disclosure.code === 'pz' ? disclosure.code : 'hs';
  const fallback = code === 'sy' ? [14, 42, 14] : code === 'pz' ? [24, 0.08, 24] : [14, 6, 11];
  const size = [...(disclosure.size ?? fallback)];
  return {
    code,
    id: disclosure.id,
    position: [...(disclosure.position ?? basePosition)],
    size,
    label: disclosure.label ?? 'Disclosed ' + disclosure.id,
    aliases: [],
    role: 'module',
    disclosed: true,
    lod: 'shell',
    footprintM2: rounded(size[0] * size[2]),
  };
}

function placeModules({
  root,
  basePosition,
  counts,
  density,
  morphology,
  fillLevel,
  candidates,
  roads,
  zones,
  buildingSeed,
  districtFillSeed,
  disclosures,
}) {
  const modules = disclosures.map((item) => createDisclosureModule(item, root, basePosition)).filter(Boolean);
  const districtFill = [];
  const lots = [];
  const usedCandidates = new Set();
  const generatedSpecs = [];
  // High-impact uses claim the strongest frontage first; IDs remain stable by type.
  for (let index = 1; index <= counts.sy; index += 1) generatedSpecs.push({ code: 'sy', index, id: root + '.sy' + index, priority: 0 });
  for (let index = 1; index <= counts.pz; index += 1) generatedSpecs.push({ code: 'pz', index, id: root + '.pz' + index, priority: 1 });
  for (let index = 1; index <= counts.hs; index += 1) generatedSpecs.push({ code: 'hs', index, id: root + '.hs' + index, priority: 2 });

  const disclosedIds = new Set(modules.map((module) => module.id));
  for (const spec of generatedSpecs) {
    if (disclosedIds.has(spec.id)) continue;
    const ordered = spec.code === 'sy'
      ? candidates
      : spec.code === 'pz'
        ? [...candidates].sort((left, right) => (right.road.width - left.road.width) || right.score - left.score || left.id.localeCompare(right.id))
        : candidates;
    let chosen = null;
    let chosenSize = null;
    let chosenPosition = null;
    let chosenSetback = null;
    for (const candidate of ordered) {
      if (usedCandidates.has(candidate.id)) continue;
      const size = buildingSize(spec.code, density, candidate.localDensity, deriveSeed(buildingSeed, spec.code, spec.index), candidate.massing);
      const setback = quantize((density <= 3 ? 8 : density <= 8 ? 5 : 3) + (spec.code === 'pz' ? 3 : 0), 0.5);
      const offset = candidate.road.width / 2 + setback + size[2] / 2;
      const position = [
        quantize(candidate.point[0] + candidate.normal[0] * candidate.side * offset),
        basePosition[1],
        quantize(candidate.point[1] + candidate.normal[1] * candidate.side * offset),
      ];
      if (zones.some((zone) => zoneContains(zone, position[0], position[2], Math.max(size[0], size[2]) / 2))) continue;
      if (modulesOverlap(position, size, modules)) continue;
      if (collidesOtherRoad(position, size, candidate.road, roads)) continue;
      chosen = candidate;
      chosenSize = size;
      chosenPosition = position;
      chosenSetback = setback;
      break;
    }
    if (!chosen) {
      // Extremely unusual authored stock/density combinations may exhaust the
      // collision-clean pool. Preserve bounded stock by selecting the first
      // non-overlapping frontage while still never placing on its serving road.
      for (const candidate of candidates) {
        if (usedCandidates.has(candidate.id)) continue;
        const size = buildingSize(spec.code, density, candidate.localDensity, deriveSeed(buildingSeed, spec.code, spec.index), candidate.massing);
        const setback = quantize((density <= 3 ? 8 : density <= 8 ? 5 : 3) + (spec.code === 'pz' ? 3 : 0), 0.5);
        const offset = candidate.road.width / 2 + setback + size[2] / 2;
        const position = [
          quantize(candidate.point[0] + candidate.normal[0] * candidate.side * offset),
          basePosition[1],
          quantize(candidate.point[1] + candidate.normal[1] * candidate.side * offset),
        ];
        if (modulesOverlap(position, size, modules)) continue;
        if (collidesOtherRoad(position, size, candidate.road, roads)) continue;
        chosen = candidate;
        chosenSize = size;
        chosenPosition = position;
        chosenSetback = setback;
        break;
      }
    }
    if (!chosen) continue;
    usedCandidates.add(chosen.id);
    const faceDx = chosen.point[0] - chosenPosition[0];
    const faceDz = chosen.point[1] - chosenPosition[2];
    const yaw = rounded((Math.atan2(faceDx, faceDz) * 180) / Math.PI);
    const label = spec.code === 'hs' ? 'House ' + spec.index : spec.code === 'sy' ? 'Tower ' + spec.index : 'Plaza ' + spec.index;
    const module = {
      code: spec.code,
      id: spec.id,
      position: chosenPosition,
      size: chosenSize,
      rotation: [yaw, 0, 0],
      label,
      aliases: spec.index === 1 ? [spec.code === 'hs' ? 'house' : spec.code === 'sy' ? 'tower' : 'plaza'] : [],
      role: 'module',
      lod: 'shell',
      frontageRoadId: chosen.road.id,
      localDensity: chosen.localDensity,
      clusterId: chosen.clusterId,
      footprintM2: rounded(chosenSize[0] * chosenSize[2]),
    };
    modules.push(module);
    lots.push(Object.freeze({
      id: root + '.lot.' + spec.code + spec.index,
      buildingId: module.id,
      roadId: chosen.road.id,
      position: Object.freeze([...chosenPosition]),
      size: Object.freeze([chosenSize[0] + chosenSetback * 2, chosenSize[2] + chosenSetback * 2]),
      frontagePoint: Object.freeze([chosen.point[0], basePosition[1], chosen.point[1]]),
      frontageDistanceM: rounded(chosen.road.width / 2 + chosenSetback + chosenSize[2] / 2),
      setbackM: chosenSetback,
      yaw,
      localDensity: chosen.localDensity,
      clusterId: chosen.clusterId,
      occupied: true,
    }));
  }

  const fillTarget = districtFillTarget(fillLevel, density, morphology);
  const fillCandidates = candidates
    .filter((candidate) => !usedCandidates.has(candidate.id))
    .map((candidate) => {
      const fillRng = seeded(deriveSeed(districtFillSeed, candidate.id));
      // Stronger centers get more fabric, but a deterministic local component
      // breaks the visually artificial "every parcel is occupied" pattern.
      const priority = candidate.localDensity * (0.8 + density / 80) + fillRng() * 0.38;
      return { candidate, priority, tie: fillRng() };
    })
    .sort((left, right) => right.priority - left.priority || left.tie - right.tie || left.candidate.id.localeCompare(right.candidate.id));
  const fillCounts = { hs: 0, sy: 0 };
  for (const item of fillCandidates) {
    if (districtFill.length >= fillTarget) break;
    const candidate = item.candidate;
    if (usedCandidates.has(candidate.id)) continue;
    const fillSeed = deriveSeed(districtFillSeed, candidate.id, districtFill.length + 1);
    const typeRng = seeded(deriveSeed(fillSeed, 'type'));
    const towerChance = density >= 15 ? 0.24 : density >= 11 ? 0.13 : 0;
    const code = candidate.localDensity >= 0.32 && typeRng() < towerChance ? 'sy' : 'hs';
    const size = districtFillSize(code, density, candidate.localDensity, fillSeed, candidate.massing);
    const setback = quantize((density <= 3 ? 8 : density <= 8 ? 5 : 3) + (code === 'sy' ? 2 : 1.5), 0.5);
    const offset = candidate.road.width / 2 + setback + size[2] / 2;
    const position = [
      quantize(candidate.point[0] + candidate.normal[0] * candidate.side * offset),
      basePosition[1],
      quantize(candidate.point[1] + candidate.normal[1] * candidate.side * offset),
    ];
    if (zones.some((zone) => zoneContains(zone, position[0], position[2], Math.max(size[0], size[2]) / 2))) continue;
    if (modulesOverlap(position, size, [...modules, ...districtFill])) continue;
    if (collidesOtherRoad(position, size, candidate.road, roads)) continue;

    fillCounts[code] += 1;
    const index = fillCounts[code];
    const faceDx = candidate.point[0] - position[0];
    const faceDz = candidate.point[1] - position[2];
    const yaw = rounded((Math.atan2(faceDx, faceDz) * 180) / Math.PI);
    const entity = {
      code,
      id: root + '.fill.' + code + index,
      position,
      size,
      rotation: [yaw, 0, 0],
      label: code === 'sy' ? 'District Tower ' + index : 'District Building ' + index,
      aliases: [],
      role: 'district-fill',
      // The runtime can cull/degrade this fabric independently while primary
      // named and generated modules stay addressable shell targets.
      lod: 'far',
      frontageRoadId: candidate.road.id,
      localDensity: candidate.localDensity,
      clusterId: candidate.clusterId,
      massingProfile: candidate.massing?.id ?? candidate.clusterId,
      footprintM2: rounded(size[0] * size[2]),
      fillLevel,
    };
    districtFill.push(entity);
    usedCandidates.add(candidate.id);
    lots.push(Object.freeze({
      id: root + '.lot.fill.' + code + index,
      buildingId: entity.id,
      roadId: candidate.road.id,
      position: Object.freeze([...position]),
      size: Object.freeze([size[0] + setback * 2, size[2] + setback * 2]),
      frontagePoint: Object.freeze([candidate.point[0], basePosition[1], candidate.point[1]]),
      frontageDistanceM: rounded(candidate.road.width / 2 + setback + size[2] / 2),
      setbackM: setback,
      yaw,
      localDensity: candidate.localDensity,
      clusterId: candidate.clusterId,
      occupied: true,
      background: true,
      lod: 'far',
    }));
  }

  for (const module of [...modules, ...districtFill]) {
    // Generated parcel modules already have an intentionally selected frontage
    // road.  Re-selecting by center distance can choose a crossing street in a
    // dense grid, leaving `frontageRoadId` and the semantic road graph in
    // disagreement.  Fixed disclosures have no parcel assignment, so they
    // still resolve to their nearest physical access road here.
    const assignedRoad = !module.disclosed && module.frontageRoadId
      ? roads.find((road) => road.id === module.frontageRoadId)
      : null;
    const serving = assignedRoad ? { road: assignedRoad } : nearestRoad(module.position, roads);
    if (!serving) continue;
    if (!serving.road.connects.includes(module.id)) serving.road.connects.push(module.id);
    serving.road.entity.connects = serving.road.connects;
    if (module.disclosed) {
      module.frontageRoadId = serving.road.id;
      module.localDensity = null;
      module.clusterId = null;
      lots.push(Object.freeze({
        id: root + '.lot.disclosed.' + module.id.split('.').at(-1),
        buildingId: module.id,
        roadId: serving.road.id,
        position: Object.freeze([...module.position]),
        size: Object.freeze([module.size[0], module.size[2]]),
        frontagePoint: Object.freeze([serving.point[0], basePosition[1], serving.point[1]]),
        frontageDistanceM: rounded(serving.distance),
        setbackM: null,
        yaw: module.rotation?.[0] ?? 0,
        localDensity: null,
        clusterId: null,
        occupied: true,
        disclosed: true,
      }));
    }
  }

  const vacantLots = candidates
    .filter((candidate) => !usedCandidates.has(candidate.id))
    .slice(0, 256)
    .map((candidate, index) => Object.freeze({
      id: root + '.vacant' + (index + 1),
      roadId: candidate.road.id,
      frontagePoint: Object.freeze([candidate.point[0], basePosition[1], candidate.point[1]]),
      localDensity: candidate.localDensity,
      clusterId: candidate.clusterId,
      normal: Object.freeze([...candidate.road.normal]),
      side: candidate.side,
      occupied: false,
    }));
  return {
    modules,
    districtFill: Object.freeze(districtFill),
    lots: Object.freeze(lots),
    vacantLots: Object.freeze(vacantLots),
    candidateCount: candidates.length,
    fillTarget,
  };
}

function buildInfrastructure({ root, basePosition, density, roadTier, roads, nodes, vacantLots, modules, seed }) {
  const rng = seeded(seed);
  const entities = [];
  const footprintObstacles = [...modules];
  const counts = { sidewalks: 0, crosswalks: 0, lamps: 0, trafficLights: 0, parkingLots: 0, busStops: 0, hydrants: 0, signs: 0 };
  const push = (code, id, position, size, label, role, rotation = [0, 0, 0]) => {
    const entity = {
      code,
      id,
      position,
      size,
      label,
      aliases: [],
      role,
      rotation,
      lod: 'detail',
      infrastructureType: role.replace(/^infrastructure-/u, ''),
    };
    entities.push(entity);
    if (role !== 'infrastructure-sidewalk' && role !== 'infrastructure-crosswalk') footprintObstacles.push(entity);
    return entity;
  };
  const capacity = tierIndex(roadTier);
  const primaryRoads = roads
    .filter((road) => road.kind === 'arterial' || road.kind === 'spine' || road.kind === 'collector-spoke' || tierIndex(road.tier) >= 2)
    .slice(0, 18);

  if (density >= 4) {
    for (const road of primaryRoads.slice(0, density >= 9 ? 18 : 12)) {
      for (const side of [-1, 1]) {
        counts.sidewalks += 1;
        const offset = road.width / 2 + 1.15;
        push(
          'sid',
          root + '.sid' + counts.sidewalks,
          [quantize(road.entity.position[0] + road.normal[0] * side * offset), basePosition[1] + 0.01, quantize(road.entity.position[2] + road.normal[1] * side * offset)],
          [1.8, 0.1, road.length],
          'Sidewalk ' + counts.sidewalks,
          'infrastructure-sidewalk',
          [road.yaw, 0, 0],
        );
      }
    }
  }

  const intersections = nodes.filter((node) => node.degree >= 3).sort((left, right) => right.degree - left.degree || left.id.localeCompare(right.id));
  if (density >= 5) {
    for (const node of intersections.slice(0, density >= 9 ? 12 : 6)) {
      const road = roads.find((candidate) => node.roadIds.includes(candidate.id));
      if (!road) continue;
      const atStart = pointKey(road.a) === pointKey([node.position[0], node.position[2]]);
      const t = atStart ? 0.035 : 0.965;
      const point = [
        road.a[0] + (road.b[0] - road.a[0]) * t,
        road.a[1] + (road.b[1] - road.a[1]) * t,
      ];
      counts.crosswalks += 1;
      push(
        'zeb',
        root + '.zeb' + counts.crosswalks,
        [quantize(point[0]), basePosition[1] + 0.045, quantize(point[1])],
        [road.width, 0.03, 3],
        'Crosswalk ' + counts.crosswalks,
        'infrastructure-crosswalk',
        [road.yaw, 0, 0],
      );
      entities.at(-1).frontageRoadId = road.id;
    }
  }

  const lampTarget = density <= 2 ? 4 : density <= 8 ? 12 : 20;
  for (let index = 0; index < lampTarget && roads.length; index += 1) {
    const road = roads[index % roads.length];
    const t = (index % 2 === 0 ? 0.28 : 0.72) + (rng() - 0.5) * 0.06;
    const side = index % 2 === 0 ? -1 : 1;
    const size = [0.25, 4.2, 0.25];
    const position = roadsidePosition({
      road,
      roads,
      baseY: basePosition[1],
      t,
      side,
      size,
      yaw: 0,
      obstacles: footprintObstacles,
    });
    if (!position) continue;
    counts.lamps += 1;
    push('lp', root + '.lp' + counts.lamps, position, size, 'Street Lamp ' + counts.lamps, 'infrastructure-light');
  }

  if (density >= 9) {
    for (const node of intersections.slice(0, 6)) {
      const road = roads.find((candidate) => node.roadIds.includes(candidate.id));
      if (!road) continue;
      const atStart = pointKey(road.a) === pointKey([node.position[0], node.position[2]]);
      const size = [0.35, 3.2, 0.35];
      const position = roadsidePosition({
        road,
        roads,
        baseY: basePosition[1],
        t: atStart ? 0.08 : 0.92,
        side: rng() < 0.5 ? -1 : 1,
        size,
        yaw: 0,
        obstacles: footprintObstacles,
      });
      if (!position) continue;
      counts.trafficLights += 1;
      push('tf', root + '.tf' + counts.trafficLights, position, size, 'Traffic Signal ' + counts.trafficLights, 'infrastructure-signal');
    }
  }
  if (density >= 6) {
    for (let index = 0; index < Math.min(8, primaryRoads.length); index += 1) {
      const road = primaryRoads[index];
      const size = [0.35, 0.7, 0.35];
      const position = roadsidePosition({
        road,
        roads,
        baseY: basePosition[1],
        t: (index % 2 === 0 ? 0.18 : 0.82) + (rng() - 0.5) * 0.04,
        side: index % 2 === 0 ? -1 : 1,
        size,
        yaw: 0,
        obstacles: footprintObstacles,
      });
      if (!position) continue;
      counts.hydrants += 1;
      push('hy', root + '.hy' + counts.hydrants, position, size, 'Hydrant ' + counts.hydrants, 'infrastructure-hydrant');
    }
  }
  if (capacity >= 2) {
    for (let index = 0; index < Math.min(4, primaryRoads.length); index += 1) {
      const road = primaryRoads[index];
      const side = index % 2 === 0 ? -1 : 1;
      const size = [3, 2.5, 1.2];
      const position = roadsidePosition({
        road,
        roads,
        baseY: basePosition[1],
        t: 0.45 + rng() * 0.1,
        side,
        size,
        yaw: road.yaw,
        obstacles: footprintObstacles,
      });
      if (!position) continue;
      counts.busStops += 1;
      push('hub', root + '.hub' + counts.busStops, position, size, 'Transit Stop ' + counts.busStops, 'infrastructure-transit', [road.yaw, 0, 0]);
    }
  }
  if (density >= 5) {
    const parkingTarget = Math.min(4, vacantLots.length);
    const parkingCandidates = [...vacantLots].sort((left, right) => (
      deriveSeed(seed, 'parking', left.id) - deriveSeed(seed, 'parking', right.id) || left.id.localeCompare(right.id)
    ));
    for (const lot of parkingCandidates) {
      if (counts.parkingLots >= parkingTarget) break;
      const road = roads.find((candidate) => candidate.id === lot.roadId) ?? roads[0];
      if (!road) continue;
      const size = [12, 0.05, 16];
      const frontage = lot.frontagePoint ?? [road.entity.position[0], basePosition[1], road.entity.position[2]];
      const t = segmentProjection(frontage[0], frontage[2], road).t;
      const position = roadsidePosition({
        road,
        roads,
        baseY: basePosition[1],
        t: clamp(t + (rng() - 0.5) * 0.02, 0.04, 0.96),
        side: lot.side,
        size,
        yaw: road.yaw,
        obstacles: footprintObstacles,
      });
      if (!position) continue;
      counts.parkingLots += 1;
      push(
        'lot',
        root + '.parking' + counts.parkingLots,
        position,
        size,
        'Parking Lot ' + counts.parkingLots,
        'infrastructure-parking',
        [road.yaw, 0, 0],
      );
      entities.at(-1).frontageRoadId = road.id;
    }
  }
  for (let index = 0; index < Math.min(6, roads.length); index += 1) {
    const road = roads[index];
    const size = [0.7, 2, 0.15];
    const position = roadsidePosition({
      road,
      roads,
      baseY: basePosition[1],
      t: (index % 2 === 0 ? 0.2 : 0.8) + (rng() - 0.5) * 0.04,
      side: index % 2 === 0 ? 1 : -1,
      size,
      yaw: road.yaw,
      obstacles: footprintObstacles,
    });
    if (!position) continue;
    counts.signs += 1;
    push('sn', root + '.sn' + counts.signs, position, size, 'Road Sign ' + counts.signs, 'infrastructure-sign', [road.yaw, 0, 0]);
  }
  return { entities, counts: Object.freeze(counts) };
}

function buildLocationAmenities({ root, basePosition, density, roads, modules, infrastructure, seed }) {
  const rng = seeded(seed);
  const entities = [];
  const obstacles = [
    ...modules,
    ...infrastructure.filter((entity) => !['infrastructure-sidewalk', 'infrastructure-crosswalk'].includes(entity.role)),
  ];
  const counts = { locations: 0, seating: 0, landscape: 0, waste: 0, wayfinding: 0, lighting: 0 };
  const programs = {
    pz: [
      { code: 'bn', family: 'seating', size: [1.8, 0.8, 0.6], material: 'wd' },
      { code: 'fbd', family: 'landscape', size: [1.2, 0.7, 1.2], material: 'cc' },
      { code: 'tc', family: 'waste', size: [0.8, 1, 0.8], material: 'mt' },
      { code: 'lp', family: 'lighting', size: [0.25, 4.2, 0.25], material: 'mt' },
    ],
    sy: [
      { code: 'sn', family: 'wayfinding', size: [0.8, 2.1, 0.25], material: 'mt' },
      { code: 'bn', family: 'seating', size: [1.8, 0.8, 0.6], material: 'wd' },
      { code: 'fbd', family: 'landscape', size: [1.2, 0.7, 1.2], material: 'cc' },
    ],
    hs: [
      { code: 'fbd', family: 'landscape', size: [1.2, 0.7, 1.2], material: 'cc' },
      { code: 'tc', family: 'waste', size: [0.8, 1, 0.8], material: 'mt' },
    ],
  };
  const primary = modules
    .filter((module) => module.role === 'module' && !module.disclosed)
    .sort((left, right) => (left.code === 'pz' ? -1 : right.code === 'pz' ? 1 : left.id.localeCompare(right.id)))
    .slice(0, clamp(6 + Math.floor(density / 2), 6, 16));

  for (const module of primary) {
    const program = programs[module.code] ?? programs.hs;
    const targetCount = module.code === 'pz' ? 4 : density >= 8 ? 2 : 1;
    let placedAtLocation = 0;
    const yaw = Number(module.rotation?.[0] ?? 0);
    const angle = yaw * Math.PI / 180;
    const right = [Math.cos(angle), -Math.sin(angle)];
    const forward = [Math.sin(angle), Math.cos(angle)];
    const hostIsSurface = module.code === 'pz';
    for (let index = 0; index < program.length && placedAtLocation < targetCount; index += 1) {
      const spec = program[(index + Math.floor(rng() * program.length)) % program.length];
      const side = index % 2 === 0 ? -1 : 1;
      const lateral = hostIsSurface
        ? module.size[0] * (0.18 + index * 0.08) * side
        : (module.size[0] / 2 + spec.size[0] / 2 + 1.2) * side;
      const longitudinal = hostIsSurface
        ? module.size[2] * (index < 2 ? -0.22 : 0.22)
        : module.size[2] * (index % 3 === 0 ? 0.22 : -0.22);
      const position = [
        quantize(module.position[0] + right[0] * lateral + forward[0] * longitudinal),
        basePosition[1],
        quantize(module.position[2] + right[1] * lateral + forward[1] * longitudinal),
      ];
      const collisionObstacles = hostIsSurface ? obstacles.filter((item) => item.id !== module.id) : obstacles;
      if (!clearsRoadCorridors(position, spec.size, yaw, roads, 0.7)) continue;
      if (!clearsFootprintObstacles(position, spec.size, yaw, collisionObstacles, 0.7)) continue;
      counts[spec.family] += 1;
      const entity = {
        code: spec.code,
        id: module.id + '.amenity_' + spec.family + (counts[spec.family]),
        position,
        size: spec.size,
        label: module.label + ' ' + spec.family,
        aliases: [],
        role: 'location-prop-' + spec.family,
        rotation: [yaw, 0, 0],
        lod: 'detail',
        material: spec.material,
        locationId: module.id,
        propFamily: spec.family,
      };
      entities.push(entity);
      obstacles.push(entity);
      placedAtLocation += 1;
    }
    if (placedAtLocation) counts.locations += 1;
  }
  return { entities, counts: Object.freeze(counts) };
}

function buildTerrainAndVegetation({ root, basePosition, extentM, density, zones, roads, modules, terrainSeed, vegetationSeed }) {
  const terrainRng = seeded(terrainSeed);
  const vegetationRng = seeded(vegetationSeed);
  const entities = [];
  const terrainIds = [];
  const vegetationIds = [];
  const terrainVariants = [[42, 8, 34], [58, 11, 46], [72, 14, 58]];
  let hillIndex = 0;
  let rockIndex = 0;
  let patchIndex = 0;
  for (const zone of zones) {
    if (zone.type !== 'barren' && terrainRng() > 0.35) {
      hillIndex += 1;
      const size = terrainVariants[hillIndex % terrainVariants.length];
      const entity = {
        code: 'hl', id: root + '.hl' + hillIndex,
        position: [zone.center[0], basePosition[1], zone.center[2]], size: [...size],
        label: 'Seeded Hill ' + hillIndex, aliases: [], role: 'terrain-relief', rotation: [quantize(terrainRng() * 360, 1), 0, 0], lod: 'shell',
        zone: zone.id, landCover: zone.type,
      };
      entities.push(entity); terrainIds.push(entity.id);
    }
    if (zone.type === 'barren') {
      for (let index = 0; index < 3; index += 1) {
        rockIndex += 1;
        const angle = vegetationRng() * Math.PI * 2;
        const radial = Math.sqrt(vegetationRng()) * Math.min(zone.radiusM[0], zone.radiusM[1]) * 0.72;
        const size = index % 2 === 0 ? [1.2, 0.9, 1] : [2, 1.4, 1.6];
        const entity = {
          code: 'rk', id: root + '.rk' + rockIndex,
          position: [quantize(zone.center[0] + Math.cos(angle) * radial), basePosition[1], quantize(zone.center[2] + Math.sin(angle) * radial)],
          size, label: 'Barren Rock ' + rockIndex, aliases: [], role: 'terrain-barren', rotation: [quantize(vegetationRng() * 360, 1), 0, 0], lod: 'detail',
          zone: zone.id, landCover: 'barren',
        };
        entities.push(entity); terrainIds.push(entity.id);
      }
    } else {
      for (let index = 0; index < 3; index += 1) {
        patchIndex += 1;
        const angle = vegetationRng() * Math.PI * 2;
        const radial = Math.sqrt(vegetationRng()) * Math.min(zone.radiusM[0], zone.radiusM[1]) * 0.65;
        const entity = {
          code: 'gp', id: root + '.gp' + patchIndex,
          position: [quantize(zone.center[0] + Math.cos(angle) * radial), basePosition[1], quantize(zone.center[2] + Math.sin(angle) * radial)],
          size: index % 2 === 0 ? [5, 0.12, 5] : [8, 0.14, 6], label: 'Natural Ground Patch ' + patchIndex,
          aliases: [], role: 'terrain-groundcover', rotation: [quantize(vegetationRng() * 360, 1), 0, 0], lod: 'detail',
          zone: zone.id, landCover: zone.type,
        };
        entities.push(entity); terrainIds.push(entity.id);
      }
    }
  }

  const vegetatedZones = zones.filter((zone) => zone.type !== 'barren');
  const vegetationTarget = density <= 3 ? 34 : density <= 8 ? 28 : 22;
  let attempts = 0;
  while (vegetationIds.length < vegetationTarget && attempts < vegetationTarget * 20 && vegetatedZones.length) {
    attempts += 1;
    const zone = vegetatedZones[Math.floor(vegetationRng() * vegetatedZones.length)];
    const angle = vegetationRng() * Math.PI * 2;
    const radial = Math.sqrt(vegetationRng());
    const x = quantize(zone.center[0] + Math.cos(angle) * zone.radiusM[0] * radial);
    const z = quantize(zone.center[2] + Math.sin(angle) * zone.radiusM[1] * radial);
    if (roads.some((road) => pointToSegmentDistance(x, z, road.a, road.b) < road.width / 2 + 5)) continue;
    if (modules.some((module) => Math.hypot(x - module.position[0], z - module.position[2]) < Math.max(module.size[0], module.size[2]) / 2 + 5)) continue;
    const code = vegetationIds.length % 3 === 2 ? 'bu' : 'tr';
    const index = vegetationIds.length + 1;
    const size = code === 'tr'
      ? (index % 2 === 0 ? [1.5, 5.5, 1.5] : [2, 7, 2])
      : [1.5, 1.2, 1.5];
    const entity = {
      code, id: root + '.' + code + index, position: [x, basePosition[1], z], size,
      label: code === 'tr' ? 'Natural Tree ' + index : 'Natural Bush ' + index,
      aliases: [], role: 'vegetation', rotation: [quantize(vegetationRng() * 360, 1), 0, 0], lod: 'detail',
      zone: zone.id, landCover: zone.type,
    };
    entities.push(entity); vegetationIds.push(entity.id);
  }

  const heightSamples = [];
  const sampleCount = 9;
  for (let zIndex = 0; zIndex < sampleCount; zIndex += 1) {
    const row = [];
    for (let xIndex = 0; xIndex < sampleCount; xIndex += 1) {
      const sampleRng = seeded(deriveSeed(terrainSeed, 'height', xIndex, zIndex));
      row.push(rounded((sampleRng() - 0.5) * (density <= 3 ? 2.4 : 1.2), 3));
    }
    heightSamples.push(Object.freeze(row));
  }
  const barrenAreaM2 = zones
    .filter((zone) => zone.type === 'barren')
    .reduce((total, zone) => total + Math.PI * zone.radiusM[0] * zone.radiusM[1], 0);
  return {
    entities,
    terrain: Object.freeze({
      model: 'flat-buildable-with-seeded-relief-zones',
      extentM: Object.freeze([extentM, extentM]),
      sampleGrid: Object.freeze([sampleCount, sampleCount]),
      heightSamples: Object.freeze(heightSamples),
      zones,
      terrainIds: Object.freeze(terrainIds),
      barrenAreaM2: rounded(barrenAreaM2),
      barrenFraction: rounded(barrenAreaM2 / (extentM * extentM)),
    }),
    vegetation: Object.freeze({ ids: Object.freeze(vegetationIds), count: vegetationIds.length }),
  };
}

/**
 * Occupied-core focus envelope: the AABB of every placed building and plaza
 * plus one readable block of margin, clamped to the reserved context. Cameras
 * consume this to frame the built settlement instead of the full mile
 * context, which is intentionally dominated by negative space.
 */
function buildOccupiedCore({ members, basePosition, bounds }) {
  const placed = members.filter((member) => Array.isArray(member?.position));
  if (!placed.length) return null;
  let minX = Infinity;
  let maxX = -Infinity;
  let minZ = Infinity;
  let maxZ = -Infinity;
  let maxHeightM = 0;
  for (const member of placed) {
    // Modules rotate toward their frontage road, so use the rotation-safe
    // footprint radius rather than the axis-aligned half sizes.
    const reach = Math.hypot(
      Math.abs(Number(member.size?.[0]) || 1) / 2,
      Math.abs(Number(member.size?.[2]) || 1) / 2,
    );
    minX = Math.min(minX, member.position[0] - reach);
    maxX = Math.max(maxX, member.position[0] + reach);
    minZ = Math.min(minZ, member.position[2] - reach);
    maxZ = Math.max(maxZ, member.position[2] + reach);
    maxHeightM = Math.max(maxHeightM, Math.abs(Number(member.size?.[1]) || 1));
  }
  const marginM = clamp(Math.max(maxX - minX, maxZ - minZ) * 0.08, 24, 96);
  minX = Math.max(bounds.minX, minX - marginM);
  maxX = Math.min(bounds.maxX, maxX + marginM);
  minZ = Math.max(bounds.minZ, minZ - marginM);
  maxZ = Math.min(bounds.maxZ, maxZ + marginM);
  return Object.freeze({
    minX: rounded(minX),
    maxX: rounded(maxX),
    minZ: rounded(minZ),
    maxZ: rounded(maxZ),
    widthM: rounded(maxX - minX),
    depthM: rounded(maxZ - minZ),
    centerX: rounded((minX + maxX) / 2),
    centerZ: rounded((minZ + maxZ) / 2),
    baseY: rounded(basePosition[1]),
    maxHeightM: rounded(maxHeightM),
    marginM: rounded(marginM),
    memberCount: placed.length,
  });
}

function networkReachable(roads) {
  if (roads.length <= 1) return true;
  const nodeToRoads = new Map();
  for (const road of roads) {
    for (const nodeId of road.connects.slice(0, 2)) {
      if (!nodeToRoads.has(nodeId)) nodeToRoads.set(nodeId, []);
      nodeToRoads.get(nodeId).push(road.id);
    }
  }
  const byId = new Map(roads.map((road) => [road.id, road]));
  const seen = new Set([roads[0].id]);
  const queue = [roads[0].id];
  while (queue.length) {
    const road = byId.get(queue.shift());
    for (const nodeId of road.connects.slice(0, 2)) {
      for (const neighbor of nodeToRoads.get(nodeId) ?? []) {
        if (seen.has(neighbor)) continue;
        seen.add(neighbor);
        queue.push(neighbor);
      }
    }
  }
  return seen.size === roads.length;
}

/**
 * Plan a deterministic, naturally sparse settlement inside at least one square
 * mile of context. Streets precede parcels; modules never sit on street centers.
 */
export function planCity({
  ruleId = 'city1',
  args = {},
  seed = 1,
  basePosition = [0, 0, 0],
  disclosures = [],
}) {
  const populationStock = args.pop == null ? null : deriveSettlementStock(args.pop);
  const density = integerArg(args, 'dn', populationStock?.dn ?? 6, 20);
  const adjustedStock = populationStock ? densityAdjustedStock(populationStock, args, density) : null;
  const hs = adjustedStock?.hs ?? integerArg(args, 'hs', 8, 80);
  const sy = adjustedStock?.sy ?? integerArg(args, 'sy', 0, 40);
  const pz = adjustedStock?.pz ?? integerArg(args, 'pz', 1, 12);
  const fillLevel = integerArg(args, 'fill', defaultFillLevel(density), 3);
  const morphology = morphologyArg(args, density);
  const roadTier = adjustedStock?.roadTier ?? inferredRoadTier(density);
  const lotM = adjustedStock?.lotM ?? quantize(clamp(38 - density * 1.45, 10, 38), 1);
  const stock = populationStock
    ? Object.freeze({ ...populationStock, hs, sy, pz, dn: density, roadTier, lotM })
    : null;
  const extentM = Math.max(CITY_CONTEXT_EXTENT_M, Number(args.extentM ?? CITY_CONTEXT_EXTENT_M));
  const root = /^city[0-9]+$/u.test(ruleId) ? 'city' : ruleId;
  const streams = createSeedStreams(seed, ruleId);
  const sortedDisclosures = [...disclosures].sort((left, right) => String(left.id).localeCompare(String(right.id)));
  const densityField = buildDensityField({
    basePosition,
    density,
    extentM,
    seed: streams.density,
    massingSeed: streams.massing,
  });
  const roadNetwork = buildRoadNetwork({
    root,
    basePosition,
    extentM,
    density,
    roadTier,
    morphology,
    seed: streams.roads,
    disclosures: sortedDisclosures,
  });
  const zones = buildNaturalZones({
    root,
    basePosition,
    extentM,
    density,
    seed: streams.terrain,
    disclosures: sortedDisclosures,
    roads: roadNetwork.roads,
  });
  const parcelPlan = buildParcelCandidates({
    roads: roadNetwork.roads,
    densityField,
    zones,
    density,
    lotM,
    seed: streams.parcels,
  });
  const placement = placeModules({
    root,
    basePosition,
    counts: { hs, sy, pz },
    density,
    morphology,
    fillLevel,
    candidates: parcelPlan.candidates,
    roads: roadNetwork.roads,
    zones,
    buildingSeed: streams.buildings,
    districtFillSeed: streams.districtFill,
    disclosures: sortedDisclosures,
  });
  const infrastructure = buildInfrastructure({
    root,
    basePosition,
    density,
    roadTier,
    roads: roadNetwork.roads,
    nodes: roadNetwork.nodes,
    vacantLots: placement.vacantLots,
    modules: [...placement.modules, ...placement.districtFill],
    seed: streams.infrastructure,
  });
  const amenities = buildLocationAmenities({
    root,
    basePosition,
    density,
    roads: roadNetwork.roads,
    modules: [...placement.modules, ...placement.districtFill],
    infrastructure: infrastructure.entities,
    seed: deriveSeed(streams.infrastructure, 'location-amenities'),
  });
  const natural = buildTerrainAndVegetation({
    root,
    basePosition,
    extentM,
    density,
    zones,
    roads: roadNetwork.roads,
    modules: [...placement.modules, ...placement.districtFill],
    terrainSeed: streams.terrain,
    vegetationSeed: streams.vegetation,
  });

  // Entity order reflects solve precedence and remains deterministic.
  const entities = [
    ...roadNetwork.roads.map((road) => road.entity),
    ...placement.modules,
    ...placement.districtFill,
    ...infrastructure.entities,
    ...amenities.entities,
    ...natural.entities,
  ];
  const generatedIds = entities.map((entity) => entity.id);
  const moduleIds = placement.modules.map((module) => module.id);
  const roadRecords = roadNetwork.roads.map((road) => Object.freeze({
    id: road.id,
    connects: Object.freeze([...road.connects]),
    length: road.length,
    width: road.width,
    tier: road.tier,
    kind: road.kind,
    pathPoints: road.pathPoints,
  }));
  const occupiedAreaM2 = [...placement.modules, ...placement.districtFill]
    .reduce((total, module) => total + module.size[0] * module.size[2], 0);
  const contextBounds = Object.freeze({
    minX: rounded(basePosition[0] - extentM / 2),
    maxX: rounded(basePosition[0] + extentM / 2),
    minZ: rounded(basePosition[2] - extentM / 2),
    maxZ: rounded(basePosition[2] + extentM / 2),
    widthM: rounded(extentM),
    depthM: rounded(extentM),
    areaM2: rounded(extentM * extentM),
    areaMi2: rounded((extentM * extentM) / (1609.344 ** 2)),
  });
  const occupiedCore = buildOccupiedCore({
    members: [...placement.modules, ...placement.districtFill],
    basePosition,
    bounds: contextBounds,
  });
  const occupancy = Object.freeze({
    candidateLots: placement.candidateCount,
    occupiedLots: placement.lots.length,
    districtFillLots: placement.districtFill.length,
    districtFillTarget: placement.fillTarget,
    vacantLotsReported: placement.vacantLots.length,
    occupiedAreaM2: rounded(occupiedAreaM2),
    occupiedLandFraction: rounded(occupiedAreaM2 / contextBounds.areaM2),
  });
  const actualArterials = roadNetwork.roads.filter((road) => road.kind === 'arterial' || road.kind === 'spine' || tierIndex(road.tier) >= 3).length;

  return {
    ruleId,
    root,
    rulePackVersion: '2.0.0',
    population: stock?.pop ?? null,
    stock,
    roadTier,
    lotM,
    density,
    fillLevel,
    morphology,
    spacing: parcelPlan.spacing,
    context: Object.freeze({
      extentM: Object.freeze([extentM, extentM]),
      minimumExtentM: CITY_CONTEXT_EXTENT_M,
      sideM: rounded(extentM),
      widthM: rounded(extentM),
      depthM: rounded(extentM),
      areaM2: contextBounds.areaM2,
      areaMi2: contextBounds.areaMi2,
      bounds: contextBounds,
      coordinateGridM: CITY_COORDINATE_GRID_M,
      occupancy,
      occupiedCore,
    }),
    occupancy,
    occupiedCore,
    seedStreams: streams,
    streetPattern: roadNetwork.pattern,
    roadPattern: roadNetwork.pattern,
    densityField: Object.freeze({ centers: densityField.centers }),
    naturalZones: zones,
    barrenZones: Object.freeze(zones.filter((zone) => zone.type === 'barren')),
    terrain: natural.terrain,
    vegetation: natural.vegetation,
    infrastructure: Object.freeze({ counts: infrastructure.counts, ids: Object.freeze(infrastructure.entities.map((entity) => entity.id)) }),
    amenities: Object.freeze({ counts: amenities.counts, ids: Object.freeze(amenities.entities.map((entity) => entity.id)) }),
    lots: placement.lots,
    vacantLots: placement.vacantLots,
    modules: moduleIds,
    districtFill: placement.districtFill,
    roads: roadRecords,
    network: Object.freeze({
      pattern: roadNetwork.pattern,
      nodeCount: roadNetwork.nodes.length,
      roadCount: roadNetwork.roads.length,
      nodes: Object.freeze(roadNetwork.nodes),
      connected: networkReachable(roadNetwork.roads),
    }),
    // Compatibility fields retained for existing consumers. Connectivity is now
    // represented by `network`; the legacy MST count remains a stock proxy.
    mstRoadCount: Math.max(0, moduleIds.length - 1),
    arterialCount: actualArterials,
    entities,
    generatedIds,
    reachable: networkReachable(roadNetwork.roads),
  };
}

export function planCityFromStatement(statement, { ruleId, basePosition, seed, disclosures = [] }) {
  const args = { ...(statement.args || {}) };
  // The grammar permits dn both inside the call and as a universal outer rule
  // modifier. The outer modifier is the nearest syntactic value and therefore
  // wins when both forms are present.
  if (statement.density !== null && statement.density !== undefined) args.dn = statement.density;
  return planCity({
    ruleId,
    args,
    seed: statement.seed ?? args.seed ?? seed,
    basePosition,
    disclosures,
  });
}
