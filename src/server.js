import { createServer } from 'node:http';
import { pathToFileURL } from 'node:url';
import { createApp } from './core/app.js';
import { service } from './service.js';
import { createStoryAtomAuthenticator } from './samo/story_atom_auth.js';
import { createMediaRpc, createMediaStorage } from './samo/media_storage.js';
import { createMediaToolService } from './samo/media_tools.js';

export function createPrivateMediaHandler({ authenticator, toolService, queue }) {
  return async (request, response) => {
    const send = (status, value) => { response.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' }); response.end(JSON.stringify(value)); };
    try {
      authenticator.verifyServiceToken(request.headers);
      const path = new URL(request.url, 'http://private.invalid').pathname;
      if (request.method !== 'POST' || !['/internal/media/read', '/internal/media/prepare', '/internal/media/approve'].includes(path)) return send(404, { error: 'not_found' });
      const chunks = []; let length = 0;
      for await (const chunk of request) { length += chunk.length; if (length > 262144) return send(413, { error: 'request_too_large' }); chunks.push(chunk); }
      let input; try { input = JSON.parse(Buffer.concat(chunks).toString('utf8')); } catch { return send(400, { error: 'invalid_request' }); }
      if (!input || typeof input !== 'object' || Array.isArray(input)) return send(400, { error: 'invalid_request' });
      const allowed = path === '/internal/media/read' ? ['owner_user_id', 'project_id', 'workspace_id', 'run_id']
        : path === '/internal/media/prepare' ? ['owner_user_id', 'project_id', 'workspace_id', 'manifest']
        : ['owner_user_id', 'project_id', 'workspace_id', 'run_id', 'manifest_hash', 'manifest_version', 'approval_id'];
      if (Object.keys(input).some(key => !allowed.includes(key))) return send(400, { error: 'invalid_request' });
      const { owner_user_id, ...args } = input;
      // The service credential proves the caller; SA checks project ownership independently.
      const identity = await authenticator.authorizeServiceProject(request.headers, { owner_user_id, project_id: args.project_id });
      if (path === '/internal/media/read') return send(200, await toolService.call('read_wave', args, identity));
      if (!queue) return send(503, { error: 'media_execution_unavailable' });
      const value = path === '/internal/media/prepare' ? await queue.prepare({ ...args, identity }) : await queue.approve({ ...args, identity });
      return send(200, value);
    } catch (error) {
      const status = [400, 401, 403, 404, 409].includes(error.status) ? error.status : 503;
      const code = /^[A-Za-z][A-Za-z0-9_]*$/.test(error.code || '') ? error.code : status === 503 ? 'media_execution_unavailable' : 'invalid_request';
      return send(status, { error: code });
    }
  };
}
export async function startMorpheus({ env = process.env, storage, authenticator, toolService, queue } = {}) {
  const resource = new URL('/mcp', env.PUBLIC_ORIGIN || service.defaultOrigin).href;
  authenticator ??= createStoryAtomAuthenticator({ internalUrl: env.STORY_ATOM_INTERNAL_URL, serviceToken: env.SERVICE_TOKEN, resource });
  storage ??= createMediaStorage({ rpc: createMediaRpc({ url: env.SUPABASE_URL, secret: env.SUPABASE_SECRET_KEY }) });
  toolService ??= createMediaToolService({ storage });
  const publicServer = createServer(createApp({ env, service, toolService, authenticator }));
  const privateServer = createServer(createPrivateMediaHandler({ authenticator, toolService, queue }));
  const publicPort = Number(env.PORT || 3000), privatePort = Number(env.PRIVATE_PORT || 3001);
  if (publicPort === privatePort) throw Error('private_port_must_differ');
  await Promise.all([new Promise((resolve, reject) => { publicServer.once('error', reject); publicServer.listen(publicPort, '::', resolve); }),
    new Promise((resolve, reject) => { privateServer.once('error', reject); privateServer.listen(privatePort, '::', resolve); })]);
  for (const server of [publicServer, privateServer]) { server.requestTimeout = 30000; server.headersTimeout = 15000; server.keepAliveTimeout = 5000; }
  return { publicServer, privateServer, close: async () => {
    await queue?.stop?.();
    await Promise.all([publicServer, privateServer].map(server => new Promise(resolve => server.close(resolve))));
  } };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const running = await startMorpheus();
  console.log(JSON.stringify({ event: 'listening', service: service.name }));
  process.once('SIGTERM', async () => { await running.close(); process.exit(0); });
}
