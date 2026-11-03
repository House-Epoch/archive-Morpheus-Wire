import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { recordEvent, seenList, seenKey } from './pregraph-record.mjs';
import { tickerOf } from '../src/cloud-studio/studio/build-ticker.ts';

const fixture = name => JSON.parse(fs.readFileSync(new URL(`../src/cloud-studio/studio/fixtures/${name}`, import.meta.url), 'utf8')).events;
const newRun = () => ({ events: [], seen: {} });
// What the run view sends: the newest eight events, and every seen key.
const viewOf = state => ({ events: state.events.slice(-8), seen: seenList(state.seen) });
const steps = (list, status, seen) => tickerOf(list, status, seen).steps.map(s => s.state);

test('70 events with the step boundary beyond the 60 cap: the view still reads Relating active', () => {
  const feed = [
    { type: 'stage1', windows: 172 },
    ...Array.from({ length: 8 }, (_, i) => ({ type: 'progress', stage: 'stage1', job: `extract_${i}`, jobs: i })),
    { type: 'stage2_mode', mode: 'binding' },
    // The newest events are all neutral, so the events alone would not show the step the run reached.
    ...Array.from({ length: 60 }, () => ({ type: 'waiting', status: 'NOT SATISFIED' })),
  ];
  assert.equal(feed.length, 70);
  const state = newRun();
  for (const e of feed) recordEvent(state, e);
  assert.equal(state.events.length, 60, 'the event list keeps only the newest 60');
  assert.ok(!state.events.some(e => e.type === 'stage2_mode'), 'the boundary event is outside the cap');
  // The events alone would read Learning active (the reported defect); the run's keys read Relating active.
  assert.deepEqual(steps(viewOf(state).events, 'running'), ['active', 'upcoming', 'upcoming', 'upcoming']);
  assert.deepEqual(steps(viewOf(state).events, 'running', viewOf(state).seen), ['done', 'active', 'upcoming', 'upcoming']);
  assert.deepEqual(steps(viewOf(state).events, 'failed', viewOf(state).seen), ['done', 'failed', 'upcoming', 'upcoming']);
});

test('a reload of any prefix of either fixture reads the same ticker as the whole stream', () => {
  for (const name of ['build-events.json', 'build-events-full.json']) {
    const events = fixture(name);
    const state = newRun();
    events.forEach((e, i) => {
      recordEvent(state, e);
      const view = viewOf(state);
      assert.deepEqual(tickerOf(view.events, 'running', view.seen), tickerOf(events.slice(0, i + 1), 'running'), `${name} prefix ${i + 1}`);
    });
  }
});

test('the seen keys hold the first and last position of each key, counted over every event', () => {
  const state = newRun();
  for (const e of [{ type: 'waiting' }, { type: 'stage1' }, { type: 'waiting' }, { type: 'progress', stage: 'stage1' }, { type: 'waiting' }]) recordEvent(state, e);
  assert.deepEqual(state.seen, {
    waiting: { first: 1, last: 5 },
    stage1: { first: 2, last: 2 },
    'progress:stage1': { first: 4, last: 4 },
  });
  assert.deepEqual(seenList(state.seen), [
    { key: 'waiting', first: 1, last: 5 },
    { key: 'stage1', first: 2, last: 2 },
    { key: 'progress:stage1', first: 4, last: 4 },
  ]);
});

test('binding_write and binding_loop are remembered by round and loop, not as one key', () => {
  const state = newRun();
  recordEvent(state, { type: 'binding_write', round: 1 });
  recordEvent(state, { type: 'binding_write', round: 2 });
  recordEvent(state, { type: 'binding_loop', loop: 'R1' });
  assert.deepEqual(Object.keys(state.seen), ['binding_write:1', 'binding_write:2', 'binding_loop:R1']);
});

test('an event without a type is kept in the list but adds no seen key, and mvg sets the flag', () => {
  const state = newRun();
  recordEvent(state, { foo: 1 });
  recordEvent(state, { type: 'mvg' });
  assert.equal(state.events.length, 2);
  assert.deepEqual(state.seen, { mvg: { first: 2, last: 2 } });
  assert.equal(state.mvg, true);
  assert.equal(seenKey({ foo: 1 }), '');
});

test('the event list never grows past 60 and keeps the newest', () => {
  const state = newRun();
  for (let i = 0; i < 100; i++) recordEvent(state, { type: 'binding_write', round: 1, written: i });
  assert.equal(state.events.length, 60);
  assert.equal(state.events[0].written, 40);
  assert.equal(state.events[59].written, 99);
  assert.deepEqual(state.seen, { 'binding_write:1': { first: 1, last: 100 } });
});
