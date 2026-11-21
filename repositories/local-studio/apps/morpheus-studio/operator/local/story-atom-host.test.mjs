import test, { after } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import { mkdtemp, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { startLocalStoryAtom, loopbackHttpBase } from './story-atom-host.mjs';

// The vendored engine is loaded once per process (core.mjs reads SA_DATA_DIR at import), so every host in this file shares one
// data folder. The OpenAI base points at a loopback port with nothing listening: a model call could not leave the machine.
const quiet = () => {};
const root = await mkdtemp(path.join(os.tmpdir(), 'sa-host-'));
after(() => rm(root, { recursive: true, force: true }));
const dbPath = path.join(root, 'db', 'story-atom.sqlite3');
const dataDir = path.join(root, 'data');
const openaiBase = 'http://127.0.0.1:9/v1';
const boot = (extra = {}) => startLocalStoryAtom({ dbPath, openaiBase, dataDir, log: quiet, ...extra });

// About 320 words of source text (a short story beat sheet).
const PARAGRAPH = 'Julie Mercer walks into the all night diner just after midnight, rain running down the glass behind her. ' +
  'Evan Mercer is already waiting in the back booth with a cold coffee and a folded letter that he has read too many times. ' +
  'The waitress pours a refill without asking and drifts away. Julie sits down across from him and notices the letter has a torn corner. ' +
  'Evan slides it across the table and says that their father left the lighthouse to them both, and that the keys are missing. ' +
  'Outside a car idles at the curb with its headlights off. Julie looks at it, then at her brother, and decides to stay for the coffee. ';
const TEXT = Array.from({ length: 5 }, () => PARAGRAPH).join(' ');

/** Plain HTTP call to the local host. The Host header can be overridden (the guard test sends a foreign one). */
function call({ port, method = 'POST', path: urlPath, headers = {}, body, hostHeader }) {
  return new Promise((resolve, reject) => {
    const data = body === undefined ? undefined : JSON.stringify(body);
    const req = http.request({
      host: '127.0.0.1', port, method, path: urlPath,
      headers: {
        ...(hostHeader ? { host: hostHeader } : {}),
        ...(data ? { 'content-type': 'application/json', 'content-length': Buffer.byteLength(data) } : {}),
        ...headers,
      },
    }, res => {
      let text = '';
      res.setEncoding('utf8');
      res.on('data', d => { text += d; });
      res.on('end', () => resolve({ status: res.statusCode, headers: res.headers, text, json: text ? JSON.parse(text) : undefined }));
    });
    req.on('error', reject);
    if (data) req.write(data);
    req.end();
  });
}
const portOf = origin => Number(new URL(origin).port);
const MCP_HEADERS = { Accept: 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-06-18' };
/** The per-launch secret header every request to a host must carry (the host returns it as host.secret). */
const secretOf = h => ({ [h.secretHeader]: h.secret });
const mcp = (h, message, sid) => call({ port: portOf(h.origin), path: h.saPath, body: message, headers: { ...MCP_HEADERS, ...secretOf(h), ...(sid ? { 'Mcp-Session-Id': sid } : {}) } });
const sdk = (h, message) => call({ port: portOf(h.origin), path: h.sdkPath, body: message, headers: { ...MCP_HEADERS, ...secretOf(h) } });
const tool = (h, sid, id, name, args) => mcp(h, { jsonrpc: '2.0', id, method: 'tools/call', params: { name, arguments: args } }, sid);

let host = null;
let sid = null;
let projectId = null;

const openProject = async (h, sessionId) => (await tool(h, sessionId, 40, 'story_atom_projects', { action: 'open', project_id: projectId })).json.result.structuredContent;

test('boot: loopback origin, the MCP and SDK paths, and a SQLite-backed commit store', async () => {
  host = await boot();
  assert.match(host.origin, /^http:\/\/127\.0\.0\.1:\d+$/);
  assert.equal(host.saPath, '/mcp');
  assert.equal(host.sdkPath, '/internal/sdk/mcp');
  assert.equal(host.dbPath, path.resolve(dbPath));
  assert.equal(host.store.kind, 'commit');
  assert.ok(fs.existsSync(dbPath), 'the SQLite file exists after boot');
  assert.equal((await host.store.get('sa_users', { id: 'user_local' })).display_name, 'local');
  const health = await call({ port: portOf(host.origin), method: 'GET', path: '/health', headers: secretOf(host) });
  assert.equal(health.status, 200);
  assert.deepEqual(health.json, { service: 'story-atom', mcp: '/mcp', store: 'commit' });
});

test('MCP over HTTP (tokenless dev mode): initialize, then tools/list shows the story_atom_* tools', async () => {
  const init = await mcp(host, { jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', clientInfo: { name: 'morpheuswire-studio', version: '0' }, capabilities: {} } });
  assert.equal(init.status, 200);
  assert.equal(init.json.result.protocolVersion, '2025-06-18');
  assert.equal(init.json.result.serverInfo.name, 'story-atom');
  sid = init.headers['mcp-session-id'];
  assert.match(sid, /^session_[0-9a-f]{32}$/);

  const list = await mcp(host, { jsonrpc: '2.0', id: 2, method: 'tools/list' }, sid);
  assert.equal(list.status, 200);
  const names = list.json.result.tools.map(t => t.name);
  for (const required of ['story_atom_start', 'story_atom_projects', 'story_atom_next', 'story_atom_submit', 'story_atom_find', 'story_atom_pregraph_start', 'story_atom_enrich_start']) {
    assert.ok(names.includes(required), `tools/list includes ${required}`);
  }
  const extInit = await mcp(host, { jsonrpc: '2.0', id: 10, method: 'initialize', params: { protocolVersion: '2025-06-18', clientInfo: { name: 'external-host', version: '0' }, capabilities: {} } });
  const extList = await mcp(host, { jsonrpc: '2.0', id: 11, method: 'tools/list' }, extInit.headers['mcp-session-id']);
  const extNames = extList.json.result.tools.map(t => t.name);
  assert.ok(!extNames.includes('story_atom_next') && !extNames.includes('story_atom_submit'), 'external hosts do not see window-loop tools');
  assert.ok(names.every(n => n.startsWith('story_atom_')), 'every tool is story_atom_*');
});

test('story_atom_start: a ~300-word text becomes a project', async () => {
  assert.ok(TEXT.split(/\s+/).length >= 300, 'the source text is at least 300 words');
  const res = await tool(host, sid, 3, 'story_atom_start', { name: 'Local Diner Test', text: TEXT });
  assert.equal(res.status, 200);
  assert.notEqual(res.json.result.isError, true, JSON.stringify(res.json.result.content));
  projectId = res.json.result.structuredContent.project_id;
  assert.match(projectId, /^project_[0-9a-f]{32}$/);
});

test('story_atom_projects open: the project has time points (ingest completes)', async () => {
  let overview = null;
  for (let i = 0; i < 80 && !(overview?.time_points > 0); i++) {
    overview = await openProject(host, sid);
    if (!(overview?.time_points > 0)) await new Promise(r => setTimeout(r, 250));
  }
  assert.equal(overview.project_id, projectId);
  assert.ok(overview.time_points > 0, `time_points ${overview.time_points}`);
});

test('sdk open_workspace for the project returns a _meta.stream.url on 127.0.0.1', async () => {
  const res = await sdk(host, { jsonrpc: '2.0', id: 4, method: 'tools/call', params: { name: 'open_workspace', arguments: { project_id: projectId } } });
  assert.equal(res.status, 200);
  assert.notEqual(res.json.result.isError, true, JSON.stringify(res.json.result));
  const meta = res.json.result._meta ?? res.json.result.structuredContent?._meta;
  const url = meta?.stream?.url;
  assert.equal(url, `${host.origin}/sdk/graph-stream`);
  assert.equal(new URL(url).hostname, '127.0.0.1');
});

test('ensureProject: adopts a project id into the local store; the sa path then serves it; a second call is a no-op; a bad id throws', async () => {
  const adoptId = 'project_' + 'a1'.repeat(16);
  assert.deepEqual(await host.ensureProject({ project_id: adoptId, name: '  Adopted from cloud  ' }), { adopted: true });
  const row = await host.store.get('sa_projects', { id: adoptId });
  assert.equal(row.name, 'Adopted from cloud', 'the name is trimmed');
  assert.equal(row.owner_id, 'user_local');
  assert.equal(row.legacy_id, adoptId);
  const opened = await tool(host, sid, 42, 'story_atom_projects', { action: 'open', project_id: adoptId });
  assert.notEqual(opened.json.result.isError, true, JSON.stringify(opened.json.result));
  assert.equal(opened.json.result.structuredContent.project_id, adoptId);
  assert.deepEqual(await host.ensureProject({ project_id: adoptId, name: 'renamed attempt' }), { adopted: false });
  assert.equal((await host.store.get('sa_projects', { id: adoptId })).name, 'Adopted from cloud', 'an existing row is not rewritten');
  assert.deepEqual(await host.ensureProject({ project_id: 'project_' + 'b2'.repeat(16), name: '   ' }), { adopted: true }, 'a blank name becomes Untitled');
  assert.equal((await host.store.get('sa_projects', { id: 'project_' + 'b2'.repeat(16) })).name, 'Untitled');
  await assert.rejects(host.ensureProject({ project_id: 'local-123', name: 'x' }), /INVALID_PROJECT_ID/);
  await assert.rejects(host.ensureProject({ project_id: 'project_' + 'A'.repeat(32), name: 'x' }), /INVALID_PROJECT_ID/);
  await assert.rejects(host.ensureProject({ name: 'no id' }), /INVALID_PROJECT_ID/);
});

test('durable writes: background work started inside a transaction (as runs.mjs does) still lands in the SQLite file', async () => {
  const pid = 'project_' + 'c3'.repeat(16);
  await host.ensureProject({ project_id: pid, name: 'durable' });
  let background;
  await host.store.transaction(pid, async () => {
    background = new Promise(resolve => setImmediate(resolve)).then(() =>
      host.store.insert('sa_flags', { project_id: pid, id: 'flag_durable', kind: 'note', status: 'open', payload: {} }));
  });
  await background;
  const { DatabaseSync } = await import('node:sqlite');
  const raw = new DatabaseSync(host.dbPath, { readOnly: true });
  try {
    const rows = raw.prepare("select data from sa_rows where tbl = 'sa_flags'").all().map(r => JSON.parse(r.data));
    assert.ok(rows.some(r => r.project_id === pid && r.id === 'flag_durable'), 'the background write is a SQLite row, not only memory');
  } finally { raw.close(); }
});

test('Host guard: a foreign Host is 403; 127.0.0.1 and localhost on the bound port are served', async () => {
  const port = portOf(host.origin);
  const foreign = await call({ port, method: 'GET', path: '/health', hostHeader: `evil.example:${port}` });
  assert.equal(foreign.status, 403);
  assert.equal(foreign.json.error, 'HOST_NOT_ALLOWED');
  const wrongPort = await call({ port, method: 'GET', path: '/health', hostHeader: '127.0.0.1:1' });
  assert.equal(wrongPort.status, 403);
  const local = await call({ port, method: 'GET', path: '/health', headers: secretOf(host), hostHeader: `localhost:${port}` });
  assert.equal(local.status, 200);
  const ip = await call({ port, method: 'GET', path: '/health', headers: secretOf(host), hostHeader: `127.0.0.1:${port}` });
  assert.equal(ip.status, 200);
  const mcpForeign = await call({ port, path: '/mcp', body: { jsonrpc: '2.0', id: 9, method: 'ping' }, headers: { ...MCP_HEADERS, ...secretOf(host) }, hostHeader: 'rebind.example' });
  assert.equal(mcpForeign.status, 403);
  assert.equal(mcpForeign.json.error, 'HOST_NOT_ALLOWED');
});

const INIT = { jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', clientInfo: { name: 'local-studio-test', version: '0' }, capabilities: {} } };
const REOPEN_SECRET = 'reopen-secret-'.padEnd(40, 'r');   // a caller-provided secret (40 chars), used by the reopened host

test('local secret: generated per launch as 64 hex chars and returned with its header name; never in the health body', async () => {
  assert.match(host.secret, /^[0-9a-f]{64}$/);
  assert.equal(host.secretHeader, 'x-studio-local');
  const health = await call({ port: portOf(host.origin), method: 'GET', path: '/health', headers: secretOf(host) });
  assert.ok(!health.text.includes(host.secret), 'the secret is not echoed back');
});

test('local guard: no secret, or a wrong secret of the same or another length, is 401 LOCAL_SECRET_REQUIRED', async () => {
  const port = portOf(host.origin);
  const none = await call({ port, path: '/mcp', body: INIT, headers: MCP_HEADERS });
  assert.equal(none.status, 401);
  assert.equal(none.json.error, 'LOCAL_SECRET_REQUIRED');
  const health = await call({ port, method: 'GET', path: '/health' });
  assert.equal(health.status, 401);
  assert.equal(health.json.error, 'LOCAL_SECRET_REQUIRED');
  const sameLength = 'z'.repeat(host.secret.length);   // hex never contains 'z', so this is a wrong secret of equal length
  const same = await call({ port, path: '/mcp', body: INIT, headers: { ...MCP_HEADERS, [host.secretHeader]: sameLength } });
  assert.equal(same.status, 401);
  assert.equal(same.json.error, 'LOCAL_SECRET_REQUIRED');
  const otherLength = await call({ port, path: '/mcp', body: INIT, headers: { ...MCP_HEADERS, [host.secretHeader]: 'z'.repeat(10) } });
  assert.equal(otherLength.status, 401);
  assert.equal(otherLength.json.error, 'LOCAL_SECRET_REQUIRED');
});

test('local guard: a browser request is 403 BROWSER_REQUEST_REFUSED even with the secret (Origin, cross-site, same-site)', async () => {
  const port = portOf(host.origin);
  for (const origin of ['http://evil.example', 'null', '']) {
    const res = await call({ port, path: '/mcp', body: INIT, headers: { ...MCP_HEADERS, ...secretOf(host), origin } });
    assert.equal(res.status, 403, `Origin ${JSON.stringify(origin)}`);
    assert.equal(res.json.error, 'BROWSER_REQUEST_REFUSED');
  }
  for (const site of ['cross-site', 'same-site']) {
    const res = await call({ port, path: '/mcp', body: INIT, headers: { ...MCP_HEADERS, ...secretOf(host), 'sec-fetch-site': site } });
    assert.equal(res.status, 403, `Sec-Fetch-Site ${site}`);
    assert.equal(res.json.error, 'BROWSER_REQUEST_REFUSED');
  }
  const none = await call({ port, method: 'GET', path: '/health', headers: { ...secretOf(host), 'sec-fetch-site': 'none' } });
  assert.equal(none.status, 200, 'Sec-Fetch-Site none (a typed address bar navigation) is not a cross-origin browser request');
});

test('local guard: a POST whose media type is not application/json is 415 JSON_REQUIRED even with the secret', async () => {
  const res = await call({ port: portOf(host.origin), path: '/mcp', body: INIT, headers: { ...MCP_HEADERS, ...secretOf(host), 'content-type': 'text/plain' } });
  assert.equal(res.status, 415);
  assert.equal(res.json.error, 'JSON_REQUIRED');
});

test('local guard: the correct secret and a JSON POST reach the engine (initialize succeeds as before)', async () => {
  const port = portOf(host.origin);
  const res = await call({ port, path: '/mcp', body: INIT, headers: { ...MCP_HEADERS, ...secretOf(host), 'content-type': 'Application/JSON; charset=utf-8' } });
  assert.ok(![401, 403, 415].includes(res.status), `status ${res.status}`);
  assert.equal(res.status, 200);
  assert.equal(res.json.result.serverInfo.name, 'story-atom');
});

test('close, then reopen on the same dbPath: the project is still there', async () => {
  await host.close();
  await host.close();   // safe to call twice
  host = await boot({ secret: REOPEN_SECRET });
  assert.equal(host.secret, REOPEN_SECRET, 'a provided secret is the one the host enforces and returns');
  sid = null;
  const init = await mcp(host, { jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', clientInfo: { name: 'local-studio-test', version: '0' }, capabilities: {} } });
  sid = init.headers['mcp-session-id'];
  const overview = await openProject(host, sid);
  assert.equal(overview.project_id, projectId);
  assert.ok(overview.time_points > 0, `time_points after reopen ${overview.time_points}`);
  const listed = await tool(host, sid, 41, 'story_atom_projects', { action: 'list' });
  assert.ok(JSON.stringify(listed.json.result.structuredContent).includes(projectId), 'the project is in the project list after reopen');
});

test('refusals: a non-loopback OpenAI base and a second data folder in the same process', async () => {
  assert.equal(loopbackHttpBase('http://127.0.0.1:4000/v1'), true);
  assert.equal(loopbackHttpBase('http://localhost:4000/v1'), true);
  assert.equal(loopbackHttpBase('https://api.openai.com/v1'), false);
  assert.equal(loopbackHttpBase('http://127.0.0.1:4000/v1?x=1'), false);
  assert.equal(loopbackHttpBase('http://user:pw@127.0.0.1:4000/v1'), false);
  await assert.rejects(startLocalStoryAtom({ dbPath: path.join(root, 'other.sqlite3'), openaiBase: 'https://api.openai.com/v1', dataDir, log: quiet }), /STORY_ATOM_OPENAI_BASE_NOT_LOOPBACK/);
  const before = process.env.SA_DATA_DIR;
  await assert.rejects(startLocalStoryAtom({ dbPath: path.join(root, 'other.sqlite3'), openaiBase, dataDir: path.join(root, 'elsewhere'), log: quiet }), /STORY_ATOM_DATA_DIR_MISMATCH/);
  assert.equal(process.env.SA_DATA_DIR, before, 'a refused start leaves SA_DATA_DIR as the loaded engine has it');
  assert.equal(process.env.OPENAI_BASE_URL, openaiBase);
});

test('local secret: a provided secret shorter than 32 characters is refused before anything starts', async () => {
  await assert.rejects(startLocalStoryAtom({ dbPath: path.join(root, 'short.sqlite3'), openaiBase, dataDir, secret: 'x'.repeat(31), log: quiet }), /STORY_ATOM_SECRET_TOO_SHORT/);
  await assert.rejects(startLocalStoryAtom({ dbPath: path.join(root, 'short.sqlite3'), openaiBase, dataDir, secret: 12345678901234567890123456789012, log: quiet }), /STORY_ATOM_SECRET_TOO_SHORT/);
  assert.equal(fs.existsSync(path.join(root, 'short.sqlite3')), false, 'a refused start opens no database');
});

test('replicateBase: a non-loopback base is refused; a loopback base sets REPLICATE_API_TOKEN to the placeholder only when it is unset', async () => {
  await assert.rejects(startLocalStoryAtom({ dbPath: path.join(root, 'replicate.sqlite3'), openaiBase, replicateBase: 'https://api.replicate.com/v1', dataDir, log: quiet }), /STORY_ATOM_REPLICATE_BASE_NOT_LOOPBACK/);
  assert.equal(fs.existsSync(path.join(root, 'replicate.sqlite3')), false, 'a refused start opens no database');
  const saved = process.env.REPLICATE_API_TOKEN;
  try {
    delete process.env.REPLICATE_API_TOKEN;
    const unset = await startLocalStoryAtom({ dbPath: path.join(root, 'replicate.sqlite3'), openaiBase, replicateBase: 'http://127.0.0.1:9/replicate', dataDir, log: quiet });
    assert.equal(process.env.REPLICATE_API_TOKEN, 'via-proxy');
    await unset.close();
    process.env.REPLICATE_API_TOKEN = 'already-set';
    const set = await startLocalStoryAtom({ dbPath: path.join(root, 'replicate.sqlite3'), openaiBase, replicateBase: 'http://127.0.0.1:9/replicate', dataDir, log: quiet });
    assert.equal(process.env.REPLICATE_API_TOKEN, 'already-set', 'an existing token is left as it is');
    await set.close();
    delete process.env.REPLICATE_API_TOKEN;
    await assert.rejects(startLocalStoryAtom({ dbPath: path.join(root, 'other.sqlite3'), openaiBase, replicateBase: 'http://127.0.0.1:9/replicate', dataDir: path.join(root, 'elsewhere'), log: quiet }), /STORY_ATOM_DATA_DIR_MISMATCH/);
    assert.equal(process.env.REPLICATE_API_TOKEN, undefined, 'a refused start restores REPLICATE_API_TOKEN');
  } finally {
    if (saved === undefined) delete process.env.REPLICATE_API_TOKEN; else process.env.REPLICATE_API_TOKEN = saved;
  }
});

test('no Supabase module is reachable from the host (static import graph)', () => {
  const here = path.dirname(fileURLToPath(import.meta.url));
  const vendor = path.resolve(here, '../../vendor/story-atom');
  const seen = new Set();
  const walk = file => {
    if (seen.has(file)) return;
    seen.add(file);
    const src = fs.readFileSync(file, 'utf8');
    for (const m of src.matchAll(/(?:from\s+|import\s*\(\s*)['"](\.{1,2}\/[^'"]+)['"]/g)) walk(path.resolve(path.dirname(file), m[1]));
  };
  const hostFile = path.join(here, 'story-atom-host.mjs');
  walk(hostFile);
  // the vendored roots are the host's own dynamic imports (new URL('service/...', VENDOR)), read from its source so the list cannot drift
  const roots = [...fs.readFileSync(hostFile, 'utf8').matchAll(/new URL\('([^']+)', VENDOR\)/g)].map(m => m[1]);
  assert.ok(roots.length >= 4, `host imports vendored roots: ${roots.join(', ')}`);
  for (const rel of roots) walk(path.join(vendor, rel));
  const reached = [...seen].map(f => path.relative(vendor, f).replaceAll('\\', '/'));
  assert.ok(reached.includes('service/sa/store/commit.mjs'), 'the commit store is in the graph');
  assert.ok(!reached.some(f => /store\/(supabase|index)\.mjs$/.test(f)), `Supabase reached: ${reached.filter(f => /store\//.test(f)).join(', ')}`);
});

test('close: the host stops; a closed store refuses writes', async () => {
  await host.close();
  await assert.rejects(host.store.insert('sa_users', { id: 'user_late', email: null, display_name: 'late', auth_subject: null }));
  await assert.rejects(call({ port: portOf(host.origin), method: 'GET', path: '/health' }), /ECONNREFUSED|socket hang up|aborted|ECONNRESET/);
});
