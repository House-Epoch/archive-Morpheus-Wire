// PROP GRID (MEDIA_LOCKED §5, §8): a prop is one base (prop_base) and ONE state grid (prop_grid) over the base and every
// confirmed, not-dropped state. Never prop_mode. graph_fields gives a prop its prop_slice (name, description, material, details).
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { submitStateForm, statesAction } from '../../service/sa/states.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { requiredMedia, linkMedia } from '../../service/sa/media.mjs';
import { graphFields } from '../../service/sa/media-inputs.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const tp = n => `time_point_${String(n).padStart(4, '0')}`;
const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');

// Julie (a cast member, for the people strip), a brass lamp and a cart, both on time point 1; one workspace
async function fixture() {
  const fx = await projectWithTimePoints(4);
  const { store, project_id, user } = fx;
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Julie', time_points: [1, 2, 3, 4].map(tp) }] });
  await submitForm(store, { project_id, kind: 'props', entries: [
    { name: 'Brass lamp', time_points: [tp(1)] },
    { name: 'Cart', time_points: [tp(1)] }] });
  await submitTimePointForm(store, { project_id, entries: [1, 2, 3, 4].map(n => ({ time_point: tp(n), cast: ['character_julie'], ...(n === 1 ? { props: ['prop_brass_lamp', 'prop_cart'] } : {}) })) });
  const ws = await createWorkspace(store, { project_id, name: 'Film', output: 'film' });
  const id = async name => (await store.list('sa_nodes', { project_id, kind: 'props' })).find(n => n.name === name).id;
  return { store, project_id, user, ws, lamp: await id('Brass lamp'), cart: await id('Cart') };
}

const items = async (store, project_id, ws) => (await requiredMedia(store, project_id, ws.id)).filter(i => i.node && i.slot?.startsWith('prop'));
const stateIds = async (store, project_id) => (await store.list('sa_nodes', { project_id, kind: 'state' }, { order: 'id.asc' })).map(s => s.id);

// Confirm the states of one prop: each goes to the chosen list
async function confirmStates(store, project_id, user, states) {
  await statesAction(store, { project_id, user: user.id, action: 'confirm', states });
}

test('a prop with no base asks for one prop_base item per prop (route prop_base), and never a prop_mode', async () => {
  const { store, project_id, ws, lamp, cart } = await fixture();
  const got = await items(store, project_id, ws);
  assert.deepEqual(got.map(i => [i.node, i.slot, i.route, i.kind]).sort(), [[cart, 'prop_base', 'prop_base', 'reference'], [lamp, 'prop_base', 'prop_base', 'reference']].sort());
  assert.ok(!got.some(i => i.slot === 'prop_mode'), 'no prop_mode item');
  assert.ok(!got.some(i => i.slot === 'prop_grid'), 'no state, so no grid yet');
});

test('a base image (prop_base slot or the icon role) fills that prop base: no prop_base item for it', async () => {
  const { store, project_id, ws, lamp, cart } = await fixture();
  await linkMedia(store, { project_id, link_id: link(1), node: lamp, media_id: media(1), role: 'reference', slot: 'prop_base' });
  await linkMedia(store, { project_id, link_id: link(2), node: cart, media_id: media(2), role: 'icon' });
  assert.deepEqual(await items(store, project_id, ws), []);
});

test('confirmed states of a prop: ONE prop_grid item with the ordered states and N, route prop_grid, base is cell 1', async () => {
  const { store, project_id, user, ws, lamp } = await fixture();
  await linkMedia(store, { project_id, link_id: link(1), node: lamp, media_id: media(1), role: 'reference', slot: 'prop_base' });
  await submitStateForm(store, { project_id, entries: [
    { of_node: lamp, differences: 'cracked glass', time_points: [tp(2)] },
    { of_node: lamp, differences: 'lit', time_points: [tp(3)] }] });
  const [a, b] = await stateIds(store, project_id);
  await confirmStates(store, project_id, user, [a, b]);
  const grids = (await items(store, project_id, ws)).filter(i => i.slot === 'prop_grid');
  assert.equal(grids.length, 1);
  assert.deepEqual(grids[0], { node: lamp, slot: 'prop_grid', kind: 'reference', route: 'prop_grid', states: [a, b], n: 2 });
});

test('a state the person has not confirmed, and a dropped one, are not in the grid', async () => {
  const { store, project_id, user, ws, lamp } = await fixture();
  await linkMedia(store, { project_id, link_id: link(1), node: lamp, media_id: media(1), role: 'reference', slot: 'prop_base' });
  await submitStateForm(store, { project_id, entries: [
    { of_node: lamp, differences: 'cracked glass', time_points: [tp(2)] },
    { of_node: lamp, differences: 'lit', time_points: [tp(3)] },
    { of_node: lamp, differences: 'dented', time_points: [tp(4)] }] });
  const [kept, dropped] = await stateIds(store, project_id);
  await confirmStates(store, project_id, user, [kept, dropped]);
  await statesAction(store, { project_id, user: user.id, action: 'drop', states: [dropped] });
  const grid = (await items(store, project_id, ws)).find(i => i.slot === 'prop_grid');
  assert.deepEqual(grid.states, [kept]);
  assert.equal(grid.n, 1);
});

test('no confirmed state: no grid item, even though a suggested state exists', async () => {
  const { store, project_id, ws, lamp } = await fixture();
  await linkMedia(store, { project_id, link_id: link(1), node: lamp, media_id: media(1), role: 'reference', slot: 'prop_base' });
  await submitStateForm(store, { project_id, entries: [{ of_node: lamp, differences: 'lit', time_points: [tp(3)] }] });
  assert.deepEqual((await items(store, project_id, ws)).filter(i => i.node === lamp), []);
});

test('the grid is required only while a confirmed state has no cell image; a state with its cell image is filled', async () => {
  const { store, project_id, user, ws, lamp } = await fixture();
  await linkMedia(store, { project_id, link_id: link(1), node: lamp, media_id: media(1), role: 'reference', slot: 'prop_base' });
  await submitStateForm(store, { project_id, entries: [
    { of_node: lamp, differences: 'cracked glass', time_points: [tp(2)] },
    { of_node: lamp, differences: 'lit', time_points: [tp(3)] }] });
  const [a, b] = await stateIds(store, project_id);
  await confirmStates(store, project_id, user, [a, b]);
  assert.equal((await items(store, project_id, ws)).filter(i => i.slot === 'prop_grid').length, 1);
  await linkMedia(store, { project_id, link_id: link(2), node: a, media_id: media(2), role: 'state', slot: 'prop_grid' });
  assert.equal((await items(store, project_id, ws)).filter(i => i.slot === 'prop_grid').length, 1, 'b still has no cell image');
  await linkMedia(store, { project_id, link_id: link(3), node: b, media_id: media(3), role: 'state', slot: 'prop_grid' });
  assert.deepEqual((await items(store, project_id, ws)).filter(i => i.slot === 'prop_grid'), [], 'every confirmed state has its cell image');
});

test('one grid per prop: two props with confirmed states each get their own prop_grid item', async () => {
  const { store, project_id, user, ws, lamp, cart } = await fixture();
  await submitStateForm(store, { project_id, entries: [
    { of_node: lamp, differences: 'lit', time_points: [tp(2)] },
    { of_node: cart, differences: 'tipped over', time_points: [tp(1)] }] });
  const [l, c] = await stateIds(store, project_id);
  await confirmStates(store, project_id, user, [l, c]);
  const grids = (await items(store, project_id, ws)).filter(i => i.slot === 'prop_grid');
  assert.deepEqual(grids.map(g => [g.node, g.states, g.n]).sort(), [[lamp, [l], 1], [cart, [c], 1]].sort());
});

test('a cast state still queues cast_state and a prop state never queues as prop_mode', async () => {
  const { store, project_id, user, ws, lamp } = await fixture();
  await submitStateForm(store, { project_id, entries: [
    { of_node: 'character_julie', differences: 'wet hair', time_points: [tp(2)] },
    { of_node: lamp, differences: 'lit', time_points: [tp(3)] }] });
  await confirmStates(store, project_id, user, await stateIds(store, project_id));
  const all = await requiredMedia(store, project_id, ws.id);
  assert.equal(all.filter(i => i.slot === 'cast_state').length, 1);
  assert.ok(!all.some(i => i.slot === 'prop_mode'));
});

test('graph_fields for a prop: prop_slice {name, description, material, details}, people stripped, owner never read', async () => {
  const { store, project_id, lamp } = await fixture();
  await store.update('sa_nodes', { project_id, id: lamp }, {
    description: 'Julie keeps it by the door. A tall brass lamp with a glass shade.',
    fields: { appearance: 'tarnished brass, lit from inside. Julie polishes it.', material: 'brass' } });
  const out = await graphFields(store, { project_id, node: lamp });
  assert.deepEqual(out.prop_slice, {
    name: 'Brass lamp',
    description: 'A tall brass lamp with a glass shade.',
    material: 'brass',
    details: 'tarnished brass, lit from inside.',
  });
  assert.equal(out.identity, undefined);
  assert.equal(out.location, undefined);
});

test('graph_fields for a prop with no description, material or appearance: the nulls come through, the style is still read', async () => {
  const { store, project_id, ws, cart } = await fixture();
  const out = await graphFields(store, { project_id, workspace_id: ws.id, node: cart });
  assert.deepEqual(out.prop_slice, { name: 'Cart', description: null, material: null, details: null });
  assert.equal(out.project_id, project_id);
  assert.ok('style_line' in out);
});

test('graph_fields: a node that is no location, cast or prop is still NO_SUCH_NODE', async () => {
  const { store, project_id } = await fixture();
  await assert.rejects(graphFields(store, { project_id, node: 'prop_missing' }), /NO_SUCH_NODE/);
});
