#!/usr/bin/env node
// SAMO 08/09: Story Atom's own MCP resource, using canonical asynchronous tool services.
import { createServer } from 'node:http';
import { randomBytes } from 'node:crypto';
import { pathToFileURL } from 'node:url';
import { createRuntimeAuthentication } from './runtime_authentication.mjs';
import { authenticationFailure } from './authentication.mjs';
import { clientMemory, negotiate } from './hosts.mjs';
import { reinforceToolResult } from './response_reinforcement.mjs';

const identifier = prefix => prefix + '_' + randomBytes(32).toString('hex');
const safeCode = error => /^[a-z][a-z0-9_]*$/i.test(error?.code || '') ? error.code : 'operation_failed';
async function readBody(request) {
  let size = 0; const chunks = [];
  for await (const chunk of request) { size += chunk.length; if (size > 262144) throw Object.assign(Error('request_too_large'), { code: 'request_too_large' }); chunks.push(chunk); }
  try { return JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { throw Object.assign(Error('parse_error'), { code: 'parse_error' }); }
}
export function createStoryAtomServer({ authentication, toolService, observe = () => {} }) {
  if (!authentication?.authenticate || !Array.isArray(toolService?.tools) || typeof toolService.call !== 'function') throw Error('story_service_not_configured');
  const memory = clientMemory();
  const declared = new Map(toolService.tools.map(tool => [tool.name, tool]));
  const descriptors = toolService.tools.map(({ scopes, requiredScopes, ...tool }) => ({
    ...tool, securitySchemes: [{ type: 'oauth2', scopes: requiredScopes || scopes || ['projects:read'] }],
  }));
  return createServer(async (request, response) => {
    const path = new URL(request.url, authentication.publicOrigin).pathname;
    const send = (status, value, extra = {}) => { response.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store', ...extra }); response.end(value === undefined ? '' : JSON.stringify(value)); };
    if (path.startsWith('/internal/') || path.startsWith('/oauth/') || ['/authorize', '/token', '/register', '/revoke'].includes(path)) return send(404, { error: 'not_found' });
    if (request.method === 'GET' && ['/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp'].includes(path)) return send(200, authentication.authority.protectedResource(authentication.resource));
    if (request.method === 'GET' && ['/health', '/healthz'].includes(path)) return send(200, { service: 'story_atom', status: 'ok' });
    if (path !== '/mcp') return send(404, { error: 'not_found' });
    if (request.method === 'OPTIONS') return send(204, undefined, { Allow: 'POST, GET, DELETE, OPTIONS' });
    let identity;
    try { identity = await authentication.authenticate(request.headers.authorization); }
    catch (error) {
      const failure = authenticationFailure(error);
      return send(failure.status, { error: failure.error }, failure.status === 401 ? {
        'WWW-Authenticate': 'Bearer resource_metadata="' + authentication.publicOrigin + '/.well-known/oauth-protected-resource", error="invalid_token"',
      } : {});
    }
    if (request.method === 'DELETE') return send(200, {});
    if (request.method !== 'POST') return send(405, { error: 'method_not_allowed' });
    const correlation_id = identifier('request');
    try {
      const input = await readBody(request);
      if (!input || typeof input !== 'object' || Array.isArray(input)) return send(400, { jsonrpc: '2.0', id: null, error: { code: -32600, message: 'Invalid request' } });
      if (input.id === undefined) return send(202);
      const key = identity.owner_user_id + ':' + identity.client_id;
      const init = input.method === 'initialize' ? input.params : null;
      if (init) memory.remember(key, { clientInfo: init.clientInfo, capabilities: init.capabilities });
      const known = init || memory.recall(key) || {};
      const profile = negotiate({ clientInfo: known.clientInfo, capabilities: known.capabilities,
        oauthClientName: identity.client_name, userAgent: request.headers['user-agent'], scopes: identity.scopes,
        service: { ui: Boolean(toolService.resources) } });
      const context = Object.freeze({ ...identity, profile, agent: profile.host });
      let result;
      if (input.method === 'server/discover') return send(400, { jsonrpc: '2.0', id: input.id, error: { code: -32022, message: 'Unsupported protocol version', data: { supported: ['2025-06-18'] } } });
      if (input.method === 'initialize') result = {
        protocolVersion: '2025-06-18', capabilities: { tools: {}, ...(toolService.resources ? { resources: {} } : {}) },
        serverInfo: { name: 'story_atom', title: 'Story Atom', version: '1.0.0' },
        ...(toolService.instructions ? { instructions: toolService.instructions } : {}),
      };
      else if (input.method === 'ping') result = {};
      else if (input.method === 'tools/list') result = { tools: descriptors };
      else if (input.method === 'resources/list' && toolService.resources) result = await toolService.resources.list(context);
      else if (input.method === 'resources/read' && toolService.resources) result = await toolService.resources.read(input.params?.uri, context);
      else if (input.method === 'tools/call') {
        const started = Date.now(), tool = declared.get(input.params?.name), args = input.params?.arguments ?? {};
        try {
          if (!tool) throw Object.assign(Error('unknown_tool'), { code: 'unknown_tool' });
          const required = tool.requiredScopes || tool.scopes || ['projects:read'];
          if (required.some(scope => !identity.scopes.includes(scope))) throw Object.assign(Error('insufficient_scope'), { code: 'insufficient_scope' });
          if (!args || typeof args !== 'object' || Array.isArray(args) || 'owner_user_id' in args || 'identity' in args)
            throw Object.assign(Error('invalid_request'), { code: 'invalid_request' });
          result = reinforceToolResult(await toolService.call(tool.name, args, context));
          observe({ correlation_id, owner_user_id: identity.owner_user_id, host: profile.host, tier: profile.tier,
            tool: tool.name, latency_ms: Date.now() - started, ok: true });
        } catch (error) {
          const code = safeCode(error);
          observe({ correlation_id, owner_user_id: identity.owner_user_id, host: profile.host, tier: profile.tier,
            tool: tool?.name || null, latency_ms: Date.now() - started, ok: false, code });
          result = reinforceToolResult({ isError: true, content: [{ type: 'text', text: code }], structuredContent: { code, correlation_id },
            ...(code === 'insufficient_scope' ? { _meta: { 'mcp/www_authenticate': ['Bearer resource_metadata="' + authentication.publicOrigin + '/.well-known/oauth-protected-resource", error="insufficient_scope"'] } } : {}) });
        }
      } else return send(200, { jsonrpc: '2.0', id: input.id, error: { code: -32601, message: 'Method not found' } });
      send(200, { jsonrpc: '2.0', id: input.id, result });
    } catch (error) {
      send(error.code === 'request_too_large' ? 413 : 400, { jsonrpc: '2.0', id: null, error: { code: -32700, message: 'Invalid request', data: { correlation_id } } });
    }
  });
}

export async function startStoryAtom({ env = process.env, authentication, toolService } = {}) {
  authentication ??= createRuntimeAuthentication({ env });
  if (!toolService) {
    const { createStoryToolService } = await import('./story_tools.mjs');
    toolService = createStoryToolService({ storage: authentication.storage });
  }
  const publicServer = createStoryAtomServer({ authentication, toolService });
  const privateServer = createServer(authentication.privateHandler);
  const publicPort = Number(env.PORT || env.SA_PORT || 7788), privatePort = Number(env.PRIVATE_PORT || 7789);
  if (publicPort === privatePort) throw Error('private_port_must_differ');
  await Promise.all([new Promise((resolve, reject) => { publicServer.once('error', reject); publicServer.listen(publicPort, '::', resolve); }),
    new Promise((resolve, reject) => { privateServer.once('error', reject); privateServer.listen(privatePort, '::', resolve); })]);
  const close = async () => { toolService.runtime?.stop?.(); await Promise.all([publicServer, privateServer].map(server => new Promise(resolve => server.close(resolve)))); };
  return { publicServer, privateServer, close };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const running = await startStoryAtom();
  console.log(JSON.stringify({ event: 'listening', service: 'story_atom' }));
  process.once('SIGTERM', async () => { await running.close(); process.exit(0); });
}
