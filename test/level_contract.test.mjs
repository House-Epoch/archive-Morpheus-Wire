import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  LEVELS, LEVEL_KINDS, TYPES, kindOf, allowedParentKinds, isAllowedParentKind,
  typeOfId, isNodeId, assertNodeId, buildNodeId, buildTimePointId, isTimePointId
} from '../service/level_contract.mjs';
import * as SM from '../service/schema_mode.mjs';
import { LIVING, SCHEMA, overview } from '../service/living.mjs';

test('the registry transcribes all forty confirmed parent-table rows', () => {
  const spec = readFileSync(new URL('../docs/samo/02-level-dag.md', import.meta.url), 'utf8');
  const table = spec.split('| Kind label | Canonical ID prefix | Allowed parent kinds |')[1];
  assert.ok(table, 'the authoritative confirmed parent table must exist');
  const rows = table.split('\n').filter(line => /^\| [A-Z]/.test(line)).map(line => {
    const [label, prefix, parents] = line.split('|').slice(1, -1).map(value => value.trim());
    return { label, prefix, parents: parents.split(', ') };
  });
  assert.equal(rows.length, 40);
  assert.deepEqual(LEVEL_KINDS.map(({ label, prefix, parents }) => ({ label, prefix, parents })), rows);
  assert.equal(new Set(LEVEL_KINDS.map(kind => kind.prefix)).size, 40);
  assert.deepEqual(LEVELS.map(level => LEVEL_KINDS.filter(kind => kind.level === level).length), [4, 6, 5, 6, 9, 10]);
  assert.ok(Object.isFrozen(LEVEL_KINDS));
  for (const kind of LEVEL_KINDS) {
    assert.ok(Object.isFrozen(kind));
    assert.ok(Object.isFrozen(kind.parents));
    for (const parent of kind.parents) assert.ok(parent === 'time_point' || kindOf(parent));
  }
});

test('only the five confirmed same-level links are allowed', () => {
  const sameLevel = LEVEL_KINDS.flatMap(child => child.parents
    .filter(parent => kindOf(parent)?.level === child.level)
    .map(parent => child.prefix + '->' + parent));
  assert.deepEqual(sameLevel, [
    'time_of_day->setting', 'culture->world', 'existence->world',
    'advancement->world', 'event->world'
  ]);
  assert.equal(isAllowedParentKind('narrator', 'perspective'), false);
  assert.equal(isAllowedParentKind('dialogue', 'character'), true);
  assert.equal(isAllowedParentKind('time', 'time_point'), true);
  assert.deepEqual(allowedParentKinds('dialogue'), ['character', 'relationship']);
  assert.deepEqual(allowedParentKinds('movement'), []);
});

test('canonical IDs use full kind prefixes and preserve declared kind identity', () => {
  assert.equal(buildNodeId('character', 'Evan Mercer'), 'character_evan_mercer');
  assert.equal(buildNodeId('Characters', 'Officer Reed'), 'character_officer_reed');
  assert.equal(buildNodeId('principles', 'Gravity'), 'principle_gravity');
  assert.equal(buildNodeId('character_interior', 'Evan doubts himself'), 'character_interior_evan_doubts_himself');
  assert.equal(typeOfId('character_interior_evan_doubts_himself'), 'character_interior');
  assert.equal(typeOfId('time_of_day_dawn'), 'time_of_day');
  assert.equal(typeOfId('story_time_first_day'), 'story_time');
  for (const id of [
    'chr_evan', 'loc_home', 'movement_walking', 'principles_gravity',
    'Character_evan', 'character_evan-mercer', 'character__evan', 'character_evan_',
    'character', 'character_interior', 'time_of_day', 'time_point', 'time_point_0001'
  ]) {
    assert.equal(isNodeId(id), false, id);
    assert.equal(typeOfId(id), null, id);
    assert.throws(() => assertNodeId(id), TypeError);
  }
  assert.equal(assertNodeId('character_evan_mercer', 'character'), 'character_evan_mercer');
  assert.equal(isNodeId('character_evan_mercer', 'location'), false);
  assert.equal(SM.normId('character', 'chr_evan', 'Evan'), null);
  assert.equal(SM.normId('character', 'location_home', 'Evan'), null);
  assert.equal(SM.normId('movement', 'action_walk', 'Walk'), null);
  assert.equal(SM.normId('character', null, 'Evan Mercer'), 'character_evan_mercer');
  assert.equal(SM.normId(null, 'character_evan_mercer'), 'character_evan_mercer');
  assert.equal(buildNodeId('movement', 'Walk'), null);
  assert.equal(buildNodeId('time', 'point_0001'), null);
});

test('time-point roots have canonical IDs and never become Time nodes', () => {
  for (const index of [1, 9999, 10000]) {
    const id = buildTimePointId(index);
    assert.equal(isTimePointId(id), true);
    assert.equal(typeOfId(id), null);
    assert.equal(SM.typeOf(id), null);
  }
  assert.equal(buildTimePointId(1), 'time_point_0001');
  for (const id of ['T_0001', 'time_point_1', 'time_point_0000', 'time_point_00001', 'time_point_one']) {
    assert.equal(isTimePointId(id), false, id);
  }
  for (const index of [0, -1, 1.5, NaN, Number.MAX_SAFE_INTEGER + 1]) {
    assert.throws(() => buildTimePointId(index), RangeError);
  }
});

test('schema and living graph views derive the same forty canonical kinds', () => {
  assert.equal(SM.TYPES, TYPES);
  assert.equal(Object.keys(LIVING).length, 40);
  assert.deepEqual(Object.values(SCHEMA).flat(), LEVEL_KINDS.map(kind => kind.prefix));
  for (const prefix of ['action', 'ambience', 'wardrobe', 'progression']) assert.equal(LIVING[prefix], 'L6');
  assert.equal(LIVING.movement, undefined);
  assert.equal(LIVING.space, 'L1');
  assert.equal(LIVING.time_of_day, 'L2');
  const nodes = Object.fromEntries(LEVEL_KINDS.map(({ prefix }) => {
    const id = buildNodeId(prefix, 'test');
    return [id, { id, type: prefix, label: prefix, at: ['time_point_0001'] }];
  }));
  const graph = { layers: { A: { nodes, edges: [] }, B: { nodes: {}, edges: [], merges: [] } } };
  const view = SM.view(graph);
  for (const { prefix, level, label } of LEVEL_KINDS) {
    const node = view.nodes.find(node => node.id === prefix + '_test');
    assert.equal(node.type, level + '.' + label.toLowerCase().replaceAll(' ', '_'));
  }
  const result = overview({ run: 'run_1_0001', tps: [], cursor: 0 }, graph);
  assert.deepEqual(result.counts.by_level, { L1: 4, L2: 6, L3: 5, L4: 6, L5: 9, L6: 10 });
  assert.equal(result.schema, SCHEMA);
});

test('identifier construction does not rewrite verbatim dialogue content', () => {
  const label = 'Wait—what? “I said no!”';
  const graph = {};
  const result = SM.absorb(graph, { job: 'A_point' }, ['time_point_0001'], { nodes: [
    { type: 'location', id: 'location_black', label: 'Black', at: ['time_point_0001'] },
    { type: 'dialogue', label, kind: 'on_screen_text', at: ['time_point_0001'] }
  ] });
  assert.equal(result.bad, 0);
  const dialogue = Object.values(graph.layers.A.nodes).find(node => node.type === 'dialogue');
  assert.equal(dialogue.label, label);
  assert.equal(dialogue.id, 'dialogue_wait_what_i_said_no');
});
