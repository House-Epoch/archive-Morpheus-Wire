/**
 * Camera shot compiler — turns K statements into concrete eye/look/fov shots.
 */

import {
  INTERIOR_CLEAR_HEIGHT_M,
  INTERIOR_STOREY_HEIGHT_M,
} from '../pcg/interiors.mjs';

const DEG = Math.PI / 180;
const CAMERA_VIEWPORT_ASPECT = 16 / 9;
export const INTERIOR_CAMERA_METRICS = Object.freeze({
  clearHeightM: INTERIOR_CLEAR_HEIGHT_M,
  storeyHeightM: INTERIOR_STOREY_HEIGHT_M,
  lookHeightM: 1.15,
  // Keep room views at a shallow architectural perspective.  This clears
  // shared walls in multi-room plans without turning every close shot into
  // the steeper floor-plan view reserved for cut().
  pitchDeg: 22,
  fovDeg: 50,
  minimumDistanceM: 4.6,
  distanceScale: 0.95,
});
export const PERSON_CLOSE_CAMERA_METRICS = Object.freeze({
  fovDeg: 42,
  fitMargin: 1.35,
  minimumDistanceM: 3.25,
  yawOffsetDeg: 35,
  pitchDeg: 6,
});
const ROOM_CAMERA_KIND_ORDER = Object.freeze(['kit', 'liv', 'off', 'bth', 'rm']);

function roomCameraRank(entity) {
  const segment = String(entity?.id ?? '').split('.').at(-1) ?? '';
  const inferredKind = String(entity?.roomKind ?? segment).replace(/[0-9]+$/u, '');
  const rank = ROOM_CAMERA_KIND_ORDER.indexOf(inferredKind);
  return rank === -1 ? ROOM_CAMERA_KIND_ORDER.length : rank;
}

// Natural land cover, relief, and vegetation deliberately span the reserved
// settlement context. They stay out of a rule root's framing envelope so the
// camera maps to the built fabric rather than a mile of negative space.
function isNaturalFramingRole(role) {
  const value = String(role ?? '');
  return value.startsWith('terrain-') || value === 'vegetation';
}

function entityAnchor(entities, id) {
  const e = entities.get(id);
  if (!e || e.deleted) return null;
  // Settlement roots carry an occupied-core focus envelope stamped by the PCG
  // solve. It already includes readable margin, so it replaces descendant
  // aggregation entirely.
  if (Array.isArray(e.focusEnvelopeM) && Array.isArray(e.focusCenterM)) {
    const size = e.focusEnvelopeM.map((value) => Math.max(0.1, Math.abs(Number(value) || 0.1)));
    const center = e.focusCenterM.map((value) => Number(value) || 0);
    const baseY = center[1] - size[1] / 2;
    return {
      id,
      position: [center[0], baseY, center[2]],
      top: [center[0], baseY + size[1], center[2]],
      center,
      size,
      kind: 'settlement',
      semanticId: e.semanticId ?? null,
      role: 'settlement',
      floor: null,
      rotation: [0, 0, 0],
      interiorRoom: null,
      cutawayCenterM: [center[0], center[2]],
      cutawayEnvelopeM: [size[0], size[2]],
      framingEntityIds: [id],
      focusFraming: true,
    };
  }
  const isRuleRoot = e.role === 'assembly-root';
  const members = [e];
  if (e.role !== 'room') {
    for (const candidate of entities.values()) {
      if (candidate.deleted || candidate.id === id) continue;
      if (isRuleRoot && isNaturalFramingRole(candidate.role)) continue;
      let parentId = candidate.parentId;
      const visited = new Set();
      while (parentId && !visited.has(parentId)) {
        if (parentId === id) {
          members.push(candidate);
          break;
        }
        visited.add(parentId);
        parentId = entities.get(parentId)?.parentId ?? null;
      }
    }
  }
  const memberBounds = members.map((member) => {
    const size = member.size ?? [1, member.kind === 'person' ? 1.8 : 1, 1];
    return {
      min: [member.position[0] - size[0] / 2, member.position[1], member.position[2] - size[2] / 2],
      max: [member.position[0] + size[0] / 2, member.position[1] + size[1], member.position[2] + size[2] / 2],
    };
  });
  const aggregateMin = [0, 1, 2].map((axis) => Math.min(...memberBounds.map((bounds) => bounds.min[axis])));
  const aggregateMax = [0, 1, 2].map((axis) => Math.max(...memberBounds.map((bounds) => bounds.max[axis])));
  const aggregateSize = aggregateMax.map((value, axis) => value - aggregateMin[axis]);
  const aggregateCenter = aggregateMax.map((value, axis) => (value + aggregateMin[axis]) / 2);
  const physicalHeight = e.size?.[1] ?? (e.kind === 'person' ? 1.8 : 1);
  const isRoom = e.role === 'room';
  const containingRoom = isRoom
    ? e
    : (e.roomId ? entities.get(e.roomId) : null);
  const interiorRoom = containingRoom?.role === 'room'
    ? {
        id: containingRoom.id,
        floor: containingRoom.floor ?? e.floor ?? 0,
        size: [
          containingRoom.size?.[0] ?? 4.5,
          Math.max(INTERIOR_CAMERA_METRICS.clearHeightM, containingRoom.size?.[1] ?? 0),
          containingRoom.size?.[2] ?? 4.5,
        ],
      }
    : null;
  // Room entities are represented by thin floor slabs. Camera framing needs the
  // occupied room volume, not the slab's 12 cm preview height.
  const h = isRoom ? Math.max(INTERIOR_CAMERA_METRICS.clearHeightM, physicalHeight) : physicalHeight;
  const centerY = isRoom
    ? e.position[1] + Math.min(INTERIOR_CAMERA_METRICS.lookHeightM, h * 0.5)
    : aggregateCenter[1];
  return {
    id,
    position: e.position,
    top: isRoom
      ? [e.position[0], e.position[1] + h, e.position[2]]
      : [aggregateCenter[0], aggregateMax[1], aggregateCenter[2]],
    center: isRoom ? [e.position[0], centerY, e.position[2]] : [aggregateCenter[0], centerY, aggregateCenter[2]],
    size: isRoom
      ? [e.size?.[0] ?? 1, h, e.size?.[2] ?? 1]
      : aggregateSize,
    kind: e.kind,
    semanticId: e.semanticId ?? null,
    role: e.role ?? null,
    floor: e.floor ?? null,
    rotation: [...(e.rotation ?? [0, 0, 0])],
    interiorRoom,
    cutawayCenterM: [e.position[0], e.position[2]],
    cutawayEnvelopeM: [e.size?.[0] ?? aggregateSize[0], e.size?.[2] ?? aggregateSize[2]],
    framingEntityIds: members.map((member) => member.id),
  };
}

function offsetFrom(target, yawDeg, pitchDeg, distance) {
  const yaw = yawDeg * DEG;
  const pitch = pitchDeg * DEG;
  const cy = Math.cos(pitch);
  return [
    target[0] + Math.sin(yaw) * cy * distance,
    target[1] + Math.sin(pitch) * distance,
    target[2] + Math.cos(yaw) * cy * distance,
  ];
}

function exteriorCameraRank(entity) {
  const semanticId = String(entity?.semanticId ?? '');
  // Keyed disclosures are the user's authored truth and outrank generated
  // plazas or skyline filler in local gallery coverage.
  if (entity?.origin === 'explicit' && entity?.role !== 'assembly-root') return 150;
  if (entity?.role === 'assembly-root') return 140;
  if (semanticId.includes('plaza')) return 130;
  if (semanticId.includes('skyscraper')) return 120;
  if (entity?.role === 'module') return 90;
  if (entity?.role === 'shell' || semanticId.includes('building')) return 70;
  if (entity?.role === 'road' || semanticId.includes('road')) return 60;
  return 20;
}

/** Pick meaningful targets that are also separated in world space. */
function spatiallyDistinctTargets(candidates, count) {
  const unique = [...new Map(candidates.map((entity) => [entity.id, entity])).values()]
    .sort((left, right) => exteriorCameraRank(right) - exteriorCameraRank(left) || left.id.localeCompare(right.id));
  const selected = [];
  while (selected.length < count && unique.length) {
    const next = unique
      .filter((candidate) => !selected.includes(candidate))
      .map((candidate) => {
        const minimumDistance = selected.length
          ? Math.min(...selected.map((other) => Math.hypot(
            candidate.position[0] - other.position[0],
            candidate.position[2] - other.position[2],
          )))
          : 0;
        return { candidate, score: exteriorCameraRank(candidate) * 16 + Math.min(800, minimumDistance) };
      })
      .sort((left, right) => right.score - left.score || left.candidate.id.localeCompare(right.candidate.id))[0]?.candidate;
    if (!next) break;
    selected.push(next);
  }
  return selected;
}

function entityHorizontalBounds(entity) {
  const position = entity.position ?? [0, 0, 0];
  const size = entity.size ?? [1, 1, 1];
  const width = Math.max(0.1, Math.abs(Number(size[0]) || 1));
  const depth = Math.max(0.1, Math.abs(Number(size[2]) || 1));
  const hasPath = Array.isArray(entity.pathPoints) && entity.pathPoints.length;
  const pathPoints = hasPath ? entity.pathPoints : [position];
  // Path points already describe the road's full longitudinal extent.  Only
  // add half its carriageway width; using the full path length here turns a
  // one-mile context into a needless two-mile camera envelope.
  const margin = hasPath ? width / 2 : Math.hypot(width, depth) / 2;
  return {
    minX: Math.min(...pathPoints.map((point) => point[0])) - margin,
    maxX: Math.max(...pathPoints.map((point) => point[0])) + margin,
    minZ: Math.min(...pathPoints.map((point) => point[2])) - margin,
    maxZ: Math.max(...pathPoints.map((point) => point[2])) + margin,
  };
}

/**
 * Make an exterior framing target from a group of city entities.  The scene
 * still keeps the normal target id, while the envelope tells renderers how
 * much local context the shot needs to retain.
 */
function aggregateExteriorAnchor(id, members, { center = null, horizontalSize = null, role = 'settlement' } = {}) {
  const liveMembers = members.filter((member) => member && !member.deleted);
  if (!liveMembers.length) return null;
  const horizontalBounds = liveMembers.map(entityHorizontalBounds);
  const minX = Math.min(...horizontalBounds.map((bounds) => bounds.minX));
  const maxX = Math.max(...horizontalBounds.map((bounds) => bounds.maxX));
  const minZ = Math.min(...horizontalBounds.map((bounds) => bounds.minZ));
  const maxZ = Math.max(...horizontalBounds.map((bounds) => bounds.maxZ));
  const minY = Math.min(...liveMembers.map((member) => member.position?.[1] ?? 0));
  const maxY = Math.max(...liveMembers.map((member) =>
    (member.position?.[1] ?? 0) + Math.max(0.1, Math.abs(Number(member.size?.[1]) || 1))));
  const aggregateCenter = center ?? [(minX + maxX) / 2, (minY + maxY) / 2, (minZ + maxZ) / 2];
  const size = horizontalSize
    ? [horizontalSize[0], Math.max(0.1, maxY - minY), horizontalSize[1]]
    : [Math.max(0.1, maxX - minX), Math.max(0.1, maxY - minY), Math.max(0.1, maxZ - minZ)];
  return {
    id,
    position: [aggregateCenter[0], minY, aggregateCenter[2]],
    center: aggregateCenter,
    top: [aggregateCenter[0], maxY, aggregateCenter[2]],
    size,
    kind: 'settlement',
    role,
    floor: null,
    rotation: [0, 0, 0],
    framingEntityIds: liveMembers.map((member) => member.id).sort(),
  };
}

function citySettlementGroups(entities) {
  const groups = new Map();
  const live = [...entities.values()].filter((entity) => !entity.deleted);
  for (const road of live) {
    if (road.semanticId !== 'module.city.road' || !road.ruleId) continue;
    const group = groups.get(road.ruleId) ?? { id: road.ruleId, roads: [], members: [] };
    group.roads.push(road);
    groups.set(road.ruleId, group);
  }
  for (const group of groups.values()) {
    group.members = live.filter((entity) => entity.ruleId === group.id);
  }
  // A regular road or an isolated manually placed city component is not a
  // regional settlement.  City PCG always produces a connected road network
  // with more than this minimum, keeping camera-free small scenes unchanged.
  return [...groups.values()]
    .filter((group) => group.roads.length >= 4 && group.members.length >= 8)
    .sort((left, right) =>
      right.members.length - left.members.length || left.id.localeCompare(right.id));
}

function settlementFocusCandidates(members) {
  return members.filter((entity) => {
    const semanticId = String(entity.semanticId ?? '');
    return entity.role === 'module'
      || semanticId.includes('plaza')
      || semanticId.includes('skyscraper')
      || semanticId.includes('building');
  });
}

function settlementOverviewMembers(members) {
  const urbanMembers = members.filter((entity) => {
    const semanticId = String(entity.semanticId ?? '');
    return entity.role === 'assembly-root'
      || entity.role === 'road'
      || entity.role === 'module'
      || semanticId.startsWith('module.city.')
      || semanticId.startsWith('prefab.building.');
  });
  // Preserve a usable overview for unusual catalog variants, but do not let
  // distant hills and vegetation expand the urban tour's framing envelope.
  return urbanMembers.length ? urbanMembers : members;
}

/**
 * Synthesize a bounded, deterministic regional tour only when the source did
 * not author any K statement.  One overview plus two spatially distinct local
 * views gives the static renderer something meaningful to show without
 * claiming that the source authored a camera plan.
 */
export function synthesizeSettlementTour(entities) {
  const settlement = citySettlementGroups(entities)[0];
  if (!settlement) return [];

  const overviewMembers = settlementOverviewMembers(settlement.members);
  const settlementRoot = entities.get(settlement.id);
  const focusAnchor = Array.isArray(settlementRoot?.focusEnvelopeM) && Array.isArray(settlementRoot?.focusCenterM)
    ? entityAnchor(entities, settlement.id)
    : null;
  // The synthetic aggregate target keeps its `settlement:` id convention even
  // when the occupied-core focus envelope supplies the framing.
  const overview = focusAnchor
    ? { ...focusAnchor, id: 'settlement:' + settlement.id }
    : aggregateExteriorAnchor('settlement:' + settlement.id, overviewMembers);
  if (!overview) return [];
  const overviewSpanM = Math.max(overview.size[0], overview.size[2]);
  const focusRadiusM = Math.max(48, Math.min(140, overviewSpanM * 0.08));
  const focusCandidates = settlementFocusCandidates(settlement.members);
  const focusTargets = spatiallyDistinctTargets(
    focusCandidates.length ? focusCandidates : settlement.roads,
    2,
  );
  const shots = [withFramingMetadata({
    ...compileShot('high', overview, 0, {}),
    macro: 'implicit(settlement)',
  }, overview)];

  focusTargets.forEach((target, index) => {
    const nearby = settlement.members.filter((candidate) => Math.hypot(
      candidate.position[0] - target.position[0],
      candidate.position[2] - target.position[2],
    ) <= focusRadiusM);
    const focus = aggregateExteriorAnchor(target.id, nearby.length ? nearby : [target], {
      center: [target.position[0], target.position[1] + Math.max(1, (target.size?.[1] ?? 2) / 2), target.position[2]],
      horizontalSize: [focusRadiusM * 2, focusRadiusM * 2],
      role: target.role ?? 'module',
    });
    if (!focus) return;
    const operation = index === 0 ? 'wide' : 'orbit';
    const args = operation === 'orbit' ? { a: 58 } : {};
    shots.push(withFramingMetadata({
      ...compileShot(operation, focus, index + 1, args),
      macro: 'implicit(settlement)',
    }, focus));
  });
  return shots;
}

/**
 * Fit an XZ envelope to a representative 16:9 camera without treating a
 * one-mile context as if it needed several miles of empty foreground.  The
 * diagonal is intentionally conservative for rotated footprints.
 */
function fitDistanceForEnvelope(size = [1, 1, 1], fovDeg = 50, margin = 1.18) {
  const width = Math.max(0.01, Math.abs(Number(size[0]) || 1));
  const height = Math.max(0.01, Math.abs(Number(size[1]) || 1));
  const depth = Math.max(0.01, Math.abs(Number(size[2]) || 1));
  const verticalTan = Math.tan((fovDeg * DEG) / 2);
  const horizontalFit = Math.hypot(width, depth) / (2 * verticalTan * CAMERA_VIEWPORT_ASPECT);
  const verticalFit = height / (2 * verticalTan);
  return Math.max(2.5, (Math.max(horizontalFit, verticalFit) * margin));
}

function nearestWallNormalYaw(yawDeg) {
  return Math.round(yawDeg / 90) * 90;
}

function shotBase({ operation, targetId, time, args, eye, look, fov, macro }) {
  return {
    semanticId: 'camera.shot.' + operation,
    operation,
    target: targetId,
    time: time ?? 0,
    args: args ?? {},
    eye,
    look,
    fov: fov ?? 48,
    macro: macro ?? null,
  };
}

/** Attach framing envelope metadata shared by explicit and auto-expanded shots. */
function withFramingMetadata(shot, anchor) {
  if (!anchor) return shot;
  return {
    ...shot,
    framingEnvelopeM: [...(anchor.size ?? [1, 1, 1])],
    framingEntityIds: [...(anchor.framingEntityIds ?? [anchor.id].filter(Boolean))],
  };
}

/**
 * Compile one primitive camera op against a resolved target anchor.
 */
export function compileShot(operation, target, time, args = {}) {
  const look = target.center;
  const isPerson = target.kind === 'person';
  const interiorRoom = target.role === 'room'
    ? {
        id: target.id,
        floor: target.floor ?? 0,
        size: target.size,
      }
    : target.interiorRoom;
  const orbitAngle = Number(args.a ?? args.angle ?? 35);
  const closeAngle = args.a != null || args.angle != null ? orbitAngle : 20;
  const personFitDistance = isPerson
    ? (target.size[1] / (2 * Math.tan((PERSON_CLOSE_CAMERA_METRICS.fovDeg * DEG) / 2))) * PERSON_CLOSE_CAMERA_METRICS.fitMargin
    : 0;
  const preferredPersonYaw = (target.rotation?.[0] ?? 0) + PERSON_CLOSE_CAMERA_METRICS.yawOffsetDeg;
  const personCameraYaw = isPerson && interiorRoom
    ? nearestWallNormalYaw(preferredPersonYaw)
    : preferredPersonYaw;
  const distClose = target.role === 'room'
    ? Math.max(
        INTERIOR_CAMERA_METRICS.minimumDistanceM,
        Math.hypot(target.size[0], target.size[2]) * INTERIOR_CAMERA_METRICS.distanceScale,
      )
    : isPerson
      ? Math.max(
          PERSON_CLOSE_CAMERA_METRICS.minimumDistanceM,
          personFitDistance,
          Math.max(target.size[0], target.size[2]) * 1.5,
        )
      : Math.max(2.5, Math.max(target.size[0], target.size[2]) * 1.2);
  // A landmark-wide or orbit shot is meant to establish the place around the
  // subject, not behave like a slightly looser architectural close-up.  Give
  // exterior shells/modules a measured two-building margin while preserving
  // the more intimate default for generic props and interiors.
  const exteriorContextTarget = !interiorRoom && !isPerson && (
    target.kind === 'settlement'
    || ['assembly-root', 'module', 'shell', 'settlement'].includes(target.role)
    || String(target.semanticId ?? '').includes('building')
  );
  // An occupied-core focus envelope already carries its own readable margin;
  // re-applying the two-building context multiplier would reopen the frame to
  // near-mile emptiness the envelope exists to avoid.
  const wideMargin = target.focusFraming ? 1.35 : exteriorContextTarget ? 2.6 : 1.18;
  const distWide = Math.max(
    exteriorContextTarget ? 16 : 8,
    fitDistanceForEnvelope(target.size, 55, wideMargin),
  );
  // Retain a generous minimum elevation for compact districts so their
  // overhead composition reads as a plan, while regional shots use the
  // measured fit rather than the historic multi-mile distance.
  const regionalHigh = target.kind === 'settlement'
    || target.role === 'settlement'
    || Math.max(target.size[0], target.size[2]) >= 40;
  const distHigh = Math.max(
    regionalHigh ? 110 : 14,
    fitDistanceForEnvelope(target.size, 62, regionalHigh ? 1.1 : 1.45),
  );
  const cutawayEnvelope = target.cutawayEnvelopeM ?? [target.size[0], target.size[2]];
  const distCut = Math.max(10, Math.hypot(cutawayEnvelope[0], cutawayEnvelope[1]) * 1.35);

  switch (operation) {
    case 'close':
      return {
        ...shotBase({
        operation,
        targetId: target.id,
        time,
        args,
        eye: offsetFrom(
          look,
          isPerson ? personCameraYaw : closeAngle,
          target.role === 'room'
            ? INTERIOR_CAMERA_METRICS.pitchDeg
            : isPerson ? PERSON_CLOSE_CAMERA_METRICS.pitchDeg : 8,
          distClose,
        ),
        look,
        // A room needs enough margin to show its furnishing plan after the
        // ceiling and near walls are removed. Person shots use a measured
        // head-to-toe fit and a three-quarter angle relative to body facing.
        fov: target.role === 'room'
          ? INTERIOR_CAMERA_METRICS.fovDeg
          : isPerson ? PERSON_CLOSE_CAMERA_METRICS.fovDeg : 40,
        }),
        ...(interiorRoom
          ? {
              visibility: {
                story: (interiorRoom.floor ?? 0) + 1,
                targetFloor: interiorRoom.floor ?? 0,
                targetRoomId: interiorRoom.id,
                roomEnvelopeM: [interiorRoom.size[0], interiorRoom.size[2]],
                clearHeightM: interiorRoom.size[1],
                occlusionMode: 'target-room',
                hideCeiling: true,
                hideRoof: true,
                hideOccludingNearWalls: true,
                interior: true,
              },
            }
          : {}),
      };
    case 'wide':
      return shotBase({
        operation,
        targetId: target.id,
        time,
        args,
        eye: offsetFrom(look, 40, 18, distWide),
        look,
        fov: 55,
      });
    case 'low':
      return shotBase({
        operation,
        targetId: target.id,
        time,
        args,
        eye: [look[0] + distClose * 0.7, Math.max(0.4, look[1] - 0.6), look[2] + distClose * 0.7],
        look: target.top,
        fov: 48,
      });
    case 'high':
      return {
        ...shotBase({
        operation,
        targetId: target.id,
        time,
        args,
        eye: offsetFrom(look, 42, 62, distHigh),
        look,
        fov: 62,
        }),
        // High exterior views should retain roofs: they establish building
        // mass and neighborhood rhythm.  Only an actually interior target
        // receives the same cutaway policy as a close room shot.
        ...(interiorRoom
          ? {
              visibility: {
                story: (interiorRoom.floor ?? 0) + 1,
                targetFloor: interiorRoom.floor ?? 0,
                targetRoomId: interiorRoom.id,
                roomEnvelopeM: [interiorRoom.size[0], interiorRoom.size[2]],
                clearHeightM: interiorRoom.size[1],
                occlusionMode: 'target-room',
                hideCeiling: true,
                hideRoof: true,
                hideOccludingNearWalls: true,
                interior: true,
                overhead: true,
              },
            }
          : { visibility: { overhead: true } }),
      };
    case 'orbit':
      return shotBase({
        operation,
        targetId: target.id,
        time,
        args: { ...args, a: orbitAngle },
        eye: offsetFrom(look, orbitAngle, 22, distWide * (exteriorContextTarget ? 0.98 : 0.85)),
        look,
        fov: 48,
      });
    case 'cut': {
      const requestedStory = Number(args.story);
      const story = Number.isSafeInteger(requestedStory) && requestedStory >= 1 ? requestedStory : 1;
      const baseY = target.position?.[1] ?? 0;
      const storyLook = [
        look[0],
        baseY + (story - 1) * INTERIOR_CAMERA_METRICS.storeyHeightM + 1.35,
        look[2],
      ];
      return {
        ...shotBase({
          operation,
          targetId: target.id,
          time,
          args: { ...args, story },
          eye: offsetFrom(storyLook, 42, 28, distCut),
          look: storyLook,
          fov: 50,
        }),
        cutaway: {
          mode: 'dollhouse',
          story,
          target: target.id,
          targetId: target.id,
          targetEnvelopeM: [...(target.cutawayEnvelopeM ?? [target.size[0], target.size[2]])],
          cutawayCenterM: [...(target.cutawayCenterM ?? [look[0], look[2]])],
          occlusionMode: 'target-envelope',
          hide: ['ceiling', 'roof', 'occluding-near-walls'],
          hideCeiling: true,
          hideRoof: true,
          hideOccludingNearWalls: true,
        },
        visibility: {
          story,
          targetId: target.id,
          targetEnvelopeM: [...(target.cutawayEnvelopeM ?? [target.size[0], target.size[2]])],
          cutawayCenterM: [...(target.cutawayCenterM ?? [look[0], look[2]])],
          occlusionMode: 'target-envelope',
          hideCeiling: true,
          hideRoof: true,
          hideOccludingNearWalls: true,
        },
      };
    }
    default:
      return shotBase({
        operation: 'wide',
        targetId: target.id,
        time,
        args,
        eye: offsetFrom(look, 35, 20, distWide),
        look,
        fov: 52,
      });
  }
}

/**
 * Expand auto(int|ext|orb) into a deterministic shot list.
 */
export function expandAutoMacro(kind, entities, time) {
  const live = [...entities.values()].filter((e) => !e.deleted);
  const rooms = live
    .filter((e) => e.role === 'room')
    .sort((left, right) => roomCameraRank(left) - roomCameraRank(right) || left.id.localeCompare(right.id));
  const shells = live.filter((e) => e.role === 'shell' || /^bld\d+$/.test(e.id) || e.semanticId?.includes('building'));
  const landmarks = live.filter((e) => e.role === 'module' || String(e.id).startsWith('city.'));
  const assemblyRoots = live.filter((e) => e.role === 'assembly-root');
  const people = live.filter((e) => e.kind === 'person');

  const pick = (list, n) => list.slice(0, n);
  const shots = [];
  const pushShot = (operation, anchor, args = {}, macro) => {
    if (!anchor) return;
    shots.push(withFramingMetadata({ ...compileShot(operation, anchor, time, args), macro }, anchor));
  };

  if (kind === 'int') {
    const targets = pick(rooms.length ? rooms : people, 3);
    for (const t of targets) pushShot('close', entityAnchor(entities, t.id), {}, 'auto(int)');
  } else if (kind === 'ext') {
    const targets = spatiallyDistinctTargets(
      [...assemblyRoots, ...(landmarks.length ? landmarks : []), ...shells],
      3,
    );
    for (const t of targets) pushShot('wide', entityAnchor(entities, t.id), {}, 'auto(ext)');
  } else if (kind === 'orb') {
    const targets = spatiallyDistinctTargets(
      landmarks.length ? landmarks : shells.length ? shells : live,
      3,
    );
    targets.forEach((t, i) => {
      pushShot('orbit', entityAnchor(entities, t.id), { a: 20 + i * 40 }, 'auto(orb)');
    });
  }

  if (!shots.length && live.length) {
    pushShot('wide', entityAnchor(entities, live[0].id), {}, 'auto(' + kind + ')');
  }
  return shots;
}

/**
 * Build a bounded presentation-only camera tour for PNG galleries and an
 * optional live viewer. This never changes canonical SpatialLang or authored
 * camera intent; callers opt in when preparing a UI response.
 */
export function buildPresentationTour(authoredShots, entities, { maxShots = 20 } = {}) {
  const live = [...entities.values()].filter((entity) => !entity.deleted);
  const rooms = live
    .filter((entity) => entity.role === 'room')
    .sort((left, right) => roomCameraRank(left) - roomCameraRank(right) || left.id.localeCompare(right.id));
  const settlements = citySettlementGroups(entities);
  const regionalSettlement = settlements[0] ?? null;
  const exteriorCandidates = live.filter((entity) => {
    const semanticId = String(entity.semanticId ?? '');
    if (entity.roomId || entity.role === 'room') return false;
    if (regionalSettlement) {
      // A one-mile assembly root is useful for exactly one overview.  Gallery
      // quadrants must instead orbit local buildings, plazas, and authored
      // disclosures or the whole place collapses to a few sub-pixel marks.
      return (regionalSettlement.members.includes(entity)
          || entity.id.startsWith(regionalSettlement.id + '.'))
        && entity.role !== 'assembly-root'
        && entity.role !== 'road'
        && (entity.role === 'module'
          || entity.role === 'shell'
          || semanticId.includes('building')
          || semanticId.includes('plaza'));
    }
    return (entity.role === 'module' && (!entity.parentId || semanticId.startsWith('module.city.')))
      || entity.role === 'shell'
      || (entity.role === 'assembly-root' && !entity.parentId)
      || (semanticId.includes('building') && !entity.parentId);
  });
  const exteriorTargets = spatiallyDistinctTargets(exteriorCandidates, rooms.length ? 2 : 3);
  const shots = [];
  const keys = new Set();
  const push = (shot) => {
    if (!shot || shots.length >= maxShots) return;
    const key = [
      shot.operation,
      shot.target,
      Number(shot.args?.a ?? shot.args?.angle ?? 0),
      Number(shot.args?.story ?? shot.visibility?.story ?? 0),
    ].join(':');
    if (keys.has(key)) return;
    keys.add(key);
    shots.push({ ...shot, macro: shot.macro ?? 'implicit(presentation)' });
  };
  const pushCompiled = (operation, entity, args = {}) => {
    const anchor = entityAnchor(entities, entity?.id);
    if (!anchor) return;
    push(withFramingMetadata({
      ...compileShot(operation, anchor, 0, args),
      macro: 'implicit(presentation)',
    }, anchor));
  };
  const pushAnchor = (operation, anchor, args = {}) => {
    if (!anchor) return;
    push(withFramingMetadata({
      ...compileShot(operation, anchor, 0, args),
      macro: 'implicit(presentation)',
    }, anchor));
  };

  // Lead with one honest regional overview.  The remaining views stay local
  // enough for keyed architecture, circulation, and props to remain legible.
  if (regionalSettlement) {
    pushAnchor(
      'high',
      aggregateExteriorAnchor(
        'settlement:' + regionalSettlement.id,
        settlementOverviewMembers(regionalSettlement.members),
      ),
    );
  }

  // Cover the primary exterior from four quadrants. Secondary landmarks
  // receive opposing establishing angles.
  if (exteriorTargets[0]) {
    if (!regionalSettlement) pushCompiled('high', exteriorTargets[0]);
    const primaryAnchor = entityAnchor(entities, exteriorTargets[0].id);
    if (primaryAnchor && Math.max(primaryAnchor.size[0], primaryAnchor.size[2]) < 200) {
      pushCompiled('wide', exteriorTargets[0]);
    }
  }
  exteriorTargets.forEach((target, index) => {
    if (index > 0) {
      const anchor = entityAnchor(entities, target.id);
      if (anchor && Math.max(anchor.size[0], anchor.size[2]) < 200) pushCompiled('wide', target);
    }
    const angles = index === 0 ? [35, 125, 215, 305] : [55, 235];
    for (const angle of angles) pushCompiled('orbit', target, { a: angle });
  });

  // Building dollhouse views expose each occupied level without generating an
  // unbounded image set for towers.
  if (rooms.length && exteriorTargets[0]) {
    const floorCount = Math.max(1, Math.min(3, new Set(rooms.map((room) => room.floor ?? 0)).size));
    for (let story = 1; story <= floorCount; story += 1) {
      pushCompiled('cut', exteriorTargets[0], { story });
    }
  }

  // Show each key functional room from three sides. Four rooms keeps the tour
  // complete-feeling while respecting the low-RAM response and render budget.
  for (const room of rooms.slice(0, 4)) {
    for (const angle of [25, 145, 265]) pushCompiled('close', room, { a: angle });
  }

  // Preserve authored shots after the automatic coverage and fill any spare
  // slots. Their macro/ordering remain intact when not already represented.
  for (const shot of authoredShots ?? []) {
    // The measured settlement overview above replaces a root-level authored
    // high shot in presentation mode; retaining both wastes a gallery slot on
    // an effectively identical mile-wide frame.
    if (regionalSettlement && shot.operation === 'high' && shot.target === regionalSettlement.id) continue;
    push(shot);
  }

  if (!shots.length && live.length) pushCompiled('wide', live[0]);
  return shots;
}

/**
 * Compile all camera statements into concrete shots (auto macros expanded).
 */
export function compileCameras(cameraStatements, entities, fail) {
  if (!cameraStatements.length) return synthesizeSettlementTour(entities);
  const shots = [];
  for (const statement of cameraStatements) {
    if (statement.camera === 'auto') {
      const expanded = expandAutoMacro(statement.target, entities, statement.time);
      if (!expanded.length) fail('auto camera produced no shots', 'MCG306', 'K:' + statement.line);
      shots.push(...expanded);
      continue;
    }
    const target = entityAnchor(entities, statement.target) || entityAnchor(
      // resolve via aliases is caller's job — pass resolved id only
      entities,
      statement.target,
    );
    // Caller should pass resolved target id already on statement._resolvedTarget
    const resolvedId = statement._resolvedTarget || statement.target;
    const anchor = entityAnchor(entities, resolvedId);
    if (!anchor) fail('Unresolved camera target ' + statement.target, 'MCG306', 'K:' + statement.line);
    shots.push(withFramingMetadata(
      compileShot(statement.operation ?? statement.camera, anchor, statement.time, statement.args || {}),
      anchor,
    ));
  }
  // Timeline order is chronological, while equal-time shots retain the order
  // authored in the document (including the order produced by auto macros).
  return shots
    .map((shot, sourceOrder) => ({ shot, sourceOrder }))
    .sort((a, b) => a.shot.time - b.shot.time || a.sourceOrder - b.sourceOrder)
    .map(({ shot }) => shot);
}
