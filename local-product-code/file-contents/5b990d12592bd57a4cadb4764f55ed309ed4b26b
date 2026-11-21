import test from 'node:test';
import assert from 'node:assert/strict';
import { appendFileSync, existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { spawn } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { createFileStore, createCommitStore, createStore, TABLES } from '../../service/sa/store/index.mjs';

// SA_DEV_STORE_FILE (service/sa/store/file.mjs): the local in-memory store kept in a JSONL file across restarts.
// "Restart" here is a new store instance opened on the same file after the first one is closed (or its process killed).
const P = 'project_devfile';
const scratch = t => { const dir = mkdtempSync(join(tmpdir(), 'sa-dev-store-')); t.after(() => rmSync(dir, { recursive: true, force: true })); return join(dir, 'store.jsonl'); };
const json = v => JSON.parse(JSON.stringify(v));   // the file holds JSON: what a row reads back as
// every raw row of every table, in table order (the order list() ties fall back to)
const dump = s => Object.fromEntries(Object.keys(TABLES).map(t => [t, json(s._rows(t))]));
const node = (id, name, extra = {}) => ({ project_id: P, id, kind: 'props', level: 4, name, version: 1, fields: {}, ...extra });

async function writeScenario(s) {
  await s.insert('sa_users', { id: 'user_b', email: null, display_name: 'b', auth_subject: null });
  await s.insert('sa_users', { id: 'user_a', email: null, display_name: 'a', auth_subject: null });
  await s.insert('sa_projects', { id: P, name: 'Dev file', owner_id: 'user_a' });
  for (const id of ['node_c', 'node_a', 'node_b', 'node_d']) await s.insert('sa_nodes', node(id, id.slice(5)));
  await s.update('sa_nodes', { project_id: P, id: 'node_c' }, { name: 'c2', version: 2 });             // keeps its place
  await s.remove('sa_nodes', { project_id: P, id: 'node_a' });
  await s.insert('sa_nodes', node('node_a', 'a again', { fields: { _retired: true } }));                // back at the end
  await s.bulkUpsert('sa_nodes', [node('node_e', 'e'), node('node_b', 'b2')]);
  await s.bulkRemove('sa_nodes', [{ project_id: P, id: 'node_d' }]);
  await s.updateWhere('sa_nodes', { project_id: P, kind: 'props' }, { stale: true });
  await s.bulkUpsert('sa_edges', [{ project_id: P, child_id: 'node_e', parent_id: 'node_c', kind: 'born_from' }]);
  for (let i = 0; i < 5; i++) await s.insert('sh_observations', { service: 'story_atom', ok: true, tool: 't' + i });
  await s.remove('sh_observations', { tool: 't4' });   // the newest id is gone; it must not be handed out again
  await s.remove('sh_observations', { tool: 't3' });
}

test('dev file store: a restart (new store on the same file) has the same rows in the same order and continues the ids', async t => {
  const file = scratch(t);
  const first = createFileStore({ file });
  await writeScenario(first);
  const before = dump(first);
  const listed = json(await first.list('sa_nodes', { project_id: P }, { includeRetired: true }));
  first.close();
  assert.ok(existsSync(file) && !existsSync(file + '.lock'), 'closing writes the file and releases the lock');

  const again = createFileStore({ file });
  t.after(() => again.close());
  assert.deepEqual(dump(again), before);
  assert.deepEqual(before.sa_nodes.map(n => n.id), ['node_c', 'node_b', 'node_a', 'node_e'], 'update keeps a place, a re-insert goes last');
  assert.deepEqual(json(await again.list('sa_nodes', { project_id: P }, { includeRetired: true })), listed);
  assert.deepEqual((await again.list('sa_users')).map(u => u.id), ['user_b', 'user_a'], 'insertion order, not key order');
  assert.equal((await again.list('sa_nodes', { project_id: P })).length, 3, 'a retired node stays hidden from default reads');
  const obs = await again.insert('sh_observations', { service: 'story_atom', ok: true, tool: 'after' });
  assert.equal(obs.id, 6, 'ids continue after the last one handed out, even when it was deleted');
  assert.equal(again.kind, 'memory-file');
});

test('dev file store: the commit store over it keeps durable commits, and commit_recover applies unapplied ones after a crash', async t => {
  const file = scratch(t);
  const raw = createFileStore({ file });
  // a base that stops applying (as if the process died after storing the commit records): records stay job 0
  const down = async () => { throw new Error('DB_DOWN'); };
  const crashing = { ...raw, bulkUpsert: (tb, rows) => (tb === 'sa_projects' ? raw.bulkUpsert(tb, rows) : down()), bulkRemove: down, updateWhere: down };
  const store = createCommitStore({ base: crashing });
  await store.insert('sa_users', { id: 'user_a', email: null, display_name: 'a', auth_subject: null });
  await store.insert('sa_projects', { id: P, name: 'Dev file', owner_id: 'user_a' });
  await store.transaction(P, async () => {
    await store.bulkUpsert('sa_time_points', [{ project_id: P, id: 'time_point_0001', order: 1, text: 'a', source_span: {} }]);
    await store.bulkUpsert('sa_nodes', [node('node_a', 'a'), node('node_b', 'b')]);
  });
  await store.transaction(P, async () => { await store.remove('sa_nodes', { project_id: P, id: 'node_b' }); });
  const expected = json(await store.list('sa_nodes', { project_id: P }, { includeRetired: true }));
  assert.equal((await raw.list('sa_nodes', { project_id: P })).length, 0, 'nothing applied to the base tables yet');
  assert.equal((await raw.list('sa_runs', { kind: 'graph_commit', job: 0 })).length, 3);
  raw.close();   // the applier's retries now fail too: the "process" is gone

  const base = createFileStore({ file });
  t.after(() => base.close());
  const restarted = createCommitStore({ base });
  const r = await restarted.recover();
  assert.deepEqual([r.records, r.projects], [3, 1], 'the project insert and the two transactions');
  assert.deepEqual(json(await restarted.list('sa_nodes', { project_id: P }, { includeRetired: true })), expected);
  assert.equal((await base.list('sa_runs', { kind: 'graph_commit', job: 0 })).length, 0, 'recovered records are marked applied in the file');
  assert.equal((await base.list('sa_time_points', { project_id: P })).length, 1);
});

const churn = async s => {
  await s.insert('sa_projects', { id: P, name: 'v0', owner_id: 'user_a' });
  for (let i = 1; i <= 200; i++) await s.update('sa_projects', { id: P }, { name: 'v' + i, fields: { pad: 'x'.repeat(200) } });
  await s.insert('sh_observations', { service: 'story_atom', ok: true, tool: 'x' });
};

test('dev file store: compaction keeps only live rows and reloads equal', async t => {
  const file = scratch(t);
  const s = createFileStore({ file, compactMinBytes: 1e12 });   // only the explicit compaction below
  await churn(s);
  const grown = statSync(file).size;
  assert.equal(s.compact(), true);
  assert.ok(statSync(file).size < grown / 20, `compacted ${grown} -> ${statSync(file).size}`);
  assert.ok(!existsSync(file + '.tmp'));
  await s.update('sa_projects', { id: P }, { name: 'after compaction' });   // appends continue on the new file
  const before = dump(s);
  s.close();
  const again = createFileStore({ file });
  t.after(() => again.close());
  assert.deepEqual(dump(again), before);
  assert.equal((await again.insert('sh_observations', { service: 'story_atom', ok: true, tool: 'y' })).id, 2);
});

test('dev file store: superseded lines past the threshold are compacted on their own', async t => {
  const file = scratch(t);
  const logs = [];
  const s = createFileStore({ file, compactMinBytes: 0, log: r => logs.push(r.event) });
  t.after(() => s.close());
  await churn(s);
  for (let i = 0; i < 40 && !logs.includes('dev_store_compacted'); i++) await new Promise(r => setTimeout(r, 100));
  assert.ok(logs.includes('dev_store_compacted'));
  assert.ok(readFileSync(file, 'utf8').split('\n').filter(Boolean).length < 10);
});

test('dev file store: a torn last line is cut off; a corrupt earlier line refuses to start', async t => {
  const file = scratch(t);
  const s = createFileStore({ file });
  await s.insert('sa_users', { id: 'user_a', email: null, display_name: 'a', auth_subject: null });
  const before = dump(s);
  s.close();
  const good = statSync(file).size;
  appendFileSync(file, '{"t":"sa_users","k":["user_b"],"r":{"id":"use');   // a crash in the middle of an append
  const logs = [];
  const again = createFileStore({ file, log: r => logs.push(r.event) });
  assert.deepEqual(dump(again), before);
  assert.equal(statSync(file).size, good, 'the torn bytes are removed before anything is appended');
  assert.ok(logs.includes('dev_store_torn_tail_dropped'));
  await again.insert('sa_users', { id: 'user_c', email: null, display_name: 'c', auth_subject: null });
  again.close();
  const third = createFileStore({ file });
  assert.deepEqual((await third.list('sa_users')).map(u => u.id), ['user_a', 'user_c']);
  third.close();

  writeFileSync(file, 'not json\n' + readFileSync(file, 'utf8'));
  assert.throws(() => createFileStore({ file }), /SA_DEV_STORE_FILE_CORRUPT: line 1/);
  assert.ok(!existsSync(file + '.lock'), 'a refused start releases the lock');
});

test('dev file store: a second open of a file in use is refused; a lock left by a dead process is taken over', async t => {
  const file = scratch(t);
  const s = createFileStore({ file });
  assert.throws(() => createFileStore({ file }), /SA_DEV_STORE_FILE_LOCKED/);
  s.close();
  // a pid that is not running (a killed server leaves its lock behind)
  const dead = spawn(process.execPath, ['-e', '0']);
  await new Promise(r => dead.on('exit', r));
  writeFileSync(file + '.lock', JSON.stringify({ pid: dead.pid }));
  const logs = [];
  const again = createFileStore({ file, log: r => logs.push(r.event) });
  assert.equal(JSON.parse(readFileSync(file + '.lock', 'utf8')).pid, process.pid);
  assert.ok(logs.includes('dev_store_stale_lock_taken'));
  again.close();
});

test('createStore: SA_DEV_STORE_FILE is the local store only, refused with Supabase or a SERVICE_TOKEN', async t => {
  const file = scratch(t);
  assert.throws(() => createStore({ SA_DEV_STORE_FILE: file, SERVICE_TOKEN: 'service_secret' }), /SA_DEV_STORE_FILE_REFUSED/);
  assert.throws(() => createStore({ SA_DEV_STORE_FILE: file, SUPABASE_URL: 'https://x.supabase.co', SUPABASE_SECRET_KEY: 'sb_secret_x' }), /SA_DEV_STORE_FILE_REFUSED/);
  assert.ok(!existsSync(file), 'a refused store never touches the file');
  const bare = createStore({ SA_DEV_STORE_FILE: file, SA_COMMIT_SAVE: '0' }, { log: () => {} });
  assert.equal(bare.kind, 'memory-file');
  bare.close();
  const commit = createStore({ SA_DEV_STORE_FILE: file }, { log: () => {} });
  assert.equal(commit.kind, 'commit');
  assert.equal(typeof commit.recover, 'function');
  commit.close();   // forwarded to the file store
  assert.ok(!existsSync(file + '.lock'));
});

test('dev file store: a large graph (600 nodes, 2000 edges, 168 time points, one commit per time point) reloads in well under a few seconds', async t => {
  const file = scratch(t);
  const TPS = 168, NODES = 600, EDGES = 2000;
  const tp = i => 'time_point_' + String(i).padStart(4, '0');
  const words = n => 'the quick brown fox jumps over the lazy dog '.repeat(n);
  let base = createFileStore({ file });
  let store = createCommitStore({ base });
  await store.insert('sa_users', { id: 'user_a', email: null, display_name: 'a', auth_subject: null });
  await store.insert('sa_projects', { id: P, name: 'Big', owner_id: 'user_a' });
  await store.transaction(P, () => store.bulkUpsert('sa_time_points', Array.from({ length: TPS }, (_, i) =>
    ({ project_id: P, id: tp(i + 1), order: i + 1, text: words(12), action: 'action ' + i, location: 'loc', cast: ['a', 'b'], props: [], source_span: { from: i * 90, to: i * 90 + 89 } }))));
  const nodeRow = (i, v) => ({ project_id: P, id: 'node_' + String(i).padStart(4, '0'), kind: ['characters', 'locations', 'props', 'beats'][i % 4], level: 3 + (i % 3),
    name: 'Node ' + i, description: words(5), version: v, stale: false, fields: { summary: words(4), traits: ['x', 'y'] },
    time_points: Array.from({ length: 6 }, (_, k) => tp(((i + k * 29) % TPS) + 1)) });
  const edge = e => ({ project_id: P, child_id: 'node_' + String(e % NODES).padStart(4, '0'), parent_id: 'node_' + String((e % NODES + 1 + Math.floor(e / NODES) * 37) % NODES).padStart(4, '0'), kind: 'born_from' });
  for (let s = 0; s < TPS; s++) {
    await store.transaction(P, async () => {
      const ids = [...new Set(Array.from({ length: 12 }, (_, k) => (s * 4 + k * 53) % NODES))];
      await store.bulkUpsert('sa_nodes', ids.map(i => nodeRow(i, s + 1)));
      await store.bulkUpsert('sa_node_versions', ids.map(i => ({ project_id: P, node_id: nodeRow(i).id, version: s + 1, fields: { summary: words(4) } })));
      const e0 = Math.floor(s * EDGES / TPS), e1 = Math.floor((s + 1) * EDGES / TPS);
      await store.bulkUpsert('sa_edges', Array.from({ length: e1 - e0 }, (_, k) => edge(e0 + k)));
    });
  }
  await store.transaction(P, () => store.bulkUpsert('sa_nodes', Array.from({ length: NODES }, (_, i) => nodeRow(i, TPS + 1))));
  await store.flush();
  const counts = async s => Object.fromEntries(await Promise.all(['sa_nodes', 'sa_edges', 'sa_time_points'].map(async tb => [tb, (await s.list(tb, { project_id: P })).length])));
  const before = await counts(store);
  assert.deepEqual(before, { sa_nodes: NODES, sa_edges: EDGES, sa_time_points: TPS });
  const rows = dump(base);
  base.close();

  const t0 = Date.now();
  base = createFileStore({ file });
  store = createCommitStore({ base });
  await store.recover();
  const after = await counts(store);   // the first read loads the project copy
  const ms = Date.now() - t0;
  t.after(() => base.close());
  assert.deepEqual(after, before);
  assert.deepEqual(dump(base), rows);
  t.diagnostic(`reload of ${(statSync(file).size / 1048576).toFixed(1)} MB: ${ms} ms`);
  assert.ok(ms < 5000, `reload took ${ms} ms`);
});

// The real entry point as its own process: dev user, no SA_PUBLIC_URL, a store file. Killed (no clean exit) and started
// again on the same file, it still has the project, its graph and a working Graph stream.
test('server.mjs with SA_DEV_STORE_FILE keeps projects across a killed restart, and dev mode serves tools/list and the Graph stream', async t => {
  const file = scratch(t);
  const { createServer } = await import('node:net');
  const lease = createServer(); await new Promise(r => lease.listen(0, '127.0.0.1', r));
  const port = lease.address().port; await new Promise(r => lease.close(r));
  const env = { ...process.env, PORT: String(port), SA_TEXT_ONLY: 'true', SA_DEV_USER: 'user_dev_file', SA_DEV_STORE_FILE: file };
  for (const k of ['SUPABASE_URL', 'SUPABASE_SECRET_KEY', 'SERVICE_TOKEN', 'MW_INTERNAL_URL', 'SA_PUBLIC_URL', 'SA_COMMIT_SAVE']) delete env[k];
  const entry = fileURLToPath(new URL('../../service/server.mjs', import.meta.url));
  const boot = async () => {
    const server = spawn(process.execPath, [entry], { env, stdio: ['ignore', 'pipe', 'pipe'] });
    let err = ''; server.stderr.on('data', d => { err += d; });
    await new Promise((resolve, reject) => { server.stdout.once('data', resolve); server.once('error', reject); server.once('exit', code => reject(new Error('server exited ' + code + ': ' + err))); });
    return server;
  };
  let id = 0;
  const rpc = async (path, method, params) => {
    const r = await fetch(`http://127.0.0.1:${port}${path}`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ jsonrpc: '2.0', id: ++id, method, params }) });
    assert.equal(r.status, 200);
    const b = await r.json();
    assert.equal(b.error, undefined, JSON.stringify(b.error));
    return b.result;
  };
  const call = async (name, args) => JSON.parse((await rpc('/mcp', 'tools/call', { name, arguments: args })).content[0].text);
  const sdk = (name, args) => rpc('/internal/sdk/mcp', 'tools/call', { name, arguments: args });

  let server = await boot();
  t.after(() => server.kill());
  const start = await call('story_atom_start', { text: Array.from({ length: 60 }, (_, i) => `w${i}`).join(' '), name: 'Kept' });
  for (let i = 0; i < 100; i++) { if ((await call('story_atom_next', { project_id: start.project_id })).status !== 'running') break; await new Promise(r => setTimeout(r, 20)); }
  const opened = await sdk('open_workspace', { project_id: start.project_id });
  const projects = (await call('story_atom_projects', { action: 'list' })).projects;
  assert.ok(projects.some(p => p.project_id === start.project_id));
  assert.ok(opened.structuredContent.counts.time_points > 0);
  server.kill();
  await new Promise(r => server.once('exit', r));

  server = await boot();
  assert.deepEqual((await call('story_atom_projects', { action: 'list' })).projects, projects, 'the project list survives the restart');
  const tools = (await rpc('/internal/sdk/mcp', 'tools/list', {})).tools;
  assert.ok(tools.find(x => x.name === 'open_workspace')?._meta?.ui?.resourceUri, 'dev-mode tools/list answers, built widget or not');
  const reopened = await sdk('open_workspace', { project_id: start.project_id });
  assert.deepEqual(reopened.structuredContent.counts, opened.structuredContent.counts, 'the same graph after the restart');
  assert.deepEqual(reopened._meta.graph, opened._meta.graph);
  const stream = reopened._meta.stream;
  assert.equal(stream.url, `http://localhost:${port}/sdk/graph-stream`, 'SA_PUBLIC_URL defaults to this local port in dev mode');
  const abort = new AbortController();
  const r = await fetch(stream.url, { headers: { Authorization: 'Bearer ' + stream.token }, signal: abort.signal });
  try {
    assert.equal(r.status, 200);
    assert.match(r.headers.get('content-type'), /text\/event-stream/);
    const reader = r.body.getReader(), decoder = new TextDecoder();
    let buffer = '';
    while (!buffer.includes('\n\n')) { const c = await reader.read(); if (c.done) break; buffer += decoder.decode(c.value, { stream: true }); }
    assert.match(buffer, /^event: snapshot\n/);
    assert.equal(JSON.parse(buffer.split('\n').find(l => l.startsWith('data: ')).slice(6)).graph.project.id, start.project_id);
  } finally { abort.abort(); }
});
