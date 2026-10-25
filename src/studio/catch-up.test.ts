import test from 'node:test';
import assert from 'node:assert/strict';
import { CATCH_UP_MS, catchUpSteps } from './catch-up.ts';
import { tickerOf, type SeenKey } from './build-ticker.ts';

const T = Date.parse('2026-10-25T10:00:00.000Z');
const at = (ms: number) => new Date(T + ms).toISOString();
// A whole run, each event a little after the last: stage 1, Relating, Verifying, then the finish (Complete and done).
const RUN = [
  { type: 'stage1', at: at(0) },
  { type: 'stage2_mode', at: at(1000) },
  { type: 'binding_write', round: 1, at: at(2000) },
  { type: 'binding_write', round: 2, at: at(3000) },
  { type: 'mvg', at: at(4000) },
  { type: 'done', at: at(5000) },
];
const NOW = T + 5000;
// The steps a page sends for a run read as `status` with these events (and the server's seen keys, when given).
const sendFor = (opts: { run?: string; status: string; events: readonly unknown[]; seen?: SeenKey[]; stored?: string[]; now?: number }) =>
  catchUpSteps({
    run: opts.run ?? 'r1',
    ticker: tickerOf(opts.events, opts.status, opts.seen),
    events: opts.events,
    stored: opts.stored,
    now: opts.now ?? NOW,
  });

test('steps green at load with no stored notices: all queued in order, started first', () => {
  assert.deepEqual(sendFor({ status: 'done', events: RUN }), ['started', 'learning', 'relating', 'verifying', 'complete']);
});

test('a run still building queues what is green so far, and not the steps still to come', () => {
  assert.deepEqual(sendFor({ status: 'running', events: RUN.slice(0, 3) }), ['started', 'learning']);
});

test('a run that started but has no green step queues only the start', () => {
  assert.deepEqual(sendFor({ status: 'running', events: [{ type: 'waiting', at: at(0) }] }), ['started']);
});

test('some notices already stored: only the missing ones are queued, in order', () => {
  assert.deepEqual(sendFor({ status: 'done', events: RUN, stored: ['r1:started', 'r1:learning', 'r1:relating'] }), ['verifying', 'complete']);
});

test('every notice already stored: nothing is queued', () => {
  const stored = ['r1:started', 'r1:learning', 'r1:relating', 'r1:verifying', 'r1:complete'];
  assert.deepEqual(sendFor({ status: 'done', events: RUN, stored }), []);
});

test('a stored notice of another run does not hide this run', () => {
  assert.deepEqual(sendFor({ status: 'done', events: RUN, stored: ['r0:started', 'r0:complete'] }),
    ['started', 'learning', 'relating', 'verifying', 'complete']);
});

test('a run whose last event is older than 30 minutes queues nothing', () => {
  assert.equal(CATCH_UP_MS, 30 * 60 * 1000);
  assert.deepEqual(sendFor({ status: 'done', events: RUN, now: NOW + CATCH_UP_MS + 1 }), []);
});

test('a run whose last event is exactly 30 minutes old still queues its steps', () => {
  assert.equal(sendFor({ status: 'done', events: RUN, now: NOW + CATCH_UP_MS }).length, 5);
});

test('the age is set by the newest event, not the oldest', () => {
  const events = [{ type: 'stage1', at: at(-CATCH_UP_MS * 3) }, ...RUN];
  assert.equal(sendFor({ status: 'done', events }).length, 5);
});

test('a run with no timestamped event queues nothing (no age to check)', () => {
  assert.deepEqual(sendFor({ status: 'done', events: [{ type: 'done' }] }), []);
  assert.deepEqual(sendFor({ status: 'awaiting_approval', events: [] }), []);
});

test('a resumed run: its seeded steps follow the same rule, and only its new steps are news', () => {
  // The old run was in Relating (pass 1 written). The resumed run's first event is the pass 2 write, so Relating turns green.
  // The server seeds the old run's keys, and the resumed run's own event adds its key.
  const seen: SeenKey[] = [
    { key: 'stage1', first: 1, last: 1 },
    { key: 'stage2_mode', first: 2, last: 2 },
    { key: 'binding_write:1', first: 3, last: 3 },
    { key: 'binding_write:2', first: 4, last: 4 },
  ];
  const events = [{ type: 'binding_write', round: 2, at: at(9000) }];
  assert.deepEqual(sendFor({ run: 'r2', status: 'running', events, seen, now: T + 9000 }), ['started', 'learning', 'relating']);
});

test('a resumed run whose seeded steps are stored already: none of them is queued again', () => {
  const seen: SeenKey[] = [
    { key: 'stage1', first: 1, last: 1 },
    { key: 'stage2_mode', first: 2, last: 2 },
    { key: 'binding_write:2', first: 3, last: 3 },
  ];
  const events = [{ type: 'binding_write', round: 2, at: at(9000) }];
  assert.deepEqual(sendFor({ run: 'r2', status: 'running', events, seen, stored: ['r2:started', 'r2:learning'], now: T + 9000 }), ['relating']);
});
