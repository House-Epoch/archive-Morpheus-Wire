import test from 'node:test';
import assert from 'node:assert/strict';
import { boardFramePrompt, worldPerspectivePrompt, worldTopDownPrompt } from '../src/core/prompts/presets.js';
import { presetPrompt } from '../src/core/prompts/route-prompts.js';
import { boardFrameJob } from '../src/core/tools/execution.js';
import { PROCESS_VERSIONS } from '../src/core/execution/process-versions.js';

test('a frame says what happens in its moment, once, before the closing rule', () => {
  const p = boardFramePrompt({ where: 'Room', legend: 'A001 = Table', action: 'Marty tunes the guitar.' });
  assert.match(p, /In this moment: Marty tunes the guitar\./);
  assert.ok(p.indexOf('In this moment') < p.indexOf('No readable words'));
  assert.doesNotMatch(boardFramePrompt({ where: 'Room', legend: 'A001 = Table' }), /In this moment/);
});

test('the frame job carries its cell\'s action to the prompt', () => {
  const dissect = { board: { node: 'b', time_points: [{ time_point: 't1', action: 'Marty tunes the guitar.' }] } };
  const job = boardFrameJob({ time_point: 't1', render: 'media_r', legend: '', sheets: {}, dissect, workspace_id: 'w' });
  assert.equal(job.graph.action, 'Marty tunes the guitar.');
  assert.match(presetPrompt('board_frame', { ...job.graph }), /In this moment: Marty tunes the guitar\./);
});

test('a location picture forbids readable lettering too, since every frame copies its signs', () => {
  for (const p of [worldPerspectivePrompt({ name: 'Diner', items: [] }), worldTopDownPrompt({ name: 'Diner', items: [] })]) {
    assert.match(p, /No people\./);
    assert.match(p, /No readable words or letters anywhere/);
  }
});

test('work made before these changes is offered by a rebuild', () => {
  assert.ok(PROCESS_VERSIONS.board_frame >= 4);
  assert.equal(PROCESS_VERSIONS.location_icon >= 3, true);
  assert.equal(PROCESS_VERSIONS.location_final >= 3, true);
});
