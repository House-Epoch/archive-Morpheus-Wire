import test from 'node:test';
import assert from 'node:assert/strict';
import { storyboardPlan } from '../src/core/tools/execution.js';

const m = c => 'media_' + c.repeat(32);
const links = {
  character_ada: [{ slot: 'cast_turnaround_front', media_id: m('1') }, { slot: 'cast_turnaround_back', media_id: m('2') }, { slot: 'cast_turnaround_icon', media_id: m('3') },
    { slot: 'cast_turnaround_back_head', media_id: m('4') }, { slot: 'cast_turnaround_profile_left', media_id: m('5') }, { slot: 'cast_turnaround_strip', media_id: m('6') },
    { slot: null, role: 'reference', media_id: m('7') }],
  location_bakery: [{ slot: 'location_draft', media_id: m('8') }, { slot: 'location_icon', media_id: m('9') }, { slot: 'location_topdown', media_id: m('a'), is_stale: true }],
  location_oven_room: [{ slot: 'location_icon', media_id: m('b') }],
  prop_tray: [{ slot: 'prop_base', media_id: m('c') }, { slot: 'prop_grid_cell', role: 'icon', media_id: m('d') }],
};
const slotsOf = async node => { const l = links[node] ?? []; return { links: l, slot: s => l.find(x => x.slot === s && !x.is_stale)?.media_id }; };
const bi = { node: 'time_point_0001', style_line: 'Warm film.',
  time_points: [{ time_point: 'time_point_0001', source: 'Ada sets the tray down.', location: 'location_bakery', cast: ['character_ada'], props: ['prop_tray'], action: 'Sets the tray.', dialogue: [] },
    { time_point: 'time_point_0002', source: 'The oven opens.', location: 'location_oven_room', parent_location: 'location_bakery', cast: [], props: [], dialogue: [{ speaker: 'Ada', line: 'Now.' }] }],
  cast: [{ node: 'character_ada', name: 'Ada', billing: 1 }], props: [{ node: 'prop_tray', name: 'tray', connections: 2 }],
  location: { node: 'location_bakery', name: 'the bakery', sublocations: [{ node: 'location_oven_room', connections: 1 }] } };

test('a storyboard plan reads cast sheet crops, the location icon and top-down, sub-location icons and prop cells; the cut plan freezes cells and sidebar', async () => {
  const { compose, dissect } = await storyboardPlan(bi, slotsOf);
  assert.deepEqual(compose.cast[0].images, { front: m('1'), back: m('2'), icon: m('3'), back_of_head: m('4'), rest: [m('5')] }, 'crops only, never the plain portrait');
  assert.deepEqual([compose.location.icon, compose.location.topdown], [m('9'), m('8')], 'a stale final top-down falls back to the draft');
  assert.deepEqual(compose.location.sublocations, [{ node: 'location_oven_room', icon: m('b'), connections: 1 }]);
  assert.equal(compose.props[0].cell, m('d'), 'the prop grid base cell before the base picture');
  assert.equal(compose.time_points[0].source, 'Ada sets the tray down.');
  assert.equal(compose.time_points[1].parent_location, 'location_bakery');
  assert.equal(compose.style_line, 'Warm film.');
  assert.deepEqual(dissect.board.time_points.map(t => t.verbatim), ['Ada sets the tray down.', 'The oven opens.']);
  assert.deepEqual(dissect.board.time_points[1].dialogue, [{ speaker: 'Ada', line: 'Now.' }]);
  assert.deepEqual(dissect.board.cast, [{ node: 'character_ada', front: m('1'), back: m('2'), icon: m('3'), strip: m('6') }]);
  assert.equal(dissect.board.location_topdown, m('8'));
});

test('a cast member with no sheet yet goes in with no crops, so the board is refused as references_missing', async () => {
  const { compose } = await storyboardPlan({ ...bi, cast: [{ node: 'character_new', name: 'New', billing: 1 }] }, slotsOf);
  assert.deepEqual(compose.cast[0].images, {});
});
