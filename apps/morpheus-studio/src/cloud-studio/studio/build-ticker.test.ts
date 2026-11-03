import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { BEFORE_RUN, tickerOf, seenOf, keyOf, newlyDone, FAILED_STATUSES, buildPhaseOf, buildCardOf, resumeCall, type SeenKey, type TickerState } from './build-ticker.ts';
import { seenKey } from '../../../operator/pregraph-record.mjs';

const { events } = JSON.parse(fs.readFileSync(new URL('./fixtures/build-events.json', import.meta.url), 'utf8')) as { events: Record<string, unknown>[] };
// Fixture positions: 0-2 waiting, 3 stage1, 4 progress, 5 time_graph_presence, 6 stage2_mode, 7 binding_write round 1,
// 8 binding_write round 2, 9 mvg, 10 done.
const through = (i: number) => events.slice(0, i + 1);
const states = (list: unknown[], status = 'running') => tickerOf(list, status).steps.map(s => s.state);
const ACTIVE: TickerState = 'active';
const DONE: TickerState = 'done';
const UP: TickerState = 'upcoming';
const FAILED: TickerState = 'failed';
const k = (key: string, first: number, last = first): SeenKey => ({ key, first, last });

test('fixture is the real run: it starts with waiting and ends with done', () => {
  assert.equal(events.length, 11);
  assert.equal(events[0].type, 'waiting');
  assert.equal(events[3].type, 'stage1');
  assert.equal(events[6].type, 'stage2_mode');
  assert.equal(events[9].type, 'mvg');
  assert.equal(events[10].type, 'done');
});

test('the four steps are Learning, Relating, Verifying and Complete', () => {
  assert.deepEqual(tickerOf([], 'running').steps.map(s => s.label), ['Learning', 'Relating', 'Verifying', 'Complete']);
});

test('before any event the ticker is not started and every step is upcoming', () => {
  assert.deepEqual(tickerOf([], 'running'), { steps: [
    { label: 'Learning', state: UP }, { label: 'Relating', state: UP }, { label: 'Verifying', state: UP }, { label: 'Complete', state: UP },
  ], started: false, done: false });
  assert.equal(tickerOf([], 'awaiting_approval').started, false);
});

test('the first run event starts Learning, even a waiting event that moves nothing', () => {
  assert.equal(tickerOf(through(0), 'running').started, true);
  assert.deepEqual(states(through(0)), [ACTIVE, UP, UP, UP]);
});

test('Learning stays active through stage1, its progress and the Time Graph presence write', () => {
  assert.deepEqual(states(through(3)), [ACTIVE, UP, UP, UP]);
  assert.deepEqual(states(through(4)), [ACTIVE, UP, UP, UP]);
  assert.deepEqual(states(through(5)), [ACTIVE, UP, UP, UP]);
});

test('the first Relating event (stage2_mode) completes Learning', () => {
  assert.deepEqual(states(through(6)), [DONE, ACTIVE, UP, UP]);
});

test('Relating stays active through binding pass 1 and Verifying starts at the round 2 write', () => {
  assert.deepEqual(states(through(7)), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states(through(8)), [DONE, DONE, ACTIVE, UP]);
});

test('Complete becomes active when pass 2 finishes (mvg), and stays active until done', () => {
  assert.deepEqual(states(through(9)), [DONE, DONE, DONE, ACTIVE]);
  assert.equal(tickerOf(through(9), 'running').done, false);
  const finished = tickerOf(events, 'running');
  assert.equal(finished.done, true);
  assert.deepEqual(finished.steps.map(s => s.state), [DONE, DONE, DONE, DONE]);
});

test('a done status alone finishes the ticker', () => {
  assert.deepEqual(states([], 'done'), [DONE, DONE, DONE, DONE]);
});

test('every prefix of the fixture moves forward only', () => {
  const rank: Record<TickerState, number> = { upcoming: 0, active: 1, failed: 1, done: 2 };
  let last = [0, 0, 0, 0];
  for (let n = 0; n <= events.length; n++) {
    const now = states(events.slice(0, n)).map(s => rank[s]);
    now.forEach((r, i) => assert.ok(r >= last[i], `step ${i} moved backwards at prefix ${n}`));
    last = now;
  }
});

test('a blocked event turns the active step failed, and waiting after it stays failed', () => {
  const blocked = { type: 'blocked', job: 'extract_time_point_0001', reason: 'test' };
  assert.deepEqual(states([...through(6), blocked]), [DONE, FAILED, UP, UP]);
  assert.deepEqual(states([...through(6), blocked, { type: 'waiting', status: 'NOT SATISFIED' }]), [DONE, FAILED, UP, UP]);
});

test('a blocked event during Complete turns Complete failed', () => {
  assert.deepEqual(states([...through(9), { type: 'blocked', job: 'cleanup_0001', reason: 'x' }]), [DONE, DONE, DONE, FAILED]);
});

test('windows_failed turns Learning failed', () => {
  assert.deepEqual(states([...through(4), { type: 'windows_failed', failed: 1, of: 86 }]), [FAILED, UP, UP, UP]);
});

test('waiting, submit_answer_lost and internal_error_recovered keep the step active, never red', () => {
  const neutral = [
    { type: 'waiting', status: 'NOT SATISFIED' },
    { type: 'submit_answer_lost', job: 'j', reason: 'x' },
    { type: 'internal_error_recovered', job: 'j', waited_ms: 10 },
  ];
  assert.deepEqual(states([...through(4), ...neutral]), [ACTIVE, UP, UP, UP]);
  assert.deepEqual(states([...through(6), ...neutral]), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states([...through(9), ...neutral]), [DONE, DONE, DONE, ACTIVE]);
});

test('a run that moves past a failure clears the red on that step', () => {
  assert.deepEqual(states([...through(4), { type: 'windows_failed' }, { type: 'stage2_mode', mode: 'binding' }]), [DONE, ACTIVE, UP, UP]);
});

test('an unknown event never moves the ticker backwards', () => {
  assert.deepEqual(states([...through(9), { type: 'stage1', windows: 1 }]), [DONE, DONE, DONE, ACTIVE]);
  assert.deepEqual(states([...through(6), { type: 'stage1_retry', attempt: 2 }]), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states([...through(9), { type: 'time_graph_presence_failed', error: 'x' }]), [DONE, DONE, DONE, ACTIVE]);
});

test('progress for the Story Atom jobs after pass 2 (cleanup) moves the ticker to Complete', () => {
  // The shape pregraph.mjs reports for each of Story Atom's remaining jobs (not in the recorded fixture).
  assert.deepEqual(states([...through(8), { type: 'progress', job: 'cleanup_0001', stage: 'cleanup', jobs: 1, flagged: 0 }]), [DONE, DONE, DONE, ACTIVE]);
});

test('reload: a copy of the same events rebuilds the same ticker at every point', () => {
  for (const n of [0, 1, 4, 7, 9, 10]) {
    assert.deepEqual(tickerOf(JSON.parse(JSON.stringify(through(n))) as unknown[], 'running'), tickerOf(through(n), 'running'));
  }
  assert.deepEqual(tickerOf(JSON.parse(JSON.stringify(events)) as unknown[], 'running'), tickerOf(events, 'running'));
});

test('a reload whose window holds only Relating and Verifying events still shows Learning done', () => {
  // The run view keeps only the newest events; the steps before the newest one must still read done.
  assert.deepEqual(states(events.slice(6, 9)), [DONE, DONE, ACTIVE, UP]);
});

test('the event names the ticker reads are emitted by the pipeline sources', () => {
  const sources = ['../../../operator/pregraph.mjs', '../../../operator/skill/binding.mjs',
    '../../../operator/skill/mentions.mjs', '../../../operator/time-graph-owners.mjs'].map(p => fs.readFileSync(new URL(p, import.meta.url), 'utf8')).join('\n');
  const names = ['stage1', 'windows_done', 'stage1_wave_done', 'stage1_batch_saved', 'progress', 'place', 'stage1_done',
    'stage2_mode', 'binding_write', 'binding_loop', 'binding_loops_done', 'mvg', 'done', 'blocked', 'windows_failed',
    'waiting', 'submit_answer_lost', 'internal_error_recovered', 'time_graph_presence'];
  for (const name of names) assert.ok(sources.includes(`type: '${name}'`), `no emitter for ${name}`);
});

// The second fixture: one whole run from the run record (every step present), 28 events from waiting to done.
const whole = (JSON.parse(fs.readFileSync(new URL('./fixtures/build-events-full.json', import.meta.url), 'utf8')) as { events: Record<string, unknown>[] }).events;
const prefix = (n: number) => whole.slice(0, n);
const RANK: Record<TickerState, number> = { upcoming: 0, active: 1, failed: 1, done: 2 };
function movesForward(list: Record<string, unknown>[]) {
  let last = [0, 0, 0, 0];
  for (let n = 0; n <= list.length; n++) {
    const now = states(list.slice(0, n)).map(s => RANK[s]);
    now.forEach((r, i) => assert.ok(r >= last[i], `step ${i} moved backwards at prefix ${n}`));
    last = now;
  }
}

test('the full fixture is one whole run: waiting to done, with the step boundaries at known positions', () => {
  assert.equal(whole.length, 28);
  assert.equal(whole[0].type, 'waiting');
  assert.equal(whole[3].type, 'stage1');
  assert.equal(whole[19].type, 'stage2_mode');
  assert.equal(whole[20].round, 1);
  assert.equal(whole[24].round, 2);
  assert.equal(whole[26].type, 'mvg');
  assert.equal(whole[27].type, 'done');
});

test('the full fixture moves through the four steps at each boundary and ends done', () => {
  assert.deepEqual(states(prefix(3)), [ACTIVE, UP, UP, UP]);
  assert.deepEqual(states(prefix(19)), [ACTIVE, UP, UP, UP]);
  assert.deepEqual(states(prefix(20)), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states(prefix(24)), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states(prefix(25)), [DONE, DONE, ACTIVE, UP]);
  assert.deepEqual(states(prefix(27)), [DONE, DONE, DONE, ACTIVE]);
  assert.deepEqual(states(whole), [DONE, DONE, DONE, DONE]);
  assert.equal(tickerOf(prefix(26), 'running').done, false);
});

test('every prefix of the full fixture moves forward only', () => {
  movesForward(whole);
});

test('a run whose status is failed turns the active step red, even with no failure event', () => {
  for (const status of FAILED_STATUSES) {
    assert.deepEqual(states(through(6), status), [DONE, FAILED, UP, UP], status);
    assert.deepEqual(states(through(4), status), [FAILED, UP, UP, UP], status);
    assert.deepEqual(states(through(9), status), [DONE, DONE, DONE, FAILED], status);
  }
});

test('a running, awaiting or unknown status never turns a step red', () => {
  assert.deepEqual(states(through(6), 'running'), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states(through(6), 'awaiting_approval'), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states(through(6), 'declined'), [DONE, ACTIVE, UP, UP]);
});

test('a failed status with no event yet is not started, and a done event after it finishes the ticker', () => {
  assert.deepEqual(states([], 'failed'), [UP, UP, UP, UP]);
  assert.deepEqual(states([...through(6), { type: 'done' }], 'failed'), [DONE, DONE, DONE, DONE]);
});

test('a failure event before the furthest step is cleared, one after it is not', () => {
  const ev = (type: string) => ({ type });
  assert.deepEqual(states([ev('stage1'), ev('blocked'), ev('stage2_mode')]), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states([ev('stage1'), ev('stage2_mode'), ev('blocked')]), [DONE, FAILED, UP, UP]);
  // A repeated step event after the failure does not move the run past it.
  assert.deepEqual(states([ev('stage1'), ev('stage2_mode'), ev('blocked'), ev('stage2_mode')]), [DONE, FAILED, UP, UP]);
  assert.deepEqual(states([ev('stage1'), ev('blocked'), ev('stage2_mode'), ev('blocked')]), [DONE, FAILED, UP, UP]);
});

test('seen keys rebuild the same ticker as the events, at every prefix of both fixtures', () => {
  for (const list of [events, whole]) {
    for (let n = 0; n <= list.length; n++) {
      assert.deepEqual(tickerOf([], 'running', seenOf(list.slice(0, n))), tickerOf(list.slice(0, n), 'running'), `prefix ${n}`);
    }
  }
});

test('a run view of only its newest events, with the run keys, reads the same ticker as the whole run', () => {
  for (let n = 1; n <= whole.length; n++) {
    const view = whole.slice(Math.max(0, n - 8), n);
    assert.deepEqual(tickerOf(view, 'running', seenOf(prefix(n))), tickerOf(prefix(n), 'running'), `prefix ${n}`);
  }
});

test('seen keys alone (no events) read the step they reached', () => {
  assert.deepEqual(tickerOf([], 'running', [k('stage2_mode', 70)]).steps.map(s => s.state), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(tickerOf([], 'running', [k('binding_write:2', 70)]).steps.map(s => s.state), [DONE, DONE, ACTIVE, UP]);
  assert.equal(tickerOf([], 'running', [k('stage1', 1)]).started, true);
});

test('seen keys: a failure counts by its last position against the first position of the furthest step', () => {
  assert.deepEqual(tickerOf([], 'running', [k('stage1', 1), k('blocked', 2), k('stage2_mode', 3)]).steps.map(s => s.state), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(tickerOf([], 'running', [k('stage1', 1), k('stage2_mode', 2), k('blocked', 3)]).steps.map(s => s.state), [DONE, FAILED, UP, UP]);
  assert.deepEqual(tickerOf([], 'running', [k('stage1', 1), k('blocked', 2, 4), k('stage2_mode', 3)]).steps.map(s => s.state), [DONE, FAILED, UP, UP]);
});

test('the ticker keys match the server recorder key rule for every event kind', () => {
  const samples: unknown[] = [...events, ...whole, {}, { type: 'progress' }, { type: 'progress', stage: 'cleanup' }, { type: 'blocked' },
    { type: 'binding_write', round: 2 }, { type: 'binding_write' }, { type: 'binding_loop', loop: 'R1' }, { type: 'binding_loop' }, null];
  for (const e of samples) assert.equal(keyOf(e), seenKey(e), JSON.stringify(e));
  assert.equal(keyOf({ type: 'progress', stage: 'stage1' }), 'progress:stage1');
  assert.equal(keyOf({ type: 'binding_write', round: 2 }), 'binding_write:2');
  assert.equal(keyOf({ type: 'binding_loop', loop: 'R2' }), 'binding_loop:R2');
});

// Binding pass 1 (Relating) and pass 2 (Verifying) stage names on a progress event (studio/skill/binding.mjs, mentions.mjs).
const PASS_1_STAGES = ['binding_1_parents', 'binding_1_characters', 'binding_1_locations', 'binding_1_time_of_day',
  'binding_1_mentions_characters', 'binding_1_mentions_locations', 'binding_1_mark_unresolved'];
const PASS_2_STAGES = ['binding_2_levels', 'binding_2_semantic'];

test('each binding pass 1 stage name on a progress event moves the ticker to Relating', () => {
  for (const stage of PASS_1_STAGES) {
    const progress = { type: 'progress', job: 'binding_job', stage, jobs: 1, flagged: 0 };
    assert.deepEqual(states([...through(4), progress]), [DONE, ACTIVE, UP, UP], stage);
    assert.deepEqual(tickerOf([], 'running', [k(`progress:${stage}`, 70)]).steps.map(s => s.state), [DONE, ACTIVE, UP, UP], stage);
  }
});

test('each binding pass 2 stage name on a progress event moves the ticker to Verifying', () => {
  for (const stage of PASS_2_STAGES) {
    const progress = { type: 'progress', job: 'binding_job', stage, jobs: 1, flagged: 0 };
    assert.deepEqual(states([...through(4), progress]), [DONE, DONE, ACTIVE, UP], stage);
  }
});

test('a binding stage progress after Complete has begun does not move the ticker back', () => {
  for (const stage of [...PASS_1_STAGES, ...PASS_2_STAGES]) {
    assert.deepEqual(states([...through(9), { type: 'progress', job: 'binding_job', stage }]), [DONE, DONE, DONE, ACTIVE], stage);
  }
});

test('binding_loop R0 starts Relating, R1 completes Relating, R2 completes Verifying', () => {
  const loop = (l: string) => ({ type: 'binding_loop', loop: l, round: 0 });
  assert.deepEqual(states([...through(4), loop('R0')]), [DONE, ACTIVE, UP, UP]);
  assert.deepEqual(states([...through(4), loop('R0'), loop('R1')]), [DONE, DONE, ACTIVE, UP]);
  assert.deepEqual(states([...through(4), loop('R0'), loop('R1'), loop('R2')]), [DONE, DONE, DONE, ACTIVE]);
});

test('binding_loops_done after pass 2 activates Complete, and a later extra pass leaves it where it is', () => {
  assert.deepEqual(states([...through(8), { type: 'binding_loops_done' }]), [DONE, DONE, DONE, ACTIVE]);
  const extra = [...through(8), { type: 'binding_loop', loop: 'R2' }, { type: 'binding_loop', loop: 'R1.2' }, { type: 'binding_loop', loop: 'R2.2' }];
  assert.deepEqual(states(extra), [DONE, DONE, DONE, ACTIVE]);
});

test('Complete is active until the done event, never done before it', () => {
  assert.deepEqual(states(through(9)), [DONE, DONE, DONE, ACTIVE]);
  assert.deepEqual(states([...through(9), { type: 'done' }]), [DONE, DONE, DONE, DONE]);
});

test('the binding stage names the ticker reads are the names the binding sources write', () => {
  const src = ['../../../operator/skill/binding.mjs', '../../../operator/skill/mentions.mjs'].map(p => fs.readFileSync(new URL(p, import.meta.url), 'utf8')).join('\n');
  for (const literal of ['binding_1_parents', 'binding_1_characters', 'binding_1_time_of_day', 'binding_2_levels', 'binding_2_semantic', 'binding_1_mark_unresolved']) {
    assert.ok(src.includes(`'${literal}'`), literal);
  }
  // The template names: the kinds the sources loop over.
  assert.ok(src.includes("newTally('binding_1_locations')"), 'locations');
  assert.ok(src.includes("for (const kind of ['characters', 'locations'])") && src.includes('`binding_1_mentions_${kind}`'), 'mentions');
});

// stage1_done: the normal end of a stage-1-only run. The first part is done, nothing pulses, and nothing is red.
test('stage1_done is not a red status', () => {
  assert.equal(FAILED_STATUSES.includes('stage1_done'), false);
});

test('stage1_done (event or status) reads Learning done, Relating, Verifying and Complete upcoming, nothing active or failed', () => {
  const stage1Only = [...through(3), { type: 'stage1_done', calls: 1 }];
  assert.deepEqual(states(stage1Only, 'stage1_done'), [DONE, UP, UP, UP]);
  assert.deepEqual(states(stage1Only, 'running'), [DONE, UP, UP, UP]);
  assert.deepEqual(states([], 'stage1_done'), [DONE, UP, UP, UP]);
  const ticker = tickerOf(stage1Only, 'stage1_done');
  assert.equal(ticker.started, true);
  assert.equal(ticker.done, false);
  assert.equal(ticker.steps.some(s => s.state === ACTIVE || s.state === FAILED), false);
});

test('stage1_done with the seen keys reads the same as with the events', () => {
  const stage1Only = [...through(3), { type: 'stage1_done', calls: 1 }];
  assert.deepEqual(tickerOf([], 'stage1_done', seenOf(stage1Only)), tickerOf(stage1Only, 'stage1_done'));
});

test('a run that goes on after stage1_done moves past Learning as usual', () => {
  assert.deepEqual(states([...through(3), { type: 'stage1_done' }, { type: 'stage2_mode', mode: 'binding' }], 'running'), [DONE, ACTIVE, UP, UP]);
});

test('windows_failed then stage1_done (a stage-1-only run with failed windows) turns Learning red', () => {
  const failedOnly = [...through(3), { type: 'windows_failed', failed: 1, of: 86 }, { type: 'stage1_done', calls: 86 }];
  assert.deepEqual(states(failedOnly, 'stage1_done'), [FAILED, UP, UP, UP]);
  assert.deepEqual(states(failedOnly, 'running'), [FAILED, UP, UP, UP]);
  assert.deepEqual(tickerOf([], 'stage1_done', seenOf(failedOnly)), tickerOf(failedOnly, 'stage1_done'));
});

test('stage1_done alone, with no failure before it, is not red', () => {
  assert.deepEqual(states([...through(3), { type: 'stage1_done', calls: 86 }], 'stage1_done'), [DONE, UP, UP, UP]);
});

test('blocked mid-Relating: same-step progress after it stays red, a move to Verifying clears it', () => {
  assert.deepEqual(states([...through(6), { type: 'blocked', job: 'j', reason: 'x' }, { type: 'progress', job: 'b', stage: 'binding_1_parents' }]), [DONE, FAILED, UP, UP]);
  assert.deepEqual(states([...through(6), { type: 'blocked', job: 'j', reason: 'x' }, { type: 'binding_write', round: 2 }]), [DONE, DONE, ACTIVE, UP]);
});

// The card's notices: each green step is announced once, in order, as the run reads move forward; the first read is the baseline.
test('newlyDone: the baseline read announces nothing, each green step once, in order, through Complete', () => {
  const announced: string[] = [];
  let before: ReturnType<typeof tickerOf> | null = null;
  for (let i = 0; i < events.length; i++) {
    const after = tickerOf(through(i), i === events.length - 1 ? 'done' : 'running');
    announced.push(...newlyDone(before, after));
    before = after;
  }
  assert.deepEqual(announced, ['learning', 'relating', 'verifying', 'complete']);
});

test('newlyDone: a card mounted on a run already past a step does not announce it', () => {
  const past = tickerOf(through(8), 'running');
  assert.deepEqual(newlyDone(null, past), []);
  // Verifying turns green after the mount and is announced; Learning and Relating were already green and stay quiet.
  assert.deepEqual(newlyDone(past, tickerOf(through(9), 'running')), ['verifying']);
});

test('newlyDone: a red step is not green, and a step that stays green is not repeated', () => {
  const green = tickerOf(through(6), 'running');
  assert.deepEqual(newlyDone(green, green), []);
  const red = tickerOf([...through(6), { type: 'blocked', job: 'j', reason: 'x' }], 'running');
  assert.deepEqual(newlyDone(green, red), []);
});

test('newlyDone: a stage-1-only end turns Learning green once', () => {
  const first = tickerOf([{ type: 'stage1' }], 'running');
  const end = tickerOf([{ type: 'stage1' }, { type: 'stage1_done' }], 'stage1_done');
  assert.deepEqual(newlyDone(first, end), ['learning']);
});

test('newlyDone from the pre-run baseline: a first read already past Learning still announces it, once', () => {
  // The press on Approve starts from BEFORE_RUN, so the poll that lands late (Learning and Relating both green) is not a silent baseline.
  const firstRead = tickerOf(through(8), 'running');
  assert.deepEqual(newlyDone(BEFORE_RUN, firstRead), ['learning', 'relating']);
  assert.deepEqual(newlyDone(firstRead, tickerOf(through(8), 'running')), [], 'the same read again announces nothing');
});

test('newlyDone: two steps green between polls are both announced, in order, each once through Complete', () => {
  // Polls at 0, 8, 10 (the fixture's events): Learning and Relating turn green together, then Verifying and Complete together at done.
  const reads = [BEFORE_RUN, tickerOf(through(8), 'running'), tickerOf(through(10), 'done')];
  const announced = reads.slice(1).flatMap((after, i) => newlyDone(reads[i], after));
  assert.deepEqual(announced, ['learning', 'relating', 'verifying', 'complete']);
});

test('a resumed run seeded with the saved stage: Learning done, Relating active, before any event lands', () => {
  // What the server seeds for a project with time points (studio/pregraph-resume.mjs): stage1_done then stage2_mode.
  const seeded: SeenKey[] = [{ key: 'stage1_done', first: 1, last: 1 }, { key: 'stage2_mode', first: 2, last: 2 }];
  assert.deepEqual(states([], 'running'), [UP, UP, UP, UP]);
  assert.deepEqual(tickerOf([], 'running', seeded).steps.map(s => s.state), [DONE, ACTIVE, UP, UP]);
  assert.equal(tickerOf([], 'running', seeded).started, true);
});

// An operator restart leaves a run without a process: it reads as interrupted, with the steps it reached kept (the server's seen keys).
test('an interrupted run keeps the steps it reached and turns the active one red', () => {
  const seen: SeenKey[] = [{ key: 'stage1_done', first: 1, last: 1 }, { key: 'stage2_mode', first: 2, last: 2 }];
  assert.deepEqual(tickerOf([], 'interrupted', seen).steps.map(s => s.state), ['done', 'failed', 'upcoming', 'upcoming']);
});

test('the card phase: a stopped or interrupted run is failed (Try again), a running one with events is building', () => {
  assert.equal(buildPhaseOf('interrupted', [{ type: 'stage2_mode' }]), 'failed');
  assert.equal(buildPhaseOf('interrupted', []), 'failed');
  assert.equal(buildPhaseOf('running', [{ type: 'stage2_mode' }]), 'building');
  assert.equal(buildPhaseOf('running', []), null);
});

test('the card phase: a held build waits for the press, even with events an earlier attempt left', () => {
  assert.equal(buildPhaseOf('awaiting_approval', [{ type: 'stage2_mode' }]), 'waiting');
  assert.equal(buildPhaseOf('awaiting_approval', []), 'waiting');
});

test('the card phase: done, first part done and declined keep their phases', () => {
  assert.equal(buildPhaseOf('done', []), 'done');
  assert.equal(buildPhaseOf('stage1_done', []), 'partial');
  assert.equal(buildPhaseOf('declined', []), 'declined');
});

test('a build_graph resume result puts a card in the chat, labelled Continue building (offer)', () => {
  const resume = { name: 'build_graph', structured: { run_id: 'pg_1', project_id: 'project_x', status: 'awaiting_approval', resume: true } };
  assert.deepEqual(buildCardOf(resume), { run: 'pg_1', status: 'awaiting_approval', offer: true });
});

test('a first build result puts a card in the chat as Approve (no offer)', () => {
  const first = { name: 'build_graph', structured: { run_id: 'pg_2', status: 'awaiting_approval' } };
  assert.deepEqual(buildCardOf(first), { run: 'pg_2', status: 'awaiting_approval', offer: false });
});

test('a build already running answers with the live run: the card follows it as running', () => {
  const again = { name: 'build_graph', structured: { run_id: 'pg_3', status: 'already_building' } };
  assert.deepEqual(buildCardOf(again), { run: 'pg_3', status: 'running', offer: false });
});

test('no card for another tool, a result with no run, or a busy answer', () => {
  assert.equal(buildCardOf({ name: 'build_graph_status', structured: { run_id: 'pg_4' } }), null);
  assert.equal(buildCardOf({ name: 'build_graph', structured: { status: 'needs_treatment' } }), null);
  assert.equal(buildCardOf({ name: 'build_graph', structured: { status: 'busy' } }), null);
  assert.equal(buildCardOf({ name: 'build_graph', structured: null }), null);
});

test('Try again picks the call: a resumable run continues under its own id; no run id or a status with no run uses the project route', () => {
  const project = 'project_resume_ticker_check_0042';
  assert.deepEqual(resumeCall({ run: 'pg_1', project, status: 'interrupted' }), { url: '/studio-api/pregraph/pg_1/resume' });
  assert.deepEqual(resumeCall({ run: 'pg_1', project, status: 'failed' }), { url: '/studio-api/pregraph/pg_1/resume' });
  assert.deepEqual(resumeCall({ run: 'pg_1', project, status: 'graph_missing' }), { url: '/studio-api/pregraph/pg_1/resume' });
  assert.deepEqual(resumeCall({ run: '', project, status: 'interrupted' }), { url: '/studio-api/pregraph/resume', body: { project } });
  assert.deepEqual(resumeCall({ run: 'pg_1', project, status: 'needs_repair' }), { url: '/studio-api/pregraph/resume', body: { project } });
  assert.deepEqual(resumeCall({ run: 'pg_1', project, status: 'expired' }), { url: '/studio-api/pregraph/resume', body: { project } });
});
