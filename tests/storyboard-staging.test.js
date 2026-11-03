import test from 'node:test';
import assert from 'node:assert/strict';
import { boardCell } from '../src/core/tools/execution.js';
import { boardEditPrompt } from '../src/core/prompts/presets.js';

test('a staged moment reaches the storyboard prompt as its shot', () => {
  const cell = boardCell({ time_point: 't1', source: 'She plays.', action: 'She plays.', staging: 'Wide two-shot. Hermione: left, is not lip-syncing', dialogue: [] });
  assert.equal(cell.shot, 'Wide two-shot. Hermione: left, is not lip-syncing');
  assert.match(boardEditPrompt({ frames: [{ action: cell.action, shot: cell.shot }] }), /Wide two-shot\. Hermione: left, is not lip-syncing/);
});

test('a moment with no staging has no shot', () => {
  assert.equal('shot' in boardCell({ time_point: 't1', source: 'x', dialogue: [] }), false);
});

test('a moment carries its time of day and its room into its scene of the prompt', () => {
  const cell = boardCell({ time_point: 't1', source: 'x', time_of_day: 'night', sublocation_name: 'Great Hall', dialogue: [] });
  assert.equal(cell.time_of_day, 'night');
  assert.equal(cell.where, 'Great Hall');
  assert.match(boardEditPrompt({ frames: [{ action: 'She plays.', where: cell.where, time_of_day: cell.time_of_day }] }), /\[Great Hall, night\][^:]*: She plays/);
});

test('the prompt holds outfits, the set and the light to what the sheets and the moment say', () => {
  const p = boardEditPrompt({ frames: [{ action: 'She plays.' }] });
  assert.match(p, /wears exactly what their sheet shows/);
  assert.match(p, /share one set/);
  assert.match(p, /its own time of day/);
});

test('the prompt asks for what defines the place on its sheet', () => {
  assert.match(boardEditPrompt({ frames: [{ action: 'She plays.' }] }), /what defines the place on its sheet/);
});
