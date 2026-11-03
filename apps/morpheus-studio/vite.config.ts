import path from "path"
import { fileURLToPath } from "node:url"
import { spawn } from "node:child_process"
import fs from "node:fs"
import os from "node:os"
import { createRequire } from "node:module"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vitest/config"

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { createStudioChannels } = require('./electron/studio-channels.cjs');
const { handleAppRequest } = require('./electron/app-protocol.cjs');
const { findPython } = require('./electron/engine.cjs');
const { guardResponse } = require('./electron/loopback-guard.cjs');
const { authorizeProxied, startOperator, operatorPort, OPERATOR_HOST } = require('./electron/operator-process.cjs');

const repoRoot = path.resolve(__dirname, '../..');
const SETTINGS_FILE = process.env.MORPHEUS_SETTINGS_FILE || path.join(os.homedir(), '.morpheuswire', 'settings.json');
const loadSettings = () => { try { return JSON.parse(fs.readFileSync(SETTINGS_FILE, 'utf8')); } catch { return {}; } };

// Channels that spend credits, change accounts or run local programs: only
// this machine's own Studio origin may call them, even if the dev server is on a LAN.
const LOCAL_ONLY = new Set(['pipeline:runStage', 'pipeline:cancel', 'chat:send', 'chat:attach', 'chat:upload', 'adapters:setup',
  'adapters:higgsfieldLogin', 'adapters:higgsfieldCancel', 'settings:save', 'engine:setup', 'shell:openInExplorer', 'settings:openFile']);

/** The same studio operations as the Electron app, served to the browser build over /local-dev-ipc. */
function studioBridgePlugin() {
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
  // Pushed events need Electron; the browser polls the latest progress instead.
  let lastProgress: Record<string, unknown> | null = null;
  const reveal = (target: string) => { if (process.platform === 'win32' && target) spawn('explorer.exe', ['/select,', target]); };
  const extra: Record<string, (args: any) => unknown> = {
    'pipeline:lastProgress': () => lastProgress,
    'shell:openInExplorer': ({ path: target }) => { reveal(String(target || '')); return true; },
    'settings:openFile': () => { reveal(SETTINGS_FILE); return { ok: true, path: SETTINGS_FILE }; },
  };

  async function handle(channel: string, args: any = {}) {
    if (channel === 'pipeline:runStage') {
      return studio.handlers[channel](args, { progress: (p: Record<string, unknown>) => { lastProgress = { ...p, at: Date.now() }; } })
        .finally(() => { lastProgress = null; });
    }
    const handler = studio.handlers[channel] ?? extra[channel];
    if (!handler) throw new Error(`Unknown channel ${channel}`);
    return handler(args ?? {});
  }

  return {
    name: 'studio-bridge',
    configureServer(server: any) {
      server.httpServer?.once('close', () => studio.dispose());
      // Project media straight from verified project folders, with byte ranges for seeking.
      server.middlewares.use(async (req: any, res: any, next: any) => {
        if (req.method !== 'GET' || !/^\/(?:api|bridge)\/projects\//.test(req.url || '')) return next();
        const response = handleAppRequest({ url: `app://studio${req.url}`, headers: new Headers(req.headers) },
          { distDir: __dirname, mediaFile: studio.mediaFile });
        res.statusCode = response.status;
        response.headers.forEach((value: string, key: string) => res.setHeader(key, value));
        if (!response.body) return res.end();
        const reader = response.body.getReader();
        for (let chunk = await reader.read(); !chunk.done; chunk = await reader.read()) res.write(chunk.value);
        res.end();
      });
      server.middlewares.use('/local-dev-ipc', (req: any, res: any) => {
        if (req.method !== 'POST') { res.statusCode = 405; return res.end('Method Not Allowed'); }
        let body = '';
        req.on('data', (chunk: Buffer | string) => { body += chunk; });
        req.on('end', async () => {
          res.setHeader('Content-Type', 'application/json');
          try {
            const { channel, args } = JSON.parse(body || '{}');
            if (LOCAL_ONLY.has(channel)) {
              const remote = req.socket.remoteAddress;
              const local = remote === '127.0.0.1' || remote === '::1' || remote === '::ffff:127.0.0.1';
              if (!local || req.headers.origin !== `http://${req.headers.host}`) {
                res.statusCode = 403;
                return res.end(JSON.stringify({ error: 'Open Studio on this computer (localhost) to do that.' }));
              }
            }
            res.end(JSON.stringify(await handle(channel, args) ?? null));
          } catch (err: any) {
            res.statusCode = 500;
            res.end(JSON.stringify({ error: String(err?.message || err) }));
          }
        });
      });
    },
  };
}

/** `npm run dev` also boots the local Studio operator (STUDIO_LOCAL=1) unless one already listens; it stops with the dev server. */
function operatorPlugin() {
  return {
    name: 'local-studio-operator',
    apply: 'serve' as const,
    configureServer(server: any) {
      if (process.env.VITEST) return;
      // The operator has no sign-in: only this computer may call it, even if the dev server were reachable on a LAN.
      server.middlewares.use('/studio-api', (req: any, res: any, next: any) => { if (guardResponse(req, res)) next(); });
      let stop = () => {};
      void startOperator({ root: __dirname, log: (line: string) => console.log(`[operator] ${line}`) }).then((op: any) => { stop = op.stop; });
      server.httpServer?.once('close', () => stop());
      for (const sig of ['SIGINT', 'SIGTERM'] as const) process.once(sig, () => { stop(); process.exit(0); });
      process.once('exit', () => stop());
    },
  };
}

const allowedHosts = ['localhost', '127.0.0.1', 'host.docker.internal', '.local'];

// https://vite.dev/config/
export default defineConfig(({ command }) => ({
  base: process.env.MORPHEUS_VITE_BASE ?? '/',
  plugins: [react(), studioBridgePlugin(), operatorPlugin()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  // REP-WEB reaches the dev server through host.docker.internal; Vite rejects
  // unknown Host headers unless they are listed.
  server: {
    // Serving also boots the no-auth operator behind /studio-api, so the dev server listens on this computer only.
    host: command === 'serve' && !process.env.VITEST ? '127.0.0.1' : '0.0.0.0', port: Number(process.env.STUDIO_PORT || 5173), strictPort: true, allowedHosts,
    // Installer builds land in release/ and lock their binaries; they are never part of the page.
    watch: { ignored: ['**/release/**'] },
    // The local Studio operator (operator/server.mjs) serves /studio-api; /oauth/callback is served by it directly.
    proxy: {
      '/studio-api': {
        target: `http://${OPERATOR_HOST}:${operatorPort()}`,
        // Second guard, in case the middleware is bypassed: the socket here is the original client's.
        configure: (proxy: any) => { proxy.on('proxyReq', (proxyReq: any, req: any, res: any) => { if (!guardResponse(req, res) || !authorizeProxied(proxyReq, res)) proxyReq.destroy(); }); },
      },
    },
  },
  preview: { host: '0.0.0.0', port: Number(process.env.STUDIO_PORT || 5173), strictPort: true, allowedHosts },
  build: {
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      // The studio, and the launch splash Electron shows before the studio has loaded.
      input: { index: path.resolve(__dirname, 'index.html'), splash: path.resolve(__dirname, 'splash.html') },
      output: {
        // Stable vendor chunks cache independently between releases.
        manualChunks: (id) => {
          if (!id.includes('node_modules')) return undefined;
          if (id.includes('@radix-ui')) return 'vendor-radix';
          if (id.includes('framer-motion') || id.includes('motion-dom') || id.includes('motion-utils')) return 'vendor-motion';
          if (id.includes('lucide-react')) return 'vendor-icons';
          if (id.includes('zustand') || id.includes('immer')) return 'vendor-state';
          return 'vendor';
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    environmentOptions: { jsdom: { url: 'http://localhost/' } },
    setupFiles: ['./src/testSetup.ts'],
    exclude: ['**/node_modules/**', '**/dist/**', '**/src/cloud-studio/**'],
  },
}));
