import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { approveRun, holdsBuild, resumeBlock, resumeDecision, primedSeen, resumeState, runView, startedFields } from './pregraph-resume.mjs';
import { seenList, seenKey } from './pregraph-record.mjs';
import { canResume as canResumeRun, createRunJournal } from './run-journal.mjs';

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
  assert.deepEqual(resumeDecision({ timePoints: 2500, words: 47500, maxWords: 60000 }), { ok: true });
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
  assert.equal(s.source, null);
  assert.equal(s.name, 'Julie');
  assert.equal(s.words, 1000);
  assert.equal(resumeState({ id: 'pg_w', user: 'u1', project: P, timePoints: 40, words: 760 }).words, 760);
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

test('resumeState approved: false holds the run awaiting the press; the default still runs at once', () => {
  assert.equal(resumeState({ id: 'pg_h', user: 'u1', project: P, timePoints: 40 }).status, 'running');
  const held = resumeState({ id: 'pg_h', user: 'u1', project: P, timePoints: 40, approved: false });
  assert.equal(held.status, 'awaiting_approval');
  assert.equal(held.resumed, true);
  assert.deepEqual(held.seen, primedSeen(40));
});

// The launch the server holds for a run: it flips the status the way launchPregraph does, and clears itself.
function heldRun(calls) {
  const state = resumeState({ id: 'pg_h', user: 'u1', project: P, timePoints: 40, approved: false });
  state.launch = () => { calls.push(state.id); state.status = 'running'; delete state.launch; };
  return state;
}

test('approveRun: the person\'s press launches a held resume exactly once', () => {
  const calls = [];
  const state = heldRun(calls);
  assert.deepEqual(approveRun(state), { ok: true });
  assert.deepEqual(calls, ['pg_h']);
  assert.equal(state.status, 'running');
});

test('approveRun: a second press, or a run that is not awaiting approval, launches nothing', () => {
  const calls = [];
  const state = heldRun(calls);
  approveRun(state);
  assert.deepEqual(approveRun(state), { error: 'not_awaiting_approval' });
  assert.deepEqual(calls, ['pg_h']);
  const running = resumeState({ id: 'pg_r', user: 'u1', project: P, timePoints: 40 });
  assert.deepEqual(approveRun(running), { error: 'not_awaiting_approval' });
  assert.deepEqual(approveRun(null), { error: 'not_awaiting_approval' });
});

test('approveRun: a run awaiting approval with no launch function (lost on restart) cannot be approved', () => {
  const state = resumeState({ id: 'pg_x', user: 'u1', project: P, timePoints: 40, approved: false });
  assert.deepEqual(approveRun(state), { error: 'not_awaiting_approval' });
  assert.equal(state.status, 'awaiting_approval');
});

// The run view: a run the journal restored after an operator restart has no process (no `stop`), so it reads as interrupted.
test('a journal-restored run with no process reads as interrupted, with its seen keys and events kept', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'pg-view-'));
  try {
    const id = 'pg_0000aaaa-1111-2222-3333-444444444444';
    const journal = createRunJournal({ dir });
    const seen = { stage1_done: { first: 1, last: 1 }, stage2_mode: { first: 2, last: 2 } };
    await journal.save({ id, user: 'u1', project: P, status: 'running', requested: '2026-10-24T10:00:00.000Z', started: '2026-10-24T10:00:01.000Z', events: [{ type: 'stage1_done' }, { type: 'stage2_mode' }], seen, eventCount: 2, checkpoint: { stage1: 1 } });
    const [restored] = createRunJournal({ dir }).load();
    const view = runView(restored);
    assert.equal(view.status, 'interrupted');
    assert.equal(view.resumable, true);
    assert.deepEqual(view.seen, seenList(seen));
    assert.equal(view.events.length, 2);
    assert.deepEqual(view.steps_done, ['stage1']);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('a run with a live process (its abort handle) still reads as running, and a held run as awaiting approval', () => {
  const base = { id: 'pg_live', user: 'u1', project: P, events: [], seen: {}, checkpoint: {} };
  assert.equal(runView({ ...base, status: 'running', stop: new AbortController() }).status, 'running');
  assert.equal(runView({ ...base, status: 'awaiting_approval' }).status, 'awaiting_approval');
});

// Try again on an interrupted run: the same run id goes from interrupted to running when its process starts (startedFields),
// and keeps the seen keys the run reached, so the card's ticker stays on the same steps.
test('Try again: a journal-restored interrupted run starts again under its own id, running with its reached steps kept', async () => {
  const dir = mkdtempSync(path.join(tmpdir(), 'pg-relaunch-'));
  try {
    const id = 'pg_1111aaaa-2222-3333-4444-555555555555';
    const seen = { stage1_done: { first: 1, last: 1 }, stage2_mode: { first: 2, last: 2 } };
    await createRunJournal({ dir }).save({ id, user: 'u1', project: P, status: 'running', requested: '2026-10-24T10:00:00.000Z', events: [{ type: 'stage1_done' }, { type: 'stage2_mode' }], seen, eventCount: 2, checkpoint: {} });
    const [restored] = createRunJournal({ dir }).load();
    assert.equal(runView(restored).status, 'interrupted');
    assert.equal(canResumeRun(restored, { id: 'u1' }, null), null);
    // The launch: the same fields launchPregraph sets, plus the process's abort handle.
    const now = '2026-10-24T11:00:00.000Z';
    const relaunched = Object.assign(restored, startedFields(now), { stop: new AbortController() });
    const view = runView(relaunched);
    assert.equal(view.id, id);
    assert.equal(view.status, 'running');
    assert.equal(view.started, now);
    assert.equal(view.finished, null);
    assert.deepEqual(view.seen, seenList(seen));
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

test('holdsBuild: a running run and a held run with its launch count as the live build; a held run restored from the journal does not', () => {
  assert.equal(holdsBuild({ status: 'running' }), true);
  assert.equal(holdsBuild({ status: 'awaiting_approval', launch: () => {} }), true);
  assert.equal(holdsBuild({ status: 'awaiting_approval' }), false);
  assert.equal(holdsBuild({ status: 'interrupted' }), false);
  assert.equal(holdsBuild(undefined), false);
});

test('startedFields: a run starts running, with a start time and no finish', () => {
  assert.deepEqual(startedFields('2026-10-24T11:00:00.000Z'), { status: 'running', started: '2026-10-24T11:00:00.000Z', finished: null });
});
