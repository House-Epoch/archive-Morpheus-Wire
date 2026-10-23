import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { INSTR, absorb } from '../service/schema_mode.mjs';

const extract = readFileSync(new URL('../skill/prompts/extract.md', import.meta.url), 'utf8');

test('extract prompts do not force invented locations, owners or speakers', () => {
  for (const text of [extract, INSTR]) {
    assert.doesNotMatch(text, /location_black|location_intro_screen|character_off_screen/);
    assert.doesNotMatch(text, /EVERY (time point|action|dialogue)/);
  }
});

test('absorb accepts a time point with no location and actions or dialogue with no owner', () => {
  const g = {};
  const r = absorb(g, { job: 'A_point' }, ['T_0001'], { nodes: [
      { id: 'action_door_slams', type: 'action', label: 'door slams', at: ['T_0001'] },
      { id: 'dialogue_hello', type: 'dialogue', label: 'Hello.', at: ['T_0001'] }], edges: [] });
  assert.equal(r?.rejected, undefined);
});
