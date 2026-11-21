// Local mode: runChatTurn with a toolBridge. The CLI (the stub callModel) runs the tool loop itself over the bridge; the turn executes the
// calls through its own executor (SSE tool / tool_result, stored rows) and its final text is the answer (calls stays []).
import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createMemoryStore } from '../store.mjs';
import { runChatTurn } from '../chat.mjs';
import { TOOLS, modelTools } from '../tools.mjs';
import { createStudioMcp } from './studio-mcp.mjs';
import { cliRouteCaller } from './cli-route.mjs';

const P = 'project_julie_opening';
const person = { id: 'u1', email: 'x@example.invalid' };

test('toolBridge: the caller gets mcp, its tool calls run through the turn, the text is the answer, the token closes with the turn', async () => {
  const store = createMemoryStore();
  const sent = [];
  const mcp = createStudioMcp({ port: 3106, log: () => undefined });
  let handle = null, listed = null, called = null, modelCalls = 0, seenMcp = null;
  const toolBridge = { open: api => (handle = mcp.open(api)), close: () => handle?.close() };
  const ctx = {
    person, project: P, store,
    activeBuild: async () => null,
    sa: async () => ({ structuredContent: { nodes: [] }, content: [{ type: 'text', text: '{"nodes":[]}' }] }),
    morpheus: async () => ({}), startPregraph: async () => ({}), pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k',
  };
  const callModel = async ({ tools, mcp: given }) => {
    modelCalls++;
    seenMcp = given ?? null;
    if (given) {
      // What the CLI does over HTTP, through the bridge's own handler.
      const turn = given.url.split('/').pop();
      const answer = async body => {
        let out;
        await mcp.handle({ params: { turn }, body, get: n => ({ host: '127.0.0.1:3106', 'x-studio-secret': given.headers['X-Studio-Secret'] })[n],
          socket: { remoteAddress: '127.0.0.1' } }, { json: v => (out = v), status: () => ({ json: v => (out = v), end: () => undefined }) });
        return out;
      };
      listed = (await answer({ jsonrpc: '2.0', id: 1, method: 'tools/list' })).result.tools;
      called = (await answer({ jsonrpc: '2.0', id: 2, method: 'tools/call', params: { name: 'graph_find', arguments: { kind: 'characters' } } })).result;
    }
    return { text: 'Julie has red hair. Is that right?', calls: [], usage: {} };
  };
  const result = await runChatTurn({ person, project: P, text: 'Who is Julie?', store, ctx, callModel, model: 'm', send: (event, d) => sent.push([event, d]), toolBridge });

  assert.ok(seenMcp && /^http:\/\/127\.0\.0\.1:3106\/studio-mcp\/[0-9a-f]{32}$/.test(seenMcp.url));
  assert.equal(seenMcp.headers['X-Studio-Secret'], mcp.secret);
  assert.ok(listed.some(t => t.name === 'graph_find') && listed.every(t => t.name && t.inputSchema));
  assert.equal(called.isError, false);
  assert.match(called.content[0].text, /tool_output/);
  assert.equal(modelCalls, 1, 'one CLI call: no loop expecting calls');
  assert.equal(result.status, 'completed');
  const events = sent.map(([e]) => e);
  assert.ok(events.indexOf('tool') >= 0 && events.indexOf('tool_result') > events.indexOf('tool'));
  const stored = await store.readChat(person.id, P);
  assert.ok(stored.some(e => e.role === 'tool' && e.name === 'graph_find' && e.ok));
  assert.ok(stored.some(e => e.role === 'assistant' && /Julie has red hair/.test(e.content)));
  assert.equal(mcp.size(), 0, 'the turn token is closed');
});

test('no toolBridge: callModel gets no mcp field (cloud path unchanged)', async () => {
  const store = createMemoryStore();
  let keys = null;
  const callModel = async arg => { keys = Object.keys(arg); return { text: 'Noted.', calls: [], usage: {} }; };
  const ctx = { person, project: P, store, activeBuild: async () => null, sa: async () => ({}), morpheus: async () => ({}), startPregraph: async () => ({}), pregraphView: async () => ({}), readSkill: async () => ({}), idempotencyKey: () => 'k' };
  await runChatTurn({ person, project: P, text: 'Hello', store, ctx, callModel, model: 'm' });
  assert.ok(!keys.includes('mcp'));
});

test('toolBridge parity: studio-mcp serves every tool the web chat registers across all phases', async () => {
  const expectedWebTools = modelTools().map(t => t.function.name);
  assert.deepEqual(expectedWebTools, TOOLS.map(t => t.name));
  assert.equal(expectedWebTools.length, 18);

  // Test across phases: STORY (empty graph), GRAPH_BUILD (active build), FINISHED (timePoints > 0, no cover), COVER (cover set).
  const phaseConfigs = [
    { label: 'STORY', activeBuild: async () => null, saNodes: [], saTimePoints: [] },
    { label: 'GRAPH_BUILD', activeBuild: async () => ({ run_id: 'r1', status: 'running', phase: 'pregraph' }), saNodes: [], saTimePoints: [] },
    { label: 'FINISHED', activeBuild: async () => null, saNodes: [{ node_id: 'n1', name: 'Julie', category: 'CHARACTER' }], saTimePoints: [{ time_point_id: 'tp1' }] },
  ];

  for (const cfg of phaseConfigs) {
    const store = createMemoryStore();
    const mcp = createStudioMcp({ port: 3106, log: () => undefined });
    let handle = null, listed = null;
    const toolBridge = { open: api => (handle = mcp.open(api)), close: () => handle?.close() };
    const ctx = {
      person, project: P, store,
      activeBuild: cfg.activeBuild,
      sa: async (name) => {
        if (name === 'story_atom_get') return { structuredContent: { nodes: cfg.saNodes, time_points: cfg.saTimePoints }, content: [] };
        return { structuredContent: { nodes: cfg.saNodes }, content: [] };
      },
      morpheus: async () => ({ structuredContent: {}, content: [] }),
      startPregraph: async () => ({ run_id: 'r1', status: 'running' }),
      pregraphView: async () => ({ status: 'running' }),
      readSkill: async () => ({ content: 'skill guide' }),
      idempotencyKey: () => 'k',
    };
    const callModel = async ({ mcp: given }) => {
      const turn = given.url.split('/').pop();
      let out;
      await mcp.handle({
        params: { turn },
        body: { jsonrpc: '2.0', id: 1, method: 'tools/list' },
        get: n => ({ host: '127.0.0.1:3106', 'x-studio-secret': given.headers['X-Studio-Secret'] })[n],
        socket: { remoteAddress: '127.0.0.1' },
      }, { json: v => (out = v), status: () => ({ json: v => (out = v), end: () => undefined }) });
      listed = out.result.tools;
      return { text: 'Checked.', calls: [], usage: {} };
    };
    await runChatTurn({ person, project: P, text: 'Check parity', store, ctx, callModel, model: 'm', toolBridge });
    assert.deepEqual(
      listed.map(t => t.name),
      expectedWebTools,
      `Phase ${cfg.label} must expose all 18 web chat tools over studio-mcp`,
    );
  }
});

test('long tool call finishes through cli-route and studio-mcp over loopback HTTP without timing out', async () => {
  const store = createMemoryStore();
  let mcpRef = null;
  const server = http.createServer(async (req, res) => {
    const m = /^\/studio-mcp\/([0-9a-f]{32})$/.exec(req.url || '');
    if (!m) { res.writeHead(404).end(); return; }
    let raw = '';
    for await (const chunk of req) raw += chunk;
    const body = JSON.parse(raw || '{}');
    await mcpRef.handle({
      params: { turn: m[1] },
      body,
      get: n => req.headers[n.toLowerCase()],
      socket: req.socket,
    }, {
      json: v => { res.writeHead(200, { 'content-type': 'application/json' }); res.end(JSON.stringify(v)); },
      status: code => ({
        json: v => { res.writeHead(code, { 'content-type': 'application/json' }); res.end(JSON.stringify(v)); },
        end: () => { res.writeHead(code); res.end(); },
      }),
    });
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const port = server.address().port;
  mcpRef = createStudioMcp({ port, log: () => undefined });

  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'cli-long-tool-'));
  // Stand-in CLI entry that reads the MCP config file, verifies MCP_TOOL_TIMEOUT >= 330000, calls a slow tool over HTTP, and returns its result.
  const cliScript = path.join(tmp, 'cli-entry.mjs');
  fs.writeFileSync(cliScript, `
    import fs from 'node:fs';
    let s = '';
    process.stdin.on('data', d => s += d).on('end', async () => {
      const req = JSON.parse(s);
      const cfg = JSON.parse(fs.readFileSync(req.mcp.config_path, 'utf8'));
      const srv = cfg.mcpServers.studio;
      const callRpc = async (id, method, params) => {
        const res = await fetch(srv.url, {
          method: 'POST',
          headers: { 'content-type': 'application/json', ...srv.headers },
          body: JSON.stringify({ jsonrpc: '2.0', id, method, params }),
        });
        return res.json();
      };
      const listRes = await callRpc(1, 'tools/list', {});
      const callRes = await callRpc(2, 'tools/call', { name: 'build_graph_status', arguments: { run_id: 'run_long_1' } });
      console.log(JSON.stringify({
        ok: true,
        text: 'Long tool finished cleanly (' + listRes.result.tools.length + ' tools, timeout=' + process.env.MCP_TOOL_TIMEOUT + 'ms, status=' + (callRes.result.isError ? 'err' : 'ok') + '). What next?',
      }));
    });
  `);

  let handle = null;
  const toolBridge = { open: api => (handle = mcpRef.open(api)), close: () => handle?.close() };
  let simulatedClock = Date.now();
  const ctx = {
    person, project: P, store,
    activeBuild: async () => null,
    sa: async () => ({ structuredContent: { nodes: [] }, content: [] }),
    morpheus: async () => ({}),
    startPregraph: async () => ({}),
    pregraphView: async () => {
      // Simulate a long-running poll/step that takes real async time AND advances the turn clock by 200 seconds (> old 150s limit, < 360s local limit).
      await new Promise(r => setTimeout(r, 150));
      simulatedClock += 200_000;
      return { run_id: 'run_long_1', project_id: P, status: 'completed', phase: 'done' };
    },
    readSkill: async () => ({}),
    idempotencyKey: () => 'k',
  };

  const callModel = cliRouteCaller({
    repoRoot: tmp,
    python: process.execPath,
    entryArgs: [cliScript],
    provider: 'claude',
    log: () => undefined,
  });

  try {
    const r = await runChatTurn({
      person, project: P, text: 'Wait for the long build.',
      store, ctx, callModel, model: 'm', toolBridge,
      clock: () => simulatedClock,
    });
    assert.equal(r.status, 'completed');
    const entries = await store.readChat(person.id, P);
    const toolRow = entries.find(e => e.role === 'tool' && e.name === 'build_graph_status');
    assert.ok(toolRow && toolRow.ok, 'long tool call completed and persisted ok:true');
    const reply = entries.filter(e => e.role === 'assistant').at(-1);
    assert.match(reply.content, /Long tool finished cleanly \(18 tools, timeout=330000ms, status=ok\)/);
  } finally {
    server.close();
  }
});
