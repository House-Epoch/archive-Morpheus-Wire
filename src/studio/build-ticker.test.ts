import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { tickerOf, seenOf, keyOf, FAILED_STATUSES, type SeenKey, type TickerState } from './build-ticker.ts';
import { seenKey } from '../../studio/pregraph-record.mjs';

const { events } = JSON.parse(fs.readFileSync(new URL('./fixtures/build-events.json', import.meta.url), 'utf8')) as { events: Record<string, unknown>[] };
// Fixture positions: 0-2 waiting, 3 stage1, 4 progress, 5 time_graph_presence, 6 stage2_mode, 7-8 binding_write, 9 mvg, 10 done.
const through = (i: number) => events.slice(0, i + 1);
const states = (list: unknown[], status = 'running') => tickerOf(list, status).steps.map(s => s.state);
const ACTIVE: TickerState = 'active';

test('fixture is the real run: it starts with waiting and ends with done', () => {
  assert.equal(events.length, 11);
  assert.equal(events[0].type, 'waiting');
  assert.equal(events[3].type, 'stage1');
  assert.equal(events[6].type, 'stage2_mode');
  assert.equal(events[9].type, 'mvg');
  assert.equal(events[10].type, 'done');
});

test('before any event the ticker is not started and every step is upcoming', () => {
  assert.deepEqual(tickerOf([], 'running'), { steps: [
    { label: 'Learning', state: 'upcoming' }, { label: 'Relating', state: 'upcoming' }, { label: 'Verifying', state: 'upcoming' },
  ], started: false, done: false });
  assert.equal(tickerOf([], 'awaiting_approval').started, false);
});

test('the first run event starts Learning, even a waiting event that moves nothing', () => {
  assert.equal(tickerOf(through(0), 'running').started, true);
  assert.deepEqual(states(through(0)), [ACTIVE, 'upcoming', 'upcoming']);
});

test('Learning stays active through stage1 and its progress', () => {
  assert.deepEqual(states(through(3)), [ACTIVE, 'upcoming', 'upcoming']);
  assert.deepEqual(states(through(4)), [ACTIVE, 'upcoming', 'upcoming']);
});

test('the first Relating event (stage2_mode) completes Learning', () => {
  assert.deepEqual(states(through(5)), [ACTIVE, 'upcoming', 'upcoming']);
  assert.deepEqual(states(through(6)), ['done', ACTIVE, 'upcoming']);
});

test('Relating stays active through its binding writes and completes at mvg', () => {
  assert.deepEqual(states(through(7)), ['done', ACTIVE, 'upcoming']);
  assert.deepEqual(states(through(8)), ['done', ACTIVE, 'upcoming']);
  assert.deepEqual(states(through(9)), ['done', 'done', ACTIVE]);
});

test('the ticker is not done until the done event', () => {
  assert.deepEqual(states(through(9)), ['done', 'done', ACTIVE]);
  assert.equal(tickerOf(through(9), 'running').done, false);
  const finished = tickerOf(events, 'running');
  assert.equal(finished.done, true);
  assert.deepEqual(finished.steps.map(s => s.state), ['done', 'done', 'done']);
});

test('a done status alone finishes the ticker', () => {
  assert.deepEqual(states([], 'done'), ['done', 'done', 'done']);
});

test('every prefix of the fixture moves forward only', () => {
  const rank: Record<TickerState, number> = { upcoming: 0, active: 1, failed: 1, done: 2 };
  let last = [0, 0, 0];
  for (let n = 0; n <= events.length; n++) {
    const now = states(events.slice(0, n)).map(s => rank[s]);
    now.forEach((r, i) => assert.ok(r >= last[i], `step ${i} moved backwards at prefix ${n}`));
    last = now;
  }
});

test('a blocked event turns the active step failed, and waiting after it stays failed', () => {
  const blocked = { type: 'blocked', job: 'extract_time_point_0001', reason: 'test' };
  assert.deepEqual(states([...through(6), blocked]), ['done', 'failed', 'upcoming']);
  assert.deepEqual(states([...through(6), blocked, { type: 'waiting', status: 'NOT SATISFIED' }]), ['done', 'failed', 'upcoming']);
});

test('windows_failed turns Learning failed', () => {
  assert.deepEqual(states([...through(4), { type: 'windows_failed', failed: 1, of: 86 }]), ['failed', 'upcoming', 'upcoming']);
});

test('waiting, submit_answer_lost and internal_error_recovered keep the step active, never red', () => {
  const neutral = [
    { type: 'waiting', status: 'NOT SATISFIED' },
    { type: 'submit_answer_lost', job: 'j', reason: 'x' },
    { type: 'internal_error_recovered', job: 'j', waited_ms: 10 },
  ];
  assert.deepEqual(states([...through(4), ...neutral]), [ACTIVE, 'upcoming', 'upcoming']);
  assert.deepEqual(states([...through(6), ...neutral]), ['done', ACTIVE, 'upcoming']);
});

test('a run that moves past a failure clears the red on that step', () => {
  assert.deepEqual(states([...through(4), { type: 'windows_failed' }, { type: 'stage2_mode', mode: 'binding' }]), ['done', ACTIVE, 'upcoming']);
});

test('an unknown event never moves the ticker backwards', () => {
  assert.deepEqual(states([...through(9), { type: 'stage1', windows: 1 }]), ['done', 'done', ACTIVE]);
  assert.deepEqual(states([...through(6), { type: 'stage1_retry', attempt: 2 }]), ['done', ACTIVE, 'upcoming']);
  assert.deepEqual(states([...through(9), { type: 'time_graph_presence_failed', error: 'x' }]), ['done', 'done', ACTIVE]);
});

test('progress for the Story Atom jobs after the binding loops (cleanup) moves the ticker to Verifying', () => {
  // The shape pregraph.mjs reports for each of Story Atom's remaining jobs (not in the recorded fixture).
  assert.deepEqual(states([...through(6), { type: 'progress', job: 'cleanup_0001', stage: 'cleanup', jobs: 1, flagged: 0 }]), ['done', 'done', ACTIVE]);
});

test('reload: a copy of the same events rebuilds the same ticker at every point', () => {
  for (const n of [0, 1, 4, 7, 9, 10]) {
    assert.deepEqual(tickerOf(JSON.parse(JSON.stringify(through(n))) as unknown[], 'running'), tickerOf(through(n), 'running'));
  }
  assert.deepEqual(tickerOf(JSON.parse(JSON.stringify(events)) as unknown[], 'running'), tickerOf(events, 'running'));
});

test('a reload whose window holds only Relating events still shows Learning done', () => {
  // The run view keeps only the newest events; the steps before the newest one must still read done.
  assert.deepEqual(states(events.slice(6, 9)), ['done', ACTIVE, 'upcoming']);
});

test('the event names the ticker reads are emitted by the pipeline sources', () => {
  const sources = ['../../studio/pregraph.mjs', '../../studio/stage2-modes.mjs', '../../studio/skill/binding.mjs',
    '../../studio/skill/mentions.mjs', '../../studio/time-graph-owners.mjs'].map(p => fs.readFileSync(new URL(p, import.meta.url), 'utf8')).join('\n');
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
  let last = [0, 0, 0];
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
  assert.equal(whole[26].type, 'mvg');
  assert.equal(whole[27].type, 'done');
});

test('the full fixture moves through the three steps at each boundary and ends done', () => {
  assert.deepEqual(states(prefix(3)), [ACTIVE, 'upcoming', 'upcoming']);
  assert.deepEqual(states(prefix(19)), [ACTIVE, 'upcoming', 'upcoming']);
  assert.deepEqual(states(prefix(20)), ['done', ACTIVE, 'upcoming']);
  assert.deepEqual(states(prefix(27)), ['done', 'done', ACTIVE]);
  assert.deepEqual(states(whole), ['done', 'done', 'done']);
  assert.equal(tickerOf(prefix(26), 'running').done, false);
});

test('every prefix of the full fixture moves forward only', () => {
  movesForward(whole);
});

test('a run whose status is failed turns the active step red, even with no failure event', () => {
  for (const status of FAILED_STATUSES) {
    assert.deepEqual(states(through(6), status), ['done', 'failed', 'upcoming'], status);
    assert.deepEqual(states(through(4), status), ['failed', 'upcoming', 'upcoming'], status);
  }
  assert.deepEqual(states(through(9), 'blocked'), ['done', 'done', 'failed']);
});

test('a running, awaiting or unknown status never turns a step red', () => {
  assert.deepEqual(states(through(6), 'running'), ['done', ACTIVE, 'upcoming']);
  assert.deepEqual(states(through(6), 'awaiting_approval'), ['done', ACTIVE, 'upcoming']);
  assert.deepEqual(states(through(6), 'declined'), ['done', ACTIVE, 'upcoming']);
});

test('a failed status with no event yet is not started, and a done event after it finishes the ticker', () => {
  assert.deepEqual(states([], 'failed'), ['upcoming', 'upcoming', 'upcoming']);
  assert.deepEqual(states([...through(6), { type: 'done' }], 'failed'), ['done', 'done', 'done']);
});

test('a failure event before the furthest step is cleared, one after it is not', () => {
  const ev = (type: string) => ({ type });
  assert.deepEqual(states([ev('stage1'), ev('blocked'), ev('stage2_mode')]), ['done', ACTIVE, 'upcoming']);
  assert.deepEqual(states([ev('stage1'), ev('stage2_mode'), ev('blocked')]), ['done', 'failed', 'upcoming']);
  // A repeated step event after the failure does not move the run past it.
  assert.deepEqual(states([ev('stage1'), ev('stage2_mode'), ev('blocked'), ev('stage2_mode')]), ['done', 'failed', 'upcoming']);
  assert.deepEqual(states([ev('stage1'), ev('blocked'), ev('stage2_mode'), ev('blocked')]), ['done', 'failed', 'upcoming']);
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
  assert.deepEqual(tickerOf([], 'running', [{ key: 'stage2_mode', first: 70, last: 70 }]).steps.map(s => s.state), ['done', ACTIVE, 'upcoming']);
  assert.equal(tickerOf([], 'running', [{ key: 'stage1', first: 1, last: 1 }]).started, true);
});

test('seen keys: a failure counts by its last position against the first position of the furthest step', () => {
  const k = (key: string, first: number, last = first): SeenKey => ({ key, first, last });
  assert.deepEqual(tickerOf([], 'running', [k('stage1', 1), k('blocked', 2), k('stage2_mode', 3)]).steps.map(s => s.state), ['done', ACTIVE, 'upcoming']);
  assert.deepEqual(tickerOf([], 'running', [k('stage1', 1), k('stage2_mode', 2), k('blocked', 3)]).steps.map(s => s.state), ['done', 'failed', 'upcoming']);
  assert.deepEqual(tickerOf([], 'running', [k('stage1', 1), k('blocked', 2, 4), k('stage2_mode', 3)]).steps.map(s => s.state), ['done', 'failed', 'upcoming']);
});

test('the ticker keys match the server recorder key rule for every event kind', () => {
  const samples: unknown[] = [...events, ...whole, {}, { type: 'progress' }, { type: 'progress', stage: 'cleanup' }, { type: 'blocked' }, null];
  for (const e of samples) assert.equal(keyOf(e), seenKey(e), JSON.stringify(e));
  assert.equal(keyOf({ type: 'progress', stage: 'stage1' }), 'progress:stage1');
});

// Every binding stage name (studio/skill/binding.mjs, studio/skill/mentions.mjs) a progress event can carry: each moves to Relating.
const BINDING_STAGE_NAMES = ['binding_1_parents', 'binding_1_characters', 'binding_1_locations', 'binding_1_props', 'binding_1_time_of_day',
  'binding_1_mentions_characters', 'binding_1_mentions_locations', 'binding_1_mark_unresolved', 'binding_2_levels', 'binding_2_semantic'];

test('each binding stage name on a progress event moves the ticker to Relating', () => {
  for (const stage of BINDING_STAGE_NAMES) {
    const progress = { type: 'progress', job: 'binding_job', stage, jobs: 1, flagged: 0 };
    assert.deepEqual(states([...through(4), progress]), ['done', ACTIVE, 'upcoming'], stage);
    assert.deepEqual(states([...through(4), progress], 'running'), ['done', ACTIVE, 'upcoming'], stage);
    assert.deepEqual(tickerOf([], 'running', [{ key: `progress:${stage}`, first: 70, last: 70 }]).steps.map(s => s.state), ['done', ACTIVE, 'upcoming'], stage);
  }
});

test('a binding stage progress after Verifying has begun does not move the ticker back to Relating', () => {
  for (const stage of BINDING_STAGE_NAMES) {
    assert.deepEqual(states([...through(9), { type: 'progress', job: 'binding_job', stage }]), ['done', 'done', ACTIVE], stage);
  }
});

test('the binding stage names the ticker reads are the names the binding sources write', () => {
  const src = ['../../studio/skill/binding.mjs', '../../studio/skill/mentions.mjs'].map(p => fs.readFileSync(new URL(p, import.meta.url), 'utf8')).join('\n');
  for (const literal of ['binding_1_parents', 'binding_1_characters', 'binding_1_time_of_day', 'binding_2_levels', 'binding_2_semantic', 'binding_1_mark_unresolved']) {
    assert.ok(src.includes(`'${literal}'`), literal);
  }
  // The template names: the kinds the sources loop over.
  assert.ok(src.includes("[['locations', locs], ['props', props]]") && src.includes('`binding_1_${kind}`'), 'locations and props');
  assert.ok(src.includes("for (const kind of ['characters', 'locations'])") && src.includes('`binding_1_mentions_${kind}`'), 'mentions');
});

// stage1_done: the normal end of a stage-1-only run. The first part is done, nothing pulses, and nothing is red.
test('stage1_done is not a red status', () => {
  assert.equal(FAILED_STATUSES.includes('stage1_done'), false);
});

test('stage1_done (event or status) reads Learning done, Relating and Verifying upcoming, nothing active or failed', () => {
  const stage1Only = [...through(3), { type: 'stage1_done', calls: 1 }];
  assert.deepEqual(states(stage1Only, 'stage1_done'), ['done', 'upcoming', 'upcoming']);
  assert.deepEqual(states(stage1Only, 'running'), ['done', 'upcoming', 'upcoming']);
  assert.deepEqual(states([], 'stage1_done'), ['done', 'upcoming', 'upcoming']);
  const ticker = tickerOf(stage1Only, 'stage1_done');
  assert.equal(ticker.started, true);
  assert.equal(ticker.done, false);
  assert.equal(ticker.steps.some(s => s.state === 'active' || s.state === 'failed'), false);
});

test('stage1_done with the seen keys reads the same as with the events', () => {
  const stage1Only = [...through(3), { type: 'stage1_done', calls: 1 }];
  assert.deepEqual(tickerOf([], 'stage1_done', seenOf(stage1Only)), tickerOf(stage1Only, 'stage1_done'));
});

test('a run that goes on after stage1_done moves past Learning as usual', () => {
  assert.deepEqual(states([...through(3), { type: 'stage1_done' }, { type: 'stage2_mode', mode: 'binding' }], 'running'), ['done', ACTIVE, 'upcoming']);
});

test('windows_failed then stage1_done (a stage-1-only run with failed windows) turns Learning red', () => {
  const failedOnly = [...through(3), { type: 'windows_failed', failed: 1, of: 86 }, { type: 'stage1_done', calls: 86 }];
  assert.deepEqual(states(failedOnly, 'stage1_done'), ['failed', 'upcoming', 'upcoming']);
  assert.deepEqual(states(failedOnly, 'running'), ['failed', 'upcoming', 'upcoming']);
  assert.deepEqual(tickerOf([], 'stage1_done', seenOf(failedOnly)), tickerOf(failedOnly, 'stage1_done'));
});

test('stage1_done alone, with no failure before it, is not red', () => {
  assert.deepEqual(states([...through(3), { type: 'stage1_done', calls: 86 }], 'stage1_done'), ['done', 'upcoming', 'upcoming']);
});

test('blocked mid-Relating: same-step progress after it stays red, a move to Verifying clears it (existing rule, unchanged)', () => {
  assert.deepEqual(states([...through(6), { type: 'blocked', job: 'j', reason: 'x' }, { type: 'progress', job: 'b', stage: 'binding_1_parents' }]), ['done', 'failed', 'upcoming']);
  assert.deepEqual(states([...through(6), { type: 'blocked', job: 'j', reason: 'x' }, { type: 'mvg' }]), ['done', 'done', ACTIVE]);
});
