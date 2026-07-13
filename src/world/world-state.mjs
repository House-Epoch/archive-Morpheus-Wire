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

/** Stable JSON for hash inputs (sorted object keys, no insertion-order drift). */
export function stableStringify(value) {
  if (value === null || typeof value !== 'object') return JSON.stringify(value);
  if (Array.isArray(value)) return '[' + value.map((item) => stableStringify(item)).join(',') + ']';
  const keys = Object.keys(value).sort();
  return '{' + keys.map((key) => JSON.stringify(key) + ':' + stableStringify(value[key])).join(',') + '}';
}

/**
 * Semantic hash over live entities + rules + relations (not presentation primitives).
 * Used for source→world→canonical→world equivalence checks.
 * Object key order in rule args / maps must not affect the hash.
 */
export function hashWorldState(world) {
  const live = [...world.entities.values()]
    .filter((e) => !e.deleted)
    .map((e) => ({
      id: e.id,
      origin: e.origin,
      ruleId: e.ruleId,
      semanticId: e.semanticId,
      // stableOrdinal is generation-order metadata; exclude so canonical arg
      // reorder or equivalent expands hash to the same semantic footprint.
      label: e.label,
      kind: e.kind,
      pose: e.pose ?? null,
      position: e.position.map((n) => Number(n.toFixed(6))),
      rotation: (e.rotation ?? [0, 0, 0]).map((n) => Number(n.toFixed(6))),
      size: e.size ? e.size.map((n) => Number(n.toFixed(6))) : null,
    }))
    .sort((a, b) => a.id.localeCompare(b.id));
  const rules = (world.ruleActivations ?? [])
    .map((rule) => ({
      ordinal: rule.ordinal,
      code: rule.code,
      rootId: rule.rootId,
      args: rule.args ?? {},
      storiesAbove: rule.storiesAbove ?? 0,
      storiesBelow: rule.storiesBelow ?? 0,
    }))
    .sort((a, b) => a.ordinal - b.ordinal || a.rootId.localeCompare(b.rootId));
  const relations = [...(world.relations ?? [])]
    .map((r) => ({
      semanticId: r.semanticId,
      source: r.source,
      target: r.target,
      start: r.start ?? 0,
      end: r.end ?? 0,
    }))
    .sort((a, b) =>
      String(a.semanticId).localeCompare(String(b.semanticId)) ||
      String(a.source).localeCompare(String(b.source)) ||
      String(a.target).localeCompare(String(b.target)),
    );
  const payload = {
    header: world.header,
    rules,
    entities: live,
    relations,
    tombstones: [...world.tombstones].sort(),
    cameras: [...(world.cameras ?? [])].sort((a, b) => (a.time - b.time) || String(a.operation).localeCompare(String(b.operation))),
    frames: world.timeline?.frames ?? [],
    queries: world.queryResults ?? [],
  };
  return createHash('sha256').update(stableStringify(payload)).digest('hex');
}

/**
 * Rebuild world-state entity map from live compiler entities before hashing.
 */
export function syncWorldEntities(world, entitiesIterable) {
  world.entities = new Map();
  for (const entity of entitiesIterable) {
    if (entity.deleted) continue;
    world.entities.set(entity.id, {
      id: entity.id,
      origin: entity.origin ?? 'explicit',
      ruleId: entity.ruleId ?? null,
      semanticId: entity.semanticId,
      stableOrdinal: entity.stableOrdinal ?? 0,
      label: entity.label,
      kind: entity.kind,
      pose: entity.pose ?? null,
      position: [...entity.position],
      rotation: entity.rotation ? [...entity.rotation] : [0, 0, 0],
      size: entity.size ? [...entity.size] : null,
      deleted: false,
      aliases: entity.aliases ?? [],
    });
  }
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
