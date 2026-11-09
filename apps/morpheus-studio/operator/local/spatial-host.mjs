// LOCAL SPATIALLANG HOST — runs the vendored SpatialLang 2D-to-3D engine, HTTP API, and MCP server in-process on 127.0.0.1.
// Workspace state (worlds.json, .spatial/, stateless jobs) lives in ~/.morpheuswire/spatial (or SPATIAL_WORKSPACE_DIR), while
// static web assets (dist-web/, public/, docs/, AGENTS.md) load from vendor/spatiallang/.
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createSpatialHttpServer } from '../../vendor/spatiallang/dist/server.js';
import { handleMcpJsonRpc } from '../../vendor/spatiallang/dist/mcp.js';

const isLoopbackAddress = addr => addr === '127.0.0.1' || addr === '::1' || addr === '::ffff:127.0.0.1';

export function defaultSpatialWorkspaceDir(env = process.env) {
  return env.SPATIAL_WORKSPACE_DIR || path.join(os.homedir(), '.morpheuswire', 'spatial');
}

export async function startSpatialHost({
  workspaceDir = defaultSpatialWorkspaceDir(),
  port = Number(process.env.SPATIAL_PORT) || 0,
} = {}) {
  const absDir = path.resolve(workspaceDir);
  fs.mkdirSync(absDir, { recursive: true });
  const worldsFile = path.join(absDir, 'worlds.json');
  if (!fs.existsSync(worldsFile)) {
    fs.writeFileSync(
      worldsFile,
      JSON.stringify({ worlds: [{ id: 'main', name: 'Main world', dir: '.' }], scan: ['worlds'] }, null, 2) + '\n',
      'utf8'
    );
  }

  const rawServer = createSpatialHttpServer(absDir);
  // Enforce loopback-only access on the local SpatialLang HTTP server.
  const listeners = rawServer.listeners('request');
  rawServer.removeAllListeners('request');
  rawServer.on('request', (req, res) => {
    if (!isLoopbackAddress(req.socket?.remoteAddress)) {
      res.writeHead(403, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ error: 'loopback_only' }));
      return;
    }
    for (const fn of listeners) fn.call(rawServer, req, res);
  });

  await new Promise((resolve, reject) => {
    rawServer.once('error', reject);
    rawServer.listen(port, '127.0.0.1', resolve);
  });

  const boundPort = rawServer.address().port;
  const origin = `http://127.0.0.1:${boundPort}`;
  const mcpUrl = `${origin}/mcp`;

  let cachedTools = null;
  async function listTools() {
    if (cachedTools) return cachedTools;
    const reply = await handleMcpJsonRpc(
      { jsonrpc: '2.0', id: 1, method: 'tools/list', params: {} },
      { projectDir: absDir }
    );
    cachedTools = reply?.result?.tools || [];
    return cachedTools;
  }

  async function callTool(name, args = {}, { jobId, world } = {}) {
    const callArgs = world && !args.world ? { ...args, world } : args;
    const reply = await handleMcpJsonRpc(
      { jsonrpc: '2.0', id: 1, method: 'tools/call', params: { name, arguments: callArgs } },
      { projectDir: absDir, jobId: jobId ? String(jobId) : undefined }
    );
    if (reply?.error) {
      return {
        isError: true,
        content: [{ type: 'text', text: reply.error.message || 'spatial_tool_error' }],
      };
    }
    return reply?.result || { content: [{ type: 'text', text: 'ok' }] };
  }

  let closed = false;
  async function close() {
    if (closed) return;
    closed = true;
    await new Promise(resolve => rawServer.close(() => resolve()));
  }

  return {
    origin,
    port: boundPort,
    mcpUrl,
    workspaceDir: absDir,
    listTools,
    callTool,
    close,
  };
}
