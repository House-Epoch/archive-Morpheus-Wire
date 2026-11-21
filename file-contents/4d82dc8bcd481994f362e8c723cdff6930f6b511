import test from 'node:test';
import assert from 'node:assert/strict';
import { placesOfRooms } from '../../service/sa/media.mjs';

const byId = new Map([
  ['hall', { id: 'hall', kind: 'locations', fields: { parent: 'castle' } }],
  ['castle', { id: 'castle', kind: 'locations', fields: {} }],
  ['tower', { id: 'tower', kind: 'locations', fields: { parent: 'wing' } }],
  ['wing', { id: 'wing', kind: 'locations', fields: { parent: 'keep' } }],
  ['keep', { id: 'keep', kind: 'locations', fields: {} }],
  ['loop_a', { id: 'loop_a', kind: 'locations', fields: { parent: 'loop_b' } }],
  ['loop_b', { id: 'loop_b', kind: 'locations', fields: { parent: 'loop_a' } }],
  ['ada', { id: 'ada', kind: 'characters', fields: {} }],
]);

test('a room on the board brings its top-level place, whose pictures it reuses', () => {
  assert.deepEqual([...placesOfRooms(['hall'], byId)], ['castle']);
  assert.deepEqual([...placesOfRooms(['tower'], byId)], ['keep']);
});

test('a place with no parent, or anything that is not a place, brings nothing, and a parent loop ends', () => {
  assert.deepEqual([...placesOfRooms(['castle', 'ada'], byId)], []);
  assert.equal([...placesOfRooms(['loop_a'], byId)].length <= 2, true);
});
