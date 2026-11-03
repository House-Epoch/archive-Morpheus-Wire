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
