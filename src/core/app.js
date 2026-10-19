// SAMO 08/09: one Morpheus resource; authorization and product identity come from Story Atom.
import express from 'express';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { ListToolsRequestSchema, CallToolRequestSchema, ListResourcesRequestSchema, ReadResourceRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import { loadConfig, SCOPES } from './config.js';
import { clientMemory, negotiate } from './router.js';
import { hostById, GENERIC } from './hosts.js';
import { reinforceToolResult } from '../samo/response_reinforcement.js';
import { createStoryAtomAuthenticator } from '../samo/story_atom_auth.js';

const codeOf = error => /^[a-z][a-z0-9_]*$/i.test(error?.code || '') ? error.code : 'operation_failed';
export function createApp({ env = process.env, service, toolService, authenticator, observe = () => {} } = {}) {
  const config = loadConfig(env, service);
  if (!Array.isArray(toolService?.tools) || typeof toolService.call !== 'function') throw Error('media_service_not_configured');
  authenticator ??= createStoryAtomAuthenticator({ internalUrl: config.storyAtomInternalUrl, serviceToken: env.SERVICE_TOKEN, resource: config.resource });
  const memory = clientMemory();
  const app = express(), declarations = new Map(toolService.tools.map(tool => [tool.name, tool]));
  const descriptors = toolService.tools.map(({ requiredScopes, scopes, ...tool }) => ({
    ...tool, securitySchemes: [{ type: 'oauth2', scopes: requiredScopes || scopes || ['media:read'] }],
  }));
  const challenge = 'Bearer resource_metadata="' + config.publicOrigin + '/.well-known/oauth-protected-resource", scope="' + SCOPES.join(' ') + '", error="invalid_token"';
  app.disable('x-powered-by');
  app.use((_req, res, next) => { res.set({ 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff' }); next(); });
  app.get(['/health', '/healthz'], (_req, res) => res.json({ status: 'ok', service: 'morpheus_wire' }));
  app.get(['/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp'], (_req, res) => res.json(authenticator.protectedResource(config.authorizationIssuer)));
  app.use('/mcp', express.json({ limit: '256kb' }));
  app.all('/mcp', async (req, res) => {
    if (req.method === 'OPTIONS') return res.status(204).set('Allow', 'GET, POST, DELETE, OPTIONS').end();
    let identity;
    try { identity = await authenticator.authenticate(req.get('authorization')); }
    catch (error) {
      const status = [401, 403, 404].includes(error.status) ? error.status : 503;
      if (status === 401) res.set('WWW-Authenticate', challenge);
      return res.status(status).json({ error: status === 503 ? 'authentication_unavailable' : 'unauthorized' });
    }
    if (req.body?.method === 'server/discover') return res.status(400).json({ jsonrpc: '2.0', id: req.body.id ?? null,
      error: { code: -32022, message: 'Unsupported protocol version', data: { supported: ['2025-06-18'] } } });
    const key = identity.owner_user_id + ':' + identity.client_id;
    const init = req.body?.method === 'initialize' ? req.body.params : null;
    if (init) memory.remember(key, { clientInfo: init.clientInfo, capabilities: init.capabilities });
    const known = init || memory.recall(key) || {};
    const detected = negotiate({ clientInfo: known.clientInfo, capabilities: known.capabilities, oauthClientName: identity.client_name, userAgent: req.get('user-agent'), scopes: identity.scopes, service: { ui: Boolean(toolService.resources) } });
    const profile = Object.freeze({ ...detected, tier: (hostById(detected.host) || GENERIC).tier });
    const context = Object.freeze({ ...identity, profile, agent: profile.host });
    const server = new Server({ name: 'morpheus_wire', title: 'Morpheus Wire', version: config.version }, {
      capabilities: { tools: {}, ...(toolService.resources ? { resources: {} } : {}) },
      ...(toolService.instructions ? { instructions: toolService.instructions } : {}),
    });
    server.setRequestHandler(ListToolsRequestSchema, async () => ({ tools: descriptors }));
    server.setRequestHandler(CallToolRequestSchema, async ({ params }) => {
      const tool = declarations.get(params.name), args = params.arguments ?? {}, started = Date.now();
      try {
        if (!tool) throw Object.assign(Error('unknown_tool'), { code: 'unknown_tool' });
        if ((tool.requiredScopes || tool.scopes || ['media:read']).some(scope => !identity.scopes.includes(scope)))
          throw Object.assign(Error('insufficient_scope'), { code: 'insufficient_scope' });
        if (!args || typeof args !== 'object' || Array.isArray(args) || 'owner_user_id' in args || 'identity' in args)
          throw Object.assign(Error('invalid_request'), { code: 'invalid_request' });
        const result = reinforceToolResult(await toolService.call(tool.name, args, context));
        observe({ owner_user_id: identity.owner_user_id, host: profile.host, tier: profile.tier,
          tool: tool.name, latency_ms: Date.now() - started, ok: true });
        return result;
      } catch (error) {
        const code = codeOf(error);
        observe({ owner_user_id: identity.owner_user_id, host: profile.host, tier: profile.tier,
          tool: tool?.name || null, latency_ms: Date.now() - started, ok: false, code });
        return reinforceToolResult({ isError: true, content: [{ type: 'text', text: code }], structuredContent: { code },
          ...(code === 'insufficient_scope' ? { _meta: { 'mcp/www_authenticate': [challenge] } } : {}) });
      }
    });
    if (toolService.resources) {
      server.setRequestHandler(ListResourcesRequestSchema, () => toolService.resources.list(context));
      server.setRequestHandler(ReadResourceRequestSchema, ({ params }) => toolService.resources.read(params.uri, context));
    }
    const transport = new StreamableHTTPServerTransport({ sessionIdGenerator: undefined, enableJsonResponse: true });
    let closed = false;
    const close = () => { if (closed) return; closed = true; void transport.close().catch(() => {}); void server.close().catch(() => {}); };
    res.on('close', close);
    try { await server.connect(transport); await transport.handleRequest(req, res, req.body); }
    catch { if (!res.headersSent) res.status(500).json({ error: 'operation_failed' }); close(); }
  });
  // Old local OAuth, browser product mutations, graph/document/vault tools and SDK routing are absent.
  app.use((_req, res) => res.status(404).json({ error: 'not_found' }));
  app.use((error, _req, res, _next) => { if (!res.headersSent) res.status(error.status === 413 ? 413 : 400).json({ error: 'invalid_request' }); });
  return app;
}