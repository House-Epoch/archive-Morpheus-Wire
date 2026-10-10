import path from "path"
import { fileURLToPath } from "node:url"
import { spawn } from "node:child_process"
import fs from "node:fs"
import os from "node:os"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vitest/config"
import { loadEnv } from "vite"

const __dirname = path.dirname(fileURLToPath(import.meta.url));

// CONCURRENCY_ROADMAP E3 — stamp the build commit into the bundle so
// the frontend footer can read it. Falls back to "dev" for local
// builds that don't have the Railway env set.
const APP_COMMIT = (
  process.env.MORPHEUSWIRE_BUILD_REVISION
  || process.env.RAILWAY_GIT_COMMIT_SHA
  || process.env.GIT_COMMIT_SHA
  || process.env.SOURCE_COMMIT
  || "dev"
).slice(0, 12);

// Top-level paths proxied to the local backend.
const PROXY_PATHS = [
  '/bridge',
  '/runtime',
  '/api',
  '/health',
  '/healthz',
  '/ready',
  '/readyz',
  '/diagnostics',
  '/version',
];

function findPython() {
  const repoRoot = path.resolve(__dirname, '../..');
  const venvPython = path.join(repoRoot, '.venv', 'Scripts', 'python.exe');
  if (fs.existsSync(venvPython)) return venvPython;
  return 'python';
}

function runPythonJson(args: string[], cwd?: string): Promise<any> {
  return new Promise((resolve, reject) => {
    const repoRoot = path.resolve(__dirname, '../..');
    const python = findPython();
    const proc = spawn(python, args, { cwd: cwd || repoRoot, env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONDONTWRITEBYTECODE: '1' } });
    let stdout = '';
    let stderr = '';
    proc.stdout.on('data', (d: Buffer | string) => { stdout += d.toString(); });
    proc.stderr.on('data', (d: Buffer | string) => { stderr += d.toString(); });
    proc.on('close', (code: number | null) => {
      try {
        resolve(JSON.parse(stdout));
      } catch {
        if (code === 0) resolve({ ok: true, raw: stdout });
        else reject(new Error(stderr || stdout || `Exited with code ${code}`));
      }
    });
  });
}

function localWorkspacePlugin() {
  const repoRoot = path.resolve(__dirname, '../..');
  const LOCAL_WORKSPACE_DB = process.env.MORPHEUS_LOCAL_WORKSPACE_DB || path.join(os.homedir(), '.morpheuswire', 'local_workspace.sqlite3');

  async function handleLocalIpc(channel: string, args: any = {}): Promise<any> {
    if (channel === 'adapters:getStatus') {
      return runPythonJson(['-m', 'cli.morpheus_cli', 'adapters', 'status', '--json']);
    }
    if (channel === 'adapters:testLLM') {
      const eng = args.engine || args[0] || 'agy';
      return runPythonJson(['-m', 'cli.morpheus_cli', 'adapters', 'test-llm', eng, '--json']);
    }
    if (channel === 'adapters:setLLM') {
      const eng = args.engine || args[0] || 'auto';
      return runPythonJson(['-m', 'cli.morpheus_cli', 'adapters', 'set-llm', eng, '--json']);
    }
    if (channel === 'outline:getGlobalModelConfig') {
      return runPythonJson(['-B', '-m', 'core.local_workspace_registry', '--database', LOCAL_WORKSPACE_DB, 'get-global-model-config']);
    }
    if (channel === 'outline:setGlobalModelConfig') {
      const p = args;
      return runPythonJson(['-B', '-m', 'core.local_workspace_registry', '--database', LOCAL_WORKSPACE_DB, 'set-global-model-config',
        '--provider-id', p.providerId, '--model-id', p.modelId, '--reasoning-effort', p.reasoningEffort, '--expected-revision', String(p.expectedRevision ?? 0)]);
    }
    if (channel === 'outline:getRunState') {
      return runPythonJson(['-B', '-m', 'core.local_workspace_registry', '--database', LOCAL_WORKSPACE_DB, 'get-outline-run-state', '--project-path', String(args.projectDir || '')]);
    }
    if (channel === 'project:listLocal') {
      const dbList = await runPythonJson(['-B', '-m', 'core.local_workspace_registry', '--database', LOCAL_WORKSPACE_DB, 'list']).catch(() => []);
      const projects = [];
      const found = new Set();
      if (Array.isArray(dbList)) {
        for (const item of dbList) {
          if (item?.projectPath && fs.existsSync(item.projectPath)) {
            found.add(path.resolve(item.projectPath).toLowerCase());
            try {
              const insp = await runPythonJson(['-B', '-m', 'core.project_identity', '--batch', '--', item.projectPath]);
              if (insp?.items?.[0]?.outcome === 'ok') {
                const snap = await runPythonJson(['-B', '-m', 'cli.morpheus_cli', 'workspace', item.projectPath]);
                if (snap?.project) projects.push(snap.project);
              }
            } catch {}
          }
        }
      }
      const scanDirs = [
        path.join(repoRoot, 'projects'),
        path.join(repoRoot, 'scratch'),
        path.join(repoRoot, 'output'),
      ];
      for (const base of scanDirs) {
        if (fs.existsSync(base)) {
          try {
            const entries = fs.readdirSync(base, { withFileTypes: true });
            for (const ent of entries) {
              if (ent.isDirectory()) {
                const candidate = path.join(base, ent.name);
                const resolved = path.resolve(candidate).toLowerCase();
                if (!found.has(resolved) && (fs.existsSync(path.join(candidate, 'project.json')) || fs.existsSync(path.join(candidate, 'project_manifest.json')))) {
                  found.add(resolved);
                  try {
                    const snap = await runPythonJson(['-B', '-m', 'cli.morpheus_cli', 'workspace', candidate]);
                    if (snap?.project) projects.push(snap.project);
                  } catch {}
                }
              }
            }
          } catch {}
        }
      }
      return projects;
    }
    if (channel === 'project:read') {
      const pDir = args.projectDir || args[0];
      const res = await runPythonJson(['-B', '-m', 'core.project_identity', '--batch', '--', pDir]);
      return res?.items?.[0] || { outcome: 'error', message: 'Failed to inspect identity' };
    }
    if (channel === 'project:workspace') {
      const pDir = args.projectDir || args[0];
      return runPythonJson(['-B', '-m', 'cli.morpheus_cli', 'workspace', pDir]);
    }
    if (channel === 'project:init') {
      const initArgs = ['-m', 'cli.morpheus_cli', 'init'];
      if (args?.targetDir && args.targetDir !== 'undefined' && args.targetDir !== 'null') {
        initArgs.push(args.targetDir);
      }
      initArgs.push(
        '--name', args?.name || 'Untitled',
        '--scope', args?.scope || 'film',
        '--style', args?.style || 'live_clear',
        '--json'
      );
      if (args?.prompt) initArgs.push('--prompt', args.prompt);
      const res = await runPythonJson(initArgs);
      if (res && (res.root || res.targetDir)) {
        return { ok: true, targetDir: res.root || res.targetDir, ...res };
      }
      return res;
    }
    if (channel === 'pipeline:runStage') {
      const pArgs = ['-m', 'cli.morpheus_cli', 'run', args.projectDir, '--stage', args.stage, '--json'];
      return runPythonJson(pArgs);
    }
    if (channel === 'settings:get') {
      return runPythonJson(['-m', 'cli.morpheus_cli', 'settings', 'get', '--json']);
    }
    if (channel === 'settings:save') {
      const sFile = process.env.MORPHEUS_SETTINGS_FILE || path.join(os.homedir(), '.morpheuswire', 'settings.json');
      fs.mkdirSync(path.dirname(sFile), { recursive: true });
      fs.writeFileSync(sFile, JSON.stringify(args, null, 2), 'utf8');
      return { ok: true, path: sFile };
    }
    if (channel === 'settings:openFile') {
      const sFile = process.env.MORPHEUS_SETTINGS_FILE || path.join(os.homedir(), '.morpheuswire', 'settings.json');
      if (process.platform === 'win32') {
        spawn('explorer.exe', ['/select,', sFile]);
      }
      return { ok: true, path: sFile };
    }
    if (channel === 'servers:relaunch') {
      const relaunchScript = path.join(repoRoot, 'bin', 'relaunch-servers.ps1');
      setTimeout(() => {
        try {
          spawn('powershell.exe', [
            '-NoLogo', '-NoProfile', '-ExecutionPolicy', 'Bypass',
            '-File', relaunchScript, '-OnlyServers', '-Quiet'
          ], { cwd: repoRoot, detached: true, stdio: 'ignore' }).unref();
        } catch (e) {
          console.error('Failed to trigger background relaunch:', e);
        }
      }, 350);
      return { ok: true, relaunching: true };
    }
    if (channel === 'servers:getStatus') {
      const sFile = process.env.MORPHEUS_SETTINGS_FILE || path.join(os.homedir(), '.morpheuswire', 'settings.json');
      return {
        vite: { port: 5173, up: true, url: 'http://localhost:5173' },
        sidecar: { port: 8002, enabled: false, up: false, url: 'http://127.0.0.1:8002' },
        settingsPath: sFile
      };
    }
    return { ok: false, error: `Unknown channel ${channel}` };
  }

  return {
    name: 'local-workspace-plugin',
    configureServer(server: any) {
      server.middlewares.use('/api/client-errors', (_req: any, res: any) => {
        res.setHeader('Content-Type', 'application/json');
        res.end(JSON.stringify({ ok: true, local: true }));
      });
      server.middlewares.use('/local-dev-ipc', async (req: any, res: any) => {
        if (req.method !== 'POST') {
          res.statusCode = 405;
          return res.end('Method Not Allowed');
        }
        let body = '';
        req.on('data', (chunk: Buffer | string) => { body += chunk; });
        req.on('end', async () => {
          try {
            const payload = JSON.parse(body || '{}');
            const result = await handleLocalIpc(payload.channel, payload.args);
            res.setHeader('Content-Type', 'application/json');
            res.end(JSON.stringify(result));
          } catch (err: any) {
            res.statusCode = 500;
            res.setHeader('Content-Type', 'application/json');
            res.end(JSON.stringify({ error: String(err?.message || err) }));
          }
        });
      });
    },
  };
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // Read .env / .env.local as well as the real environment. The gateway
  // target used to come from `process.env` alone, which a .env file does not
  // populate inside a Vite config — so the only way to retarget the proxy was
  // to export a variable in the shell before `npm run dev:web`, which rules
  // out every launcher that starts the dev server for you. An empty prefix
  // loads unprefixed names too, which is what VITE_API_URL is used as here
  // (proxy config, not client code).
  const env = loadEnv(mode, __dirname, '');

  // Local backend server used by the Vite dev server proxy.
  // IPv4 literal so the Node proxy doesn't follow Windows' IPv6 (::1)
  // resolution while the local backend binds 0.0.0.0.
  const GATEWAY_URL = env.VITE_API_URL || 'http://127.0.0.1:8002';
  const GATEWAY_WS_URL = GATEWAY_URL.replace(/^http/i, 'ws');

  return {
  base: process.env.MORPHEUS_VITE_BASE ?? '/',
  plugins: [react(), localWorkspacePlugin()],
  define: {
    __APP_COMMIT__: JSON.stringify(APP_COMMIT),
    __LOG_DEEPLINK_TEMPLATE__: JSON.stringify(
      process.env.MORPHEUSWIRE_LOG_DEEPLINK_TEMPLATE || ''
    ),
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    host: '0.0.0.0',
    port: Number(env.STUDIO_PORT || process.env.STUDIO_PORT || 5173),
    strictPort: true,
    // Allow Docker bridge host (REP-Box browser sandbox reaches the dev
    // server via host.docker.internal) and any LAN IP a developer might
    // hit it from. Vite 7 default-rejects unknown Host headers as a
    // DNS-rebind protection; explicit allowlist re-opens local-dev surfaces.
    allowedHosts: [
      'localhost',
      '127.0.0.1',
      'host.docker.internal',
      '.local',
    ],
    proxy: Object.fromEntries(
      PROXY_PATHS.map((prefix) => [
        prefix,
        {
          target: prefix === '/ws' ? GATEWAY_WS_URL : GATEWAY_URL,
          changeOrigin: true,
          // Runtime paths carry both HTTP and project WebSocket traffic.
          // Enabling upgrade proxying here keeps the browser on the Vite
          // origin, including when REP-Box reaches it through Docker.
          ws: prefix === '/ws' || prefix === '/runtime',
        },
      ]),
    ),
  },
  preview: {
    host: '0.0.0.0',
    port: Number(env.STUDIO_PORT || process.env.STUDIO_PORT || 5173),
    strictPort: true,
    allowedHosts: [
      'localhost',
      '127.0.0.1',
      'host.docker.internal',
      '.local',
    ],
    proxy: Object.fromEntries(
      PROXY_PATHS.map((prefix) => [
        prefix,
        {
          target: prefix === '/ws' ? GATEWAY_WS_URL : GATEWAY_URL,
          changeOrigin: true,
          ws: prefix === '/ws' || prefix === '/runtime',
        },
      ]),
    ),
  },
  // Manual chunking so the studio bundle splits along stable vendor boundaries.
  // Per-vendor chunks let the browser parallelize fetches and cache vendors independently.
  build: {
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      output: {
        manualChunks: (id) => {
          if (!id.includes('node_modules')) return undefined;
          if (id.includes('react-joyride') || id.includes('react-floater') || id.includes('@gilbarbara'))
            return 'vendor-tour';
          if (id.includes('@radix-ui')) return 'vendor-radix';
          if (id.includes('framer-motion') || id.includes('motion-dom') || id.includes('motion-utils'))
            return 'vendor-motion';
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
  },
  };
});
