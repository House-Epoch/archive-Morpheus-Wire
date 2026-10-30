import test from 'node:test';
import assert from 'node:assert/strict';
import express from 'express';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { withProviderSession } from '../src/core/execution/provider-session.js';

// Live 2026-10-30 10:30 UTC: Higgsfield answered with a property its own declared output schema does not list; the SDK's callTool
// threw "Structured content does not match the tool's output schema" and the job was dropped. A provider's answer is read by
// Morpheus Wire itself: its declared output schema never drops it (on a submission it would lose a paid job's receipt).
test('a provider answer with properties its own output schema does not list is still returned, never dropped', async t => {
  const app = express(); app.use(express.json());
  const tool = { name: 'media_import_url', description: 'Import', inputSchema: { type: 'object', properties: { url: { type: 'string' } } },
    outputSchema: { type: 'object', properties: { media_id: { type: 'string' } }, required: ['media_id'], additionalProperties: false } };
  app.post('/mcp', async (req, res) => {
    const server = new Server({ name: 'drifting-provider', version: '1.0.0' }, { capabilities: { tools: {} } });
    server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: [tool] }));
    server.setRequestHandler(CallToolRequestSchema, async () => ({ content: [{ type: 'text', text: '{"media_id":"hf-1","type":"image"}' }],
      structuredContent: { media_id: 'hf-1', type: 'image' } }));
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => { void transport.close(); void server.close(); });
    await server.connect(transport); await transport.handleRequest(req, res, req.body);
  });
  const listener = app.listen(0, '127.0.0.1'); await new Promise(r => listener.on('listening', r));
  t.after(() => new Promise(r => listener.close(r)));
  const out = await withProviderSession({ url: 'http://127.0.0.1:' + listener.address().port + '/mcp', token: 't', version: 'test' }, async s => {
    await s.tools(); // the client learns the declared output schema, as before every real call
    return s.call('media_import_url', { url: 'https://example.com/a.png' });
  });
  assert.deepEqual(out.structuredContent, { media_id: 'hf-1', type: 'image' });
});
