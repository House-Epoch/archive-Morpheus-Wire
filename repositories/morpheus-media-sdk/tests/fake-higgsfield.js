import { randomUUID } from 'node:crypto';
import express from 'express';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';

// A fake Higgsfield MCP server: generate_image and generate_video (params.medias), media_import_url and jobs_wait, with the
// live tool shapes. state.status drives every job; state.url is the finished result.
export async function higgsfield() {
  const params = { anyOf: [{ type: 'object', additionalProperties: {}, required: ['model'], properties: { model: { type: 'string' }, prompt: { type: 'string' },
    medias: { type: 'array', items: { type: 'object', properties: { role: { type: 'string' }, value: { type: 'string' } }, required: ['value', 'role'] } } } }, { type: 'string' }] };
  const tools = [
    { name: 'generate_image', description: 'Fixture image generation', inputSchema: { type: 'object', required: ['params'], properties: { params } } },
    { name: 'generate_video', description: 'Fixture video generation', inputSchema: { type: 'object', required: ['params'], properties: { params } } },
    { name: 'media_import_url', description: 'Import an HTTPS URL', inputSchema: { type: 'object', required: ['url'], properties: { url: { type: 'string' }, type: { type: 'string', enum: ['auto', 'image', 'video', 'audio'] } } } },
    { name: 'jobs_wait', description: 'Long-poll jobs', inputSchema: { type: 'object', required: ['jobs'], properties: { timeout_seconds: { type: 'integer', minimum: 0, maximum: 15 },
      jobs: { type: 'array', minItems: 1, maxItems: 12, items: { type: 'object', required: ['index', 'job_id'], properties: { index: { type: 'integer' }, job_id: { type: 'string' } } } } } } },
  ];
  const state = { calls: [], status: 'in_progress', url: 'https://cdn.higgsfield.ai/out/result.png', jobs: [] };
  const app = express(); app.use(express.json());
  app.post('/mcp', async (req, res) => {
    if (req.get('authorization') !== 'Bearer provider-test-secret') return res.sendStatus(401);
    const server = new Server({ name: 'fixture-higgsfield', version: '1.0.0' }, { capabilities: { tools: {} } });
    server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools }));
    server.setRequestHandler(CallToolRequestSchema, async r => {
      const { name, arguments: a } = r.params;
      state.calls.push({ name, arguments: a });
      const json = v => ({ content: [{ type: 'text', text: JSON.stringify(v) }] });
      if (name === 'media_import_url') return json({ media_id: 'hf-media-' + state.calls.filter(c => c.name === name).length, type: a.type });
      if (name === 'generate_image' || name === 'generate_video') { const id = randomUUID(); state.jobs.push(id); return json({ job_id: id, status: 'queued' }); }
      if (name === 'jobs_wait') return json({ jobs: a.jobs.map(j => ({ ...j, status: state.status, ...(state.status === 'completed' ? { results: [{ url: state.url }] } : {}) })), all_terminal: state.status !== 'in_progress' });
      return { isError: true, content: [{ type: 'text', text: 'unknown tool' }] };
    });
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    res.on('close', () => { void transport.close(); void server.close(); });
    await server.connect(transport); await transport.handleRequest(req, res, req.body);
  });
  const server = app.listen(0, '127.0.0.1'); await new Promise(r => server.on('listening', r));
  return { state, url: 'http://127.0.0.1:' + server.address().port + '/mcp', close: () => new Promise(r => server.close(r)), count: name => state.calls.filter(c => c.name === name).length };
}
