import test from 'node:test';
import assert from 'node:assert/strict';
import { createStore } from '../../service/sa/store/index.mjs';
import { graphFields } from '../../service/sa/media-inputs.mjs';

// A place with a room inside it (the Julie bar and its kitchen, here a coffee house and its back room): the room's look goes with the room,
// so whoever builds the place reads it as a room of its own and not as another look of the whole place.
test('a scene look that plays only inside a room is that room\'s look, not the whole place\'s', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_rooms';
  const tp = n => `time_point_000${n}`;
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_central_perk', kind: 'locations', name: 'CENTRAL PERK', fields: { appearance: 'A coffee house with a big orange couch.', scene_looks: [
      { time_points: [tp(1), tp(2)], look: 'Busy with regulars on the couch.', lighting: 'warm lamps' },
      { time_points: [tp(3), tp(4)], look: 'A cramped working back room where cups are washed.', lighting: 'bright work lights' },
      { time_points: [tp(2), tp(3)], look: 'Closing time.' },
    ] } },
    // The room's parent is a short name folded into the coffee house, as the bar's kitchen named "THE LAST LIGHT BAR".
    { id: 'location_the_perk', kind: 'locations', name: 'The Perk', fields: { _semantic_relations: [{ relation: 'same_as', target: 'location_central_perk', time_points: [] }] } },
    { id: 'location_central_perk_back_room', kind: 'locations', name: 'CENTRAL PERK / BACK ROOM', fields: { parent: 'location_the_perk', interior_exterior: 'interior' } },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], time_points: [], ...n });
  for (const [n, location] of [[1, 'location_central_perk'], [2, 'location_central_perk'], [3, 'location_central_perk_back_room'], [4, 'location_central_perk_back_room']]) {
    await store.insert('sa_time_points', { project_id: P, media: [], dialogue: [], id: tp(n), order: n, text: `Moment ${n}.`, location, cast: [], props: [] });
  }
  const out = await graphFields(store, { project_id: P, node: 'location_central_perk' });
  const looks = l => l.scene_looks.map(s => s.look);
  assert.deepEqual(looks(out.location), ['Busy with regulars on the couch.', 'Closing time.']);
  assert.equal(out.location.sub_locations.length, 1);
  assert.equal(out.location.sub_locations[0].name, 'CENTRAL PERK / BACK ROOM');
  assert.deepEqual(looks(out.location.sub_locations[0]), ['A cramped working back room where cups are washed.']);
  // The place's words for its pictures are unchanged: every look is still there.
  assert.equal(out.contents.filter(t => t.startsWith('Scene look:')).length, 3);
});
