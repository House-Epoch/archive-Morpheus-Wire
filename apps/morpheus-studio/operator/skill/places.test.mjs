import test from 'node:test';
import assert from 'node:assert/strict';
import { headingOnly, placeSize, smallestFirst, topLevelStats } from './places.mjs';
import { indexGraph } from './binding.mjs';

test('headingOnly: scene headings with no place in them are never a location', () => {
  for (const s of ['EXT.', 'INT.', 'INT./EXT.', 'EXT', 'I/E', 'EXT. - DAY', 'INT. - NIGHT', '', 'INT. CONTINUOUS', 'INT./EXT. - LATER']) {
    assert.equal(headingOnly(s), true, JSON.stringify(s));
  }
  for (const s of ['Central Perk', 'INT. CENTRAL PERK - NIGHT', 'the bar', 'EXT. WAYNE MANOR - DAY', 'Gotham']) {
    assert.equal(headingOnly(s), false, JSON.stringify(s));
  }
});

test('placeSize: furniture 3, bare room 2, named place 1, region 0', () => {
  assert.equal(placeSize('bed'), 3);
  assert.equal(placeSize('the bed'), 3);
  assert.equal(placeSize('the bar counter'), 3);
  assert.equal(placeSize('a booth'), 3);
  assert.equal(placeSize('the doorway'), 3);
  assert.equal(placeSize('the bar'), 2);
  assert.equal(placeSize('the room'), 2);
  assert.equal(placeSize('her house'), 2);
  assert.equal(placeSize('his apartment'), 2);
  assert.equal(placeSize('outside'), 2);
  assert.equal(placeSize('Central Perk'), 1);
  assert.equal(placeSize('Cheers'), 1);
  assert.equal(placeSize('the Great Hall'), 1);
  assert.equal(placeSize('Wayne Manor'), 1);
  assert.equal(placeSize('Gotham'), 0);
  assert.equal(placeSize('Hogwarts grounds'), 0);
  assert.equal(placeSize('Some Unknown Name'), 1);
});

test('smallestFirst: the smallest and vaguest first, then by first time point; a new array', () => {
  const nodes = [
    { id: 'a', name: 'Gotham', idx: [0] },
    { id: 'b', name: 'Central Perk', idx: [1] },
    { id: 'c', name: 'the bed', idx: [5] },
    { id: 'd', name: 'the bar', idx: [2] },
    { id: 'e', name: 'the counter', idx: [0] },
  ];
  const before = nodes.map(n => n.id).join();
  const out = smallestFirst(nodes).map(n => n.id);
  assert.deepEqual(out, ['e', 'c', 'd', 'b', 'a']);
  assert.equal(nodes.map(n => n.id).join(), before, 'input not reordered');
});

test('topLevelStats: counts over canonical location nodes only', () => {
  const g = indexGraph({
    time_points: [
      { id: 'time_point_0001', order: 1, text: 'x' }, { id: 'time_point_0002', order: 2, text: 'y' }, { id: 'time_point_0003', order: 3, text: 'z' },
    ],
    nodes: [
      { id: 'location_central_perk', kind: 'locations', name: 'Central Perk', time_points: ['time_point_0001', 'time_point_0002'] },
      { id: 'location_the_counter', kind: 'locations', name: 'the counter', time_points: ['time_point_0001'] },
      { id: 'location_the_room', kind: 'locations', name: 'the room', time_points: ['time_point_0003'] },
      { id: 'location_ext', kind: 'locations', name: 'EXT.', time_points: ['time_point_0002'] },
      { id: 'location_dup', kind: 'locations', name: 'Central Perk café', time_points: ['time_point_0002'] },
      { id: 'character_joey', kind: 'characters', name: 'Joey', time_points: ['time_point_0001'] },
    ],
    parents: { location_the_counter: ['location_central_perk'], location_the_room: ['character_joey'] },
    semantic: [{ node: 'location_dup', relation: 'same_as', target: 'location_central_perk' }],
  });
  const canon = id => (id === 'location_dup' ? 'location_central_perk' : id);
  assert.deepEqual(topLevelStats(g, canon), {
    locations: 4,        // central perk, the counter, the room, EXT. (the duplicate is not counted)
    top_level: 3,        // central perk, the room (a character parent is not a place), EXT.
    vague_top_level: 1,  // the room (size 2); central perk and EXT. are size 1
    single_tp: 3,        // the counter, the room, EXT.
    heading_only: 1,     // EXT.
  });
});

test('topLevelStats: a parent written on the node (fields.parent) makes a place non-top-level', () => {
  const g = indexGraph({
    time_points: [{ id: 'time_point_0001', order: 1, text: 'x' }],
    nodes: [
      { id: 'location_cheers', kind: 'locations', name: 'Cheers', time_points: ['time_point_0001'] },
      { id: 'location_the_bar', kind: 'locations', name: 'the bar', time_points: ['time_point_0001'], fields: { parent: 'location_cheers' } },
      { id: 'location_the_booth', kind: 'locations', name: 'a booth', time_points: ['time_point_0001'], fields: { parent: '' } },
    ],
    parents: {}, semantic: [],
  });
  const s = topLevelStats(g);
  assert.equal(s.locations, 3);
  assert.equal(s.top_level, 2);       // cheers, the booth (an empty parent is no parent)
  assert.equal(s.vague_top_level, 1); // the booth is furniture (3); cheers is size 1
});

test('topLevelStats: a semantic part_of entry makes a place non-top-level', () => {
  const g = indexGraph({
    time_points: [{ id: 'time_point_0001', order: 1, text: 'x' }],
    nodes: [
      { id: 'location_wayne_manor', kind: 'locations', name: 'Wayne Manor', time_points: ['time_point_0001'] },
      { id: 'location_the_study', kind: 'locations', name: 'the study', time_points: ['time_point_0001'] },
    ],
    parents: {},
    semantic: [{ node: 'location_the_study', relation: 'part_of', target: 'location_wayne_manor' }],
  });
  const s = topLevelStats(g);
  assert.equal(s.locations, 2);
  assert.equal(s.top_level, 1);
  assert.equal(s.vague_top_level, 0);
});
