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
const boot = () => startLocalStoryAtom({ dbPath, openaiBase, dataDir, log: quiet });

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
const mcp = (h, message, sid) => call({ port: portOf(h.origin), path: h.saPath, body: message, headers: { ...MCP_HEADERS, ...(sid ? { 'Mcp-Session-Id': sid } : {}) } });
const sdk = (h, message) => call({ port: portOf(h.origin), path: h.sdkPath, body: message, headers: MCP_HEADERS });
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
  const health = await call({ port: portOf(host.origin), method: 'GET', path: '/health' });
  assert.equal(health.status, 200);
  assert.deepEqual(health.json, { service: 'story-atom', mcp: '/mcp', store: 'commit' });
});

test('MCP over HTTP (tokenless dev mode): initialize, then tools/list shows the story_atom_* tools', async () => {
  const init = await mcp(host, { jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-06-18', clientInfo: { name: 'local-studio-test', version: '0' }, capabilities: {} } });
  assert.equal(init.status, 200);
  assert.equal(init.json.result.protocolVersion, '2025-06-18');
  assert.equal(init.json.result.serverInfo.name, 'story-atom');
  sid = init.headers['mcp-session-id'];
  assert.match(sid, /^session_[0-9a-f]{32}$/);

  const list = await mcp(host, { jsonrpc: '2.0', id: 2, method: 'tools/list' }, sid);
  assert.equal(list.status, 200);
  const names = list.json.result.tools.map(t => t.name);
  for (const required of ['story_atom_start', 'story_atom_projects', 'story_atom_next', 'story_atom_submit', 'story_atom_find', 'story_atom_pregraph_start']) {
    assert.ok(names.includes(required), `tools/list includes ${required}`);
  }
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

test('Host guard: a foreign Host is 403; 127.0.0.1 and localhost on the bound port are served', async () => {
  const port = portOf(host.origin);
  const foreign = await call({ port, method: 'GET', path: '/health', hostHeader: `evil.example:${port}` });
  assert.equal(foreign.status, 403);
  assert.equal(foreign.json.error, 'HOST_NOT_ALLOWED');
  const wrongPort = await call({ port, method: 'GET', path: '/health', hostHeader: '127.0.0.1:1' });
  assert.equal(wrongPort.status, 403);
  const local = await call({ port, method: 'GET', path: '/health', hostHeader: `localhost:${port}` });
  assert.equal(local.status, 200);
  const ip = await call({ port, method: 'GET', path: '/health', hostHeader: `127.0.0.1:${port}` });
  assert.equal(ip.status, 200);
  const mcpForeign = await call({ port, path: '/mcp', body: { jsonrpc: '2.0', id: 9, method: 'ping' }, headers: MCP_HEADERS, hostHeader: 'rebind.example' });
  assert.equal(mcpForeign.status, 403);
});

test('close, then reopen on the same dbPath: the project is still there', async () => {
  await host.close();
  await host.close();   // safe to call twice
  host = await boot();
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
