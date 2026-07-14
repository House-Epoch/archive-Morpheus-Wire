import assert from 'node:assert/strict';
import test from 'node:test';

import {
  DENSE_OVERLAY_MAX_LABELS,
  groupOverlayCandidates,
  overlayCandidatePriority,
  prioritizeOverlayCandidates,
} from '../public/label-policy.js';

function candidate(id, role, kind = 'object', semanticId = id) {
  return {
    id,
    kind,
    label: id,
    proj: { x: id.length * 3, y: id.length * 5 },
    entry: { id, kind, role, semanticId, priority: kind === 'person' ? 0 : 2 },
  };
}

test('repeated semantic instances share one legend candidate and retain every marker anchor', () => {
  const pines = [1, 2, 3].map((index) => ({
    ...candidate(`grove.${index}`, 'furnishing', 'object', 'object.nature.tree'),
    label: `Pine ${index}`,
    proj: { x: index * 20, y: index * 30 },
  }));

  const [group] = groupOverlayCandidates(pines);
  assert.equal(group.label, 'Pine ×3');
  assert.equal(group.groupCount, 3);
  assert.deepEqual(group.memberIds, ['grove.1', 'grove.2', 'grove.3']);
  assert.deepEqual(
    group.markerPoints.map(({ id, proj }) => [id, proj.x, proj.y]),
    [
      ['grove.1', 20, 30],
      ['grove.2', 40, 60],
      ['grove.3', 60, 90],
    ],
  );
});

test('people remain individual legend candidates even when their actor semantic ID matches', () => {
  const people = [
    { ...candidate('ada', null, 'person', 'actor.person'), label: 'Ada' },
    { ...candidate('omar', null, 'person', 'actor.person'), label: 'Omar' },
  ];
  const grouped = groupOverlayCandidates(people);
  assert.deepEqual(grouped.map(({ label }) => label), ['Ada', 'Omar']);
  assert.ok(grouped.every(({ groupCount, memberIds }) => groupCount === 1 && memberIds.length === 1));
});

test('semantic grouping does not mutate source candidates or meaningful embedded numerals', () => {
  const input = [
    { ...candidate('floor-a', 'floor', 'object', 'structure.floor'), label: 'Floor 2 Slab' },
    { ...candidate('floor-b', 'floor', 'object', 'structure.floor'), label: 'Floor 2 Slab' },
  ];
  const snapshot = structuredClone(input);
  const [group] = groupOverlayCandidates(input);
  assert.equal(group.label, 'Floor 2 Slab ×2');
  assert.deepEqual(input, snapshot);
});

test('group legends use a shared label prefix instead of one directional instance name', () => {
  const input = [
    { ...candidate('wall-n', 'wall', 'object', 'structure.wall'), label: 'Wall N' },
    { ...candidate('wall-s', 'wall', 'object', 'structure.wall'), label: 'Wall S' },
    { ...candidate('wall-e', 'wall', 'object', 'structure.wall'), label: 'Wall E' },
  ];
  const [group] = groupOverlayCandidates(input);
  assert.equal(group.label, 'Wall ×3');
});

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
