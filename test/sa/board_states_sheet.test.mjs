import test from 'node:test';
import assert from 'node:assert/strict';
import { createStore } from '../../service/sa/store/index.mjs';
import { boardInputs } from '../../service/sa/media-inputs.mjs';
import { requiredMedia } from '../../service/sa/media.mjs';

const P = 'project_board_states', W = 'workspace_main';
const tp = n => 'time_point_000' + n;
async function seed(extraNodes = [], alsoCast = []) {
  const store = createStore({}, { log: () => {} });
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_yard', kind: 'locations', name: 'the yard', fields: {} },
    { id: 'character_ivo', kind: 'characters', name: 'Ivo', fields: {} },
    { id: 'wardrobe_coat', kind: 'wardrobe', name: 'coat', fields: { worn_by: ['character_ivo'] } },
    { id: 'prop_cart', kind: 'props', name: 'cart', fields: {} },
    { id: 'state_ivo_wet', kind: 'state', name: 'wet', fields: { of_node: 'character_ivo', confirmed: true, differences: 'soaked hair' }, time_points: [tp(2)] },
    { id: 'state_coat_torn', kind: 'state', name: 'torn', fields: { of_node: 'wardrobe_coat', confirmed: true }, time_points: [tp(1), tp(9)] },
    { id: 'state_cart_broken', kind: 'state', name: 'broken', fields: { of_node: 'prop_cart', confirmed: true }, time_points: [tp(2)] },
    { id: 'state_yard_flooded', kind: 'state', name: 'flooded', fields: { of_node: 'location_yard', confirmed: true }, time_points: [tp(2)] },
    { id: 'state_ivo_dropped', kind: 'state', name: 'dropped', fields: { of_node: 'character_ivo', confirmed: true, dropped: true }, time_points: [tp(1)] },
    { id: 'state_ivo_suggested', kind: 'state', name: 'suggested', fields: { of_node: 'character_ivo' }, time_points: [tp(1)] },
    ...extraNodes,
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], time_points: [], ...n });
  const rows = [
    { id: tp(1), order: 1, text: 'Ivo pushes the cart.', location: 'location_yard', cast: ['character_ivo', ...alsoCast], props: ['prop_cart'] },
    { id: tp(2), order: 2, text: 'Rain.', location: 'location_yard', cast: ['character_ivo'], props: ['prop_cart'] },
  ];
  for (const r of rows) await store.insert('sa_time_points', { project_id: P, media: [], dialogue: [], ...r });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Main', output: 'film', time_points: rows.map(r => r.id), media: {} });
  return store;
}

test('board inputs carry each entity\'s confirmed states pinned inside the board; a cast member gets its wardrobe\'s states', async () => {
  const b = await boardInputs(await seed(), { project_id: P, workspace_id: W, time_point: tp(1) });
  assert.deepEqual(b.cast[0].states, [
    { node: 'state_coat_torn', time_points: [tp(1)], differences: null },
    { node: 'state_ivo_wet', time_points: [tp(2)], differences: 'soaked hair' },
  ], 'dropped and unconfirmed states never go in; time points outside the board are cut');
  assert.deepEqual(b.props[0].states.map(s => s.node), ['state_cart_broken']);
  assert.deepEqual(b.location.states.map(s => s.node), ['state_yard_flooded']);
});

test('a character is done by a whole sheet the person linked (role sheet, or a reference marked as a turnaround), never a crop alone or a portrait', async () => {
  const ref = (slot, label) => ({ link_id: 'l_' + (slot ?? label ?? 'x'), media_id: 'media_' + 'a'.repeat(32), role: 'reference', slot, ...(label ? { label } : {}) });
  const need = async media => (await requiredMedia(await seed([{ id: 'character_nia', kind: 'characters', name: 'Nia', fields: {}, time_points: [tp(1)], media }], ['character_nia']), P, W))
    .some(i => i.node === 'character_nia' && i.slot === 'cast_turnaround');
  assert.equal(await need([ref(null, 'portrait')]), true);
  assert.equal(await need([ref('cast_turnaround_back')]), true, 'a back crop is not the sheet');
  assert.equal(await need([ref('cast_turnaround')]), false);
  assert.equal(await need([ref(null, 'Nia turnaround')]), false);
  assert.equal(await need([{ ...ref(null), role: 'sheet' }]), false);
});

test('a cast identity\'s age said only in words reads back as written; a stated number still wins', async () => {
  const { graphFields } = await import('../../service/sa/media-inputs.mjs');
  const store = await seed([
    { id: 'character_ena', kind: 'characters', name: 'Ena', fields: { appearance: 'A tall woman in her mid-thirties with cropped hair.' } },
    { id: 'character_ole', kind: 'characters', name: 'Ole', fields: { appearance: 'A 52-year-old man with a grey beard.' } },
  ]);
  assert.equal((await graphFields(store, { project_id: P, node: 'character_ena' })).identity.age, 'mid-thirties');
  assert.equal((await graphFields(store, { project_id: P, node: 'character_ole' })).identity.age, 52);
  assert.equal((await graphFields(store, { project_id: P, node: 'character_ivo' })).identity.age, null);
});

test('the sheet field: filled when the front piece lands (also when an old link is handed again with its slot), a skip is kept and needs no sheet, the board carries it', async () => {
  const { linkMedia } = await import('../../service/sa/media.mjs');
  const store = await seed([{ id: 'character_nia', kind: 'characters', name: 'Nia', fields: {}, time_points: [tp(1)], media: [] },
    { id: 'character_oto', kind: 'characters', name: 'Oto', fields: { sheet: 'skip' }, time_points: [tp(1)], media: [] }], ['character_nia', 'character_oto']);
  const m = c => 'media_' + c.repeat(32);
  const node = async id => store.get('sa_nodes', { project_id: P, id });
  await linkMedia(store, { project_id: P, link_id: 'link_' + 'a'.repeat(32), node: 'character_ivo', media_id: m('a'), role: 'reference', workspace_id: W });
  assert.equal((await node('character_ivo')).fields.sheet, undefined, 'a link with no slot fills nothing');
  await linkMedia(store, { project_id: P, link_id: 'link_' + 'a'.repeat(32), node: 'character_ivo', media_id: m('a'), role: 'reference', workspace_id: W, slot: 'cast_turnaround_front' });
  assert.equal((await node('character_ivo')).fields.sheet, m('a'), 'the same link handed again with its slot fills the sheet');
  await linkMedia(store, { project_id: P, link_id: 'link_' + 'b'.repeat(32), node: 'character_oto', media_id: m('b'), role: 'reference', workspace_id: W, slot: 'cast_turnaround_front' });
  assert.equal((await node('character_oto')).fields.sheet, 'skip', 'the person\'s skip is kept');
  const need = (await requiredMedia(store, P, W)).filter(i => i.slot === 'cast_turnaround').map(i => i.node).sort();
  assert.deepEqual(need, ['character_nia'], 'filled and skipped are done; empty is not');
  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: tp(1) });
  assert.deepEqual(b.cast.map(c => [c.node, c.sheet]).sort(), [['character_ivo', m('a')], ['character_nia', null], ['character_oto', 'skip']]);
});

test('identity = image: a cast member with a linked reference portrait resolves appearance, age and wardrobe from the image identity when unset', async () => {
  const { graphFields } = await import('../../service/sa/media-inputs.mjs');
  const store = await seed([
    { id: 'character_lin', kind: 'characters', name: 'Lin', fields: {}, media: [{ link_id: 'l_lin', media_id: 'media_' + 'b'.repeat(32), role: 'reference', slot: 'exploration_base' }] },
  ]);
  const id = (await graphFields(store, { project_id: P, node: 'character_lin' })).identity;
  assert.equal(id.character_name, 'Lin');
  assert.equal(id.appearance, 'as shown in the reference portrait');
  assert.equal(id.age, 'as shown in the reference portrait');
  assert.equal(id.wardrobe, 'as shown in the reference portrait');
});

test('Nik 2026-10-30: one cast_turnaround per base identity (an age variant gets none), no wardrobe or sub-location item; parent location and props unchanged', async () => {
  const store = await seed([
    { id: 'character_ivo_older', kind: 'characters', name: 'Ivo older', fields: { identity_of: 'character_ivo' }, time_points: [tp(2)] },
    { id: 'location_yard_shed', kind: 'locations', name: 'the shed', fields: { parent: 'location_yard' }, time_points: [tp(1)] },
    { id: 'wardrobe_scarf', kind: 'wardrobe', name: 'scarf', fields: { worn_by: ['character_ivo'] }, time_points: [tp(1)] },
  ]);
  const own = async ws => (await requiredMedia(store, P, ws)).filter(i => i.kind === 'reference' && !i.node.startsWith('state_')).map(i => `${i.node} ${i.slot}`).sort();
  assert.deepEqual(await own(W), [
    'character_ivo cast_turnaround',
    'location_yard location_draft', 'location_yard location_final', 'location_yard location_icon',
    'prop_cart prop_base', 'prop_cart prop_grid',
  ], 'the age variant, both wardrobe nodes and the sub-location (rooms reuse their parent\'s pictures) get no item; the three location slots and prop grid stay');
  assert.ok(!(await requiredMedia(store, P, W)).some(i => i.route === 'identity_variant'));
  // a workspace where only the age variant appears still asks for the identity's one sheet, on the base
  await store.insert('sa_time_points', { project_id: P, id: tp(3), order: 3, text: 'Years later.', location: null, cast: ['character_ivo_older'], props: [], media: [], dialogue: [] });
  await store.insert('sa_workspaces', { project_id: P, id: 'workspace_later', name: 'Later', output: 'film', time_points: [tp(3)], media: {} });
  assert.deepEqual(await own('workspace_later'), ['character_ivo cast_turnaround']);
});

test('Nik 2026-10-30 + WP1: one sheet per person; Chou same_as Madame Chou (stored) gives one cast_turnaround, for Madame Chou; a born_from edge alone no longer folds', async () => {
  const sheet = { link_id: 'l_chou_front', media_id: 'media_' + 'c'.repeat(32), role: 'reference', slot: 'cast_turnaround_front' };
  const store = await seed([
    { id: 'character_madame_chou', kind: 'characters', name: 'Madame Chou', fields: {} },
    { id: 'character_chou', kind: 'characters', name: 'Chou', fields: {}, time_points: [tp(1)] },
  ], ['character_chou']);
  const cast = async () => (await requiredMedia(store, P, W)).filter(i => i.slot === 'cast_turnaround').map(i => i.node).sort();
  // a legacy character-to-character born_from edge is not an identity: two people, two sheets asked (only Chou is on the workspace)
  await store.insert('sa_edges', { project_id: P, child_id: 'character_chou', parent_id: 'character_madame_chou', parent_kind: 'characters', relation: 'born_from', status: 'resolved' });
  assert.deepEqual(await cast(), ['character_chou', 'character_ivo'], 'born_from between two characters is not read as one person');
  // the stored same_as makes them one person: the alias on the workspace brings its canonical, which asks for the one sheet
  const chou = await store.get('sa_nodes', { project_id: P, id: 'character_chou' });
  await store.update('sa_nodes', { project_id: P, id: 'character_chou' }, { fields: { ...chou.fields, _semantic_relations: [{ relation: 'same_as', target: 'character_madame_chou', time_points: [tp(1)], basis: 'agent' }] } });
  assert.deepEqual(await cast(), ['character_ivo', 'character_madame_chou'], 'the alias asks for nothing; its canonical asks once');
  // the group shares its media: a sheet on the alias is the person's sheet
  await store.update('sa_nodes', { project_id: P, id: 'character_chou' }, { media: [sheet] });
  assert.deepEqual(await cast(), ['character_ivo'], 'one sheet per person, wherever in the same_as group it is linked');
});

test('every outfit, the main one included, gets a wardrobe item; sublocation when room_matters is true, and referenced_cast exclusion', async () => {
  const { graphFields } = await import('../../service/sa/media-inputs.mjs');
  const store = await seed([
    { id: 'wardrobe_main', kind: 'wardrobe', name: 'work coat', fields: { worn_by: ['character_ivo'], appearance: 'brown canvas coat' }, time_points: [tp(1), tp(2)] },
    { id: 'wardrobe_gala', kind: 'wardrobe', name: 'gala suit', fields: { worn_by: ['character_ivo'], appearance: 'black velvet suit' }, time_points: [tp(2)] },
    { id: 'location_inner_room', kind: 'locations', name: 'inner study', fields: { parent: 'location_yard', room_matters: true, appearance: 'candlelit study' }, time_points: [tp(1)] },
    { id: 'character_offscreen', kind: 'characters', name: 'Offscreen Boss', fields: {}, time_points: [tp(1)] },
    { id: 'information_scene_staging_time_point_0001', kind: 'information', name: 'scene staging', fields: {
      staging: { [tp(1)]: { visible_cast: [{ id: 'character_ivo' }], referenced_cast: ['character_offscreen'] } },
    }, time_points: [tp(1)] },
  ]);
  await store.update('sa_time_points', { project_id: P, id: tp(2) }, { location: 'location_inner_room' });
  const req = await requiredMedia(store, P, W);
  assert.ok(!req.some(i => i.node === 'character_offscreen'), 'referenced_cast off-camera character is excluded from required media');
  assert.ok(req.some(i => i.node === 'wardrobe_main' && i.slot === 'wardrobe' && i.route === 'wardrobe' && i.parent === 'character_ivo'),
    'Nik 2026-11-06: the main outfit worn on the turnaround sheet gets its own wardrobe state reference too, parented on its wearer');
  assert.ok(req.some(i => i.node === 'wardrobe_gala' && i.slot === 'wardrobe' && i.route === 'wardrobe' && i.parent === 'character_ivo'), 'secondary outfit with appearance gets a wardrobe route item');
  assert.ok(['location_draft', 'location_icon', 'location_final'].every(slot => req.some(i => i.node === 'location_inner_room' && i.slot === slot)), 'room with room_matters: true gets a sublocation route item');

  const wf = await graphFields(store, { project_id: P, node: 'wardrobe_gala' });
  assert.equal(wf.wardrobe_slice.name, 'gala suit');
  assert.equal(wf.wardrobe_slice.appearance, 'black velvet suit');
  assert.equal(wf.identity.character_name, 'Ivo');
  assert.equal(wf.identity.wardrobe, 'gala suit: black velvet suit');
});

test('Nik 2026-11-06: board inputs carry the active outfit\'s state reference per person per time point; a linked outfit asks for nothing more', async () => {
  const link = (id, ch) => ({ link_id: 'l_' + id, media_id: 'media_' + ch.repeat(32), role: 'reference', slot: 'wardrobe' });
  const store = await seed([
    { id: 'wardrobe_work', kind: 'wardrobe', name: 'Ivo: work', fields: { worn_by: ['character_ivo'], appearance: 'grey overalls', cause: 'work day' }, time_points: [tp(1)], media: [link('work', 'a')] },
    { id: 'wardrobe_rain', kind: 'wardrobe', name: 'Ivo: rain', fields: { worn_by: ['character_ivo'], appearance: 'yellow slicker', cause: 'rain starts' }, time_points: [tp(2)], media: [link('rain', 'b')] },
  ]);
  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: tp(1) });
  const ivo = b.cast.find(c => c.node === 'character_ivo');
  assert.deepEqual(ivo.outfits.map(o => [o.node, o.time_points, o.media_id]), [
    ['wardrobe_work', [tp(1)], 'media_' + 'a'.repeat(32)],
    ['wardrobe_rain', [tp(2)], 'media_' + 'b'.repeat(32)],
  ], 'each time point of the board names the outfit worn there and that outfit\'s own picture');
  const req = await requiredMedia(store, P, W);
  assert.ok(!req.some(i => ['wardrobe_work', 'wardrobe_rain'].includes(i.node)), 'both outfits are pictured, the main one included, so no wardrobe item is left');
});
