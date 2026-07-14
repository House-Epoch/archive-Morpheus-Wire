/**
 * Camera shot compiler — turns K statements into concrete eye/look/fov shots.
 */

import {
  INTERIOR_CLEAR_HEIGHT_M,
  INTERIOR_STOREY_HEIGHT_M,
} from '../pcg/interiors.mjs';

const DEG = Math.PI / 180;
export const INTERIOR_CAMERA_METRICS = Object.freeze({
  clearHeightM: INTERIOR_CLEAR_HEIGHT_M,
  storeyHeightM: INTERIOR_STOREY_HEIGHT_M,
  lookHeightM: 1.15,
  pitchDeg: 26,
  fovDeg: 50,
  minimumDistanceM: 5,
  distanceScale: 1.2,
});
const ROOM_CAMERA_KIND_ORDER = Object.freeze(['kit', 'liv', 'off', 'bth', 'rm']);

function roomCameraRank(entity) {
  const segment = String(entity?.id ?? '').split('.').at(-1) ?? '';
  const inferredKind = String(entity?.roomKind ?? segment).replace(/[0-9]+$/u, '');
  const rank = ROOM_CAMERA_KIND_ORDER.indexOf(inferredKind);
  return rank === -1 ? ROOM_CAMERA_KIND_ORDER.length : rank;
}

function entityAnchor(entities, id) {
  const e = entities.get(id);
  if (!e || e.deleted) return null;
  const members = [e];
  if (e.role !== 'room') {
    for (const candidate of entities.values()) {
      if (candidate.deleted || candidate.id === id) continue;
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
    role: e.role ?? null,
    floor: e.floor ?? null,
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
  const orbitAngle = Number(args.a ?? args.angle ?? 35);
  const distClose = target.role === 'room'
    ? Math.max(
        INTERIOR_CAMERA_METRICS.minimumDistanceM,
        Math.hypot(target.size[0], target.size[2]) * INTERIOR_CAMERA_METRICS.distanceScale,
      )
    : Math.max(2.5, Math.max(target.size[0], target.size[2]) * 1.2);
  const distWide = Math.max(8, Math.max(target.size[0], target.size[1], target.size[2]) * 2.4);

  switch (operation) {
    case 'close':
      return {
        ...shotBase({
        operation,
        targetId: target.id,
        time,
        args,
        eye: offsetFrom(look, 20, target.role === 'room' ? INTERIOR_CAMERA_METRICS.pitchDeg : 8, distClose),
        look,
        // A room needs enough margin to show its furnishing plan after the
        // ceiling and near walls are removed. Subject close-ups retain the
        // tighter 40 degree framing.
        fov: target.role === 'room' ? INTERIOR_CAMERA_METRICS.fovDeg : 40,
        }),
        ...(target.role === 'room'
          ? {
              visibility: {
                story: (target.floor ?? 0) + 1,
                targetFloor: target.floor ?? 0,
                targetRoomId: target.id,
                roomEnvelopeM: [target.size[0], target.size[2]],
                clearHeightM: target.size[1],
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
        eye: [look[0] + distWide * 0.3, look[1] + distWide * 0.85, look[2] + distWide * 0.3],
        look,
        fov: 50,
        }),
        visibility: {
          story: (target.floor ?? 0) + 1,
          hideCeiling: true,
          hideRoof: true,
          hideOccludingNearWalls: false,
          overhead: true,
        },
      };
    case 'orbit':
      return shotBase({
        operation,
        targetId: target.id,
        time,
        args: { ...args, a: orbitAngle },
        eye: offsetFrom(look, orbitAngle, 22, distWide * 0.85),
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
          eye: offsetFrom(storyLook, 42, 28, distWide * 0.9),
          look: storyLook,
          fov: 50,
        }),
        cutaway: {
          mode: 'dollhouse',
          story,
          target: target.id,
          hide: ['ceiling', 'roof', 'occluding-near-walls'],
          hideCeiling: true,
          hideRoof: true,
          hideOccludingNearWalls: true,
        },
        visibility: {
          story,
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
    const targets = pick(shells.length ? shells : landmarks, 3);
    for (const t of targets) pushShot('wide', entityAnchor(entities, t.id), {}, 'auto(ext)');
  } else if (kind === 'orb') {
    const targets = pick(landmarks.length ? landmarks : shells.length ? shells : live, 3);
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
 * Compile all camera statements into concrete shots (auto macros expanded).
 */
export function compileCameras(cameraStatements, entities, fail) {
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
