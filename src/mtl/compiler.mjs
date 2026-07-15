import { parseSpatialLang, serializeSpatialLang } from './parser.mjs';
import { SpatialLangSemanticError, MtlSemanticError, fail } from './errors.mjs';
import { PIPELINE_STAGES, stageIds } from './pipeline.mjs';
import { seeded, hash32, PRNG_ID } from '../pcg/prng.mjs';
import { planBuildingFromStatement } from '../pcg/building.mjs';
import { planCityFromStatement } from '../pcg/city.mjs';
import { planCityFromStatement as planLegacyCityFromStatement } from '../pcg/city-legacy.mjs';
import { buildPresentationTour, compileCameras } from '../camera/compiler.mjs';
import { validateRuleStatement, resolveStoryCounts } from './rule-contract.mjs';
import { buildResolutionManifest } from '../world/resolution-manifest.mjs';
import {
  createEmptyWorldState,
  hashWorldState,
  recordEntity,
  serializeWorldState,
  syncWorldEntities,
} from '../world/world-state.mjs';
import { buildSceneIr } from '../ir/emit.mjs';
import { buildSpatialIndex, runSpatialQuery } from '../spatial/queries.mjs';
import { planPath } from '../pcg/path.mjs';
import { planFenceAssembly } from '../pcg/fence.mjs';
import {
  ACTOR_LOCAL_FORWARD_AXIS,
  buildGroundedHumanoidPrototype,
  buildMeshPrototype,
  hasMeshPrototype,
  tintPrototypeColor,
} from '../render/mesh-prototypes.mjs';
import { assertResourcePlan, loadExecutionProfile, planResources } from '../profile/resource-planner.mjs';
import { applyStructuralRelations } from '../world/structural.mjs';
import {
  LARGE_VEHICLE_CODES,
  SMALL_VEHICLE_ANCHORS,
  instantiateVehicleAnchors,
  planVehicleAssembly,
} from '../pcg/vehicles.mjs';
import {
  attachToParent,
  composeTransform,
  findDottedParent,
  rotateYaw,
  translateHierarchy,
} from '../world/parenting.mjs';
import { rotationMatrix } from '../spatial/measurement.mjs';
import {
  applyLazyShellLod,
  collectFocusReferences,
  inferDefaultScope,
  resolvedFocusRoots,
} from '../world/scope.mjs';
import { editDistance } from '../registry/freeze.mjs';
import {
  INTERIOR_ROOM_ENVELOPE_M,
  INTERIOR_STOREY_HEIGHT_M,
  planBedSet,
  planDiningSet,
  planRoomInterior,
  planSofaTv,
} from '../pcg/interiors.mjs';

export { SpatialLangSemanticError, MtlSemanticError, PIPELINE_STAGES, stageIds };

const PROFILE = loadExecutionProfile();
const MAX_SOURCE_BYTES = PROFILE.budgets?.sourceBytes ?? 65536;
const MAX_EXPANDED_ENTITIES = PROFILE.budgets?.expandedNodes ?? 12000;
// Semantic nodes and representative mesh parts are different resources. A
// recognizable low-poly entity commonly expands to 2-4 primitives; final
// triangle/draw/GPU budgets remain enforced by the resource planner.
const PRIMITIVES_PER_EXPANDED_NODE = 4;
const ARRANGEMENT_CODES = new Set(['din', 'bed', 'stv']);
const DERIVED_POSE_RELATIONS = new Set(['sit', 'lay', 'kne']);

function assignEntityPose(entity, pose) {
  entity.pose = { code: pose.code, index: pose.index ?? null };
  if (entity.labelRecord) entity.labelRecord.pose = entity.pose.code;
  return entity.pose;
}

function humanize(value) {
  const spaced = String(value).replaceAll('_', ' ').replaceAll('-', ' ').replace(/([a-z])([0-9]+)/gu, '$1 $2');
  return spaced.replace(/\b[a-z]/gu, (letter) => letter.toUpperCase());
}

function semanticName(entry) {
  return humanize(entry.id.split('.').at(-1));
}

function resolvedLabel(explicit, id, entry, kind) {
  if (explicit) return explicit;
  if (kind === 'person') return EXTRA_ID.test(id) ? id : humanize(id);
  const segment = id.split('.').at(-1);
  // Count expansion appends a numeric path segment (for example
  // `center.lamps.2`). A bare number is not a useful camera-visible label, so
  // retain the catalog meaning while keeping the deterministic instance index.
  if (/^[0-9]+$/u.test(segment)) return semanticName(entry) + ' ' + segment;
  const suffix = segment.startsWith(entry.code) ? segment.slice(entry.code.length) : '';
  if (suffix && /^[0-9]+$/u.test(suffix)) return semanticName(entry) + ' ' + suffix;
  return humanize(segment) || semanticName(entry);
}

/** Short showcase description for camera-visible labels (name + description pair). */
function resolvedDescription(entity, entry) {
  const kind = entity.kind === 'person' ? 'person' : entry.category || entry.tier || 'object';
  const shape = entry.preview?.shape || 'mesh';
  const semantic = semanticName(entry);
  if (entity.kind === 'person') {
    return 'Cast person · ' + semantic + ' · id ' + entity.id;
  }
  return humanize(kind) + ' · ' + semantic + ' · ' + shape;
}

const EXTRA_ID = /^Xt[1-9][0-9]*$/u;

function distance(left, right) {
  return Math.hypot(left[0] - right[0], left[1] - right[1], left[2] - right[2]);
}

function rotateOffset(index, total, spacing = 2) {
  if (total <= 1) return [0, 0, 0];
  const angle = index * 2.399963229728653;
  const radius = spacing * Math.sqrt(index + 1);
  return [Math.cos(angle) * radius, 0, Math.sin(angle) * radius];
}

function isBuildingFootprintParent(parent) {
  return Boolean(
    parent &&
      (parent.role === 'shell' || parent.role === 'building' || parent.entry?.code === 'hs') &&
      Array.isArray(parent.size) &&
      Number.isFinite(parent.size[0]) &&
      Number.isFinite(parent.size[2]),
  );
}

/**
 * Building-root extras should activate the whole footprint instead of forming
 * the small prop-scale spiral used around a chair or room anchor.  A centered,
 * aspect-aware grid is deterministic, stays inset from the shell, and keeps a
 * partial final row balanced rather than biased toward one corner.
 */
function buildingFootprintExtraOffset(parent, index, total) {
  if (total <= 1) return [0, 0, 0];

  const width = Math.max(0, parent.size[0]);
  const depth = Math.max(0, parent.size[2]);
  const insetX = Math.min(1.6, width * 0.25);
  const insetZ = Math.min(1.6, depth * 0.25);
  const halfX = Math.max(0, width / 2 - insetX);
  const halfZ = Math.max(0, depth / 2 - insetZ);

  // Degenerate prefab sizes cannot support a footprint layout safely.
  if (halfX < 0.5 || halfZ < 0.5) return rotateOffset(index, total, 1.15);

  const aspect = halfX / halfZ;
  const columns = Math.max(1, Math.min(total, Math.round(Math.sqrt(total * aspect))));
  const rows = Math.ceil(total / columns);
  const row = Math.floor(index / columns);
  const column = index % columns;
  const rowCount = Math.min(columns, total - row * columns);
  const x = rowCount <= 1 ? 0 : -halfX + (2 * halfX * column) / (rowCount - 1);
  const z = rows <= 1 ? 0 : -halfZ + (2 * halfZ * row) / (rows - 1);
  return [x, 0, z];
}

function extraLocalPosition(parent, index, total) {
  return isBuildingFootprintParent(parent)
    ? buildingFootprintExtraOffset(parent, index, total)
    : rotateOffset(index, total, 1.15);
}

/**
 * A room reference denotes usable interior space, not a literal instruction to
 * stand at the floor-slab center. Keep named cast inside the clear envelope and
 * off the center point so room props and facing targets remain readable.
 */
function roomCastLocalPosition(parent, index) {
  const halfWidth = Math.max(0, Number(parent?.size?.[0] ?? 4.5) / 2);
  const halfDepth = Math.max(0, Number(parent?.size?.[2] ?? 4.5) / 2);
  const availableRadius = Math.max(0, Math.min(halfWidth, halfDepth) - 0.85);
  const radius = Math.min(1.2, availableRadius);
  // Keep slots stable as later D add C statements arrive. A golden-angle walk
  // avoids moving existing cast while distributing each new actor around the room.
  const angle = -Math.PI / 2 + index * Math.PI * (3 - Math.sqrt(5));
  return [Math.cos(angle) * radius, 0, Math.sin(angle) * radius];
}

function roomGridOffset(index, total) {
  if (total <= 1) return [0, 0, 0];
  const columns = Math.ceil(Math.sqrt(total));
  const rows = Math.ceil(total / columns);
  const column = index % columns;
  const row = Math.floor(index / columns);
  const xStep = columns > 1 ? 2.4 / (columns - 1) : 0;
  const zStep = rows > 1 ? 2.4 / (rows - 1) : 0;
  return [
    (column - (columns - 1) / 2) * xStep,
    0,
    (row - (rows - 1) / 2) * zStep,
  ];
}

function referencePlacementClass(reference, ruleByInstanceId) {
  const rule = ruleByInstanceId.get(reference);
  if (rule?.code === 'rom') return 'room';
  if (rule?.code === 'stl' || rule?.code === 'city') return 'region';
  if (rule?.code === 'hs' || rule?.code === 'sty') return 'building';
  const segment = String(reference).split('.').at(-1)?.replace(/\*$/u, '') ?? '';
  if (/^(?:kit|liv|bth|off|rm|bedroom|reading)(?:[0-9]+)?$/u.test(segment)) return 'room';
  return 'generic';
}

function plannedReferenceOffset(index, total, placementClass) {
  if (placementClass === 'room') return roomGridOffset(index, total);
  if (placementClass === 'region') return rotateOffset(index, total, 8);
  if (placementClass === 'building') return rotateOffset(index, total, 7);
  return rotateOffset(index, total, 2.4);
}

function addVector(left, right) {
  return [left[0] + right[0], left[1] + right[1], left[2] + right[2]];
}

function previewSize(entry, sourceSize) {
  if (!sourceSize) return [...entry.preview.size];
  return [sourceSize[0], sourceSize[2], sourceSize[1]];
}

function geometryKey(primitive) {
  return [
    primitive.shape,
    primitive.size?.join(',') ?? '',
    primitive.radius ?? '',
    primitive.height ?? '',
    primitive.segments ?? '',
    primitive.color,
    primitive.opacity,
    primitive.wireframe,
  ].join('|');
}

/**
 * Orchestrated compile (Phase 1 pipeline).
 * Stages: decode → parse → expand → timeline → cameras → queries → resources → emit
 * Expansion/timeline remain collocated for shared mutable world bindings; stage
 * boundaries are traced when options.tracePipeline is true.
 */
export function compileSpatialLang(source, registry, options = {}) {
  const pipelineCtx = {
    source,
    registry,
    options,
    stageLog: [],
  };

  // --- decode ---
  const activeProfile = options.profile ?? PROFILE;
  const maxSourceBytes = activeProfile.budgets?.sourceBytes ?? MAX_SOURCE_BYTES;
  const maxEntities = activeProfile.budgets?.expandedNodes ?? MAX_EXPANDED_ENTITIES;
  const maxPrimitives = activeProfile.budgets?.primitives ??
    (activeProfile.budgets?.expandedNodes ?? MAX_EXPANDED_ENTITIES) * PRIMITIVES_PER_EXPANDED_NODE;
  const sourceBytes = Buffer.byteLength(source, 'utf8');
  if (sourceBytes > maxSourceBytes) {
    fail('Source exceeds the ' + maxSourceBytes + '-byte low-RAM limit', 'MCG401');
  }
  pipelineCtx.stageLog.push('decode');

  // --- parse ---
  const ast = parseSpatialLang(source);
  const ruleOrdinalByStatement = new Map(
    ast.statements
      .filter((statement) => statement.type === 'rule')
      .map((statement, index) => ({
        statement,
        index,
        canonical: serializeSpatialLang({ statements: [statement] }),
      }))
      .sort((left, right) => left.canonical.localeCompare(right.canonical) || left.index - right.index)
      .map((item, index) => [item.statement, index + 1]),
  );
  const canonicalRuleOrdinal = (statement) => ruleOrdinalByStatement.get(statement) ?? 0;
  const effectiveScope = ast.header.scope ?? inferDefaultScope(ast.statements.filter((statement) => statement.type === 'rule'));
  pipelineCtx.stageLog.push('parse');
  const entities = new Map();
  const aliases = new Map();
  const primitives = [];
  const labels = [];
  const relations = [];
  const dependencies = [];
  const cameras = [];
  const frames = [];
  const queryResults = [];
  const tombstones = new Set();
  const deferredPlacements = [];
  const castStatements = [];
  const extrasStatements = [];
  const relationStatements = [];
  const materialStatements = [];
  const deltaStatements = [];
  const actStatements = [];
  const cameraStatements = [];
  const queryStatements = [];
  const warnings = [];
  const ruleManifests = [];
  const rulesByInstanceId = new Map(
    ast.statements
      .filter((statement) => statement.type === 'rule' && statement.instanceId)
      .map((statement) => [statement.instanceId, statement]),
  );
  const placementsByReference = new Map();
  for (const statement of ast.statements) {
    if (statement.type !== 'place' || !statement.atRef) continue;
    if (!placementsByReference.has(statement.atRef)) placementsByReference.set(statement.atRef, []);
    placementsByReference.get(statement.atRef).push(statement);
  }
  for (const [reference, statements] of placementsByReference) {
    const placementClass = referencePlacementClass(reference, rulesByInstanceId);
    statements.forEach((statement, index) => {
      statement._referenceLocalPosition = plannedReferenceOffset(index, statements.length, placementClass);
    });
  }
  const disclosedPlacementIds = new Set(
    ast.statements.filter((statement) => statement.type === 'place').map((statement) => statement.id),
  );
  const nestedRuleDisclosurePositions = new Map();
  const worldState = createEmptyWorldState({
    seed: ast.header.s,
    unit: ast.header.u ?? 'm',
    tod: ast.header.tod,
    scope: effectiveScope,
    moonPhase: ast.header.mn ?? null,
    cloudCover: ast.header.cld ?? null,
  });
  let extraCounter = 0;
  let automaticPosition = 0;
  let ruleCounter = 0;
  let stableOrdinal = 0;

  const actorEntry = Object.freeze({
    code: 'person',
    id: 'actor.person.key_cast',
    kind: 'dynamic_mesh',
    category: 'actor',
    affordances: ['ANCHOR'],
    preview: { shape: 'person', size: [0.6, 1.9, 0.4], color: '#ef8f6b' },
  });
  const extraEntry = Object.freeze({
    ...actorEntry,
    code: 'extra',
    id: 'actor.person.extra',
    preview: { ...actorEntry.preview, color: '#cb8067' },
  });
  const socketEntry = Object.freeze({
    code: 'socket',
    id: 'anchor.vehicle.socket',
    kind: 'anchor',
    category: 'vehicle',
    affordances: [],
    preview: { shape: 'box', size: [0.05, 0.05, 0.05], color: '#000000' },
  });
  // Catalog preview colors intentionally share a neutral baseline.  Preserve
  // explicit materials, while giving default world infrastructure enough
  // semantic contrast to read in the WebGL viewer and server snapshots.
  const DEFAULT_PRESENTATION_COLORS = Object.freeze({
    'prefab.building.house': '#b7825c',
    'prefab.building.shack': '#9e704f',
    'prefab.building.skyscraper': '#718ca2',
    'prefab.city.mall': '#a47f68',
    'prefab.city.gas_station': '#6f8391',
    'module.city.road': '#4d5a66',
    'module.city.plaza': '#bea56f',
    'mesh.urban.sidewalk': '#aaa59a',
    'mesh.urban.parking_lot': '#59636b',
    'mesh.urban.crosswalk': '#d7d0bf',
    'mesh.terrain.hill': '#6f8958',
    'mesh.terrain.grass_patch': '#6f985b',
    'mesh.terrain.rock': '#8e8271',
  });
  // Small high-contrast details make roads and parking readable in regional
  // snapshots without changing either authored colors or material semantics.
  // These are deliberately used only for catalog-default presentation.
  const DEFAULT_PRESENTATION_DETAIL_COLORS = Object.freeze({
    'module.city.road': Object.freeze({ marking: '#beb79e' }),
    'mesh.urban.parking_lot': Object.freeze({ marking: '#aaa48d' }),
  });

  function presentationColor(entry, color, materialRecord) {
    if (color || materialRecord?.color) return color ?? materialRecord.color;
    return DEFAULT_PRESENTATION_COLORS[entry.id] ?? entry.preview.color;
  }

  function presentationPartColor(entry, color, part, useDefaultDetailPalette) {
    const detail = useDefaultDetailPalette
      ? DEFAULT_PRESENTATION_DETAIL_COLORS[entry.id]?.[part.materialRole]
      : null;
    return tintPrototypeColor(detail ?? color, part.colorFactor);
  }

  function ensureCapacity(site) {
    if (entities.size >= maxEntities) fail('Expanded entity limit exceeded', 'MCG402', site);
    if (primitives.length >= maxPrimitives) fail('Prototype primitive limit exceeded', 'MCG402', site);
  }

  function defaultPosition() {
    const index = automaticPosition;
    automaticPosition += 1;
    const columns = 8;
    return [((index % columns) - 3.5) * 4, 0, Math.floor(index / columns) * 4];
  }

  function registerAlias(alias, id) {
    if (!alias || alias === id) return;
    if (aliases.has(alias) && aliases.get(alias) !== id) return;
    aliases.set(alias, id);
  }

  function addPrimitive(entity, suffix, shape, size, color, options = {}) {
    ensureCapacity(entity.id);
    const baseY = entity.position[1];
    const height = size[1];
    const horizontalRadius = Math.max(size[0], size[2]) / 2;
    const shapeScale = shape === 'sphere'
      ? [size[0] / Math.max(horizontalRadius * 2, 1e-9), size[1] / Math.max(horizontalRadius * 2, 1e-9), size[2] / Math.max(horizontalRadius * 2, 1e-9)]
      : shape === 'cylinder' || shape === 'cone'
        ? [size[0] / Math.max(horizontalRadius * 2, 1e-9), 1, size[2] / Math.max(horizontalRadius * 2, 1e-9)]
        : [1, 1, 1];
    const primitive = {
      id: options.id ?? entity.id + suffix,
      entityId: entity.id,
      semanticId: entity.semanticId,
      entityCode: entity.entry?.code ?? null,
      label: entity.label,
      kind: entity.kind,
      role: entity.role ?? null,
      lod: entity.lod ?? null,
      partRole: options.partRole ?? null,
      floor: entity.floor ?? null,
      roomId: options.roomId ?? entity.roomId ?? null,
      roomIds: options.roomIds ?? entity.roomIds ?? null,
      wallSide: options.wallSide ?? entity.wallSide ?? null,
      wallOwners: options.wallOwners ?? entity.wallOwners ?? null,
      sharedWall: options.sharedWall ?? entity.sharedWall ?? false,
      boundaryId: options.boundaryId ?? entity.boundaryId ?? null,
      parentId: options.parentId ?? entity.parentId ?? null,
      ...(entity.actorFidelity
        ? {
            actorFidelity: entity.actorFidelity,
            actorForwardAxis: [...entity.actorForwardAxis],
          }
        : {}),
      shape,
      // Full meter extents are authoritative for bounds and measurement.  The
      // legacy radius/height fields remain for geometry compatibility.
      size: [...size],
      radius: shape === 'sphere' || shape === 'cylinder' || shape === 'cone' ? horizontalRadius : undefined,
      height: shape === 'cylinder' || shape === 'cone' ? height : undefined,
      segments: options.segments ?? (shape === 'cone' ? 4 : undefined),
      position: options.position ?? [entity.position[0], baseY + height / 2, entity.position[2]],
      rotation: options.rotation ? [...options.rotation] : [...entity.rotation],
      entityRotation: entity.kind === 'person' ? [...entity.rotation] : undefined,
      scale: options.scale ? [...options.scale] : shapeScale,
      color,
      colorFactor: options.colorFactor ?? 1,
      opacity: options.opacity ?? 1,
      wireframe: options.wireframe ?? false,
      visible: true,
    };
    primitives.push(primitive);
    entity.primitiveIds.push(primitive.id);
    return primitive;
  }

  /**
   * Compose a prototype-local offset with the entity's full Ry*Rx*Rz rotation
   * (renderer convention). composeTransform is yaw-only for placement grammar.
   */
  function composePrototypeTransform(entity, localPosition = [0, 0, 0], localRotation = [0, 0, 0]) {
    const parentPosition = entity?.position ?? [0, 0, 0];
    const parentRotation = entity?.rotation ?? [0, 0, 0];
    const matrix = rotationMatrix(parentRotation);
    const offset = [
      matrix[0][0] * localPosition[0] + matrix[0][1] * localPosition[1] + matrix[0][2] * localPosition[2],
      matrix[1][0] * localPosition[0] + matrix[1][1] * localPosition[1] + matrix[1][2] * localPosition[2],
      matrix[2][0] * localPosition[0] + matrix[2][1] * localPosition[1] + matrix[2][2] * localPosition[2],
    ];
    return {
      position: [
        parentPosition[0] + offset[0],
        parentPosition[1] + offset[1],
        parentPosition[2] + offset[2],
      ],
      rotation: [
        (parentRotation[0] ?? 0) + (localRotation[0] ?? 0),
        (parentRotation[1] ?? 0) + (localRotation[1] ?? 0),
        (parentRotation[2] ?? 0) + (localRotation[2] ?? 0),
      ],
    };
  }

  /**
   * Materialize a low-poly recipe while preserving one semantic entity root.
   * Prototype-local parts are composed through the entity transform; fence
   * planner parts already publish world positions and stable primitive IDs.
   */
  function addPrototypeParts(entity, parts, color, options = {}) {
    for (const part of parts) {
      const worldTransform = part.position
        ? { position: part.position, rotation: part.rotation ?? entity.rotation }
        : composePrototypeTransform(entity, part.localPosition ?? [0, 0, 0], part.rotation ?? [0, 0, 0]);
      addPrimitive(entity, ':' + part.id, part.shape, part.size, presentationPartColor(
        entity.entry,
        color,
        part,
        options.useDefaultDetailPalette === true,
      ), {
        id: part.position ? part.id : entity.id + ':' + part.id,
        position: worldTransform.position,
        rotation: worldTransform.rotation,
        opacity: (options.opacity ?? 1) * (part.opacity ?? 1),
        wireframe: options.wireframe ?? false,
        segments: part.segments,
        partRole: part.role ?? part.materialRole ?? null,
        colorFactor: part.colorFactor ?? 1,
      });
    }
  }

  function addPersonPrototype(entity, color, options = {}) {
    const prototype = buildGroundedHumanoidPrototype(entity.size, {
      semanticId: entity.entry.id,
      code: entity.entry.code,
      variant: entity.variant ?? 'person',
      fidelity: entity.actorFidelity,
    });
    addPrototypeParts(entity, prototype.parts, color, options);
  }

  /** Replace an extra's representative icon when D pro turns it into named cast. */
  function rebuildPersonPrototype(entity) {
    const owned = new Set(entity.primitiveIds);
    for (let index = primitives.length - 1; index >= 0; index -= 1) {
      if (owned.has(primitives[index].id)) primitives.splice(index, 1);
    }
    entity.primitiveIds = [];
    const materialRecord = entity.material ? registry.materialsByCode.get(entity.material) : null;
    addPersonPrototype(entity, materialRecord?.color ?? entity.entry.preview.color);
  }

  function addEntity({
    id,
    entry,
    position,
    rotation = [0, 0, 0],
    size = null,
    label = null,
    kind = 'object',
    material = null,
    color = null,
    opacity,
    wireframe,
    origin = null,
    ruleId = null,
    role = null,
    parentId = null,
    localPosition = null,
    immutable = false,
    renderable = true,
    affordances = null,
    floor = null,
    placement = null,
    lod = null,
    variant = null,
    roomId = null,
    roomIds = null,
    wallSide = null,
    wallOwners = null,
    sharedWall = false,
    boundaryId = null,
    prototypeParts = null,
  }) {
    if (entities.has(id) || tombstones.has(id)) fail('Duplicate or tombstoned entity ID ' + id, 'MCG305', 'P:' + id);
    ensureCapacity('P:' + id);
    const resolvedSize = size ?? [...entry.preview.size];
    const resolvedKind = kind === 'person' ? 'person' : entry.category === 'actor' ? 'actor-prop' : kind;
    const parentEntity = parentId ? entities.get(parentId) : null;
    const resolvedRoomId = roomId ?? (parentEntity?.role === 'room' ? parentEntity.id : parentEntity?.roomId ?? null);
    const entity = {
      id,
      semanticId: entry.id,
      role,
      entry,
      position: [...position],
      rotation: [...rotation],
      size: [...resolvedSize],
      label: resolvedLabel(label, id, entry, resolvedKind),
      kind: resolvedKind,
      material,
      appearanceColor: color,
      affordances: new Set(affordances ?? entry.affordances ?? []),
      primitiveIds: [],
      deleted: false,
      parentId,
      localPosition: localPosition ? [...localPosition] : null,
      inheritsTransform: Boolean(parentId),
      immutable: Boolean(immutable),
      addressableOnly: !renderable,
      floor,
      placement,
      lod,
      variant,
      roomId: resolvedRoomId,
      roomIds: roomIds ? [...roomIds] : resolvedRoomId ? [resolvedRoomId] : [],
      wallSide,
      wallOwners: wallOwners ? wallOwners.map((owner) => ({ ...owner })) : [],
      sharedWall: Boolean(sharedWall),
      boundaryId,
      actorFidelity: resolvedKind === 'person'
        ? entry.id === actorEntry.id ? 'key-cast' : 'representative'
        : null,
      actorForwardAxis: resolvedKind === 'person' ? [...ACTOR_LOCAL_FORWARD_AXIS] : null,
    };
    entities.set(id, entity);
    stableOrdinal += 1;
    entity.stableOrdinal = stableOrdinal;
    entity.origin = origin ?? (resolvedKind === 'person' ? 'cast' : 'explicit');
    entity.ruleId = ruleId;
    try {
      recordEntity(worldState, {
        id,
        origin: entity.origin,
        ruleId: entity.ruleId,
        semanticId: entry.id,
        stableOrdinal: entity.stableOrdinal,
        label: entity.label,
        kind: entity.kind,
        position: entity.position,
        rotation: entity.rotation,
        size: entity.size,
        material: entity.material,
        parentId: entity.parentId,
        localPosition: entity.localPosition,
        immutable: entity.immutable,
        variant: entity.variant,
        roomId: entity.roomId,
        roomIds: entity.roomIds,
        wallSide: entity.wallSide,
        wallOwners: entity.wallOwners,
        sharedWall: entity.sharedWall,
        boundaryId: entity.boundaryId,
      });
    } catch {
      /* world-state scaffold must not block compile; errors re-thrown when fully enforced */
    }
    const materialRecord = material ? registry.materialsByCode.get(material) : null;
    const resolvedColor = presentationColor(entry, color, materialRecord);
    if (!renderable) {
      return entity;
    }
    const useDefaultDetailPalette = !color && !materialRecord?.color;
    if (prototypeParts) {
      addPrototypeParts(entity, prototypeParts, resolvedColor, { opacity, wireframe, useDefaultDetailPalette });
    } else if (resolvedKind === 'person') {
      addPersonPrototype(entity, resolvedColor, { opacity, wireframe });
    } else if (role !== 'shell' && hasMeshPrototype(entry)) {
      const prototype = buildMeshPrototype(entry, { size: resolvedSize });
      addPrototypeParts(entity, prototype.parts, resolvedColor, { opacity, wireframe, useDefaultDetailPalette });
    } else if (entry.kind !== 'primitive' && role !== 'shell') {
      fail('Missing procedural mesh prototype for ' + entry.id, 'MCG404', 'P:' + id);
    } else {
      addPrimitive(entity, '', entry.preview.shape, resolvedSize, resolvedColor, { opacity, wireframe });
    }
    const labelHeight = resolvedKind === 'person' ? 2.12 : Math.max(0.25, resolvedSize[1] + 0.22);
    const labelRecord = {
      id,
      text: entity.label,
      description: resolvedDescription(entity, entry),
      kind: resolvedKind,
      semanticId: entry.id,
      role: entity.role ?? null,
      position: [position[0], position[1] + labelHeight, position[2]],
      priority: resolvedKind === 'person' ? 0 : 2,
    };
    labels.push(labelRecord);
    entity.labelRecord = labelRecord;
    return entity;
  }

  function addAddressableAnchor(anchor, ruleId = null) {
    return addEntity({
      id: anchor.id,
      entry: socketEntry,
      position: anchor.position,
      rotation: anchor.rotation ?? [0, 0, 0],
      size: [0.05, 0.05, 0.05],
      label: anchor.name ?? anchor.id.split('.').at(-1),
      kind: 'anchor',
      origin: 'generated',
      ruleId: ruleId ?? anchor.parentId,
      role: anchor.role ?? 'anchor-socket',
      parentId: anchor.parentId,
      localPosition: anchor.localPosition,
      immutable: anchor.immutable !== false,
      renderable: false,
      affordances: anchor.affordances ?? [],
    });
  }

  function addVehicleAnchors(entity) {
    const anchors = instantiateVehicleAnchors({
      code: entity.entry?.code,
      parentId: entity.id,
      parentPosition: entity.position,
      parentRotation: entity.rotation,
      entry: entity.entry,
      variant: entity.variant,
    });
    for (const anchor of anchors) addAddressableAnchor(anchor, entity.ruleId ?? entity.id);
    return anchors;
  }

  function exactEntity(reference) {
    const id = entities.has(reference) ? reference : aliases.get(reference);
    return id ? entities.get(id) : null;
  }

  function selectorCandidates(selector) {
    const prefix = selector.slice(0, -1);
    const ids = new Set();
    for (const id of entities.keys()) if (id.startsWith(prefix)) ids.add(id);
    for (const [alias, id] of aliases) if (alias.startsWith(prefix)) ids.add(id);
    return [...ids].map((id) => entities.get(id)).filter((entity) => entity && !entity.deleted);
  }

  function resolveReference(reference, subjectPosition = [0, 0, 0], site = 'DOC') {
    if (reference.endsWith('*')) {
      const candidates = selectorCandidates(reference);
      if (candidates.length === 0) fail('Unresolved selector ' + reference, 'MCG306', site);
      candidates.sort((left, right) => {
        const delta = distance(left.position, subjectPosition) - distance(right.position, subjectPosition);
        return Math.abs(delta) > 1e-9 ? delta : left.id.localeCompare(right.id);
      });
      return candidates[0];
    }
    const entity = exactEntity(reference);
    if (!entity || entity.deleted) fail('Unresolved reference ' + reference, 'MCG306', site);
    return entity;
  }

  function recordPlacementSizeWarning(statement, entry, id) {
    if (!statement.size) return;
    const defaults = entry.preview?.size ?? previewSize(entry, statement.size);
    const internalSize = previewSize(entry, statement.size);
    const exceptional = internalSize.some((value, axis) => value < defaults[axis] * 0.67 || value > defaults[axis] * 1.5);
    if (!exceptional) return;
    const intentional = Boolean(statement.sizeIntentional ?? statement.intentionalSize);
    warnings.push({
      code: intentional ? 'MCG-SIZE-INTENTIONAL' : 'MCG-SIZE-WARN',
      severity: 'warning',
      message: intentional
        ? id + ' intentionally exceeds the catalog sanity band; s!= confirmation retained.'
        : id + ' size is outside the catalog sanity band; use s!= to confirm intent.',
      repairLine: intentional
        ? 'E? P:' + id + ' size-intentional confirmed=yes'
        : 'E? P:' + id + ' size-out-of-range sugg=s!=',
    });
  }

  function placeFenceAssembly(statement, entry, base) {
    const dottedParentId = findDottedParent(statement.id, entities);
    const explicitParent = statement._parentId ? entities.get(statement._parentId) : null;
    const dottedParent = dottedParentId ? entities.get(dottedParentId) : null;
    const parent = explicitParent ?? dottedParent;
    const localBase = statement._localPosition ?? statement.position ?? [0, 0, 0];
    const centerTransform = parent
      ? composeTransform(parent, localBase, statement.rotation)
      : { position: [...base], rotation: [...statement.rotation] };
    const resolvedSize = previewSize(entry, statement.size);

    let controls;
    if (statement.spline?.length >= 2) {
      controls = statement.spline.map((point) => parent
        ? composeTransform(parent, point, statement.rotation).position
        : [...point]);
    } else {
      const lengthM = resolvedSize[0] * statement.count;
      const assemblyTransform = {
        position: centerTransform.position,
        rotation: centerTransform.rotation,
      };
      controls = [
        composeTransform(assemblyTransform, [-lengthM / 2, 0, 0]).position,
        composeTransform(assemblyTransform, [lengthM / 2, 0, 0]).position,
      ];
    }

    let plan;
    try {
      plan = planFenceAssembly({
        assemblyId: statement.id,
        controls,
        heightM: resolvedSize[1],
        thicknessM: resolvedSize[2],
        postSizeM: Math.max(resolvedSize[2], Math.min(0.12, resolvedSize[0] * 0.05)),
        railHeightM: Math.min(resolvedSize[1] / 3, Math.max(0.04, resolvedSize[1] * 0.07)),
      });
    } catch (error) {
      fail(error.message, 'MCG310', 'P:' + statement.id);
    }

    const entity = addEntity({
      id: statement.id,
      entry,
      position: [plan.bounds.center[0], plan.bounds.min[1], plan.bounds.center[2]],
      rotation: [0, 0, 0],
      size: plan.bounds.size,
      label: statement.label,
      material: statement.material,
      role: 'fence-assembly',
      parentId: parent?.id ?? null,
      localPosition: parent ? localBase : null,
      variant: statement.variant ?? null,
      prototypeParts: plan.parts,
    });
    entity.fencePlan = plan;
    entity.spline = plan.controls;
    for (const primitive of primitives) {
      if (primitive.entityId !== entity.id) continue;
      primitive.spline = plan.controls;
      primitive.fenceAssembly = true;
    }
    recordPlacementSizeWarning(statement, entry, statement.id);
    registerAlias(statement.id, entity.id);
    return [entity];
  }

  function placementBase(statement, position) {
    const entry = registry.byCode.get(statement.code);
    if (!entry) {
      const suggestion = [...registry.byCode.keys()]
        .map((code) => ({ code, distance: editDistance(statement.code, code) }))
        .sort((left, right) => left.distance - right.distance || left.code.localeCompare(right.code))[0]?.code ?? null;
      fail('Unknown object code ' + statement.code, 'MCG201', 'P:' + statement.id, suggestion);
    }
    if (statement.material && !registry.materialsByCode.has(statement.material)) fail('Unknown material ' + statement.material, 'MCG202', 'P:' + statement.id);
    const base = position ?? statement.position ?? (statement.spline?.length ? [0, 0, 0] : defaultPosition());
    if (entry.code === 'fn' && (statement.count > 1 || statement.spline?.length >= 2)) {
      return placeFenceAssembly(statement, entry, base);
    }
    const expanded = [];
    for (let index = 0; index < statement.count; index += 1) {
      const id = statement.count === 1 ? statement.id : statement.id + '.' + (index + 1);
      const offset = rotateOffset(index, statement.count, Math.max(1.4, entry.preview.size[0]));
      const dottedParentId = findDottedParent(id, entities);
      const explicitParent = statement._parentId ? entities.get(statement._parentId) : null;
      const dottedParent = dottedParentId ? entities.get(dottedParentId) : null;
      const parent = explicitParent ?? dottedParent;
      const localBase = position
        ? statement._localPosition ?? [0, 0, 0]
        : statement.position ?? base;
      const localPosition = addVector(localBase, offset);
      const transform = parent
        ? composeTransform(parent, localPosition, statement.rotation)
        : { position: addVector(base, offset), rotation: statement.rotation };
      const entity = addEntity({
        id,
        entry,
        position: transform.position,
        rotation: transform.rotation,
        size: previewSize(entry, statement.size),
        label: statement.count === 1 ? statement.label : statement.label ? statement.label + ' ' + (index + 1) : null,
        material: statement.material,
        parentId: parent?.id ?? null,
        localPosition: parent ? localPosition : null,
        variant: statement.variant ?? null,
      });
      recordPlacementSizeWarning(statement, entry, id);
      if (Object.hasOwn(SMALL_VEHICLE_ANCHORS, entry.code)) addVehicleAnchors(entity);
      expanded.push(entity);
      if (statement.count > 1) registerAlias(statement.id + (index + 1), id);
    }
    if (expanded.length) registerAlias(statement.id, expanded[0].id);
    return expanded;
  }

  function addGenerated(code, id, position, aliasesToAdd = [], options = {}) {
    const entry = registry.byCode.get(code);
    if (!entry) fail('Registry is missing generated code ' + code, 'MCG201', 'R:' + id);
    const entity = addEntity({
      id,
      entry,
      position,
      ...options,
      origin: 'generated',
      ruleId: options.ruleId ?? null,
    });
    if (!entity.parentId) {
      const dottedParentId = findDottedParent(id, entities);
      const dottedParent = dottedParentId ? entities.get(dottedParentId) : null;
      if (dottedParent) {
        attachToParent(entity, dottedParent);
        entity.roomId = entity.roomId ?? (dottedParent.role === 'room' ? dottedParent.id : dottedParent.roomId ?? null);
        for (const primitive of primitives) {
          if (primitive.entityId !== entity.id) continue;
          primitive.parentId = dottedParent.id;
          primitive.roomId = primitive.roomId ?? entity.roomId;
        }
      }
    }
    for (const alias of aliasesToAdd) registerAlias(alias, id);
    if (Object.hasOwn(SMALL_VEHICLE_ANCHORS, code)) addVehicleAnchors(entity);
    return entity;
  }

  function integerArg(statement, key, fallback, maximum = 100) {
    const value = statement.args[key];
    if (value === undefined || value === null || value === 'auto') return fallback;
    if (!Number.isSafeInteger(value) || value < 0 || value > maximum) fail('R ' + statement.code + ' argument ' + key + ' is out of range', 'MCG310', 'R:' + statement.code);
    return value;
  }

  function explicitRuleId(statement) {
    return statement.instanceId ?? statement.id ?? null;
  }

  function placementDisclosures(rootId, rootPosition = [0, 0, 0]) {
    const placements = ast.statements
      .filter((candidate) => candidate.type === 'place' && candidate.id.startsWith(rootId + '.'))
      .map((candidate) => ({
        code: candidate.code,
        id: candidate.id,
        position: candidate.position
          ? addVector(rootPosition, candidate.position)
          : addVector(rootPosition, candidate._referenceLocalPosition ?? [0, 0, 0]),
        size: candidate.size ? previewSize(registry.byCode.get(candidate.code), candidate.size) : undefined,
        label: candidate.label,
      }));
    const nestedRules = ast.statements
      .filter((candidate) =>
        candidate.type === 'rule'
        && candidate.instanceId?.startsWith(rootId + '.')
        && (candidate.code === 'hs' || candidate.code === 'sty'))
      .sort((left, right) => left.instanceId.localeCompare(right.instanceId));
    const ruleDisclosures = nestedRules.map((candidate, index) => {
      const localPosition = plannedReferenceOffset(index, nestedRules.length, 'region');
      const position = addVector(rootPosition, localPosition);
      nestedRuleDisclosurePositions.set(candidate.instanceId, position);
      const roomCount = ['rm', 'kit', 'liv', 'bth', 'off']
        .reduce((sum, key) => sum + Number(candidate.args?.[key] ?? 0), 0);
      const footprint = Math.max(10, Math.min(32, Math.ceil(Math.sqrt(Math.max(1, roomCount))) * 6));
      const stories = Math.max(1, Number(candidate.storiesUp ?? candidate.args?.story ?? 1));
      return {
        code: 'hs',
        id: candidate.instanceId,
        position,
        size: [footprint, stories * INTERIOR_STOREY_HEIGHT_M, Math.max(8, footprint - 2)],
        label: candidate.instanceId.split('.').at(-1),
      };
    });
    return [...placements, ...ruleDisclosures].sort((left, right) => left.id.localeCompare(right.id));
  }

  function expandBuilding(statement) {
    ruleCounter += 1;
    const id = explicitRuleId(statement) ?? (statement.code === 'sty' ? 'sty' : 'bld') + ruleCounter;
    const story = resolveStoryCounts(statement);
    const fallbackPosition = defaultPosition();
    const basePosition = nestedRuleDisclosurePositions.has(id)
      ? [...nestedRuleDisclosurePositions.get(id)]
      : fallbackPosition;
    let plan;
    try {
      plan = planBuildingFromStatement(statement, {
        ruleId: id,
        basePosition,
        seed: statement.seed ?? ast.header.s,
      });
    } catch (error) {
      fail(error.message, error.code ?? 'MCG310', 'R:' + (statement.line ?? id));
    }

    const generatedIds = [];
    for (const ent of plan.entities) {
      if (disclosedPlacementIds.has(ent.id)) continue;
      const entity = addGenerated(ent.code, ent.id, ent.position, ent.aliases ?? [], {
        size: ent.size,
        label: ent.label,
        opacity: ent.opacity,
        wireframe: ent.wireframe,
        rotation: ent.rotation ?? [0, 0, 0],
        ruleId: id,
        role: ent.role ?? null,
        floor: ent.floor ?? null,
        placement: ent.placement ?? null,
        lod: ent.lod ?? null,
        parentId: ent.parentId ?? null,
        localPosition: ent.localPosition ?? null,
        roomId: ent.roomId ?? null,
        roomIds: ent.roomIds ?? null,
        wallSide: ent.wallSide ?? null,
        wallOwners: ent.wallOwners ?? null,
        sharedWall: ent.sharedWall ?? false,
        boundaryId: ent.boundaryId ?? null,
      });
      generatedIds.push(entity.id);
      if (ent.floor != null) entity.floor = ent.floor;
      if (ent.kind) entity.roomKind = ent.kind;
      if (ent.parentId) entity.parentId = ent.parentId;
      if (ent.localPosition) entity.localPosition = [...ent.localPosition];
    }

    registerAlias('building', id);
    worldState.ruleActivations.push({
      ordinal: canonicalRuleOrdinal(statement),
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: plan.storiesAbove ?? story.aboveGround,
      storiesBelow: plan.storiesBelow ?? story.basement,
      rulePackVersion: plan.rulePackVersion ?? '1.0.0',
    });
    ruleManifests.push({
      ordinal: ruleCounter,
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: plan.storiesAbove ?? story.aboveGround,
      storiesBelow: plan.storiesBelow ?? story.basement,
      generatedIds: [...new Set(generatedIds)],
      rooms: (plan.rooms || []).map((r) => r.id),
      shellSize: plan.shellSize,
      disclosures: placementDisclosures(id, basePosition).map((item) => item.id),
      rulePackVersion: plan.rulePackVersion ?? '1.0.0',
      interiors: plan.interiors ?? null,
      gateAssertions: plan.gateAssertions ?? null,
      hermetic: true,
    });
  }

  function expandCity(statement) {
    ruleCounter += 1;
    const id = explicitRuleId(statement) ?? (statement.code === 'stl' ? 'stl' : 'city') + ruleCounter;
    const fallbackPosition = defaultPosition();
    const existingNestedDisclosures = [...entities.values()]
      .filter((entity) => entity.id.startsWith(id + '.') && entity.ruleId === entity.id)
      .sort((left, right) => left.id.localeCompare(right.id));
    const basePosition = existingNestedDisclosures.length
      ? [...existingNestedDisclosures[0].position]
      : fallbackPosition;
    const disclosures = placementDisclosures(id, basePosition);
    if (explicitRuleId(statement) && !entities.has(id)) {
      addEntity({
        id,
        entry: socketEntry,
        position: basePosition,
        label: id,
        kind: 'assembly',
        origin: 'generated',
        ruleId: id,
        role: 'assembly-root',
        renderable: false,
      });
    }
    const settlementRoot = entities.get(id);
    for (const disclosure of existingNestedDisclosures) {
      if (!settlementRoot || disclosure.parentId) continue;
      attachToParent(disclosure, settlementRoot);
      for (const primitive of primitives) {
        if (primitive.entityId !== disclosure.id || primitive.parentId) continue;
        primitive.parentId = settlementRoot.id;
        primitive.localPosition = [...disclosure.localPosition];
      }
    }
    let plan;
    try {
      const planStatement = statement.code === 'city' ? planLegacyCityFromStatement : planCityFromStatement;
      plan = planStatement(statement, {
        ruleId: id,
        basePosition,
        seed: statement.seed ?? statement.args?.seed ?? ast.header.s,
        disclosures,
      });
    } catch (error) {
      fail(error.message, error.code ?? 'MCG310', 'R:' + (statement.line ?? id));
    }
    const generatedIds = [];
    const naturalSettlement = statement.code === 'stl';
    const rulePackVersion = naturalSettlement ? (plan.rulePackVersion ?? '2.0.0') : '1.0.0';
    // Auto-map the solved occupied core onto the settlement root so cameras
    // frame the built extent instead of the reserved mile context.
    const occupiedCore = naturalSettlement ? plan.context?.occupiedCore : null;
    const focusRoot = entities.get(id);
    if (occupiedCore && focusRoot) {
      const focusHeightM = Math.max(1, occupiedCore.maxHeightM);
      focusRoot.focusCenterM = [
        occupiedCore.centerX,
        occupiedCore.baseY + focusHeightM / 2,
        occupiedCore.centerZ,
      ];
      focusRoot.focusEnvelopeM = [occupiedCore.widthM, focusHeightM, occupiedCore.depthM];
    }
    for (const ent of plan.entities) {
      if (ent.disclosed || disclosedPlacementIds.has(ent.id)) continue;
      const entity = addGenerated(ent.code, ent.id, ent.position, ent.aliases ?? [], {
        size: ent.size,
        label: ent.label,
        rotation: ent.rotation ?? [0, 0, 0],
        material: ent.material ?? null,
        color: ent.color ?? null,
        opacity: ent.opacity,
        wireframe: ent.wireframe,
        ruleId: id,
        role: ent.role ?? null,
        lod: ent.lod ?? null,
      });
      generatedIds.push(entity.id);
      if (naturalSettlement && ent.connects) entity.connects = ent.connects;
      for (const field of ['roadClass', 'roadTier', 'zone', 'landCover', 'infrastructureType', 'frontageRoadId', 'locationId', 'propFamily']) {
        if (naturalSettlement && ent[field] != null) entity[field] = ent[field];
      }
      if (ent.pathPoints) {
        if (naturalSettlement) entity.pathPoints = ent.pathPoints;
        for (const primitive of primitives) {
          if (primitive.entityId !== entity.id) continue;
          primitive.pathPoints = ent.pathPoints;
          primitive.connects = ent.connects;
          primitive.roadClass = ent.roadClass ?? null;
          primitive.roadTier = ent.roadTier ?? null;
        }
      }
    }
    worldState.ruleActivations.push({
      ordinal: canonicalRuleOrdinal(statement),
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: 0,
      storiesBelow: 0,
      rulePackVersion,
    });
    ruleManifests.push({
      ordinal: ruleCounter,
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: 0,
      storiesBelow: 0,
      generatedIds,
      roads: plan.roads,
      modules: plan.modules,
      reachable: plan.reachable,
      population: plan.population,
      stock: plan.stock,
      roadTier: plan.roadTier,
      lotM: plan.lotM,
      density: plan.density,
      context: plan.context ?? null,
      occupancy: plan.occupancy ?? null,
      barrenZones: plan.barrenZones ?? [],
      infrastructure: plan.infrastructure ?? null,
      amenities: plan.amenities ?? null,
      roadPattern: plan.roadPattern ?? null,
      seedStreams: plan.seedStreams ?? null,
      disclosures: disclosures.map((item) => item.id),
      rulePackVersion,
    });
  }

  function expandPath(statement) {
    ruleCounter += 1;
    const id = explicitRuleId(statement) ?? 'path' + ruleCounter;
    const anchor = statement.anchor || 'rd';
    if (anchor !== 'rd' && anchor !== 'geo') {
      fail('path anchor must be rd or geo', 'MCG310', 'R:' + (statement.line ?? id));
    }
    const token = statement.positional?.[0] != null ? String(statement.positional[0]) : null;
    const width = typeof statement.args?.w === 'number' ? statement.args.w : 3;
    const basePosition =
      anchor === 'geo'
        ? [12 + ruleCounter * 2, 0, -8 - ruleCounter]
        : [0, 0, ruleCounter * 2];
    const controls = Array.isArray(statement.spline)
      ? statement.spline.map((p) => (Array.isArray(p) ? p : [p.x ?? 0, p.y ?? 0, p.z ?? 0]))
      : null;
    let plan;
    try {
      plan = planPath({
        ruleId: id,
        anchor,
        width,
        seed: statement.seed ?? ast.header.s,
        token,
        controls,
        basePosition,
      });
    } catch (error) {
      fail(error.message, error.code ?? 'MCG310', 'R:' + (statement.line ?? id));
    }
    const pathPoints = plan.pathPoints;
    const entity = addGenerated(
      'rd',
      id,
      plan.entity.position,
      [id],
      {
        size: plan.entity.size,
        label: plan.entity.label,
        ruleId: id,
      },
    );
    entity.pathPoints = pathPoints;
    entity.anchor = anchor;
    entity.spline = pathPoints;
    // Route metadata is semantic, so publish it once per entity even when the
    // representative road prototype contains multiple visual parts.
    const pathPrimitive = primitives.find((primitive) => primitive.entityId === id);
    if (pathPrimitive) {
      pathPrimitive.pathPoints = pathPoints;
      pathPrimitive.anchor = anchor;
      pathPrimitive.spline = pathPoints;
    }
    worldState.ruleActivations.push({
      ordinal: canonicalRuleOrdinal(statement),
      code: 'path',
      rootId: id,
      sourceLine: statement.line,
      args: { ...(statement.args || {}), anchor, token, controlCount: plan.controls.length },
      storiesAbove: 0,
      storiesBelow: 0,
      rulePackVersion: '1.0.0',
    });
    ruleManifests.push({
      ordinal: ruleCounter,
      code: 'path',
      rootId: id,
      sourceLine: statement.line,
      args: { ...(statement.args || {}), anchor },
      storiesAbove: 0,
      storiesBelow: 0,
      generatedIds: [id],
      rulePackVersion: '1.0.0',
    });
  }

  function expandVehicle(statement) {
    ruleCounter += 1;
    const id = explicitRuleId(statement) ?? statement.code + ruleCounter;
    const basePosition = defaultPosition();
    let plan;
    try {
      plan = planVehicleAssembly({
        code: statement.code,
        ruleId: id,
        args: statement.args,
        basePosition,
        seed: statement.seed ?? ast.header.s,
      });
    } catch (error) {
      fail(error.message, error.code ?? 'MCG310', 'R:' + (statement.line ?? id));
    }
    const generatedIds = [];
    for (const ent of plan.entities) {
      const entity = addGenerated(ent.code, ent.id, ent.position, ent.aliases ?? [], {
        size: ent.size,
        label: ent.label,
        rotation: ent.rotation ?? [0, 0, 0],
        ruleId: id,
        role: ent.role,
        parentId: ent.parentId ?? null,
        localPosition: ent.localPosition ?? null,
        lod: ent.lod ?? null,
      });
      entity.lod = ent.lod ?? null;
      entity.dualIdentity = Boolean(ent.dualIdentity);
      generatedIds.push(entity.id);
    }
    for (const anchor of plan.anchors) {
      addAddressableAnchor(anchor, id);
      generatedIds.push(anchor.id);
    }
    worldState.ruleActivations.push({
      ordinal: canonicalRuleOrdinal(statement),
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: 0,
      storiesBelow: 0,
      rulePackVersion: plan.rulePackVersion,
    });
    ruleManifests.push({
      ordinal: ruleCounter,
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      generatedIds,
      rows: plan.rows,
      seatsPerRow: plan.seatsPerRow,
      dualIdentity: true,
      rulePackVersion: plan.rulePackVersion,
    });
  }

  function expandArrangement(statement) {
    ruleCounter += 1;
    const id = explicitRuleId(statement) ?? statement.code + ruleCounter;
    const parentId = findDottedParent(id, entities);
    const parent = parentId ? entities.get(parentId) : null;
    const basePosition = parent ? [...parent.position] : defaultPosition();
    addEntity({
      id,
      entry: socketEntry,
      position: basePosition,
      label: id,
      kind: 'assembly',
      origin: 'generated',
      ruleId: id,
      role: 'arrangement-root',
      parentId: parent?.id ?? null,
      localPosition: parent ? [0, 0, 0] : null,
      renderable: false,
    });
    const plan = statement.code === 'din'
      ? planDiningSet({ arrangementId: id })
      : statement.code === 'bed'
        ? planBedSet({ arrangementId: id })
        : planSofaTv({ arrangementId: id });
    const generatedIds = [id];
    for (const item of plan.items) {
      const position = addVector(basePosition, item.position);
      const entity = addGenerated(item.code, item.id, position, [], {
        size: item.size,
        rotation: item.rotation,
        label: humanize(item.child),
        ruleId: id,
        role: 'arrangement-item',
        parentId: id,
        localPosition: item.position,
      });
      generatedIds.push(entity.id);
    }
    worldState.ruleActivations.push({
      ordinal: canonicalRuleOrdinal(statement),
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      rulePackVersion: '1.0.0',
    });
    ruleManifests.push({
      ordinal: ruleCounter,
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      generatedIds,
      arrangementType: plan.type,
      assertions: plan.assertions,
      compressed: true,
      rulePackVersion: '1.0.0',
    });
  }

  function expandRoom(statement) {
    ruleCounter += 1;
    const id = explicitRuleId(statement) ?? 'rom' + ruleCounter;
    const basePosition = defaultPosition();
    const size = [INTERIOR_ROOM_ENVELOPE_M, 0.12, INTERIOR_ROOM_ENVELOPE_M];
    addGenerated('rm', id, basePosition, [id], {
      size,
      label: humanize(statement.args?.type ?? 'room'),
      ruleId: id,
      role: 'room',
    });
    let plan;
    try {
      plan = planRoomInterior({
        roomId: id,
        roomType: String(statement.args?.type ?? 'rm'),
        center: basePosition,
        size,
        entry: { side: 'w' },
        seed: statement.seed ?? ast.header.s,
        halfBath: String(statement.args?.type ?? '') === 'bth',
      });
    } catch (error) {
      fail(error.message, error.code ?? 'MCG310', 'R:' + (statement.line ?? id));
    }
    const generatedIds = [id];
    for (const item of plan.items) {
      const entity = addGenerated(item.code, item.id, item.position, [], {
        size: item.size,
        rotation: item.rotation,
        label: humanize(item.child),
        ruleId: id,
        role: 'furnishing',
      });
      generatedIds.push(entity.id);
    }
    worldState.ruleActivations.push({
      ordinal: canonicalRuleOrdinal(statement),
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      rulePackVersion: '1.0.0',
    });
    ruleManifests.push({
      ordinal: ruleCounter,
      code: statement.code,
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      generatedIds,
      interior: plan,
      gateAssertions: { gate1: plan.assertions },
      hermetic: true,
      rulePackVersion: '1.0.0',
    });
  }

  function expandRule(statement) {
    const supportedV38 = statement.code === 'stl' || statement.code === 'rom' || statement.code === 'sty' || ARRANGEMENT_CODES.has(statement.code) || LARGE_VEHICLE_CODES.has(statement.code);
    if (!registry.rulesByCode.has(statement.code) && !supportedV38) fail('Unknown rule code ' + statement.code, 'MCG204', 'R:' + statement.code);
    try {
      validateRuleStatement(statement);
    } catch (error) {
      if (!supportedV38 || error.code !== 'MCG204') {
        fail(error.message, error.code ?? 'MCG310', error.site ?? 'R:' + statement.code);
      }
    }
    if (statement.code === 'hs' || statement.code === 'sty') expandBuilding(statement);
    else if (statement.code === 'city' || statement.code === 'stl') expandCity(statement);
    else if (statement.code === 'path') expandPath(statement);
    else if (statement.code === 'rom') expandRoom(statement);
    else if (ARRANGEMENT_CODES.has(statement.code)) expandArrangement(statement);
    else expandVehicle(statement);
  }

  for (const statement of ast.statements) {
    if (statement.type === 'world') continue;
    if (statement.type === 'error') {
      if (statement.severity === 'warning') {
        warnings.push({
          code: statement.errorCode,
          severity: 'warning',
          message: statement.fields.join(' '),
          repairLine: 'E? ' + statement.site + ' ' + statement.errorCode + (statement.fields.length ? ' ' + statement.fields.join(' ') : ''),
        });
        continue;
      }
      fail('E lines are engine output and cannot execute', 'MCG110', statement.site);
    }
    if (statement.type === 'place') {
      if (statement.atRef) deferredPlacements.push(statement);
      else placementBase(statement);
    } else if (statement.type === 'rule') expandRule(statement);
    else if (statement.type === 'cast') castStatements.push(statement);
    else if (statement.type === 'extras') extrasStatements.push(statement);
    else if (statement.type === 'relation' || statement.type === 'relationGroup') relationStatements.push(statement);
    else if (statement.type === 'material') materialStatements.push(statement);
    else if (statement.type === 'delta') deltaStatements.push(statement);
    else if (statement.type === 'act') actStatements.push(statement);
    else if (statement.type === 'camera') cameraStatements.push(statement);
    else if (statement.type === 'query') queryStatements.push(statement);
  }

  for (const statement of deferredPlacements) {
    const target = resolveReference(statement.atRef, [0, 0, 0], 'P:' + statement.id);
    statement._parentId = target.id;
    statement._localPosition = statement._referenceLocalPosition ?? [0, 0, 0];
    placementBase(statement, target.position);
  }

  const castTargetTotals = new Map();
  const castTargetSeen = new Map();
  const roomCastOccupancy = new Map();
  for (const statement of castStatements) {
    if (statement.atRef) castTargetTotals.set(statement.atRef, (castTargetTotals.get(statement.atRef) ?? 0) + 1);
  }

  for (const statement of castStatements) {
    if (entities.has(statement.name) || aliases.has(statement.name)) fail('Cast name collides with entity ID ' + statement.name, 'MCG305', 'C:' + statement.name);
    // Resolve in authored order so later cast may legally anchor to earlier cast.
    const castParent = statement.atRef
      ? resolveReference(statement.atRef, [0, 0, 0], 'C:' + statement.name)
      : null;
    let position = statement.position ?? (castParent ? castParent.position : defaultPosition());
    let castLocalPosition = castParent ? [0, 0, 0] : null;
    if (statement.atRef && castParent?.role === 'room') {
      const seen = roomCastOccupancy.get(castParent.id) ?? 0;
      castLocalPosition = roomCastLocalPosition(castParent, seen);
      position = composeTransform(castParent, castLocalPosition).position;
      roomCastOccupancy.set(castParent.id, seen + 1);
    } else if (statement.atRef && castTargetTotals.get(statement.atRef) > 1) {
      const seen = castTargetSeen.get(statement.atRef) ?? 0;
      const total = castTargetTotals.get(statement.atRef);
      const angle = (Math.PI * 2 * seen) / total;
      const radius = 1.25 + Math.min(1, total * 0.08);
      castLocalPosition = [Math.cos(angle) * radius, 0, Math.sin(angle) * radius];
      position = composeTransform(castParent, castLocalPosition).position;
      castTargetSeen.set(statement.atRef, seen + 1);
    }
    if (statement.pose && !registry.posesByCode.has(statement.pose.code)) {
      fail('Unknown pose ' + statement.pose.code, 'MCG205', 'C:' + statement.name);
    }
    const person = addEntity({
      id: statement.name,
      entry: actorEntry,
      position,
      label: statement.label,
      kind: 'person',
      parentId: castParent?.id ?? null,
      localPosition: castLocalPosition,
    });
    if (statement.pose) {
      person.pose = { code: statement.pose.code, index: statement.pose.index ?? null };
      if (person.labelRecord) person.labelRecord.pose = person.pose.code;
    }
  }

  for (const statement of extrasStatements) {
    const extrasParent = statement.atRef ? resolveReference(statement.atRef, [0, 0, 0], 'X') : null;
    const base = statement.position ?? (extrasParent ? extrasParent.position : defaultPosition());
    for (let index = 0; index < statement.count; index += 1) {
      extraCounter += 1;
      const id = 'Xt' + extraCounter;
      const localPosition = extraLocalPosition(extrasParent, index, statement.count);
      const extra = addEntity({
        id,
        entry: extraEntry,
        position: extrasParent ? composeTransform(extrasParent, localPosition).position : addVector(base, localPosition),
        kind: 'person',
        parentId: extrasParent?.id ?? null,
        localPosition: extrasParent ? localPosition : null,
      });
      if (statement.pose) {
        if (!registry.posesByCode.has(statement.pose.code)) fail('Unknown pose ' + statement.pose.code, 'MCG205', 'X');
        extra.pose = { code: statement.pose.code, index: statement.pose.index ?? null };
        if (extra.labelRecord) extra.labelRecord.pose = extra.pose.code;
      }
    }
  }

  /**
   * Actor-local +Z is forward. Rotate the live multipart assembly around its
   * base anchor so a face= relation is visible in both geometry and Scene IR.
   */
  function faceEntityToward(subject, target) {
    if (subject.kind !== 'person') return;
    const dx = target.position[0] - subject.position[0];
    const dz = target.position[2] - subject.position[2];
    if (Math.hypot(dx, dz) <= 1e-9) return;
    const rawYaw = Math.atan2(dx, dz) * 180 / Math.PI;
    const yaw = Math.abs(rawYaw) <= 1e-12 ? 0 : rawYaw;
    const previousYaw = subject.rotation?.[0] ?? 0;
    const deltaYaw = yaw - previousYaw;
    for (const primitive of primitives) {
      if (primitive.entityId !== subject.id) continue;
      const localOffset = [
        primitive.position[0] - subject.position[0],
        primitive.position[1] - subject.position[1],
        primitive.position[2] - subject.position[2],
      ];
      const rotatedOffset = rotateYaw(localOffset, deltaYaw);
      primitive.position = [
        subject.position[0] + rotatedOffset[0],
        subject.position[1] + rotatedOffset[1],
        subject.position[2] + rotatedOffset[2],
      ];
      primitive.rotation[0] = (primitive.rotation?.[0] ?? 0) + deltaYaw;
      primitive.entityRotation = [yaw, subject.rotation?.[1] ?? 0, subject.rotation?.[2] ?? 0];
    }
    subject.rotation = [yaw, subject.rotation?.[1] ?? 0, subject.rotation?.[2] ?? 0];
  }

  // Static C/L face pairs re-applied after structural placement (adjoin/sep).
  const staticFacePairs = [];

  function addRelation(subjectRef, relationCode, targetRef, site, time = 0, { applyFacing = true } = {}) {
    const relation = registry.relationsByCode.get(relationCode);
    if (!relation) fail('Unknown relation ' + relationCode, 'MCG203', site);
    const subject = resolveReference(subjectRef, [0, 0, 0], site);
    const target = resolveReference(targetRef, subject.position, site);
    if (relation.targetAffordance && !target.affordances.has(relation.targetAffordance)) {
      fail(target.id + ' does not provide ' + relation.targetAffordance + ' for ' + relationCode, 'MCG307', site);
    }
    relations.push({
      semanticId: relation.id,
      code: relationCode,
      source: subject.id,
      target: target.id,
      start: time,
      end: time,
      ...(relationCode === 'face' ? { facingApplied: applyFacing } : {}),
    });
    if (relationCode === 'face' && applyFacing) {
      faceEntityToward(subject, target);
      staticFacePairs.push({ source: subject.id, target: target.id });
    }
    if (subject.kind === 'person' && DERIVED_POSE_RELATIONS.has(relationCode)) {
      assignEntityPose(subject, { code: relationCode, index: null });
    }
    if (['on', 'sit', 'lay', 'kne'].includes(relationCode)) {
      moveEntity(subject, target.position);
      attachToParent(subject, target);
    }
    return { relation: relationCode, target: target.id };
  }

  for (const statement of castStatements) {
    for (const relation of statement.relations) addRelation(statement.name, relation.relation, relation.target, 'C:' + statement.name);
  }

  for (const statement of relationStatements) {
    if (statement.type === 'relation') addRelation(statement.subject, statement.relation, statement.target, 'L:' + statement.line);
    else {
      for (const relation of statement.relations) {
        if (relation.relation === 'dep') {
          const subject = resolveReference(statement.subject, [0, 0, 0], 'L:' + statement.line);
          const target = resolveReference(relation.target, subject.position, 'L:' + statement.line);
          dependencies.push({ source: subject.id, target: target.id, mode: 'atomic-hermetic-cluster' });
        } else addRelation(statement.subject, relation.relation, relation.target, 'L:' + statement.line);
      }
    }
  }

  function materialize(targetRef, materialCode, site) {
    const material = registry.materialsByCode.get(materialCode);
    if (!material) fail('Unknown material ' + materialCode, 'MCG202', site);
    const target = resolveReference(targetRef, [0, 0, 0], site);
    target.material = materialCode;
    for (const primitive of primitives) {
      if (primitive.entityId === target.id) primitive.color = tintPrototypeColor(material.color, primitive.colorFactor);
    }
  }
  for (const statement of materialStatements) materialize(statement.target, statement.material, 'M:' + statement.line);

  function moveEntity(entity, position) {
    const delta = [position[0] - entity.position[0], position[1] - entity.position[1], position[2] - entity.position[2]];
    entity.position = [...position];
    for (const primitive of primitives) if (primitive.entityId === entity.id) primitive.position = addVector(primitive.position, delta);
    if (entity.labelRecord) entity.labelRecord.position = addVector(entity.labelRecord.position, delta);
  }

  for (const statement of deltaStatements) {
    if (statement.operation === 'add') {
      const payload = statement.payload ?? statement.placement;
      if (payload.type === 'place') {
        if (payload.atRef) {
          const target = resolveReference(payload.atRef, [0, 0, 0], 'D:' + statement.line);
          payload._parentId = target.id;
          payload._localPosition = [0, 0, 0];
          placementBase(payload, target.position);
        } else placementBase(payload);
      } else if (payload.type === 'cast') {
        if (entities.has(payload.name) || aliases.has(payload.name)) fail('Cast name collides with entity ID ' + payload.name, 'MCG305', 'D:' + statement.line);
        const parent = payload.atRef ? resolveReference(payload.atRef, [0, 0, 0], 'D:' + statement.line) : null;
        let localPosition = parent ? [0, 0, 0] : null;
        // Room occupancy staging only applies when no explicit world position was
        // authored. An explicit position must not leave a mismatched localPosition.
        if (payload.position) {
          localPosition = null;
        } else if (parent?.role === 'room') {
          const index = roomCastOccupancy.get(parent.id) ?? 0;
          localPosition = roomCastLocalPosition(parent, index);
          roomCastOccupancy.set(parent.id, index + 1);
        }
        const person = addEntity({
          id: payload.name,
          entry: actorEntry,
          position: payload.position ?? (parent ? composeTransform(parent, localPosition).position : defaultPosition()),
          label: payload.label,
          kind: 'person',
          origin: 'cast',
          parentId: parent?.id ?? null,
          localPosition,
        });
        if (payload.pose) person.pose = { ...payload.pose };
        for (const relation of payload.relations ?? []) {
          addRelation(person.id, relation.relation, relation.target, 'D:' + statement.line);
        }
      } else if (payload.type === 'extras') {
        const parent = payload.atRef ? resolveReference(payload.atRef, [0, 0, 0], 'D:' + statement.line) : null;
        const base = payload.position ?? parent?.position ?? defaultPosition();
        for (let index = 0; index < payload.count; index += 1) {
          extraCounter += 1;
          const localPosition = extraLocalPosition(parent, index, payload.count);
          const extra = addEntity({
            id: 'Xt' + extraCounter,
            entry: extraEntry,
            position: parent ? composeTransform(parent, localPosition).position : addVector(base, localPosition),
            kind: 'person',
            origin: 'extra',
            parentId: parent?.id ?? null,
            localPosition: parent ? localPosition : null,
          });
          if (payload.pose) extra.pose = { ...payload.pose };
        }
      } else fail('D add payload must be P, C, or X', 'MCG310', 'D:' + statement.line);
      continue;
    }
    if (statement.operation === 'mov') {
      const entity = resolveReference(statement.target, [0, 0, 0], 'D:' + statement.line);
      if (entity.immutable) fail('Anchor sockets are immutable', 'MCG311', 'D:' + statement.line);
      const delta = [
        statement.position[0] - entity.position[0],
        statement.position[1] - entity.position[1],
        statement.position[2] - entity.position[2],
      ];
      translateHierarchy(entity.id, delta, entities, moveEntity);
      continue;
    }
    if (statement.operation === 'del') {
      const entity = resolveReference(statement.target, [0, 0, 0], 'D:' + statement.line);
      if (entity.immutable) fail('Anchor sockets are immutable', 'MCG311', 'D:' + statement.line);
      entity.deleted = true;
      tombstones.add(entity.id);
      continue;
    }
    const entity = resolveReference(statement.target, [0, 0, 0], 'D:' + statement.line);
    if (!EXTRA_ID.test(entity.id)) fail('D pro target must be an extra', 'MCG308', 'D:' + statement.line);
    if (entities.has(statement.name) || aliases.has(statement.name)) fail('Promoted name collides with an existing ID', 'MCG305', 'D:' + statement.line);
    entities.delete(entity.id);
    const formerId = entity.id;
    entity.id = statement.name;
    entity.semanticId = actorEntry.id;
    entity.entry = actorEntry;
    entity.origin = 'promoted';
    entity.actorFidelity = 'key-cast';
    entity.actorForwardAxis = [...ACTOR_LOCAL_FORWARD_AXIS];
    entity.label = humanize(statement.name);
    entity.labelRecord.id = statement.name;
    entity.labelRecord.text = entity.label;
    entity.labelRecord.description = resolvedDescription(entity, actorEntry);
    entity.labelRecord.semanticId = actorEntry.id;
    entities.set(statement.name, entity);
    for (const relation of relations) {
      if (relation.source === formerId) relation.source = statement.name;
      if (relation.target === formerId) relation.target = statement.name;
    }
    for (const pair of staticFacePairs) {
      if (pair.source === formerId) pair.source = statement.name;
      if (pair.target === formerId) pair.target = statement.name;
    }
    for (const dependency of dependencies) {
      if (dependency.source === formerId) dependency.source = statement.name;
      if (dependency.target === formerId) dependency.target = statement.name;
    }
    for (const candidate of entities.values()) {
      if (candidate.parentId === formerId) candidate.parentId = statement.name;
    }
    for (const primitive of primitives) {
      if (primitive.parentId === formerId) primitive.parentId = statement.name;
    }
    for (const [alias, target] of aliases) {
      if (target === formerId) aliases.set(alias, statement.name);
    }
    aliases.set(formerId, statement.name);
    rebuildPersonPrototype(entity);
  }

  // Structural + / | adjust geometry after placements and deltas (ND-005).
  const structuralApplied = applyStructuralRelations(relations, entities, primitives);

  // Recompute static face after structural placement may have moved subjects or targets.
  for (const pair of staticFacePairs) {
    const subject = entities.get(pair.source);
    const target = entities.get(pair.target);
    if (subject && target && !subject.deleted && !target.deleted) faceEntityToward(subject, target);
  }

  for (const statement of actStatements) {
    const frame = { time: statement.time, actors: [] };
    for (const clause of statement.clauses) {
      const actor = resolveReference(clause.actor, [0, 0, 0], 'A:' + statement.line);
      if (actor.kind !== 'person') fail('Act subject must be a person', 'MCG309', 'A:' + statement.line);
      const compiled = { id: actor.id, pose: null, relations: [], waypoints: [] };
      let derivedPose = null;
      for (const assignment of clause.assignments) {
        if (assignment.type === 'pose') {
          if (!registry.posesByCode.has(assignment.value.code)) fail('Unknown pose ' + assignment.value.code, 'MCG205', 'A:' + statement.line);
          compiled.pose = assignment.value;
          // Apply pose onto the live actor so Scene IR / labels reflect the latest frame pose.
          assignEntityPose(actor, assignment.value);
        } else if (assignment.type === 'relation') {
          compiled.relations.push(addRelation(
            actor.id,
            assignment.relation,
            assignment.target,
            'A:' + statement.line,
            statement.time,
            { applyFacing: false },
          ));
          if (DERIVED_POSE_RELATIONS.has(assignment.relation)) derivedPose = { code: assignment.relation, index: null };
        } else compiled.waypoints.push(assignment.value);
      }
      if (derivedPose) {
        compiled.pose = derivedPose;
        assignEntityPose(actor, derivedPose);
      }
      frame.actors.push(compiled);
    }
    frames.push(frame);
  }

  for (const statement of cameraStatements) {
    const camera = registry.camerasByCode.get(statement.camera);
    if (!camera) fail('Unknown camera ' + statement.camera, 'MCG206', 'K:' + statement.line);
    if (statement.camera !== 'auto') {
      statement._resolvedTarget = resolveReference(statement.target, [0, 0, 0], 'K:' + statement.line).id;
    }
  }
  // --- timeline (frames already filled above) ---
  pipelineCtx.stageLog.push('expand');
  pipelineCtx.stageLog.push('timeline');

  // --- cameras ---
  const compiledShots = compileCameras(cameraStatements, entities, fail);
  for (const shot of compiledShots) cameras.push(shot);
  pipelineCtx.stageLog.push('cameras');

  // --- queries ---
  // Spatial queries run after all geometry is finalized (ND-009).
  const livePrimitivesForQuery = primitives.filter((primitive) => !entities.get(primitive.entityId)?.deleted);
  const spatialIndex = buildSpatialIndex(livePrimitivesForQuery);
  for (const statement of queryStatements) {
    const left = resolveReference(statement.left, [0, 0, 0], 'Q:' + statement.line);
    const right = resolveReference(statement.right, left.position, 'Q:' + statement.line);
    let result;
    try {
      result = runSpatialQuery(statement.query, left, right, livePrimitivesForQuery, { spatialIndex });
    } catch {
      fail('Unknown query ' + statement.query, 'MCG200', 'Q:' + statement.line);
    }
    queryResults.push({
      query: statement.query,
      left: left.id,
      right: right.id,
      result,
    });
  }
  worldState.queryResults = queryResults;
  pipelineCtx.stageLog.push('queries');

  const livePrimitives = livePrimitivesForQuery;
  const liveLabels = labels.filter((label) => !entities.get(label.id)?.deleted);
  // Stamp pose onto person labels for renderer / IR consumers
  for (const label of liveLabels) {
    const entity = entities.get(label.id);
    if (entity?.pose?.code) label.pose = entity.pose.code;
  }
  const liveRenderableEntities = [...entities.values()].filter((entity) => !entity.deleted && !entity.addressableOnly);
  if (liveLabels.length !== liveRenderableEntities.length) {
    fail('Every live entity must have exactly one label', 'MCG403');
  }
  const personCount = [...entities.values()].filter((entity) => !entity.deleted && entity.kind === 'person').length;
  const personLabelCount = liveLabels.filter((label) => label.kind === 'person').length;
  if (personCount !== personLabelCount) fail('Every person must have an over-person name label', 'MCG403');

  const focusReferences = collectFocusReferences(ast);
  const focusRoots = resolvedFocusRoots(
    focusReferences,
    entities,
    aliases,
    ruleManifests.map((rule) => rule.rootId),
  );
  for (const root of options.focusRoots ?? []) focusRoots.add(root);
  const lodPlan = applyLazyShellLod({
    entities,
    primitives: livePrimitives,
    labels: liveLabels,
    rules: ruleManifests,
    focusRoots,
    solveMode: options.solveMode === 'lazy' ? 'lazy' : 'eager',
  });

  const uniqueGeometryKeys = new Set(livePrimitives.map(geometryKey));
  const duration = Math.max(0, ...frames.map((frame) => frame.time), ...cameras.map((camera) => camera.time));
  const canonicalSource = serializeSpatialLang(ast);

  // Gate G: plan resources and fail before returning Scene IR for browser use.
  const resourcePlan = planResources({
    sourceBytes,
    astNodes: ast.statements.length,
    entities: liveLabels.length,
    labels: liveLabels.length,
    people: personCount,
    primitives: livePrimitives,
    frames,
    cameras,
    relations,
    profile: activeProfile,
  });
  assertResourcePlan(resourcePlan, fail);
  worldState.resourceManifest = resourcePlan;
  pipelineCtx.stageLog.push('resources');

  const estimatedGpuBytes = resourcePlan.estimates.managedGpuBytes;
  const estimatedCpuBytes = resourcePlan.estimates.managedCpuBytes;
  worldState.relations = relations;
  worldState.materials = materialStatements.map((statement) => ({ target: statement.target, material: statement.material }));
  worldState.cameras = cameras;
  worldState.timeline = { mode: 'frozen-frames', frames, duration };
  worldState.tombstones = tombstones;
  syncWorldEntities(worldState, entities.values());
  const worldHash = hashWorldState(worldState);
  const resolutionManifest = buildResolutionManifest({
    seed: ast.header.s,
    registry,
    profile: { id: activeProfile.id, version: activeProfile.version },
    worldHash,
    canonicalSource,
    rules: ruleManifests,
    entities: [...entities.values()]
      .filter((entity) => !entity.deleted)
      .map((entity) => ({
        id: entity.id,
        origin: entity.origin ?? 'explicit',
        ruleId: entity.ruleId ?? null,
        semanticId: entity.semanticId,
        stableOrdinal: entity.stableOrdinal ?? 0,
        label: entity.label,
        kind: entity.kind,
        position: entity.position,
        variant: entity.variant ?? null,
        aliases: [...aliases.entries()].filter(([, target]) => target === entity.id).map(([alias]) => alias),
        tombstoned: false,
      })),
    aliases: Object.fromEntries(aliases),
    tombstones,
  });

  const scene = buildSceneIr({
    seed: ast.header.s,
    timeOfDay: ast.header.tod,
    primitives: livePrimitives,
    labels: liveLabels,
    relations,
    structuralApplied,
    cameras,
    frames,
    duration,
    queries: queryResults,
    poses: Object.fromEntries(
      [...entities.values()]
        .filter((entity) => !entity.deleted && entity.pose?.code)
        .map((entity) => [entity.id, entity.pose]),
    ),
    anchorPositions: Object.fromEntries(
      [...entities.values()].filter((entity) => !entity.deleted).map((entity) => [entity.id, entity.position]),
    ),
    worldHash,
    stats: {
      sourceBytes,
      canonicalBytes: Buffer.byteLength(canonicalSource, 'utf8'),
      astNodes: ast.statements.length,
      entities: liveLabels.length,
      labels: liveLabels.length,
      people: personCount,
      primitives: livePrimitives.length,
      uniqueGeometryKeys: uniqueGeometryKeys.size,
      estimatedGpuBytes,
      estimatedCpuBytes,
      drawCalls: resourcePlan.estimates.drawCallsPerFrame,
      residentTriangles: resourcePlan.estimates.residentTriangles,
      prng: PRNG_ID,
      worldHash,
      spatialCells: spatialIndex.cellCount,
      spatialIndexed: spatialIndex.indexedCount,
    },
    resourcePlan: {
      profileId: resourcePlan.profileId,
      ok: resourcePlan.ok,
      estimates: resourcePlan.estimates,
      violations: resourcePlan.violations,
    },
  });
  scene.spatialIndex = {
    format: spatialIndex.format,
    formatVersion: spatialIndex.formatVersion,
    cellSizeM: spatialIndex.cellSizeM,
    cellCount: spatialIndex.cellCount,
    indexedCount: spatialIndex.indexedCount,
    primitiveCount: spatialIndex.primitiveCount,
  };
  scene.scope = effectiveScope;
  scene.lod = lodPlan;
  scene.hermetic = {
    default: true,
    dependencies: dependencies
      .map((dependency) => ({ ...dependency }))
      .sort((left, right) => left.source.localeCompare(right.source) || left.target.localeCompare(right.target)),
  };
  scene.sky = {
    moonPhase: ast.header.mn ?? null,
    cloudCover: ast.header.cld ?? null,
    weather: 'unsupported-static-sky',
  };
  scene.parenting = {
    rule: '@parent.path and on=/sit=/lay=/kne= inherit parent transforms',
    parents: Object.fromEntries(
      [...entities.values()]
        .filter((entity) => !entity.deleted && entity.parentId)
        .map((entity) => [entity.id, entity.parentId]),
    ),
    immutableAnchors: [...entities.values()]
      .filter((entity) => !entity.deleted && entity.immutable)
      .map((entity) => entity.id)
      .sort(),
  };
  if (options.presentationTour === true) {
    scene.cameras = buildPresentationTour(cameras, entities, {
      maxShots: Math.max(1, Math.min(24, Number(options.presentationMaxShots) || 20)),
    });
    scene.presentation = {
      mode: 'automatic-camera-tour',
      authoredCameraCount: cameras.length,
      cameraCount: scene.cameras.length,
    };
  }

  pipelineCtx.stageLog.push('emit');
  const stages = pipelineCtx.stageLog.slice();
  const worldStateSnapshot = serializeWorldState(worldState);
  return {
    ast,
    canonicalSource,
    scene,
    resolutionManifest,
    resourcePlan,
    worldState: worldStateSnapshot,
    worldHash,
    pipelineStages: stages,
    diagnostics: [
      {
        code: 'MCG-PREVIEW',
        severity: 'info',
        message: 'Compiled with deterministic representative geometry and one visible label per entity.',
      },
      {
        code: 'MCG-PROFILE',
        severity: 'info',
        message:
          'Resource plan ok under ' +
          resourcePlan.profileId +
          ' (entities=' +
          resourcePlan.estimates.entities +
          ', tris=' +
          resourcePlan.estimates.residentTriangles +
          ', draws=' +
          resourcePlan.estimates.drawCallsPerFrame +
          ').',
      },
      {
        code: 'MCG-PIPELINE',
        severity: 'info',
        message: 'Pipeline stages: ' + stages.join(' → '),
      },
      ...warnings,
    ],
    validation: {
      registry: registry.id + '@' + registry.version,
      profile: resourcePlan.profileId,
      statements: ast.statements.length,
      entities: liveLabels.length,
      labels: liveLabels.length,
      personLabels: personLabelCount,
      queries: queryResults.length,
      canonical: true,
      prng: PRNG_ID,
      worldHash,
      resourceOk: resourcePlan.ok,
      pipelineStages: stages,
    },
  };
}

export const compileMtl = compileSpatialLang;
