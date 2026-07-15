/** Deterministic vehicle anchor sets and large mobile-room assemblies (v3.8). */

import { deriveSeed, seeded } from './prng.mjs';
import { composeTransform } from '../world/parenting.mjs';

export const SMALL_VEHICLE_ANCHORS = Object.freeze({
  cr: Object.freeze([
    Object.freeze({ name: 'st1', local: [-0.65, 0.45, 0.45], affordances: ['SIT'] }),
    Object.freeze({ name: 'st2', local: [0.65, 0.45, 0.45], affordances: ['SIT'] }),
    Object.freeze({ name: 'st3', local: [-0.65, 0.45, -0.55], affordances: ['SIT'] }),
    Object.freeze({ name: 'st4', local: [0.65, 0.45, -0.55], affordances: ['SIT'] }),
  ]),
  tk: Object.freeze([
    Object.freeze({ name: 'st1', local: [-0.55, 0.7, 1.25], affordances: ['SIT'] }),
    Object.freeze({ name: 'st2', local: [0.55, 0.7, 1.25], affordances: ['SIT'] }),
    Object.freeze({ name: 'bed', local: [0, 0.9, -1.4], affordances: ['SURF', 'LAY'] }),
  ]),
  mc: Object.freeze([
    Object.freeze({ name: 'st1', local: [0, 0.75, 0], affordances: ['SIT'] }),
  ]),
});

export const LARGE_VEHICLE_CODES = Object.freeze(new Set(['bus', 'pn', 'boa', 'tn']));

function normalizedAnchors(entry, code, variant = null) {
  const fromRegistry = entry?.anchorSet?.sockets ?? entry?.anchorSets ?? entry?.anchors;
  const anchors = Array.isArray(fromRegistry) && fromRegistry.length
    ? fromRegistry.map((socket) => ({
      name: socket.name,
      local: socket.position ?? socket.local ?? [0, 0, 0],
      affordances: socket.affordances ?? [],
    }))
    : SMALL_VEHICLE_ANCHORS[code] ?? [];
  // Missing/stripped configurations are variants, never socket deltas.  A
  // stripped vehicle retains its immutable driver socket and omits the rest.
  if (variant === 'stripped') return anchors.filter((socket) => socket.name === 'st1');
  return anchors;
}

export function instantiateVehicleAnchors({ code, parentId, parentPosition, parentRotation = [0, 0, 0], entry = null, variant = null }) {
  return normalizedAnchors(entry, code, variant)
    .map((socket) => {
      const world = composeTransform(
        { position: parentPosition, rotation: parentRotation },
        socket.local,
        [0, 0, 0],
      );
      return {
        id: parentId + '.' + socket.name,
        name: socket.name,
        parentId,
        localPosition: [...socket.local],
        position: world.position,
        rotation: world.rotation,
        affordances: [...socket.affordances],
        immutable: true,
        role: 'anchor-socket',
        variant,
      };
    })
    .sort((a, b) => a.id.localeCompare(b.id));
}

function integerArg(args, key, fallback, max) {
  const value = args?.[key] ?? fallback;
  const number = Number(value);
  if (!Number.isSafeInteger(number) || number < 1 || number > max) {
    const error = new Error('R vehicle argument ' + key + ' is out of range');
    error.code = 'MCG310';
    throw error;
  }
  return number;
}

/**
 * Large vehicles are dual-identity assemblies: one shell plus immutable seat
 * sockets.  The aisle/floor are presentation children; canonical source remains
 * the single R line and pinned rule-pack version.
 */
export function planVehicleAssembly({
  code,
  ruleId,
  args = {},
  basePosition = [0, 0, 0],
  rotation = [0, 0, 0],
  seed = 1,
}) {
  if (!LARGE_VEHICLE_CODES.has(code)) {
    const error = new Error('Unknown large vehicle assembly ' + code);
    error.code = 'MCG204';
    throw error;
  }
  const rows = integerArg(args, 'rows', code === 'bus' ? 10 : code === 'tn' ? 14 : 8, 40);
  const seatsPerRow = integerArg(args, 'seats', code === 'boa' ? 2 : code === 'pn' ? 6 : 4, 8);
  const length = Math.max(5, rows * (code === 'tn' ? 1.2 : 0.85) + 2);
  const width = code === 'pn' ? 5.5 : code === 'boa' ? 3.2 : 2.6;
  const height = code === 'pn' ? 2.4 : code === 'tn' ? 3.5 : 3.0;
  const rng = seeded(deriveSeed(seed, 'vehicle', code, ruleId, rows, seatsPerRow));
  const shell = {
    code,
    id: ruleId,
    position: [...basePosition],
    rotation: [...rotation],
    size: [width, height, length],
    label: code.toUpperCase() + ' ' + ruleId,
    aliases: [],
    role: 'vehicle-shell',
    lod: 'shell',
    dualIdentity: true,
  };
  const entities = [
    shell,
    {
      code: 'pad',
      id: ruleId + '.flr1',
      parentId: ruleId,
      localPosition: [0, 0.25, 0],
      position: composeTransform(shell, [0, 0.25, 0]).position,
      rotation: [...rotation],
      size: [Math.max(1, width - 0.5), 0.08, Math.max(2, length - 1)],
      label: 'Vehicle Floor',
      aliases: [],
      role: 'vehicle-interior',
    },
  ];
  const anchors = [];
  let ordinal = 0;
  for (let row = 1; row <= rows; row += 1) {
    const z = -length / 2 + 1.2 + (row - 1) * ((length - 2.4) / Math.max(1, rows - 1));
    for (let seat = 1; seat <= seatsPerRow; seat += 1) {
      ordinal += 1;
      const side = seat <= Math.ceil(seatsPerRow / 2) ? -1 : 1;
      const within = (seat - 1) % Math.ceil(seatsPerRow / 2);
      const x = side * (0.55 + within * 0.42);
      const local = [x, 0.55, z + (rng() - 0.5) * 0.02];
      const world = composeTransform(shell, local);
      anchors.push({
        id: ruleId + '.st' + ordinal,
        name: 'st' + ordinal,
        parentId: ruleId,
        localPosition: local,
        position: world.position,
        rotation: world.rotation,
        affordances: ['SIT'],
        immutable: true,
        role: 'anchor-socket',
        row,
        seat,
      });
    }
  }
  return {
    code,
    ruleId,
    rulePackVersion: '1.0.0',
    rows,
    seatsPerRow,
    shell,
    entities,
    anchors,
    generatedIds: entities.map((entity) => entity.id).concat(anchors.map((anchor) => anchor.id)),
  };
}
