import assert from 'node:assert/strict';
import test from 'node:test';

import {
  DENSE_OVERLAY_MAX_LABELS,
  overlayCandidatePriority,
  prioritizeOverlayCandidates,
} from '../public/label-policy.js';

function candidate(id, role, kind = 'object', semanticId = id) {
  return { id, kind, entry: { id, kind, role, semanticId, priority: kind === 'person' ? 0 : 2 } };
}

test('sparse label views retain every camera-visible candidate', () => {
  const input = [candidate('wall-a', 'wall'), candidate('ada', null, 'person'), candidate('room-a', 'room')];
  const result = prioritizeOverlayCandidates(input, { dense: false });
  assert.deepEqual(result.map(({ id }) => id), ['ada', 'room-a', 'wall-a']);
  assert.equal(result.length, input.length);
});

test('dense label views prioritize people, rooms, and furnishings over generated structure fragments', () => {
  const meaningful = [
    candidate('leader', null, 'person'),
    candidate('treatment', 'room'),
    candidate('radio', 'furnishing'),
  ];
  const supporting = [candidate('door-a', 'door'), candidate('window-a', 'window'), candidate('window-b', 'window')];
  const fragments = Array.from({ length: 18 }, (_, index) =>
    candidate(`fragment-${index}`, index % 2 ? 'floor' : 'wall'),
  );

  const result = prioritizeOverlayCandidates([...fragments, ...supporting, ...meaningful], { dense: true });
  assert.deepEqual(result.slice(0, meaningful.length).map(({ id }) => id), ['leader', 'treatment', 'radio']);
  assert.ok(result.some(({ id }) => id === 'door-a'));
  assert.ok(result.some(({ id }) => id === 'window-a'));
  assert.ok(result.every(({ entry }) => entry.role !== 'wall' && entry.role !== 'floor'));
  assert.ok(result.length <= DENSE_OVERLAY_MAX_LABELS);
});

test('dense structure-only views retain a small context sample instead of an empty overlay', () => {
  const fragments = Array.from({ length: 20 }, (_, index) => candidate(`wall-${index}`, 'wall'));
  const result = prioritizeOverlayCandidates(fragments, { dense: true });
  assert.equal(result.length, 3);
  assert.ok(result.every(({ entry }) => entry.role === 'wall'));
});

test('dense rails favor semantic variety over many instances of one prop type', () => {
  const fences = Array.from({ length: 8 }, (_, index) =>
    candidate(`aviary.${index + 1}`, null, 'object', 'object.site.fence'),
  );
  const varied = [
    candidate('pond', null, 'object', 'object.nature.water_plane'),
    candidate('van', null, 'object', 'object.vehicle.van'),
    candidate('boardwalk', 'path', 'object', 'object.site.catwalk'),
  ];
  const result = prioritizeOverlayCandidates([...fences, ...varied], { dense: true });
  assert.equal(result.filter(({ entry }) => entry.semanticId === 'object.site.fence').length, 2);
  assert.ok(result.some(({ id }) => id === 'pond'));
  assert.ok(result.some(({ id }) => id === 'van'));
  assert.ok(result.some(({ id }) => id === 'boardwalk'));
});

test('semantic role ranking is deterministic and leaves authored entity data untouched', () => {
  const wall = candidate('wall', 'wall');
  const room = candidate('room', 'room');
  const snapshot = structuredClone([wall, room]);
  assert.ok(overlayCandidatePriority(room) < overlayCandidatePriority(wall));
  prioritizeOverlayCandidates([wall, room], { dense: true, maxLabels: 1 });
  assert.deepEqual([wall, room], snapshot);
});
