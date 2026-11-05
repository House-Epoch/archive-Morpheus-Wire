import test from 'node:test';
import assert from 'node:assert/strict';
import { markChangedMedia, staleSet } from '../../service/sa/stale.mjs';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';

const project_id = 'p';
const seed = async () => {
  const store = createMemoryStore();
  await store.insert('sa_workspaces', { project_id, id: 'w', time_points: ['t1', 't2', 't3'] });
  await store.insert('sa_nodes', { project_id, id: 'loc', kind: 'location', time_points: [], media: [
    { media_id: 'icon', role: 'icon', slot: 'location_icon' },
    { media_id: 'top', role: 'reference', slot: 'location_topdown' },
    { media_id: 'base', role: 'reference', slot: 'exploration_base' },
  ] });
  await store.insert('sa_nodes', { project_id, id: 'other', kind: 'location', time_points: [], media: [{ media_id: 'other_icon', role: 'icon', slot: 'location_icon' }] });
  await store.insert('sa_time_points', { project_id, id: 't1', order: 1, location: 'loc', cast: [], props: [], media: [{ media_id: 'f1', role: 'frame', slot: 'storyboard_frame', time_point: 't1' }, { media_id: 'c1', role: 'clip', slot: 'clip', time_point: 't1' }] });
  await store.insert('sa_time_points', { project_id, id: 't2', order: 2, location: 'other', cast: [], props: [], media: [{ media_id: 'f2', role: 'frame', slot: 'storyboard_frame', time_point: 't2' }] });
  await store.insert('sa_time_points', { project_id, id: 't3', order: 3, location: 'other', cast: [], props: [], media: [{ media_id: 'f3', role: 'frame', slot: 'storyboard_frame', time_point: 't3' }] });
  return store;
};
const staleIds = async (store) => (await staleSet(store, project_id, 'w')).map((i) => i.media_id).filter(Boolean).sort();

test('a changed world marks what was painted from it and the frames and clips at that place, nothing else', async () => {
  const store = await seed();
  const out = await markChangedMedia(store, { project_id, node: 'loc', slots: ['location_icon', 'location_topdown'], reason: 'edited' });
  assert.equal(out.marked, 4);
  assert.deepEqual(await staleIds(store), ['c1', 'f1', 'icon', 'top']);
});

test('a changed scene marks the frames on its time points only', async () => {
  const store = await seed();
  const out = await markChangedMedia(store, { project_id, time_points: ['t2'], reason: 'edited' });
  assert.equal(out.marked, 1);
  assert.deepEqual(await staleIds(store), ['f2']);
});

test('a time point in another location is left alone', async () => {
  const store = await seed();
  await markChangedMedia(store, { project_id, node: 'loc', slots: ['location_icon'], reason: 'edited' });
  assert.ok(!(await staleIds(store)).includes('f3'));
});

test('a place appears wherever its sublocations do: its stale pictures and the frames there are offered', async () => {
  const store = createMemoryStore();
  await store.insert('sa_workspaces', { project_id, id: 'w', time_points: ['t1'] });
  await store.insert('sa_nodes', { project_id, id: 'top', kind: 'location', time_points: [], media: [{ media_id: 'icon', role: 'icon', slot: 'location_icon' }] });
  await store.insert('sa_nodes', { project_id, id: 'room', kind: 'location', time_points: [], fields: { parent: 'top' }, media: [] });
  await store.insert('sa_nodes', { project_id, id: 'nook', kind: 'location', time_points: [], fields: { parent: 'room' }, media: [] });
  await store.insert('sa_nodes', { project_id, id: 'elsewhere', kind: 'location', time_points: [], media: [] });
  await store.insert('sa_time_points', { project_id, id: 't1', order: 1, location: 'nook', cast: [], props: [], media: [{ media_id: 'f1', role: 'frame', slot: 'storyboard_frame', time_point: 't1' }] });
  await store.insert('sa_time_points', { project_id, id: 't2', order: 2, location: 'elsewhere', cast: [], props: [], media: [{ media_id: 'f2', role: 'frame', slot: 'storyboard_frame', time_point: 't2' }] });
  await markChangedMedia(store, { project_id, node: 'top', slots: ['location_icon'], reason: 'edited' });
  assert.deepEqual(await staleIds(store), ['f1', 'icon']);
});
