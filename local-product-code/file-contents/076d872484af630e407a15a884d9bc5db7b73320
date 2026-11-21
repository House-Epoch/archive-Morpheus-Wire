// Ingest speed: on the commit store the whole cut of a source is ONE durable commit (seen live: 835 time points as 835
// separate commits took ~65 s before the first model call).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { createMemoryStore } from '../../service/sa/store/index.mjs';
import { createUser, createProject } from '../../service/sa/projects.mjs';
import { addSource, segmentSource } from '../../service/sa/sources.mjs';

test('commit store: a 400-time-point cut is written as one graph commit', async () => {
  const base = createMemoryStore(), store = createCommitStore({ base });
  const u = await createUser(store, { name: 'Nik' }), p = await createProject(store, { owner_id: u.id, name: 'Fast' });
  const src = await addSource(store, { project_id: p.id, text: Array.from({ length: 400 * 25 }, (_, i) => 'w' + i).join(' ') });
  const commits = async () => (await base.list('sa_runs', { kind: 'graph_commit' })).length;
  const before = await commits();
  const ids = await segmentSource(store, p.id, src.id);
  await store.flush();
  assert.equal(ids.length, 400);
  assert.equal(await commits() - before, 1, 'one commit for the whole cut');
  assert.equal((await base.list('sa_time_points', { project_id: p.id })).length, 400);
  assert.deepEqual(await segmentSource(store, p.id, src.id), ids, 'idempotent: the cut is not written twice');
});
