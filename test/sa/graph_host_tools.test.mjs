// EXTERNAL GRAPH host tools (story_atom_graph_build / story_atom_graph_status) and the service identity
// (SERVICE_TOKEN + X-User-Id). The Studio op is a fetch stand-in: no network, every call is recorded.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../../service/sa/store/memory.mjs';
import { createApp } from '../../service/app.mjs';
import { findOrCreateUser, createProject } from '../../service/sa/projects.mjs';
import { callTool } from '../../service/sa/tools.mjs';
import { listRuns, sweepInterruptedRuns } from '../../service/sa/runs.mjs';
import { startStoryAtom, listen, SERVICE_TOKEN } from '../helpers/sa_server.mjs';

const OP = 'http://studio-op.test';
const RUN = 'run_20261024_120000_000001';
const ROW = 'graph_run20261024120000000001';   // sa_runs.id derived from RUN (graph-service graphRowId)
const PROJECT = 'project_stark_tower';
// sa_is_id and the sa_runs status check, as in supabase/migrations/20261019000100_sa_core.sql
const SA_ID = /^[a-z][a-z0-9]*(_[a-z0-9]+)*$/;
const SA_RUN_STATUS = ['running', 'done', 'failed'];

// a graph sa_runs row as the service writes it for a run this user started (status is the stored, schema-valid one)
const seedRun = (store, user, status = 'running', project_id = PROJECT) =>
  store.insert('sa_runs', { id: ROW, kind: 'graph', project_id, status, job: 0, jobs: null, error: null, finished_at: null,
    result: { user_id: user, op_run_id: RUN, op_status: status } });

// a stand-in for the Studio op's internal pregraph route: records each call, answers with the next queued answer
function fakeOp(answers = []) {
  const calls = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({ url: String(url), method: init.method, auth: init.headers?.authorization, body: init.body ? JSON.parse(init.body) : null });
    const a = answers.shift();
    if (!a) throw new Error('unexpected op call');
    if (a instanceof Error) throw a;
    return new Response(JSON.stringify(a.body ?? {}), { status: a.status ?? 200, headers: { 'content-type': 'application/json' } });
  };
  return { calls, graph: { url: OP, serviceToken: SERVICE_TOKEN, fetchImpl } };
}

const svcCall = async (base, headers, name, args = {}) => {
  const r = await fetch(base + '/mcp', { method: 'POST', headers: { 'content-type': 'application/json', ...headers },
    body: JSON.stringify({ jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: args } }) });
  return { status: r.status, body: await r.json().catch(() => null) };
};

test('identify: SERVICE_TOKEN + X-User-Id acts as that user; without X-User-Id, with a malformed id, or with a wrong bearer it is refused', async () => {
  const sa = await startStoryAtom();
  try {
    const bruce = await sa.signIn('Bruce Wayne');
    const tony = await sa.signIn('Tony Stark');
    const asBruce = { authorization: 'Bearer ' + SERVICE_TOKEN, 'x-user-id': bruce.user };
    const created = await svcCall(sa.url, asBruce, 'story_atom_projects', { action: 'create', name: 'Wayne Manor' });
    assert.equal(created.status, 200);
    assert.equal(created.body.result.isError, undefined);
    const mine = await sa.call(bruce.token, 'story_atom_projects', { action: 'list' });
    assert.deepEqual(mine.projects.map(p => p.name), ['Wayne Manor'], 'the service call wrote as the named user');
    assert.deepEqual((await sa.call(tony.token, 'story_atom_projects', { action: 'list' })).projects, [], 'and no other user sees it');

    assert.equal((await svcCall(sa.url, { authorization: 'Bearer ' + SERVICE_TOKEN }, 'story_atom_skill')).status, 401, 'no X-User-Id');
    assert.equal((await svcCall(sa.url, { authorization: 'Bearer ' + SERVICE_TOKEN, 'x-user-id': 'not a user' }, 'story_atom_skill')).status, 401, 'malformed X-User-Id');
    assert.equal((await svcCall(sa.url, { authorization: 'Bearer story_atom_token_forged_0123456789' }, 'story_atom_skill')).status, 401, 'a forged bearer');
    assert.equal((await svcCall(sa.url, { authorization: 'Bearer ' + bruce.token, 'x-user-id': tony.user }, 'story_atom_skill')).status, 200,
      'a normal OAuth token still works, and an X-User-Id on it is ignored');
    assert.equal((await sa.call(bruce.token, 'story_atom_projects', { action: 'list' })).projects.length, 1, 'OAuth identity unchanged');
  } finally { await sa.close(); }
});

test('identify: SA_DEV_USER behaviour is unchanged (dev user without a SERVICE_TOKEN; refused once SERVICE_TOKEN is set)', async () => {
  const store = createMemoryStore();
  const dev = await listen(createApp({ store, env: { SA_DEV_USER: 'user_dev_nik' } }));
  const withToken = await listen(createApp({ store, env: { SA_DEV_USER: 'user_dev_nik', SERVICE_TOKEN } }));
  try {
    const open = await svcCall(dev.url, {}, 'story_atom_projects', { action: 'create', name: 'Dev Project' });
    assert.equal(open.status, 200);
    assert.equal(open.body.result.isError, undefined, 'SA_DEV_USER signs in without a bearer');
    assert.equal((await svcCall(withToken.url, {}, 'story_atom_skill')).status, 401, 'SERVICE_TOKEN set: no dev fallback');
  } finally { await dev.close(); await withToken.close(); }
});

test('story_atom_graph_build forwards body + service token to the op, returns run_id at once, and mirrors an sa_runs kind graph row', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const harry = await findOrCreateUser(store, { name: 'Harry Potter' });
  const op = fakeOp([{ body: { run_id: RUN, project_id: PROJECT, status: 'running' } }, { body: { run_id: RUN + '_b', project_id: PROJECT, status: 'running' } }]);
  const out = await callTool({ store, deps: { graph: op.graph } }, tony.id, 'story_atom_graph_build', { name: 'Stark Tower', text: 'Tony Stark walks into the lab.' });
  assert.deepEqual(out, { run_id: RUN, project_id: PROJECT, status: 'running', poll: 'story_atom_graph_status' });
  assert.equal(op.calls.length, 1);
  assert.equal(op.calls[0].url, OP + '/studio-internal/pregraph');
  assert.equal(op.calls[0].method, 'POST');
  assert.equal(op.calls[0].auth, 'Bearer ' + SERVICE_TOKEN);
  assert.deepEqual(op.calls[0].body, { user_id: tony.id, email: 'tony@example.com', name: 'Stark Tower', text: 'Tony Stark walks into the lab.' });

  const row = await store.get('sa_runs', { id: ROW });
  assert.deepEqual([row.kind, row.status, row.project_id, row.result.user_id], ['graph', 'running', PROJECT, tony.id]);
  assert.deepEqual([row.result.op_run_id, row.result.op_status], [RUN, 'running'], 'the op id is kept verbatim in the result');
  assert.equal((await listRuns(store, PROJECT)).some(r => r.status === 'running'), false,
    'a graph run must not look like ingest work to story_atom_next');

  await callTool({ store, deps: { graph: op.graph } }, harry.id, 'story_atom_graph_build', { text: 'Harry Potter opens a letter.' });
  assert.equal('email' in op.calls[1].body, false, 'no email is sent when the store has none');
});

test('story_atom_graph_build reads a source_path or file the way story_atom_start does, then sends the text', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const op = fakeOp([{ body: { run_id: RUN, project_id: PROJECT, status: 'running' } }, { body: { run_id: RUN, project_id: PROJECT, status: 'running' } }]);
  const read = [];
  const deps = { graph: op.graph, getDocument: async file => { read.push(file); return { text: 'Tony Stark reads the file.' }; } };
  await callTool({ store, deps }, tony.id, 'story_atom_graph_build', { source_path: 'https://example.com/scripts/stark.txt' });
  await callTool({ store, deps }, tony.id, 'story_atom_graph_build', { file: { file_id: 'file_1', download_url: 'https://files.example.com/f1', file_name: 'stark.txt' } });
  assert.equal(read[0].download_url, 'https://example.com/scripts/stark.txt');
  assert.equal(read[1].file_id, 'file_1');
  assert.deepEqual([op.calls[0].body.text, op.calls[1].body.text], ['Tony Stark reads the file.', 'Tony Stark reads the file.']);
});

test('story_atom_graph_build refuses an empty request and a resume of someone else\'s run before calling the op', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const harry = await findOrCreateUser(store, { name: 'Harry Potter' });
  const op = fakeOp([{ body: { run_id: RUN, project_id: PROJECT, status: 'failed', resumable: true } }]);
  await assert.rejects(callTool({ store, deps: { graph: op.graph } }, tony.id, 'story_atom_graph_build', {}), /MISSING_SOURCE/);
  await callTool({ store, deps: { graph: op.graph } }, tony.id, 'story_atom_graph_build', { text: 'Tony Stark builds a suit.' });
  await assert.rejects(callTool({ store, deps: { graph: op.graph } }, harry.id, 'story_atom_graph_build', { run_id: RUN }), /NO_SUCH_RUN/);
  await assert.rejects(callTool({ store, deps: { graph: op.graph } }, tony.id, 'story_atom_graph_build', { run_id: 'run_never_started' }), /NO_SUCH_RUN/);
  assert.equal(op.calls.length, 1, 'only the first, owned call reached the op');
});

test('story_atom_graph_status forwards with user_id and maps running, resumable and done to next; the owner only', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const harry = await findOrCreateUser(store, { name: 'Harry Potter' });
  const op = fakeOp([
    { body: { run_id: RUN, project_id: PROJECT, status: 'running' } },
    { body: { run_id: RUN, project_id: PROJECT, status: 'running', stage: 'time_graph', progress: { time_points_saved: 4, time_points_total: 25 }, done: false, resumable: false } },
    { body: { run_id: RUN, project_id: PROJECT, status: 'interrupted', done: false, resumable: true } },
    { body: { run_id: RUN, project_id: PROJECT, status: 'done', done: true, resumable: false } },
  ]);
  const graph = { deps: { graph: op.graph } };
  await callTool({ store, ...graph }, tony.id, 'story_atom_graph_build', { text: 'Tony Stark builds a suit.' });

  const running = await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: RUN });
  assert.equal(running.next, 'poll again in 15 s');
  assert.equal(running.run_id, RUN);
  assert.equal((await store.get('sa_runs', { id: ROW })).status, 'running');
  const polled = op.calls[1];
  assert.equal(polled.method, 'GET');
  assert.equal(polled.url, `${OP}/studio-internal/pregraph/${RUN}?user_id=${tony.id}`);
  assert.equal(polled.auth, 'Bearer ' + SERVICE_TOKEN);

  const resumable = await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: RUN });
  assert.equal(resumable.next, 'resumable: call story_atom_graph_build with run_id');
  assert.equal((await store.get('sa_runs', { id: ROW })).status, 'failed', 'interrupted is a resumable end state: stored failed');
  assert.equal((await store.get('sa_runs', { id: ROW })).result.op_status, 'interrupted');

  const done = await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: RUN });
  assert.equal(done.next, 'done: read story_atom_graph');
  assert.equal((await store.get('sa_runs', { id: ROW })).status, 'done');

  await assert.rejects(callTool({ store, ...graph }, harry.id, 'story_atom_graph_status', { run_id: RUN }), /NO_SUCH_RUN/);
  assert.equal(op.calls.length, 4, 'the foreign status read never reached the op');
});

test('graph host tools: service unavailable (env unset, unreachable, 5xx) is GRAPH_SERVICE_UNAVAILABLE, never a silent fallback', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const unset = fakeOp();
  await assert.rejects(callTool({ store, deps: { graph: { ...unset.graph, url: '', serviceToken: '' } } }, tony.id, 'story_atom_graph_build', { text: 'x' }),
    /GRAPH_SERVICE_UNAVAILABLE/);
  await seedRun(store, tony.id);
  await assert.rejects(callTool({ store, deps: { graph: { ...unset.graph, url: '' } } }, tony.id, 'story_atom_graph_status', { run_id: RUN }), /GRAPH_SERVICE_UNAVAILABLE/);
  assert.equal(unset.calls.length, 0, 'nothing is sent when the service is not configured');

  const unreachable = fakeOp([new TypeError('fetch failed')]);
  await assert.rejects(callTool({ store, deps: { graph: unreachable.graph } }, tony.id, 'story_atom_graph_build', { text: 'x' }), /GRAPH_SERVICE_UNAVAILABLE/);
  const broken = fakeOp([{ status: 503, body: { error: 'down' } }]);
  await assert.rejects(callTool({ store, deps: { graph: broken.graph } }, tony.id, 'story_atom_graph_build', { text: 'x' }), /GRAPH_SERVICE_UNAVAILABLE/);
  assert.equal((await store.list('sa_runs', { kind: 'graph' })).length, 1, 'only the seeded row: the failed builds created none');

  const sa = await startStoryAtom({ deps: { graph: { url: '', serviceToken: '' } } });
  try {
    const bruce = await sa.signIn('Bruce Wayne');
    const r = await sa.call(bruce.token, 'story_atom_graph_build', { text: 'Bruce Wayne walks home.' });
    assert.equal(r.error.code, 'GRAPH_SERVICE_UNAVAILABLE');
    assert.equal(r.error.stage, 'internal');
  } finally { await sa.close(); }
});

test('tools/list serves story_atom_graph_build and story_atom_graph_status with their schemas', async () => {
  const sa = await startStoryAtom();
  try {
    const tools = (await sa.mcp(null, 'tools/list', {})).tools;
    const build = tools.find(t => t.name === 'story_atom_graph_build');
    const status = tools.find(t => t.name === 'story_atom_graph_status');
    assert.ok(build && status, 'both tools are listed');
    assert.deepEqual(Object.keys(build.inputSchema.properties).sort(), ['file', 'name', 'project_id', 'run_id', 'source_path', 'text']);
    assert.equal(build.inputSchema.anyOf.length, 5);
    assert.deepEqual(build._meta['openai/fileParams'], ['file']);
    assert.deepEqual(status.inputSchema.required, ['run_id']);
    assert.equal(status.inputSchema.additionalProperties, false);
    assert.match(status.description, /done: read story_atom_graph/);
  } finally { await sa.close(); }
});

test('story_atom_graph_status: a run that ended without success and cannot resume says so, and stores that status', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const ended = [
    { status: 'blocked', blocked_reason: 'budget_cap', resumable: false },
    { status: 'stopped', resumable: false },
    { status: 'failed', resumable: false },
    { status: 'expired', resumable: false },
    { status: 'needs_repair', resumable: false },
  ];
  const op = fakeOp(ended.map(v => ({ body: { run_id: RUN, project_id: PROJECT, done: false, ...v } })));
  const graph = { deps: { graph: op.graph } };
  await seedRun(store, tony.id);

  const blocked = await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: RUN });
  assert.equal(blocked.next, 'ended: blocked (budget_cap); call story_atom_graph_build without run_id for a new run');
  assert.equal((await store.get('sa_runs', { id: ROW })).status, 'failed');
  assert.equal((await store.get('sa_runs', { id: ROW })).result.op_status, 'blocked');

  for (const v of ended.slice(1)) {
    const r = await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: RUN });
    assert.equal(r.next, `ended: ${v.status}; call story_atom_graph_build without run_id for a new run`, v.status);
    assert.equal((await store.get('sa_runs', { id: ROW })).status, 'failed', v.status);
    assert.equal((await store.get('sa_runs', { id: ROW })).result.op_status, v.status);
  }
  assert.equal(op.calls.length, ended.length);
});

test('story_atom_graph_status: a blocked run that can resume still says resumable, and an interrupted run still says poll', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const op = fakeOp([
    { body: { run_id: RUN, project_id: PROJECT, status: 'blocked', blocked_reason: 'network', done: false, resumable: true } },
    { body: { run_id: RUN, project_id: PROJECT, status: 'interrupted', done: false, resumable: false } },
  ]);
  const graph = { deps: { graph: op.graph } };
  await seedRun(store, tony.id);
  assert.equal((await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: RUN })).next, 'resumable: call story_atom_graph_build with run_id');
  assert.equal((await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: RUN })).next, 'poll again in 15 s');
});

test('story_atom_graph_build with a project_id runs outside the project transaction, and still refuses a project the caller does not own', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const harry = await findOrCreateUser(store, { name: 'Harry Potter' });
  const p = await createProject(store, { owner_id: tony.id, name: 'Stark Tower' });
  // the memory store has no project transactions: wrap one that records each project and the depth open during the op call
  const txs = [];
  let open = 0;
  store.ownerOf = async id => (await store.get('sa_projects', { id }))?.owner_id ?? null;
  store.transaction = async (project_id, fn) => { txs.push(project_id); open++; try { return await fn(); } finally { open--; } };
  const op = fakeOp([{ body: { run_id: RUN, project_id: p.id, status: 'running' } }]);
  const during = [];
  const fetchImpl = async (url, init) => { during.push(open); return op.graph.fetchImpl(url, init); };
  const app = await listen(createApp({ store, env: { SERVICE_TOKEN }, deps: { graph: { url: OP, serviceToken: SERVICE_TOKEN, fetchImpl } } }));
  try {
    const asTony = { authorization: 'Bearer ' + SERVICE_TOKEN, 'x-user-id': tony.id };
    const built = await svcCall(app.url, asTony, 'story_atom_graph_build', { project_id: p.id, text: 'Tony Stark asks for a graph.' });
    assert.equal(built.status, 200);
    assert.equal(built.body.result.isError, undefined);
    assert.equal(op.calls.length, 1, 'the op was called once');
    assert.deepEqual(during, [0], 'the op HTTP call ran with no project transaction open');
    assert.deepEqual(txs, [], 'graph_build opened no project transaction');
    assert.equal(op.calls[0].body.project_id, p.id);

    // control: another owned write on the same project still runs in a transaction, so the wrapper is really counting
    await svcCall(app.url, asTony, 'story_atom_projects', { action: 'open', project_id: p.id });
    assert.deepEqual(txs, [p.id], 'an ordinary owned write still uses the project transaction');

    const refused = await svcCall(app.url, { authorization: 'Bearer ' + SERVICE_TOKEN, 'x-user-id': harry.id }, 'story_atom_graph_build', { project_id: p.id, text: 'Harry Potter tries.' });
    assert.match(JSON.stringify(refused.body), /NO_SUCH_PROJECT/, 'a project the caller does not own is refused');
    assert.equal(op.calls.length, 1, 'the refused call never reached the op');
    assert.deepEqual(txs, [p.id], 'and it opened no transaction');
  } finally { await app.close(); }
});

// ---- sa_runs row shape, lookup by op id, ingest listing, startup sweep, write failure (xb-fix2) ----
const PG = 'pg_d3923902-e08a-42d3-9906-7c04390d9912';   // the op run id from the xp2 blocker
const graphRows = store => store.list('sa_runs', { kind: 'graph' });
const onlyGraphRow = async store => (await graphRows(store))[0];

test('every graph sa_runs row fits the schema for op ids like pg_<uuid>: id passes sa_is_id, status is running|done|failed', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const ops = [PG, 'run_20261024_120000_000001', 'PG_Mixed-Case.7'];
  const op = fakeOp(ops.flatMap(id => [
    { body: { run_id: id, project_id: PROJECT, status: 'running' } },
    { body: { run_id: id, project_id: PROJECT, status: 'interrupted', done: false, resumable: true } },
  ]));
  const graph = { deps: { graph: op.graph } };
  for (const id of ops) {
    assert.equal((await callTool({ store, ...graph }, tony.id, 'story_atom_graph_build', { text: 'Tony Stark builds a suit.' })).run_id, id);
    await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: id });
  }
  const rows = await graphRows(store);
  assert.equal(rows.length, ops.length, 'one row per op run');
  assert.equal(new Set(rows.map(r => r.id)).size, ops.length, 'row ids do not collide');
  for (const row of rows) {
    assert.match(row.id, SA_ID, `sa_is_id(${row.id})`);
    assert.ok(SA_RUN_STATUS.includes(row.status), `status ${row.status}`);
    assert.equal(row.kind, 'graph');
    assert.ok(ops.includes(row.result.op_run_id), 'the op id is kept verbatim');
    assert.equal(row.result.op_status, 'interrupted', 'the op status is kept verbatim');
    assert.equal(row.status, 'failed', 'a resumable (ended) op state is stored failed');
  }
});

test('a graph run is found by its op run id: status reads it, a resume by run_id reuses the same row, done is stored done', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const op = fakeOp([
    { body: { run_id: PG, project_id: PROJECT, status: 'running' } },
    { body: { run_id: PG, project_id: PROJECT, status: 'failed', done: false, resumable: true } },
    { body: { run_id: PG, project_id: PROJECT, status: 'running' } },
    { body: { run_id: PG, project_id: PROJECT, status: 'done', done: true, resumable: false } },
  ]);
  const graph = { deps: { graph: op.graph } };
  await callTool({ store, ...graph }, tony.id, 'story_atom_graph_build', { text: 'Tony Stark builds a suit.' });
  assert.equal((await onlyGraphRow(store)).result.op_run_id, PG);
  assert.equal((await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: PG })).next, 'resumable: call story_atom_graph_build with run_id');

  const resumed = await callTool({ store, ...graph }, tony.id, 'story_atom_graph_build', { run_id: PG });
  assert.equal(resumed.run_id, PG);
  assert.equal(op.calls[2].body.run_id, PG, 'the op receives the op run id on resume');
  assert.equal((await graphRows(store)).length, 1, 'resume reuses the row');
  assert.equal((await onlyGraphRow(store)).status, 'running');

  assert.equal((await callTool({ store, ...graph }, tony.id, 'story_atom_graph_status', { run_id: PG })).next, 'done: read story_atom_graph');
  assert.equal((await onlyGraphRow(store)).status, 'done');
  assert.equal((await onlyGraphRow(store)).result.op_status, 'done');
});

test('graph rows are not ingest work: the ingest listing and the startup sweep skip them, and the sweep still ends a real interrupted ingest run', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const op = fakeOp([{ body: { run_id: PG, project_id: PROJECT, status: 'running' } }]);
  await callTool({ store, deps: { graph: op.graph } }, tony.id, 'story_atom_graph_build', { text: 'Tony Stark builds a suit.' });
  assert.equal((await onlyGraphRow(store)).status, 'running', 'a running graph row exists');
  await store.insert('sa_runs', { id: 'run_ingest_orphan', project_id: PROJECT, kind: 'ingest_source', status: 'running', job: 1, jobs: 2, result: null, error: null, finished_at: null });

  assert.deepEqual((await listRuns(store, PROJECT)).map(r => r.run), ['run_ingest_orphan'], 'only the ingest run is listed as work');
  assert.deepEqual(await sweepInterruptedRuns(store), ['run_ingest_orphan'], 'the sweep takes the ingest run and not the graph run');
  assert.equal((await onlyGraphRow(store)).status, 'running', 'the graph row is left for the host to poll');
  assert.equal((await onlyGraphRow(store)).error, null, 'and it is not marked RUN_INTERRUPTED');
});

test('a sa_runs write that fails after the op accepted the run returns its run_id and project_id with a warning, not a bare STORE_ERROR', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const failingInsert = { ...store, insert: async (table, row) => { if (table === 'sa_runs') throw new Error('STORE_ERROR'); return store.insert(table, row); } };
  const op = fakeOp([{ body: { run_id: PG, project_id: PROJECT, status: 'running' } }]);
  const out = await callTool({ store: failingInsert, deps: { graph: op.graph } }, tony.id, 'story_atom_graph_build', { text: 'Tony Stark builds a suit.' });
  assert.equal(out.run_id, PG);
  assert.equal(out.project_id, PROJECT);
  assert.equal(out.status, 'running');
  assert.equal(out.poll, 'story_atom_graph_status');
  assert.equal(out.warning.code, 'RUN_NOT_RECORDED');
  assert.equal(out.warning.store_error, 'STORE_ERROR');
  assert.ok(out.warning.message.includes(PG));
  assert.equal(op.calls.length, 1, 'the op was called once');
  assert.equal((await graphRows(store)).length, 0, 'no row was written');

  // the same on a status read: the view comes back with the warning instead of failing
  await store.insert('sa_runs', { id: 'graph_pgd3923902e08a42d399067c04390d9912', kind: 'graph', project_id: PROJECT, status: 'running', job: 0, jobs: null, error: null, finished_at: null, result: { user_id: tony.id, op_run_id: PG, op_status: 'running' } });
  const failingUpdate = { ...store, update: async (table, key, patch, opts) => { if (table === 'sa_runs') throw new Error('STORE_ERROR'); return store.update(table, key, patch, opts); } };
  const op2 = fakeOp([{ body: { run_id: PG, project_id: PROJECT, status: 'running', done: false, resumable: false } }]);
  const view = await callTool({ store: failingUpdate, deps: { graph: op2.graph } }, tony.id, 'story_atom_graph_status', { run_id: PG });
  assert.equal(view.run_id, PG);
  assert.equal(view.status, 'running');
  assert.equal(view.warning.code, 'RUN_NOT_RECORDED');
});

test('two op run ids that derive the same row id do not overwrite each other: the second is reported with a warning, the first row is kept', async () => {
  const store = createMemoryStore();
  const tony = await findOrCreateUser(store, { name: 'Tony Stark', email: 'tony@example.com' });
  const op = fakeOp([
    { body: { run_id: PG, project_id: PROJECT, status: 'running' } },
    { body: { run_id: PG.toUpperCase(), project_id: PROJECT, status: 'done', done: true } },
  ]);
  const graph = { deps: { graph: op.graph } };
  assert.equal((await callTool({ store, ...graph }, tony.id, 'story_atom_graph_build', { text: 'Tony Stark builds a suit.' })).warning, undefined);
  const second = await callTool({ store, ...graph }, tony.id, 'story_atom_graph_build', { text: 'Tony Stark builds a suit.' });
  assert.equal(second.run_id, PG.toUpperCase());
  assert.equal(second.warning.code, 'RUN_NOT_RECORDED');
  assert.equal(second.warning.store_error, 'GRAPH_RUN_ID_CONFLICT');
  const rows = await graphRows(store);
  assert.equal(rows.length, 1);
  assert.equal(rows[0].result.op_run_id, PG, 'the first run keeps its row');
  assert.equal(rows[0].status, 'running');
});
