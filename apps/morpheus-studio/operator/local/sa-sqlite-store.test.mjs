import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm, stat } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { DatabaseSync } from 'node:sqlite';
import { createSqliteStore, defaultStoryAtomDbPath } from './sa-sqlite-store.mjs';
import { createMemoryStore } from '../../vendor/story-atom/service/sa/store/memory.mjs';

// The memory store's contract cases (vendor test/sa/store.test.mjs and store_bulk.test.mjs, memory section), run on the SQLite store.
// Each case gets a fresh database file in its own temp folder.
const tmp = async fn => {
  const dir = await mkdtemp(path.join(os.tmpdir(), 'sa-sqlite-'));
  try { await fn(path.join(dir, 'nested', 'story-atom.sqlite3')); } finally { await rm(dir, { recursive: true, force: true }); }
};
const P = 'project_bulk';
const edgeKeys = (...pairs) => pairs.map(([child_id, parent_id]) => ({ project_id: P, child_id, parent_id }));

test('defaultStoryAtomDbPath: ~/.morpheuswire/story-atom.sqlite3', () => {
  assert.equal(defaultStoryAtomDbPath(), path.join(os.homedir(), '.morpheuswire', 'story-atom.sqlite3'));
});

test('store: insert / get / conflict', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    const row = await s.insert('sa_nodes', { project_id: 'project_julie', id: 'character_evan_mercer', kind: 'characters', name: 'Evan Mercer', version: 1, time_points: ['time_point_0001'] });
    assert.equal(row.id, 'character_evan_mercer');
    assert.deepEqual((await s.get('sa_nodes', { project_id: 'project_julie', id: 'character_evan_mercer' })).time_points, ['time_point_0001']);
    await assert.rejects(s.insert('sa_nodes', { project_id: 'project_julie', id: 'character_evan_mercer', kind: 'characters', name: 'x', version: 1 }), /CONFLICT/);
    await s.insert('sa_nodes', { project_id: 'project_other', id: 'character_evan_mercer', kind: 'characters', name: 'Evan', version: 1 });
    assert.equal(await s.get('sa_nodes', { project_id: 'project_julie', id: 'character_nobody' }), null);
    s.close();
  });
});

test('store: list filters, order, limit', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    for (const [i, kind] of ['characters', 'locations', 'characters'].entries())
      await s.insert('sa_nodes', { project_id: 'project_julie', id: `node_${i}`, kind, name: `n${i}`, version: 1 });
    assert.equal((await s.list('sa_nodes', { project_id: 'project_julie', kind: 'characters' })).length, 2);
    assert.equal((await s.list('sa_nodes', { id: ['node_0', 'node_1'] })).length, 2);
    assert.deepEqual((await s.list('sa_nodes', {}, { order: 'id.desc', limit: 2 })).map(r => r.id), ['node_2', 'node_1']);
    s.close();
  });
});

test('store: update with version match (compare-and-set)', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file }), key = { project_id: 'project_julie', id: 'prop_lighter' };
    await s.insert('sa_nodes', { ...key, kind: 'props', name: 'Lighter', version: 1 });
    const won = await s.update('sa_nodes', key, { name: 'Zippo', version: 2 }, { version: 1 });
    assert.equal(won.version, 2); assert.equal(won.name, 'Zippo');
    assert.equal(await s.update('sa_nodes', key, { name: 'late', version: 2 }, { version: 1 }), null);
    assert.equal((await s.get('sa_nodes', key)).name, 'Zippo');
    assert.equal(await s.update('sa_nodes', { project_id: 'project_julie', id: 'prop_gone' }, { name: 'x' }), null);
    s.close();
  });
});

test('store: remove', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    await s.insert('sa_flags', { project_id: 'project_julie', id: 'flag_000001', source: 'system', kind: 'test', message: 'm', status: 'open' });
    await s.insert('sa_flags', { project_id: 'project_julie', id: 'flag_000002', source: 'system', kind: 'test', message: 'm', status: 'open' });
    assert.equal(await s.remove('sa_flags', { project_id: 'project_julie', id: 'flag_000001' }), 1);
    assert.equal((await s.list('sa_flags', { project_id: 'project_julie' })).length, 1);
    s.close();
  });
});

test('store: unknown table is refused', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    await assert.rejects(s.insert('mwcp_graph_nodes', { id: 'x' }), /UNKNOWN_TABLE/);
    s.close();
  });
});

test('store: bulkUpsert inserts, then replaces by key', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    assert.equal(await s.bulkUpsert('sa_nodes', [
      { project_id: P, id: 'node_a', kind: 'characters', name: 'A', version: 1 },
      { project_id: P, id: 'node_b', kind: 'props', name: 'B', version: 1 },
    ]), 2);
    assert.equal((await s.list('sa_nodes', { project_id: P })).length, 2);
    assert.equal(await s.bulkUpsert('sa_nodes', [{ project_id: P, id: 'node_a', kind: 'characters', name: 'A2', version: 2 }]), 1);
    const a = await s.get('sa_nodes', { project_id: P, id: 'node_a' });
    assert.equal(a.name, 'A2');
    assert.equal(a.version, 2);
    assert.equal((await s.get('sa_nodes', { project_id: P, id: 'node_b' })).name, 'B');
    assert.equal((await s.list('sa_nodes', { project_id: P })).length, 2);
    assert.equal(await s.bulkUpsert('sa_nodes', []), 0);
    s.close();
  });
});

test('store: bulkRemove removes exactly the listed 3-column edge keys', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    await s.bulkUpsert('sa_edges', edgeKeys(['c1', 'p1'], ['c1', 'p2'], ['c2', 'p1'], ['c3', 'p1']));
    await s.bulkRemove('sa_edges', edgeKeys(['c1', 'p1'], ['c1', 'p2'], ['c9', 'p9']));
    const left = await s.list('sa_edges', { project_id: P });
    assert.deepEqual(left.map(e => `${e.child_id}>${e.parent_id}`), ['c2>p1', 'c3>p1']);
    await s.bulkRemove('sa_edges', []);
    assert.equal((await s.list('sa_edges', { project_id: P })).length, 2);
    s.close();
  });
});

test('store: updateWhere patches only matching rows and refuses an empty where', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    await s.bulkUpsert('sa_nodes', [
      { project_id: P, id: 'n1', kind: 'characters', name: 'x', version: 1 },
      { project_id: P, id: 'n2', kind: 'props', name: 'y', version: 1 },
      { project_id: 'project_other', id: 'n1', kind: 'characters', name: 'z', version: 1 },
    ]);
    assert.equal(await s.updateWhere('sa_nodes', { project_id: P, kind: 'characters' }, { name: 'renamed' }), undefined);
    assert.equal((await s.get('sa_nodes', { project_id: P, id: 'n1' })).name, 'renamed');
    assert.equal((await s.get('sa_nodes', { project_id: P, id: 'n2' })).name, 'y');
    assert.equal((await s.get('sa_nodes', { project_id: 'project_other', id: 'n1' })).name, 'z');
    await assert.rejects(s.updateWhere('sa_nodes', {}, { name: 'x' }), /STORE_UPDATE_NEEDS_FILTER/);
    s.close();
  });
});

test('store: a bulk of 1200 rows is one batch and survives a reopen', async () => {
  await tmp(async file => {
    const rows = Array.from({ length: 1200 }, (_, i) => ({ project_id: P, id: `n_${String(i).padStart(4, '0')}`, kind: 'props', name: `n${i}`, version: 1 }));
    const s = createSqliteStore({ file });
    assert.equal(await s.bulkUpsert('sa_nodes', rows), 1200);
    s.close();
    const again = createSqliteStore({ file });
    const back = await again.list('sa_nodes', { project_id: P });
    assert.equal(back.length, 1200);
    assert.equal(back[0].id, 'n_0000');
    assert.equal(back[1199].id, 'n_1199');
    again.close();
  });
});

test('persistence: rows, table order, updates and deletes survive close and reopen', async () => {
  await tmp(async file => {
    const key = { project_id: 'project_julie', id: 'prop_lighter' };
    let s = createSqliteStore({ file });
    await s.insert('sa_projects', { id: 'project_julie', name: 'Julie', owner_id: 'user_local' });
    await s.insert('sa_nodes', { ...key, kind: 'props', name: 'Lighter', version: 1 });
    await s.insert('sa_nodes', { project_id: 'project_julie', id: 'prop_a', kind: 'props', name: 'A', version: 1 });
    await s.update('sa_nodes', key, { name: 'Zippo', version: 2 }, { version: 1 });
    await s.insert('sa_nodes', { project_id: 'project_julie', id: 'prop_gone', kind: 'props', name: 'G', version: 1 });
    await s.remove('sa_nodes', { project_id: 'project_julie', id: 'prop_gone' });
    await s.insert('sa_nodes', { project_id: 'project_julie', id: 'prop_gone', kind: 'props', name: 'back', version: 1 });
    const before = await s.list('sa_nodes', {});
    s.close();

    s = createSqliteStore({ file });
    assert.deepEqual(await s.list('sa_nodes', {}), before);   // same rows, same order (a deleted key that came back sits last)
    assert.deepEqual((await s.list('sa_nodes', {})).map(r => r.id), ['prop_lighter', 'prop_a', 'prop_gone']);
    assert.equal((await s.get('sa_nodes', key)).name, 'Zippo');
    assert.equal((await s.get('sa_projects', { id: 'project_julie' })).owner_id, 'user_local');
    s.close();
  });
});

test('persistence: observation ids continue after a reopen (no repeats)', async () => {
  await tmp(async file => {
    let s = createSqliteStore({ file });
    const a = await s.insert('sh_observations', { service: 'story_atom', tool: 'x', ok: true });
    const b = await s.insert('sh_observations', { service: 'story_atom', tool: 'y', ok: true });
    assert.deepEqual([a.id, b.id], [1, 2]);
    s.close();
    s = createSqliteStore({ file });
    assert.equal((await s.insert('sh_observations', { service: 'story_atom', tool: 'z', ok: true })).id, 3);
    assert.equal((await s.list('sh_observations', {})).length, 3);
    s.close();
  });
});

test('parity: the same operations give the memory store\'s rows and order, before and after a reopen', async () => {
  await tmp(async file => {
    const script = async s => {
      await s.insert('sa_users', { id: 'user_local', email: null, display_name: 'local', auth_subject: null });
      await s.insert('sa_projects', { id: 'project_a', name: 'A', owner_id: 'user_local' });
      await s.insert('sa_projects', { id: 'project_b', name: 'B', owner_id: 'user_local' });
      await s.bulkUpsert('sa_nodes', [1, 2, 3, 4].map(i => ({ project_id: 'project_a', id: `n${i}`, kind: i % 2 ? 'props' : 'characters', name: `n${i}`, version: 1 })));
      await s.update('sa_nodes', { project_id: 'project_a', id: 'n2' }, { name: 'two', version: 2 }, { version: 1 });
      await s.remove('sa_nodes', { project_id: 'project_a', id: 'n3' });
      await s.bulkUpsert('sa_nodes', [{ project_id: 'project_a', id: 'n3', kind: 'props', name: 'three again', version: 1 }]);
      await s.updateWhere('sa_nodes', { project_id: 'project_a', kind: 'props' }, { name: 'p' });
      await s.bulkRemove('sa_nodes', [{ project_id: 'project_a', id: 'n1' }]);
      await s.insert('sh_observations', { service: 'story_atom', tool: 't', ok: true });
    };
    // timestamps differ between two runs; everything else must match exactly
    const strip = rows => rows.map(r => Object.fromEntries(Object.entries(r).filter(([k]) => !['created_at', 'updated_at', 'at'].includes(k))));
    const dump = s => ({ sa_users: strip(s._rows('sa_users')), sa_projects: strip(s._rows('sa_projects')), sa_nodes: strip(s._rows('sa_nodes')), sh_observations: strip(s._rows('sh_observations')) });

    const mem = createMemoryStore();
    await script(mem);
    const expected = dump(mem);

    let s = createSqliteStore({ file });
    await script(s);
    assert.deepEqual(dump(s), expected);
    s.close();

    s = createSqliteStore({ file });
    assert.deepEqual(dump(s), expected);
    s.close();
  });
});

test('load: a file holding a table this build does not know is refused, not skipped', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    s.close();
    const raw = new DatabaseSync(file);
    raw.prepare('INSERT INTO sa_rows (tbl, k, data) VALUES (?, ?, ?)').run('mwcp_graph_nodes', '["x"]', '{"id":"x"}');
    raw.close();
    assert.throws(() => createSqliteStore({ file }), /SA_SQLITE_UNKNOWN_TABLE/);
  });
});

test('close: a write after close throws SA_SQLITE_CLOSED; close twice is harmless', async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    s.close();
    s.close();
    await assert.rejects(s.insert('sa_users', { id: 'user_late', email: null, display_name: 'late', auth_subject: null }));
  });
});

test('posix: the directory is 0700 and the database file is 0600',{ skip: process.platform === 'win32' && 'chmod modes do not apply on Windows (user-profile ACL)' }, async () => {
  await tmp(async file => {
    const s = createSqliteStore({ file });
    await s.insert('sa_users', { id: 'user_local', email: null, display_name: 'local', auth_subject: null });
    s.close();
    assert.equal((await stat(path.dirname(file))).mode & 0o777, 0o700);
    assert.equal((await stat(file)).mode & 0o777, 0o600);
  });
});

test('store: new upstream tables sa_project_deletions and sa_provider_tasks persist across reopen', async () => {
  await tmp(async file => {
    let s = createSqliteStore({ file });
    await s.insert('sa_project_deletions', { project_id: P, owner_id: 'user_local', phase: 'preparing' });
    await s.insert('sa_provider_tasks', { project_id: P, task_key: 'a'.repeat(64), state: 'succeeded' });
    s.close();
    s = createSqliteStore({ file });
    assert.equal((await s.get('sa_project_deletions', { project_id: P })).phase, 'preparing');
    assert.equal((await s.get('sa_provider_tasks', { project_id: P, task_key: 'a'.repeat(64) })).state, 'succeeded');
    s.close();
  });
});
