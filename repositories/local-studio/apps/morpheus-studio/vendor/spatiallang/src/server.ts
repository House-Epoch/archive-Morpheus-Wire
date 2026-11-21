import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { handleSpatialHttpRequest, renderStatelessMcpLandingHtml, setCorsHeaders } from './core/http_api.js';
import { runStartupRenderHealthCheck } from './core/headless_render.js';

const ROOT = process.env.SPX_PROJECT_DIR ? path.resolve(process.env.SPX_PROJECT_DIR) : process.cwd();
const PACKAGE_ROOT = path.resolve(fileURLToPath(new URL('..', import.meta.url)));
const DIST_WEB = fs.existsSync(path.join(ROOT, 'dist-web')) ? path.join(ROOT, 'dist-web') : path.join(PACKAGE_ROOT, 'dist-web');
const PUBLIC_DIR = fs.existsSync(path.join(ROOT, 'public')) ? path.join(ROOT, 'public') : path.join(PACKAGE_ROOT, 'public');

const MIME_TYPES: Record<string, string> = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.glb': 'model/gltf-binary',
  '.gltf': 'model/gltf+json',
  '.woff2': 'font/woff2',
  '.ico': 'image/x-icon',
};

function serveStaticFile(res: http.ServerResponse, filePath: string): boolean {
  if (!fs.existsSync(filePath)) return false;
  const stat = fs.statSync(filePath);
  if (!stat.isFile()) return false;
  const ext = path.extname(filePath).toLowerCase();
  res.setHeader('Content-Type', MIME_TYPES[ext] || 'application/octet-stream');
  res.end(fs.readFileSync(filePath));
  return true;
}

export function createSpatialHttpServer(rootDir: string = ROOT): http.Server {
  return http.createServer(async (req, res) => {
    try {
      const handled = await handleSpatialHttpRequest(req, res, rootDir);
      if (handled) return;

      setCorsHeaders(res);
      const url = new URL(req.url ?? '/', `http://${req.headers.host || 'localhost'}`);
      const relPath = decodeURIComponent(url.pathname).replace(/^\/+/, '');

      // Prevent path traversal
      if (relPath.includes('..')) {
        res.statusCode = 400;
        res.end('Bad Request');
        return;
      }

      // Root page serves the Stateless MCP & GitHub download landing page directly
      // (unless headless Chromium is performing an internal agent 3D shot render via ?render=...)
      if (!relPath && !url.searchParams.has('render')) {
        res.statusCode = 200;
        res.setHeader('Content-Type', 'text/html; charset=utf-8');
        res.end(renderStatelessMcpLandingHtml(req));
        return;
      }

      if (relPath) {
        const distCandidate = path.join(DIST_WEB, relPath);
        if (serveStaticFile(res, distCandidate)) return;

        const pubCandidate = path.join(PUBLIC_DIR, relPath);
        if (serveStaticFile(res, pubCandidate)) return;
      }

      const indexHtml = path.join(DIST_WEB, 'index.html');
      if (url.searchParams.has('render') && serveStaticFile(res, indexHtml)) return;

      res.statusCode = 200;
      res.setHeader('Content-Type', 'text/html; charset=utf-8');
      res.end(renderStatelessMcpLandingHtml(req));
    } catch (err: any) {
      if (!res.headersSent) {
        res.statusCode = 500;
        res.setHeader('Content-Type', 'application/json');
        res.end(JSON.stringify({ ok: false, error: err?.message || String(err) }));
      }
    }
  });
}

const isMain =
  process.argv[1] &&
  (process.argv[1].endsWith('server.ts') || process.argv[1].endsWith('server.js'));

if (isMain) {
  const port = Number(process.env.PORT || 3000);
  const host = process.env.HOST || '0.0.0.0';
  const server = createSpatialHttpServer(ROOT);
  server.listen(port, host, () => {
    console.log(`[SpatialLang] Studio + Remote MCP & Stateless Job Service listening on http://${host}:${port}`);
    console.log(`  • Remote MCP (HTTP JSON-RPC, no OAuth): http://${host}:${port}/mcp`);
    console.log(`  • Remote MCP (SSE transport, no OAuth): http://${host}:${port}/mcp/sse`);
    console.log(`  • Stateless Multi-Job API:              http://${host}:${port}/api/jobs`);
    console.log(`  • World State API:                      http://${host}:${port}/api/spatial`);
    if (process.env.SPATIAL_SKIP_RENDER_HEALTHCHECK !== '1') {
      void runStartupRenderHealthCheck(ROOT, port);
    }
  });
}
