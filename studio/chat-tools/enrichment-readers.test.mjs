import test from 'node:test';
import assert from 'node:assert/strict';
import { storyLine, present } from './fill-fields.mjs';

test('storyLine renders enrichment list fields as readable words, never [object Object], and drops bookkeeping', () => {
  const line = storyLine({ name: 'Harbor', description: 'A busy port.', fields: {
    architecture: 'stone quays', lighting: 'low sun', provenance: 'inferred', evidence: 'the quay was stone',
    scene_looks: [{ time_points: ['time_point_1', 'time_point_2'], lighting: 'dusk gold', weather: 'fog', look: 'wet cobbles shining' }, { time_points: ['time_point_9'], lighting: 'noon', weather: 'clear', look: 'crowded stalls' }],
    per_time_point: [{ time_point: 'time_point_3', intensity: 'high', movement: 'sprints along the pier' }],
    time_points: ['time_point_1'] } });
  assert.ok(!line.includes('[object Object]'), line);
  for (const part of ['A busy port.', 'stone quays', 'dusk gold', 'fog', 'wet cobbles shining', 'crowded stalls', 'sprints along the pier']) assert.ok(line.includes(part), part);
  assert.ok(!/time_point_\d/.test(line), line);
  assert.ok(!line.includes('inferred') && !line.includes('the quay was stone'), line);
});

test('storyLine on plain text fields is unchanged', () => {
  assert.equal(storyLine({ description: 'A tall man.', fields: { appearance: 'grey coat', notes: 'skip me', marks: ['scar', 'ring'] } }), 'A tall man. grey coat scar; ring');
});

test('referencesNeeds side: enrichment look fields count as a look, age and lighting as set', () => {
  assert.equal(present('cast', 'appearance', { fields: { species: 'human', hair_color: 'black' } }), true);
  assert.equal(present('cast', 'appearance', { fields: {} }), false);
  assert.equal(present('cast', 'age', { fields: { age: '40' } }), true);
  assert.equal(present('location', 'lighting', { fields: { lighting: 'low sun' } }), true);
});
