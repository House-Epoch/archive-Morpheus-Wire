import test from 'node:test';
import assert from 'node:assert/strict';
import { boardPlace, placesOfRooms } from '../../service/sa/media.mjs';

const byId = new Map([
  ['keep', { id: 'keep', kind: 'locations', fields: {} }],
  ['hall', { id: 'hall', kind: 'locations', fields: { parent: 'keep', room_matters: true } }],
  ['alcove', { id: 'alcove', kind: 'locations', fields: { parent: 'hall' } }],
  ['stairs', { id: 'stairs', kind: 'locations', fields: { parent: 'keep' } }],
]);

test('a board uses the closest room that matters, else the top-level place', () => {
  assert.equal(boardPlace('hall', byId), 'hall');
  assert.equal(boardPlace('alcove', byId), 'hall');
  assert.equal(boardPlace('stairs', byId), 'keep');
  assert.equal(boardPlace('keep', byId), 'keep');
  assert.equal(boardPlace(null, byId), null);
});

test('a room that matters stands on its own sheets and does not bring its building', () => {
  assert.deepEqual([...placesOfRooms(['hall'], byId)], []);
  assert.deepEqual([...placesOfRooms(['stairs'], byId)], ['keep']);
});

test('a true or false that arrives as text is stored as a real field', async () => {
  const { coerceBoolean } = await import('../../service/sa/forms.mjs');
  assert.equal(coerceBoolean('true'), true);
  assert.equal(coerceBoolean('false'), false);
  assert.equal(coerceBoolean(true), true);
  assert.equal(coerceBoolean('maybe'), 'maybe');
});
