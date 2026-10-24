import test from 'node:test';
import assert from 'node:assert/strict';
import { resumeBlock, resumeDecision, primedSeen, resumeState } from './pregraph-resume.mjs';
import { seenList, seenKey } from './pregraph-record.mjs';

const P = 'project_julie_opening';
const live = { run_id: 'pg_live', project: P, status: 'running' };

test('no_graph: a project with no time points is refused (a first build goes through build_graph)', () => {
  assert.deepEqual(resumeDecision({ timePoints: 0, maxWords: 60000 }), { error: 'no_graph' });
  assert.deepEqual(resumeDecision({ timePoints: undefined, maxWords: 60000 }), { error: 'no_graph' });
  assert.deepEqual(resumeDecision({ timePoints: null, maxWords: 60000 }), { error: 'no_graph' });
  assert.deepEqual(resumeDecision({ timePoints: 12, maxWords: 60000 }), { ok: true });
});

test('source_too_long: a project over the word cap is refused, as an existing project is in startPregraph', () => {
  assert.deepEqual(resumeDecision({ timePoints: 2400, maxWords: 60000 }), { ok: true });
  assert.deepEqual(resumeDecision({ timePoints: 2401, maxWords: 60000 }), { error: 'source_too_long' });
  assert.deepEqual(resumeDecision({ timePoints: 3, maxWords: 60 }), { error: 'source_too_long' });
});

test('already running, same project: the answer carries the existing run id', () => {
  assert.deepEqual(resumeBlock({ busy: true, active: live, project: P }), { error: 'pregraph_already_running', id: 'pg_live' });
});

test('already running, another project: refused without an id (one build per person)', () => {
  assert.deepEqual(resumeBlock({ busy: true, active: live, project: 'project_other' }), { error: 'pregraph_already_running' });
});

test('busy slot with no live run visible (a source being added): refused without an id', () => {
  assert.deepEqual(resumeBlock({ busy: true, active: null, project: P }), { error: 'pregraph_already_running' });
});

test('nothing busy and no live run: no block', () => {
  assert.equal(resumeBlock({ busy: false, active: null, project: P }), null);
});

test('primedSeen: time points saved seed Learning done (stage1_done) and the binding start (stage2_mode), positioned 1 and 2', () => {
  assert.deepEqual(primedSeen(40), {
    stage1_done: { first: 1, last: 1 },
    stage2_mode: { first: 2, last: 2 },
  });
  assert.deepEqual(seenList(primedSeen(40)), [
    { key: 'stage1_done', first: 1, last: 1 },
    { key: 'stage2_mode', first: 2, last: 2 },
  ]);
});

test('primedSeen: no time points seeds nothing', () => {
  assert.deepEqual(primedSeen(0), {});
  assert.deepEqual(primedSeen(undefined), {});
});

test('primedSeen uses the recorder\'s key rule, so the keys match what a recorded run would hold', () => {
  assert.equal(seenKey({ type: 'stage1_done' }), 'stage1_done');
  assert.equal(seenKey({ type: 'stage2_mode' }), 'stage2_mode');
  const keys = Object.keys(primedSeen(3));
  assert.deepEqual(keys.map(k => seenKey({ type: k })), keys);
});

test('resumeState: a new running run on the same project, binding mode, no source, seeded seen', () => {
  const s = resumeState({ id: 'pg_new', user: 'u1', project: P, name: 'Julie', timePoints: 40, now: '2026-10-24T15:30:00.000Z' });
  assert.equal(s.id, 'pg_new');
  assert.equal(s.project, P);
  assert.equal(s.user, 'u1');
  assert.equal(s.status, 'running');
  assert.equal(s.stage2_mode, 'binding');
  assert.equal(s.source, null);
  assert.equal(s.name, 'Julie');
  assert.equal(s.words, 1000);
  assert.equal(s.requested, '2026-10-24T15:30:00.000Z');
  assert.equal(s.resumed, true);
  assert.deepEqual(s.seen, primedSeen(40));
  assert.equal(s.eventCount, 2);
  assert.deepEqual(s.events, []);
  assert.equal(s.started, null);
});

test('resumeState with no time points has nothing seeded and no words', () => {
  const s = resumeState({ id: 'pg_new', user: 'u1', project: P, timePoints: 0 });
  assert.deepEqual(s.seen, {});
  assert.equal(s.eventCount, 0);
  assert.equal(s.words, 0);
});
