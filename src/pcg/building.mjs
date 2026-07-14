/**
 * Deterministic bld() planner (Phase 4).
 * Pure: returns a materialization plan; compiler owns entity creation.
 *
 * Thresholds: ND-001 / ND-005 in spec/NORMATIVE_DECISIONS.md
 */

import { resolveStoryCounts } from '../mtl/rule-contract.mjs';
import { deriveSeed, seeded } from './prng.mjs';
import {
  INTERIOR_CLEAR_HEIGHT_M,
  INTERIOR_FLOOR_SLAB_THICKNESS_M,
  INTERIOR_GRID_STEP_M,
  INTERIOR_ROOM_ENVELOPE_M,
  INTERIOR_STOREY_HEIGHT_M,
  INTERIOR_WALL_THICKNESS_M,
  buildFloorplanGraph,
  planFloorAssignments,
  planRoomInterior,
  roomInteriorMetrics,
  snapToInteriorGrid,
} from './interiors.mjs';

export const STOREY_HEIGHT_M = INTERIOR_STOREY_HEIGHT_M;
export const ROOM_FOOTPRINT_M = INTERIOR_ROOM_ENVELOPE_M;
export const WALL_THICKNESS_M = INTERIOR_WALL_THICKNESS_M;
export const WALL_HEIGHT_M = INTERIOR_CLEAR_HEIGHT_M;
export const FLOOR_SLAB_THICKNESS_M = INTERIOR_FLOOR_SLAB_THICKNESS_M;
export const DOOR_WIDTH_M = 0.9;
export const DOOR_HEIGHT_M = 2.1;
export const HALL_WIDTH_M = 1.2;
export const WINDOW_WIDTH_M = 1.2;
export const WINDOW_HEIGHT_M = 1.1;
export const WINDOW_SILL_HEIGHT_M = 0.85;
export const STAIR_WIDTH_M = 1.2;
export const STAIR_RUN_M = 2.5;
export const STAIR_LANDING_M = 1.2;

function integerArg(args, key, fallback, maximum = 100) {
  const value = args?.[key];
  if (value === undefined || value === null || value === 'auto') return fallback;
  const n = Number(value);
  if (!Number.isSafeInteger(n) || n < 0 || n > maximum) {
    const err = new Error('R bld argument ' + key + ' is out of range');
    err.code = 'MCG310';
    throw err;
  }
  return n;
}

/** bath=auto → at least one bath when the building has other modules. */
export function resolveBathCount(args) {
  const explicit = args?.bth;
  if (explicit !== undefined && explicit !== null && explicit !== 'auto') {
    return integerArg(args, 'bth', 0, 8);
  }
  if (args?.bath === 'auto') {
    const others =
      integerArg(args, 'rm', 1, 24) +
      integerArg(args, 'kit', 0, 4) +
      integerArg(args, 'liv', 0, 4) +
      integerArg(args, 'off', 0, 8);
    return Math.max(1, Math.min(8, Math.ceil(others / 4)));
  }
  return integerArg(args, 'bth', 0, 8);
}

function humanize(value) {
  const spaced = String(value).replaceAll('_', ' ').replaceAll('-', ' ').replace(/([a-z])([0-9]+)/gu, '$1 $2');
  return spaced.replace(/\b[a-z]/gu, (letter) => letter.toUpperCase());
}

function moduleList(args) {
  const list = [];
  const push = (kind, count) => {
    for (let i = 1; i <= count; i += 1) {
      const short = count === 1 ? kind : kind + i;
      list.push({ kind, short, index: i });
    }
  };
  push('rm', integerArg(args, 'rm', 1, 24));
  push('kit', integerArg(args, 'kit', 0, 4));
  push('liv', integerArg(args, 'liv', 0, 4));
  push('bth', resolveBathCount(args));
  push('off', integerArg(args, 'off', 0, 8));
  if (list.length === 0) list.push({ kind: 'rm', short: 'rm', index: 1 });
  return list;
}

function gridDims(count) {
  const columns = count >= 3 ? 2 : Math.max(1, count);
  const rows = Math.max(1, Math.ceil(count / columns));
  return { columns, rows };
}

/**
 * Assign modules to floor levels.
 * aboveGround floors are 0..above-1; basements are -1..-below.
 * apt=yes repeats the full plan on every above-ground floor.
 */
function assignFloors(modules, aboveGround, basement, apt) {
  /** @type {Map<number, typeof modules>} */
  const byFloor = new Map();
  const ensure = (f) => {
    if (!byFloor.has(f)) byFloor.set(f, []);
    return byFloor.get(f);
  };

  if (apt === 'yes') {
    for (let f = 0; f < aboveGround; f += 1) {
      for (const m of modules) ensure(f).push({ ...m, floor: f });
    }
  } else {
    // Distribute across above-ground floors (round-robin by module order).
    for (let i = 0; i < modules.length; i += 1) {
      const f = aboveGround <= 1 ? 0 : i % aboveGround;
      ensure(f).push({ ...modules[i], floor: f });
    }
  }

  // Basement utility rooms (one rm per basement level).
  for (let b = 1; b <= basement; b += 1) {
    const f = -b;
    ensure(f).push({ kind: 'rm', short: b === 1 ? 'bsmt' : 'bsmt' + b, index: b, floor: f });
  }

  // Ensure every above-ground floor exists even if empty (stairs still need landings).
  for (let f = 0; f < aboveGround; f += 1) ensure(f);

  return byFloor;
}

function cellCenter(base, col, row, columns, rows) {
  const x = base[0] + (col - (columns - 1) / 2) * ROOM_FOOTPRINT_M;
  const z = base[2] + (row - (rows - 1) / 2) * ROOM_FOOTPRINT_M;
  return [x, z];
}

/**
 * A Z-running hallway occupies a real gap between two column bands. For odd
 * column counts the gap sits beside the middle column instead of through it.
 */
function corridorLayoutX(baseX, col, columns, useHall) {
  if (!useHall) {
    const roomX = baseX + (col - (columns - 1) / 2) * ROOM_FOOTPRINT_M;
    return { roomX: snapToInteriorGrid(roomX), corridorX: baseX };
  }
  const corridorX = snapToInteriorGrid(baseX);
  const direction = col === 0 ? -1 : 1;
  return {
    // The 0.25 m solver grid is room-local. A 1.2 m hall therefore places the
    // neighboring 4.5 m room center at a valid metric (but non-global-grid)
    // offset of 2.85 m so the wall and hall edges meet exactly.
    roomX: baseX + direction * (ROOM_FOOTPRINT_M + HALL_WIDTH_M) / 2,
    corridorX,
  };
}

function sidePosition(side, center, half, yFloor) {
  const [x, z] = center;
  if (side === 'n') return [x, yFloor, z - half];
  if (side === 's') return [x, yFloor, z + half];
  if (side === 'w') return [x - half, yFloor, z];
  return [x + half, yFloor, z];
}

function openingPosition(side, center, half, yFloor, bottomM = 0) {
  return sidePosition(side, center, half, yFloor + bottomM);
}

function openingSize(side, widthM, heightM, thicknessM = WALL_THICKNESS_M + 0.02) {
  return side === 'n' || side === 's'
    ? [widthM, heightM, thicknessM]
    : [thicknessM, heightM, widthM];
}

/**
 * Split a wall around one centered opening. The first segment retains the
 * historical wall ID; deterministic suffixes identify the remaining pieces.
 */
function wallSegments({ roomId, side, center, yFloor, opening = null, floor }) {
  const half = ROOM_FOOTPRINT_M / 2;
  const baseId = roomId + '.wl' + side;
  const horizontal = side === 'n' || side === 's';
  const fixed = sidePosition(side, center, half, yFloor);
  const create = (id, alongCenter, baseY, alongLength, height, label) => ({
    code: 'wl',
    id,
    position: horizontal
      ? [center[0] + alongCenter, baseY, fixed[2]]
      : [fixed[0], baseY, center[1] + alongCenter],
    size: horizontal
      ? [alongLength, height, WALL_THICKNESS_M]
      : [WALL_THICKNESS_M, height, alongLength],
    label,
    aliases: [],
    role: 'wall',
    floor,
    opacity: 1,
    wireframe: false,
    wallSide: side,
    roomId,
  });

  if (!opening) {
    return [create(baseId, 0, yFloor, ROOM_FOOTPRINT_M, WALL_HEIGHT_M, 'Wall ' + side.toUpperCase())];
  }

  const width = Math.min(ROOM_FOOTPRINT_M, Number(opening.widthM));
  const bottom = Math.max(0, Number(opening.bottomM ?? 0));
  const openingHeight = Math.max(0, Number(opening.heightM));
  const sideLength = (ROOM_FOOTPRINT_M - width) / 2;
  const sideOffset = width / 2 + sideLength / 2;
  const pieces = [];
  if (sideLength > 0) {
    pieces.push(create(baseId, -sideOffset, yFloor, sideLength, WALL_HEIGHT_M, 'Wall ' + side.toUpperCase() + ' Left'));
    pieces.push(create(baseId + '.r', sideOffset, yFloor, sideLength, WALL_HEIGHT_M, 'Wall ' + side.toUpperCase() + ' Right'));
  }
  if (bottom > 0) {
    pieces.push(create(baseId + '.sill', 0, yFloor, width, bottom, 'Wall ' + side.toUpperCase() + ' Sill'));
  }
  const headBase = bottom + openingHeight;
  if (headBase < WALL_HEIGHT_M) {
    pieces.push(create(
      baseId + '.head',
      0,
      yFloor + headBase,
      width,
      WALL_HEIGHT_M - headBase,
      'Wall ' + side.toUpperCase() + ' Head',
    ));
  }
  return pieces;
}

function stableBoundaryMetric(value) {
  return Math.round(Number(value) * 1_000_000) / 1_000_000;
}

/**
 * Physical boundary identity is independent of which neighboring room names
 * the plane. Rooms on opposite sides therefore converge on the same key.
 */
function wallBoundaryKey({ side, center, yFloor }) {
  const half = ROOM_FOOTPRINT_M / 2;
  const horizontal = side === 'n' || side === 's';
  const fixed = horizontal
    ? center[1] + (side === 'n' ? -half : half)
    : center[0] + (side === 'w' ? -half : half);
  const along = horizontal ? center[0] : center[1];
  return [
    horizontal ? 'z' : 'x',
    stableBoundaryMetric(fixed),
    stableBoundaryMetric(along),
    stableBoundaryMetric(yFloor),
    ROOM_FOOTPRINT_M,
  ].join('|');
}

/** Centered openings on a shared plane merge to their bounding aperture. */
function mergeBoundaryOpenings(requests) {
  const openings = requests.map(({ opening }) => opening).filter(Boolean);
  if (openings.length === 0) return null;
  const bottomM = Math.min(...openings.map(({ bottomM = 0 }) => Number(bottomM)));
  const topM = Math.max(...openings.map(({ bottomM = 0, heightM }) => Number(bottomM) + Number(heightM)));
  return {
    widthM: Math.max(...openings.map(({ widthM }) => Number(widthM))),
    bottomM,
    heightM: topM - bottomM,
  };
}

/**
 * Emit one wall assembly per physical room boundary. The lexically first
 * legacy room-side ID remains the real entity root; every other historical ID
 * is retained as an alias. `wallOwners` gives runtime cutaways the side from
 * each adjacent room's perspective.
 */
function materializeWallBoundaries(requests, push) {
  const boundaries = new Map();
  for (const request of requests) {
    const key = wallBoundaryKey(request);
    if (!boundaries.has(key)) boundaries.set(key, []);
    boundaries.get(key).push(request);
  }

  for (const requestsForBoundary of boundaries.values()) {
    const owners = [...requestsForBoundary].sort(
      (left, right) => left.roomId.localeCompare(right.roomId) || left.side.localeCompare(right.side),
    );
    const primary = owners[0];
    const primaryBaseId = primary.roomId + '.wl' + primary.side;
    const segments = wallSegments({
      ...primary,
      opening: mergeBoundaryOpenings(owners),
    });
    const segmentBySuffix = new Map(
      segments.map((segment) => [segment.id.slice(primaryBaseId.length), segment]),
    );
    const wallOwners = owners.map(({ roomId, side }) => ({ roomId, side }));
    const roomIds = wallOwners.map(({ roomId }) => roomId);

    for (const segment of segments) {
      segment.roomId = primary.roomId;
      segment.wallSide = primary.side;
      segment.roomIds = [...roomIds];
      segment.wallOwners = wallOwners.map((owner) => ({ ...owner }));
      segment.sharedWall = wallOwners.length > 1;
      segment.boundaryId = primaryBaseId;
    }

    // Preserve every legacy split ID as an addressable alias. When two sides
    // request different centered apertures, a missing suffix resolves to the
    // canonical base segment rather than disappearing from the ID surface.
    for (const owner of owners) {
      const ownerBaseId = owner.roomId + '.wl' + owner.side;
      const legacySegments = wallSegments(owner);
      for (const legacy of legacySegments) {
        if (legacy.id === segments[0].id || segments.some(({ id }) => id === legacy.id)) continue;
        const suffix = legacy.id.slice(ownerBaseId.length);
        const target = segmentBySuffix.get(suffix) ?? segments[0];
        target.aliases.push(legacy.id);
      }
    }

    for (const segment of segments) {
      segment.aliases = [...new Set(segment.aliases)].sort();
      push(segment);
    }
  }
}

/**
 * @returns {{
 *   entities: Array<object>,
 *   generatedIds: string[],
 *   storiesAbove: number,
 *   storiesBelow: number,
 *   shell: object,
 *   rooms: Array<object>,
 * }}
 */
export function planBuilding({
  ruleId,
  args = {},
  storiesAbove: storiesAboveIn,
  storiesBelow: storiesBelowIn,
  autofill = false,
  basePosition = [0, 0, 0],
  seed = 1,
  statement = null,
}) {
  const story =
    storiesAboveIn != null
      ? {
          aboveGround: storiesAboveIn,
          basement: storiesBelowIn ?? 0,
          totalLevels: (storiesAboveIn ?? 1) + (storiesBelowIn ?? 0),
          heightM: ((storiesAboveIn ?? 1) + (storiesBelowIn ?? 0)) * STOREY_HEIGHT_M,
        }
      : resolveStoryCounts(statement ?? { storiesUp: 0, storiesDown: 0, args });

  const aboveGround = story.aboveGround;
  const basement = story.basement;
  const apt = args.apt === 'yes' ? 'yes' : 'no';
  const modules = moduleList(args);
  const byFloor = assignFloors(modules, aboveGround, basement, apt);
  const multiLevel = aboveGround + basement > 1;
  // Hallways need enough rooms per side for wet/kit-liv clustering; 3–4 room
  // floors keep a compact grid so Gate 2 adjacency is physically real.
  const hallOnFloor = (count) => count >= 5 || multiLevel;

  // Shell footprint from the densest floor plan and its optional aligned core.
  let maxCols = 1;
  let maxRows = 1;
  for (const list of byFloor.values()) {
    const g = gridDims(Math.max(1, list.length + (multiLevel ? 1 : 0)));
    maxCols = Math.max(maxCols, g.columns);
    maxRows = Math.max(maxRows, g.rows);
  }
  // Hallways are double-loaded and multi-level plans always receive one.
  const hasHall = [...byFloor.values()].some((list) => hallOnFloor(list.length));
  const shellWidth = maxCols * ROOM_FOOTPRINT_M + (hasHall ? HALL_WIDTH_M : 0) + 1;
  const shellDepth = maxRows * ROOM_FOOTPRINT_M + 1;
  const shellHeight = story.heightM;
  const base = basePosition;

  const entities = [];
  const generatedIds = [ruleId];
  const rooms = [];
  const interiorPlans = [];
  const floorplanPlans = [];
  /** First room of each kind gets a global short alias (kit, liv, …) for cast/selectors. */
  const kindAliasUsed = new Set();

  const push = (ent) => {
    entities.push(ent);
    generatedIds.push(ent.id);
  };

  // Translucent outer shell (does not occlude vis/clr).
  const shell = {
    code: 'hs',
    id: ruleId,
    position: [...base],
    size: [shellWidth, shellHeight, shellDepth],
    label: 'Generated Building ' + ruleId.replace(/^bld/, ''),
    opacity: 0.22,
    wireframe: true,
    aliases: ['building'],
    role: 'shell',
  };
  entities.push(shell);

  const rng = seeded(deriveSeed(seed, 'bld', ruleId));
  void rng; // reserved for future stochastic ornamentation (must stay deterministic)

  const floors = [...byFloor.keys()].sort((a, b) => a - b);

  for (const floor of floors) {
    const list = byFloor.get(floor);
    const localGrid = gridDims(Math.max(1, list.length + (multiLevel ? 1 : 0)));
    const columns = multiLevel ? maxCols : localGrid.columns;
    const rows = multiLevel ? maxRows : localGrid.rows;
    const stairCoreCell = multiLevel ? { col: columns - 1, row: rows - 1 } : null;
    const yFloor = base[1] + floor * STOREY_HEIGHT_M;
    const useHall = hallOnFloor(list.length);
    const assignments = planFloorAssignments(list, {
      columns,
      rows,
      seed: deriveSeed(seed, 'floorplan', ruleId, floor),
      floor,
      reservedCells: stairCoreCell ? [stairCoreCell] : [],
      useHall,
    });
    const hallX = corridorLayoutX(base[0], 0, columns, useHall).corridorX;
    const floorRooms = [];
    const wallRequests = [];

    // Floor slab under this storey footprint.
    push({
      code: 'pad',
      id: ruleId + '.flr' + (floor < 0 ? 'b' + Math.abs(floor) : String(floor)),
      position: [base[0], yFloor, base[2]],
      size: [shellWidth - 0.4, FLOOR_SLAB_THICKNESS_M, shellDepth - 0.4],
      label: floor < 0 ? 'Basement Slab' : 'Floor ' + (floor + 1) + ' Slab',
      aliases: [],
      role: 'floor',
      floor,
    });

    // Optional hallway spine (Z-running corridor along center X).
    let hallId = null;
    if (useHall) {
      hallId = ruleId + '.hw' + (floor < 0 ? 'b' + Math.abs(floor) : String(floor));
      push({
        code: 'hw',
        id: hallId,
        position: [hallX, yFloor + 0.02, base[2]],
        size: [HALL_WIDTH_M, FLOOR_SLAB_THICKNESS_M, Math.max(ROOM_FOOTPRINT_M, rows * ROOM_FOOTPRINT_M)],
        label: 'Hallway',
        aliases: floor === 0 ? ['hw', 'hall'] : [],
        role: 'hallway',
        floor,
      });
    }

    assignments.assignments.forEach((assignment) => {
      const mod = assignment.module;
      const { col, row } = assignment;
      const [, cz] = cellCenter(base, col, row, columns, rows);
      const { roomX: x } = corridorLayoutX(base[0], col, columns, useHall);
      const z = snapToInteriorGrid(cz);
      const roomId = ruleId + '.' + mod.short + (apt === 'yes' && floor > 0 ? '.f' + floor : '');
      // Avoid id collision when apt stacks same short names — already added .fN above for floor>0.
      const finalRoomId =
        apt === 'yes' && floor !== 0
          ? ruleId + '.f' + (floor < 0 ? 'b' + Math.abs(floor) : floor) + '.' + mod.short
          : roomId;

      const aliases = [];
      // First occurrence of each module kind is globally addressable (kit, liv, …).
      if (!kindAliasUsed.has(mod.short)) {
        aliases.push(mod.short);
        kindAliasUsed.add(mod.short);
      }
      // A plural room request emits numbered IDs (for example liv1/liv2), but
      // keep the first room addressable through the familiar root-qualified
      // singular name. This lets generated cast anchors such as
      // @pavilion1.liv remain valid as density changes the room count.
      if (mod.index === 1 && mod.short !== mod.kind) aliases.push(ruleId + '.' + mod.kind);

      const roomSize = [ROOM_FOOTPRINT_M, FLOOR_SLAB_THICKNESS_M, ROOM_FOOTPRINT_M];
      const room = {
        code: 'rm',
        id: finalRoomId,
        position: [x, yFloor + 0.04, z],
        size: roomSize,
        label: humanize(mod.short) + (floor !== 0 ? ' F' + floor : ''),
        aliases,
        role: 'room',
        kind: mod.kind,
        floor,
        col,
        row,
        geometry: roomInteriorMetrics(roomSize),
      };
      push(room);
      rooms.push(room);
      floorRooms.push(room);

      // Split door/window walls around their apertures; solid sides retain one
      // wall entity and opening sides retain the historical base wall ID.
      const half = ROOM_FOOTPRINT_M / 2;
      const doorSide = useHall
        ? (x >= hallX ? 'w' : 'e')
        : (columns > 1 && col === columns - 1 ? 'e' : 'w');
      const windowSide = useHall ? (doorSide === 'w' ? 'e' : 'w') : 'n';
      const openings = new Map([
        [doorSide, { widthM: DOOR_WIDTH_M, heightM: DOOR_HEIGHT_M, bottomM: 0 }],
        [windowSide, {
          widthM: WINDOW_WIDTH_M,
          heightM: WINDOW_HEIGHT_M,
          bottomM: WINDOW_SILL_HEIGHT_M,
        }],
      ]);
      for (const side of ['n', 's', 'w', 'e']) {
        wallRequests.push({
          roomId: finalRoomId,
          side,
          center: [x, z],
          yFloor,
          opening: openings.get(side) ?? null,
          floor,
        });
      }

      const doorPos = openingPosition(doorSide, [x, z], half, yFloor, 0);
      push({
        code: 'dr',
        id: finalRoomId + '.dr1',
        position: doorPos,
        size: openingSize(doorSide, DOOR_WIDTH_M, DOOR_HEIGHT_M),
        label: 'Door',
        aliases: floor === 0 && mod.index === 1 && mod.kind === modules[0]?.kind ? [mod.short + '.dr1'] : [],
        role: 'door',
        floor,
        opacity: 1,
        wireframe: false,
        wallSide: doorSide,
      });

      const windowPos = openingPosition(windowSide, [x, z], half, yFloor, WINDOW_SILL_HEIGHT_M);
      push({
        code: 'wd',
        id: finalRoomId + '.wd1',
        position: windowPos,
        size: openingSize(windowSide, WINDOW_WIDTH_M, WINDOW_HEIGHT_M, 0.1),
        label: 'Window',
        aliases: [],
        role: 'window',
        floor,
        opacity: 0.85,
        wireframe: false,
        wallSide: windowSide,
      });

      // Furnishing
      if (autofill) {
        const interior = planRoomInterior({
          roomId: finalRoomId,
          roomType: mod.kind,
          center: [x, yFloor, z],
          size: room.size,
          entry: { side: doorSide, position: doorPos },
          seed: deriveSeed(seed, 'interior', ruleId, finalRoomId),
          floor,
          halfBath: mod.kind === 'bth',
        });
        interiorPlans.push(interior);
        for (const item of interior.items) {
          push({
            code: item.code,
            id: item.id,
            position: item.position,
            size: item.size,
            rotation: item.rotation,
            label: humanize(item.child),
            aliases: aliases.includes(mod.short) ? [mod.short + '.' + item.child] : [],
            role: 'furnishing',
            floor,
            placement: item.placement,
          });
        }
      }
    });

    materializeWallBoundaries(wallRequests, push);

    let stairCore = null;
    if (stairCoreCell) {
      const [, coreZ] = cellCenter(base, stairCoreCell.col, stairCoreCell.row, columns, rows);
      const { roomX: coreX } = corridorLayoutX(base[0], stairCoreCell.col, columns, true);
      const direction = coreX >= hallX ? 1 : -1;
      const hallEdgeX = hallX + direction * HALL_WIDTH_M / 2;
      const landingX = hallEdgeX + direction * STAIR_LANDING_M / 2;
      const stairX = hallEdgeX + direction * (STAIR_LANDING_M + STAIR_RUN_M / 2);
      const suffix = floor < 0 ? 'b' + Math.abs(floor) : String(floor);
      const landing = {
        code: 'pad',
        id: ruleId + '.srl' + suffix,
        position: [landingX, yFloor, coreZ],
        size: [STAIR_LANDING_M, FLOOR_SLAB_THICKNESS_M, STAIR_WIDTH_M],
        label: 'Stair Landing ' + (floor + 1),
        aliases: floor === 0 ? ['stair-landing'] : [],
        role: 'stair-landing',
        floor,
      };
      push(landing);
      stairCore = {
        cell: { ...stairCoreCell },
        center: [coreX, yFloor, coreZ],
        size: [ROOM_FOOTPRINT_M, STOREY_HEIGHT_M, ROOM_FOOTPRINT_M],
        landingId: landing.id,
        stairId: floor < aboveGround - 1 ? ruleId + '.sr' + suffix : null,
        connectedHallId: hallId,
        stairPosition: [stairX, yFloor, coreZ],
      };
    }

    const graph = buildFloorplanGraph(floorRooms, { floor, hallId });
    floorplanPlans.push({ assignments, graph, stairCore });

    // Stairs on multi-level buildings (not on topmost floor upward shaft end).
    if (multiLevel && floor < aboveGround - 1) {
      const [sx, , sz] = stairCore.stairPosition;
      push({
        code: 'sr',
        id: ruleId + '.sr' + (floor < 0 ? 'b' + Math.abs(floor) : String(floor)),
        position: [sx, yFloor, sz],
        size: [STAIR_RUN_M, STOREY_HEIGHT_M, STAIR_WIDTH_M],
        label: 'Stair ' + floor + '→' + (floor + 1),
        aliases: floor === 0 ? ['stair', 'sr1'] : [],
        role: 'stair',
        floor,
        opacity: 1,
        wireframe: false,
      });
    }
  }

  // Ground-floor balcony when multi-room residential-ish plan.
  if (aboveGround >= 1 && modules.some((m) => m.kind === 'liv' || m.kind === 'rm')) {
    push({
      code: 'bl',
      id: ruleId + '.bl1',
      position: [base[0], base[1] + 0.05, base[2] + shellDepth / 2 + 0.6],
      size: [Math.min(3, shellWidth * 0.4), 0.2, 1.5],
      label: 'Balcony',
      aliases: ['balcony'],
      role: 'balcony',
      floor: 0,
    });
  }

  const roomViolations = interiorPlans.flatMap((plan) => plan.assertions.violations.map((value) => plan.roomId + ':' + value));
  const floorplanViolations = floorplanPlans.flatMap((plan) =>
    plan.graph.assertions.violations.map((value) => 'floor-' + plan.graph.floor + ':' + value),
  );
  const gate1 = {
    id: 'Gate 1 ROOM',
    passed: roomViolations.length === 0,
    gridStepM: INTERIOR_GRID_STEP_M,
    roomCount: interiorPlans.length,
    integerGrid: interiorPlans.every((plan) => plan.assertions.integerGrid),
    zeroOverlap: interiorPlans.every((plan) => plan.assertions.zeroOverlap),
    zeroClearanceViolations: interiorPlans.every((plan) => plan.assertions.zeroClearanceViolations),
    halfBathPrivacy: interiorPlans.every((plan) => plan.assertions.halfBathPrivacy),
    violations: roomViolations,
  };
  const gate2 = {
    id: 'Gate 2 BUILDING',
    passed: floorplanViolations.length === 0,
    floorCount: floorplanPlans.length,
    kitLivPreferred: floorplanPlans.every((plan) => plan.graph.assertions.kitLivPreferred),
    bathNeverOpensToKitchen: floorplanPlans.every((plan) => plan.graph.assertions.bathNeverOpensToKitchen),
    wetWallClustered: floorplanPlans.every((plan) => plan.graph.assertions.wetWallClustered),
    violations: floorplanViolations,
  };

  return {
    shell,
    entities,
    generatedIds: [...new Set(generatedIds)],
    storiesAbove: aboveGround,
    storiesBelow: basement,
    rooms,
    shellSize: [shellWidth, shellHeight, shellDepth],
    apt,
    interiors: {
      gridStepM: INTERIOR_GRID_STEP_M,
      metrics: {
        storeyHeightM: STOREY_HEIGHT_M,
        roomEnvelopeM: ROOM_FOOTPRINT_M,
        wallThicknessM: WALL_THICKNESS_M,
        wallHeightM: WALL_HEIGHT_M,
        floorSlabThicknessM: FLOOR_SLAB_THICKNESS_M,
        hallWidthM: HALL_WIDTH_M,
        door: { widthM: DOOR_WIDTH_M, heightM: DOOR_HEIGHT_M },
        window: {
          widthM: WINDOW_WIDTH_M,
          heightM: WINDOW_HEIGHT_M,
          sillHeightM: WINDOW_SILL_HEIGHT_M,
        },
        stair: {
          widthM: STAIR_WIDTH_M,
          runM: STAIR_RUN_M,
          landingM: STAIR_LANDING_M,
        },
        defaultRoom: roomInteriorMetrics(),
      },
      rooms: interiorPlans,
      floorplans: floorplanPlans,
    },
    gateAssertions: { gate1, gate2 },
  };
}

export function planBuildingFromStatement(statement, { ruleId, basePosition, seed }) {
  return planBuilding({
    ruleId,
    args: statement.args || {},
    statement,
    autofill: Boolean(statement.autofill),
    basePosition,
    seed,
  });
}
