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
  assert.deepEqual([compose.location.icon, compose.location.topdown], [m('9'), undefined], 'a stale final top-down is not replaced by the draft');
  assert.deepEqual(compose.location.sublocations, [{ node: 'location_oven_room', icon: m('b'), connections: 1 }]);
  assert.equal(compose.props[0].cell, m('d'), 'the prop grid base cell before the base picture');
  assert.equal(compose.time_points[0].source, 'Ada sets the tray down.');
  assert.equal(compose.time_points[1].parent_location, 'location_bakery');
  assert.equal(compose.style_line, 'Warm film.');
  assert.deepEqual(dissect.board.time_points.map(t => t.verbatim), ['Ada sets the tray down.', 'The oven opens.']);
  assert.deepEqual(dissect.board.time_points[1].dialogue, [{ speaker: 'Ada', line: 'Now.' }]);
  assert.deepEqual(dissect.board.cast, [{ node: 'character_ada', front: m('1'), back: m('2'), icon: m('3'), strip: m('6') }]);
  assert.equal(dissect.board.location_topdown, undefined);
});

test('a cast member with no sheet yet goes in with no crops, so the board is refused as references_missing', async () => {
  const { compose } = await storyboardPlan({ ...bi, cast: [{ node: 'character_new', name: 'New', billing: 1 }] }, slotsOf);
  assert.deepEqual(compose.cast[0].images, {});
});

const slotsWith = extra => async node => { const l = extra[node] ?? links[node] ?? []; return { links: l, slot: s => l.find(x => x.slot === s && !x.is_stale)?.media_id }; };

test('the top-down is the location_topdown link only: step 3, or step 1 when the person chose to keep it', async () => {
  const kept = slotsWith({ location_bakery: [{ slot: 'location_draft', media_id: m('8') }, { slot: 'location_icon', media_id: m('9') },
    { slot: 'location_topdown', media_id: m('8'), association_meta: { chosen: 'draft' } }] });
  assert.equal((await storyboardPlan(bi, kept)).compose.location.topdown, m('8'));
});

test('states at time T: each entity carries its confirmed states with their time points and pictures', async () => {
  const withStates = { ...bi, cast: [{ ...bi.cast[0], states: [{ node: 'state_ada_apron', time_points: ['time_point_0002'], differences: 'flour apron' }] }],
    location: { ...bi.location, states: [{ node: 'state_bakery_burnt', time_points: ['time_point_0002'] }] },
    props: [{ ...bi.props[0], states: [{ node: 'state_tray_empty', time_points: ['time_point_0002'] }] }] };
  const s = slotsWith({ state_ada_apron: [{ slot: 'cast_state_front', role: 'state', media_id: m('e') }, { slot: 'state_icon', role: 'state', media_id: m('f') }],
    state_bakery_burnt: [{ slot: 'location_state', role: 'state', media_id: m('0') }], state_tray_empty: [{ slot: 'prop_grid_cell', role: 'state', media_id: m('1') }] });
  const { compose } = await storyboardPlan(withStates, s);
  assert.deepEqual(compose.cast[0].states, [{ node: 'state_ada_apron', time_points: ['time_point_0002'], differences: 'flour apron', images: { front: m('e'), icon: m('f') } }]);
  assert.deepEqual(compose.location.states[0].images, { topdown: m('0'), icon: m('9') }, 'a place state keeps the base eye-level icon');
  assert.deepEqual(compose.props[0].states[0].images, { cell: m('1') });
});

test('props and sub-locations with no picture are named as omitted, never dropped silently', async () => {
  const { compose, omitted } = await storyboardPlan({ ...bi, props: [...bi.props, { node: 'prop_bare', name: 'bare', connections: 1 }],
    location: { ...bi.location, sublocations: [...bi.location.sublocations, { node: 'location_cellar', connections: 1 }] } }, slotsOf);
  assert.deepEqual(compose.props.map(p => p.node), ['prop_tray']);
  assert.deepEqual(omitted, [{ node: 'location_cellar', kind: 'sublocation' }, { node: 'prop_bare', kind: 'prop' }]);
});

test('a priced storyboard item freezes its time points, and the item request carries them to the prepare', async () => {
  const { priceSlot, waveItemRequest } = await import('../src/core/execution/waves.js');
  const tps = ['time_point_0001', 'time_point_0002'];
  const item = priceSlot('workspace_main', { node: 'time_point_0001', slot: 'storyboard', kind: 'board', time_point: 'time_point_0001', time_points: tps });
  assert.deepEqual(item.time_points, tps);
  const ctx = { owner: 'user_x', repo: { wave: async () => ({ workspace_id: 'workspace_main', items: [item] }) } };
  assert.deepEqual((await waveItemRequest(ctx, { project_id: 'project_x', wave_id: 'wave_x', item_key: item.key })).time_points, tps);
});

test('a wave item takes the appearance, age, wardrobe and mark of a person from the Story Atom identity answer', async () => {
  const { itemGraph } = await import('../src/core/tools/execution.js');
  const ctx = { owner: 'user_x', storyAtom: { graphFields: async () => ({ style_line: 'Warm film.',
    identity: { node: 'character_ada', character_name: 'Ada', appearance: 'Tall, cropped hair.', age: 'mid-thirties', wardrobe: 'grey coat', notable_mark: null } }) } };
  assert.deepEqual(await itemGraph(ctx, { project_id: 'project_x' }, { workspace_id: 'workspace_main', node: 'character_ada' }),
    { name: 'Ada', appearance: 'Tall, cropped hair.', age: 'mid-thirties', wardrobe: 'grey coat', style_line: 'Warm film.' });
  const numeric = { ...ctx, storyAtom: { graphFields: async () => ({ identity: { character_name: 'Ole', appearance: 'Grey beard.', age: 52, wardrobe: 'apron', notable_mark: 'scar' } }) } };
  const g = await itemGraph(numeric, { project_id: 'project_x' }, { node: 'character_ole' });
  assert.deepEqual([g.age, g.mark], ['52', 'scar']);
});
