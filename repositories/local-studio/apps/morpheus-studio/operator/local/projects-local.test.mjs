import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../store.mjs';
import { listMerged, runTool, TOOLS } from '../tools.mjs';

const offline = () => Promise.reject(Object.assign(new Error('connector_not_connected'), { status: 401 }));
const ctxOf = (sa, store, local = true) => ({ person: { id: 'local' }, project: null, store, local, sa });
const projectsTool = TOOLS.find(t => t.name === 'projects');
const call = (ctx, args) => projectsTool.handler(ctx, args);

test('list falls back to the local store when the connector is not connected', async () => {
  const store = createMemoryStore();
  await store.setProject('local', 'local-11111111-1111-1111-1111-111111111111', { name: 'Mine' });
  const list = await listMerged(ctxOf(offline, store));
  assert.equal(list.length, 1);
  assert.equal(list[0].name, 'Mine');
  assert.equal(list[0].local_only, true);
});

test('cloud (non-local) still fails with the 401', async () => {
  await assert.rejects(listMerged(ctxOf(offline, createMemoryStore(), false)), /connector_not_connected/);
});

test('create mints a local- project when not connected and it lists', async () => {
  const store = createMemoryStore();
  const ctx = ctxOf(offline, store);
  const made = await call(ctx, { action: 'create', name: '  Pilot ' });
  assert.match(made.project_id, /^local-[0-9a-f-]{36}$/);
  assert.equal(made.local_only, true);
  assert.equal(made.name, 'Pilot');
  assert.deepEqual((await listMerged(ctx)).map(p => p.project_id), [made.project_id]);
});

test('rename and archive work on a local project', async () => {
  const store = createMemoryStore();
  const ctx = ctxOf(offline, store);
  const { project_id } = await call(ctx, { action: 'create', name: 'A' });
  assert.equal((await call(ctx, { action: 'rename', project_id, name: 'B' })).name, 'B');
  await call(ctx, { action: 'archive', project_id });
  const all = await listMerged(ctx);
  assert.equal(all[0].name, 'B');
  assert.equal(all[0].archived, true);
});

test('connected: SA list merged and local- projects appended', async () => {
  const store = createMemoryStore();
  await store.setProject('local', 'local-22222222-2222-2222-2222-222222222222', { name: 'L' });
  await store.setProject('local', 'project_gone', { name: 'stale' });
  const sa = async () => ({ structuredContent: { projects: [{ project_id: 'project_x', name: 'X' }] } });
  const list = await listMerged(ctxOf(sa, store));
  assert.deepEqual(list.map(p => p.project_id), ['project_x', 'local-22222222-2222-2222-2222-222222222222']);
  assert.equal(list[0].local_only, undefined);
  assert.equal(list[1].local_only, true);
});
