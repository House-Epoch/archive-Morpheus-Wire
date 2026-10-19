import test from 'node:test';
import assert from 'node:assert/strict';
import { validateGraphChanges, validateGraph } from '../service/graph_validator.mjs';

const moment = 'time_point_0001';
const node = (id, kind, extra = {}) => ({ id, kind, expected_version: 0, fields: { name: id },
  born_from: [], born_from_pending: true, time_points: [moment], relations: [], ...extra });
const graph = nodes => ({ nodes, time_points: [{ id: moment }] });
const codes = result => result.flags.map(flag => flag.code);

test('invalid IDs, unsupported kinds, unknown links and disallowed parents reject with full flags', () => {
  const parent = node('world_city', 'world');
  for (const [change, expected] of [
    [node('chr_evan', 'character'), 'invalid_node_identifier'],
    [node('movement_walk', 'movement'), 'unknown_node_kind'],
    [node('character_evan', 'character', { time_points: ['time_point_0002'] }), 'unknown_time_point'],
    [node('character_evan', 'character', { time_points: [] }), 'time_point_required'],
    [node('character_evan', 'character', { born_from: [parent.id], born_from_pending: false }), 'disallowed_parent'],
    [node('character_evan', 'character', { born_from: ['culture_missing'], born_from_pending: false }), 'unknown_parent']
  ]) {
    const result = validateGraphChanges(graph([parent]), [change]);
    assert.equal(result.accepted, false);
    assert.ok(codes(result).includes(expected), JSON.stringify(result.flags));
    assert.ok(result.flags.every(flag => flag.id && flag.source === 'system' && flag.kind && flag.target && flag.message));
  }
});

test('pending parents are allowed before living, then structural completion is enforced', () => {
  const character = node('character_evan', 'character');
  assert.equal(validateGraphChanges(graph([]), [character]).accepted, true);
  const result = validateGraph(graph([character]), { living_complete: true });
  assert.equal(result.accepted, false);
  assert.ok(codes(result).includes('born_from_required'));
  assert.ok(codes(result).includes('born_from_pending_after_living'));
  const roots = ['genre', 'theme'].map(kind => node(kind + '_story', kind, {
    time_points: [], born_from: [], born_from_pending: false
  }));
  assert.equal(validateGraph(graph(roots), { living_complete: true }).accepted, true);
});

test('each approved same-level exception validates without requiring every pictured parent kind', () => {
  const examples = [
    ['culture', 'world'], ['existence', 'world'], ['advancement', 'world'],
    ['event', 'world'], ['time_of_day', 'setting']
  ];
  for (const [childKind, parentKind] of examples) {
    const parent = node(parentKind + '_story', parentKind);
    const child = node(childKind + '_story', childKind, { born_from: [parent.id], born_from_pending: false });
    assert.equal(validateGraphChanges(graph([parent]), [child], { living_complete: true }).accepted, true);
  }
});

test('born_from cycles reject and semantic relations cannot masquerade as dependencies', () => {
  const world = node('world_city', 'world', { born_from: ['culture_city'], born_from_pending: false });
  const culture = node('culture_city', 'culture', { born_from: ['world_city'], born_from_pending: false });
  const result = validateGraphChanges(graph([]), [world, culture]);
  assert.equal(result.accepted, false);
  assert.ok(codes(result).includes('dependency_cycle'));
  const action = node('action_wait', 'action', { relations: [
    { relation: 'born_from', target_id: 'character_evan', time_points: [moment] }
  ] });
  assert.ok(codes(validateGraphChanges(graph([node('character_evan', 'character')]), [action])).includes('disallowed_relation'));
});

test('location nesting rejects cycles and multiple containing parents', () => {
  const first = node('location_first', 'location'), second = node('location_second', 'location');
  const child = node('location_child', 'location', { relations: [first, second].map(parent => ({
    relation: 'inside', target_id: parent.id, time_points: [moment]
  })) });
  assert.ok(codes(validateGraphChanges(graph([first, second]), [child])).includes('multiple_location_parents'));
  first.relations = [{ relation: 'inside', target_id: second.id, time_points: [moment] }];
  second.relations = [{ relation: 'inside', target_id: first.id, time_points: [moment] }];
  assert.ok(codes(validateGraphChanges(graph([]), [first, second])).includes('location_nesting_cycle'));
});

test('a removal cannot leave active dependency, semantic or field references dangling', () => {
  const character = { ...node('character_evan', 'character'), version: 2 };
  const goal = { ...node('goal_escape', 'goal', { born_from: [character.id], born_from_pending: false }), version: 1 };
  const action = { ...node('action_run', 'action', { relations: [{ relation: 'done_by', target_id: character.id, time_points: [moment] }] }), version: 1 };
  const prop = { ...node('prop_coat', 'prop', { fields: { owner: character.id } }), version: 1 };
  const result = validateGraphChanges(graph([character, goal, action, prop]), [], { removals: [{ id: character.id, expected_version: 2 }] });
  assert.equal(result.accepted, false);
  assert.ok(codes(result).includes('unknown_parent'));
  assert.ok(codes(result).includes('unknown_relation_target'));
  assert.ok(codes(result).includes('removed_node_reference'));
});

test('structural rewrite scope cannot bypass stage rules to change story content', () => {
  const old = { ...node('relationship_partners', 'relationship', { fields: { name: 'Partners', description: 'Original' } }), version: 1 };
  const changed = { ...old, expected_version: 1, fields: { ...old.fields, description: 'Unauthorized rewrite' } };
  const result = validateGraphChanges(graph([old]), [changed], { stage: 'cleanup', structural_rewrites: [old.id] });
  assert.equal(result.accepted, false);
  assert.ok(codes(result).includes('invalid_structural_rewrite'));
  assert.ok(codes(result).includes('stage_kind_not_allowed'));
});

test('malformed submitted node fields yield flags rather than incidental exceptions', () => {
  for (const patch of [
    { born_from: 4 }, { time_points: null }, { relations: 'not an array' },
    { fields: null }, { expected_version: -1 }, { born_from_pending: 'yes' }
  ]) {
    const result = validateGraphChanges(graph([]), [node('character_evan', 'character', patch)]);
    assert.equal(result.accepted, false, JSON.stringify(patch));
    assert.ok(result.flags.length);
  }
});
