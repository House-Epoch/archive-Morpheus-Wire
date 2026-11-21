import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { getWorkspace, reorderTimePoints, setWorkspaceOverrides, submitWorkspaceForm } from '../../service/sa/workspaces.mjs';
import { applyWorkspaceOverrides, momentStaging } from '../../service/sa/media-inputs.mjs';

const seeded = async () => {
  const store = createMemoryStore();
  await store.insert('sa_projects', { id: 'p', owner_id: 'user_test', name: 'Test' });
  await store.insert('sa_time_points', { project_id: 'p', id: 't1', order: 0, text: 'First.' });
  await store.insert('sa_time_points', { project_id: 'p', id: 't2', order: 1, text: 'Second.' });
  await store.insert('sa_time_points', { project_id: 'p', id: 'time_point_0001', order: 2, text: 'Third.' });
  await store.insert('sa_workspaces', { project_id: 'p', id: 'w', name: 'Cut', output: 'trailer', time_points: ['t1', 't2'], media: {} });
  return store;
};

test('overrides are stored inside arrangement, which has a database column, and the running order stays', async () => {
  const store = await seeded();
  await setWorkspaceOverrides(store, { project_id: 'p', workspace_id: 'w', overrides: { time_points: { t1: { action: 'Rain.' } } } });
  const ws = await getWorkspace(store, 'p', 'w');
  assert.equal('overrides' in ws, false);
  assert.deepEqual(ws.arrangement.overrides.time_points.t1, { action: 'Rain.' });
  assert.deepEqual(ws.time_points, ['t1', 't2']);
  assert.equal(applyWorkspaceOverrides(ws, [], [{ id: 't1', text: 'x' }]).rawTps[0].text, 'Rain.');
});

test('a second override adds to the first, and null clears them', async () => {
  const store = await seeded();
  await setWorkspaceOverrides(store, { project_id: 'p', workspace_id: 'w', overrides: { time_points: { t1: { action: 'A' } } } });
  await setWorkspaceOverrides(store, { project_id: 'p', workspace_id: 'w', overrides: { time_points: { t2: { action: 'B' } } } });
  assert.deepEqual(Object.keys((await getWorkspace(store, 'p', 'w')).arrangement.overrides.time_points), ['t1', 't2']);
  await setWorkspaceOverrides(store, { project_id: 'p', workspace_id: 'w', overrides: null });
  assert.deepEqual((await getWorkspace(store, 'p', 'w')).arrangement.overrides, {});
  assert.deepEqual((await getWorkspace(store, 'p', 'w')).time_points, ['t1', 't2']);
});

test('a new running order keeps the overrides already set', async () => {
  const store = createMemoryStore();
  const ids = ['time_point_0001', 'time_point_0002'];
  for (const [order, id] of ids.entries()) await store.insert('sa_time_points', { project_id: 'p', id, order, text: 'x' });
  await store.insert('sa_workspaces', { project_id: 'p', id: 'w', name: 'Cut', output: 'trailer', time_points: ids, media: {} });
  await setWorkspaceOverrides(store, { project_id: 'p', workspace_id: 'w', overrides: { time_points: { time_point_0001: { action: 'A' } } } });
  await reorderTimePoints(store, { project_id: 'p', workspace_id: 'w', time_points: [...ids].reverse(), arrangement: { picks: [{ board: 'b', role: 'hook', cells: [...ids].reverse(), reason: 'r' }] } });
  const ws = await getWorkspace(store, 'p', 'w');
  assert.deepEqual(ws.time_points, [...ids].reverse());
  assert.ok(ws.arrangement.picks.length);
  assert.deepEqual(ws.arrangement.overrides.time_points.time_point_0001, { action: 'A' });
});

test('overrides from the old column carry over, and the arrangement wins over them', async () => {
  const store = createMemoryStore();
  await store.insert('sa_workspaces', { project_id: 'p', id: 'w', name: 'Cut', output: 'trailer', time_points: ['t1', 't2'], media: {}, overrides: { time_points: { t1: { action: 'Old' } } } });
  const before = await getWorkspace(store, 'p', 'w');
  assert.equal(applyWorkspaceOverrides(before, [], [{ id: 't1', text: 'x' }]).rawTps[0].text, 'Old');
  await setWorkspaceOverrides(store, { project_id: 'p', workspace_id: 'w', overrides: { time_points: { t2: { action: 'New' } } } });
  const after = await getWorkspace(store, 'p', 'w');
  const { rawTps } = applyWorkspaceOverrides(after, [], [{ id: 't1', text: 'x' }, { id: 't2', text: 'y' }]);
  assert.deepEqual(rawTps.map(t => t.text), ['Old', 'New']);
});

test('an override sent by bare id still lands under its kind', async () => {
  const store = await seeded();
  await setWorkspaceOverrides(store, { project_id: 'p', workspace_id: 'w', overrides: { time_point_0025: { text: 'New' }, character_ada: { name: 'Ada B' } } });
  const held = (await getWorkspace(store, 'p', 'w')).arrangement.overrides;
  assert.deepEqual(held.time_points.time_point_0025, { text: 'New' });
  assert.deepEqual(held.nodes.character_ada, { name: 'Ada B' });
});

test('a moment override written as plain words is its action, stored or read', async () => {
  const held = { arrangement: { overrides: { time_points: { t1: 'Frank polishes the jukebox.' } } } };
  const read = applyWorkspaceOverrides(held, [], [{ id: 't1', text: 'x', action: 'old' }]).rawTps[0];
  assert.equal(read.action, 'Frank polishes the jukebox.');
  assert.equal(read.text, 'Frank polishes the jukebox.');
  assert.equal(momentStaging(read, () => 'old shot'), null);
  const store = await seeded();
  await setWorkspaceOverrides(store, { project_id: 'p', workspace_id: 'w', overrides: { time_point_0025: 'New words' } });
  assert.deepEqual((await getWorkspace(store, 'p', 'w')).arrangement.overrides.time_points.time_point_0025, { action: 'New words' });
});

test('workspace form stores top-level overrides under arrangement with merge and explicit precedence', async () => {
  const store = await seeded();
  await store.update('sa_workspaces', { project_id: 'p', id: 'w' }, {
    arrangement: { target_seconds: 18, picks: [{ pick_id: 'pick_1', time_points: ['time_point_0001'] }], overrides: { nodes: { character_a: { description: 'old' } }, time_points: { t1: { action: 'old' }, t3: { action: 'kept' } } } },
  });
  const result = await submitWorkspaceForm(store, { project_id: 'p', entries: [{
    workspace: 'w',
    arrangement: { target_seconds: 12, picks: [{ pick_id: 'pick_1', time_points: ['time_point_0001'] }], overrides: { nodes: { character_a: { description: 'old' } }, time_points: { t1: { action: 'nested' }, t3: { action: 'kept' } } } },
    overrides: { time_points: { t1: { action: 'form' }, t2: { action: 'new' } } },
  }] });
  assert.equal(result.rejected.length, 0, JSON.stringify(result.rejected));
  const ws = await getWorkspace(store, 'p', 'w');
  assert.equal('overrides' in ws, false);
  assert.equal(ws.arrangement.target_seconds, 12);
  assert.deepEqual(ws.arrangement.overrides, {
    nodes: { character_a: { description: 'old' } },
    time_points: { t1: { action: 'form' }, t2: { action: 'new' }, t3: { action: 'kept' } },
  });
  assert.deepEqual(applyWorkspaceOverrides(ws, [], [{ id: 't1', text: 'old' }, { id: 't2', text: 'old' }]).rawTps.map(t => t.text), ['form', 'new']);
});

test('workspace form empty override object preserves; null clears; rejected/failed writes leave prior state intact', async () => {
  const store = await seeded();
  await submitWorkspaceForm(store, { project_id: 'p', entries: [{ workspace: 'w', overrides: { time_points: { t1: { action: 'held' } } } }] });
  await submitWorkspaceForm(store, { project_id: 'p', entries: [{ workspace: 'w', overrides: {} }] });
  assert.deepEqual((await getWorkspace(store, 'p', 'w')).arrangement.overrides.time_points.t1, { action: 'held' });

  const before = await getWorkspace(store, 'p', 'w');
  const rejected = await submitWorkspaceForm(store, { project_id: 'p', entries: [{ workspace: 'w', name: '', overrides: { time_points: { t1: { action: 'bad' } } } }] });
  assert.equal(rejected.rejected.length, 1);
  assert.deepEqual((await getWorkspace(store, 'p', 'w')).arrangement, before.arrangement);

  const update = store.update.bind(store);
  store.update = async (table, query, values) => {
    if (table === 'sa_workspaces') throw new Error('WRITE_FAILED');
    return update(table, query, values);
  };
  const failed = await submitWorkspaceForm(store, { project_id: 'p', entries: [{ workspace: 'w', overrides: null }] });
  assert.equal(failed.rejected[0].problems[0], 'WRITE_FAILED');
  store.update = update;
  assert.deepEqual((await getWorkspace(store, 'p', 'w')).arrangement, before.arrangement);

  const cleared = await submitWorkspaceForm(store, { project_id: 'p', entries: [{ workspace: 'w', overrides: null }] });
  assert.equal(cleared.rejected.length, 0, JSON.stringify(cleared.rejected));
  assert.deepEqual((await getWorkspace(store, 'p', 'w')).arrangement.overrides, {});
});

test('workspace form null top-level overrides clears a simultaneous nested map and keeps its picks', async () => {
  const store = await seeded();
  const picks = [{ pick_id: 'pick_1', time_points: ['time_point_0001'] }];
  const result = await submitWorkspaceForm(store, { project_id: 'p', entries: [{
    workspace: 'w',
    arrangement: { picks, overrides: { time_points: { t1: { action: 'nested' } } } },
    overrides: null,
  }] });
  assert.equal(result.rejected.length, 0, JSON.stringify(result.rejected));
  const ws = await getWorkspace(store, 'p', 'w');
  assert.deepEqual(ws.arrangement.overrides, {});
  assert.deepEqual(ws.arrangement.picks, picks);
  assert.deepEqual(ws.time_points, ['time_point_0001']);
});
