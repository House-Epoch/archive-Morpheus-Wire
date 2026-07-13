/**
 * Deterministic city() planner (Phase 5).
 * Pure plan of modules + road graph; compiler materializes entities.
 */

import { deriveSeed, seeded } from './prng.mjs';

export const CITY_BASE_SPACING = 5;
export const CITY_MIN_GAP = 2.5;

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
}) {
  const hs = integerArg(args, 'hs', 8, 80);
  const sy = integerArg(args, 'sy', 0, 20);
  const pz = integerArg(args, 'pz', 1, 12);
  const density = integerArg(args, 'dn', 6, 20);
  const spacing = cellSize(density);
  const rng = seeded(deriveSeed(seed, 'city', ruleId, hs, sy, pz, density));

  /** @type {Array<{code:string,id:string,position:number[],size:number[],label:string,aliases:string[],role:string}>} */
  const modules = [];
  const pushModule = (code, index) => {
    const id = `city.${code}${index}`;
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

  // Golden-angle spiral with density-scaled radius + light deterministic jitter.
  for (let i = 0; i < modules.length; i += 1) {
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
        a.position[0] -= ux * push;
        a.position[2] -= uz * push;
        b.position[0] += ux * push;
        b.position[2] += uz * push;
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
    const rid = `city.rd${roadIndex}`;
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
    const id = 'city.pzcenter';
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

export function planCityFromStatement(statement, { ruleId, basePosition, seed }) {
  return planCity({
    ruleId,
    args: statement.args || {},
    seed: statement.seed ?? statement.args?.seed ?? seed,
    basePosition,
  });
}
