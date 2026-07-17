/**
 * Deterministic WorldState model (Phase 3 scaffold).
 * compileSpatialLang will gradually own less mutable state and hydrate this structure.
 */

import { createHash } from 'node:crypto';

export function createEmptyWorldState(header) {
  return {
    format: 'spatiallang-world-state',
    formatVersion: '0.1.1',
    header: {
      seed: header.seed,
      unit: header.unit ?? 'm',
      tod: header.tod,
      scope: header.scope ?? null,
      moonPhase: header.moonPhase ?? null,
      cloudCover: header.cloudCover ?? null,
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
    material: record.material ?? null,
    parentId: record.parentId ?? null,
    localPosition: record.localPosition ? [...record.localPosition] : null,
    immutable: Boolean(record.immutable),
    deleted: false,
    aliases: record.aliases ?? [],
    ...(record.appearanceColor ? { appearanceColor: record.appearanceColor } : {}),
    ...(record.connects ? { connects: [...record.connects] } : {}),
    ...(record.pathPoints ? { pathPoints: record.pathPoints.map((point) => [...point]) } : {}),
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
      ...(e.material ? { material: e.material } : {}),
      parentId: e.parentId ?? null,
      localPosition: e.localPosition ? e.localPosition.map((n) => Number(n.toFixed(6))) : null,
      immutable: Boolean(e.immutable),
      variant: e.variant ?? null,
      ...(e.appearanceColor ? { appearanceColor: e.appearanceColor } : {}),
      ...(e.connects ? { connects: [...e.connects].map(String).sort() } : {}),
      ...(e.pathPoints
        ? { pathPoints: e.pathPoints.map((point) => point.map((n) => Number(Number(n).toFixed(6)))) }
        : {}),
      ...(e.roadClass ? { roadClass: e.roadClass } : {}),
      ...(e.roadTier ? { roadTier: e.roadTier } : {}),
      ...(e.zone ? { zone: e.zone } : {}),
      ...(e.landCover ? { landCover: e.landCover } : {}),
      ...(e.infrastructureType ? { infrastructureType: e.infrastructureType } : {}),
      ...(e.frontageRoadId ? { frontageRoadId: e.frontageRoadId } : {}),
      ...(e.locationId ? { locationId: e.locationId } : {}),
      ...(e.propFamily ? { propFamily: e.propFamily } : {}),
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
      rulePackVersion: rule.rulePackVersion ?? '1.0.0',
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
      material: entity.material ?? null,
      parentId: entity.parentId ?? null,
      localPosition: entity.localPosition ? [...entity.localPosition] : null,
      immutable: Boolean(entity.immutable),
      variant: entity.variant ?? null,
      deleted: false,
      aliases: entity.aliases ?? [],
      ...(entity.appearanceColor ? { appearanceColor: entity.appearanceColor } : {}),
      ...(entity.connects ? { connects: [...entity.connects] } : {}),
      ...(entity.pathPoints ? { pathPoints: entity.pathPoints.map((point) => [...point]) } : {}),
      ...(entity.roadClass ? { roadClass: entity.roadClass } : {}),
      ...(entity.roadTier ? { roadTier: entity.roadTier } : {}),
      ...(entity.zone ? { zone: entity.zone } : {}),
      ...(entity.landCover ? { landCover: entity.landCover } : {}),
      ...(entity.infrastructureType ? { infrastructureType: entity.infrastructureType } : {}),
      ...(entity.frontageRoadId ? { frontageRoadId: entity.frontageRoadId } : {}),
      ...(entity.locationId ? { locationId: entity.locationId } : {}),
      ...(entity.propFamily ? { propFamily: entity.propFamily } : {}),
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
    aliases: Object.fromEntries(world.aliases instanceof Map ? world.aliases : Object.entries(world.aliases || {})),
    relations: world.relations,
    materials: world.materials,
    tombstones: [...(world.tombstones instanceof Set ? world.tombstones : world.tombstones || [])].sort(),
    deltaHistory: world.deltaHistory,
    timeline: world.timeline,
    cameras: world.cameras,
    queryResults: world.queryResults,
    resourceManifest: world.resourceManifest
      ? {
          profileId: world.resourceManifest.profileId,
          ok: world.resourceManifest.ok,
          estimates: world.resourceManifest.estimates,
        }
      : null,
    worldHash: hashWorldState(world),
  };
}

/**
 * Rehydrate a serialized world-state snapshot into Map/Set form for hashing.
 */
export function deserializeWorldState(snapshot) {
  const world = createEmptyWorldState(snapshot.header || {});
  world.format = snapshot.format ?? world.format;
  world.formatVersion = snapshot.formatVersion ?? world.formatVersion;
  world.ruleActivations = snapshot.ruleActivations ?? [];
  world.relations = snapshot.relations ?? [];
  world.materials = snapshot.materials ?? [];
  world.deltaHistory = snapshot.deltaHistory ?? [];
  world.timeline = snapshot.timeline ?? world.timeline;
  world.cameras = snapshot.cameras ?? [];
  world.queryResults = snapshot.queryResults ?? [];
  world.resourceManifest = snapshot.resourceManifest ?? null;
  world.tombstones = new Set(snapshot.tombstones || []);
  world.aliases = new Map(Object.entries(snapshot.aliases || {}));
  world.entities = new Map();
  for (const entity of snapshot.entities || []) {
    world.entities.set(entity.id, {
      ...entity,
      position: [...(entity.position || [0, 0, 0])],
      rotation: entity.rotation ? [...entity.rotation] : [0, 0, 0],
      size: entity.size ? [...entity.size] : null,
      localPosition: entity.localPosition ? [...entity.localPosition] : null,
      aliases: entity.aliases ?? [],
      pathPoints: entity.pathPoints ? entity.pathPoints.map((point) => [...point]) : undefined,
      connects: entity.connects ? [...entity.connects] : undefined,
    });
  }
  return world;
}

/**
 * Validate entity provenance fields required by ND-002 / Gate C.
 * @returns {{ ok: boolean, issues: string[] }}
 */
export function validateEntityProvenance(entities) {
  const issues = [];
  const allowedOrigins = new Set(['explicit', 'generated', 'cast', 'extra', 'promoted']);
  const list = entities instanceof Map ? [...entities.values()] : [...(entities || [])];
  for (const e of list) {
    if (!e?.id) {
      issues.push('entity-missing-id');
      continue;
    }
    if (!e.origin) issues.push(e.id + ':missing-origin');
    else if (!allowedOrigins.has(e.origin)) issues.push(e.id + ':unknown-origin:' + e.origin);
    if (e.origin === 'generated' && (e.ruleId === null || e.ruleId === undefined || e.ruleId === '')) {
      issues.push(e.id + ':generated-without-ruleId');
    }
    if (typeof e.stableOrdinal !== 'number' || e.stableOrdinal < 0) {
      issues.push(e.id + ':bad-stableOrdinal');
    }
    if (!e.semanticId) issues.push(e.id + ':missing-semanticId');
  }
  return { ok: issues.length === 0, issues };
}

/**
 * Source → world → canonical → world semantic round-trip.
 * @param {Function} compileSpatialLang
 * @param {object} registry
 * @param {string} source
 */
export function roundTripWorldHash(compileSpatialLang, registry, source, options = {}) {
  const pass1 = compileSpatialLang(source, registry, options);
  const snap1 = pass1.worldState ?? serializeWorldStateFromCompile(pass1);
  const hash1 = pass1.worldHash ?? snap1.worldHash;
  const pass2 = compileSpatialLang(pass1.canonicalSource, registry, options);
  const hash2 = pass2.worldHash;
  const rehydrated = deserializeWorldState(
    typeof snap1.entities?.[0] === 'object' || Array.isArray(snap1.entities)
      ? snap1
      : serializeWorldStateFromCompile(pass1),
  );
  const hashRehydrated = hashWorldState(rehydrated);
  return {
    ok: hash1 === hash2,
    hash1,
    hash2,
    hashRehydrated,
    rehydrateAgrees: hashRehydrated === hash1 || hashRehydrated === hash2,
    pass1,
    pass2,
  };
}

/** Best-effort serialize when compile result already carries worldState. */
function serializeWorldStateFromCompile(compiled) {
  if (compiled.worldState) return compiled.worldState;
  return {
    format: 'spatiallang-world-state',
    formatVersion: '0.1.1',
    header: {
      seed: compiled.scene?.seed,
      unit: 'm',
      tod: compiled.scene?.timeOfDay,
    },
    ruleActivations: compiled.resolutionManifest?.rules ?? [],
    entities: compiled.resolutionManifest?.entities ?? [],
    aliases: compiled.resolutionManifest?.aliases ?? {},
    relations: compiled.scene?.relations ?? [],
    materials: [],
    tombstones: compiled.resolutionManifest?.tombstones ?? [],
    deltaHistory: [],
    timeline: compiled.scene?.timeline,
    cameras: compiled.scene?.cameras ?? [],
    queryResults: compiled.scene?.queries ?? [],
    worldHash: compiled.worldHash,
  };
}
