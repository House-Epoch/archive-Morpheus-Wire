// Local mode: runChatTurn with a toolBridge. The CLI (the stub callModel) runs the tool loop itself over the bridge; the turn executes the
// calls through its own executor (SSE tool / tool_result, stored rows) and its final text is the answer (calls stays []).
import test from 'node:test';
import assert from 'node:assert/strict';
import { createMemoryStore } from '../store.mjs';
import { runChatTurn } from '../chat.mjs';
import { createStudioMcp } from './studio-mcp.mjs';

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
