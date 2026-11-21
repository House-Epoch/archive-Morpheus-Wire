import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore, createSupabaseStore } from '../../service/sa/store/index.mjs';
import { createFakePostgrest } from '../helpers/fake_postgrest.mjs';

const P = 'project_bulk';
const impls = {
  memory: () => createMemoryStore(),
  supabase: () => createSupabaseStore({ url: 'https://example.supabase.co/', key: 'sb_secret_test', fetchImpl: createFakePostgrest().fetchImpl }),
};
const edgeKeys = (...pairs) => pairs.map(([child_id, parent_id]) => ({ project_id: P, child_id, parent_id }));

for (const [name, make] of Object.entries(impls)) {
  test(`${name} store: bulkUpsert inserts, then replaces by key`, async () => {
    const s = make();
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
  });

  test(`${name} store: bulkRemove removes exactly the listed 3-column edge keys`, async () => {
    const s = make();
    await s.bulkUpsert('sa_edges', edgeKeys(['c1', 'p1'], ['c1', 'p2'], ['c2', 'p1'], ['c3', 'p1']));
    await s.bulkRemove('sa_edges', edgeKeys(['c1', 'p1'], ['c1', 'p2'], ['c9', 'p9']));   // unknown key is a no-op
    const left = await s.list('sa_edges', { project_id: P });
    assert.deepEqual(left.map(e => `${e.child_id}>${e.parent_id}`), ['c2>p1', 'c3>p1']);
    await s.bulkRemove('sa_edges', []);
    assert.equal((await s.list('sa_edges', { project_id: P })).length, 2);
  });

  test(`${name} store: updateWhere patches only matching rows and refuses an empty where`, async () => {
    const s = make();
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
  });
}

test('supabase store: bulkUpsert of 1200 rows sends 3 POSTs with on_conflict, sorted columns and minimal prefer', async () => {
  const fake = createFakePostgrest();
  const s = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl: fake.fetchImpl });
  const rows = Array.from({ length: 1200 }, (_, i) => ({ project_id: P, id: `n_${String(i).padStart(4, '0')}`, kind: 'props', name: `n${i}`, version: 1 }));
  assert.equal(await s.bulkUpsert('sa_nodes', rows), 1200);
  const posts = fake.calls.filter(c => c.method === 'POST');
  assert.equal(posts.length, 3);
  for (const c of posts) {
    assert.equal(c.url.pathname, '/rest/v1/sa_nodes');
    assert.equal(c.url.searchParams.get('on_conflict'), 'project_id,id');
    assert.equal(c.url.searchParams.get('columns'), 'id,kind,name,project_id,version');
    assert.equal(c.headers.Prefer, 'resolution=merge-duplicates,missing=default,return=minimal');
  }
  assert.equal(fake.db.get('sa_nodes').length, 1200);
  // a second pass replaces the same keys instead of duplicating them
  await s.bulkUpsert('sa_nodes', rows.slice(0, 5));
  assert.equal(fake.db.get('sa_nodes').length, 1200);
});

test('supabase store: bulkUpsert uses the union of keys across a chunk', async () => {
  const fake = createFakePostgrest();
  const s = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl: fake.fetchImpl });
  await s.bulkUpsert('sa_nodes', [
    { project_id: P, id: 'u1', kind: 'props', name: 'a', version: 1 },
    { project_id: P, id: 'u2', kind: 'props', name: 'b', version: 1, fields: { x: 1 } },
  ]);
  const posts = fake.calls.filter(c => c.method === 'POST');
  assert.equal(posts.length, 1);
  assert.equal(posts[0].url.searchParams.get('columns'), 'fields,id,kind,name,project_id,version');
  assert.equal(fake.db.get('sa_nodes')[1].fields.x, 1);
});

test('supabase store: bulkRemove of 4 edge keys with 2 distinct child_ids sends 2 DELETEs', async () => {
  const fake = createFakePostgrest();
  const s = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl: fake.fetchImpl });
  await s.bulkUpsert('sa_edges', edgeKeys(['c1', 'p1'], ['c1', 'p2'], ['c2', 'p1'], ['c2', 'p3'], ['c3', 'p1']));
  assert.equal(await s.bulkRemove('sa_edges', edgeKeys(['c1', 'p1'], ['c1', 'p2'], ['c2', 'p1'], ['c2', 'p3'])), 2);
  const deletes = fake.calls.filter(c => c.method === 'DELETE');
  assert.equal(deletes.length, 2);
  assert.equal(deletes[0].url.searchParams.get('child_id'), 'eq.c1');
  assert.equal(deletes[0].url.searchParams.get('parent_id'), 'in.("p1","p2")');
  assert.equal(deletes[1].url.searchParams.get('child_id'), 'eq.c2');
  assert.equal(deletes[1].url.searchParams.get('parent_id'), 'in.("p1","p3")');
  assert.equal(deletes[0].headers.Prefer, 'return=minimal');
  assert.deepEqual(fake.db.get('sa_edges').map(e => `${e.child_id}>${e.parent_id}`), ['c3>p1']);
  assert.equal(await s.bulkRemove('sa_edges', []), 0);
  assert.equal(fake.calls.filter(c => c.method === 'DELETE').length, 2);
});

test('supabase store: updateWhere sends one PATCH with return=minimal', async () => {
  const fake = createFakePostgrest();
  const s = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl: fake.fetchImpl });
  await s.bulkUpsert('sa_nodes', [{ project_id: P, id: 'n1', kind: 'characters', name: 'x', version: 1 }]);
  await s.updateWhere('sa_nodes', { project_id: P, kind: 'characters' }, { name: 'renamed' });
  const patches = fake.calls.filter(c => c.method === 'PATCH');
  assert.equal(patches.length, 1);
  assert.equal(patches[0].headers.Prefer, 'return=minimal');
  assert.equal(patches[0].url.searchParams.get('kind'), 'eq.characters');
  assert.equal(fake.db.get('sa_nodes')[0].name, 'renamed');
});

test('memory store: onChange gives before/after for insert, update, remove, bulk and updateWhere', async () => {
  const events = [];
  const s = createMemoryStore({ onChange: (table, key, before, after) => events.push({ table, key, before, after }) });
  const key = JSON.stringify([P, 'n1']);
  const pending = s.insert('sa_nodes', { project_id: P, id: 'n1', kind: 'characters', name: 'A', version: 1 });
  assert.equal(events.length, 1, 'onChange runs synchronously');
  await pending;
  assert.equal(events[0].table, 'sa_nodes');
  assert.equal(events[0].key, key);
  assert.equal(events[0].before, null);
  assert.equal(events[0].after.name, 'A');

  await s.update('sa_nodes', { project_id: P, id: 'n1' }, { name: 'B', version: 2 });
  assert.equal(events.length, 2);
  assert.equal(events[1].before.name, 'A');
  assert.equal(events[1].after.name, 'B');
  await s.update('sa_nodes', { project_id: P, id: 'n1' }, { name: 'C' }, { version: 99 });   // refused match -> no event
  assert.equal(events.length, 2);

  await s.bulkUpsert('sa_nodes', [{ project_id: P, id: 'n1', kind: 'characters', name: 'D', version: 3 }, { project_id: P, id: 'n2', kind: 'props', name: 'E', version: 1 }]);
  assert.equal(events.length, 4);
  assert.equal(events[2].before.name, 'B');
  assert.equal(events[2].after.name, 'D');
  assert.equal(events[3].before, null);
  assert.equal(events[3].key, JSON.stringify([P, 'n2']));

  await s.updateWhere('sa_nodes', { project_id: P, kind: 'props' }, { name: 'E2' });
  assert.equal(events.length, 5);
  assert.equal(events[4].before.name, 'E');
  assert.equal(events[4].after.name, 'E2');

  await s.bulkRemove('sa_nodes', [{ project_id: P, id: 'n2' }, { project_id: P, id: 'missing' }]);
  assert.equal(events.length, 6);
  assert.equal(events[5].before.name, 'E2');
  assert.equal(events[5].after, null);

  // the events hold copies: mutating an event does not touch the live row (n1 is still stored here)
  events[2].after.name = 'tampered';
  assert.equal((await s.get('sa_nodes', { project_id: P, id: 'n1' })).name, 'D');

  await s.remove('sa_nodes', { project_id: P, id: 'n1' });
  assert.equal(events.length, 7);
  assert.equal(events[6].before.name, 'D');
  assert.equal(events[6].after, null);
  assert.equal(events[6].key, key);
});

test('memory store: createMemoryStore() without arguments still works and fires nothing', async () => {
  const s = createMemoryStore();
  await s.insert('sa_flags', { project_id: P, id: 'f1', source: 'system', kind: 't', message: 'm', status: 'open' });
  assert.equal((await s.list('sa_flags', { project_id: P })).length, 1);
});

test('memory store: _put and _rows work on raw rows, including retired ones', async () => {
  const events = [];
  const s = createMemoryStore({ onChange: (...args) => events.push(args) });
  const key = JSON.stringify([P, 'f1']);
  await s.insert('sa_flags', { project_id: P, id: 'f1', source: 'system', kind: 't', message: 'm', status: 'open' });
  await s.insert('sa_nodes', { project_id: P, id: 'retired_1', kind: 'props', name: 'old', version: 1, fields: { _retired: true } });
  events.length = 0;

  const rows = s._rows('sa_flags');
  assert.equal(rows.length, 1);
  rows[0].message = 'tampered';   // clones: the store is unchanged
  assert.equal((await s.get('sa_flags', { project_id: P, id: 'f1' })).message, 'm');

  assert.equal(s._rows('sa_nodes').length, 1, '_rows includes retired rows');
  assert.equal((await s.list('sa_nodes', { project_id: P })).length, 0, 'list hides retired rows');

  s._put('sa_flags', key, null);
  assert.equal(s._rows('sa_flags').length, 0);
  assert.equal(await s.get('sa_flags', { project_id: P, id: 'f1' }), null);

  const restored = { project_id: P, id: 'f1', source: 'system', kind: 't', message: 'restored', status: 'open' };
  s._put('sa_flags', key, restored);
  const back = await s.get('sa_flags', { project_id: P, id: 'f1' });
  assert.equal(back.message, 'restored');
  assert.equal(back.created_at, undefined, '_put adds no defaults');
  assert.equal(events.length, 0, '_put does not call onChange');
});
