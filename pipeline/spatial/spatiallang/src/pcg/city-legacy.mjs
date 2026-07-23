/**
 * Frozen deterministic city() compatibility planner (Phase 5).
 *
 * The certified Gate 4 fixture and existing serialized worlds depend on this
 * exact expansion. New population-led settlements use the mile-scale planner
 * in city.mjs through the stl() rule.
 */

import { deriveSeed, seeded } from './prng.mjs';

export const CITY_BASE_SPACING = 5;
export const CITY_MIN_GAP = 2.5;

/**
 * Normative v3.8 settlement population curve (Phase 3 prerequisite).
 *
 * Values are deliberately bounded preview stock, not a literal person-to-building
 * census.  Interpolation is integer-only so the same population produces the
 * same stock on every runtime.  Explicit city()/stl() count arguments override
 * the derived column without changing the other columns.
 */
export const POP_TO_STOCK_CURVE = Object.freeze([
  Object.freeze({ pop: 50, hs: 4, sy: 0, pz: 0, dn: 2, lotM: 32, roadTier: 'lane' }),
  Object.freeze({ pop: 200, hs: 8, sy: 0, pz: 1, dn: 3, lotM: 28, roadTier: 'local' }),
  Object.freeze({ pop: 5_000, hs: 32, sy: 0, pz: 2, dn: 6, lotM: 20, roadTier: 'collector' }),
  Object.freeze({ pop: 50_000, hs: 48, sy: 4, pz: 4, dn: 9, lotM: 14, roadTier: 'arterial' }),
  Object.freeze({ pop: 500_000, hs: 56, sy: 16, pz: 6, dn: 14, lotM: 10, roadTier: 'urban' }),
  Object.freeze({ pop: 5_000_000, hs: 64, sy: 28, pz: 8, dn: 18, lotM: 8, roadTier: 'metro' }),
]);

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
  const n = Number(value);
  if (!Number.isSafeInteger(n) || n < 0 || n > maximum) {
    const err = new Error('R city argument ' + key + ' is out of range');
    err.code = 'MCG310';
    throw err;
  }
  return n;
}

function footprint(code) {
  if (code === 'sy') return { w: 10, d: 10, h: 28 };
  if (code === 'pz') return { w: 12, d: 12, h: 0.08 };
  return { w: 10, d: 8, h: 5 }; // hs
}

function cellSize(density) {
  // Higher density → tighter spacing (dn default 6).
  const dn = Math.max(0, Math.min(20, density));
  return CITY_BASE_SPACING + (12 - dn * 0.35) + CITY_MIN_GAP;
}

/**
 * Place modules on a jittered polar/grid hybrid, then connect with a road graph.
 * Every module is adjacent (edge-connected) to the road network.
 */
export function planCity({
  ruleId = 'city1',
  args = {},
  seed = 1,
  basePosition = [0, 0, 0],
  disclosures = [],
}) {
  const stock = args.pop == null ? null : deriveSettlementStock(args.pop, args);
  const hs = integerArg(args, 'hs', stock?.hs ?? 8, 80);
  const sy = integerArg(args, 'sy', stock?.sy ?? 0, 40);
  const pz = integerArg(args, 'pz', stock?.pz ?? 1, 12);
  const density = integerArg(args, 'dn', stock?.dn ?? 6, 20);
  const spacing = cellSize(density);
  const rng = seeded(deriveSeed(seed, 'city', ruleId, args.pop ?? 0, hs, sy, pz, density));
  // Legacy city() roots used city.* IDs. Named v3.8 assemblies use their
  // explicit root so disclosures such as tn1.twr1 stay inside that scope.
  const root = /^city[0-9]+$/u.test(ruleId) ? 'city' : ruleId;

  /** @type {Array<{code:string,id:string,position:number[],size:number[],label:string,aliases:string[],role:string}>} */
  const modules = [];
  const pushModule = (code, index) => {
    const id = `${root}.${code}${index}`;
    const fp = footprint(code);
    modules.push({
      code,
      id,
      index,
      fp,
      position: [0, 0, 0],
      size: [fp.w, fp.h, fp.d],
      label: code === 'hs' ? 'House ' + index : code === 'sy' ? 'Skyscraper ' + index : 'Plaza ' + index,
      aliases: index === 1 ? [code === 'hs' ? 'house' : code === 'sy' ? 'tower' : 'plaza'] : [],
      role: 'module',
    });
  };
  for (let i = 1; i <= hs; i += 1) pushModule('hs', i);
  for (let i = 1; i <= sy; i += 1) pushModule('sy', i);
  for (let i = 1; i <= pz; i += 1) pushModule('pz', i);

  // Disclosures participate in the solve before generated stock is laid out.
  // The compiler later materializes the authored P line; this placeholder only
  // reserves its footprint and joins it to the road graph.
  for (const disclosure of [...disclosures].sort((a, b) => String(a.id).localeCompare(String(b.id)))) {
    if (!disclosure?.id || !String(disclosure.id).startsWith(root + '.')) continue;
    const code = disclosure.code === 'sy' || disclosure.code === 'pz' ? disclosure.code : 'hs';
    const fp = footprint(code);
    const generatedAtSameId = modules.findIndex((module) => module.id === disclosure.id);
    if (generatedAtSameId >= 0) modules.splice(generatedAtSameId, 1);
    modules.push({
      code,
      id: disclosure.id,
      index: 0,
      fp,
      position: [...(disclosure.position ?? basePosition)],
      size: disclosure.size ?? [fp.w, fp.h, fp.d],
      label: disclosure.label ?? 'Disclosed ' + disclosure.id,
      aliases: [],
      role: 'module',
      disclosed: true,
    });
  }

  // Golden-angle spiral with density-scaled radius + light deterministic jitter.
  for (let i = 0; i < modules.length; i += 1) {
    if (modules[i].disclosed) continue;
    const angle = i * 2.399963229728653;
    const radius = spacing * Math.sqrt(i + 1);
    const jx = (rng() - 0.5) * spacing * 0.2;
    const jz = (rng() - 0.5) * spacing * 0.2;
    modules[i].position = [
      basePosition[0] + Math.cos(angle) * radius + jx,
      basePosition[1],
      basePosition[2] + Math.sin(angle) * radius + jz,
    ];
  }

  // Resolve pairwise overlaps by pushing along the separation vector (bounded iterations).
  for (let iter = 0; iter < 8; iter += 1) {
    let moved = false;
    for (let i = 0; i < modules.length; i += 1) {
      for (let j = i + 1; j < modules.length; j += 1) {
        const a = modules[i];
        const b = modules[j];
        const minDist = (a.fp.w + b.fp.w) * 0.5 + CITY_MIN_GAP;
        const dx = b.position[0] - a.position[0];
        const dz = b.position[2] - a.position[2];
        const dist = Math.hypot(dx, dz) || 1e-6;
        if (dist >= minDist) continue;
        const push = ((minDist - dist) / 2) * 1.05;
        const ux = dx / dist;
        const uz = dz / dist;
        if (a.disclosed && b.disclosed) continue;
        if (a.disclosed) {
          b.position[0] += ux * push * 2;
          b.position[2] += uz * push * 2;
        } else if (b.disclosed) {
          a.position[0] -= ux * push * 2;
          a.position[2] -= uz * push * 2;
        } else {
          a.position[0] -= ux * push;
          a.position[2] -= uz * push;
          b.position[0] += ux * push;
          b.position[2] += uz * push;
        }
        moved = true;
      }
    }
    if (!moved) break;
  }

  // Road graph: prim MST on module centers + arterial cross through centroid.
  const nodes = modules.map((m, i) => ({
    i,
    id: m.id,
    x: m.position[0],
    z: m.position[2],
  }));
  const edges = [];
  if (nodes.length >= 2) {
    const inTree = new Set([0]);
    while (inTree.size < nodes.length) {
      let best = null;
      for (const i of inTree) {
        for (let j = 0; j < nodes.length; j += 1) {
          if (inTree.has(j)) continue;
          const d = Math.hypot(nodes[i].x - nodes[j].x, nodes[i].z - nodes[j].z);
          if (!best || d < best.d) best = { i, j, d };
        }
      }
      if (!best) break;
      inTree.add(best.j);
      edges.push({ from: best.i, to: best.j, length: best.d });
    }
  }

  const entities = [];
  const generatedIds = [];
  const roads = [];

  for (const m of modules) {
    entities.push({
      code: m.code,
      id: m.id,
      position: m.position,
      size: m.size,
      label: m.label,
      aliases: m.aliases,
      role: 'module',
      disclosed: Boolean(m.disclosed),
      lod: 'shell',
    });
    generatedIds.push(m.id);
  }

  // Materialize each MST edge as a road segment (oriented box).
  let roadIndex = 0;
  const pushRoad = (a, b, connects, labelPrefix = 'Road') => {
    roadIndex += 1;
    const mx = (a.x + b.x) / 2;
    const mz = (a.z + b.z) / 2;
    const length = Math.max(6, Math.hypot(b.x - a.x, b.z - a.z));
    const yaw = (Math.atan2(b.x - a.x, b.z - a.z) * 180) / Math.PI;
    const rid = `${root}.rd${roadIndex}`;
    const road = {
      code: 'rd',
      id: rid,
      position: [mx, basePosition[1], mz],
      size: [5.5, 0.08, length],
      rotation: [yaw, 0, 0],
      label: labelPrefix + ' ' + roadIndex,
      aliases: roadIndex === 1 ? ['main-road'] : [],
      role: 'road',
      connects,
      pathPoints: [
        [a.x, 0, a.z],
        [b.x, 0, b.z],
      ],
    };
    entities.push(road);
    roads.push(road);
    generatedIds.push(rid);
    return road;
  };

  for (const edge of edges) {
    const a = nodes[edge.from];
    const b = nodes[edge.to];
    pushRoad(a, b, [modules[edge.from].id, modules[edge.to].id]);
  }

  // Arterial cross through centroid when settlement is large enough (full road graph).
  if (nodes.length >= 4) {
    const cx = nodes.reduce((s, n) => s + n.x, 0) / nodes.length;
    const cz = nodes.reduce((s, n) => s + n.z, 0) / nodes.length;
    const xs = nodes.map((n) => n.x);
    const zs = nodes.map((n) => n.z);
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minZ = Math.min(...zs);
    const maxZ = Math.max(...zs);
    pushRoad(
      { x: minX - 2, z: cz },
      { x: maxX + 2, z: cz },
      ['arterial-ew'],
      'Arterial',
    );
    pushRoad(
      { x: cx, z: minZ - 2 },
      { x: cx, z: maxZ + 2 },
      ['arterial-ns'],
      'Arterial',
    );
  }

  // Centroid plaza pad if no plazas requested but settlement is large.
  if (pz === 0 && modules.length >= 6) {
    const cx = modules.reduce((s, m) => s + m.position[0], 0) / modules.length;
    const cz = modules.reduce((s, m) => s + m.position[2], 0) / modules.length;
    const id = root + '.pzcenter';
    entities.push({
      code: 'pz',
      id,
      position: [cx, basePosition[1], cz],
      size: [14, 0.08, 14],
      label: 'Central Plaza',
      aliases: ['plaza'],
      role: 'module',
    });
    generatedIds.push(id);
  }

  const mstRoadCount = edges.length;
  return {
    ruleId,
    root,
    population: stock?.pop ?? null,
    stock,
    roadTier: stock?.roadTier ?? (density >= 12 ? 'urban' : density >= 7 ? 'arterial' : 'local'),
    lotM: stock?.lotM ?? null,
    density,
    spacing,
    modules: modules.map((m) => m.id),
    roads: roads.map((r) => ({ id: r.id, connects: r.connects, length: r.size[2] })),
    mstRoadCount,
    arterialCount: Math.max(0, roads.length - mstRoadCount),
    entities,
    generatedIds,
    // Spanning MST guarantees module connectivity; arterials are extras.
    reachable: modules.length <= 1 || mstRoadCount >= modules.length - 1,
  };
}

export function planCityFromStatement(statement, { ruleId, basePosition, seed, disclosures = [] }) {
  return planCity({
    ruleId,
    args: statement.args || {},
    seed: statement.seed ?? statement.args?.seed ?? seed,
    basePosition,
    disclosures,
  });
}
