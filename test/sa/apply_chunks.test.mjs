// The commit store's apply over the Supabase store: every upsert request carries at most 500 rows, every row arrives, and
// the tables of one apply batch are sent in the store's table order (sa_time_points before sa_nodes before sa_flags ...).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createFakePostgrest } from '../helpers/fake_postgrest.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { createSupabaseStore } from '../../service/sa/store/supabase.mjs';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { submitJob, currentJob } from '../../service/sa/pass.mjs';
import { noticeCounts } from '../../service/sa/flags.mjs';

const CHUNK = 500;
// the order commit.mjs applies tables in (sa_projects is never upserted by a save here)
const APPLY_ORDER = ['sa_projects', 'sa_sources', 'sa_time_points', 'sa_nodes', 'sa_edges', 'sa_node_versions', 'sa_workspaces', 'sa_flags'];

// A fake PostgREST that also records the body of every upsert (POST with on_conflict): {table, rows}.
function recordingFake() {
  const fake = createFakePostgrest();
  const upserts = [];
  const fetchImpl = (url, init = {}) => {
    const u = new URL(url);
    if (init.method === 'POST' && u.searchParams.has('on_conflict')) upserts.push({ table: u.pathname.split('/').at(-1), rows: JSON.parse(init.body) });
    return fake.fetchImpl(url, init);
  };
  return { fake, fetchImpl, upserts };
}

test('a store-level bulk upsert of 1200 rows is sent as 500, 500 and 200 rows, in order, and every row is stored', async () => {
  const { fake, fetchImpl, upserts } = recordingFake();
  const sb = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl });
  const rows = Array.from({ length: 1200 }, (_, i) => ({ project_id: 'project_chunks', id: `node_${String(i).padStart(4, '0')}`, kind: 'props', name: `n${i}`, version: 1 }));
  assert.equal(await sb.bulkUpsert('sa_nodes', rows), 1200);
  assert.deepEqual(upserts.map(u => u.rows.length), [CHUNK, CHUNK, 200]);
  assert.deepEqual(upserts.flatMap(u => u.rows.map(r => r.id)), rows.map(r => r.id), 'the rows are sent in the order given');
  assert.equal(fake.db.get('sa_nodes').filter(r => r.project_id === 'project_chunks').length, 1200);
});

test('a 605-point save is applied in chunks of at most 500 rows: every row arrives and each batch keeps the table order', async () => {
  const N = 605;
  const { fake, fetchImpl, upserts } = recordingFake();
  const sb = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl });
  const { project_id } = await projectWithTimePoints(N, sb);
  const cs = createCommitStore({ base: sb, log: () => {} });
  const job = await currentJob(cs, project_id);
  const forms = { characters: [], locations: [], action: [] };
  const tp = i => `time_point_${String(i).padStart(4, '0')}`;
  for (let i = 1; i <= N; i++) {
    forms.characters.push({ name: `Person ${i}`, appearance: `look ${i}`, time_points: [tp(i)] });
    forms.locations.push({ name: `Place ${i}`, interior_exterior: 'interior', time_points: [tp(i)] });
    forms.action.push({ name: `beat ${i}`, time_points: [tp(i)] });
  }
  const reply = await submitJob(cs, { project_id, job: job.job, forms, written_by: 'test', all_windows: true });
  assert.equal(reply.saved, N);
  await cs.flush();

  // split the upserts into apply batches: a table that does not come after the previous one starts a new batch
  const batches = [];
  for (const u of upserts) {
    const idx = APPLY_ORDER.indexOf(u.table);
    assert.ok(idx >= 0, `unexpected upsert table ${u.table}`);
    const last = batches.at(-1);
    if (!last || idx <= APPLY_ORDER.indexOf(last.at(-1).table)) batches.push([u]);
    else last.push(u);
  }
  assert.ok(batches.length >= 1);
  for (const batch of batches) {
    for (const u of batch) assert.ok(u.rows.length <= CHUNK, `${u.table}: a request carried ${u.rows.length} rows`);
    const byTable = new Map();
    for (const u of batch) byTable.set(u.table, [...(byTable.get(u.table) ?? []), ...u.rows]);
    for (const [table, rows] of byTable) {
      const requests = batch.filter(u => u.table === table).length;
      assert.equal(requests, Math.ceil(rows.length / CHUNK), `${table}: ${rows.length} rows in ${requests} requests`);
    }
  }

  // every row the save wrote is in the database, and the chunks carried exactly those rows
  for (const table of ['sa_nodes']) {
    const inDb = fake.db.get(table).filter(r => r.project_id === project_id).map(r => r.id).sort();
    const sent = [...new Set(upserts.filter(u => u.table === table).flatMap(u => u.rows.map(r => r.id)))].sort();
    assert.equal(inDb.length, 3 * N, `${table} rows in the database`);
    assert.deepEqual(sent, inDb, `${table} rows sent`);
  }
  // WP4: the empty optional fields of those nodes are counted, not stored: no flag row is written or sent
  assert.equal((fake.db.get('sa_flags') ?? []).filter(r => r.project_id === project_id).length, 0, 'sa_flags rows in the database');
  assert.equal(upserts.filter(u => u.table === 'sa_flags').length, 0, 'sa_flags upserts');
  assert.equal((await noticeCounts(sb, project_id)).empty_optional_field.nodes, 3 * N, 'nodes with counted empty optional fields');
});
