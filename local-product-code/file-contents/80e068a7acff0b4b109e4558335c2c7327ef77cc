// STATE TWINS (i3 §4.2): a state item carries of_node, differences, time_points, has_media and the identity's full confirmed state set
// (states: id, differences, has_media), so Morpheus Wire can find a twin that already has media. Only confirmed, not-dropped states.
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitStateForm, statesAction } from '../../service/sa/states.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { requiredMedia, linkMedia } from '../../service/sa/media.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const tp = n => `time_point_${String(n).padStart(4, '0')}`;
const media = n => 'media_' + String(n).padStart(32, '0');
const link = n => 'link_' + String(n).padStart(32, '0');

// Julie with four suggested states (wet hair, broken arm, mud, dropped one) in one workspace
async function fixture() {
  const fx = await projectWithTimePoints(4);
  const { store, project_id, user } = fx;
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Julie', time_points: [1, 2, 3, 4].map(tp) }] });
  await createWorkspace(store, { project_id, name: 'Film', output: 'film' });
  await submitStateForm(store, { project_id, entries: [
    { of_node: 'character_julie', differences: 'wet hair', time_points: [tp(2)] },
    { of_node: 'character_julie', differences: 'broken arm', time_points: [tp(3)] },
    { of_node: 'character_julie', differences: 'mud on the coat', time_points: [tp(4)] },
    { of_node: 'character_julie', differences: 'bandaged knee', time_points: [tp(1)] }] });
  const ids = (await store.list('sa_nodes', { project_id, kind: 'state' }, { order: 'id.asc' })).map(n => n.id);
  return { ...fx, user, states: { wet: ids[0], arm: ids[1], mud: ids[2], knee: ids[3] } };
}

const stateItems = async (store, project_id) => (await requiredMedia(store, project_id, 'workspace_film')).filter(i => i.slot === 'cast_state');

test('a state item carries of_node, differences, time_points, has_media and the identity state set', async () => {
  const { store, project_id, user, states } = await fixture();
  await statesAction(store, { project_id, user: user.id, action: 'confirm', states: [states.wet, states.arm] });
  const items = await stateItems(store, project_id);
  assert.deepEqual(items.map(i => i.node), [states.wet, states.arm]);
  assert.deepEqual(items[0], {
    node: states.wet, slot: 'cast_state', kind: 'reference', of_node: 'character_julie', differences: 'wet hair',
    time_points: [tp(2)], has_media: false,
    states: [{ id: states.wet, differences: 'wet hair', has_media: false }, { id: states.arm, differences: 'broken arm', has_media: false }],
  });
});

test('the identity state set holds only confirmed, not-dropped states: suggested and dropped ones are left out', async () => {
  const { store, project_id, user, states } = await fixture();
  await statesAction(store, { project_id, user: user.id, action: 'confirm', states: [states.wet, states.arm, states.knee] });
  await statesAction(store, { project_id, user: user.id, action: 'drop', states: [states.arm] });
  const [first] = await stateItems(store, project_id);
  assert.deepEqual(first.states.map(s => s.id).sort(), [states.knee, states.wet].sort());
  assert.ok(!first.states.some(s => s.id === states.mud), 'a suggested state is not in the set');
  assert.ok(!first.states.some(s => s.id === states.arm), 'a dropped state is not in the set');
});

test('a confirmed state that already has media is not an item but is in the identity state set as a twin with has_media', async () => {
  const { store, project_id, user, states } = await fixture();
  await statesAction(store, { project_id, user: user.id, action: 'confirm', states: [states.wet, states.arm] });
  await linkMedia(store, { project_id, link_id: link(1), node: states.wet, media_id: media(1), role: 'state', workspace_id: 'workspace_film' });
  const items = await stateItems(store, project_id);
  assert.deepEqual(items.map(i => i.node), [states.arm], 'the state with media leaves the wave');
  assert.deepEqual(items[0].states, [
    { id: states.wet, differences: 'wet hair', has_media: true },
    { id: states.arm, differences: 'broken arm', has_media: false }]);
  assert.equal(items[0].has_media, false);
});

test('a reference link on a state counts as its media: the state leaves the wave', async () => {
  const { store, project_id, user, states } = await fixture();
  await statesAction(store, { project_id, user: user.id, action: 'confirm', states: [states.wet] });
  const before = await stateItems(store, project_id);
  assert.equal(before.length, 1);
  assert.equal(before[0].has_media, false);
  await linkMedia(store, { project_id, link_id: link(2), node: states.wet, media_id: media(2), role: 'reference', workspace_id: 'workspace_film' });
  assert.deepEqual(await stateItems(store, project_id), []);
});

test('no state item and no state set when nothing is confirmed', async () => {
  const { store, project_id } = await fixture();
  assert.deepEqual(await stateItems(store, project_id), []);
});

test('a state of another identity is not in this identity state set', async () => {
  const { store, project_id, user, states } = await fixture();
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Marco', time_points: [tp(1)] }] });
  await submitStateForm(store, { project_id, entries: [{ of_node: 'character_marco', differences: 'hat', time_points: [tp(1)] }] });
  const marco = (await store.list('sa_nodes', { project_id, kind: 'state' })).find(n => n.fields?.of_node === 'character_marco');
  await statesAction(store, { project_id, user: user.id, action: 'confirm', states: [states.wet, marco.id] });
  const items = await stateItems(store, project_id);
  const wet = items.find(i => i.node === states.wet);
  assert.deepEqual(wet.states.map(s => s.id), [states.wet]);
});
