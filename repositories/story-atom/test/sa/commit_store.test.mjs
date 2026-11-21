import test from 'node:test';
import assert from 'node:assert/strict';
import { createCommitStore } from '../../service/sa/store/commit.mjs';
import { createMemoryStore, createSupabaseStore } from '../../service/sa/store/index.mjs';
import { createFakePostgrest } from '../helpers/fake_postgrest.mjs';
import { projectWithTimePoints } from '../helpers/project.mjs';
import { submitForm } from '../../service/sa/forms.mjs';
import { markLivingStageComplete, createUser, createProject } from '../../service/sa/projects.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { persistenceError } from '../../service/sa/graph_readback.mjs';

const P = 'project_commit';
const PROJECT_ROWS = ['sa_projects', 'sa_sources', 'sa_time_points', 'sa_nodes', 'sa_edges', 'sa_node_versions', 'sa_workspaces', 'sa_flags'];
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const TIMESTAMPS = new Set(['created_at', 'updated_at', 'finished_at']);
// Drops wall-clock columns so rows from two stores can be compared.
const strip = v => {
  if (Array.isArray(v)) return v.map(strip);
  if (v && typeof v === 'object') return Object.fromEntries(Object.entries(v).filter(([k]) => !TIMESTAMPS.has(k)).map(([k, x]) => [k, strip(x)]));
  return v;
};
const sortRows = rows => rows.slice().sort((a, b) => (JSON.stringify(a) < JSON.stringify(b) ? -1 : 1));
const projectRows = (store, t, project_id = P) => (t === 'sa_projects'
  ? store.list(t, { id: project_id }, { includeRetired: true })
  : store.list(t, { project_id }, { includeRetired: true }));
const graphRuns = base => base.list('sa_runs', { kind: 'graph_commit' });

// Memory base with the live database's rules on sa_runs: project_id NOT NULL and a foreign key to sa_projects(id).
function strictMemory() {
  const raw = createMemoryStore();
  return {
    ...raw,
    async insert(table, row) {
      if (table === 'sa_runs') {
        if (row.project_id === null || row.project_id === undefined) throw new Error('STORE_ERROR');
        if (!(await raw.get('sa_projects', { id: row.project_id }, { includeRetired: true }))) throw new Error('STORE_ERROR');
      }
      return raw.insert(table, row);
    },
  };
}

// Store-only fixture: a base that stops applying, so commits stay job 0. sa_projects upserts still pass, because a
// commit record's foreign key needs its project row in base before the record is stored.
function crashingBase(raw) {
  const down = async () => { throw new Error('DB_DOWN'); };
  return {
    ...raw,
    bulkUpsert: (t, rows) => (t === 'sa_projects' ? raw.bulkUpsert(t, rows) : down()),
    bulkRemove: down,
    updateWhere: down,
  };
}

// The same sequence of calls, run once per store. Results are compared after stripping timestamps.
async function scenario(s) {
  const out = [];
  const step = async (label, fn) => {
    try { out.push([label, strip(await fn())]); }
    catch (e) { out.push([label, 'ERR:' + e.message]); }
  };
  const node = (id, name, version, extra = {}) => ({ project_id: P, id, kind: 'props', name, version, ...extra });
  await step('insert project', () => s.insert('sa_projects', { id: P, name: 'Commit', owner_id: 'user_a' }));
  await step('insert project again', () => s.insert('sa_projects', { id: P, name: 'Again', owner_id: 'user_a' }));
  await step('get project', () => s.get('sa_projects', { id: P }));
  await step('get missing project', () => s.get('sa_projects', { id: 'nope' }));
  await step('insert alpha', () => s.insert('sa_nodes', node('node_alpha', 'alpha', 1)));
  await step('insert alpha again', () => s.insert('sa_nodes', node('node_alpha', 'alpha', 1)));
  await step('insert bravo', () => s.insert('sa_nodes', node('node_bravo', 'bravo', 2)));
  await step('insert charlie', () => s.insert('sa_nodes', node('node_charlie', 'charlie', 3)));
  await step('insert delta', () => s.insert('sa_nodes', node('node_delta', 'delta', 4)));
  await step('insert retired', () => s.insert('sa_nodes', node('node_retired', 'zulu', 9, { fields: { _retired: true } })));
  await step('list by name', () => s.list('sa_nodes', { project_id: P }, { order: 'name.asc' }));
  await step('list by version desc limit 2', () => s.list('sa_nodes', { project_id: P }, { order: 'version.desc', limit: 2 }));
  await step('list retired by name desc', () => s.list('sa_nodes', { project_id: P }, { order: 'name.desc', includeRetired: true }));
  await step('list with one of', () => s.list('sa_nodes', { project_id: P, id: ['node_bravo', 'node_delta'] }, { order: 'name.asc' }));
  await step('update matching version', () => s.update('sa_nodes', { project_id: P, id: 'node_alpha' }, { name: 'alpha2', version: 2 }, { version: 1 }));
  await step('update refused version', () => s.update('sa_nodes', { project_id: P, id: 'node_alpha' }, { name: 'nope' }, { version: 99 }));
  await step('remove delta', () => s.remove('sa_nodes', { project_id: P, id: 'node_delta' }));
  await step('bulk upsert', () => s.bulkUpsert('sa_nodes', [node('node_echo', 'echo', 5), node('node_bravo', 'bravo2', 2)]));
  await step('bulk remove', () => s.bulkRemove('sa_nodes', [{ project_id: P, id: 'node_charlie' }, { project_id: P, id: 'nothing' }]));
  await step('update where', () => s.updateWhere('sa_nodes', { project_id: P, kind: 'props' }, { kind: 'props' }));
  await step('list all by name (no project id)', () => s.list('sa_nodes', { kind: 'props' }, { order: 'name.asc' }));
  await step('list nodes by name', () => s.list('sa_nodes', { project_id: P }, { order: 'name.asc' }));
  await step('get alpha', () => s.get('sa_nodes', { project_id: P, id: 'node_alpha' }));
  await step('insert time points', () => s.bulkUpsert('sa_time_points', [
    { project_id: P, id: 'time_point_0002', order: 2, text: 'b', source_span: {} },
    { project_id: P, id: 'time_point_0001', order: 1, text: 'a', source_span: {} },
  ]));
  await step('list time points', () => s.list('sa_time_points', { project_id: P }, { order: 'order.asc' }));
  await step('list projects by owner', () => s.list('sa_projects', { owner_id: 'user_a' }, { order: 'name.asc' }));
  await step('list sources columns', () => s.list('sa_sources', { project_id: P }, { columns: ['id'] }));
  await step('list bad columns', () => s.list('sa_nodes', { project_id: P }, { columns: ['id'] }));
  return out;
}

test('contract parity: the commit store over memory gives the same results as the memory store', async () => {
  const plain = await scenario(createMemoryStore());
  const commit = await scenario(createCommitStore({ base: strictMemory() }));
  assert.deepEqual(commit, plain);
  assert.ok(plain.some(([label, v]) => label === 'insert project again' && v === 'ERR:CONFLICT'));
});

test('one transaction stores one graph_commit row; a throwing transaction changes nothing and stores nothing', async () => {
  const base = strictMemory();
  const store = createCommitStore({ base });
  await store.insert('sa_projects', { id: P, name: 'Tx', owner_id: 'user_t' });
  assert.equal((await graphRuns(base)).length, 1);

  await store.transaction(P, async () => {
    await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'A', version: 1 });
    await store.insert('sa_flags', { project_id: P, id: 'flag_000001', source: 'system', kind: 't', message: 'm', status: 'open' });
  });
  assert.equal((await graphRuns(base)).length, 2, 'two writes in one transaction = one commit');

  await store.transaction(P, async () => store.get('sa_nodes', { project_id: P, id: 'node_a' }));
  assert.equal((await graphRuns(base)).length, 2, 'a transaction with an empty delta stores nothing');

  await assert.rejects(store.transaction(P, async () => {
    await store.insert('sa_nodes', { project_id: P, id: 'node_b', kind: 'props', name: 'B', version: 1 });
    await store.update('sa_nodes', { project_id: P, id: 'node_a' }, { name: 'changed' });
    throw new Error('BOOM');
  }), /BOOM/);
  assert.equal((await graphRuns(base)).length, 2);
  assert.equal((await store.get('sa_nodes', { project_id: P, id: 'node_a' })).name, 'A');
  assert.equal(await store.get('sa_nodes', { project_id: P, id: 'node_b' }), null);
  await store.flush();
  assert.equal((await base.list('sa_nodes', { project_id: P })).length, 1);
});

test('async work that outlives its transaction starts a fresh durable transaction', async () => {
  const base = strictMemory();
  const store = createCommitStore({ base });
  await store.insert('sa_projects', { id: P, name: 'Async context', owner_id: 'user_async' });

  let releaseChild;
  let finishChild;
  const childGate = new Promise(resolve => { releaseChild = resolve; });
  const childDone = new Promise(resolve => { finishChild = resolve; });
  let signalConcurrentTransaction;
  let releaseConcurrentTransaction;
  const concurrentStarted = new Promise(resolve => { signalConcurrentTransaction = resolve; });
  const concurrentGate = new Promise(resolve => { releaseConcurrentTransaction = resolve; });
  await store.transaction(P, async () => {
    setImmediate(async () => {
      try {
        await childGate;
        await store.transaction(P, async () => {
          await store.insert('sa_nodes', {
            project_id: P, id: 'node_async', kind: 'props', name: 'durable child write', version: 1,
          });
        });
        finishChild();
      } catch (error) {
        finishChild(error);
      }
    });
  });

  assert.equal((await base.list('sa_nodes', { project_id: P })).length, 0, 'child has not run yet');
  const concurrentTransaction = store.transaction(P, async () => {
    signalConcurrentTransaction();
    await concurrentGate;
  });
  await concurrentStarted;
  releaseChild();
  await sleep(10);
  assert.equal((await base.list('sa_nodes', { project_id: P })).length, 0, 'stale child waits for the concurrent transaction lock');
  releaseConcurrentTransaction();
  await concurrentTransaction;
  const childError = await childDone;
  if (childError) throw childError;

  assert.equal((await base.list('sa_nodes', { project_id: P })).length, 1, 'child row reached canonical base');
  assert.equal((await graphRuns(base)).length, 2, 'project creation and child write each have durable commits');
  const reloaded = createCommitStore({ base });
  assert.equal((await reloaded.get('sa_nodes', { project_id: P, id: 'node_async' })).name, 'durable child write');
});

test('after flush the base tables equal the memory copy and every graph_commit record is job 1', async () => {
  const base = strictMemory();
  const store = createCommitStore({ base });
  await store.insert('sa_projects', { id: P, name: 'Flush', owner_id: 'user_f' });
  await store.insert('sa_sources', { project_id: P, id: 'source_0001', text: 'x' });
  await store.insert('sa_time_points', { project_id: P, id: 'time_point_0001', order: 1, text: 't', source_span: {} });
  await store.bulkUpsert('sa_nodes', [
    { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 },
    { project_id: P, id: 'node_b', kind: 'props', name: 'b', version: 1 },
  ]);
  await store.insert('sa_node_versions', { project_id: P, node_id: 'node_a', version: 1, fields: {} });
  await store.insert('sa_edges', { project_id: P, child_id: 'node_a', parent_id: 'node_b', status: 'resolved' });
  await store.insert('sa_workspaces', { project_id: P, id: 'workspace_main', name: 'Main' });
  await store.insert('sa_flags', { project_id: P, id: 'flag_000001', source: 'system', kind: 't', message: 'm', status: 'open' });
  await store.update('sa_nodes', { project_id: P, id: 'node_a' }, { version: 2 });
  await store.bulkRemove('sa_edges', [{ project_id: P, child_id: 'node_a', parent_id: 'node_b' }]);
  await store.flush();

  for (const t of PROJECT_ROWS) {
    const want = sortRows(strip(await projectRows(store, t)));
    const got = sortRows(strip(await projectRows(base, t)));
    assert.deepEqual(got, want, `table ${t}`);
  }
  const runs = await graphRuns(base);
  assert.ok(runs.length >= 1);
  assert.ok(runs.every(r => r.job === 1), 'every record applied');
});

test('group commit: concurrent transactions share sa_runs rows and all resolve with the right rows', async () => {
  const base = strictMemory();
  const slow = { ...base, insert: async (t, r) => { if (t === 'sa_runs') await sleep(40); return base.insert(t, r); } };
  const store = createCommitStore({ base: slow });
  await store.insert('sa_projects', { id: P, name: 'Group', owner_id: 'user_g' });
  const before = (await graphRuns(base)).length;

  const results = await Promise.all([1, 2, 3, 4, 5].map(i =>
    store.insert('sa_nodes', { project_id: P, id: `node_${i}`, kind: 'props', name: `n${i}`, version: 1 })));
  assert.equal(results.length, 5);
  assert.deepEqual(results.map(r => r.id).sort(), ['node_1', 'node_2', 'node_3', 'node_4', 'node_5']);
  const added = (await graphRuns(base)).length - before;
  assert.ok(added >= 1 && added < 5, `5 commits in ${added} sa_runs rows`);

  await store.flush();
  assert.deepEqual(sortRows(strip(await base.list('sa_nodes', { project_id: P }))), sortRows(strip(await store.list('sa_nodes', { project_id: P }))));
  assert.equal((await base.list('sa_nodes', { project_id: P })).length, 5);
});

test('crash: stored commits that were never applied are recovered by a new store, idempotently', async () => {
  const raw = strictMemory();
  const dying = createCommitStore({ base: crashingBase(raw) });
  await dying.insert('sa_projects', { id: P, name: 'Crash', owner_id: 'user_k' });
  await dying.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  await dying.transaction(P, async () => {
    await dying.insert('sa_nodes', { project_id: P, id: 'node_b', kind: 'props', name: 'b', version: 1 });
    await dying.insert('sa_node_versions', { project_id: P, node_id: 'node_a', version: 1, fields: {} });
    await dying.update('sa_nodes', { project_id: P, id: 'node_a' }, { version: 2 });
    await dying.insert('sa_node_versions', { project_id: P, node_id: 'node_a', version: 2, fields: {} });
  });
  const pending = await graphRuns(raw);
  assert.ok(pending.length >= 2 && pending.every(r => r.job === 0), 'durable, not applied');
  assert.equal((await raw.list('sa_nodes', { project_id: P })).length, 0);

  const expected = {};
  for (const t of PROJECT_ROWS) expected[t] = sortRows(strip(await projectRows(dying, t)));

  const alive = createCommitStore({ base: raw });
  const first = await alive.recover();
  assert.equal(first.records, pending.length);
  for (const t of PROJECT_ROWS) assert.deepEqual(sortRows(strip(await projectRows(alive, t))), expected[t], `table ${t}`);
  assert.equal((await projectRows(alive, 'sa_node_versions')).length, 2, 'versions not doubled');

  const second = await alive.recover();
  assert.equal(second.records, 0, 'second recover finds nothing to do');
  for (const t of PROJECT_ROWS) assert.deepEqual(sortRows(strip(await projectRows(alive, t))), expected[t], `table ${t} after second recover`);
  assert.ok((await graphRuns(raw)).every(r => r.job === 1));
});

test('overlay: unapplied project rows are seen by no-project-id reads, and revisions rise per commit', async () => {
  const raw = strictMemory();
  const store = createCommitStore({ base: crashingBase(raw) });
  await store.insert('sa_projects', { id: P, name: 'Before', owner_id: 'user_o' });
  const rev = async () => (await store.list('sa_graph_revisions', { project_id: [P] }))[0]?.revision;
  assert.equal(await rev(), 1);
  await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  assert.equal(await rev(), 2);

  await store.update('sa_projects', { id: P }, { name: 'After' });
  const owned = await store.list('sa_projects', { owner_id: 'user_o' });
  assert.equal(owned.length, 1);
  assert.equal(owned[0].name, 'After');
  assert.equal(await rev(), 3);
  assert.equal((await raw.get('sa_projects', { id: P })).name, 'Before', 'base has not received the update');
  assert.equal((await store.list('sa_nodes', { kind: 'props' })).map(n => n.id).join(), 'node_a');
  assert.equal((await raw.list('sa_graph_revisions', { project_id: P })).length, 0, 'revisions are never written to the base');
});

test('ordering and limits through the commit store match supabase.mjs over the same database', async () => {
  const fake = createFakePostgrest();
  const sb = createSupabaseStore({ url: 'https://example.supabase.co', key: 'sb_secret_test', fetchImpl: fake.fetchImpl });
  await sb.insert('sa_projects', { id: P, name: 'Order', owner_id: 'user_x' });
  await sb.bulkUpsert('sa_nodes', [
    { project_id: P, id: 'node_a', kind: 'props', name: 'delta', version: 2 },
    { project_id: P, id: 'node_b', kind: 'props', name: 'alpha', version: 3 },
    { project_id: P, id: 'node_c', kind: 'props', name: 'charlie', version: 2 },
    { project_id: P, id: 'node_d', kind: 'props', name: 'bravo', version: 1 },
  ]);
  await sb.insert('sa_sources', { project_id: P, id: 'source_0001', text: 'x' });
  const cs = createCommitStore({ base: sb });
  const queries = [
    ['sa_nodes', { project_id: P }, { order: 'version.desc' }],
    ['sa_nodes', { project_id: P }, { order: 'name.asc', limit: 2 }],
    ['sa_nodes', { project_id: P }, { order: 'name.desc,id.asc' }],
    ['sa_nodes', { project_id: P, kind: 'props' }, { order: 'version.asc' }],
  ];
  for (const [t, where, o] of queries.slice(0, 4)) assert.deepEqual(await cs.list(t, where, o), await sb.list(t, where, o), `${t} ${JSON.stringify(o)}`);
  // the fake ignores select, so only the commit side is checked for columns (PostgREST returns just the picked columns)
  assert.deepEqual(await cs.list('sa_sources', { project_id: P }, { columns: ['id'], order: 'id.desc' }), [{ id: 'source_0001' }]);
  await assert.rejects(cs.list('sa_nodes', { project_id: P }, { limit: -1 }), /STORE_INVALID_LIMIT/);
  assert.deepEqual(await cs.list('sa_nodes', { project_id: P }, { limit: 0 }), []);
});

test('canonical graph readback waits for applied commits and reads the backing tables', async () => {
  const raw = strictMemory();
  let releaseNodes, nodeWriteStarted = false;
  const gate = new Promise(resolve => { releaseNodes = resolve; });
  const slow = {
    ...raw,
    async bulkUpsert(table, rows) {
      if (table === 'sa_nodes') {
        nodeWriteStarted = true;
        await gate;
      }
      return raw.bulkUpsert(table, rows);
    },
  };
  const store = createCommitStore({ base: slow, log: () => {} });
  await store.insert('sa_projects', { id: P, name: 'Readback', owner_id: 'user_readback' });
  await store.insert('sa_nodes', { project_id: P, id: 'node_saved', kind: 'props', name: 'saved', version: 1 });
  while (!nodeWriteStarted) await sleep(1);

  const pending = await store.canonicalGraphReadback(P, { waitMs: 5 });
  assert.equal(pending.status, 'pending');
  assert.ok(pending.pending_commits > 0);

  releaseNodes();
  await store.flush();
  const saved = await store.canonicalGraphReadback(P);
  assert.equal(saved.status, 'saved');
  assert.deepEqual(saved.counts, { nodes: 1, edges: 0, time_points: 0, sources: 0 });
  assert.equal(saved.pending_commits, 0);
});

// A base that refuses time-point upserts the way PostgREST refuses a column the table does not have, until accept().
const LANE_DETAIL = "Could not find the 'lane' column of 'sa_time_points' in the schema cache";
function rejectingBase() {
  const raw = strictMemory();
  let rejecting = true;
  const base = {
    ...raw,
    async bulkUpsert(table, rows) {
      if (rejecting && table === 'sa_time_points') throw Object.assign(new Error('STORE_ERROR'), { status: 400, detail: LANE_DETAIL });
      return raw.bulkUpsert(table, rows);
    },
  };
  return { raw, base, accept: () => { rejecting = false; } };
}
const applyAttempts = (store, p) => store.stats().apply_errors[p]?.attempts ?? 0;
// The retry sleep does not hold the process open (right for a server), so the test does while it waits.
async function flushHeld(store) {
  const hold = setInterval(() => {}, 100);
  try { await store.flush(); } finally { clearInterval(hold); }
}

test('a save the base rejects says why: log and readback carry status and detail, attempts grow, and it clears once the base accepts', async () => {
  const { raw, base, accept } = rejectingBase();
  const events = [];
  const store = createCommitStore({ base, log: e => events.push(e), retryDelayMs: () => 5 });
  await store.insert('sa_projects', { id: P, name: 'Stuck', owner_id: 'user_stuck' });
  await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  await store.insert('sa_time_points', { project_id: P, id: 'time_point_0001', order: 1, text: 't', source_span: {}, lane: 'main' });
  while (applyAttempts(store, P) < 3) await sleep(2);

  const failed = events.filter(e => e.event === 'commit_apply_failed');
  assert.ok(failed.length >= 3);
  assert.deepEqual(failed[0], { event: 'commit_apply_failed', project_id: P, attempt: 0, error: 'STORE_ERROR', status: 400, detail: LANE_DETAIL });

  const first = await store.canonicalGraphReadback(P, { waitMs: 5 });
  assert.equal(first.status, 'pending');
  assert.ok(first.pending_commits > 0);
  assert.equal(first.counts, null);
  assert.equal(first.apply_error.detail, LANE_DETAIL);
  assert.equal(first.apply_error.status, 400);
  assert.ok(first.apply_error.attempts >= 3);
  assert.ok(Date.parse(first.apply_error.since) <= Date.now());
  assert.deepEqual(Object.keys(store.stats().apply_errors), [P]);
  assert.equal(persistenceError(first).persistence_error.message,
    `The graph is built but its save to the database is being rejected: ${LANE_DETAIL}. It will retry; a schema or migration fix is needed.`);
  assert.match(persistenceError(first).persistence_error.next_action, /story_atom_graph_save_recover/);
  assert.deepEqual(persistenceError({ ...first, apply_error: { ...first.apply_error, attempts: 2 } }), {}, 'not before the third failed attempt');

  while (applyAttempts(store, P) <= first.apply_error.attempts) await sleep(2);
  const later = await store.canonicalGraphReadback(P, { waitMs: 5 });
  assert.ok(later.apply_error.attempts > first.apply_error.attempts, 'attempts grow while it keeps retrying');
  assert.equal(later.apply_error.since, first.apply_error.since, 'since is the first failure');
  assert.equal((await raw.list('sa_time_points', { project_id: P })).length, 0);

  accept();
  await flushHeld(store);
  const saved = await store.canonicalGraphReadback(P);
  assert.equal(saved.status, 'saved');
  assert.equal(saved.apply_error, undefined);
  assert.deepEqual(saved.counts, { nodes: 1, edges: 0, time_points: 1, sources: 0 });
  assert.deepEqual(store.stats().apply_errors, {});
  assert.deepEqual(persistenceError(saved), {});
  assert.equal(events.at(-1).event, 'commit_applied');
  assert.ok((await graphRuns(raw)).every(r => r.job === 1));
});

test('story_atom_run tells the agent why a built graph is still persistence_pending, and drops the reason once it is saved', async () => {
  const { base, accept } = rejectingBase();
  const store = createCommitStore({ base, retryDelayMs: () => 5 });
  const user = (await createUser(store, { name: 'Stuck Agent' })).id;
  const project_id = (await createProject(store, { owner_id: user, name: 'Stuck Graph' })).id;
  await store.insert('sa_nodes', { project_id, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  await store.insert('sa_time_points', { project_id, id: 'time_point_0001', order: 1, text: 't', source_span: {}, lane: 'main' });
  const run = 'run_stuck_build';
  await store.insert('sa_runs', { id: run, project_id, kind: 'pregraph_build', status: 'done', job: 1, jobs: 1,
    result: { workflow_graph_status: 'satisfied', graph_status: 'persistence_pending' }, error: null, finished_at: null });
  while (applyAttempts(store, project_id) < 3) await sleep(2);

  const stuck = await callTool({ store }, user, 'story_atom_run', { run });
  assert.equal(stuck.graph_status, 'persistence_pending');
  assert.equal(stuck.graph_readback.status, 'pending');
  assert.equal(stuck.persistence_error.detail, LANE_DETAIL);
  assert.equal(stuck.persistence_error.status, 400);
  assert.ok(stuck.persistence_error.attempts >= 3);
  assert.equal(stuck.persistence_error.since, stuck.graph_readback.apply_error.since);
  assert.match(stuck.persistence_error.message, /save to the database is being rejected: Could not find the 'lane' column/);
  assert.deepEqual(stuck.result.persistence_error, stuck.persistence_error);

  accept();
  await flushHeld(store);
  const healed = await callTool({ store }, user, 'story_atom_run', { run });
  assert.equal(healed.graph_status, 'satisfied');
  assert.equal(healed.graph_readback.status, 'saved');
  assert.equal(healed.persistence_error, undefined);
  assert.equal('persistence_error' in healed.result, false);
  const readback = await callTool({ store }, user, 'story_atom_graph_readback', { project_id });
  assert.equal(readback.status, 'saved');
  assert.equal(readback.persistence_error, undefined);
});

test('graph_save_recover: orphaned durable commits (no applier running in this process) are applied by an agent call', async () => {
  const raw = strictMemory();
  const dying = createCommitStore({ base: crashingBase(raw), retryDelayMs: () => 60000 });
  await dying.insert('sa_projects', { id: P, name: 'Orphan', owner_id: 'user_orphan' });
  await dying.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  await dying.insert('sa_time_points', { project_id: P, id: 'time_point_0001', order: 1, text: 't', source_span: {} });
  assert.ok((await graphRuns(raw)).every(r => r.job === 0), 'durable, not applied');
  assert.equal((await raw.list('sa_nodes', { project_id: P })).length, 0);

  // A new store over the same base, without its start-up recover(): readback can only report pending today.
  const alive = createCommitStore({ base: raw });
  const before = await alive.canonicalGraphReadback(P, { waitMs: 5 });
  assert.equal(before.status, 'pending');

  const out = await callTool({ store: alive }, 'user_orphan', 'story_atom_graph_save_recover', { project_id: P });
  assert.equal(out.recovery.outcome, 'applied');
  assert.ok(out.recovery.records > 0);
  assert.equal(out.status, 'saved');
  assert.equal(out.graph_status, 'satisfied');
  assert.match(out.next_action, /saved and readable/);
  assert.equal(out.counts.nodes, 1);
  assert.equal(out.counts.time_points, 1);
  assert.ok((await graphRuns(raw)).every(r => r.job === 1));
});

test('graph_save_recover: a sleeping retry loop is woken instead of waiting out its backoff', async () => {
  const { base, accept } = rejectingBase();
  const store = createCommitStore({ base, retryDelayMs: () => 60000 });
  await store.insert('sa_projects', { id: P, name: 'Sleeping', owner_id: 'user_sleep' });
  await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  await store.insert('sa_time_points', { project_id: P, id: 'time_point_0001', order: 1, text: 't', source_span: {}, lane: 'main' });
  while (applyAttempts(store, P) < 1) await sleep(2);
  accept();
  const t0 = Date.now();
  const out = await store.recoverProject(P);
  assert.equal(out.outcome, 'already_retrying');
  assert.equal(out.woken, true);
  await flushHeld(store);
  assert.ok(Date.now() - t0 < 5000, 'the wake cut the 60s backoff');
  assert.equal((await store.canonicalGraphReadback(P)).status, 'saved');
});

test('onCommit fires once per durable commit; an excluded project goes straight to base with no sa_runs rows', async () => {
  const base = strictMemory();
  const X = 'project_excluded';
  const store = createCommitStore({ base, enabled: p => p !== X });
  const calls = [];
  store.onCommit = p => calls.push(p);
  await store.insert('sa_projects', { id: P, name: 'On', owner_id: 'user_c' });
  await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  await store.transaction(P, async () => {
    await store.insert('sa_nodes', { project_id: P, id: 'node_b', kind: 'props', name: 'b', version: 1 });
    await store.insert('sa_nodes', { project_id: P, id: 'node_c', kind: 'props', name: 'c', version: 1 });
  });
  await store.transaction(P, async () => {});
  assert.deepEqual(calls, [P, P, P]);

  const runsBefore = (await graphRuns(base)).length;
  await store.insert('sa_projects', { id: X, name: 'Ex', owner_id: 'user_c' });
  await store.insert('sa_nodes', { project_id: X, id: 'node_x', kind: 'props', name: 'x', version: 1 });
  assert.equal(calls.length, 3);
  assert.equal((await graphRuns(base)).length, runsBefore);
  assert.equal((await base.list('sa_nodes', { project_id: X })).length, 1);
  assert.equal((await store.get('sa_nodes', { project_id: X, id: 'node_x' })).name, 'x');
});

test('full flow: the plain store and the commit store leave identical project rows in the base', async () => {
  async function flow(store, wrap) {
    const tx = (project_id, fn) => (wrap ? store.transaction(project_id, fn) : fn());
    const { project_id } = await projectWithTimePoints(6, store);
    const at = ['time_point_0001'];
    await tx(project_id, () => submitForm(store, { project_id, kind: 'characters', entries: [{ name: 'Evan Mercer', description: 'bartender', confidence: 1, appearance: 'black hair', marks: [], time_points: at }] }));
    await tx(project_id, () => submitForm(store, { project_id, kind: 'goals', entries: [{ name: 'Escape', born_from: ['character_evan_mercer'], time_points: at }] }));
    await tx(project_id, () => submitForm(store, { project_id, kind: 'tone', entries: [{ name: 'Bleak', born_from: ['genre_noir'], time_points: at }] }));
    await tx(project_id, () => submitForm(store, { project_id, kind: 'genre', entries: [{ name: 'Noir' }] }));
    await tx(project_id, () => submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan_mercer', expected_version: 1, appearance: 'red hair' }] }));
    await tx(project_id, () => submitForm(store, { project_id, kind: 'characters', entries: [{ node: 'character_evan_mercer', expected_version: 1, appearance: 'blond' }] }));
    await tx(project_id, () => markLivingStageComplete(store, project_id, '2026-01-01T00:00:00.000Z'));
    await tx(project_id, () => submitForm(store, { project_id, kind: 'props', entries: [{ name: 'Lighter', time_points: at }] }));
    return project_id;
  }
  const plain = createMemoryStore();
  const plainId = await flow(plain, false);

  const base = strictMemory();
  const commit = createCommitStore({ base });
  const commitId = await flow(commit, true);
  await commit.flush();
  assert.notEqual(commitId, plainId, 'independent projects receive independent opaque identities');

  for (const t of PROJECT_ROWS) {
    const normalize = rows => rows.map(row => ({ ...row, ...(t === 'sa_projects'
      ? { id: 'project_identity', identity_id: 'project_identity' }
      : { project_id: 'project_identity' }) }));
    assert.deepEqual(sortRows(strip(normalize(await projectRows(base, t, commitId)))), sortRows(strip(normalize(await projectRows(plain, t, plainId)))), `table ${t}`);
  }
  assert.ok((await plain.list('sa_nodes', { project_id: plainId })).length >= 4);
});

test('two transactions on different projects can each list across projects without deadlock', async () => {
  const store = createCommitStore({ base: strictMemory() });
  const A = 'project_dl_a', B = 'project_dl_b';
  await store.insert('sa_projects', { id: A, name: 'A', owner_id: 'user_dl' });
  await store.insert('sa_projects', { id: B, name: 'B', owner_id: 'user_dl' });
  // Both transactions hold their own project before either lists, so a cross-project lock would hang here.
  let inside = 0, open;
  const bothInside = new Promise(resolve => { open = resolve; });
  const run = p => store.transaction(p, async () => {
    if (++inside === 2) open();
    await bothInside;
    await sleep(0);
    return store.list('sa_projects', { owner_id: 'user_dl' }, { order: 'id.asc' });
  });
  const timeout = new Promise((_, reject) => { const t = setTimeout(() => reject(new Error('DEADLOCK')), 2000); t.unref?.(); });
  const [ra, rb] = await Promise.race([Promise.all([run(A), run(B)]), timeout]);
  assert.deepEqual(ra.map(r => r.id), [A, B]);
  assert.deepEqual(rb.map(r => r.id), [A, B]);
});

test('ownerOf reads the owner without loading a copy, and is null for a missing project', async () => {
  const base = strictMemory();
  await base.insert('sa_projects', { id: P, name: 'Owner', owner_id: 'user_own' });
  const store = createCommitStore({ base });
  assert.equal(await store.ownerOf(P), 'user_own');
  assert.equal(await store.ownerOf('project_missing'), null);
  assert.deepEqual(store.stats().loaded, [], 'no copy loaded by ownerOf');
  await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  assert.deepEqual(store.stats().loaded, [P]);
  assert.equal(await store.ownerOf(P), 'user_own');
});

test('idle eviction: a project with no transaction for idleMs leaves stats().loaded and reloads correct rows', async () => {
  const base = strictMemory();
  const store = createCommitStore({ base, idleMs: 50 });
  await store.insert('sa_projects', { id: P, name: 'Idle', owner_id: 'user_i' });
  await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  await store.flush();
  assert.deepEqual(store.stats().loaded, [P]);
  await sleep(150);
  assert.deepEqual(store.stats().loaded, [], 'evicted after idle');
  assert.equal((await store.get('sa_nodes', { project_id: P, id: 'node_a' })).name, 'a');
  assert.deepEqual(store.stats().loaded, [P], 'reloaded on read');
  assert.deepEqual(sortRows(strip(await store.list('sa_nodes', { project_id: P }))), sortRows(strip(await base.list('sa_nodes', { project_id: P }))));
  assert.equal((await store.list('sa_graph_revisions', { project_id: [P] }))[0].revision, 2, 'revision survives the reload');
});

test('new project through the commit store: the FK-strict base takes its commit records and flush writes the rows', async () => {
  const base = strictMemory();
  const store = createCommitStore({ base });
  await store.transaction(P, async () => {
    await store.insert('sa_projects', { id: P, name: 'New', owner_id: 'user_n' });
    await store.insert('sa_time_points', { project_id: P, id: 'time_point_0001', order: 1, text: 't', source_span: {} });
  });
  await store.transaction(P, async () => {
    await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  });
  await store.flush();
  assert.equal((await base.get('sa_projects', { id: P })).name, 'New');
  assert.equal((await base.list('sa_time_points', { project_id: P })).length, 1);
  assert.equal((await base.list('sa_nodes', { project_id: P })).length, 1);
  const commits = await graphRuns(base);
  assert.ok(commits.length >= 2 && commits.every(r => r.project_id === P && r.job === 1), 'records carry project_id and are applied');
});

test('sa_runs reads hide graph_commit records unless asked by kind; limit applies after the filter', async () => {
  const base = strictMemory();
  const store = createCommitStore({ base });
  await store.insert('sa_projects', { id: P, name: 'Runs', owner_id: 'user_r' });
  await store.insert('sa_nodes', { project_id: P, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  await store.insert('sa_runs', { id: 'run_plain_1', project_id: P, kind: 'submit', status: 'done', job: 1, jobs: 1, result: {}, error: null, finished_at: null });
  await store.flush();
  const commits = await graphRuns(base);
  assert.ok(commits.length >= 2);
  assert.deepEqual((await store.list('sa_runs', { project_id: P })).map(r => r.id), ['run_plain_1']);
  assert.deepEqual((await store.list('sa_runs', { project_id: P }, { limit: 1 })).map(r => r.id), ['run_plain_1']);
  assert.equal((await store.list('sa_runs', { kind: 'graph_commit' })).length, commits.length);
  assert.equal(await store.get('sa_runs', { id: commits[0].id }), null);
  assert.equal((await store.get('sa_runs', { id: 'run_plain_1' })).kind, 'submit');
});

test('crash: one project that cannot apply does not stop recovery; the others apply and it retries by itself', async () => {
  const raw = strictMemory();
  const BAD = 'project_bad', GOOD = 'project_good';
  const dying = createCommitStore({ base: crashingBase(raw) });
  for (const p of [BAD, GOOD]) {
    await dying.insert('sa_projects', { id: p, name: p, owner_id: 'user_k' });
    await dying.insert('sa_nodes', { project_id: p, id: 'node_a', kind: 'props', name: 'a', version: 1 });
  }
  let broken = true;
  const guard = fn => async (...args) => {
    if (broken && JSON.stringify(args).includes(BAD)) throw new Error('COLUMN_MISSING');
    return fn(...args);
  };
  const base = { ...raw, bulkUpsert: guard(raw.bulkUpsert), bulkRemove: guard(raw.bulkRemove), updateWhere: guard(raw.updateWhere) };
  const events = [];
  const alive = createCommitStore({ base, log: e => events.push(e) });
  const out = await alive.recover();
  assert.deepEqual(out.failed, [BAD]);
  assert.equal((await raw.list('sa_nodes', { project_id: GOOD })).length, 1, 'the healthy project applied');
  assert.equal((await raw.list('sa_nodes', { project_id: BAD })).length, 0);
  assert.ok(events.some(e => e.event === 'commit_recover_project_failed' && e.project_id === BAD));
  broken = false;
  // The retry sleep does not hold the process open (right for a server), so the test does while it waits.
  const hold = setInterval(() => {}, 100);
  try { await alive.flush(); } finally { clearInterval(hold); }
  assert.equal((await raw.list('sa_nodes', { project_id: BAD })).length, 1, 'it heals once the cause is fixed');
  assert.equal((await graphRuns(raw)).filter(r => r.job === 0).length, 0);
});
