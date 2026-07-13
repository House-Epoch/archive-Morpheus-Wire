/**
 * Deterministic bld() planner (Phase 4).
 * Pure: returns a materialization plan; compiler owns entity creation.
 *
 * Thresholds: ND-001 / ND-005 in spec/NORMATIVE_DECISIONS.md
 */

import { resolveStoryCounts } from '../mtl/rule-contract.mjs';
import { deriveSeed, seeded } from './prng.mjs';

export const STOREY_HEIGHT_M = 3;
export const ROOM_FOOTPRINT_M = 4.5;
export const WALL_THICKNESS_M = 0.15;
export const DOOR_WIDTH_M = 0.9;
export const DOOR_HEIGHT_M = 2.1;
export const HALL_WIDTH_M = 1.2;
export const WINDOW_WIDTH_M = 1.2;
export const WINDOW_HEIGHT_M = 1.1;

const FURNISH = {
  kit: [
    ['ch', 'ch1', [-1, 0, 0]],
    ['cn', 'cn1', [1, 0, 0]],
  ],
  liv: [
    ['sf', 'sf1', [0, 0, 0]],
    ['ct', 'ct1', [1.2, 0, 0]],
  ],
  bth: [
    ['tl', 'tl1', [-0.7, 0, 0]],
    ['sk', 'sk1', [0.7, 0, 0]],
  ],
  off: [
    ['dk', 'dk1', [0, 0, 0]],
    ['ch', 'ch1', [0.9, 0, 0]],
  ],
  rm: [
    ['bd', 'bd1', [0, 0, 0]],
    ['et', 'et1', [1.1, 0, 0]],
  ],
};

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
    const yFloor = base[1] + floor * STOREY_HEIGHT_M;
    const useHall = hallOnFloor(list.length);

    // Floor slab under this storey footprint.
    push({
      code: 'flr',
      id: ruleId + '.flr' + (floor < 0 ? 'b' + Math.abs(floor) : String(floor)),
      position: [base[0], yFloor + 0.06, base[2]],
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
        position: [base[0], yFloor + 0.08, base[2]],
        size: [HALL_WIDTH_M, 0.12, Math.max(ROOM_FOOTPRINT_M, rows * ROOM_FOOTPRINT_M - 0.5)],
        label: 'Hallway',
        aliases: floor === 0 ? ['hw', 'hall'] : [],
        role: 'hallway',
        floor,
      });
    }

    list.forEach((mod, index) => {
      const col = index % columns;
      const row = Math.floor(index / columns);
      const [cx, cz] = cellCenter(base, col, row, columns, rows);
      // Shift rooms outward slightly if hallway present so corridor stays clear.
      const x = useHall ? cx + (cx >= base[0] ? HALL_WIDTH_M * 0.35 : -HALL_WIDTH_M * 0.35) : cx;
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
        position: [x, yFloor + 0.1, cz],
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

      // Four interior wall segments around the room (shared walls OK — explicit for occupancy).
      const half = (ROOM_FOOTPRINT_M - 0.4) / 2;
      const wallH = STOREY_HEIGHT_M - 0.2;
      const wallY = yFloor + wallH / 2;
      const sides = [
        { tag: 'n', pos: [x, wallY, cz - half], size: [ROOM_FOOTPRINT_M - 0.5, wallH, WALL_THICKNESS_M] },
        { tag: 's', pos: [x, wallY, cz + half], size: [ROOM_FOOTPRINT_M - 0.5, wallH, WALL_THICKNESS_M] },
        { tag: 'w', pos: [x - half, wallY, cz], size: [WALL_THICKNESS_M, wallH, ROOM_FOOTPRINT_M - 0.5] },
        { tag: 'e', pos: [x + half, wallY, cz], size: [WALL_THICKNESS_M, wallH, ROOM_FOOTPRINT_M - 0.5] },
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
        ? [x + (x >= base[0] ? -half : half), yFloor + DOOR_HEIGHT_M / 2, cz]
        : [x - half, yFloor + DOOR_HEIGHT_M / 2, cz];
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
        position: [x, yFloor + 1.4, cz - half],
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
        const items = FURNISH[mod.kind] || FURNISH.rm;
        for (const [code, child, offset] of items) {
          const childId = finalRoomId + '.' + child;
          push({
            code,
            id: childId,
            position: [x + offset[0], yFloor + offset[1], cz + offset[2]],
            label: humanize(child),
            aliases: aliases.includes(mod.short) ? [mod.short + '.' + child] : [],
            role: 'furnishing',
            floor,
          });
        }
      }
    });

    // Stairs on multi-level buildings (not on topmost floor upward shaft end).
    if (multiLevel && floor < aboveGround - 1) {
      const [sx, sz] = cellCenter(base, Math.min(stairCol, columns - 1), Math.min(stairRow, rows - 1), columns, rows);
      push({
        code: 'sr',
        id: ruleId + '.sr' + (floor < 0 ? 'b' + Math.abs(floor) : String(floor)),
        position: [sx, yFloor + STOREY_HEIGHT_M / 2, sz],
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
      position: [base[0], base[1] + 0.15, base[2] + shellDepth / 2 + 0.6],
      size: [Math.min(3, shellWidth * 0.4), 0.2, 1.5],
      label: 'Balcony',
      aliases: ['balcony'],
      role: 'balcony',
      floor: 0,
    });
  }

  return {
    shell,
    entities,
    generatedIds: [...new Set(generatedIds)],
    storiesAbove: aboveGround,
    storiesBelow: basement,
    rooms,
    shellSize: [shellWidth, shellHeight, shellDepth],
    apt,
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
