import test from 'node:test';
import assert from 'node:assert/strict';
import { exposurePoints, reconciliationWindows } from '../src/core/laya/clock.js';
import { planIngestion } from '../src/core/laya/pipeline.js';

test('15-token clock covers all tokens without altering source positions', () => {
  const source = { sourceId: 'sample', revision: 'r1', text: Array.from({ length: 34 }, (_, i) => 'w' + i).join(' ') };
  const a = exposurePoints(source), b = exposurePoints(source);
  assert.deepEqual(a, b);
  assert.deepEqual(a.map(x => [x.token_start, x.token_end]), [[0,15],[15,30],[30,34]]);
  assert.notEqual(exposurePoints({ ...source, revision: 'r2' })[0].id, a[0].id);
  assert.equal(a[0].excerpt.split(' ').length, 15);
});

test('horizontal windows preserve immutable points', () => {
  const points = exposurePoints({ sourceId: 's', revision: '1', text: 'x '.repeat(31) });
  const windows = reconciliationWindows(points, 30);
  assert.deepEqual(windows.map(w => w.points.length), [2,1]);
  assert.equal(points.length, 3);
});

test('mock specialists propose observations; graph remains unchanged', async () => {
  const graph = Object.freeze({ character: 'Ben Waters' });
  const source = { sourceId: 'dialogue', revision: 'r1', text: 'Ben spoke. Mr. Waters replied.' };
  const result = await planIngestion(source, {
    standingGraph: graph,
    specialist: async ({ level, point }) => level === 4 ? [{
      level, kind: 'character', label: 'Ben', point_id: point.id,
      token_start: point.token_start, token_end: point.token_start + 1,
    }] : [],
    reconcile: async ({ observations }) => [{ op: 'needs_review', evidence: [observations[0].point_id], reason: 'identity ambiguous' }],
  });
  assert.equal(result.points.length, 1);
  assert.equal(result.observations.length, 1);
  assert.equal(result.candidates[0].op, 'needs_review');
  assert.deepEqual(graph, { character: 'Ben Waters' });
  assert.equal(result.status, 'proposals_only');
});
