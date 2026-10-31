// Node unit tests for single versus double clicks on the graph (src/clicks.ts). No browser.
// Run: node --test test/clicks.test.mjs   (from display/graph-navigator; Node >= 22.13 strips the types)
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { clickMark, opensPanel, DOUBLE_CLICK_MS, DOUBLE_CLICK_PX } from '../src/clicks.ts';

const at = (timeStamp, clientX = 100, clientY = 100) => ({ timeStamp, clientX, clientY });

test('a single click never opens the panel', () => {
  assert.equal(opensPanel(null, at(1000), 'cast_evan'), false, 'no earlier click');
  assert.equal(opensPanel(null, at(1000), null), false);
});

test('a click on nothing leaves no mark, so the next click is a single click', () => {
  assert.equal(clickMark(at(1000), null), null);
  assert.deepEqual(clickMark(at(1000, 5, 6), 'cast_evan'), { t: 1000, x: 5, y: 6, id: 'cast_evan' });
});

test('the second click of a double-click opens the panel for the node the first click selected', () => {
  const first = clickMark(at(1000), 'cast_evan');
  assert.equal(opensPanel(first, at(1000 + DOUBLE_CLICK_MS - 1, 103, 104), 'cast_evan'), true);
});

test('too slow, too far, or another node selected in between: a single click again', () => {
  const first = clickMark(at(1000), 'cast_evan');
  assert.equal(opensPanel(first, at(1000 + DOUBLE_CLICK_MS), 'cast_evan'), false, 'too slow');
  assert.equal(opensPanel(first, at(1100, 100 + DOUBLE_CLICK_PX, 100), 'cast_evan'), false, 'too far');
  assert.equal(opensPanel(first, at(1100), 'cast_milo'), false, 'the selection changed (host or keyboard)');
  assert.equal(opensPanel(first, at(1100), null), false, 'the selection was cleared');
  assert.equal(opensPanel(first, at(900), 'cast_evan'), false, 'a clock that went backwards');
});
