import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { tickerOf, type TickerState } from './build-ticker.ts';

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
