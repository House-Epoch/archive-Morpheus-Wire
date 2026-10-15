// Standalone local dev server for Morpheus Studio.
// Serves the studio web UI and proxies studio operations over /local-dev-ipc
// to electron/studio-channels.cjs with zero external npm dependencies.
const http = require('node:http');
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { spawn } = require('node:child_process');

const repoRoot = path.resolve(__dirname, '../../..');
const studioRoot = path.resolve(__dirname, '..');
const distDir = path.join(studioRoot, 'dist');
const { createStudioChannels } = require('../electron/studio-channels.cjs');
const { handleAppRequest } = require('../electron/app-protocol.cjs');
const { findPython } = require('../electron/engine.cjs');

const SETTINGS_FILE = process.env.MORPHEUS_SETTINGS_FILE || path.join(os.homedir(), '.morpheuswire', 'settings.json');
const loadSettings = () => { try { return JSON.parse(fs.readFileSync(SETTINGS_FILE, 'utf8')); } catch { return {}; } };

const PORT = Number(process.env.STUDIO_PORT || loadSettings()?.servers?.vitePort || 5173);
const HOST = '127.0.0.1';

const studio = createStudioChannels({
  repoRoot,
  python: () => findPython({ settings: loadSettings(), root: repoRoot }),
  settingsFile: SETTINGS_FILE,
  workspaceDb: process.env.MORPHEUS_LOCAL_WORKSPACE_DB || path.join(os.homedir(), '.morpheuswire', 'local_workspace.sqlite3'),
  projectsRoot: () => {
    const configured = loadSettings()?.workspace?.defaultProjectsDir;
    return typeof configured === 'string' && configured.trim() ? path.resolve(configured.trim()) : null;
  },
  scanRepoProjects: true,
  chatTimeout: () => loadSettings()?.llm?.timeoutSeconds,
});

let lastProgress = null;
const reveal = (target) => { if (process.platform === 'win32' && target) spawn('explorer.exe', ['/select,', target]); };
const extra = {
  'pipeline:lastProgress': () => lastProgress,
  'shell:openInExplorer': ({ path: target }) => { reveal(String(target || '')); return true; },
  'settings:openFile': () => { reveal(SETTINGS_FILE); return { ok: true, path: SETTINGS_FILE }; },
};

async function handleIpc(channel, args = {}) {
  if (channel === 'pipeline:runStage') {
    return studio.handlers[channel](args, { progress: (p) => { lastProgress = { ...p, at: Date.now() }; } })
      .finally(() => { lastProgress = null; });
  }
  const handler = studio.handlers[channel] ?? extra[channel];
  if (!handler) throw new Error(`Unknown channel ${channel}`);
  return handler(args ?? {});
}

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.woff2': 'font/woff2',
};

const server = http.createServer(async (req, res) => {
  const parsedUrl = new URL(req.url, `http://${req.headers.host || `${HOST}:${PORT}`}`);
  const pathname = parsedUrl.pathname;

  // CORS headers for local development
  res.setHeader('Access-Control-Allow-Origin', '*');
  res.setHeader('Access-Control-Allow-Methods', 'GET, POST, OPTIONS');
  res.setHeader('Access-Control-Allow-Headers', 'Content-Type');

  if (req.method === 'OPTIONS') {
    res.statusCode = 204;
    return res.end();
  }

  // Handle Local Dev IPC
  if (pathname === '/local-dev-ipc' && req.method === 'POST') {
    let body = '';
    req.on('data', (chunk) => { body += chunk; });
    req.on('end', async () => {
      res.setHeader('Content-Type', 'application/json');
      try {
        const { channel, args } = JSON.parse(body || '{}');
        const result = await handleIpc(channel, args);
        res.statusCode = 200;
        res.end(JSON.stringify(result ?? null));
      } catch (err) {
        res.statusCode = 500;
        res.end(JSON.stringify({ error: String(err?.message || err) }));
      }
    });
    return;
  }

  // Handle project media
  if (req.method === 'GET' && /^\/(?:api|bridge)\/projects\//.test(pathname)) {
    try {
      const response = handleAppRequest(
        { url: `app://studio${pathname}`, headers: new Headers(req.headers) },
        { distDir, mediaFile: studio.mediaFile }
      );
      res.statusCode = response.status;
      response.headers.forEach((value, key) => res.setHeader(key, value));
      if (!response.body) return res.end();
      const reader = response.body.getReader();
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        res.write(value);
      }
      return res.end();
    } catch {
      res.statusCode = 404;
      return res.end('Media Not Found');
    }
  }

  // Serve static files from distDir
  let filePath = path.join(distDir, pathname === '/' ? 'index.html' : pathname.replace(/^\//, ''));
  if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
    filePath = path.join(distDir, 'index.html');
  }

  if (fs.existsSync(filePath) && fs.statSync(filePath).isFile()) {
    const ext = path.extname(filePath).toLowerCase();
    res.setHeader('Content-Type', MIME_TYPES[ext] || 'application/octet-stream');
    return fs.createReadStream(filePath).pipe(res);
  }

  res.statusCode = 404;
  res.end('Not Found');
});

server.on('clientError', (err, socket) => {
  if (err.code === 'ECONNRESET' || !socket.writable) return;
  socket.end('HTTP/1.1 400 Bad Request\r\n\r\n');
});

server.listen(PORT, HOST, () => {
  console.log(`[Morpheus Studio] Local dev server running at http://${HOST}:${PORT}`);
  console.log(`[Morpheus Studio] Connected to Python backend at ${repoRoot}`);
});

process.on('uncaughtException', (err) => {
  console.error('[dev-server] Uncaught exception:', err);
});
process.on('unhandledRejection', (reason) => {
  console.error('[dev-server] Unhandled rejection:', reason);
});
process.on('SIGINT', () => { studio.dispose(); process.exit(0); });
process.on('SIGTERM', () => { studio.dispose(); process.exit(0); });

