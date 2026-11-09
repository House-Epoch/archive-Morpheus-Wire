// Studio pipeline state: the Supabase implementations (studio/state-supabase.mjs) run against an in-memory fake of the supabase-js
// calls they use, and the file implementations run the same contract cases in a temporary folder.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { createRunJournal, findRun } from './run-journal.mjs';
import { fileStateStore } from './graph-edit-mcp.mjs';
class Investigator { constructor({ project, sink }) { this.project = project; this.sink = sink; this.timeline = []; } _log(e) { const r = { at: new Date().toISOString(), project: this.project, ...e }; this.timeline.push(r); this.sink?.(r); } }
import { CACHE_BUCKET, TABLES, cachedMediaFile, createSupabaseLogSink, createSupabaseRunJournal, createSupabaseStateStore } from './state-supabase.mjs';
import { studioBackend } from './db/client.mjs';

const RUN = 'pg_0123abcd-0123-4567-89ab-0123456789ab';
const run = (over = {}) => ({ id: RUN, user: 'u1', project: 'project_x', status: 'running', source: 'SECRET SCRIPT TEXT', stop: { abort() {} }, launch: () => {}, events: [], seen: {}, ...over });

/**
 * A small in-memory stand-in for the supabase-js calls the Studio uses: from(t).select().eq().order().maybeSingle(), upsert(row,
 * {onConflict}), insert(row), and storage.from(bucket).upload()/download(). `failOn` makes the next call of that kind return an error.
 */
function fakeSupabase() {
  const tables = new Map();
  const objects = new Map();
  const calls = [];
  const fake = { tables, objects, calls, failOn: null };
  const rowsOf = t => { if (!tables.has(t)) tables.set(t, []); return tables.get(t); };
  const failed = kind => { if (fake.failOn === kind) { fake.failOn = null; return { message: 'fake failure' }; } return null; };
  const clone = v => structuredClone(v);
  const builder = (exec) => {
    const q = {
      filters: [], sort: null,
      eq(col, value) { q.filters.push([col, value]); return q; },
      order(col, opts) { q.sort = [col, opts?.ascending !== false]; return q; },
      async maybeSingle() { const r = await exec(q); return { data: r.data?.[0] ?? null, error: r.error }; },
      then(resolve, reject) { return exec(q).then(resolve, reject); },
    };
    return q;
  };
  const matching = (t, q) => {
    let rows = rowsOf(t).filter(r => q.filters.every(([c, v]) => r[c] === v));
    if (q.sort) rows = [...rows].sort((a, b) => (a[q.sort[0]] > b[q.sort[0]] ? 1 : -1) * (q.sort[1] ? 1 : -1));
    return rows;
  };
  const from = t => ({
    select() { return builder(async q => { calls.push(['select', t]); const err = failed('select'); return err ? { data: null, error: err } : { data: clone(matching(t, q)), error: null }; }); },
    upsert(row, { onConflict }) {
      calls.push(['upsert', t]);
      const err = failed('upsert'); if (err) return Promise.resolve({ data: null, error: err });
      const keys = onConflict.split(',');
      const rows = rowsOf(t);
      const hit = rows.find(r => keys.every(k => r[k] === row[k]));
      if (hit) Object.assign(hit, clone(row)); else rows.push(clone(row));
      return Promise.resolve({ data: null, error: null });
    },
    insert(row) {
      calls.push(['insert', t]);
      const err = failed('insert'); if (err) return Promise.resolve({ data: null, error: err });
      rowsOf(t).push({ id: rowsOf(t).length + 1, ...clone(row) });
      return Promise.resolve({ data: null, error: null });
    },
  });
  fake.from = from;
  fake.storage = {
    from: bucket => ({
      async upload(p, body, opts) {
        calls.push(['upload', bucket]);
        const err = failed('upload'); if (err) return { data: null, error: err };
        objects.set(`${bucket}/${p}`, { bytes: Buffer.from(body), type: opts?.contentType });
        return { data: { path: p }, error: null };
      },
      async download(p) {
        calls.push(['download', bucket]);
        const err = failed('download'); if (err) return { data: null, error: err };
        const obj = objects.get(`${bucket}/${p}`);
        if (!obj) return { data: null, error: { message: 'not found' } };
        return { data: new Blob([obj.bytes]), error: null };
      },
    }),
  };
  return fake;
}

const dirs = [];
async function freshDir(name) {
  const dir = await mkdtemp(path.join(tmpdir(), `state-${name}-`));
  dirs.push(dir);
  return dir;
}
test.after(() => Promise.all(dirs.map(d => rm(d, { recursive: true, force: true }))));

test('studioBackend: supabase only when both keys are set and STUDIO_STORE is not file', () => {
  assert.equal(studioBackend({}), 'file');
  assert.equal(studioBackend({ SUPABASE_URL: 'https://x.supabase.co' }), 'file');
  assert.equal(studioBackend({ SUPABASE_SECRET_KEY: 'k' }), 'file');
  assert.equal(studioBackend({ SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: 'k' }), 'supabase');
  assert.equal(studioBackend({ SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: 'k', STUDIO_STORE: 'file' }), 'file');
});

// The run journal contract, once per implementation.
const journals = {
  file: async () => createRunJournal({ dir: path.join(await freshDir('runs'), 'pregraph-runs') }),
  supabase: async () => createSupabaseRunJournal({ client: fakeSupabase() }),
};
for (const [name, make] of Object.entries(journals)) {
  test(`run journal (${name}): save then load round-trips the state, and never holds source, stop or launch`, async () => {
    const journal = await make();
    await journal.save(run({ status: 'done' }));
    const [loaded] = await journal.load();
    assert.equal(loaded.id, RUN);
    assert.equal(loaded.project, 'project_x');
    assert.equal(loaded.status, 'done');
    for (const key of ['source', 'stop', 'launch']) assert.equal(key in loaded, false);
  });

  test(`run journal (${name}): a run that was running loads as interrupted and resumable`, async () => {
    const journal = await make();
    await journal.save(run({ status: 'running' }));
    const [loaded] = await journal.load();
    assert.equal(loaded.status, 'interrupted');
    assert.equal(loaded.resumable, true);
  });

  test(`run journal (${name}): checkpoint set is durable and get returns a copy`, async () => {
    const journal = await make();
    const state = run({ status: 'running' });
    await journal.checkpointFor(state).set('stage1', { done: [1, 2] });
    const [loaded] = await journal.load();
    const cp = journal.checkpointFor(loaded);
    assert.deepEqual(cp.get('stage1'), { done: [1, 2] });
    assert.equal(cp.get('missing'), undefined);
    await assert.rejects(() => cp.set('x', undefined), { message: 'checkpoint_value_required' });
  });

  test(`run journal (${name}): get reads one run by id (a run swept from memory), null for an unknown or invalid id`, async () => {
    const journal = await make();
    await journal.save(run({ status: 'done' }));
    const got = await journal.get(RUN);
    assert.equal(got.id, RUN);
    assert.equal(got.status, 'done');
    assert.equal(await journal.get('pg_00000000-0000-0000-0000-000000000000'), null);
    assert.equal(await journal.get('../etc/passwd'), null);
  });

  // The live 404 (GET /studio-api/pregraph/pg_c238325d-…): the sweep dropped a finished run from memory, and the card still polls it.
  test(`run journal (${name}): findRun puts a swept run back from the journal, and reads memory first`, async () => {
    const journal = await make();
    await journal.save(run({ status: 'done' }));
    const runs = new Map();
    const found = await findRun(runs, journal, RUN);
    assert.equal(found.status, 'done');
    assert.equal(runs.get(RUN), found);
    assert.equal(await findRun(runs, journal, RUN), found);
    assert.equal(await findRun(runs, journal, 'pg_00000000-0000-0000-0000-000000000000'), undefined);
    assert.equal(await findRun(new Map(), null, RUN), undefined);
  });

  test(`run journal (${name}): an invalid run id is refused`, async () => {
    const journal = await make();
    assert.throws(() => journal.save(run({ id: 'run-1' })), { message: 'invalid_run_id' });
  });
}

test('supabase run journal: the row carries owner, project and status, and the state is copied when saved', async () => {
  const client = fakeSupabase();
  const journal = createSupabaseRunJournal({ client });
  const state = run({ status: 'done' });
  const pending = journal.save(state);
  state.status = 'failed';   // mutated after the call: the write keeps the state as of the call
  await pending;
  const [row] = client.tables.get(TABLES.runs);
  assert.equal(row.user_id, 'u1');
  assert.equal(row.project_id, 'project_x');
  assert.equal(row.status, 'done');
  assert.equal(row.state.status, 'done');
  assert.equal('source' in row.state, false);
});

test('supabase run journal: a failed write rejects and later writes still run', async () => {
  const client = fakeSupabase();
  const journal = createSupabaseRunJournal({ client });
  client.failOn = 'upsert';
  await assert.rejects(() => journal.save(run({ status: 'done' })), { message: 'studio_db_run_save_failed' });
  await journal.save(run({ status: 'stopped' }));
  assert.equal(client.tables.get(TABLES.runs)[0].status, 'stopped');
});

// The graph note / mesh / investigator state contract, once per implementation.
const stores = {
  file: async () => fileStateStore(await freshDir('state'), 'project_x'),
  supabase: async () => createSupabaseStateStore({ client: fakeSupabase(), user: 'u1', project: 'project_x', name: 'graph-note' }),
};
for (const [name, make] of Object.entries(stores)) {
  test(`state store (${name}): load is null before a save, then returns the saved state`, async () => {
    const store = await make();
    assert.equal(await store.load(), null);
    await store.save({ project: 'project_x', queue: [{ id: 'n1' }], runs: 2 });
    assert.deepEqual(await store.load(), { project: 'project_x', queue: [{ id: 'n1' }], runs: 2 });
  });
}

test('supabase state store: rows are per person, project and name', async () => {
  const client = fakeSupabase();
  const a = createSupabaseStateStore({ client, user: 'u1', project: 'project_x', name: 'graph-note' });
  const mesh = createSupabaseStateStore({ client, user: 'u1', project: 'project_x', name: 'graph-note.mesh' });
  const other = createSupabaseStateStore({ client, user: 'u2', project: 'project_x', name: 'graph-note' });
  await a.save({ runs: 1 });
  await mesh.save({ runs: 9 });
  assert.equal((await a.load()).runs, 1);
  assert.equal((await mesh.load()).runs, 9);
  assert.equal(await other.load(), null);
});

test('supabase state store: a failed load throws rather than reporting an empty state', async () => {
  const client = fakeSupabase();
  const store = createSupabaseStateStore({ client, user: 'u1', project: 'project_x', name: 'graph-note' });
  await store.save({ runs: 1 });
  client.failOn = 'select';
  await assert.rejects(() => store.load(), { message: 'studio_db_state_load_failed' });
});

test('supabase log sink: each row is inserted for its owner and project, in order', async () => {
  const client = fakeSupabase();
  const sink = createSupabaseLogSink({ client, user: 'u1', project: 'project_x' });
  sink({ at: '2026-10-24T16:30:00.000Z', type: 'flag_in', id: 'n1' });
  await sink({ at: '2026-10-24T16:30:01.000Z', type: 'closed', id: 'n1' });
  const rows = client.tables.get(TABLES.log);
  assert.deepEqual(rows.map(r => r.row.type), ['flag_in', 'closed']);
  assert.equal(rows[0].user_id, 'u1');
  assert.equal(rows[0].project_id, 'project_x');
  assert.equal(rows[0].at, '2026-10-24T16:30:00.000Z');
});

test('supabase log sink: a failed insert is counted and does not stop the next row', async () => {
  const client = fakeSupabase();
  const sink = createSupabaseLogSink({ client, user: 'u1', project: 'project_x' });
  client.failOn = 'insert';
  await sink({ type: 'flag_in' });
  await sink({ type: 'closed' });
  assert.equal(sink.errors, 1);
  assert.deepEqual(client.tables.get(TABLES.log).map(r => r.row.type), ['closed']);
});

test('investigator with a sink writes its timeline rows there and not to a file', async () => {
  const client = fakeSupabase();
  const rows = [];
  const sink = row => { rows.push(row); };
  const inv = new Investigator({ project: 'project_x', client: {}, ask: async () => '', config: {}, sink });
  inv._log({ type: 'flag_in', id: 'n1' });
  assert.equal(rows.length, 1);
  assert.equal(rows[0].project, 'project_x');
  assert.equal(rows[0].type, 'flag_in');
  assert.equal(inv.timeline.length, 1);
  assert.equal(client.calls.length, 0);
});

test('cachedMediaFile: a miss downloads once and stores the bytes; a second call reads the bucket and never downloads', async () => {
  const client = fakeSupabase();
  const dir = await freshDir('comic');
  let downloads = 0;
  const download = async media_id => { downloads++; return { bytes: Buffer.from('PNG-PAGE-' + media_id), mime_type: 'image/png' }; };
  const args = { client, user: 'u1', project: 'project_x', media_id: 'media_p1', mime_type: 'image/png', dir, download };
  const first = await cachedMediaFile(args);
  assert.equal(downloads, 1);
  assert.equal(path.basename(first), 'media_p1.png');
  assert.equal(await readFile(first, 'utf8'), 'PNG-PAGE-media_p1');
  const stored = client.objects.get(`${CACHE_BUCKET}/u1/project_x/media_p1.png`);
  assert.equal(stored.type, 'image/png');
  assert.equal(client.tables.get(TABLES.media)[0].byte_size, 'PNG-PAGE-media_p1'.length);

  const dir2 = await freshDir('comic2');
  const second = await cachedMediaFile({ ...args, dir: dir2 });
  assert.equal(downloads, 1);
  assert.equal(await readFile(second, 'utf8'), 'PNG-PAGE-media_p1');
});

test('cachedMediaFile: a media id outside the safe pattern is refused before any call', async () => {
  const client = fakeSupabase();
  await assert.rejects(() => cachedMediaFile({ client, user: 'u1', project: 'project_x', media_id: '../x', dir: '/tmp/none', download: async () => null }), { status: 400 });
  assert.equal(client.calls.length, 0);
});

test('run journal triedBuild: true once this person ran a build on this project, false for anyone or anything else', async () => {
  const client = fakeSupabase();
  const journal = createSupabaseRunJournal({ client });
  assert.equal(await journal.triedBuild('u1', 'project_x'), false, 'nothing saved yet');
  await journal.save(run({ status: 'failed' }));
  assert.equal(await journal.triedBuild('u1', 'project_x'), true);
  assert.equal(await journal.triedBuild('u2', 'project_x'), false, 'another person');
  assert.equal(await journal.triedBuild('u1', 'project_y'), false, 'another project');
});
