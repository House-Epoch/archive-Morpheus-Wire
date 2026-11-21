// CONFIRM STATES (B2 / F8 / F10 / C2): only a state the person chose is required media; an age variant is an edit of its base
// identity; the conversation tool story_atom_states is the only way to confirm, swap, add or drop a state.
import test from 'node:test';
import assert from 'node:assert/strict';
import { submitForm } from '../../service/sa/forms.mjs';
import { submitTimePointForm } from '../../service/sa/time_points.mjs';
import { submitStateForm, statesAction, stateConfirmed } from '../../service/sa/states.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { requiredMedia } from '../../service/sa/media.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';

const tp = n => `time_point_${String(n).padStart(4, '0')}`;

async function julie() {
  const fx = await projectWithTimePoints(4);
  const { store, project_id } = fx;
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Julie', time_points: [1, 2, 3, 4].map(tp) }] });
  await submitTimePointForm(store, { project_id, entries: [1, 2, 3, 4].map(n => ({ time_point: tp(n), cast: ['character_julie'] })) });
  await createWorkspace(store, { project_id, name: 'Film', output: 'film' });
  return fx;
}

const stateNodes = async (store, project_id) => (await store.list('sa_nodes', { project_id, kind: 'state' }, { order: 'id.asc' }));
const stateItems = async (store, project_id) => (await requiredMedia(store, project_id, 'workspace_film')).filter(i => i.slot === 'cast_state');

test('a suggested state is not required media: the person has not chosen it', async () => {
  const { store, project_id } = await julie();
  await submitStateForm(store, { project_id, entries: [{ of_node: 'character_julie', differences: 'wet hair', time_points: [tp(2)] }] });
  const [s] = await stateNodes(store, project_id);
  assert.equal(stateConfirmed(s), false);
  assert.deepEqual(await stateItems(store, project_id), []);
});

test('the STATE FORM cannot confirm a state: a confirmed key from the job loop stays text in notes', async () => {
  const { store, project_id } = await julie();
  await submitStateForm(store, { project_id, entries: [{ of_node: 'character_julie', differences: 'wet hair', time_points: [tp(2)], confirmed: true }] });
  const [s] = await stateNodes(store, project_id);
  assert.equal(stateConfirmed(s), false);
  assert.equal(s.fields.confirmed, undefined);
  assert.match(s.fields.notes, /confirmed/);
  assert.deepEqual(await stateItems(store, project_id), []);
});

test('a confirmed state is required; a dropped state never is; a dropped state stays as history', async () => {
  const { store, project_id, user } = await julie();
  const ctx = { store };
  await submitStateForm(store, { project_id, entries: [
    { of_node: 'character_julie', differences: 'wet hair', time_points: [tp(2)] },
    { of_node: 'character_julie', differences: 'broken arm', time_points: [tp(3)] }] });
  const [wet, arm] = (await stateNodes(store, project_id)).map(n => n.id);
  await statesAction(store, { project_id, user: user.id, action: 'confirm', states: [wet, arm] });
  assert.deepEqual((await stateItems(store, project_id)).map(i => [i.node, i.kind]), [[wet, 'reference'], [arm, 'reference']]);
  await statesAction(store, { project_id, user: user.id, action: 'drop', states: [wet] });
  assert.deepEqual((await stateItems(store, project_id)).map(i => i.node), [arm]);
  const dropped = await store.get('sa_nodes', { project_id, id: wet });
  assert.deepEqual([dropped.fields.dropped, dropped.fields.confirmed, dropped.fields.differences], [true, false, 'wet hair']);
  // a dropped state can be chosen again through swap, which confirms it
  await callTool(ctx, user.id, 'story_atom_states', { project_id, action: 'swap', state: wet, differences: 'wet hair, rain coat' });
  assert.deepEqual((await stateItems(store, project_id)).map(i => i.node).sort(), [arm, wet].sort());
});

test('Nik 2026-10-30: an age variant identity gets no sheet of its own; its base identity keeps its one ordinary sheet', async () => {
  const { store, project_id } = await julie();
  await submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Julie Older', identity_of: 'character_julie', time_points: [tp(4)] }] });
  const older = (await store.list('sa_nodes', { project_id, kind: 'characters' })).find(n => n.fields?.identity_of === 'character_julie');
  assert.ok(older, 'age variant node exists');
  const items = await requiredMedia(store, project_id, 'workspace_film');
  assert.deepEqual(items.filter(i => i.node === older.id), []);
  assert.deepEqual(items.filter(i => i.node === 'character_julie'), [{ node: 'character_julie', slot: 'cast_turnaround', kind: 'reference' }]);   // the base identity is an ordinary sheet
});

test('story_atom_states round trip: list, add, confirm, swap, drop, read back, and refuse unknown ids', async () => {
  const { store, project_id, user } = await julie();
  const ctx = { store };
  const call = a => callTool(ctx, user.id, 'story_atom_states', { project_id, ...a });
  await submitStateForm(store, { project_id, entries: [{ of_node: 'character_julie', differences: 'wet hair', time_points: [tp(2)] }] });

  let r = await call({ action: 'list' });
  assert.equal(r.casts.length, 1);
  assert.equal(r.casts[0].name, 'Julie');
  const suggested = r.casts[0].states[0].state;
  assert.deepEqual(r.casts[0].states.map(s => s.status), ['suggested']);

  r = await call({ action: 'add', of_node: 'character_julie', differences: 'a torn coat', time_points: [tp(3)] });
  const added = r.changed[0].state;
  assert.equal(r.changed[0].status, 'confirmed');
  assert.notEqual(added, suggested);

  r = await call({ action: 'confirm', states: [suggested] });
  assert.deepEqual(r.casts[0].states.map(s => s.status), ['confirmed', 'confirmed']);

  r = await call({ action: 'swap', state: added, differences: 'a torn coat and a black eye' });
  assert.equal(r.changed[0].state, added);
  assert.equal((await store.get('sa_nodes', { project_id, id: added })).fields.differences, 'a torn coat and a black eye');

  r = await call({ action: 'drop', states: [suggested] });
  assert.deepEqual(r.casts[0].states.map(s => [s.state, s.status]), [[suggested, 'dropped'], [added, 'confirmed']]);
  assert.deepEqual((await stateItems(store, project_id)).map(i => i.node), [added]);

  await assert.rejects(call({ action: 'confirm', states: ['state_character_julie_99'] }), /NO_SUCH_STATE/);
  await assert.rejects(call({ action: 'add', of_node: 'character_missing', differences: 'x', time_points: [tp(1)] }), /NO_BASE_NODE/);
  await assert.rejects(call({ action: 'add', of_node: 'character_julie', differences: '  ', time_points: [tp(1)] }), /MISSING_DIFFERENCES/);
  await assert.rejects(call({ action: 'nudge' }), /UNKNOWN_ACTION/);
  await assert.rejects(callTool(ctx, 'user_someone_else', 'story_atom_states', { project_id, action: 'list' }), /NO_SUCH_PROJECT/);
});
