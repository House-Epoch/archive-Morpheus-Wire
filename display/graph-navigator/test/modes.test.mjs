// Node unit tests for the Focus / Detailed view modes (src/modes.ts). No browser.
// Run: node --test test/modes.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { shownIn, asMode, DEFAULT_MODE, MODE_LABELS, MODE_HINTS } from '../src/modes.ts';

const FOCUS = ['L4.CAST', 'CHARACTER', 'L4.LOCATION', 'L4.WARDROBE', 'L6.DIALOGUE', 'L5.ACTION', 'ACTION', 'TIME_POINT'];
const OTHER = ['L1.TIME_OF_DAY', 'L2.THEME', 'L5.ARC', 'L6.MOTIF', 'L3.EVENT', 'L5.BEAT', 'L4.INFORMATION', 'L2.GOAL', 'UNKNOWN', ''];

test('Focus is the default, labelled for clients', () => {
  assert.equal(DEFAULT_MODE, 'focus');
  assert.deepEqual(MODE_LABELS, { focus: 'Focus', detailed: 'Detailed', narrative: 'Narrative' });
  assert.match(MODE_HINTS.focus, /wardrobe/); assert.match(MODE_HINTS.detailed, /themes/);
});

test('Focus shows characters, locations, wardrobe, dialogue, actions and time points', () => {
  assert.equal(shownIn('focus', 'L4.PROP'), false, 'props stay out of Focus');
  assert.equal(shownIn('detailed', 'L4.PROP'), true, 'props show in Detailed');
  for (const t of FOCUS) assert.equal(shownIn('focus', t), true, t);
});

test('Focus hides every other kind', () => {
  for (const t of OTHER) assert.equal(shownIn('focus', t), false, t);
  assert.equal(shownIn('focus', 'L4.PROPERTY'), false, 'a name that only starts like a focus kind');
  assert.equal(shownIn('focus', 'L2.CAST_THEME'), false);
});

test('Detailed shows every kind', () => {
  for (const t of [...FOCUS, ...OTHER]) assert.equal(shownIn('detailed', t), true, t);
});

test('an unknown saved mode falls back to Focus', () => {
  assert.equal(asMode('detailed'), 'detailed');
  assert.equal(asMode('focus'), 'focus');
  assert.equal(asMode(undefined), 'focus');
  assert.equal(asMode('everything'), 'focus');
});

test('Narrative preserves story, cast, dialogue and time points while hiding production detail', () => {
  assert.equal(asMode('narrative'), 'narrative');
  for (const kind of ['STORY','L1.ROOT','L4.CAST','L6.DIALOGUE','TIME_POINT']) assert.equal(shownIn('narrative', kind), true, kind);
  for (const kind of ['L3.LOCATION','L4.PROP','L4.WARDROBE','L5.ACTION','L2.THEME']) assert.equal(shownIn('narrative', kind), false, kind);
});
