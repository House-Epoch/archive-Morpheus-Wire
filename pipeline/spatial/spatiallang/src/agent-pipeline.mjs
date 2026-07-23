import { generateSpatialLangWithGrok } from './agent.mjs';
import { compileSpatialLang, SpatialLangSemanticError } from './mtl/compiler.mjs';
import { SpatialLangSyntaxError } from './mtl/parser.mjs';
import { AgentSecurityError, assertSafeAgentSource, scanUserPrompt } from './agent/adversarial.mjs';
import { familyIdsForCodes, inferWorldFidelityRequirements } from './agent/world-fidelity.mjs';
import { primitiveBounds } from './spatial/measurement.mjs';

export const MAX_GENERATION_ATTEMPTS = 3;
export const MINIMUM_EXTERIOR_PCG_SPAN_M = 402.336;
const VALIDATION_RETRY_WARNING = 'Grok regenerated after the deterministic SpatialLang validator rejected an earlier draft.';
const PROVIDER_RETRY_WARNING = 'Grok retried after an incomplete or unreadable structured response.';
const RETRYABLE_PROVIDER_ERRORS = new Set([
  'XAI_INVALID_OUTPUT',
  'XAI_INCOMPLETE',
  'XAI_TIMEOUT',
  'XAI_429',
  'XAI_500',
  'XAI_502',
  'XAI_503',
  'XAI_504',
]);
const QUALITY_RETRY_WARNING = 'Grok regenerated after the deterministic scene-quality gate found an under-specified world.';
const COUNT_WORDS = Object.freeze({
  one: 1,
  two: 2,
  three: 3,
  four: 4,
  five: 5,
  six: 6,
  seven: 7,
  eight: 8,
  nine: 9,
  ten: 10,
  eleven: 11,
  twelve: 12,
});
const COUNT_TOKEN = '(?:\\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)';
const ROOM_TYPES = Object.freeze([
  'bedrooms?',
  'bathrooms?',
  'kitchens?',
  'living[ -]rooms?',
  'dining[ -]rooms?',
  'guest[ -]rooms?',
  'laundry[ -]rooms?',
  'stud(?:y|ies)',
  'offices?',
  'nurser(?:y|ies)',
  'librar(?:y|ies)',
  'foyers?',
  'lounges?',
  'garages?',
  'classrooms?',
]);
const ROOM_OBJECT_SUFFIX = '(?:accessories|appliances?|beds?|benches?|books?|cabinets?|chairs?|counters?|desks?|doors?|furniture|islands?|lamps?|mirrors?|shelves?|signs?|sinks?|sofas?|tables?|tiles?|windows?)';
const ROOM_UNIT = '(?:rooms|room(?![ -]' + ROOM_OBJECT_SUFFIX + '))';
const STORY_UNIT = '(?:floors|floor(?![ -](?:lamps?|mats?|tiles?))|storeys?|stories|story(?![ -](?:arcs?|books?|lines?)))';
const STRUCTURAL_STACK_ROLES = new Set([
  'anchor-socket',
  'arrangement-root',
  'assembly-root',
  'balcony',
  'door',
  'floor',
  'hallway',
  'room',
  'shell',
  'stair',
  'vehicle-interior',
  'vehicle-shell',
  'wall',
  'window',
]);
const INTENTIONAL_STACKING = /\b(?:cluster(?:ed|ing)?|heap(?:ed|ing)?|overlap(?:ped|ping)?|pile(?:d|s|up)?|stack(?:ed|ing|s)?|same (?:coordinates?|place|position|spot)|on top of (?:each other|one another))\b/u;
const DESTINATION_CONTRACTS = Object.freeze([
  Object.freeze({ id: 'barber', mention: /\b(?:barber(?:shop)?|hair[ -]?cut)\b/u, entity: /(?:barber|salon|hair)/u, minimumAreaM2: 12, minimumWidthM: 3, minimumDepthM: 3, minimumHeightM: 2.4 }),
  Object.freeze({ id: 'grocery', mention: /\b(?:grocer(?:y|ies)|supermarket|food[ -]+store)\b/u, entity: /(?:grocer|market|supermarket)/u, minimumAreaM2: 25, minimumWidthM: 5, minimumDepthM: 5, minimumHeightM: 2.8 }),
  Object.freeze({ id: 'dojo', mention: /\b(?:dojo|martial[ -]+arts?[ -]+(?:hall|school|studio))\b/u, entity: /(?:dojo|martial|training)/u, minimumAreaM2: 40, minimumWidthM: 6, minimumDepthM: 6, minimumHeightM: 2.8 }),
  Object.freeze({ id: 'drive-through', mention: /\bdrive[ -]?(?:through|thru)\b/u, entity: /(?:drive[ -]?(?:through|thru)|restaurant|cafe|station)/u, minimumAreaM2: 45, minimumWidthM: 6, minimumDepthM: 6, minimumHeightM: 2.8 }),
]);

function normalizedBrief(prompt) {
  return String(prompt ?? '')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[\u2012-\u2015]/gu, '-');
}

function requestedCount(token) {
  const numeric = /^\d+$/u.test(token) ? Number(token) : COUNT_WORDS[token];
  return Number.isSafeInteger(numeric) && numeric >= 1 && numeric <= 20 ? numeric : null;
}

function maximumCount(text, expression) {
  let maximum = 0;
  for (const match of text.matchAll(expression)) {
    const value = requestedCount(match[1]);
    if (value != null) maximum = Math.max(maximum, value);
  }
  return maximum;
}

function mentionedCount(text, pluralPattern) {
  // Allow a few adjectives between the count and noun ("two winding rivers").
  const explicit = maximumCount(
    text,
    new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+(?:[a-z][a-z-]*[ -]+){0,3}(?:' + pluralPattern + ')\\b', 'gu'),
  );
  if (explicit) return explicit;
  if (new RegExp('\\bboth[ -]+(?:[a-z][a-z-]*[ -]+){0,3}(?:' + pluralPattern + ')\\b', 'u').test(text)) return 2;
  return new RegExp('\\b(?:' + pluralPattern + ')\\b', 'u').test(text) ? 1 : 0;
}

/**
 * Infer only high-confidence, objectively checkable requirements from a brief.
 * A simple room/object request intentionally produces no minimum-size gate.
 */
export function inferAgentQualityRequirements(prompt) {
  const text = normalizedBrief(prompt);
  const worldFidelity = inferWorldFidelityRequirements(text);
  const buildingContext = /\b(?:apartment|building|cabin|cottage|floor[ -]?plan|home|hotel|house|interior|mansion|residence|school|structure|tower|villa)\b/u.test(text);
  const genericRoomCount = maximumCount(
    text,
    new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+(?:(?:connected|different|distinct|furnished|individual|separate)[ -]+){0,2}' + ROOM_UNIT + '\\b', 'gu'),
  );
  let typedRoomTotal = 0;
  for (const pattern of ROOM_TYPES) {
    typedRoomTotal += maximumCount(
      text,
      new RegExp(
        '\\b(' + COUNT_TOKEN + ')[ -]+(?:distinct[ -]+|separate[ -]+)?(?:' + pattern + ')(?![ -]' + ROOM_OBJECT_SUFFIX + ')\\b',
        'gu',
      ),
    );
  }
  const namedRoomTypes = ROOM_TYPES.filter(
    (pattern) => new RegExp('\\b' + pattern + '(?![ -]' + ROOM_OBJECT_SUFFIX + ')\\b', 'u').test(text),
  ).length;
  let minimumRooms = Math.max(genericRoomCount, typedRoomTotal);
  if (/\bmulti[ -]room\b/u.test(text) || /\bmultiple[ -]+(?:distinct[ -]+|separate[ -]+)?rooms?\b/u.test(text)) {
    minimumRooms = Math.max(minimumRooms, 2);
  }
  if (/\bseveral[ -]+(?:distinct[ -]+|separate[ -]+)?rooms?\b/u.test(text)) minimumRooms = Math.max(minimumRooms, 3);
  if (buildingContext && namedRoomTypes >= 2) minimumRooms = Math.max(minimumRooms, namedRoomTypes);

  let minimumStories = Math.max(
    maximumCount(text, new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+(?:floors|storeys?)\\b', 'gu')),
    maximumCount(text, new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+stories?[ -]+(?:high|tall)\\b', 'gu')),
  );
  if (buildingContext) {
    minimumStories = Math.max(
      minimumStories,
      maximumCount(text, new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+' + STORY_UNIT + '\\b', 'gu')),
      maximumCount(text, new RegExp('\\b(' + COUNT_TOKEN + ')[ -]+levels?\\b', 'gu')),
    );
  }
  if (buildingContext && (/\bmulti[ -]+stor(?:ey|y)\b/u.test(text) || /\bmultiple[ -]+(?:floors?|stor(?:eys|ies))\b/u.test(text))) {
    minimumStories = Math.max(minimumStories, 2);
  }

  const interiorCamera = /\b(?:cutaway|dollhouse|indoor|inside|interior|room)[ -]+(?:cameras?|camera[ -]+(?:angles?|shots?|views?)|shots?|views?)\b/u.test(text)
    || /\b(?:cameras?|camera[ -]+(?:angles?|shots?|views?)|shots?|views?)[ -]+(?:inside|of[ -]+the[ -]+interior|through[ -]+the[ -]+interior)\b/u.test(text);
  const explicitCamera = interiorCamera
    || /\b(?:aerial|close[ -]?up|orbit|wide)[ -]+(?:cameras?|camera[ -]+(?:angles?|shots?|views?)|shots?|views?)\b/u.test(text)
    || /\b(?:add|include|provide|use)[ -]+(?:an?[ -]+|one[ -]+|two[ -]+|three[ -]+|\d+[ -]+)?(?:camera[ -]+(?:angles?|shots?|views?)|shots?)\b/u.test(text);
  const fullActivation = /\b(?:activate[ -]+(?:the[ -]+)?full[ -]+world|full[ -]+activation|full[ -]+world[ -]+activation|fully[ -]+activate(?:d)?[ -]+(?:the[ -]+)?world|world[ -]+fully[ -]+activate(?:d)?)\b/u.test(text);
  const explicitlyIsolated = /\b(?:empty[ -]+void|isolated[ -]+subject|no[ -]+(?:exterior|environment|surroundings)|without[ -]+(?:an?[ -]+)?(?:exterior|environment|surroundings)|(?:object|room|subject)[ -]+only)\b/u.test(text);
  const exteriorContext = /\b(?:building|cabin|campus|city|cottage|estate|exterior|farm|home|house|lot|outdoor|outpost|park|property|region|settlement|site|town|village|world)\b/u.test(text);
  const minimumPcgContextSpanM = !explicitlyIsolated && (fullActivation || exteriorContext)
    ? MINIMUM_EXTERIOR_PCG_SPAN_M
    : 0;
  const allowSubgrade = /\b(?:basements?|below[ -]?grade|buried|caves?|subterranean|underground)\b/u.test(text);
  const minimumWaterways = mentionedCount(text, '(?:streams?|rivers?|canals?|waterways?)');
  const statedBridges = mentionedCount(text, 'bridges?');
  // A plural bridge request tied to two named waterways means one crossing per
  // waterway even when the prose says "bridges across both rivers" instead of
  // spelling out "two bridges".
  const minimumBridges = /\bbridges\b/u.test(text) && minimumWaterways > 1
    ? Math.max(statedBridges, minimumWaterways)
    : statedBridges;
  const requiresCrossingTopology = minimumBridges > 0 && minimumWaterways > 0;
  const hillOccupant = '(?:lives?|lived|living|dwells?|dwelt|resides?|resided|home|house|building|cabin|observatory|residence)';
  const requiresHillSupport = new RegExp('\\b' + hillOccupant + '\\b[^.]{0,80}\\b(?:on|at)[ -]+(?:the[ -]+)?top[ -]+of[ -]+(?:a[ -]+|the[ -]+)?(?:tall[ -]+)?hill\\b', 'u').test(text)
    || new RegExp('\\b(?:on|at)[ -]+(?:the[ -]+)?top[ -]+of[ -]+(?:a[ -]+|the[ -]+)?(?:tall[ -]+)?hill\\b[^.]{0,80}\\b' + hillOccupant + '\\b', 'u').test(text);
  const namedResident = text.match(/\b([a-z][a-z0-9_-]{1,30})[ -]+(?:dwells|dwelt|lived|lives|resided|resides)\b/u)?.[1] ?? null;
  const hillResidentName = requiresHillSupport && namedResident && !/^(?:he|it|she|they|we)$/u.test(namedResident)
    ? namedResident
    : null;
  const eastLocated = /\b(?:head|go|lies?|located|sits?|travel|towards?)[ -]+(?:to[ -]+)?(?:the[ -]+)?east\b/u.test(text)
    || /\beast\b[^.]{0,80}\b(?:district|market|plaza|town|village)\b/u.test(text);
  const westLocated = /\b(?:head|go|lies?|located|sits?|travel|towards?|to)[ -]+(?:the[ -]+)?west\b/u.test(text)
    || /\bwest\b[^.]{0,80}\b(?:district|dojo|market|plaza|retreat|town|village)\b/u.test(text);
  const directionalDestinations = eastLocated && westLocated
    ? Object.freeze({
        east: /(?:barber|drive[ -]?(?:through|thru)|grocer|market|plaza|town)/u,
        west: /(?:dojo|martial|retreat|training)/u,
      })
    : null;
  const minimumDirectionalSpanM = directionalDestinations ? 80 : 0;
  const destinationContracts = DESTINATION_CONTRACTS.filter((contract) => contract.mention.test(text));
  // A night brief must stay readable: at least one practical light fixture.
  const nightScene = /\b(?:night|nighttime|midnight|after[ -]dark)\b/u.test(text);
  const minimumLightFixtures = nightScene ? 1 : 0;
  // Requested background crowds are part of the brief, not optional set dressing.
  const minimumExtras = mentionedCount(
    text,
    '(?:background|crowd)[ -]+(?:[a-z][a-z-]*[ -]+){0,2}(?:extras|people|pedestrians|travellers|travelers|visitors)',
  ) || mentionedCount(text, '(?:extras|bystanders|passers[ -]?by)');
  // A person the brief names deserves direct camera coverage, not just
  // presence. Real prose capitalizes the name, so match on the raw brief.
  const rawBrief = String(prompt ?? '');
  const namesCast = /\b[Nn]amed\b[^.\n]{0,24}?\b[A-Z][a-z]{2,30}\b/u.test(rawBrief)
    || /\b[Cc]alled\b[^.\n]{0,24}?\b[A-Z][a-z]{2,30}\b/u.test(rawBrief)
    || /\b(?:Attendant|Cook|Guide|Host|Reader|Resident|Worker)\s*:?\s+[A-Z][a-z]{2,30}\b/u.test(rawBrief);
  const minimumPersonShots = namesCast ? 1 : 0;
  const minimumCourtyards = /\bcourtyards?\b/u.test(text) ? 1 : 0;
  const courtyardRoomRing = text.split(/[.;]/u).some((clause) =>
    /\bcourtyards?\b/u.test(clause)
      && /\b(?:practice|training)[ -]+rooms?\b/u.test(clause)
      && /\bsurround(?:ed|ing|s)?\b/u.test(clause),
  );
  const minimumCourtyardRoomSides = courtyardRoomRing ? 3 : 0;

  if (interiorCamera) minimumRooms = Math.max(minimumRooms, 1);
  if (fullActivation && buildingContext) minimumRooms = Math.max(minimumRooms, 1);
  if (courtyardRoomRing) minimumRooms = Math.max(minimumRooms, 3);
  if (minimumStories >= 2 && buildingContext && /\b(?:floor[ -]?plan|inside|interior|rooms?)\b/u.test(text)) {
    minimumRooms = Math.max(minimumRooms, minimumStories);
  }

  return Object.freeze({
    minimumRooms,
    minimumStories,
    minimumCameras: explicitCamera ? 1 : 0,
    minimumPcgContextSpanM,
    minimumFocalCameras: minimumPcgContextSpanM > 0 ? 1 : 0,
    fullActivation,
    allowStacking: INTENTIONAL_STACKING.test(text),
    allowSubgrade,
    minimumBridges,
    minimumWaterways,
    requiresCrossingTopology,
    requiresHillSupport,
    hillResidentName,
    minimumDirectionalSpanM,
    directionalDestinations,
    destinationContracts,
    minimumCourtyards,
    minimumCourtyardRoomSides,
    worldFidelity,
    nightScene,
    minimumLightFixtures,
    minimumExtras,
    minimumPersonShots,
  });
}

function representativeEntities(scene, worldState = null) {
  const byId = new Map();
  const roots = new Map((worldState?.entities ?? []).map((entity) => [entity.id, entity]));
  for (const primitive of scene?.primitives ?? []) {
    const id = primitive?.entityId ?? primitive?.id;
    if (!id || !Array.isArray(primitive.position)) continue;
    const measured = primitiveBounds(primitive);
    const bounds = {
      minX: measured.min[0],
      maxX: measured.max[0],
      minY: measured.min[1],
      maxY: measured.max[1],
      minZ: measured.min[2],
      maxZ: measured.max[2],
    };
    const current = byId.get(id);
    if (!current) {
      const anchor = scene?.anchorPositions?.[id];
      const root = roots.get(id);
      byId.set(id, {
        ...primitive,
        id,
        position: Array.isArray(root?.position)
          ? [...root.position]
          : Array.isArray(anchor)
            ? [...anchor]
            : [...primitive.position],
        rotation: Array.isArray(root?.rotation) ? [...root.rotation] : [...(primitive.rotation ?? [0, 0, 0])],
        authoredSize: Array.isArray(root?.size) ? [...root.size] : null,
        parentId: root?.parentId ?? primitive.parentId ?? null,
        origin: root?.origin ?? null,
        ruleId: root?.ruleId ?? null,
        infrastructureType: root?.infrastructureType ?? primitive.infrastructureType ?? null,
        frontageRoadId: root?.frontageRoadId ?? null,
        roadTier: root?.roadTier ?? null,
        bounds,
      });
      continue;
    }
    current.bounds.minX = Math.min(current.bounds.minX, bounds.minX);
    current.bounds.maxX = Math.max(current.bounds.maxX, bounds.maxX);
    current.bounds.minY = Math.min(current.bounds.minY, bounds.minY);
    current.bounds.maxY = Math.max(current.bounds.maxY, bounds.maxY);
    current.bounds.minZ = Math.min(current.bounds.minZ, bounds.minZ);
    current.bounds.maxZ = Math.max(current.bounds.maxZ, bounds.maxZ);
  }
  for (const entity of byId.values()) {
    entity.size = [
      entity.bounds.maxX - entity.bounds.minX,
      entity.bounds.maxY - entity.bounds.minY,
      entity.bounds.maxZ - entity.bounds.minZ,
    ];
    if (!entity.authoredSize) entity.authoredSize = [...entity.size];
  }
  return byId;
}

function entityFootprintAreaM2(entity) {
  const size = entity.authoredSize ?? entity.size;
  return Math.max(0, Number(size[0])) * Math.max(0, Number(size[2]));
}

function destinationEnvelopePasses(entity, contract) {
  const size = entity.authoredSize ?? entity.size;
  const widthM = Number(size[0] ?? 0);
  const heightM = Number(size[1] ?? 0);
  const depthM = Number(size[2] ?? 0);
  const aspectRatio = Math.max(widthM, depthM) / Math.max(0.01, Math.min(widthM, depthM));
  return widthM >= contract.minimumWidthM
    && depthM >= contract.minimumDepthM
    && heightM >= contract.minimumHeightM
    && widthM * depthM >= contract.minimumAreaM2
    && aspectRatio <= 5;
}

function entitySearchText(entity) {
  return [entity.id, entity.label, entity.semanticId, entity.entityCode]
    .filter(Boolean)
    .join(' ')
    .normalize('NFKC')
    .toLowerCase()
    .replace(/[_-]+/gu, ' ');
}

function pointInsideXz(point, bounds, tolerance = 0.25) {
  return point[0] >= bounds.minX - tolerance
    && point[0] <= bounds.maxX + tolerance
    && point[2] >= bounds.minZ - tolerance
    && point[2] <= bounds.maxZ + tolerance;
}

function footprintInsideXz(inner, outer, tolerance = 0.25) {
  return inner.minX >= outer.minX - tolerance
    && inner.maxX <= outer.maxX + tolerance
    && inner.minZ >= outer.minZ - tolerance
    && inner.maxZ <= outer.maxZ + tolerance;
}

function footprintsOverlapXz(left, right, tolerance = 0.1) {
  const overlapX = Math.min(left.maxX, right.maxX) - Math.max(left.minX, right.minX);
  const overlapZ = Math.min(left.maxZ, right.maxZ) - Math.max(left.minZ, right.minZ);
  return overlapX > tolerance && overlapZ > tolerance;
}

function isPracticeOrTrainingRoom(entity) {
  return /\b(?:practice|training)\b/u.test(entitySearchText(entity));
}

/** Exterior boundary gap in XZ (meters). Negative when footprints overlap. */
function exteriorBoundaryGapXz(left, right) {
  const overlapX = Math.min(left.maxX, right.maxX) - Math.max(left.minX, right.minX);
  const overlapZ = Math.min(left.maxZ, right.maxZ) - Math.max(left.minZ, right.minZ);
  if (overlapX > 0 && overlapZ > 0) return -1;
  const gapX = Math.max(0, Math.max(left.minX - right.maxX, right.minX - left.maxX));
  const gapZ = Math.max(0, Math.max(left.minZ - right.maxZ, right.minZ - left.maxZ));
  if (overlapX > 0) return gapZ;
  if (overlapZ > 0) return gapX;
  return Math.hypot(gapX, gapZ);
}

const COURTYARD_ROOM_MAX_GAP_M = 3;

function courtyardRoomSideCount(courtyard, rooms) {
  const sides = new Set();
  for (const room of rooms) {
    if (!isPracticeOrTrainingRoom(room)) continue;
    if (footprintsOverlapXz(room.bounds, courtyard.bounds)) continue;
    const gap = exteriorBoundaryGapXz(room.bounds, courtyard.bounds);
    if (gap < 0 || gap > COURTYARD_ROOM_MAX_GAP_M) continue;
    const dx = Number(room.position[0]) - Number(courtyard.position[0]);
    const dz = Number(room.position[2]) - Number(courtyard.position[2]);
    if (Math.hypot(dx, dz) < 0.5) continue;
    sides.add(Math.abs(dx) > Math.abs(dz) ? (dx >= 0 ? 'e' : 'w') : (dz >= 0 ? 's' : 'n'));
  }
  return sides.size;
}

function localHorizontalPoint(entity, point) {
  const yaw = Number(entity.rotation?.[0] ?? 0) * Math.PI / 180;
  const dx = Number(point[0]) - Number(entity.position[0]);
  const dz = Number(point[2]) - Number(entity.position[2]);
  return [dx * Math.cos(yaw) - dz * Math.sin(yaw), dx * Math.sin(yaw) + dz * Math.cos(yaw)];
}

function horizontalPrincipalAxis(entity) {
  const size = entity.authoredSize ?? entity.size;
  const yaw = Number(entity.rotation?.[0] ?? 0) * Math.PI / 180;
  return size[0] >= size[2]
    ? [Math.cos(yaw), -Math.sin(yaw)]
    : [Math.sin(yaw), Math.cos(yaw)];
}

function crossingGeometryMatches(bridge, waterway) {
  const waterSize = waterway.authoredSize ?? waterway.size;
  const bridgeSize = bridge.authoredSize ?? bridge.size;
  const [localX, localZ] = localHorizontalPoint(waterway, bridge.position);
  if (Math.abs(localX) > waterSize[0] / 2 + 0.25 || Math.abs(localZ) > waterSize[2] / 2 + 0.25) return false;

  const bridgeAxis = horizontalPrincipalAxis(bridge);
  const waterAxis = horizontalPrincipalAxis(waterway);
  const parallelDot = Math.abs(bridgeAxis[0] * waterAxis[0] + bridgeAxis[1] * waterAxis[1]);
  if (parallelDot > Math.sin(20 * Math.PI / 180)) return false;

  const bridgeSpanM = Math.max(bridgeSize[0], bridgeSize[2]);
  const waterWidthM = Math.min(waterSize[0], waterSize[2]);
  if (bridgeSpanM + 1e-6 < waterWidthM + 0.5) return false;

  const waterTopY = Number(waterway.position[1]) + Number(waterSize[1] ?? 0);
  return Math.abs(Number(bridge.position[1]) - waterTopY) <= 1;
}

function matchedCrossingCount(bridges, waterways) {
  // Multiple bridges may cross the same waterway; count each matched bridge.
  let matched = 0;
  for (const bridge of bridges) {
    let chosen = -1;
    let chosenDistance = Infinity;
    waterways.forEach((waterway, index) => {
      if (!crossingGeometryMatches(bridge, waterway)) return;
      const distance = Math.hypot(
        bridge.position[0] - waterway.position[0],
        bridge.position[2] - waterway.position[2],
      );
      if (distance < chosenDistance) {
        chosen = index;
        chosenDistance = distance;
      }
    });
    if (chosen >= 0) matched += 1;
  }
  return matched;
}

function excessiveHeterogeneousStack(entities) {
  const cells = new Map();
  for (const [id, entity] of entities) {
    if (STRUCTURAL_STACK_ROLES.has(entity.role)) continue;
    const x = Number(entity.position?.[0]);
    const z = Number(entity.position?.[2]);
    if (!Number.isFinite(x) || !Number.isFinite(z)) continue;
    const key = Math.round(x * 4) + ':' + Math.round(z * 4);
    const group = cells.get(key) ?? [];
    group.push({
      id,
      signature: entity.semanticId ?? entity.entityCode ?? entity.kind ?? entity.role ?? id,
    });
    cells.set(key, group);
  }
  let worst = null;
  for (const group of cells.values()) {
    const heterogeneous = new Set(group.map((item) => item.signature)).size;
    if (group.length < 6 || heterogeneous < 4) continue;
    if (!worst || group.length > worst.entities || (group.length === worst.entities && heterogeneous > worst.heterogeneous)) {
      worst = { entities: group.length, heterogeneous };
    }
  }
  return worst;
}

const NON_SOLID_SEMANTICS = /(?:crosswalk|floor|ground|parking|path|plaza|road|sidewalk|terrain|water_plane)/u;

function isAncestor(ancestorId, entity, entities) {
  let parentId = entity.parentId;
  const visited = new Set();
  while (parentId && !visited.has(parentId)) {
    if (parentId === ancestorId) return true;
    visited.add(parentId);
    parentId = entities.get(parentId)?.parentId ?? null;
  }
  return false;
}

function isCollisionSolid(entity) {
  if (STRUCTURAL_STACK_ROLES.has(entity.role)) return false;
  if (NON_SOLID_SEMANTICS.test(String(entity.semanticId ?? ''))) return false;
  return entity.origin === 'explicit';
}

function intendedContactPairs(compiled) {
  const pairs = new Set();
  for (const statement of compiled?.ast?.statements ?? []) {
    if (statement.type === 'relation' && ['on', 'sit', 'lay', 'kne'].includes(statement.relation)) {
      pairs.add([statement.subject, statement.target].sort().join('|'));
    }
    if (statement.type !== 'relationGroup') continue;
    for (const relation of statement.relations ?? []) {
      if (!['on', 'sit', 'lay', 'kne'].includes(relation.relation)) continue;
      pairs.add([statement.subject, relation.target].sort().join('|'));
    }
  }
  return pairs;
}

function auditExplicitMeshSpace(compiled, entities) {
  const solids = [...entities.values()].filter(isCollisionSolid).sort((a, b) => a.id.localeCompare(b.id));
  const intended = intendedContactPairs(compiled);
  const collisions = [];
  for (let leftIndex = 0; leftIndex < solids.length; leftIndex += 1) {
    const left = solids[leftIndex];
    for (let rightIndex = leftIndex + 1; rightIndex < solids.length; rightIndex += 1) {
      const right = solids[rightIndex];
      if (isAncestor(left.id, right, entities) || isAncestor(right.id, left, entities)) continue;
      if (intended.has([left.id, right.id].sort().join('|'))) continue;
      const depths = [
        Math.min(left.bounds.maxX, right.bounds.maxX) - Math.max(left.bounds.minX, right.bounds.minX),
        Math.min(left.bounds.maxY, right.bounds.maxY) - Math.max(left.bounds.minY, right.bounds.minY),
        Math.min(left.bounds.maxZ, right.bounds.maxZ) - Math.max(left.bounds.minZ, right.bounds.minZ),
      ];
      // Preserve flush support/wall snapping but reject meaningful solid
      // interpenetration on all three axes.
      if (depths.every((depth) => depth > 0.08)) {
        collisions.push({ left: left.id, right: right.id, overlapM: depths.map((value) => Math.round(value * 1000) / 1000) });
      }
    }
  }

  const boundaryEscapes = [];
  for (const entity of solids) {
    const parent = entity.parentId ? entities.get(entity.parentId) : null;
    if (!parent || parent.role !== 'room') continue;
    const roomBaseY = Number(parent.position?.[1] ?? parent.bounds.minY);
    const roomTopY = roomBaseY + Math.max(2.8, Number(parent.authoredSize?.[1] ?? 0));
    if (!footprintInsideXz(entity.bounds, parent.bounds, 0.15)
      || entity.bounds.minY < roomBaseY - 0.15
      || entity.bounds.maxY > roomTopY + 0.15) {
      boundaryEscapes.push({ entity: entity.id, boundary: parent.id });
    }
  }
  return { collisions, boundaryEscapes };
}

/** Return deterministic scene metrics and quality issues without throwing. */
export function evaluateAgentSceneQuality(prompt, compiled) {
  const requirements = inferAgentQualityRequirements(prompt);
  const scene = compiled?.scene ?? {};
  const entities = representativeEntities(scene, compiled?.worldState);
  const roomIds = new Set();
  const floorLevels = new Set();
  const semanticTypes = new Set();
  const bridges = [];
  const waterways = [];
  const hills = [];
  const rooms = [];
  const courtyards = [];
  const roads = [];
  const infrastructureTypes = new Set();
  const entityCodes = new Set();
  for (const [id, entity] of entities) {
    const semantic = String(entity.semanticId ?? '');
    const searchText = entitySearchText(entity);
    if (entity.role === 'room' || semantic.includes('building.room')) {
      roomIds.add(id);
      rooms.push(entity);
    }
    if ((entity.role === 'floor' || entity.role === 'room') && Number.isFinite(Number(entity.floor))) {
      floorLevels.add(Number(entity.floor));
    }
    if (entity.semanticId || entity.entityCode) semanticTypes.add(entity.semanticId ?? entity.entityCode);
    if (semantic.includes('bridge')) bridges.push(entity);
    if (semantic.includes('water_plane')) waterways.push(entity);
    if (semantic.includes('terrain.hill')) hills.push(entity);
    if (/\bcourtyard\b/u.test(searchText)) courtyards.push(entity);
    if (entity.entityCode) entityCodes.add(entity.entityCode);
    if (entity.role === 'road' || semantic.includes('road')) roads.push(entity);
    if (entity.infrastructureType) infrastructureTypes.add(entity.infrastructureType);
  }
  let manifestStories = 0;
  let pcgContextSpanM = 0;
  let pcgContextRules = 0;
  const pcgContextRootIds = new Set();
  for (const rule of compiled?.resolutionManifest?.rules ?? []) {
    if (Number.isFinite(Number(rule.storiesAbove))) manifestStories = Math.max(manifestStories, Number(rule.storiesAbove));
    const widthM = Number(rule.context?.widthM ?? rule.context?.bounds?.widthM ?? 0);
    const depthM = Number(rule.context?.depthM ?? rule.context?.bounds?.depthM ?? 0);
    if (widthM > 0 && depthM > 0) {
      pcgContextRules += 1;
      pcgContextSpanM = Math.max(pcgContextSpanM, Math.min(widthM, depthM));
      if (rule.rootId) pcgContextRootIds.add(rule.rootId);
    }
  }
  const focalCameras = (scene.cameras ?? []).filter((camera) =>
    camera?.target && !pcgContextRootIds.has(camera.target)).length;
  const matchedCrossings = matchedCrossingCount(bridges, waterways);
  const supportedHillBuildings = hills.reduce((count, hill) => {
    const topY = hill.bounds.maxY;
    const supported = [...entities.values()].some((entity) => {
      if (entity.id === hill.id || !footprintInsideXz(entity.bounds, hill.bounds, 0.25)) return false;
      const semantic = String(entity.semanticId ?? '');
      const isBuildingScale = semantic.includes('building.')
        || semantic.includes('building.room')
        || /(?:home|house|cabin|observatory|residence)/u.test(entitySearchText(entity));
      const intendedResident = !requirements.hillResidentName
        || entitySearchText(entity).includes(requirements.hillResidentName);
      return isBuildingScale && intendedResident && Math.abs(Number(entity.position[1]) - topY) <= 0.5;
    });
    return count + Number(supported);
  }, 0);
  const destinationMetrics = requirements.destinationContracts.map((contract) => {
    const candidates = [...entities.values()].filter((entity) => contract.entity.test(entitySearchText(entity)));
    const largestAreaM2 = candidates.reduce((largest, entity) => Math.max(largest, entityFootprintAreaM2(entity)), 0);
    const validCandidates = candidates.filter((entity) => destinationEnvelopePasses(entity, contract));
    const largestSizeM = candidates
      .map((entity) => entity.authoredSize ?? entity.size)
      .sort((left, right) => (right[0] * right[2]) - (left[0] * left[2]))[0] ?? [0, 0, 0];
    return {
      id: contract.id,
      candidates: candidates.length,
      validCandidates: validCandidates.length,
      largestAreaM2,
      largestSizeM,
      minimumAreaM2: contract.minimumAreaM2,
      minimumSizeM: [contract.minimumWidthM, contract.minimumHeightM, contract.minimumDepthM],
    };
  });
  // East/west polarity is required: east destinations must sit on +X, west on -X.
  const eastCandidates = requirements.directionalDestinations
    ? [...entities.values()].filter((entity) =>
      requirements.directionalDestinations.east.test(entitySearchText(entity))
      && Number(entity.position[0]) > 0)
    : [];
  const westCandidates = requirements.directionalDestinations
    ? [...entities.values()].filter((entity) =>
      requirements.directionalDestinations.west.test(entitySearchText(entity))
      && Number(entity.position[0]) < 0)
    : [];
  const directionalSpanM = eastCandidates.length && westCandidates.length
    ? Math.min(...eastCandidates.map((entity) => Number(entity.position[0])))
      - Math.max(...westCandidates.map((entity) => Number(entity.position[0])))
    : 0;
  const courtyardRoomSides = courtyards.reduce(
    (largest, courtyard) => Math.max(largest, courtyardRoomSideCount(courtyard, rooms)),
    0,
  );
  const propFamilies = familyIdsForCodes(entityCodes);
  const locationPrograms = requirements.worldFidelity.locationPrograms.map((program) => {
    const roots = [...entities.values()].filter((entity) => program.mention.test(entitySearchText(entity)));
    const scopedCodes = new Set();
    for (const root of roots) {
      for (const entity of entities.values()) {
        if ((entity.id === root.id || entity.id.startsWith(root.id + '.')) && entity.entityCode) {
          scopedCodes.add(entity.entityCode);
        }
      }
    }
    const families = familyIdsForCodes(scopedCodes).filter((family) => program.families.includes(family));
    return Object.freeze({ id: program.id, roots: roots.length, families: Object.freeze(families) });
  });
  const authoredMaterials = new Set(
    (compiled?.ast?.statements ?? []).filter((statement) => statement.type === 'material').map((statement) => statement.material),
  );
  const meshSpace = auditExplicitMeshSpace(compiled, entities);
  const lightFixtures = [...entities.values()].filter((entity) =>
    /(?:lamp|lantern|light)/u.test(String(entity.semanticId ?? ''))).length;
  const extras = [...entities.values()].filter((entity) =>
    String(entity.semanticId ?? '') === 'actor.person.extra').length;
  const personIds = new Set([...entities.values()]
    .filter((entity) => String(entity.semanticId ?? '').startsWith('actor.person'))
    .map((entity) => entity.id));
  const personShots = (scene.cameras ?? []).filter((camera) => personIds.has(camera?.target)).length;
  const metrics = Object.freeze({
    rooms: roomIds.size,
    stories: Math.max(floorLevels.size, manifestStories),
    cameras: Array.isArray(scene.cameras) ? scene.cameras.length : 0,
    pcgContextRules,
    pcgContextSpanM,
    focalCameras,
    entities: entities.size,
    semanticTypes: semanticTypes.size,
    bridges: bridges.length,
    waterways: waterways.length,
    matchedCrossings,
    supportedHillBuildings,
    directionalSpanM,
    directionalEastCandidates: eastCandidates.length,
    directionalWestCandidates: westCandidates.length,
    destinations: Object.freeze(destinationMetrics),
    courtyards: courtyards.length,
    courtyardRoomSides,
    roads: roads.length,
    infrastructureTypes: infrastructureTypes.size,
    propFamilies: propFamilies.length,
    propFamilyIds: Object.freeze(propFamilies),
    locationPrograms: Object.freeze(locationPrograms),
    authoredMaterials: Object.freeze([...authoredMaterials].sort()),
    meshCollisions: meshSpace.collisions.length,
    boundaryEscapes: meshSpace.boundaryEscapes.length,
    lightFixtures,
    extras,
    personShots,
  });
  const issues = [];
  if (requirements.minimumLightFixtures > metrics.lightFixtures) {
    issues.push({ check: 'night-lighting', expected: requirements.minimumLightFixtures, actual: metrics.lightFixtures });
  }
  if (requirements.minimumExtras > metrics.extras) {
    issues.push({ check: 'extras', expected: requirements.minimumExtras, actual: metrics.extras });
  }
  if (requirements.minimumPersonShots > metrics.personShots) {
    issues.push({ check: 'person-shot', expected: requirements.minimumPersonShots, actual: metrics.personShots });
  }
  if (requirements.minimumRooms > metrics.rooms) {
    issues.push({ check: 'rooms', expected: requirements.minimumRooms, actual: metrics.rooms });
  }
  if (requirements.minimumStories > metrics.stories) {
    issues.push({ check: 'stories', expected: requirements.minimumStories, actual: metrics.stories });
  }
  if (requirements.minimumCameras > metrics.cameras) {
    issues.push({ check: 'cameras', expected: requirements.minimumCameras, actual: metrics.cameras });
  }
  if (requirements.minimumPcgContextSpanM > metrics.pcgContextSpanM) {
    issues.push({
      check: 'pcg-context-span-m',
      expected: requirements.minimumPcgContextSpanM,
      actual: Math.round(metrics.pcgContextSpanM * 1000) / 1000,
      unit: 'm',
    });
  }
  if (requirements.minimumFocalCameras > metrics.focalCameras) {
    issues.push({ check: 'focal-cameras', expected: requirements.minimumFocalCameras, actual: metrics.focalCameras });
  }
  if (requirements.minimumBridges > metrics.bridges) {
    issues.push({ check: 'bridges', expected: requirements.minimumBridges, actual: metrics.bridges });
  }
  if (requirements.minimumWaterways > metrics.waterways) {
    issues.push({ check: 'waterways', expected: requirements.minimumWaterways, actual: metrics.waterways });
  }
  if (requirements.requiresCrossingTopology) {
    // Every requested bridge must match a crossing-compatible waterway (shared ok).
    const expected = requirements.minimumBridges;
    if (metrics.matchedCrossings < expected) {
      issues.push({ check: 'crossing-topology', expected, actual: metrics.matchedCrossings });
    }
  }
  if (requirements.requiresHillSupport && metrics.supportedHillBuildings < 1) {
    issues.push({ check: 'hill-support', expected: 1, actual: metrics.supportedHillBuildings });
  }
  if (requirements.minimumDirectionalSpanM > metrics.directionalSpanM) {
    issues.push({ check: 'directional-span-m', expected: requirements.minimumDirectionalSpanM, actual: Math.round(metrics.directionalSpanM * 100) / 100 });
  }
  if (requirements.minimumCourtyards > metrics.courtyards) {
    issues.push({ check: 'courtyard', expected: requirements.minimumCourtyards, actual: metrics.courtyards });
  }
  if (requirements.minimumCourtyardRoomSides > metrics.courtyardRoomSides) {
    issues.push({ check: 'courtyard-room-ring', expected: requirements.minimumCourtyardRoomSides, actual: metrics.courtyardRoomSides });
  }
  for (const destination of metrics.destinations) {
    if (destination.candidates === 0) {
      issues.push({ check: 'destination-' + destination.id, expected: destination.minimumAreaM2, actual: 0, unit: 'm2' });
    } else if (destination.largestAreaM2 + 1e-6 < destination.minimumAreaM2) {
      issues.push({
        check: 'destination-' + destination.id + '-area-m2',
        expected: destination.minimumAreaM2,
        actual: Math.round(destination.largestAreaM2 * 100) / 100,
        unit: 'm2',
      });
    } else if (destination.validCandidates === 0) {
      issues.push({
        check: 'destination-' + destination.id + '-envelope',
        expected: destination.minimumSizeM,
        actual: destination.largestSizeM,
        unit: 'm',
      });
    }
  }
  if (requirements.worldFidelity.minimumPropFamilies > metrics.propFamilies) {
    issues.push({ check: 'prop-family-variety', expected: requirements.worldFidelity.minimumPropFamilies, actual: metrics.propFamilies });
  }
  for (const location of metrics.locationPrograms) {
    if (requirements.worldFidelity.minimumFamiliesPerLocation > location.families.length) {
      issues.push({
        check: 'location-program-' + location.id,
        expected: requirements.worldFidelity.minimumFamiliesPerLocation,
        actual: location.families.length,
      });
    }
  }
  if (requirements.worldFidelity.minimumRoads > metrics.roads) {
    issues.push({ check: 'travel-road-network', expected: requirements.worldFidelity.minimumRoads, actual: metrics.roads });
  }
  if (requirements.worldFidelity.minimumInfrastructureTypes > metrics.infrastructureTypes) {
    issues.push({ check: 'travel-infrastructure-variety', expected: requirements.worldFidelity.minimumInfrastructureTypes, actual: metrics.infrastructureTypes });
  }
  for (const material of requirements.worldFidelity.materialCodes) {
    if (!authoredMaterials.has(material)) issues.push({ check: 'material-' + material, expected: 1, actual: 0 });
  }
  if (requirements.fullActivation && metrics.entities < 10) {
    issues.push({ check: 'activation-entities', expected: 10, actual: metrics.entities });
  }
  if (requirements.fullActivation && metrics.semanticTypes < 5) {
    issues.push({ check: 'activation-variety', expected: 5, actual: metrics.semanticTypes });
  }
  if (!requirements.allowStacking) {
    const stack = excessiveHeterogeneousStack(entities);
    if (stack) issues.push({ check: 'xz-stack', expected: 5, actual: stack.entities, heterogeneous: stack.heterogeneous });
    else if (meshSpace.collisions.length) {
      issues.push({ check: 'mesh-overlap', expected: 0, actual: meshSpace.collisions.length, pairs: meshSpace.collisions.slice(0, 4) });
    }
    if (meshSpace.boundaryEscapes.length) {
      issues.push({ check: 'space-boundary', expected: 0, actual: meshSpace.boundaryEscapes.length, entities: meshSpace.boundaryEscapes.slice(0, 4) });
    }
  }
  if (requirements.fullActivation && !requirements.allowSubgrade) {
    const buried = [...entities.values()].filter((entity) => {
      if (STRUCTURAL_STACK_ROLES.has(entity.role)) return false;
      const y = Number(entity.position?.[1]);
      return Number.isFinite(y) && y < -4;
    }).length;
    if (buried) issues.push({ check: 'buried-content', expected: 0, actual: buried });
  }
  return Object.freeze({ requirements, metrics, issues: Object.freeze(issues) });
}

export class AgentQualityError extends Error {
  constructor(report) {
    const detail = report.issues
      .map((issue) => issue.check + '=' + issue.actual + '/' + issue.expected)
      .join('; ');
    const checks = new Set(report.issues.map((issue) => issue.check));
    const actions = [];
    if (checks.has('night-lighting')) actions.push('add practical lp lamp fixtures near the focal area so the night scene stays readable');
    if (checks.has('extras')) actions.push('place the requested number of X background extras near the focal area');
    if (checks.has('person-shot')) actions.push('author the named cast with C lines and aim at least one K close shot directly at a named person');
    if (checks.has('rooms')) actions.push('materialize the requested distinct rooms with room/building assemblies');
    if (checks.has('stories')) actions.push('use a multi-story assembly with the requested realized story count');
    if (checks.has('cameras')) actions.push('author at least one requested K camera line');
    if (checks.has('pcg-context-span-m')) actions.push('surround the explicit keyed details with seeded PCG spanning at least 402.336 m on both X and Z');
    if (checks.has('focal-cameras')) actions.push('target at least one K shot on a keyed focal entity instead of the PCG context root');
    if (checks.has('bridges')) actions.push('materialize every requested bridge as a bridge-scale mesh');
    if (checks.has('waterways')) actions.push('materialize every requested river or stream as a distinct measured waterway');
    if (checks.has('crossing-topology')) actions.push('center one bridge on each distinct waterway and make its span exceed the water width');
    if (checks.has('hill-support')) actions.push('place the hill at its base elevation and set the supported building base exactly on the calculated hill top');
    if (checks.has('directional-span-m')) actions.push('preserve east as +X and west as -X with the requested regional separation');
    if (checks.has('courtyard')) actions.push('materialize the named courtyard as a measured floor or plaza entity');
    if (checks.has('courtyard-room-ring')) actions.push('place non-overlapping practice rooms on at least three distinct sides of the courtyard');
    if ([...checks].some((check) => check.startsWith('destination-'))) actions.push('represent each named destination with a building- or room-scale assembly rather than a lone prop');
    if (checks.has('prop-family-variety')) actions.push('add bounded catalog props across distinct functional families instead of repeating one prop class');
    if ([...checks].some((check) => check.startsWith('location-program-'))) actions.push('give each named location at least two useful prop families inside its stable-ID scope');
    if (checks.has('travel-road-network')) actions.push('use a connected stl() or path() road network with at least four measured segments');
    if (checks.has('travel-infrastructure-variety')) actions.push('add context-appropriate sidewalks, crossings, parking, lighting, stops, hydrants, or signs');
    if ([...checks].some((check) => check.startsWith('material-'))) actions.push('apply the explicitly requested catalog materials with M lines to stable targets');
    if (checks.has('activation-entities') || checks.has('activation-variety')) actions.push('activate more varied renderable world content');
    if (checks.has('xz-stack')) actions.push('spread heterogeneous entities across distinct XZ positions or solver-managed interiors');
    if (checks.has('mesh-overlap')) actions.push('separate solid mesh envelopes unless an on/sit/lay/kne relation or intentional parent-child snap declares contact');
    if (checks.has('space-boundary')) actions.push('keep child mesh bounds inside their room or site boundary with usable wall and circulation clearance');
    if (checks.has('buried-content')) actions.push('keep ground-level site content at @x,0,z and reserve negative Y for requested below-grade spaces');
    super('Compiled scene fails the deterministic brief-quality gate (' + detail + '). Regenerate and ' + actions.join('; ') + '.');
    this.name = 'AgentQualityError';
    this.code = 'QUALITY_UNDERSPECIFIED';
    this.site = 'DOC';
    this.report = report;
    this.repairLine = 'E! DOC quality-under-specified ' + report.issues
      .map((issue) => issue.check + '=' + issue.actual + '/' + issue.expected)
      .join(' ');
  }
}

function assertAgentSceneQuality(prompt, compiled) {
  const report = evaluateAgentSceneQuality(prompt, compiled);
  if (report.issues.length) throw new AgentQualityError(report);
  return report;
}

function aggregateUsage(records, attempts) {
  if (records.length !== attempts || records.some((usage) => !usage)) return null;
  const fields = ['inputTokens', 'outputTokens', 'totalTokens', 'cachedTokens', 'costUsdTicks'];
  const total = {};
  for (const field of fields) {
    const values = records.map((usage) => usage[field]);
    total[field] = values.every((value) => typeof value === 'number' && Number.isFinite(value))
      ? values.reduce((sum, value) => sum + value, 0)
      : null;
  }
  total.attempts = attempts;
  return total;
}

function decorateAgent(agent, usageRecords, retentionRecords, attempts, retryWarning) {
  return {
    ...agent,
    warnings: retryWarning ? [retryWarning, ...(agent.warnings ?? [])] : agent.warnings ?? [],
    usage: aggregateUsage(usageRecords, attempts),
    generationAttempts: attempts,
    zeroDataRetention: retentionRecords.length > 0 && retentionRecords.every(Boolean),
  };
}

function validationFeedbackFromError(error) {
  const site = String(error?.site ?? 'DOC').slice(0, 80);
  const lineMatch = /:(\d+)$/u.exec(site);
  return {
    code: String(error?.code ?? 'VALIDATION_FAILED').slice(0, 80),
    description: String(error?.message ?? 'Deterministic validation failed').slice(0, 500),
    message: String(error?.message ?? 'Deterministic validation failed').slice(0, 500),
    site,
    lineNumber: lineMatch ? Number(lineMatch[1]) : null,
    suggestion: error?.suggestion ? String(error.suggestion).slice(0, 80) : null,
    repairLine: error?.repairLine ? String(error.repairLine).slice(0, 500) : null,
  };
}

function escapeRegExp(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/gu, '\\$&');
}

/**
 * Three failed E! repairs terminate deterministically.  When the validator
 * supplied sugg=, the engine may make that one substitution and must expose it
 * on the result; no silent correction and no unbounded loop.
 */
function applyEngineSuggestion(source, error) {
  const suggestion = error?.suggestion ?? /(?:^|\s)sugg=([^\s]+)/u.exec(error?.repairLine ?? '')?.[1];
  if (!suggestion || !error?.site?.startsWith('P:')) return null;
  const id = error.site.slice(2);
  const pattern = new RegExp('(^|\\n)([ \\t]*(?:D[ \\t]+add[ \\t]+)?P[ \\t]+)([^ \\t\\r\\n]+)([ \\t]+' + escapeRegExp(id) + '(?:[ \\t]|$))', 'u');
  const match = pattern.exec(source);
  if (!match) return null;
  const correctedSource = source.slice(0, match.index) + match[1] + match[2] + suggestion + match[4] + source.slice(match.index + match[0].length);
  return {
    source: correctedSource,
    site: error.site,
    from: match[3],
    to: suggestion,
    repairLine: error.repairLine,
    loud: true,
  };
}

export class AgentValidationError extends Error {
  constructor(cause, agent) {
    super(cause.message, { cause });
    this.name = 'AgentValidationError';
    this.code = cause.code;
    this.repairLine = cause.repairLine;
    this.agent = agent;
  }
}

export async function generateValidatedScene({
  apiKey,
  prompt,
  registry,
  traceId,
  generate = generateSpatialLangWithGrok,
}) {
  const usageRecords = [];
  const retentionRecords = [];
  let validationFeedback = null;
  let retryWarning = null;
  const promptRisk = scanUserPrompt(prompt);

  for (let attempt = 1; attempt <= MAX_GENERATION_ATTEMPTS; attempt += 1) {
    let agent;
    try {
      agent = await generate({
        apiKey,
        prompt,
        registry,
        traceId: attempt === 1 ? traceId : traceId + '-retry-' + attempt,
        validationFeedback,
      });
    } catch (error) {
      if (error.usage) usageRecords.push(error.usage);
      if (typeof error.zeroDataRetention === 'boolean') retentionRecords.push(error.zeroDataRetention);
      if (attempt < MAX_GENERATION_ATTEMPTS && RETRYABLE_PROVIDER_ERRORS.has(error.code)) {
        retryWarning = PROVIDER_RETRY_WARNING;
        validationFeedback = null;
        continue;
      }
      throw error;
    }
    usageRecords.push(agent.usage);
    retentionRecords.push(agent.zeroDataRetention);

    try {
      // Security scan before compile — never execute hostile model payloads.
      assertSafeAgentSource(agent.source);
      // Strip any model-claimed spatial query answers; engine recompute only (MCG-AGENT-NO-TRUST-QUERY).
      const safeAgent = {
        ...agent,
        queryResults: undefined,
        queries: undefined,
        spatialAnswers: undefined,
      };
      const compiled = compileSpatialLang(safeAgent.source, registry);
      assertAgentSceneQuality(prompt, compiled);
      // compiled.scene.queries are always from runSpatialQuery after geometry finalization.
      const decorated = decorateAgent(safeAgent, usageRecords, retentionRecords, attempt, retryWarning);
      if (promptRisk.risky) {
        decorated.warnings = [
          'User prompt flagged for injection-like content; output still locally validated.',
          ...(decorated.warnings ?? []),
        ];
        decorated.promptRiskFlags = promptRisk.flags;
      }
      decorated.queryPolicy = 'engine-only';
      return {
        agent: decorated,
        compiled,
        queryPolicy: 'engine-only',
      };
    } catch (error) {
      if (error instanceof AgentQualityError) {
        if (attempt === MAX_GENERATION_ATTEMPTS) {
          throw new AgentValidationError(
            error,
            decorateAgent(agent, usageRecords, retentionRecords, attempt, retryWarning),
          );
        }
        retryWarning = QUALITY_RETRY_WARNING;
        validationFeedback = validationFeedbackFromError(error);
        continue;
      }
      if (error instanceof AgentSecurityError) {
        if (attempt === MAX_GENERATION_ATTEMPTS) {
          throw new AgentValidationError(
            error,
            decorateAgent(agent, usageRecords, retentionRecords, attempt, retryWarning),
          );
        }
        retryWarning = VALIDATION_RETRY_WARNING;
        validationFeedback = validationFeedbackFromError(error);
        continue;
      }
      if (!(error instanceof SpatialLangSyntaxError) && !(error instanceof SpatialLangSemanticError)) throw error;
      if (attempt === MAX_GENERATION_ATTEMPTS) {
        const substitution = applyEngineSuggestion(agent.source, error);
        if (substitution) {
          try {
            assertSafeAgentSource(substitution.source);
            const compiled = compileSpatialLang(substitution.source, registry);
            const decorated = decorateAgent(
              { ...agent, source: substitution.source },
              usageRecords,
              retentionRecords,
              attempt,
              retryWarning,
            );
            assertAgentSceneQuality(prompt, compiled);
            decorated.warnings = [
              'ENGINE SUBSTITUTION after three failed E! repairs: ' + substitution.site + ' ' + substitution.from + '→' + substitution.to + '.',
              ...(decorated.warnings ?? []),
            ];
            decorated.engineSubstitution = substitution;
            decorated.queryPolicy = 'engine-only';
            return { agent: decorated, compiled, queryPolicy: 'engine-only', engineSubstitution: substitution };
          } catch (substitutionError) {
            if (substitutionError instanceof AgentQualityError) {
              throw new AgentValidationError(
                substitutionError,
                decorateAgent(
                  { ...agent, source: substitution.source },
                  usageRecords,
                  retentionRecords,
                  attempt,
                  retryWarning,
                ),
              );
            }
            // If the deterministic substitution does not produce a valid world,
            // surface the original hard failure; never attempt another repair.
          }
        }
        throw new AgentValidationError(
          error,
          decorateAgent(agent, usageRecords, retentionRecords, attempt, retryWarning),
        );
      }
      retryWarning = VALIDATION_RETRY_WARNING;
      validationFeedback = validationFeedbackFromError(error);
    }
  }

  throw new Error('Generation attempt invariant failed');
}
