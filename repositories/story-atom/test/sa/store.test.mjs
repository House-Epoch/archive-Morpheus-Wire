import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore, createSupabaseStore, createStore, TABLES } from '../../service/sa/store/index.mjs';
import { filterParams } from '../../service/sa/store/supabase.mjs';
import { createFakePostgrest } from '../helpers/fake_postgrest.mjs';

const impls = {
  memory: () => createMemoryStore(),
  supabase: () => createSupabaseStore({ url: 'https://example.supabase.co/', key: 'sb_secret_test', fetchImpl: createFakePostgrest().fetchImpl }),
};

for (const [name, make] of Object.entries(impls)) {
  test(`${name} store: insert / get / conflict`, async () => {
    const s = make();
    const row = await s.insert('sa_nodes', { project_id: 'project_julie', id: 'character_evan_mercer', kind: 'characters', name: 'Evan Mercer', version: 1, time_points: ['time_point_0001'] });
    assert.equal(row.id, 'character_evan_mercer');
    assert.deepEqual((await s.get('sa_nodes', { project_id: 'project_julie', id: 'character_evan_mercer' })).time_points, ['time_point_0001']);
    await assert.rejects(s.insert('sa_nodes', { project_id: 'project_julie', id: 'character_evan_mercer', kind: 'characters', name: 'x', version: 1 }), /CONFLICT/);
    // same id in another project is a different row (composite key)
    await s.insert('sa_nodes', { project_id: 'project_other', id: 'character_evan_mercer', kind: 'characters', name: 'Evan', version: 1 });
    assert.equal(await s.get('sa_nodes', { project_id: 'project_julie', id: 'character_nobody' }), null);
  });

  test(`${name} store: list filters, order, limit`, async () => {
    const s = make();
    for (const [i, kind] of ['characters', 'locations', 'characters'].entries())
      await s.insert('sa_nodes', { project_id: 'project_julie', id: `node_${i}`, kind, name: `n${i}`, version: 1 });
    assert.equal((await s.list('sa_nodes', { project_id: 'project_julie', kind: 'characters' })).length, 2);
    assert.equal((await s.list('sa_nodes', { id: ['node_0', 'node_1'] })).length, 2);
    assert.deepEqual((await s.list('sa_nodes', {}, { order: 'id.desc', limit: 2 })).map(r => r.id), ['node_2', 'node_1']);
  });

  test(`${name} store: update with version match (compare-and-set)`, async () => {
    const s = make(), key = { project_id: 'project_julie', id: 'prop_lighter' };
    await s.insert('sa_nodes', { ...key, kind: 'props', name: 'Lighter', version: 1 });
    const won = await s.update('sa_nodes', key, { name: 'Zippo', version: 2 }, { version: 1 });
    assert.equal(won.version, 2); assert.equal(won.name, 'Zippo');
    assert.equal(await s.update('sa_nodes', key, { name: 'late', version: 2 }, { version: 1 }), null);
    assert.equal((await s.get('sa_nodes', key)).name, 'Zippo');
    assert.equal(await s.update('sa_nodes', { project_id: 'project_julie', id: 'prop_gone' }, { name: 'x' }), null);
  });

  test(`${name} store: remove`, async () => {
    const s = make();
    await s.insert('sa_flags', { project_id: 'project_julie', id: 'flag_000001', source: 'system', kind: 'test', message: 'm', status: 'open' });
    await s.insert('sa_flags', { project_id: 'project_julie', id: 'flag_000002', source: 'system', kind: 'test', message: 'm', status: 'open' });
    assert.equal(await s.remove('sa_flags', { project_id: 'project_julie', id: 'flag_000001' }), 1);
    assert.equal((await s.list('sa_flags', { project_id: 'project_julie' })).length, 1);
  });

  test(`${name} store: unknown table is refused`, async () => {
    await assert.rejects(make().insert('mwcp_graph_nodes', { id: 'x' }), /UNKNOWN_TABLE/);
  });
}

test('supabase store: sends apikey, never a Bearer for sb_secret keys; Bearer for legacy JWT keys', async () => {
  const fake = createFakePostgrest();
  await createSupabaseStore({ url: 'https://x.supabase.co', key: 'sb_secret_abc', fetchImpl: fake.fetchImpl }).list('sa_runs');
  assert.equal(fake.calls[0].headers.apikey, 'sb_secret_abc');
  assert.equal(fake.calls[0].headers.Authorization, undefined);
  assert.equal(fake.calls[0].url.pathname, '/rest/v1/sa_runs');
  await createSupabaseStore({ url: 'https://x.supabase.co', key: 'eyJhbGciOi.test', fetchImpl: fake.fetchImpl }).list('sa_runs');
  assert.equal(fake.calls[1].headers.Authorization, 'Bearer eyJhbGciOi.test');
});

test('supabase store: errors carry no key and map 409 to CONFLICT', async () => {
  const fetchImpl = async () => new Response(JSON.stringify({ message: 'boom' }), { status: 500 });
  const s = createSupabaseStore({ url: 'https://x.supabase.co', key: 'sb_secret_hidden', fetchImpl });
  await assert.rejects(s.list('sa_runs'), e => e.message === 'STORE_ERROR' && e.status === 500 && !JSON.stringify(e).includes('sb_secret_hidden'));
  assert.throws(() => createSupabaseStore({ url: '', key: '' }), /SUPABASE_NOT_CONFIGURED/);
  await assert.rejects(s.remove('sa_runs', {}), /STORE_REMOVE_NEEDS_FILTER/);
});

test('supabase filter encoding quotes in-lists and nulls', () => {
  assert.equal(filterParams({ id: ['a', 'b"c'] }).get('id'), 'in.("a","b\\"c")');
  assert.equal(filterParams({ resolved_at: null }).get('resolved_at'), 'is.null');
  assert.equal(filterParams({ version: 3 }).get('version'), 'eq.3');
});

test('createStore picks Supabase only when both variables are set', () => {
  // SA_COMMIT_SAVE defaults to 1 (commit wrapper); 0 keeps the bare base store this test is about
  assert.equal(createStore({ SA_COMMIT_SAVE: '0' }).kind, 'memory');
  assert.equal(createStore({ SA_COMMIT_SAVE: '0', SUPABASE_URL: 'https://x.supabase.co' }).kind, 'memory');
  assert.equal(createStore({ SA_COMMIT_SAVE: '0', SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: 'sb_secret_x' }).kind, 'supabase');
});

test('store tables cover every migration table', async () => {
  const { readFileSync, readdirSync } = await import('node:fs');
  const dir = new URL('../../supabase/migrations/', import.meta.url);
  const sql = readdirSync(dir).map(f => readFileSync(new URL(f, dir), 'utf8')).join('\n');
  const created = [...sql.matchAll(/create table if not exists (?:public\.)?(\w+)/g)].map(m => m[1]).sort();
  assert.deepEqual(created, Object.keys(TABLES).sort());
});
