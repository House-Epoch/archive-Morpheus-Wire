import test from 'node:test';
import assert from 'node:assert/strict';
import { createStore } from '../../service/sa/store/index.mjs';
import { requiredMedia } from '../../service/sa/media.mjs';
import { foldSameAs } from '../../service/sa/same-as.mjs';
import { locationSlice, graphFields } from '../../service/sa/media-inputs.mjs';
import { itemName } from '../../service/sa/approval-confirmation.mjs';
import { PARENT_DESC } from '../../pregraph/skill/binding.mjs';
import { readFileSync } from 'node:fs';

const same = target => ({ _semantic_relations: [{ relation: 'same_as', target, time_points: [] }] });
const P = 'project_presence', W = 'workspace_main';
const tp = n => 'time_point_000' + n;

test('a vague word that folds into a named place lends it no parent: the word was used somewhere, the place did not move', () => {
  const { nodes } = foldSameAs([
    { id: 'location_diner', kind: 'locations', name: 'THE GOLD DINER', fields: {} },
    { id: 'location_room', kind: 'locations', name: 'room', fields: { parent: 'location_garage', ...same('location_diner') } },
    { id: 'location_garage', kind: 'locations', name: 'used-car garage', fields: {} },
  ], [], []);
  assert.equal(nodes.find(n => n.id === 'location_diner').fields.parent, undefined);
});

test('a named member still lends its parent to the place it folds into', () => {
  const { nodes } = foldSameAs([
    { id: 'location_diner', kind: 'locations', name: 'THE GOLD DINER', fields: {} },
    { id: 'location_gold', kind: 'locations', name: 'Gold Diner', fields: { parent: 'location_town', ...same('location_diner') } },
    { id: 'location_town', kind: 'locations', name: 'Springfield', fields: {} },
  ], [], []);
  assert.equal(nodes.find(n => n.id === 'location_diner').fields.parent, 'location_town');
});

async function seeded() {
  const store = createStore({}, { log: () => {} });
  await store.insert('sa_projects', { id: P, name: 'x' });
  const rows = [
    { id: 'location_diner', kind: 'locations', name: 'THE GOLD DINER', fields: {}, time_points: [tp(1)] },
    { id: 'location_shop', kind: 'locations', name: 'Shop', fields: {}, time_points: [tp(1)] },
    { id: 'character_ann', kind: 'characters', name: 'Ann', fields: {}, time_points: [tp(1)] },
    { id: 'character_husband', kind: 'characters', name: 'Husband', fields: {}, time_points: [tp(1)] },
    { id: 'prop_mug', kind: 'props', name: 'Mug', fields: {}, time_points: [tp(1)] },
    { id: 'prop_rumour', kind: 'props', name: 'Rumour', fields: {}, time_points: [tp(1)] },
  ];
  for (const r of rows) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], ...r });
  await store.insert('sa_time_points', { project_id: P, media: [], dialogue: [], id: tp(1), order: 1, text: 'Ann drinks.', location: 'location_diner', cast: ['character_ann'], props: ['prop_mug'] });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Main', output: 'film', time_points: [tp(1)], media: {} });
  return store;
}

test('a place, person or prop is present where a time point names it; a mention on its own node brings no sheet', async () => {
  const store = await seeded();
  const nodes = new Set((await requiredMedia(store, P, W)).map(i => i.node));
  assert.ok(nodes.has('location_diner'));
  assert.ok(nodes.has('character_ann'));
  assert.ok(nodes.has('prop_mug'));
  assert.ok(!nodes.has('location_shop'), 'a shop only talked about');
  assert.ok(!nodes.has('character_husband'), 'a person only talked about');
  assert.ok(!nodes.has('prop_rumour'), 'a prop only talked about');
});

test('the writer gets what was written about a place and none of the graph\'s own lines', async () => {
  const store = await seeded();
  await store.update('sa_nodes', { project_id: P, id: 'location_diner' }, { fields: { notes: [
    'Chrome stools along a long counter.',
    'unresolved: true (time points: time_point_0001)',
    'graph_note (correction, agent note-1): The room is the diner itself.',
    'mention resolved: "here" -> THE GOLD DINER (location_diner): "in the diner"',
    'Named in the source as a place (Binding Round 1, parent of booth): "the booth"',
    'role: extra (background character at time_point_0001; the text does not show who this is)',
    'parent (Binding Round 1) candidate: garage',
  ].join('\n') } });
  const { slice } = await locationSlice(store, P, 'location_diner');
  assert.equal(slice.layout_notes, 'Chrome stools along a long counter.');
});

test('the parent question: a mention that is a place has no parent, and being outside or near a place is not being inside it', () => {
  const prompt = readFileSync(new URL('../../pregraph/skill/prompts/binding_mentions_locations.md', import.meta.url), 'utf8');
  assert.match(prompt, /refers_to is set, parent is null/);
  assert.match(prompt, /outside, near, down the block/i);
  assert.doesNotMatch(prompt, /before you give up on a parent/);
  assert.match(PARENT_DESC, /inside/);
});

test('a prop gives its confirmed states, in the order its grid item lists them, each with its node', async () => {
  const store = await seeded();
  await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], id: 'state_mug_chipped', kind: 'state', name: 'chipped', fields: { of_node: 'prop_mug', confirmed: true, differences: 'a chip in the rim' }, time_points: [tp(1)] });
  await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], id: 'state_mug_full', kind: 'state', name: 'full', fields: { of_node: 'prop_mug', confirmed: true }, time_points: [tp(1)] });
  await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], id: 'state_mug_guess', kind: 'state', name: 'guess', fields: { of_node: 'prop_mug' }, time_points: [tp(1)] });
  const item = (await requiredMedia(store, P, W)).find(i => i.slot === 'prop_grid');
  const out = await graphFields(store, { project_id: P, node: 'prop_mug' });
  assert.deepEqual(out.state_nodes, item.states);
  assert.deepEqual(out.states, ['a chip in the rim', 'full']);
});

test('an approval card names a frame by its moment when no node has a name', () => {
  assert.equal(itemName({ node: 'time_point_0021', slot: 'board_frame', time_point: 'time_point_0033' }, new Map(), 0), 'Moment 33');
  assert.equal(itemName({ node: 'character_ann', slot: 'cast_turnaround' }, new Map([['character_ann', 'Ann']]), 0), 'Ann');
  assert.equal(itemName({ node: 'x', slot: 'y' }, new Map(), 2), 'Media item 3');
});
