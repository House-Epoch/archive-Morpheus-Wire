import path from "path"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// CONCURRENCY_ROADMAP E3 — stamp the build commit into the bundle so
// the frontend footer can read it. Falls back to "dev" for local
// builds that don't have the Railway env set.
const APP_COMMIT = (
  process.env.RAILWAY_GIT_COMMIT_SHA
  || process.env.GIT_COMMIT_SHA
  || process.env.SOURCE_COMMIT
  || "dev"
).slice(0, 12);

// Backend gateway used by the Vite dev server proxy. In production the
// gateway serves both the bundled HTML and the API under one origin, so
// relative `fetch('/auth/config')` calls "just work". Locally the Vite
// dev server is on :5173 while the gateway is on :3000 (per .env.local
// PORT=3000, which web_gateway.py reads via os.getenv("PORT", "8000")),
// so any relative API path needs to be proxied through — otherwise the
// frontend gets the index.html for its API calls. Honor process.env.PORT
// when present so a developer who overrides PORT for the gateway also
// gets the matching proxy target with no extra setup.
const GATEWAY_URL =
  process.env.VITE_API_URL ||
  (process.env.PORT ? `http://localhost:${process.env.PORT}` : 'http://localhost:3000');
const GATEWAY_WS_URL = GATEWAY_URL.replace(/^http/i, 'ws');
const PROXY_PATHS = [
  '/auth',
  '/bridge',
  '/runtime',
  '/api',
  '/ws',
  '/team-console',
  '/healthz',
  '/readyz',
  '/ops',
];

// https://vite.dev/config/
export default defineConfig({
  base: process.env.MORPHEUS_VITE_BASE ?? '/',
  plugins: [react()],
  define: {
    __APP_COMMIT__: JSON.stringify(APP_COMMIT),
    // Log deep-link template used by WorkerOverlay CID badges (Task 3.2).
    // {cid} is substituted client-side with the correlation_id.
    // Default points at internal Grafana Explore; override in Railway env.
    __LOG_DEEPLINK_TEMPLATE__: JSON.stringify(
      process.env.MORPHEUSWIRE_LOG_DEEPLINK_TEMPLATE ||
      'https://grafana.internal/explore?cid={cid}'
    ),
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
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
          ws: prefix === '/ws',
        },
      ]),
    ),
  },
});
