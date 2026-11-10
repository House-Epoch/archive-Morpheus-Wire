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
    // WP1: the fold is a STORED same_as (as the migration writes it), no longer a read-time first-name guess
    { id: 'character_julie', kind: 'characters', name: 'Julie', fields: { _semantic_relations: [{ relation: 'same_as', target: 'character_julie_miller', time_points: [], basis: 'migrated_heuristic' }] } },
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

test('board inputs: scoped semantic actors resolve once, alias targets canonicalize, and source-free fallback remains', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_semantic_actor_inputs', W = 'workspace_semantic_actor_inputs';
  const ids = [1, 2, 3, 4].map(n => 'time_point_actor_' + n);
  await store.insert('sa_projects', { id: P, name: 'semantic actors' });
  for (const n of [
    { id: 'character_julie_hart', kind: 'characters', name: 'Julie Hart', fields: {} },
    { id: 'character_julie_alias', kind: 'characters', name: 'Julie', fields: { _semantic_relations: [{ relation: 'same_as', target: 'character_julie_hart', time_points: [], basis: 'agent' }] } },
    { id: 'character_evan_mercer', kind: 'characters', name: 'Evan Mercer', fields: {} },
    { id: 'dialogue_morning', kind: 'dialogue', name: 'Morning.', fields: { line: 'Morning.', _semantic_relations: [{ relation: 'spoken_by', target: 'character_julie_alias', time_points: [ids[0]] }] }, time_points: [ids[0]] },
    { id: 'dialogue_agree', kind: 'dialogue', name: 'I agree.', fields: { line: 'I agree.', _semantic_relations: [{ relation: 'spoken_by', target: 'character_julie_hart', time_points: [ids[1]] }] }, time_points: [ids[1]] },
    { id: 'action_fan', kind: 'action', name: 'He tightens the fan.', fields: { _semantic_relations: [{ relation: 'done_by', target: 'character_evan_mercer', time_points: [ids[2]] }] }, time_points: [ids[2]] },
  ]) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], ...n });
  // WP1: the alias is the stored same_as relation above; a born_from edge between two characters no longer folds them
  const rows = [
    { id: ids[0], order: 1, text: 'Morning.', cast: ['character_julie_hart', 'character_evan_mercer'], action: null, dialogue: [{ line: 'Morning.' }] },
    { id: ids[1], order: 2, text: 'I agree.', cast: ['character_julie_hart', 'character_evan_mercer'], action: null, dialogue: [{ line: 'I agree.' }] },
    { id: ids[2], order: 3, text: 'He tightens the fan.', cast: ['character_julie_hart', 'character_evan_mercer'], action: 'He tightens the fan.', dialogue: [] },
    { id: ids[3], order: 4, text: 'She sits down.', cast: ['character_julie_hart'], action: 'She sits down.', dialogue: [] },
  ];
  for (const row of rows) await store.insert('sa_time_points', { project_id: P, media: [], props: [], ...row });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Source-free', output: 'trailer', time_points: ids, media: {} });
  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: ids[0] });
  assert.deepEqual(b.time_points.map(t => t.time_point), ids);
  assert.equal(b.time_points[0].dialogue[0].speaker, 'Julie Hart', 'same_as alias relation resolves to its canonical character');
  assert.equal(b.time_points[1].dialogue[0].speaker, 'Julie Hart');
  assert.equal(b.time_points[0].dialogue[0].full_line, undefined);
  assert.equal(b.time_points[1].dialogue[0].full_line, undefined);
  assert.equal(b.time_points[0].dialogue[0].merged_into, undefined);
  assert.equal(b.time_points[1].dialogue[0].merged_into, undefined, 'complete same-speaker utterances stay separate');
  assert.equal(b.time_points[2].action, 'Evan Mercer tightens the fan.', 'unique scoped done_by outranks the stale first-cast guess');
  assert.equal(b.time_points[3].action, 'Julie Hart sits down.', 'source-free action without an applicable relation keeps the established fallback');
});

test('board inputs: explicit fields and overrides win; ambiguous semantic ownership never guesses', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_semantic_actor_override', W = 'workspace_semantic_actor_override';
  const ids = [1, 2, 3, 4].map(n => 'time_point_actor_override_' + n);
  await store.insert('sa_projects', { id: P, name: 'semantic actor overrides' });
  const nodes = [
    { id: 'character_julie', kind: 'characters', name: 'Julie', fields: {} },
    { id: 'character_evan', kind: 'characters', name: 'Evan', fields: {} },
    { id: 'dialogue_explicit', kind: 'dialogue', name: 'Explicit line.', fields: { line: 'Explicit line.', _semantic_relations: [{ relation: 'spoken_by', target: 'character_julie', time_points: [ids[0]] }] }, time_points: [ids[0]] },
    { id: 'dialogue_conflict_a', kind: 'dialogue', name: 'Conflicted line.', fields: { line: 'Conflicted line.', _semantic_relations: [{ relation: 'spoken_by', target: 'character_julie', time_points: [ids[1]] }] }, time_points: [ids[1]] },
    { id: 'dialogue_conflict_b', kind: 'dialogue', name: 'Conflicted line.', fields: { line: 'Conflicted line.', _semantic_relations: [{ relation: 'spoken_by', target: 'character_evan', time_points: [ids[1]] }] }, time_points: [ids[1]] },
    { id: 'dialogue_cleared', kind: 'dialogue', name: 'Cleared line.', fields: { line: 'Cleared line.', _semantic_relations: [{ relation: 'spoken_by', target: 'character_julie', time_points: [ids[2]] }] }, time_points: [ids[2]] },
    { id: 'action_user_edit', kind: 'action', name: 'She points to the door.', fields: { _semantic_relations: [{ relation: 'done_by', target: 'character_julie', time_points: [ids[2]] }] }, time_points: [ids[2]] },
    { id: 'action_text_only', kind: 'action', name: 'He opens the window.', fields: { _semantic_relations: [{ relation: 'done_by', target: 'character_evan', time_points: [ids[0]] }] }, time_points: [ids[0]] },
    { id: 'action_ambiguous', kind: 'action', name: 'He checks the latch.', fields: { _semantic_relations: [{ relation: 'done_by', target: 'character_julie', time_points: [ids[3]] }, { relation: 'done_by', target: 'character_evan', time_points: [ids[3]] }] }, time_points: [ids[3]] },
  ];
  for (const n of nodes) await store.insert('sa_nodes', { project_id: P, level: 4, version: 1, media: [], ...n });
  const rows = [
    { id: ids[0], order: 1, text: 'Raw source.', cast: ['character_julie', 'character_evan'], action: 'He opens the window.', dialogue: [{ speaker: 'Evan (V.O.)', line: 'Explicit line.' }] },
    { id: ids[1], order: 2, text: 'Raw conflict.', cast: ['character_julie'], action: null, dialogue: [{ line: 'Conflicted line.' }] },
    { id: ids[2], order: 3, text: 'Raw cleared.', cast: ['character_julie'], action: 'She points to the door.', dialogue: [{ line: 'Cleared line.' }] },
    { id: ids[3], order: 4, text: 'Raw action.', cast: ['character_julie', 'character_evan'], action: 'He checks the latch.', dialogue: [] },
  ];
  for (const row of rows) await store.insert('sa_time_points', { project_id: P, media: [], props: [], ...row });
  const overrides = { time_points: {
    [ids[0]]: { text: 'User supplied text-only override.' },
    [ids[2]]: { text: 'User edited source.', action: 'She points away from the door.', dialogue: [] },
  } };
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Override checks', output: 'trailer', time_points: ids, arrangement: { overrides }, media: {} });
  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: ids[0] });
  assert.equal(b.time_points[0].dialogue[0].speaker, 'Evan (V.O.)', 'explicit TP speaker outranks conflicting semantic speaker');
  assert.equal(b.time_points[0].dialogue[0].delivery, 'voiceover', 'explicit delivery cue remains authoritative');
  assert.equal(b.time_points[0].source, 'User supplied text-only override.');
  assert.equal(b.time_points[0].action, 'He opens the window.', 'text-only override does not trigger actor substitution');
  assert.equal(b.time_points[1].dialogue[0].speaker, undefined, 'duplicate same-line nodes with conflicting actors remain unresolved');
  assert.equal(b.time_points[2].source, 'User edited source.');
  assert.equal(b.time_points[2].action, 'She points away from the door.', 'explicit action override remains exact');
  assert.deepEqual(b.time_points[2].dialogue, [], 'explicitly empty dialogue remains empty');
  assert.equal(b.time_points[3].action, 'He checks the latch.', 'conflicting done_by targets bypass legacy actor guessing');
});
test('board inputs: dangling scoped actor relations stay unresolved rather than falling through to a guess', async () => {
  const store = createStore({}, { log: () => {} });
  const P = 'project_semantic_actor_dangling', W = 'workspace_semantic_actor_dangling';
  const at = 'time_point_actor_dangling';
  await store.insert('sa_projects', { id: P, name: 'dangling semantic actor' });
  await store.insert('sa_nodes', { project_id: P, id: 'character_julie', kind: 'characters', level: 4, version: 1, media: [], name: 'Julie', fields: {} });
  await store.insert('sa_nodes', { project_id: P, id: 'dialogue_dangling', kind: 'dialogue', level: 3, version: 1, media: [], name: 'Wait.', fields: { line: 'Wait.', _semantic_relations: [{ relation: 'spoken_by', target: 'character_missing', time_points: [at] }] }, time_points: [at] });
  await store.insert('sa_nodes', { project_id: P, id: 'action_dangling', kind: 'action', level: 3, version: 1, media: [], name: 'He leaves.', fields: { _semantic_relations: [{ relation: 'done_by', target: 'character_missing', time_points: [at] }] }, time_points: [at] });
  await store.insert('sa_time_points', { project_id: P, id: at, order: 1, text: 'He leaves. “Wait.”', cast: ['character_julie'], props: [], action: 'He leaves.', dialogue: [{ line: 'Wait.' }] });
  await store.insert('sa_workspaces', { project_id: P, id: W, name: 'Dangling actor', output: 'trailer', time_points: [at], media: {} });
  const b = await boardInputs(store, { project_id: P, workspace_id: W, time_point: at });
  assert.equal(b.time_points[0].dialogue[0].speaker, undefined);
  assert.equal(b.time_points[0].action, 'He leaves.');
});

test('board inputs: workspace aspect capability and documented default are explicit and preserve other fields', async () => {
  const { createWorkspace, setWorkspaceAspect } = await import('../../service/sa/workspaces.mjs');
  const { projectWithTimePoints } = await import('../helpers/project.mjs');
  const { store, project_id } = await projectWithTimePoints(2);
  const ws = await createWorkspace(store, { project_id, name: 'Aspect check', output: 'film' });
  const time_point = 'time_point_0001';
  const withoutAspect = ({ workspace_aspect_ratio, workspace_aspect_ratio_supported, ...rest }) => rest;

  const defaulted = await boardInputs(store, { project_id, workspace_id: ws.id, time_point });
  assert.equal(defaulted.workspace_aspect_ratio_supported, true, 'this API version supports workspace aspect');
  assert.equal(defaulted.workspace_aspect_ratio, '16:9', 'an omitted workspace setting uses the documented default');

  await setWorkspaceAspect(store, { project_id, workspace_id: ws.id, aspect_ratio: null });
  assert.equal((await store.get('sa_workspaces', { project_id, id: ws.id })).aspect_ratio, null, 'fixture holds a real stored null');
  const storedNull = await boardInputs(store, { project_id, workspace_id: ws.id, time_point });
  assert.equal(storedNull.workspace_aspect_ratio, '16:9', 'stored null uses the documented default');
  assert.deepEqual(withoutAspect(storedNull), withoutAspect(defaulted));

  await setWorkspaceAspect(store, { project_id, workspace_id: ws.id, aspect_ratio: '' });
  assert.equal((await store.get('sa_workspaces', { project_id, id: ws.id })).aspect_ratio, null, 'the canonical setter normalizes empty to null');
  assert.equal((await boardInputs(store, { project_id, workspace_id: ws.id, time_point })).workspace_aspect_ratio, '16:9');

  for (const ratio of ['9:16', '16:9']) {
    await setWorkspaceAspect(store, { project_id, workspace_id: ws.id, aspect_ratio: ratio });
    const actual = await boardInputs(store, { project_id, workspace_id: ws.id, time_point });
    assert.equal(actual.workspace_aspect_ratio_supported, true);
    assert.equal(actual.workspace_aspect_ratio, ratio);
    assert.deepEqual(withoutAspect(actual), withoutAspect(defaulted), 'aspect does not change other board input fields');
  }
});

test('board inputs report arrangement presence without changing other inputs', async () => {
  const { projectWithTimePoints } = await import('../helpers/project.mjs');
  const { store, project_id } = await projectWithTimePoints(2);
  const workspace = {
    project_id, id: 'workspace_arrangement_presence', name: 'Arrangement presence', output: 'film',
    time_points: ['time_point_0001', 'time_point_0002'], media: {},
  };
  await store.insert('sa_workspaces', workspace);
  const request = { project_id, workspace_id: workspace.id, time_point: 'time_point_0001' };
  const withoutPresence = ({ workspace_arrangement_present, pick, ...rest }) => rest;
  const baseline = withoutPresence(await boardInputs(store, request));
  const cases = [
    { label: 'absent', arrangement: undefined, expected: false },
    { label: 'null', arrangement: null, expected: false },
    { label: 'empty object', arrangement: {}, expected: true },
    { label: 'scalar', arrangement: 42, expected: true },
    { label: 'valid pick', arrangement: { picks: [{ pick_id: 'pick_1', time_points: ['time_point_0001', 'time_point_0002'] }] }, expected: true },
  ];

  for (const c of cases) {
    await store.update('sa_workspaces', { project_id, id: workspace.id }, { arrangement: c.arrangement });
    const result = await boardInputs(store, request);
    assert.equal(result.workspace_arrangement_present, c.expected, c.label);
    assert.deepEqual(withoutPresence(result), baseline, c.label + ' preserves other board inputs');
  }
});