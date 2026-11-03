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
  assert.equal(b.time_points[1].sublocation_name, 'the oven room');
  assert.deepEqual(b.time_points[1].dialogue, [{ speaker: 'Ravi', line: 'Ready.' }]);
  assert.equal(b.location.node, 'location_bakery');
  assert.deepEqual(b.location.sublocations, [{ node: 'location_oven_room', connections: 1 }]);
  assert.deepEqual(b.cast.map(c => [c.node, c.billing]), [['character_ada', 1], ['character_ravi', 2]], 'billed by appearances in the workspace');
  assert.deepEqual(b.props.map(({ node, name, connections }) => ({ node, name, connections })), [{ node: 'prop_tray', name: 'tray', connections: 1 }]);
  await assert.rejects(boardInputs(store, { project_id: P, workspace_id: W, time_point: 'time_point_0099' }), /NO_SUCH_TIME_POINT/);
});

test('board inputs: 3-beat context radius (stopping at location boundary), skipped time points, split dialogue join, delivery, and cut_from/cut_to', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_radius', W = 'workspace_trailer';
  await store.insert('sa_projects', { id: P, name: 'x' });
  for (const n of [
    { id: 'location_street', kind: 'locations', name: 'Street', fields: {} },
    { id: 'location_diner', kind: 'locations', name: 'Diner', fields: {} },
    { id: 'location_alley', kind: 'locations', name: 'Alley', fields: {} },
    { id: 'character_julie_miller', kind: 'characters', name: 'Julie Miller', fields: { sheet: 'media_' + '1'.repeat(32) } },
    { id: 'character_julie', kind: 'characters', name: 'Julie', fields: {} },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], ...n });
  const allTps = [
    { id: 'time_point_0071', order: 71, text: 'Street outside.', location: 'location_street', cast: ['character_julie'], props: [], action: 'Julie walks down the street.', dialogue: [] },
    { id: 'time_point_0072', order: 72, text: 'Julie enters the diner.', location: 'location_diner', cast: ['character_julie'], props: [], action: 'Julie enters the diner.', dialogue: [] },
    { id: 'time_point_0073', order: 73, text: 'Julie sits at the counter.', location: 'location_diner', cast: ['character_julie'], props: [], action: 'Julie sits at the counter.', dialogue: [{ speaker: 'Julie (V.O.)', line: 'I remember the rain,' }] },
    { id: 'time_point_0074', order: 74, text: 'and the neon sign.', location: 'location_diner', cast: ['character_julie_miller'], props: [], action: 'Julie looks at the window.', dialogue: [{ speaker: 'Julie (V.O.)', line: 'and the neon sign.' }] },
    { id: 'time_point_0075', order: 75, text: 'Julie stirs her coffee.', location: 'location_diner', cast: ['character_julie'], props: [], action: 'Julie stirs her coffee.', dialogue: [] },
    { id: 'time_point_0076', order: 76, text: 'Julie stands up.', location: 'location_diner', cast: ['character_julie'], props: [], action: 'Julie stands up.', dialogue: [{ speaker: 'Waiter (O.S.)', line: 'Check, please.' }] },
    { id: 'time_point_0077', order: 77, text: 'Julie walks toward the door.', location: 'location_diner', cast: ['character_julie'], props: [], action: 'Julie walks toward the door.', dialogue: [] },
    { id: 'time_point_0078', order: 78, text: 'Alley outside.', location: 'location_alley', cast: ['character_julie'], props: [], action: 'Julie steps into the alley.', dialogue: [] },
  ];
  for (const r of allTps) await store.insert('sa_time_points', { project_id: P, media: [], ...r });
  // Trailer selects 0071 (street), then 0074 and 0076 (diner, skipping 0072, 0073, 0075, 0077), then 0078 (alley).
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Trailer', output: 'film', time_points: ['time_point_0071', 'time_point_0074', 'time_point_0076', 'time_point_0078'], media: {} });

  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: 'time_point_0074' });
  assert.deepEqual(b.cast.map(c => c.node), ['character_julie_miller'], 'character_julie folded into character_julie_miller');
  assert.deepEqual(b.cast[0].same_as_members, ['character_julie']);
  // Context before 0074: stops at location_street (0071), so only 0072 and 0073 are included
  assert.deepEqual(b.context_before.map(c => c.time_point), ['time_point_0072', 'time_point_0073']);
  // Split sentence across 0073 -> 0074 joined into full_line
  assert.equal(b.time_points[0].dialogue[0].delivery, 'voiceover');
  assert.equal(b.time_points[0].dialogue[0].full_line, 'I remember the rain, and the neon sign.');
  assert.equal(b.context_before[1].dialogue[0].merged_into, 'time_point_0074');
  // Skipped beat between 0074 and 0076 is 0075
  assert.deepEqual(b.skipped.map(c => [c.time_point, c.after_time_point]), [['time_point_0075', 'time_point_0074']]);
  assert.equal(b.cut_from.time_point, 'time_point_0071');
  assert.equal(b.cut_to.time_point, 'time_point_0078');
  assert.equal(b.time_points[1].dialogue[0].delivery, 'off_screen');
  // Context after 0076: 0077 (diner), stops before 0078 (alley)
  assert.deepEqual(b.context_after.map(c => c.time_point), ['time_point_0077']);
});

test('board inputs: a board whose time points store no location takes the place the story map resolves for them', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_board_place', W = 'workspace_main';
  const tp = n => 'time_point_000' + n;
  await store.insert('sa_projects', { id: P, name: 'x' });
  await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], id: 'location_house', kind: 'locations', name: 'the house', fields: {} });
  await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], id: 'character_ada', kind: 'characters', name: 'Ada', fields: {} });
  const rows = [1, 2, 3, 4, 5].map(n => ({ id: tp(n), order: n, text: 'Ada plays move ' + n + '.', location: n === 1 ? 'location_house' : null, cast: ['character_ada'], props: [], action: 'Ada plays move ' + n + '.', dialogue: [] }));
  for (const r of rows) await store.insert('sa_time_points', { project_id: P, media: [], ...r });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Trailer', output: 'trailer', time_points: [tp(2), tp(3), tp(4), tp(5)], media: {} });
  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: tp(2) });
  assert.equal(b.location?.node, 'location_house');
});
