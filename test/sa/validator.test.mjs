import test from 'node:test';
import assert from 'node:assert/strict';
import * as LEVEL_DAG from '../../service/sa/level_dag.mjs';
import { validateNode } from '../../service/sa/validator.mjs';

const graphOf = (nodes = [], edges = [], tps = ['time_point_0001', 'time_point_0002']) => {
  const parents = new Map();
  for (const [c, p] of edges) { if (!parents.has(c)) parents.set(c, []); parents.get(c).push(p); }
  return { nodes: new Map(nodes.map(([id, kind]) => [id, { id, kind }])), parents, timePoints: new Set(tps) };
};
const kinds = r => r.problems.map(p => p.kind);

test('allowed born_from edge to an existing parent resolves', () => {
  const g = graphOf([['character_evan', 'characters'], ['narrative_heist', 'narratives']]);
  const r = validateNode({ id: 'arc_evan_redemption', kind: 'arcs', born_from: ['character_evan', 'narrative_heist'], time_points: ['time_point_0001'] }, g, { pendingAllowed: false });
  assert.deepEqual(r.problems, []);
  assert.deepEqual(r.edges.map(e => e.status), ['resolved', 'resolved']);
});

test('rejects a born_from edge the LEVEL DAG does not draw', () => {
  const g = graphOf([['goal_win', 'goals']]);
  const r = validateNode({ id: 'character_evan', kind: 'characters', born_from: ['goal_win'], time_points: ['time_point_0001'] }, g, { pendingAllowed: true });
  assert.deepEqual(kinds(r), ['disallowed_born_from']);
  assert.match(r.problems[0].message, /allowed: culture, events/);
});

test('time of day may only be born from time (board arrow), not setting', () => {
  const g = graphOf([['setting_city', 'setting'], ['time_story', 'time']]);
  assert.deepEqual(kinds(validateNode({ id: 'time_of_day_night', kind: 'time_of_day', born_from: ['setting_city'], time_points: ['time_point_0001'] }, g, { pendingAllowed: true })), ['disallowed_born_from']);
  assert.deepEqual(kinds(validateNode({ id: 'time_of_day_night', kind: 'time_of_day', born_from: ['time_story'], time_points: ['time_point_0001'] }, g, { pendingAllowed: false })), []);
});

test('missing time point link is rejected, except for genre and theme', () => {
  const g = graphOf();
  assert.deepEqual(kinds(validateNode({ id: 'character_evan', kind: 'characters', time_points: [] }, g, { pendingAllowed: true })), ['missing_time_point_link']);
  assert.deepEqual(kinds(validateNode({ id: 'character_evan', kind: 'characters', time_points: ['time_point_0099'] }, g, { pendingAllowed: true })), ['missing_time_point_link']);
  assert.deepEqual(kinds(validateNode({ id: 'genre_noir', kind: 'genre', time_points: [] }, g, { pendingAllowed: false })), []);
  assert.deepEqual(kinds(validateNode({ id: 'theme_trust', kind: 'theme', time_points: [] }, g, { pendingAllowed: false })), []);
  assert.deepEqual(kinds(validateNode({ id: 'time_main', kind: 'time', time_points: [] }, g, { pendingAllowed: false })), ['missing_time_point_link']);
});

test('born_from may be pending before the living stage, and is enforced after it', () => {
  const g = graphOf();
  const before = validateNode({ id: 'tone_bleak', kind: 'tone', born_from: ['genre_noir'], time_points: ['time_point_0001'] }, g, { pendingAllowed: true });
  assert.deepEqual(before.problems, []);
  assert.deepEqual(before.edges, [{ parent_id: 'genre_noir', parent_kind: 'genre', status: 'pending' }]);
  const empty = validateNode({ id: 'character_evan', kind: 'characters', born_from: [], time_points: ['time_point_0001'] }, g, { pendingAllowed: true });
  assert.deepEqual(empty.problems, []);
  const after = validateNode({ id: 'tone_bleak', kind: 'tone', born_from: ['genre_noir'], time_points: ['time_point_0001'] }, g, { pendingAllowed: false });
  assert.deepEqual(kinds(after), ['missing_born_from']);
  const emptyAfter = validateNode({ id: 'character_evan', kind: 'characters', born_from: [], time_points: ['time_point_0001'] }, g, { pendingAllowed: false });
  assert.deepEqual(kinds(emptyAfter), []);   // 13f: no parent is never a rejection
  // root kinds have no born_from at all
  assert.deepEqual(kinds(validateNode({ id: 'space_city', kind: 'space', born_from: [], time_points: ['time_point_0001'] }, g, { pendingAllowed: false })), []);
});

test('a pending parent of a disallowed kind is still rejected; unknown kinds are rejected', () => {
  const g = graphOf();
  assert.deepEqual(kinds(validateNode({ id: 'tone_bleak', kind: 'tone', born_from: ['character_evan'], time_points: ['time_point_0001'] }, g, { pendingAllowed: true })), ['disallowed_born_from']);
  assert.deepEqual(kinds(validateNode({ id: 'tone_bleak', kind: 'tone', born_from: ['banana_split'], time_points: ['time_point_0001'] }, g, { pendingAllowed: true })), ['disallowed_born_from']);
});

test('cycles are rejected (self edge, and a loop through existing edges)', () => {
  assert.deepEqual(kinds(validateNode({ id: 'arc_a', kind: 'arcs', born_from: ['arc_a'], time_points: ['time_point_0001'] }, graphOf(), { pendingAllowed: true })), ['born_from_cycle']);
  // the real DAG cannot form a node loop, so prove the cycle check with a permissive rule set
  const permissive = { ...LEVEL_DAG, isAllowedEdge: () => true, isRootKind: () => false };
  const g = graphOf([['arc_a', 'arcs'], ['arc_b', 'arcs'], ['arc_c', 'arcs']], [['arc_b', 'arc_a'], ['arc_c', 'arc_b']]);
  const r = validateNode({ id: 'arc_a', kind: 'arcs', born_from: ['arc_c'], time_points: ['time_point_0001'] }, g, { pendingAllowed: true, dag: permissive });
  assert.deepEqual(kinds(r), ['born_from_cycle']);
  const ok = validateNode({ id: 'arc_c', kind: 'arcs', born_from: ['arc_a'], time_points: ['time_point_0001'] }, g, { pendingAllowed: true, dag: permissive });
  assert.deepEqual(kinds(ok), []);   // replacing arc_c's own edges with another path to arc_a is not a loop
});
