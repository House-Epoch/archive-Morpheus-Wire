// graph_fields for a STATE node (MW jobs.js confirmedState): {state: {node, of_node, confirmed, dropped}} for a state of any
// owner kind (cast identity, location, prop, wardrobe). Owner scoping is unchanged: a foreign owner gets the same 404.
import test from 'node:test';
import assert from 'node:assert/strict';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { createUser } from '../../service/sa/projects.mjs';
import { statesAction } from '../../service/sa/states.mjs';
import { createWorkspace } from '../../service/sa/workspaces.mjs';
import { graphFields, stateFields } from '../../service/sa/media-inputs.mjs';
import { handleInternal } from '../../service/sa/internal.mjs';

const TOKEN = 'state_graph_fields_service_secret';
const tp = n => `time_point_${String(n).padStart(4, '0')}`;

// one node per owner kind, each with one state of its own (the state's fields carry the flags the conversation sets)
async function fixture() {
  const fx = await projectWithTimePoints(4);
  const { store, project_id, user } = fx;
  const put = (id, kind, level, name, fields = {}, extra = {}) =>
    store.insert('sa_nodes', { project_id, id, kind, level, name, version: 1, fields, time_points: [], media: [], description: null, ...extra });
  await put('character_ren', 'characters', 4, 'Ren', { appearance: 'age 34, dark hair' }, { time_points: [tp(1), tp(2)] });
  await put('location_lantern_room', 'locations', 3, 'Lantern room', { interior_exterior: 'interior' }, { time_points: [tp(1)] });
  await put('prop_lamp', 'props', 5, 'Brass lamp', { material: 'brass' }, { time_points: [tp(1)] });
  await put('wardrobe_red_coat', 'wardrobe', 5, 'Red coat', { worn_by: ['character_ren'] }, { time_points: [tp(1)] });
  await put('state_character_ren_1', 'state', 6, 'Ren: wet hair', { of_node: 'character_ren', differences: 'wet hair' }, { time_points: [tp(2)] });
  await put('state_location_lantern_room_1', 'state', 6, 'Lantern room: cracked glass', { of_node: 'location_lantern_room', differences: 'cracked glass' }, { time_points: [tp(1)] });
  await put('state_prop_lamp_1', 'state', 6, 'Brass lamp: dented', { of_node: 'prop_lamp', differences: 'dented', confirmed: true }, { time_points: [tp(1)] });
  await put('state_wardrobe_red_coat_1', 'state', 6, 'Red coat: torn sleeve', { of_node: 'wardrobe_red_coat', differences: 'torn sleeve', dropped: true }, { time_points: [tp(1)] });
  const ws = await createWorkspace(store, { project_id, name: 'Film', output: 'film' });
  return { store, project_id, user, ws };
}

test('a state of each owner kind reads its of_node, confirmed and dropped, and no other slice', async () => {
  const { store, project_id } = await fixture();
  const cases = [
    ['state_character_ren_1', 'character_ren', false, false],
    ['state_location_lantern_room_1', 'location_lantern_room', false, false],
    ['state_prop_lamp_1', 'prop_lamp', true, false],
    ['state_wardrobe_red_coat_1', 'wardrobe_red_coat', false, true],
  ];
  for (const [node, of_node, confirmed, dropped] of cases) {
    const out = await graphFields(store, { project_id, node });
    assert.deepEqual(out.state, { node, of_node, confirmed, dropped }, node);
    assert.equal(out.identity, undefined, `${node}: no identity slice`);
    assert.equal(out.location, undefined, `${node}: no location slice`);
    assert.equal(out.prop_slice, undefined, `${node}: no prop slice`);
    assert.equal(out.contents, undefined, `${node}: no contents`);
  }
});

test('a state read keeps the usual style fields and the story flag', async () => {
  const { store, project_id } = await fixture();
  const out = await graphFields(store, { project_id, node: 'state_character_ren_1' });
  assert.equal(out.project_id, project_id);
  assert.ok('style_line' in out);
  assert.ok('style_ref' in out);
  assert.equal(out.story_confirmed, false);
});

test('stateFields: null for a node that is not a state kind, even when its id reads like one', async () => {
  const { store, project_id } = await fixture();
  assert.equal(await stateFields(store, project_id, 'character_ren'), null);
  assert.equal(await stateFields(store, project_id, 'state_missing_1'), null);
  await assert.rejects(graphFields(store, { project_id, node: 'state_missing_1' }), /NO_SUCH_NODE/);
});

test('the flags follow the conversation: confirm sets confirmed, drop sets dropped and clears confirmed', async () => {
  const { store, project_id, user } = await fixture();
  const read = async () => (await graphFields(store, { project_id, node: 'state_character_ren_1' })).state;
  assert.deepEqual(await read(), { node: 'state_character_ren_1', of_node: 'character_ren', confirmed: false, dropped: false });

  await statesAction(store, { project_id, user: user.id, action: 'confirm', states: ['state_character_ren_1'] });
  assert.equal((await read()).confirmed, true);
  assert.equal((await read()).dropped, false);

  await statesAction(store, { project_id, user: user.id, action: 'drop', states: ['state_character_ren_1'] });
  assert.equal((await read()).confirmed, false);
  assert.equal((await read()).dropped, true);
});

test('POST /internal/graph_fields with a state id: 200 with state, for the owner; a foreign owner and an unknown state get 404', async () => {
  const { store, project_id, user, ws } = await fixture();
  const call = (body, who = user.id) => handleInternal({ store, serviceToken: TOKEN },
    { method: 'POST', path: '/internal/graph_fields', headers: { authorization: 'Bearer ' + TOKEN, 'x-user-id': who }, body: { project_id, ...body } });

  const ok = await call({ workspace_id: ws.id, node: 'state_prop_lamp_1' });
  assert.equal(ok.status, 200);
  assert.deepEqual(ok.body.state, { node: 'state_prop_lamp_1', of_node: 'prop_lamp', confirmed: true, dropped: false });
  assert.equal(ok.body.workspace_id, ws.id);
  assert.ok('style_line' in ok.body);

  assert.equal((await call({ node: 'state_missing_1' })).status, 404);
  const stranger = await createUser(store, { name: 'Stranger' });
  assert.equal((await call({ node: 'state_prop_lamp_1' }, stranger.id)).status, 404, 'another owner gets the same answer as a missing project');
});
