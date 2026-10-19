// Structural validation only. Authority: docs/samo/01 §§4-5 and 02 v0.3.
// Relevance is supplied by the form's evidence; code cannot prove semantic completeness.
import { kindOf, LEVEL_KINDS, isNodeId, isTimePointId, isAllowedParentKind } from './level_contract.mjs';

const plain = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const frozen = values => Object.freeze(values);
const allKinds = LEVEL_KINDS.map(kind => kind.prefix);
const lowerKinds = LEVEL_KINDS.filter(kind => kind.level <= 'L4').map(kind => kind.prefix);
const developmentKinds = LEVEL_KINDS.filter(kind => kind.level === 'L5').map(kind => kind.prefix);
export const STAGE_NODE_KINDS = Object.freeze({
  validation: frozen([]),
  completion_validation: frozen([]),
  extract: frozen(['character', 'location', 'prop', 'action', 'dialogue', 'time_of_day', 'wardrobe']),
  // Cleanup RELATIONSHIP permission conflicts between 05 and 10; not enabled pending Nik.
  cleanup: frozen([...lowerKinds, 'action', 'dialogue', 'wardrobe']),
  development: frozen(developmentKinds),
  living: frozen(allKinds.filter(kind => !['color', 'media_style', 'sound', 'ambience', 'camera', 'narrative_voice'].includes(kind))),
  graph_change: frozen([...allKinds]),
  rehydrate: frozen(allKinds.filter(kind => !['color', 'media_style', 'sound', 'ambience', 'camera', 'narrative_voice'].includes(kind)))
});
export const RELATION_RULES = Object.freeze(Object.fromEntries([
  ['spoken_by', ['dialogue'], ['character']],
  ['done_by', ['action'], ['character', 'prop', 'location']],
  ['held_by', ['prop'], ['character']],
  ['involves', ['action'], ['character', 'prop', 'location']],
  ['positioned_at', ['character'], ['location']],
  ['worn_by', ['wardrobe'], ['character']],
  ['inside', ['location'], ['location']]
].map(([relation, from, to]) => [relation, Object.freeze({ from: frozen(from), to: frozen(to) })])));

export function allowedKindsForStage(stage, confirmedKinds = []) {
  const allowed = STAGE_NODE_KINDS[stage];
  if (!allowed) return [];
  // These kinds require the person's agreement in the living conversation (10 §4).
  const confirmed = stage === 'living' || stage === 'rehydrate' || stage === 'graph_change'
    ? confirmedKinds.filter(kind => allKinds.includes(kind)) : [];
  return [...new Set([...allowed, ...confirmed])];
}

export function validationFlag(code, target, message) {
  const safeTarget = typeof target === 'string' && /^[a-z][a-z0-9]*(?:_[a-z0-9]+)*$/.test(target) ? target : 'graph';
  return { id: 'flag_graph_validation_' + safeTarget + '_' + code,
    source: 'system', kind: 'graph_validation', target: safeTarget, message, code, status: 'open' };
}

export function validateGraphChanges(graph, changes, context = {}) {
  const flags = [], seenFlags = new Set();
  const flag = (code, target, message) => {
    const item = validationFlag(code, target, message);
    if (!seenFlags.has(item.id)) { flags.push(item); seenFlags.add(item.id); }
  };
  if (!plain(graph) || !Array.isArray(graph.nodes) || !Array.isArray(graph.time_points) || !Array.isArray(changes)) {
    flag('invalid_graph_shape', 'graph', 'Graph nodes, time points and changes must be arrays.');
    return { accepted: false, nodes: [], flags };
  }
  const points = new Set(graph.time_points.map(point => typeof point === 'string' ? point : point.id));
  const projected = new Map(graph.nodes.map(node => [node.id, node]));
  const changed = new Set(), validChanges = [];
  const removals = context.removals || [];
  if (!Array.isArray(removals)) flag('invalid_removals', 'graph', 'Removals must be code-issued node/version pairs.');
  const removed = new Set();
  for (const removal of Array.isArray(removals) ? removals : []) {
    if (!plain(removal) || !isNodeId(removal.id) || !Number.isSafeInteger(removal.expected_version) || removal.expected_version < 1) {
      flag('invalid_removal', removal?.id, 'A removal needs a canonical node ID and its issued version.');
      continue;
    }
    if (removed.has(removal.id)) flag('duplicate_removal', removal.id, 'A node may be removed only once.');
    removed.add(removal.id);
    projected.delete(removal.id);
  }
  const allowedKinds = context.stage ? allowedKindsForStage(context.stage, context.confirmed_kinds) : null;
  if (context.stage && !STAGE_NODE_KINDS[context.stage]) flag('unknown_stage', 'graph', 'The form stage is not recognized.');
  for (const node of changes) {
    const target = node?.id || 'graph';
    if (!plain(node)) { flag('invalid_node', target, 'A node change must be an object.'); continue; }
    if (!kindOf(node.kind) || kindOf(node.kind).prefix !== node.kind) flag('unknown_node_kind', target, 'Use a canonical kind from the forty-kind registry.');
    if (!isNodeId(node.id, node.kind)) flag('invalid_node_identifier', target, 'Node IDs must use their canonical full-word prefix and lowercase snake_case.');
    if (changed.has(node.id)) flag('duplicate_node', target, 'A batch may contain only one change for each node.');
    changed.add(node.id);
    if (removed.has(node.id)) flag('write_removed_node', target, 'A batch cannot write and remove the same node.');
    if (!Number.isSafeInteger(node.expected_version) || node.expected_version < 0) flag('invalid_node_version', target, 'A code-issued expected node version is required.');
    if (!plain(node.fields) || ['id', 'kind', 'version', 'expected_version', 'born_from', 'born_from_pending', 'time_points', 'relations'].some(key => key in (node.fields || {}))) {
      flag('invalid_node_fields', target, 'Node content fields cannot override structural fields.');
    }
    if (typeof node.born_from_pending !== 'boolean') flag('invalid_parent_status', target, 'Code must provide the pending parent status.');
    for (const key of ['born_from', 'time_points']) {
      if (!Array.isArray(node[key]) || node[key].some(value => typeof value !== 'string') || new Set(node[key]).size !== node[key].length) {
        flag('invalid_' + key, target, key + ' must contain unique code-resolved identifiers.');
      }
    }
    if (node.relations !== undefined && !Array.isArray(node.relations)) flag('invalid_relations', target, 'Relations must be a code-built array.');
    const previous = projected.get(node.id);
    let structuralOnly = false;
    if (context.structural_rewrites?.includes(node.id)) {
      const referenceFields = new Set(['identity_of', 'owner', 'members', 'from', 'to', 'split_from', 'contents']);
      const content = fields => Object.fromEntries(Object.entries(fields || {}).filter(([key]) => !referenceFields.has(key)));
      const nonReferences = value => Array.isArray(value) ? value.filter(item => !isNodeId(item)) : value === undefined ? [] : value;
      structuralOnly = !!previous && previous.kind === node.kind &&
        JSON.stringify(previous.time_points) === JSON.stringify(node.time_points) &&
        JSON.stringify(content(previous.fields)) === JSON.stringify(content(node.fields)) &&
        JSON.stringify(nonReferences(previous.fields?.contents)) === JSON.stringify(nonReferences(node.fields?.contents));
      if (!structuralOnly) flag('invalid_structural_rewrite', target, 'A structural rewrite may change references only, never story content or time links.');
    }
    if (allowedKinds && !allowedKinds.includes(node.kind) && !structuralOnly) flag('stage_kind_not_allowed', target, 'This kind is not writable in the issued stage.');
    if (context.stage === 'cleanup' && !lowerKinds.includes(node.kind) && !previous) {
      flag('cleanup_kind_requires_existing_node', target, 'Cleanup may link existing action, dialogue and wardrobe nodes; extraction creates them.');
    }
    if (context.stage === 'extract' && Array.isArray(node.born_from) && node.born_from.length && JSON.stringify(node.born_from) !== JSON.stringify(previous?.born_from || [])) {
      flag('extract_parent_write', target, 'Extraction leaves born_from pending for cleanup.');
    }
    if (context.stage === 'extract' && (Array.isArray(node.relations) ? node.relations : []).some(relation => relation.relation === 'worn_by')) {
      flag('extract_wardrobe_link', target, 'Wardrobe worn_by links are filled during cleanup.');
    }
    projected.set(node.id, node);
    validChanges.push(node);
  }
  const inspected = (context.validate_all || removed.size) ? [...projected.values()] : validChanges;
  for (const node of inspected) {
    const target = node.id;
    const nodePoints = Array.isArray(node.time_points) ? node.time_points : [];
    const parents = Array.isArray(node.born_from) ? node.born_from : [];
    if (!nodePoints.length && !['genre', 'theme'].includes(node.kind)) flag('time_point_required', target, 'Every kind except Genre and Theme needs a time point link.');
    for (const point of nodePoints) {
      if (!isTimePointId(point) || !points.has(point)) flag('unknown_time_point', target, 'A selected time point is not in this project.');
    }
    if (context.living_complete && !parents.length && !['genre', 'theme'].includes(node.kind)) {
      flag('born_from_required', target, 'After living completes, supply at least one applicable allowed parent.');
    }
    if (context.living_complete && node.born_from_pending) {
      flag('born_from_pending_after_living', target, 'Pending parents must be resolved after living completes.');
    }
    for (const parent of parents) {
      const parentKind = isTimePointId(parent) && points.has(parent) ? 'time_point' : projected.get(parent)?.kind;
      if (!parentKind) flag('unknown_parent', target, 'A born_from parent is not in this project.');
      else if (!isAllowedParentKind(node.kind, parentKind)) flag('disallowed_parent', target, 'The selected born_from parent kind is disallowed by the level DAG.');
    }
    const checkReference = value => {
      if (Array.isArray(value)) { for (const item of value) checkReference(item); }
      else if (typeof value === 'string' && removed.has(value)) flag('removed_node_reference', target, 'An active canonical reference still points to a removed node.');
    };
    for (const field of ['identity_of', 'owner', 'members', 'from', 'to', 'split_from', 'contents']) checkReference(node.fields?.[field]);
    if ((node.relations || []).filter?.(relation => relation.relation === 'inside').length > 1) flag('multiple_location_parents', target, 'A location may have only one containing location.');
    const relationKeys = new Set();
    for (const relation of Array.isArray(node.relations) ? node.relations : []) {
      if (!plain(relation)) { flag('invalid_relation', target, 'Relations must be code-built objects.'); continue; }
      const rule = RELATION_RULES[relation.relation], destination = projected.get(relation.target_id);
      if (!rule || !rule.from.includes(node.kind) || !rule.to.includes(destination?.kind)) {
        flag('disallowed_relation', target, 'The selected relation or endpoint kind is not permitted by this form.');
      }
      if (!destination) flag('unknown_relation_target', target, 'A relation target is not in this project.');
      if (relation.target_id === target) flag('self_relation', target, 'This structural relation cannot target its own node.');
      if (!Array.isArray(relation.time_points) || !relation.time_points.length ||
          new Set(relation.time_points).size !== relation.time_points.length ||
          relation.time_points.some(point => !isTimePointId(point) || !points.has(point))) {
        flag('invalid_relation_time_points', target, 'Each relation needs unique, existing time point links.');
      }
      if (Array.isArray(relation.time_points) && relation.time_points.some(point => !nodePoints.includes(point))) flag('relation_outside_node_time_points', target, 'A relation cannot extend beyond the moments where its source node appears.');
      if (relation.position !== undefined && (relation.relation !== 'positioned_at' || typeof relation.position !== 'string')) {
        flag('invalid_position', target, 'Only positioned_at carries position text.');
      }
      const key = JSON.stringify([relation.relation, relation.target_id, relation.time_points, relation.position]);
      if (relationKeys.has(key)) flag('duplicate_relation', target, 'A relation may appear only once per batch.');
      relationKeys.add(key);
    }
  }

  const visited = new Set(), active = new Set();
  const visit = id => {
    if (active.has(id)) { flag('dependency_cycle', id, 'born_from must not contain a cycle.'); return; }
    if (visited.has(id)) return;
    active.add(id);
    for (const parent of Array.isArray(projected.get(id)?.born_from) ? projected.get(id).born_from : []) if (projected.has(parent)) visit(parent);
    active.delete(id); visited.add(id);
  };
  for (const id of projected.keys()) visit(id);
  // Location nesting is a separate structural tree, never a born_from substitute.
  const nestedVisited = new Set(), nestedActive = new Set();
  const visitLocation = id => {
    if (nestedActive.has(id)) { flag('location_nesting_cycle', id, 'A location cannot be inside itself through another location.'); return; }
    if (nestedVisited.has(id)) return;
    nestedActive.add(id);
    for (const relation of Array.isArray(projected.get(id)?.relations) ? projected.get(id).relations : []) if (relation.relation === 'inside') visitLocation(relation.target_id);
    nestedActive.delete(id); nestedVisited.add(id);
  };
  for (const node of projected.values()) if (node.kind === 'location') visitLocation(node.id);

  if (context.stage === 'extract' && context.stage_complete) {
    for (const point of context.time_points || []) {
      const id = typeof point === 'string' ? point : point.id;
      for (const kind of ['location', 'action']) {
        const matches = [...projected.values()].filter(node => node.kind === kind && node.time_points?.includes(id));
        if (matches.length !== 1) flag('extract_' + kind + '_required', id, 'Each time point must have exactly one ' + kind + ' before extraction finishes.');
      }
    }
  }
  return { accepted: flags.length === 0, nodes: changes, removals, flags };
}

export function validateGraph(graph, context = {}) {
  return validateGraphChanges(graph, [], { ...context, stage: undefined, validate_all: true });
}
