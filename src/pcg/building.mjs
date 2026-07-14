/**
 * Deterministic bld() planner (Phase 4).
 * Pure: returns a materialization plan; compiler owns entity creation.
 *
 * Thresholds: ND-001 / ND-005 in spec/NORMATIVE_DECISIONS.md
 */

import { resolveStoryCounts } from '../mtl/rule-contract.mjs';
import { deriveSeed, seeded } from './prng.mjs';
import {
  INTERIOR_GRID_STEP_M,
  buildFloorplanGraph,
  planFloorAssignments,
  planRoomInterior,
  snapToInteriorGrid,
} from './interiors.mjs';

export const STOREY_HEIGHT_M = 3;
export const ROOM_FOOTPRINT_M = 4.5;
export const WALL_THICKNESS_M = 0.15;
export const DOOR_WIDTH_M = 0.9;
export const DOOR_HEIGHT_M = 2.1;
export const HALL_WIDTH_M = 1.2;
export const WINDOW_WIDTH_M = 1.2;
export const WINDOW_HEIGHT_M = 1.1;
export const WINDOW_SILL_HEIGHT_M = 0.85;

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
  const columns = Math.max(1, Math.ceil(Math.sqrt(count)));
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
  const unshifted = baseX + (col - (columns - 1) / 2) * ROOM_FOOTPRINT_M;
  if (!useHall) return { roomX: snapToInteriorGrid(unshifted), corridorX: baseX };
  const splitColumn = Math.max(1, Math.floor(columns / 2));
  const corridorX = snapToInteriorGrid(
    baseX + (splitColumn - 0.5 - (columns - 1) / 2) * ROOM_FOOTPRINT_M,
  );
  const direction = col < splitColumn ? -1 : 1;
  return {
    roomX: snapToInteriorGrid(unshifted + direction * HALL_WIDTH_M / 2),
    corridorX,
  };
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

  // Shell footprint from densest floor plan.
  let maxCols = 1;
  let maxRows = 1;
  for (const list of byFloor.values()) {
    const g = gridDims(Math.max(1, list.length));
    maxCols = Math.max(maxCols, g.columns);
    maxRows = Math.max(maxRows, g.rows);
  }
  // Hallway column when floor has ≥3 rooms (corridor through middle).
  const hallOnFloor = (count) => count >= 3;
  const shellWidth = maxCols * ROOM_FOOTPRINT_M + (hallOnFloor(maxCols * maxRows) ? HALL_WIDTH_M : 0) + 1;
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

  // Stair cell: SE corner of ground plan when multi-level.
  const multiLevel = aboveGround + basement > 1;
  const stairCol = maxCols - 1;
  const stairRow = maxRows - 1;

  const floors = [...byFloor.keys()].sort((a, b) => a - b);

  for (const floor of floors) {
    const list = byFloor.get(floor);
    const { columns, rows } = gridDims(Math.max(1, list.length));
    const assignments = planFloorAssignments(list, {
      columns,
      rows,
      seed: deriveSeed(seed, 'floorplan', ruleId, floor),
      floor,
    });
    const yFloor = base[1] + floor * STOREY_HEIGHT_M;
    const useHall = hallOnFloor(list.length);
    const hallX = corridorLayoutX(base[0], 0, columns, useHall).corridorX;
    const floorRooms = [];

    // Floor slab under this storey footprint.
    push({
      code: 'pad',
      id: ruleId + '.flr' + (floor < 0 ? 'b' + Math.abs(floor) : String(floor)),
      position: [base[0], yFloor, base[2]],
      size: [shellWidth - 0.4, 0.12, shellDepth - 0.4],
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
        size: [HALL_WIDTH_M, 0.12, Math.max(ROOM_FOOTPRINT_M, rows * ROOM_FOOTPRINT_M - 0.5)],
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

      const room = {
        code: 'rm',
        id: finalRoomId,
        position: [x, yFloor + 0.04, z],
        size: [ROOM_FOOTPRINT_M - 0.4, 0.12, ROOM_FOOTPRINT_M - 0.4],
        label: humanize(mod.short) + (floor !== 0 ? ' F' + floor : ''),
        aliases,
        role: 'room',
        kind: mod.kind,
        floor,
        col,
        row,
      };
      push(room);
      rooms.push(room);
      floorRooms.push(room);

      // Four interior wall segments around the room (shared walls OK — explicit for occupancy).
      const half = (ROOM_FOOTPRINT_M - 0.4) / 2;
      const wallH = STOREY_HEIGHT_M - 0.2;
      const sides = [
        { tag: 'n', pos: [x, yFloor, z - half], size: [ROOM_FOOTPRINT_M - 0.5, wallH, WALL_THICKNESS_M] },
        { tag: 's', pos: [x, yFloor, z + half], size: [ROOM_FOOTPRINT_M - 0.5, wallH, WALL_THICKNESS_M] },
        { tag: 'w', pos: [x - half, yFloor, z], size: [WALL_THICKNESS_M, wallH, ROOM_FOOTPRINT_M - 0.5] },
        { tag: 'e', pos: [x + half, yFloor, z], size: [WALL_THICKNESS_M, wallH, ROOM_FOOTPRINT_M - 0.5] },
      ];
      for (const side of sides) {
        push({
          code: 'wl',
          id: finalRoomId + '.wl' + side.tag,
          position: side.pos,
          size: side.size,
          label: 'Wall ' + side.tag.toUpperCase(),
          aliases: [],
          role: 'wall',
          floor,
          opacity: 1,
          wireframe: false,
        });
      }

      // Door toward hallway (or toward neighbor to the west for first rooms).
      const doorFacingHall = useHall;
      const doorPos = doorFacingHall
        ? [x + (x >= hallX ? -half : half), yFloor, z]
        : [x - half, yFloor, z];
      const doorSize = doorFacingHall
        ? [WALL_THICKNESS_M + 0.02, DOOR_HEIGHT_M, DOOR_WIDTH_M]
        : [WALL_THICKNESS_M + 0.02, DOOR_HEIGHT_M, DOOR_WIDTH_M];
      push({
        code: 'dr',
        id: finalRoomId + '.dr1',
        position: doorPos,
        size: doorSize,
        label: 'Door',
        aliases: floor === 0 && mod.index === 1 && mod.kind === modules[0]?.kind ? [mod.short + '.dr1'] : [],
        role: 'door',
        floor,
        opacity: 1,
        wireframe: false,
      });

      // Exterior window on the north wall for perimeter feel.
      push({
        code: 'wd',
        id: finalRoomId + '.wd1',
        position: [x, yFloor + WINDOW_SILL_HEIGHT_M, z - half],
        size: [WINDOW_WIDTH_M, WINDOW_HEIGHT_M, 0.1],
        label: 'Window',
        aliases: [],
        role: 'window',
        floor,
        opacity: 0.85,
        wireframe: false,
      });

      // Furnishing
      if (autofill) {
        const entrySide = doorFacingHall ? (x >= hallX ? 'w' : 'e') : 'w';
        const interior = planRoomInterior({
          roomId: finalRoomId,
          roomType: mod.kind,
          center: [x, yFloor, z],
          size: room.size,
          entry: { side: entrySide, position: doorPos },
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

    const graph = buildFloorplanGraph(floorRooms, { floor, hallId });
    floorplanPlans.push({ assignments, graph });

    // Stairs on multi-level buildings (not on topmost floor upward shaft end).
    if (multiLevel && floor < aboveGround - 1) {
      const resolvedStairCol = Math.min(stairCol, columns - 1);
      const [, sz] = cellCenter(base, resolvedStairCol, Math.min(stairRow, rows - 1), columns, rows);
      const { roomX: sx } = corridorLayoutX(base[0], resolvedStairCol, columns, useHall);
      push({
        code: 'sr',
        id: ruleId + '.sr' + (floor < 0 ? 'b' + Math.abs(floor) : String(floor)),
        position: [sx, yFloor, sz],
        size: [1.2, STOREY_HEIGHT_M, 2.5],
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
