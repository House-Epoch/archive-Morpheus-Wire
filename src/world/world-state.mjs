/**
 * Deterministic WorldState model (Phase 3 scaffold).
 * compileMapcog will gradually own less mutable state and hydrate this structure.
 */

import { createHash } from 'node:crypto';

export function createEmptyWorldState(header) {
  return {
    format: 'mapcog-world-state',
    formatVersion: '0.1.1',
    header: {
      seed: header.seed,
      unit: header.unit ?? 'm',
      tod: header.tod,
    },
    ruleActivations: [],
    entities: new Map(),
    aliases: new Map(),
    relations: [],
    materials: [],
    tombstones: new Set(),
    deltaHistory: [],
    timeline: { mode: 'frozen-frames', frames: [], duration: 0 },
    cameras: [],
    queryResults: [],
    resourceManifest: null,
  };
}

export function recordEntity(world, record) {
  if (world.tombstones.has(record.id)) {
    throw new Error('Cannot materialize tombstoned id ' + record.id);
  }
  world.entities.set(record.id, {
    id: record.id,
    origin: record.origin,
    ruleId: record.ruleId ?? null,
    semanticId: record.semanticId,
    stableOrdinal: record.stableOrdinal,
    label: record.label,
    kind: record.kind ?? 'object',
    position: [...record.position],
    rotation: record.rotation ? [...record.rotation] : [0, 0, 0],
    size: record.size ? [...record.size] : null,
    deleted: false,
    aliases: record.aliases ?? [],
  });
  for (const alias of record.aliases ?? []) world.aliases.set(alias, record.id);
  return world.entities.get(record.id);
}

export function tombstoneEntity(world, id) {
  const entity = world.entities.get(id);
  if (entity) entity.deleted = true;
  world.tombstones.add(id);
}

/**
 * Semantic hash over live entities + rules + relations (not presentation primitives).
 * Used for source→world→canonical→world equivalence checks.
 */
export function hashWorldState(world) {
  const live = [...world.entities.values()]
    .filter((e) => !e.deleted)
    .map((e) => ({
      id: e.id,
      origin: e.origin,
      ruleId: e.ruleId,
      semanticId: e.semanticId,
      stableOrdinal: e.stableOrdinal,
      position: e.position.map((n) => Number(n.toFixed(6))),
      rotation: (e.rotation ?? [0, 0, 0]).map((n) => Number(n.toFixed(6))),
      kind: e.kind,
    }))
    .sort((a, b) => a.id.localeCompare(b.id));
  const payload = {
    header: world.header,
    rules: world.ruleActivations,
    entities: live,
    relations: world.relations,
    tombstones: [...world.tombstones].sort(),
    cameras: world.cameras,
    frames: world.timeline.frames,
    queries: world.queryResults,
  };
  return createHash('sha256').update(JSON.stringify(payload)).digest('hex');
}

export function serializeWorldState(world) {
  return {
    format: world.format,
    formatVersion: world.formatVersion,
    header: world.header,
    ruleActivations: world.ruleActivations,
    entities: [...world.entities.values()],
    aliases: Object.fromEntries(world.aliases),
    relations: world.relations,
    materials: world.materials,
    tombstones: [...world.tombstones],
    deltaHistory: world.deltaHistory,
    timeline: world.timeline,
    cameras: world.cameras,
    queryResults: world.queryResults,
    worldHash: hashWorldState(world),
  };
}
