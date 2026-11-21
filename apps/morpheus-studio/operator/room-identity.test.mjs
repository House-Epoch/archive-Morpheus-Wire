import test from 'node:test';
import assert from 'node:assert/strict';
import { parentPlaces } from './tool-helpers.mjs';

test('a room that matters is pictured like a place; other rooms are not', () => {
  const list = [
    { id: 'keep', fields: {} },
    { id: 'hall', fields: { parent: 'keep', room_matters: true } },
    { id: 'stairs', fields: { parent: 'keep' } },
  ];
  assert.deepEqual(parentPlaces(list, l => l).map(l => l.id), ['keep', 'hall']);
});
