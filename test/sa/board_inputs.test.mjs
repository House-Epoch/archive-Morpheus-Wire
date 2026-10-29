import test from 'node:test';
import assert from 'node:assert/strict';
import { createStore } from '../../service/sa/store/index.mjs';
import { boardInputs } from '../../service/sa/media-inputs.mjs';

test('board inputs: the board holding a time point, its cells with verbatim source, the top-level place, cast billed and props counted', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_board_inputs', W = 'workspace_main';
  const tp = n => 'time_point_000' + n;
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_bakery', kind: 'locations', name: 'the bakery', fields: {} },
    { id: 'location_oven_room', kind: 'locations', name: 'the oven room', fields: { parent: 'location_bakery' } },
    { id: 'location_harbour', kind: 'locations', name: 'the harbour', fields: {} },
    { id: 'character_ada', kind: 'characters', name: 'Ada', fields: {} },
    { id: 'character_ravi', kind: 'characters', name: 'Ravi', fields: {} },
    { id: 'prop_tray', kind: 'props', name: 'tray', fields: {} },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], ...n });
  const rows = [
    { id: tp(1), order: 1, text: 'Ada sets the tray down.', location: 'location_bakery', cast: ['character_ada'], props: ['prop_tray'], action: 'Ada sets the tray down.', time_of_day: 'dawn', dialogue: [] },
    { id: tp(2), order: 2, text: 'Ravi opens the oven.', location: 'location_oven_room', cast: ['character_ravi', 'character_ada'], props: [], action: 'Ravi opens the oven.', dialogue: [{ speaker: 'Ravi', line: 'Ready.' }] },
    { id: tp(3), order: 3, text: 'Boats at the harbour.', location: 'location_harbour', cast: ['character_ada'], props: [], action: 'Boats rock.', dialogue: [] },
  ];
  for (const r of rows) await store.insert('sa_time_points', { project_id: P, media: [], ...r });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Main', output: 'film', time_points: rows.map(r => r.id), media: {} });

  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: tp(2) });
  assert.equal(b.node, tp(1), 'the board starts at its first time point');
  assert.equal(b.workspace_offset, 0, 'the first board starts the running order (song offset 0 s)');
  assert.deepEqual(b.time_points.map(t => t.time_point), [tp(1), tp(2)], 'the oven room is inside the bakery: one board; the harbour splits');
  assert.equal(b.time_points[0].source, 'Ada sets the tray down.');
  assert.equal(b.time_points[1].parent_location, 'location_bakery');
  assert.deepEqual(b.time_points[1].dialogue, [{ speaker: 'Ravi', line: 'Ready.' }]);
  assert.equal(b.location.node, 'location_bakery');
  assert.deepEqual(b.location.sublocations, [{ node: 'location_oven_room', connections: 1 }]);
  assert.deepEqual(b.cast.map(c => [c.node, c.billing]), [['character_ada', 1], ['character_ravi', 2]], 'billed by appearances in the workspace');
  assert.deepEqual(b.props, [{ node: 'prop_tray', name: 'tray', connections: 1 }]);
  await assert.rejects(boardInputs(store, { project_id: P, workspace_id: W, time_point: 'time_point_0099' }), /NO_SUCH_TIME_POINT/);
});
