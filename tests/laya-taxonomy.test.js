import test from 'node:test';
import assert from 'node:assert/strict';
import { TAXONOMY, classifyKind, taxonomySummary } from '../src/core/laya/taxonomy.js';
import { planIngestion } from '../src/core/laya/pipeline.js';

// This is an exhaustive schema/contract fixture, NOT real Laya extraction.
const CANONICAL = {
  2: ['setting', 'era', 'principles', 'tone'],
  3: ['world', 'culture', 'existence', 'advancement', 'event', 'ambience'],
  4: ['character', 'location', 'prop', 'faction', 'narrative'],
  5: ['goal', 'conflict', 'arc', 'plot', 'perspective', 'wardrobe', 'relationship'],
  6: ['color', 'media_style', 'sound', 'progression', 'movement', 'dialogue'],
};

test('every Cloud Vault L2-L6 kind is recognized, not just characters', () => {
  assert.deepEqual(TAXONOMY, CANONICAL);
  assert.equal(taxonomySummary().length, 28);
  for (const [level, kinds] of Object.entries(CANONICAL)) {
    for (const kind of kinds) {
      const got = classifyKind(Number(level), kind);
      assert.equal(got.known, true, level + ':' + kind);
      assert.notEqual(got.disposition, 'needs_review', level + ':' + kind);
    }
  }
  assert.equal(classifyKind(2, 'principles').requires_creator_approval_for_revision, true);
});

test('lean L5 authoring, explicit L6 occurrences, and unknown kinds preserve review lane', () => {
  for (const kind of ['goal', 'conflict', 'arc']) assert.equal(classifyKind(5, kind).disposition, 'owner_context');
  assert.equal(classifyKind(5, 'relationship').disposition, 'edge_candidate');
  assert.equal(classifyKind(5, 'perspective').disposition, 'point_knowledge');
  assert.equal(classifyKind(5, 'plot').disposition, 'optional_note');
  assert.equal(classifyKind(5, 'wardrobe').disposition, 'node_candidate');
  assert.equal(classifyKind(6, 'dialogue').disposition, 'distinct_occurrence');
  assert.equal(classifyKind(6, 'movement').disposition, 'distinct_occurrence');
  assert.deepEqual(classifyKind(4, 'age').disposition, 'needs_review');
  assert.deepEqual(classifyKind(4, 'subloc').disposition, 'needs_review');
  assert.deepEqual(classifyKind(4, 'mode').disposition, 'needs_review');
  assert.throws(() => classifyKind(1, 'point'), /laya_kind_invalid/);
});

test('all 28 kinds traverse ONE L2-L6 pass; extra dialogue and unknown candidate survive', async () => {
  const source = { sourceId: 'fixture-comprehensive', revision: 'one',
    text: 'Julie says hello while Ben enters the bar carrying a brass key in the rain.' };
  const standingGraph = Object.freeze({ project: 'unchanged-canon' });
  const visited = [];
  const plan = await planIngestion(source, {
    standingGraph,
    extractCandidates: async ({ level, point }) => {
      visited.push(level);
      const kinds = [...TAXONOMY[level]];
      if (level === 3) kinds.push('unclassified_world_item');
      if (level === 6) kinds.push('dialogue'); // distinct utterance at same point
      return kinds.map((kind, i) => ({
        level, kind, label: level === 6 && kind === 'dialogue' ? 'utterance_' + i : 'candidate_' + kind,
        point_id: point.id, token_start: point.token_start, token_end: point.token_start + 1,
      }));
    },
    scoreCandidates: async ({ candidates }) =>
      candidates.map(c => c.kind === 'unclassified_world_item' ? 0 : 0.67),
    reconcile: async ({ observations }) => [{
      op: 'needs_review',
      evidence: observations.map(o => o.point_id).slice(0, 1),
      reason: 'fixture-only review; no writes',
    }],
  });
  assert.deepEqual(visited, [2, 3, 4, 5, 6]);
  assert.equal(plan.points.length, 1);
  assert.equal(plan.observations.length, 30);
  assert.equal(plan.observations.filter(o => o.classification.known).length, 29);
  assert.equal(plan.observations.filter(o => o.kind === 'dialogue').length, 2);
  assert.equal(plan.observations.find(o => o.kind === 'unclassified_world_item').decision_probability, 0);
  assert.equal(plan.observations.find(o => o.kind === 'unclassified_world_item').classification.disposition, 'needs_review');
  assert.ok(plan.observations.every(o => o.point_id === plan.points[0].id));
  assert.equal(plan.candidates[0].op, 'needs_review');
  assert.equal(plan.status, 'proposals_only');
  assert.deepEqual(standingGraph, { project: 'unchanged-canon' });
});
