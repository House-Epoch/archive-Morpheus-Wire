import { parseMapcog, serializeMapcog } from './parser.mjs';
import { MapcogSemanticError, MtlSemanticError, fail } from './errors.mjs';
import { PIPELINE_STAGES, stageIds } from './pipeline.mjs';
import { seeded, hash32, PRNG_ID } from '../pcg/prng.mjs';
import { planBuildingFromStatement } from '../pcg/building.mjs';
import { planCityFromStatement } from '../pcg/city.mjs';
import { compileCameras } from '../camera/compiler.mjs';
import { validateRuleStatement, resolveStoryCounts } from './rule-contract.mjs';
import { buildResolutionManifest } from '../world/resolution-manifest.mjs';
import {
  createEmptyWorldState,
  hashWorldState,
  recordEntity,
  serializeWorldState,
  syncWorldEntities,
} from '../world/world-state.mjs';
import { runSpatialQuery } from '../spatial/queries.mjs';
import { assertResourcePlan, loadExecutionProfile, planResources } from '../profile/resource-planner.mjs';
import { applyStructuralRelations } from '../world/structural.mjs';

export { MapcogSemanticError, MtlSemanticError, PIPELINE_STAGES, stageIds };

const PROFILE = loadExecutionProfile();
const MAX_SOURCE_BYTES = PROFILE.budgets?.sourceBytes ?? 65536;
const MAX_EXPANDED_ENTITIES = PROFILE.budgets?.expandedNodes ?? 12000;
const MAX_PRIMITIVES = PROFILE.budgets?.expandedNodes ?? 12000;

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
export function compileMapcog(source, registry, options = {}) {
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
  const maxPrimitives = activeProfile.budgets?.expandedNodes ?? MAX_PRIMITIVES;
  const sourceBytes = Buffer.byteLength(source, 'utf8');
  if (sourceBytes > maxSourceBytes) {
    fail('Source exceeds the ' + maxSourceBytes + '-byte low-RAM limit', 'MCG401');
  }
  pipelineCtx.stageLog.push('decode');

  // --- parse ---
  const ast = parseMapcog(source);
  pipelineCtx.stageLog.push('parse');
  const entities = new Map();
  const aliases = new Map();
  const primitives = [];
  const labels = [];
  const relations = [];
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
  const worldState = createEmptyWorldState({
    seed: ast.header.s,
    unit: ast.header.u ?? 'm',
    tod: ast.header.tod,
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
    const primitive = {
      id: entity.id + suffix,
      entityId: entity.id,
      semanticId: entity.semanticId,
      label: entity.label,
      kind: entity.kind,
      role: entity.role ?? null,
      shape,
      size: shape === 'box' ? size : undefined,
      radius: shape === 'sphere' || shape === 'cylinder' || shape === 'cone' ? Math.max(size[0], size[2]) / 2 : undefined,
      height: shape === 'cylinder' || shape === 'cone' ? height : undefined,
      segments: shape === 'cone' ? 4 : undefined,
      position: options.position ?? [entity.position[0], baseY + height / 2, entity.position[2]],
      rotation: [...entity.rotation],
      scale: [1, 1, 1],
      color,
      opacity: options.opacity ?? 1,
      wireframe: options.wireframe ?? false,
      visible: true,
    };
    primitives.push(primitive);
    entity.primitiveIds.push(primitive.id);
    return primitive;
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
    opacity,
    wireframe,
    origin = null,
    ruleId = null,
    role = null,
  }) {
    if (entities.has(id) || tombstones.has(id)) fail('Duplicate or tombstoned entity ID ' + id, 'MCG305', 'P:' + id);
    ensureCapacity('P:' + id);
    const resolvedSize = size ?? [...entry.preview.size];
    const resolvedKind = kind === 'person' ? 'person' : entry.category === 'actor' ? 'actor-prop' : kind;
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
      affordances: new Set(entry.affordances ?? []),
      primitiveIds: [],
      deleted: false,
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
      });
    } catch {
      /* world-state scaffold must not block compile; errors re-thrown when fully enforced */
    }
    const materialRecord = material ? registry.materialsByCode.get(material) : null;
    const color = materialRecord?.color ?? entry.preview.color;
    if (resolvedKind === 'person') {
      addPrimitive(entity, ':body', 'box', [0.55, 1.35, 0.36], color, { position: [position[0], position[1] + 0.82, position[2]] });
      addPrimitive(entity, ':head', 'sphere', [0.56, 0.56, 0.56], '#e6aa86', { position: [position[0], position[1] + 1.72, position[2]] });
    } else if (entry.preview.shape === 'tree') {
      addPrimitive(entity, ':trunk', 'cylinder', [0.3, Math.max(1.8, resolvedSize[1] * 0.45), 0.3], '#79553d');
      const crownRadius = Math.max(resolvedSize[0], resolvedSize[2]) / 2;
      addPrimitive(entity, ':crown', 'sphere', [crownRadius * 2, crownRadius * 2, crownRadius * 2], color, {
        position: [position[0], position[1] + resolvedSize[1] * 0.72, position[2]],
      });
    } else {
      addPrimitive(entity, '', entry.preview.shape, resolvedSize, color, { opacity, wireframe });
    }
    const labelHeight = resolvedKind === 'person' ? 2.12 : Math.max(0.25, resolvedSize[1] + 0.22);
    const labelRecord = {
      id,
      text: entity.label,
      description: resolvedDescription(entity, entry),
      kind: resolvedKind,
      semanticId: entry.id,
      position: [position[0], position[1] + labelHeight, position[2]],
      priority: resolvedKind === 'person' ? 0 : 2,
    };
    labels.push(labelRecord);
    entity.labelRecord = labelRecord;
    return entity;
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

  function placementBase(statement, position) {
    const entry = registry.byCode.get(statement.code);
    if (!entry) fail('Unknown object code ' + statement.code, 'MCG201', 'P:' + statement.id);
    if (statement.material && !registry.materialsByCode.has(statement.material)) fail('Unknown material ' + statement.material, 'MCG202', 'P:' + statement.id);
    const base = position ?? statement.position ?? defaultPosition();
    const expanded = [];
    for (let index = 0; index < statement.count; index += 1) {
      const id = statement.count === 1 ? statement.id : statement.id + '.' + (index + 1);
      const offset = rotateOffset(index, statement.count, Math.max(1.4, entry.preview.size[0]));
      const entity = addEntity({
        id,
        entry,
        position: addVector(base, offset),
        rotation: statement.rotation,
        size: previewSize(entry, statement.size),
        label: statement.count === 1 ? statement.label : statement.label ? statement.label + ' ' + (index + 1) : null,
        material: statement.material,
      });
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
    for (const alias of aliasesToAdd) registerAlias(alias, id);
    return entity;
  }

  function integerArg(statement, key, fallback, maximum = 100) {
    const value = statement.args[key];
    if (value === undefined || value === null || value === 'auto') return fallback;
    if (!Number.isSafeInteger(value) || value < 0 || value > maximum) fail('R ' + statement.code + ' argument ' + key + ' is out of range', 'MCG310', 'R:' + statement.code);
    return value;
  }

  function expandBuilding(statement) {
    ruleCounter += 1;
    const id = 'bld' + ruleCounter;
    const story = resolveStoryCounts(statement);
    let plan;
    try {
      plan = planBuildingFromStatement(statement, {
        ruleId: id,
        basePosition: defaultPosition(),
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
        opacity: ent.opacity,
        wireframe: ent.wireframe,
        ruleId: id,
        role: ent.role ?? null,
      });
      generatedIds.push(entity.id);
      if (ent.floor != null) entity.floor = ent.floor;
      if (ent.kind) entity.roomKind = ent.kind;
    }

    registerAlias('building', id);
    worldState.ruleActivations.push({
      ordinal: ruleCounter,
      code: 'bld',
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: plan.storiesAbove ?? story.aboveGround,
      storiesBelow: plan.storiesBelow ?? story.basement,
    });
    ruleManifests.push({
      ordinal: ruleCounter,
      code: 'bld',
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: plan.storiesAbove ?? story.aboveGround,
      storiesBelow: plan.storiesBelow ?? story.basement,
      generatedIds: [...new Set(generatedIds)],
      rooms: (plan.rooms || []).map((r) => r.id),
      shellSize: plan.shellSize,
    });
  }

  function expandCity(statement) {
    ruleCounter += 1;
    const id = 'city' + ruleCounter;
    let plan;
    try {
      plan = planCityFromStatement(statement, {
        ruleId: id,
        basePosition: defaultPosition(),
        seed: statement.seed ?? statement.args?.seed ?? ast.header.s,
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
        role: ent.role ?? null,
      });
      generatedIds.push(entity.id);
      if (ent.connects) entity.connects = ent.connects;
      if (ent.pathPoints) {
        entity.pathPoints = ent.pathPoints;
        for (const primitive of primitives) {
          if (primitive.entityId !== entity.id) continue;
          primitive.pathPoints = ent.pathPoints;
          primitive.connects = ent.connects;
        }
      }
    }
    worldState.ruleActivations.push({
      ordinal: ruleCounter,
      code: 'city',
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: 0,
      storiesBelow: 0,
    });
    ruleManifests.push({
      ordinal: ruleCounter,
      code: 'city',
      rootId: id,
      sourceLine: statement.line,
      args: statement.args,
      storiesAbove: 0,
      storiesBelow: 0,
      generatedIds,
      roads: plan.roads,
      modules: plan.modules,
      reachable: plan.reachable,
    });
  }

  function expandPath(statement) {
    ruleCounter += 1;
    const id = 'path' + ruleCounter;
    const anchor = statement.anchor || 'rd';
    if (anchor !== 'rd' && anchor !== 'geo') {
      fail('path anchor must be rd or geo', 'MCG310', 'R:' + (statement.line ?? id));
    }
    // ND-006: anchor=rd sits on the road lattice; anchor=geo offsets for terrain/geo alignment.
    const position =
      anchor === 'geo'
        ? [12 + ruleCounter * 2, 0, -8 - ruleCounter]
        : [0, 0, ruleCounter * 2];

    // Deterministic polyline: optional token rd~name or default corridor along +Z.
    const token = statement.positional?.[0] != null ? String(statement.positional[0]) : null;
    const random = seeded(statement.seed ?? hash32(String(ast.header.s) + '|path|' + id + '|' + (token || '')));
    const pathPoints = [];
    if (token && token.includes('~')) {
      const steps = 6;
      for (let i = 0; i <= steps; i += 1) {
        const t = i / steps;
        pathPoints.push([
          position[0] + t * 24 + (random() - 0.5) * 0.4,
          0,
          position[2] + Math.sin(t * Math.PI) * 6,
        ]);
      }
    } else {
      pathPoints.push([position[0], 0, position[2] - 12], [position[0], 0, position[2] + 12]);
    }
    const length = Math.max(
      24,
      Math.hypot(
        pathPoints[pathPoints.length - 1][0] - pathPoints[0][0],
        pathPoints[pathPoints.length - 1][2] - pathPoints[0][2],
      ),
    );
    const width = typeof statement.args?.w === 'number' ? statement.args.w : 3;
    const entity = addGenerated(
      'rd',
      id,
      position,
      [id],
      {
        size: [width, 0.08, length],
        label: 'Path ' + ruleCounter + ' (' + anchor + ')',
        ruleId: id,
      },
    );
    entity.pathPoints = pathPoints;
    entity.anchor = anchor;
    // Stamp path metadata onto the primitive for Scene IR consumers / tests
    for (const primitive of primitives) {
      if (primitive.entityId !== id) continue;
      primitive.pathPoints = pathPoints;
      primitive.anchor = anchor;
      primitive.spline = pathPoints;
    }
    worldState.ruleActivations.push({
      ordinal: ruleCounter,
      code: 'path',
      rootId: id,
      sourceLine: statement.line,
      args: { ...(statement.args || {}), anchor, token },
      storiesAbove: 0,
      storiesBelow: 0,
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
    });
  }

  function expandRule(statement) {
    if (!registry.rulesByCode.has(statement.code)) fail('Unknown rule code ' + statement.code, 'MCG204', 'R:' + statement.code);
    try {
      validateRuleStatement(statement);
    } catch (error) {
      fail(error.message, error.code ?? 'MCG310', error.site ?? 'R:' + statement.code);
    }
    if (statement.code === 'bld') expandBuilding(statement);
    else if (statement.code === 'city') expandCity(statement);
    else expandPath(statement);
  }

  for (const statement of ast.statements) {
    if (statement.type === 'world') continue;
    if (statement.type === 'error') fail('E lines are engine output and cannot execute', 'MCG110', statement.site);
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
    placementBase(statement, target.position);
  }

  const castTargetTotals = new Map();
  const castTargetSeen = new Map();
  for (const statement of castStatements) {
    if (statement.atRef) castTargetTotals.set(statement.atRef, (castTargetTotals.get(statement.atRef) ?? 0) + 1);
  }

  for (const statement of castStatements) {
    if (entities.has(statement.name) || aliases.has(statement.name)) fail('Cast name collides with entity ID ' + statement.name, 'MCG305', 'C:' + statement.name);
    let position = statement.position ?? (statement.atRef ? resolveReference(statement.atRef, [0, 0, 0], 'C:' + statement.name).position : defaultPosition());
    if (statement.atRef && castTargetTotals.get(statement.atRef) > 1) {
      const seen = castTargetSeen.get(statement.atRef) ?? 0;
      const total = castTargetTotals.get(statement.atRef);
      const angle = (Math.PI * 2 * seen) / total;
      const radius = 1.25 + Math.min(1, total * 0.08);
      position = addVector(position, [Math.cos(angle) * radius, 0, Math.sin(angle) * radius]);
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
    });
    if (statement.pose) {
      person.pose = { code: statement.pose.code, index: statement.pose.index ?? null };
      if (person.labelRecord) person.labelRecord.pose = person.pose.code;
    }
  }

  for (const statement of extrasStatements) {
    const base = statement.position ?? (statement.atRef ? resolveReference(statement.atRef, [0, 0, 0], 'X').position : defaultPosition());
    for (let index = 0; index < statement.count; index += 1) {
      extraCounter += 1;
      const id = 'Xt' + extraCounter;
      const extra = addEntity({
        id,
        entry: extraEntry,
        position: addVector(base, rotateOffset(index, statement.count, 1.15)),
        kind: 'person',
      });
      if (statement.pose) {
        if (!registry.posesByCode.has(statement.pose.code)) fail('Unknown pose ' + statement.pose.code, 'MCG205', 'X');
        extra.pose = { code: statement.pose.code, index: statement.pose.index ?? null };
        if (extra.labelRecord) extra.labelRecord.pose = extra.pose.code;
      }
    }
  }

  function addRelation(subjectRef, relationCode, targetRef, site, time = 0) {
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
    });
    return { relation: relationCode, target: target.id };
  }

  for (const statement of castStatements) {
    for (const relation of statement.relations) addRelation(statement.name, relation.relation, relation.target, 'C:' + statement.name);
  }

  for (const statement of relationStatements) {
    if (statement.type === 'relation') addRelation(statement.subject, statement.relation, statement.target, 'L:' + statement.line);
    else for (const relation of statement.relations) addRelation(statement.subject, relation.relation, relation.target, 'L:' + statement.line);
  }

  function materialize(targetRef, materialCode, site) {
    const material = registry.materialsByCode.get(materialCode);
    if (!material) fail('Unknown material ' + materialCode, 'MCG202', site);
    const target = resolveReference(targetRef, [0, 0, 0], site);
    target.material = materialCode;
    for (const primitive of primitives) if (primitive.entityId === target.id) primitive.color = material.color;
  }
  for (const statement of materialStatements) materialize(statement.target, statement.material, 'M:' + statement.line);

  function moveEntity(entity, position) {
    const delta = [position[0] - entity.position[0], position[1] - entity.position[1], position[2] - entity.position[2]];
    entity.position = [...position];
    for (const primitive of primitives) if (primitive.entityId === entity.id) primitive.position = addVector(primitive.position, delta);
    entity.labelRecord.position = addVector(entity.labelRecord.position, delta);
  }

  for (const statement of deltaStatements) {
    if (statement.operation === 'add') {
      const placement = statement.placement;
      if (placement.atRef) {
        const target = resolveReference(placement.atRef, [0, 0, 0], 'D:' + statement.line);
        placementBase(placement, target.position);
      } else placementBase(placement);
      continue;
    }
    if (statement.operation === 'mov') {
      moveEntity(resolveReference(statement.target, [0, 0, 0], 'D:' + statement.line), statement.position);
      continue;
    }
    if (statement.operation === 'del') {
      const entity = resolveReference(statement.target, [0, 0, 0], 'D:' + statement.line);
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
    entity.label = humanize(statement.name);
    entity.labelRecord.id = statement.name;
    entity.labelRecord.text = entity.label;
    entity.labelRecord.description = resolvedDescription(entity, actorEntry);
    entity.labelRecord.semanticId = actorEntry.id;
    entities.set(statement.name, entity);
    aliases.set(formerId, statement.name);
    for (const primitive of primitives) {
      if (primitive.entityId !== formerId) continue;
      primitive.entityId = statement.name;
      primitive.semanticId = actorEntry.id;
      primitive.label = entity.label;
    }
  }

  // Structural + / | adjust geometry after placements and deltas (ND-005).
  const structuralApplied = applyStructuralRelations(relations, entities, primitives);

  for (const statement of actStatements) {
    const frame = { time: statement.time, actors: [] };
    for (const clause of statement.clauses) {
      const actor = resolveReference(clause.actor, [0, 0, 0], 'A:' + statement.line);
      if (actor.kind !== 'person') fail('Act subject must be a person', 'MCG309', 'A:' + statement.line);
      const compiled = { id: actor.id, pose: null, relations: [], waypoints: [] };
      for (const assignment of clause.assignments) {
        if (assignment.type === 'pose') {
          if (!registry.posesByCode.has(assignment.value.code)) fail('Unknown pose ' + assignment.value.code, 'MCG205', 'A:' + statement.line);
          compiled.pose = assignment.value;
          // Apply pose onto the live actor so Scene IR / labels reflect the latest frame pose.
          actor.pose = { code: assignment.value.code, index: assignment.value.index ?? null };
          if (actor.labelRecord) actor.labelRecord.pose = actor.pose.code;
        } else if (assignment.type === 'relation') {
          compiled.relations.push(addRelation(actor.id, assignment.relation, assignment.target, 'A:' + statement.line, statement.time));
        } else compiled.waypoints.push(assignment.value);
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
  for (const statement of queryStatements) {
    const left = resolveReference(statement.left, [0, 0, 0], 'Q:' + statement.line);
    const right = resolveReference(statement.right, left.position, 'Q:' + statement.line);
    let result;
    try {
      result = runSpatialQuery(statement.query, left, right, livePrimitivesForQuery);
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
  if (liveLabels.length !== [...entities.values()].filter((entity) => !entity.deleted).length) {
    fail('Every live entity must have exactly one label', 'MCG403');
  }
  const personCount = [...entities.values()].filter((entity) => !entity.deleted && entity.kind === 'person').length;
  const personLabelCount = liveLabels.filter((label) => label.kind === 'person').length;
  if (personCount !== personLabelCount) fail('Every person must have an over-person name label', 'MCG403');

  const uniqueGeometryKeys = new Set(livePrimitives.map(geometryKey));
  const duration = Math.max(0, ...frames.map((frame) => frame.time), ...cameras.map((camera) => camera.time));
  const canonicalSource = serializeMapcog(ast);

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
  worldState.cameras = cameras;
  worldState.timeline = { mode: 'frozen-frames', frames, duration };
  worldState.tombstones = tombstones;
  syncWorldEntities(worldState, entities.values());
  const worldHash = hashWorldState(worldState);
  const resolutionManifest = buildResolutionManifest({
    seed: ast.header.s,
    registry,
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
        aliases: [...aliases.entries()].filter(([, target]) => target === entity.id).map(([alias]) => alias),
        tombstoned: false,
      })),
    aliases: Object.fromEntries(aliases),
    tombstones,
  });

  const scene = {
    version: 'mapcog.scene-ir.preview.2',
    coordinateSystem: 'right-handed-y-up-negative-z-forward',
    seed: ast.header.s,
    timeOfDay: ast.header.tod,
    primitives: livePrimitives,
    labels: liveLabels,
    relations,
    structuralApplied,
    cameras,
    timeline: {
      mode: 'frozen-frames',
      frames,
      duration,
      note: 'Wire revision 0.1.1 renders frozen tableaus; waypoint interpolation is reserved.',
    },
    queries: queryResults,
    poses: Object.fromEntries(
      [...entities.values()]
        .filter((entity) => !entity.deleted && entity.pose?.code)
        .map((entity) => [entity.id, entity.pose]),
    ),
    anchorPositions: Object.fromEntries([...entities.values()].filter((entity) => !entity.deleted).map((entity) => [entity.id, entity.position])),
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
    },
    resourcePlan: {
      profileId: resourcePlan.profileId,
      ok: resourcePlan.ok,
      estimates: resourcePlan.estimates,
      violations: resourcePlan.violations,
    },
  };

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

export const compileMtl = compileMapcog;
