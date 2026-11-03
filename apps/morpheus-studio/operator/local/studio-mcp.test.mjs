import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import net from 'node:net';
import { createHmac } from 'node:crypto';
import express from 'express';
import { createStudioMcp, fromThisMachine, hostIsLocal, launchGate, launchMac } from './studio-mcp.mjs';

const DEFS = [{ type: 'function', function: { name: 'graph_find', description: 'Find things.', parameters: { type: 'object', properties: { kind: { type: 'string' } } } } }];

async function boot() {
  const lines = [];
  const mcp = createStudioMcp({ port: 0, log: l => lines.push(l) });
  const calls = [];
  const events = [];
  const handle = mcp.open({
    tools: () => DEFS,
    execute: async (name, args) => {
      calls.push([name, args]);
      events.push({ event: 'tool', name }, { event: 'tool_result', name, ok: true });
      if (JSON.parse(args).boom) throw new Error('kaput');
      return { ok: true, text: '<tool_output>ok</tool_output>', structured: { n: 1 } };
    },
  });
  const app = express();
  app.use(express.json());
  app.post('/studio-mcp/:turn', mcp.handle);
  const server = await new Promise(r => { const s = app.listen(0, '127.0.0.1', () => r(s)); });
  const port = server.address().port;
  const token = handle.mcp.url.split('/').pop();
  const post = (path, body, headers = {}) => new Promise((resolve, reject) => {
    const data = JSON.stringify(body);
    const req = http.request({ host: '127.0.0.1', port, path, method: 'POST', headers: { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(data), ...headers } }, res => {
      let text = ''; res.on('data', d => (text += d)); res.on('end', () => resolve({ status: res.statusCode, body: text ? JSON.parse(text) : null }));
    });
    req.on('error', reject); req.end(data);
  });
  return { mcp, handle, lines, calls, events, server, port, token, post, auth: { 'X-Studio-Secret': mcp.secret } };
}
const rpc = (id, method, params) => ({ jsonrpc: '2.0', id, method, params });

test('auth: missing or wrong secret is 401, a foreign Host is 403, an unknown turn is 404, a closed turn is 404', async () => {
  const t = await boot();
  try {
    const p = '/studio-mcp/' + t.token;
    assert.equal((await t.post(p, rpc(1, 'initialize', {}))).status, 401);
    assert.equal((await t.post(p, rpc(1, 'initialize', {}), { 'X-Studio-Secret': 'x'.repeat(64) })).status, 401);
    assert.equal((await t.post(p, rpc(1, 'initialize', {}), { ...t.auth, Host: 'evil.example' })).status, 403);
    assert.equal((await t.post(p, rpc(1, 'initialize', {}), { ...t.auth, Host: 'localhost.evil.example:3106' })).status, 403);
    assert.equal((await t.post('/studio-mcp/nope', rpc(1, 'initialize', {}), t.auth)).status, 404);
    assert.equal((await t.post(p, rpc(1, 'initialize', {}), { ...t.auth, Host: 'localhost:3106' })).status, 200);
    t.handle.close();
    assert.equal((await t.post(p, rpc(1, 'initialize', {}), t.auth)).status, 404);
  } finally { t.server.close(); }
});

test('a request with no Host header is refused', async () => {
  const t = await boot();
  try {
    const raw = await new Promise((resolve, reject) => {
      const s = net.connect(t.port, '127.0.0.1', () => {
        const body = JSON.stringify(rpc(1, 'initialize', {}));
        s.write('POST /studio-mcp/' + t.token + ' HTTP/1.0\r\nX-Studio-Secret: ' + t.mcp.secret + '\r\nContent-Type: application/json\r\nContent-Length: ' + body.length + '\r\n\r\n' + body);
      });
      let out = ''; s.on('data', d => (out += d)); s.on('end', () => resolve(out)); s.on('error', reject);
    });
    assert.match(raw, /^HTTP\/1\.1 403/);
  } finally { t.server.close(); }
});

test('hostIsLocal / fromThisMachine fail closed', () => {
  const req = (host, addr) => ({ get: n => (n === 'host' ? host : undefined), socket: { remoteAddress: addr } });
  assert.equal(hostIsLocal(req('localhost:3106')), true);
  assert.equal(hostIsLocal(req('127.0.0.1:3106')), true);
  assert.equal(hostIsLocal(req('[::1]:3106')), true);
  assert.equal(hostIsLocal(req(undefined)), false);
  assert.equal(hostIsLocal(req('evil.example')), false);
  assert.equal(hostIsLocal(req('127.0.0.1.evil.example')), false);
  assert.equal(hostIsLocal(req('a b')), false);
  assert.equal(fromThisMachine(req('localhost', '127.0.0.1')), true);
  assert.equal(fromThisMachine(req('localhost', '192.168.1.5')), false);
});

test('initialize, notification, tools/list mirrors the turn registry, tools/call routes to the executor', async () => {
  const t = await boot();
  try {
    const p = '/studio-mcp/' + t.token;
    const init = await t.post(p, rpc(1, 'initialize', { protocolVersion: '2025-06-18' }), t.auth);
    assert.equal(init.body.result.protocolVersion, '2025-06-18');
    assert.deepEqual(init.body.result.capabilities, { tools: {} });
    assert.equal((await t.post(p, { jsonrpc: '2.0', method: 'notifications/initialized' }, t.auth)).status, 202);
    const list = await t.post(p, rpc(2, 'tools/list', {}), t.auth);
    assert.deepEqual(list.body.result.tools, [{ name: 'graph_find', description: 'Find things.', inputSchema: DEFS[0].function.parameters }]);
    const ok = await t.post(p, rpc(3, 'tools/call', { name: 'graph_find', arguments: { kind: 'characters' } }), t.auth);
    assert.deepEqual(t.calls, [['graph_find', '{"kind":"characters"}']]);
    assert.deepEqual(t.events.map(e => e.event), ['tool', 'tool_result']);
    assert.equal(ok.body.result.isError, false);
    assert.equal(ok.body.result.content[0].text, '<tool_output>ok</tool_output>');
    assert.deepEqual(ok.body.result.structuredContent, { n: 1 });
    const bad = await t.post(p, rpc(4, 'tools/call', { name: 'rm_rf', arguments: {} }), t.auth);
    assert.equal(bad.body.error.message, 'unknown_tool');
    const boom = await t.post(p, rpc(5, 'tools/call', { name: 'graph_find', arguments: { boom: true } }), t.auth);
    assert.equal(boom.body.result.isError, true);
    assert.equal((await t.post(p, rpc(6, 'nope', {}), t.auth)).body.error.code, -32601);
    const logged = t.lines.map(l => JSON.parse(l));
    assert.deepEqual(logged.map(l => [l.studio_mcp, l.tool, l.ok]), [['call', 'graph_find', true], ['call', 'graph_find', false]]);
    assert.ok(logged.every(l => Number.isFinite(l.ms)));
  } finally { t.server.close(); }
});

test('open() hands the caller an unguessable per-turn url and the secret header', () => {
  const mcp = createStudioMcp({ port: 3106 });
  const a = mcp.open({ tools: () => [], execute: async () => ({}) }), b = mcp.open({ tools: () => [], execute: async () => ({}) });
  assert.match(a.mcp.url, /^http:\/\/127\.0\.0\.1:3106\/studio-mcp\/[0-9a-f]{32}$/);
  assert.notEqual(a.mcp.url, b.mcp.url);
  assert.equal(a.mcp.headers['X-Studio-Secret'], mcp.secret);
  assert.equal(mcp.size(), 2);
  a.close();
  assert.equal(mcp.size(), 1);
});

test('launchMac is HMAC-SHA256(secret, nonce) for a 16-128 hex nonce, else omitted', () => {
  const nonce = 'ab12cd34ef567890ab12cd34ef567890';
  assert.equal(launchMac('s3cret', nonce), createHmac('sha256', 's3cret').update(nonce).digest('hex'));
  assert.equal(launchMac('s3cret', 'abc'), undefined);
  assert.equal(launchMac('s3cret', 'zz'.repeat(16)), undefined);
  assert.equal(launchMac('s3cret', 'a'.repeat(129)), undefined);
  assert.equal(launchMac('', nonce), undefined);
  assert.equal(launchMac('s3cret', undefined), undefined);
});

test('launchGate: health is open, other /studio-api routes need X-Studio-Launch, unset secret gates nothing', async () => {
  const run = async (secret, path, header) => {
    const app = express();
    app.use('/studio-api', launchGate(secret));
    app.get('/studio-api/health', (_q, r) => r.json({ ok: true }));
    app.get('/studio-api/projects', (_q, r) => r.json({ ok: true }));
    const server = await new Promise(r => { const s = app.listen(0, '127.0.0.1', () => r(s)); });
    try { return (await fetch('http://127.0.0.1:' + server.address().port + path, { headers: header ? { 'X-Studio-Launch': header } : {} })).status; }
    finally { server.close(); }
  };
  assert.equal(await run('k', '/studio-api/health'), 200);
  assert.equal(await run('k', '/studio-api/projects'), 403);
  assert.equal(await run('k', '/studio-api/projects', 'wrong'), 403);
  assert.equal(await run('k', '/studio-api/projects', 'k'), 200);
  assert.equal(await run('', '/studio-api/projects'), 200);
});


test('handleDirect (POST /studio-mcp): exposes modelTools, instructions, and executeDirect for external CLI agents on loopback', async () => {
  const executed = [];
  const mcp = createStudioMcp({
    port: 0,
    log: () => {},
    instructions: () => 'STUDIO INSTRUCTIONS v1',
    directTools: () => DEFS,
    executeDirect: async body => {
      executed.push(body);
      return { ok: true, data: { items: ['julie'] } };
    },
  });
  const app = express();
  app.use(express.json());
  app.post('/studio-mcp', mcp.handleDirect);
  const server = await new Promise(r => { const s = app.listen(0, '127.0.0.1', () => r(s)); });
  const port = server.address().port;
  try {
    const post = (path, body, headers = {}) => fetch(`http://127.0.0.1:${port}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...headers },
      body: JSON.stringify(body),
    }).then(async r => ({ status: r.status, body: await r.json().catch(() => null) }));

    const init = await post('/studio-mcp', rpc(1, 'initialize', { protocolVersion: '2025-06-18' }));
    assert.equal(init.status, 200);
    assert.equal(init.body.result.instructions, 'STUDIO INSTRUCTIONS v1');

    const list = await post('/studio-mcp', rpc(2, 'tools/list', {}));
    assert.equal(list.body.result.tools.length, 1);
    assert.equal(list.body.result.tools[0].name, 'graph_find');

    const called = await post('/studio-mcp?project=project_123', rpc(3, 'tools/call', { name: 'graph_find', arguments: { kind: 'characters' } }));
    assert.equal(called.body.result.isError, false);
    assert.deepEqual(called.body.result.structuredContent, { items: ['julie'] });
    assert.deepEqual(executed, [{ name: 'graph_find', arguments: { kind: 'characters' }, project_id: 'project_123', conversation_id: undefined }]);
  } finally {
    server.close();
  }
});
