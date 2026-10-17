import test from 'node:test';
import assert from 'node:assert/strict';
import { exposurePoints, reconciliationWindows } from '../src/core/laya/clock.js';
import { planIngestion } from '../src/core/laya/pipeline.js';
import { createBoundlessClient, createCandidateScorer, LAYA_ENDPOINT } from '../src/core/laya/boundless.js';

test('15-token clock is repeatable and covers every source token', () => {
  const source = { sourceId: 'sample', revision: 'r1',
    text: Array.from({ length: 34 }, (_, i) => 'w' + i).join(' ') };
  const a = exposurePoints(source), b = exposurePoints(source);
  assert.deepEqual(a, b);
  assert.deepEqual(a.map(x => [x.token_start, x.token_end]), [[0,15],[15,30],[30,34]]);
  assert.notEqual(exposurePoints({ ...source, revision: 'r2' })[0].id, a[0].id);
  assert.equal(a[0].excerpt.split(' ').length, 15);
});

test('horizontal windows are spans over the unchanged Time points', () => {
  const points = exposurePoints({ sourceId: 's', revision: '1', text: 'x '.repeat(31) });
  const windows = reconciliationWindows(points, 30);
  assert.deepEqual(windows.map(w => w.points.length), [2,1]);
  assert.equal(points.length, 3);
});

test('Boundless typed adapter sends candidate noul questions, never extracted names', async () => {
  let request;
  const fakeFetch = async (url, init) => {
    assert.equal(url, LAYA_ENDPOINT);
    request = JSON.parse(init.body);
    assert.equal(init.method, 'POST');
    assert.equal(init.headers.Authorization, 'Bearer fake-test-key');
    return { ok: true, json: async () => ({ answers: { c0: { type: 'noul', noul: 0.73 } } }) };
  };
  const scorer = createCandidateScorer(createBoundlessClient({ apiKey: 'fake-test-key', fetchImpl: fakeFetch }));
  const point = exposurePoints({ sourceId: 's', revision: '1', text: 'Ben walks into the bar' })[0];
  const scores = await scorer({ level: 4, point, candidates: [{ kind: 'character', label: 'Ben' }] });
  assert.deepEqual(scores, [0.73]);
  assert.equal(request.model, 'convaiinnovations/laya');
  assert.equal(request.state.candidates[0].name, 'Ben');
  assert.equal(request.questions.c0.type, 'noul');
  assert.ok(!('extracted_nodes' in request));
});

test('separate extractor and mocked decision head return proposals without mutating canon', async () => {
  const graph = Object.freeze({ character: 'Ben Waters' });
  const source = { sourceId: 'dialogue', revision: 'r1',
    text: 'Ben spoke. Mr. Waters replied.' };
  const levels = [];
  const result = await planIngestion(source, {
    standingGraph: graph,
    extractCandidates: async ({ level, point }) => {
      levels.push(level);
      return level === 4 ? [{
        level, kind: 'character', label: 'Ben', point_id: point.id,
        token_start: point.token_start, token_end: point.token_start + 1,
      }] : [];
    },
    scoreCandidates: async ({ candidates }) => candidates.map(() => 0.55),
    reconcile: async ({ observations }) => [
      { op: 'needs_review', evidence: [observations[0].point_id], reason: 'identity ambiguous' },
    ],
  });
  assert.deepEqual(levels.sort(), [2, 3, 4, 5, 6]);
  assert.equal(result.points.length, 1);
  assert.equal(result.observations.length, 1);
  assert.equal(result.observations[0].decision_probability, 0.55);
  assert.equal(result.observations[0].status, 'unreviewed_candidate');
  assert.equal(result.candidates[0].op, 'needs_review');
  assert.deepEqual(graph, { character: 'Ben Waters' });
  assert.equal(result.status, 'proposals_only');
});

test('provider errors and invalid probabilities never create observations', async () => {
  const fetchImpl = async () => ({ ok: false, status: 401 });
  const client = createBoundlessClient({ apiKey: 'fake-test-key', fetchImpl });
  await assert.rejects(client.decide({ state: 'hello', questions: {
    a: { type: 'noul', instructions: 'Is hello present?' },
  }}), /boundless_http_401/);
  await assert.rejects(planIngestion({
    sourceId: 's', revision: '1', text: 'Ben',
  }, {
    extractCandidates: async ({ level, point }) => level === 4 ? [{
      level, kind: 'character', label: 'Ben', point_id: point.id,
      token_start: 0, token_end: 1,
    }] : [],
    scoreCandidates: async ({ candidates }) => candidates.map(() => 1.3),
    reconcile: async () => [],
  }), /laya_probability_invalid/);
});

test('recall-first scoring retains every candidate across bounded request batches', async () => {
  const batches = [];
  const scorer = createCandidateScorer({
    decide: async ({ state, questions }) => {
      batches.push(state.candidates.map(c => c.name));
      return Object.fromEntries(Object.keys(questions).map((key, i) => [
        key, { noul: state.candidates[i].name === 'Absent' ? 0 : 0.7 },
      ]));
    },
  }, { maxCandidatesPerCall: 8 });
  const point = exposurePoints({ sourceId: 's', revision: '1', text: 'Ben speaks to Julie at the bar.' })[0];
  const candidates = Array.from({ length: 18 }, (_, i) => ({
    kind: 'character', label: i === 12 ? 'Absent' : 'Candidate' + i,
  }));
  const scores = await scorer({ level: 4, point, candidates });
  assert.deepEqual(batches.map(b => b.length), [8, 8, 2]);
  assert.equal(scores.length, 18);
  assert.equal(scores[12], 0); // keep even low-confidence candidates for agent review
  assert.equal(scores.filter(x => x === 0.7).length, 17);
});
