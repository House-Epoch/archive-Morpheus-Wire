import fs from 'node:fs';
import path from 'node:path';
import { pipeline } from 'node:stream/promises';
import type { IncomingMessage, ServerResponse } from 'node:http';
import { SSEServerTransport } from '@modelcontextprotocol/sdk/server/sse.js';
import { SpatialRuntime } from './runtime.js';
import { getRenderHealthStatus, renderTokenValid } from './headless_render.js';
import { createWorld, listWorlds, resolveWorldDir, useWorld } from './worlds.js';
import { loadRigs, saveRigs } from './camera_rigs_store.js';
import {
  exportWorldBundle,
  importWorldBundle,
  globalJobManager,
  sanitizeJobId,
  type WorldBundle,
} from './job_manager.js';
import { createMcpServer, executeMcpToolCall, handleMcpJsonRpc } from '../mcp.js';

const sseTransports = new Map<string, SSEServerTransport>();

export function setCorsHeaders(res: ServerResponse): void {
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, PUT, DELETE, OPTIONS');
  res.setHeader(
    'Access-Control-Allow-Headers',
    'Content-Type, Authorization, X-Spatial-Job, MCP-Session-Id, Accept'
  );
  res.setHeader('Access-Control-Expose-Headers', 'MCP-Session-Id, X-Spatial-Job');
}

export function readJsonBody(req: IncomingMessage): Promise<any> {
  return new Promise((resolve) => {
    let body = '';
    req.on('data', (chunk) => {
      body += chunk;
    });
    req.on('end', () => {
      try {
        resolve(JSON.parse(body || '{}'));
      } catch {
        resolve({});
      }
    });
  });
}

function extractJobId(req: IncomingMessage, url: URL, allowQueryJob = true): string | undefined {
  const headerJob = req.headers['x-spatial-job'] || req.headers['mcp-session-id'];
  if (typeof headerJob === 'string' && headerJob.trim()) {
    return headerJob.trim();
  }
  const worldParam = url.searchParams.get('world');
  if (worldParam && worldParam.startsWith('job:')) {
    return worldParam.slice(4).trim() || undefined;
  }
  const jobIdParam = url.searchParams.get('jobId') || (allowQueryJob ? url.searchParams.get('job') : null);
  return jobIdParam?.trim() || undefined;
}

export function resolveRequestWorldDir(
  req: IncomingMessage,
  rootDir: string,
  allowQueryJob = true
): { dir: string; jobId?: string } {
  const url = new URL(req.url ?? '/', 'http://local');
  const jobId = extractJobId(req, url, allowQueryJob);
  if (jobId) {
    const job = globalJobManager.getOrCreateJob(jobId);
    return { dir: job.dir, jobId: job.jobId };
  }
  const world = url.searchParams.get('world') ?? undefined;
  if (!world && process.env.SPATIAL_DIR) {
    return { dir: path.resolve(rootDir, process.env.SPATIAL_DIR) };
  }
  return { dir: resolveWorldDir(rootDir, world) };
}

function rigsFor(dir: string): { cameraRigs: unknown[]; cameraRigsError?: string } {
  try {
    return { cameraRigs: loadRigs(dir) };
  } catch (err: any) {
    return { cameraRigs: [], cameraRigsError: err.message || String(err) };
  }
}

export function renderStatelessMcpLandingHtml(req: IncomingMessage): string {
  const proto = String(req.headers['x-forwarded-proto'] || 'http').split(',')[0].trim();
  const host = String(req.headers['x-forwarded-host'] || req.headers.host || 'localhost:3000').split(',')[0].trim();
  const origin = `${proto}://${host}`;
  const mcpUrl = `${origin}/mcp`;
  const githubUrl = 'https://github.com/House-Epoch/SpatialLang';
  const remoteConfig = JSON.stringify({ mcpServers: { spatiallang: { url: mcpUrl } } }, null, 2);
  const localConfig = JSON.stringify(
    { mcpServers: { spatiallang: { command: 'node', args: ['--import', 'tsx', 'src/mcp.ts'] } } },
    null,
    2
  );

  return `<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>SpatialLang — Stateless MCP Server</title>
  <style>
    :root { color-scheme: dark; }
    body { margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, sans-serif; background: #0b0d11; color: #e5e7eb; display: flex; justify-content: center; align-items: center; min-height: 100vh; padding: 24px; box-sizing: border-box; }
    .card { width: 100%; max-width: 640px; background: #131720; border: 1px solid #262d3d; border-radius: 14px; padding: 28px; box-shadow: 0 20px 50px rgba(0,0,0,0.45); }
    .head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
    h1 { font-size: 20px; margin: 0; color: #fff; }
    .badge { background: rgba(16,185,129,0.15); color: #34d399; border: 1px solid rgba(16,185,129,0.35); padding: 4px 10px; border-radius: 999px; font-size: 11px; font-weight: 600; letter-spacing: 0.04em; }
    p { color: #9ca3af; font-size: 13px; line-height: 1.5; margin: 0 0 20px; }
    .section { border-top: 1px solid #1f2637; padding-top: 18px; margin-top: 18px; }
    .label { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: #9ca3af; margin-bottom: 8px; font-weight: 600; }
    .row { display: flex; gap: 8px; margin-bottom: 12px; }
    input, pre { background: #090b0f; border: 1px solid #262d3d; border-radius: 8px; color: #60a5fa; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 13px; padding: 10px 12px; width: 100%; box-sizing: border-box; }
    pre { color: #e5e7eb; margin: 0 0 10px; overflow-x: auto; }
    button, .btn { background: #2563eb; color: #fff; border: none; border-radius: 8px; padding: 0 16px; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap; text-decoration: none; display: inline-flex; align-items: center; justify-content: center; height: 38px; }
    button:hover, .btn:hover { background: #1d4ed8; }
    .btn-gh { background: #1f2937; border: 1px solid #374151; width: 100%; box-sizing: border-box; margin-bottom: 12px; }
    .btn-gh:hover { background: #374151; }
  </style>
</head>
<body>
  <div class="card">
    <div class="head">
      <h1>SpatialLang MCP</h1>
      <span class="badge">STATELESS · NO OAUTH</span>
    </div>
    <p>Stateless MCP endpoint for external agents. Copy the remote MCP URL below to connect immediately, or download from GitHub to run locally on your machine.</p>

    <div class="label">1. Copy &amp; Paste Remote MCP Link</div>
    <div class="row">
      <input id="mcp-url" readonly value="${mcpUrl}" />
      <button onclick="navigator.clipboard.writeText('${mcpUrl}');this.textContent='Copied!';setTimeout(()=>this.textContent='Copy MCP Link',1500)">Copy MCP Link</button>
    </div>
    <pre id="remote-cfg">${remoteConfig}</pre>
    <button onclick="navigator.clipboard.writeText(document.getElementById('remote-cfg').textContent);this.textContent='Copied!';setTimeout(()=>this.textContent='Copy Remote .mcp.json',1500)">Copy Remote .mcp.json</button>

    <div class="section">
      <div class="label">2. Or Download &amp; Run Locally as an MCP Server</div>
      <a class="btn btn-gh" href="${githubUrl}" target="_blank" rel="noopener noreferrer">Download on GitHub (${githubUrl.replace('https://', '')})</a>
      <pre id="local-cfg">${localConfig}</pre>
      <button onclick="navigator.clipboard.writeText(document.getElementById('local-cfg').textContent);this.textContent='Copied!';setTimeout(()=>this.textContent='Copy Local .mcp.json',1500)">Copy Local .mcp.json</button>
    </div>
  </div>
</body>
</html>`;
}

/**
 * Shared HTTP API + Remote MCP handler (no OAuth, open CORS, multi-job stateless world bundle support).
 * Returns `true` if the request was handled, or `false` to pass through to Vite / static file serving.
 */
export async function handleSpatialHttpRequest(
  req: IncomingMessage,
  res: ServerResponse,
  rootDir: string = process.cwd()
): Promise<boolean> {
  const url = new URL(req.url ?? '/', `http://${req.headers.host || 'localhost'}`);
  const pathname = url.pathname;

  const isApiOrMcp =
    pathname === '/health' ||
    pathname.startsWith('/api/') ||
    pathname === '/mcp' ||
    pathname.startsWith('/mcp/');

  if (!isApiOrMcp) {
    return false;
  }

  setCorsHeaders(res);
  if (req.method === 'OPTIONS') {
    res.statusCode = 204;
    res.end();
    return true;
  }

  // 1. Health & Service Discovery (/health and /api/health)
  if (pathname === '/health' || pathname === '/api/health') {
    res.setHeader('Content-Type', 'application/json');
    res.end(
      JSON.stringify({
        ok: true,
        status: 'ok',
        service: 'spatiallang',
        version: '0.2.0',
        auth: 'none',
        render3d: getRenderHealthStatus(),
        mcp: {
          http: '/mcp',
          sse: '/mcp/sse',
          messages: '/mcp/messages',
        },
        endpoints: {
          jobs: '/api/jobs',
          spatial: '/api/spatial',
          scenes: '/api/scenes',
          cameras: '/api/cameras',
          worlds: '/api/worlds',
        },
        activeJobs: globalJobManager.listJobs().length,
      })
    );
    return true;
  }

  // 2. Remote MCP Endpoints (/mcp, /mcp/sse, /mcp/messages) — No OAuth, Auto-Isolated Per Connection
  if (pathname === '/mcp/sse' || (pathname === '/mcp' && req.method === 'GET' && String(req.headers.accept || '').includes('text/event-stream'))) {
    try {
      // Every remote SSE MCP connection gets its own isolated jobId workspace by default so concurrent agents never cross
      const jobId = extractJobId(req, url, true) || sanitizeJobId();
      globalJobManager.getOrCreateJob(jobId);
      res.setHeader('X-Spatial-Job', jobId);
      res.setHeader('MCP-Session-Id', jobId);
      const endpoint = `/mcp/messages?job=${encodeURIComponent(jobId)}`;
      const transport = new SSEServerTransport(endpoint, res);
      const mcpServer = createMcpServer(rootDir, jobId);
      sseTransports.set(transport.sessionId, transport);
      res.on('close', () => {
        sseTransports.delete(transport.sessionId);
      });
      await mcpServer.connect(transport);
    } catch (err: any) {
      if (!res.headersSent) {
        res.statusCode = 500;
        res.setHeader('Content-Type', 'application/json');
        res.end(JSON.stringify({ ok: false, error: err?.message || String(err) }));
      }
    }
    return true;
  }

  if (pathname === '/mcp/messages' && req.method === 'POST') {
    const sessionId = url.searchParams.get('sessionId') || String(req.headers['mcp-session-id'] || '');
    const transport = sseTransports.get(sessionId);
    if (!transport) {
      res.statusCode = 404;
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify({ ok: false, error: `Unknown or expired MCP SSE sessionId "${sessionId}"` }));
      return true;
    }
    const body = await readJsonBody(req);
    await transport.handlePostMessage(req, res, body);
    return true;
  }

  if (pathname === '/mcp') {
    if (req.method === 'GET') {
      const accept = String(req.headers.accept || '');
      const proto = String(req.headers['x-forwarded-proto'] || 'http').split(',')[0].trim();
      const host = String(req.headers['x-forwarded-host'] || req.headers.host || 'localhost:3000').split(',')[0].trim();
      const origin = `${proto}://${host}`;
      const mcpUrl = `${origin}/mcp`;
      const sseUrl = `${origin}/mcp/sse`;
      const activeJobs = globalJobManager.listJobs().length;

      if (accept.includes('text/html') && url.searchParams.get('format') !== 'json') {
        res.setHeader('Content-Type', 'text/html; charset=utf-8');
        res.end(renderStatelessMcpLandingHtml(req));
        return true;
      }

      res.setHeader('Content-Type', 'application/json');
      res.end(
        JSON.stringify({
          ok: true,
          service: 'spatiallang-mcp',
          version: '0.2.0',
          mode: 'stateless',
          auth: 'none',
          repository: 'https://github.com/House-Epoch/SpatialLang',
          isolation: 'per-session-and-per-job',
          transport: ['streamable-http-jsonrpc', 'sse'],
          url: mcpUrl,
          sseUrl,
          endpoints: {
            jsonrpc: '/mcp',
            sse: '/mcp/sse',
            messages: '/mcp/messages',
            jobs: '/api/jobs',
            spatial: '/api/spatial',
          },
          activeJobs,
        })
      );
      return true;
    }
    res.setHeader('Content-Type', 'application/json');
    if (req.method === 'POST') {
      const body = await readJsonBody(req);
      let jobId = extractJobId(req, url, true);
      const isInit =
        (!Array.isArray(body) && body?.method === 'initialize') ||
        (Array.isArray(body) && body.some((m: any) => m?.method === 'initialize'));
      if (!jobId && isInit) {
        jobId = sanitizeJobId();
        globalJobManager.getOrCreateJob(jobId);
      }
      if (jobId) {
        res.setHeader('MCP-Session-Id', jobId);
        res.setHeader('X-Spatial-Job', jobId);
      }
      const rpcResponse = await handleMcpJsonRpc(body, { projectDir: rootDir, jobId });
      if (rpcResponse === null) {
        res.statusCode = 202;
        res.end();
        return true;
      }
      res.end(JSON.stringify(rpcResponse));
      return true;
    }
    res.statusCode = 405;
    res.end(JSON.stringify({ ok: false, error: 'Method Not Allowed' }));
    return true;
  }

  // Rendered files of one job: GET /api/jobs/<jobId>/files[?prefix=] lists, /files/<path> sends the bytes
  const jobFilesRoute = pathname.match(/^\/api\/jobs\/([^/]+)\/files(?:\/(.+))?$/);
  if (jobFilesRoute) {
    const sendJson = (status: number, body: unknown) => {
      res.statusCode = status;
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify(body));
    };
    try {
      if (req.method !== 'GET') {
        sendJson(405, { ok: false, error: 'GET only' });
        return true;
      }
      const fileJobId = decodeURIComponent(jobFilesRoute[1]);
      if (!jobFilesRoute[2]) {
        const files = globalJobManager.listJobFiles(fileJobId, url.searchParams.get('prefix') ?? '');
        if (!files) sendJson(404, { ok: false, error: `Job "${fileJobId}" not found or expired.` });
        else sendJson(200, { ok: true, jobId: fileJobId, files });
        return true;
      }
      const found = globalJobManager.resolveJobFile(fileJobId, decodeURIComponent(jobFilesRoute[2]));
      if (!found) {
        sendJson(404, { ok: false, error: 'File not found for this job.' });
        return true;
      }
      res.statusCode = 200;
      res.setHeader('Content-Type', found.mimeType);
      res.setHeader('Content-Length', String(found.size));
      await pipeline(fs.createReadStream(found.file), res);
    } catch (err: any) {
      if (!res.headersSent) sendJson(400, { ok: false, error: err?.message || String(err) });
      else res.destroy();
    }
    return true;
  }

  // 3. Stateless Multi-Job & WorldBundle Upload-Edit-Download API (/api/jobs)
  if (pathname === '/api/jobs' || pathname.startsWith('/api/jobs/')) {
    res.setHeader('Content-Type', 'application/json');
    try {
      const pathJobId = pathname.startsWith('/api/jobs/')
        ? decodeURIComponent(pathname.slice('/api/jobs/'.length)).replace(/\/+$/, '')
        : undefined;
      const queryJobId = pathJobId || extractJobId(req, url, true);

      if (req.method === 'GET') {
        if (queryJobId) {
          const bundle = globalJobManager.exportJob(queryJobId);
          res.end(JSON.stringify({ ok: true, jobId: queryJobId, bundle }));
          return true;
        }
        res.end(JSON.stringify({ ok: true, jobs: globalJobManager.listJobs() }));
        return true;
      }

      if (req.method === 'DELETE') {
        if (!queryJobId) throw new Error('DELETE /api/jobs requires jobId');
        const deleted = globalJobManager.deleteJob(queryJobId);
        res.end(JSON.stringify({ ok: true, jobId: queryJobId, deleted }));
        return true;
      }

      if (req.method === 'POST') {
        const body = await readJsonBody(req);
        const action = String(body.action || (Array.isArray(body.operations) ? 'edit' : 'create'));
        const targetJobId = body.jobId || queryJobId;

        if (action === 'list') {
          res.end(JSON.stringify({ ok: true, jobs: globalJobManager.listJobs() }));
          return true;
        }

        if (action === 'create' || action === 'load') {
          const rec = globalJobManager.getOrCreateJob(targetJobId, body.bundle as Partial<WorldBundle> | undefined);
          res.end(
            JSON.stringify({
              ok: true,
              jobId: rec.jobId,
              expiresAt: new Date(rec.expiresAt).toISOString(),
              bundle: exportWorldBundle(rec.runtime),
            })
          );
          return true;
        }

        if (action === 'export') {
          if (!targetJobId) throw new Error('action="export" requires jobId');
          res.end(
            JSON.stringify({
              ok: true,
              jobId: targetJobId,
              bundle: globalJobManager.exportJob(targetJobId),
            })
          );
          return true;
        }

        if (action === 'rm' || action === 'delete') {
          if (!targetJobId) throw new Error('action="rm" requires jobId');
          const deleted = globalJobManager.deleteJob(targetJobId);
          res.end(JSON.stringify({ ok: true, jobId: targetJobId, deleted }));
          return true;
        }

        if (action === 'edit') {
          const operations: Array<{ tool: string; args?: Record<string, any> }> = Array.isArray(body.operations)
            ? body.operations
            : body.tool
              ? [{ tool: String(body.tool), args: body.args || {} }]
              : [];

          // If a persistent jobId was requested, apply operations to that job workspace
          if (targetJobId || body.persistJob) {
            const rec = globalJobManager.getOrCreateJob(targetJobId, body.bundle as Partial<WorldBundle> | undefined);
            const results: any[] = [];
            for (const op of operations) {
              results.push(await executeMcpToolCall(rec.runtime, op.tool, op.args || {}));
            }
            res.end(
              JSON.stringify({
                ok: true,
                jobId: rec.jobId,
                results,
                bundle: exportWorldBundle(rec.runtime),
              })
            );
            return true;
          }

          // Otherwise run completely statelessly in an ephemeral workspace and clean up immediately
          const { result: results, bundle } = await globalJobManager.withStatelessBundle(
            (body.bundle || {}) as Partial<WorldBundle>,
            async (ephemeralRuntime) => {
              const out: any[] = [];
              for (const op of operations) {
                out.push(await executeMcpToolCall(ephemeralRuntime, op.tool, op.args || {}));
              }
              return out;
            }
          );
          res.end(JSON.stringify({ ok: true, stateless: true, results, bundle }));
          return true;
        }

        throw new Error(`Unknown /api/jobs action "${action}". Use create, load, edit, export, list, or rm.`);
      }
    } catch (err: any) {
      res.statusCode = 400;
      res.end(JSON.stringify({ ok: false, error: err?.message || String(err) }));
      return true;
    }
  }

  // 4. Worlds API (/api/worlds)
  if (pathname === '/api/worlds' || pathname.startsWith('/api/worlds/')) {
    try {
      if (req.method === 'GET' && pathname.endsWith('/snapshot')) {
        const id = url.searchParams.get('world') ?? '';
        const hit = listWorlds(rootDir).find((w) => w.id === id);
        if (!hit?.snapshot) {
          res.statusCode = 404;
          res.end();
          return true;
        }
        res.setHeader('Content-Type', 'image/png');
        res.end(fs.readFileSync(path.join(rootDir, hit.snapshot)));
        return true;
      }
      res.setHeader('Content-Type', 'application/json');
      if (req.method === 'POST') {
        const body = await readJsonBody(req);
        if (body.action === 'create') {
          res.end(JSON.stringify({ ok: true, world: createWorld(rootDir, String(body.name ?? '')) }));
        } else if (body.action === 'use') {
          res.end(JSON.stringify({ ok: true, world: useWorld(rootDir, String(body.id ?? '')) }));
        } else {
          throw new Error('Unknown worlds action; use create or use.');
        }
        return true;
      }
      res.end(JSON.stringify({ worlds: listWorlds(rootDir) }));
    } catch (err: any) {
      res.statusCode = 400;
      res.setHeader('Content-Type', 'application/json');
      res.end(JSON.stringify({ ok: false, error: err.message || String(err) }));
    }
    return true;
  }

  // 5. Camera Rigs API (/api/cameras)
  if (pathname === '/api/cameras') {
    res.setHeader('Content-Type', 'application/json');
    try {
      const { dir } = resolveRequestWorldDir(req, rootDir, true);
      if (req.method === 'POST') {
        const body = await readJsonBody(req);
        res.end(JSON.stringify({ ok: true, rigs: saveRigs(dir, body.rigs ?? []) }));
        return true;
      }
      res.end(JSON.stringify({ ok: true, rigs: loadRigs(dir) }));
    } catch (err: any) {
      res.statusCode = 400;
      res.end(JSON.stringify({ ok: false, error: err.message || String(err) }));
    }
    return true;
  }

  // 6. Scenes API (/api/scenes) — Two-Way Studio <-> .scene.jsx Sync
  if (pathname === '/api/scenes') {
    res.setHeader('Content-Type', 'application/json');
    try {
      const { dir } = resolveRequestWorldDir(req, rootDir, true);
      const runtime = new SpatialRuntime(dir);
      if (req.method === 'GET') {
        res.end(JSON.stringify({ ok: true, scenes: runtime.scenes }));
        return true;
      }
      if (req.method === 'POST') {
        const body = await readJsonBody(req);
        if (body.action === 'rm' && body.id) {
          const removed = runtime.removeScene(String(body.id));
          res.end(JSON.stringify({ ok: true, removed, scenes: runtime.scenes }));
          return true;
        }
        const jsx = String(body.jsx ?? body.content ?? '');
        const saved = runtime.saveScenes(jsx);
        res.end(JSON.stringify({ ok: true, saved, scenes: runtime.scenes }));
        return true;
      }
      res.statusCode = 405;
      res.end(JSON.stringify({ ok: false, error: 'Method Not Allowed' }));
    } catch (err: any) {
      res.statusCode = 400;
      res.end(JSON.stringify({ ok: false, error: err.message || String(err) }));
    }
    return true;
  }

  // 7. Render Token Validation (/api/render-token)
  if (pathname === '/api/render-token') {
    res.setHeader('Content-Type', 'application/json');
    let ok = false;
    try {
      const { dir } = resolveRequestWorldDir(req, rootDir, false);
      ok = renderTokenValid(dir, url.searchParams.get('job') ?? '', url.searchParams.get('token') ?? '');
    } catch {
      ok = false;
    }
    res.end(JSON.stringify({ ok }));
    return true;
  }

  // 8. Rendered Shots Receiver (/api/shots)
  if (pathname === '/api/shots') {
    res.setHeader('Content-Type', 'application/json');
    try {
      if (req.method !== 'POST') throw new Error('POST only');
      const body = await readJsonBody(req);
      const { dir: worldDir } = resolveRequestWorldDir(req, rootDir, false);
      const out = path.join(worldDir, '.spatial', 'shots');
      const safe = (s: unknown, what: string) => {
        const v = String(s ?? '');
        if (!/^[\w.-]+$/.test(v) || v.startsWith('.')) throw new Error(`Unsafe ${what}: "${v}"`);
        return v;
      };
      if (body.job && (body.done || body.error)) {
        const jobs = path.join(out, '.jobs');
        fs.mkdirSync(jobs, { recursive: true });
        const receipt = body.error
          ? { ok: false, error: String(body.error) }
          : { ok: true, folders: body.folders ?? [] };
        fs.writeFileSync(path.join(jobs, `${safe(body.job, 'job id')}.json`), JSON.stringify(receipt, null, 2));
        res.end(JSON.stringify({ ok: true }));
        return true;
      }
      const dir = path.join(out, safe(body.folder, 'folder'));
      const name = safe(body.name, 'file name');
      fs.mkdirSync(dir, { recursive: true });
      if (typeof body.text === 'string') {
        fs.writeFileSync(path.join(dir, name), body.text);
      } else {
        const m = /^data:image\/(?:png|jpeg);base64,(.+)$/.exec(String(body.data ?? ''));
        if (!m) throw new Error('Expected a PNG or JPEG data URL');
        fs.writeFileSync(path.join(dir, name), Buffer.from(m[1], 'base64'));
      }
      res.end(JSON.stringify({ ok: true, path: path.join(dir, name) }));
    } catch (err: any) {
      res.statusCode = 400;
      res.end(JSON.stringify({ ok: false, error: err.message || String(err) }));
    }
    return true;
  }

  // 9. Core Spatial State & Bundle Sync Endpoint (/api/spatial)
  if (pathname === '/api/spatial') {
    res.setHeader('Content-Type', 'application/json');
    let runtime: SpatialRuntime;
    let worldDir: string;
    let jobId: string | undefined;
    try {
      const resolved = resolveRequestWorldDir(req, rootDir, true);
      worldDir = resolved.dir;
      jobId = resolved.jobId;
      runtime = new SpatialRuntime(worldDir);
    } catch (err: any) {
      res.statusCode = 404;
      res.end(JSON.stringify({ ok: false, error: err.message || String(err) }));
      return true;
    }

    if (req.method === 'GET') {
      res.end(
        JSON.stringify({
          jobId,
          activeScopeId: runtime.activeScopeId,
          scopeStack: runtime.scopeStack,
          scopes: runtime.scopes,
          scopePrompts: runtime.scopePrompts,
          scenes: runtime.scenes,
          ...rigsFor(worldDir),
        })
      );
      return true;
    }

    if (req.method === 'POST') {
      try {
        const payload = await readJsonBody(req);
        let message: string | undefined;
        let data: any;

        if (payload.action === 'sync') {
          if (payload.scopes) runtime.scopes = payload.scopes;
          if (payload.activeScopeId) runtime.activeScopeId = payload.activeScopeId;
          if (payload.scopeStack) runtime.scopeStack = payload.scopeStack;
          if (payload.scopePrompts) runtime.scopePrompts = payload.scopePrompts;
          runtime.saveToDisk();
        } else if (payload.action === 'import_bundle') {
          const imported = importWorldBundle(runtime, (payload.bundle || payload) as Partial<WorldBundle>);
          message = `Imported world bundle (${Object.keys(imported.scopes).length} scopes, ${Object.keys(imported.scenes).length} scenes).`;
          data = imported;
        } else if (payload.action === 'export_bundle') {
          data = exportWorldBundle(runtime);
          message = 'Exported portable WorldBundle.';
        } else if (payload.action === 'command') {
          const cmdRes = runtime.executeCommand(payload.command || '');
          message = cmdRes.message;
          data = cmdRes.data;
        } else if (payload.action === 'fulfill') {
          if (payload.id) {
            const r = runtime.fulfillScopePrompt(payload.id);
            message = r.prompt.resolutionSummary;
          } else {
            const r = runtime.fulfillAllPendingPrompts();
            message = `Fulfilled ${r.resolvedCount} pending Scope Prompt(s)`;
          }
        } else if (payload.action === 'apply_jsx') {
          const b = runtime.applyJSX(payload.jsx, {
            scopeId: payload.scopeId,
            mode: payload.mode || 'merge',
          });
          message = `Applied JSX to ${b.active_scope} (${b.manifest.lint.errors} lint errors)`;
        } else if (payload.action === 'reset') {
          runtime.resetWorkspace();
          message = 'Workspace reset to clean empty /world scope.';
        }

        res.end(
          JSON.stringify({
            ok: true,
            jobId,
            message,
            data,
            activeScopeId: runtime.activeScopeId,
            scopeStack: runtime.scopeStack,
            scopes: runtime.scopes,
            scopePrompts: runtime.scopePrompts,
            scenes: runtime.scenes,
            ...rigsFor(worldDir),
          })
        );
      } catch (err: any) {
        res.statusCode = 400;
        res.end(JSON.stringify({ ok: false, error: err?.message || String(err) }));
      }
      return true;
    }

    res.statusCode = 405;
    res.end(JSON.stringify({ error: 'Method Not Allowed' }));
    return true;
  }

  return false;
}
