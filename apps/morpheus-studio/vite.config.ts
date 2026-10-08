import path from "path"
import { fileURLToPath } from "node:url"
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

// Every top-level segment the gateway serves, so a local browser sees the same
// surface as app.morpheuswire.io. Derived by diffing this list against the
// gateway's own /openapi.json (171 paths) rather than by guessing: the earlier
// list carried `/healthz` and `/readyz` but not `/health` and `/ready`, and
// omitted `/version`, so the studio footer read "v dev" locally and any
// unproxied call silently received index.html instead of JSON — a 200 with the
// wrong body, which is the worst shape of failure to debug.
//
// DELIBERATELY ABSENT: the gateway's `/{full_path}` SPA catch-all. In production
// it serves the bundled index.html; locally that job belongs to Vite. Proxying
// it would send every route to the gateway and the dev server would stop
// serving the app at all.
const PROXY_PATHS = [
  '/auth',
  '/bridge',
  '/runtime',
  '/api',
  '/ws',
  '/health',
  '/healthz',
  '/ready',
  '/readyz',
  '/ops',
  '/diagnostics',
  '/metrics',
  '/share',
  '/version',
];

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

  // Backend gateway used by the Vite dev server proxy. In production the
  // gateway serves both the bundled HTML and the API under one origin, so
  // relative `fetch('/auth/config')` calls "just work". Locally the Vite dev
  // server is on :5173 while the gateway is on :3000 (per .env.local
  // PORT=3000, which web_gateway.py reads via os.getenv("PORT", "8000")), so
  // any relative API path needs proxying — otherwise the frontend gets
  // index.html back for its API calls.
  //
  // Set VITE_API_URL in apps/morpheus-studio/.env.local to point the proxy at
  // a deployed gateway instead, which lets you run local frontend code
  // against real data without standing up a backend. That is a live backend:
  // anything you click that renders, spends.
  //
  // IPv4 literal so the Node proxy doesn't follow Windows' IPv6 (::1)
  // resolution while the FastAPI gateway only binds 0.0.0.0.
  const GATEWAY_URL = env.VITE_API_URL || 'http://127.0.0.1:3000';
  const GATEWAY_WS_URL = GATEWAY_URL.replace(/^http/i, 'ws');

  return {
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
  // Manual chunking so the studio bundle (1.3 MB ungzipped) splits
  // along stable vendor boundaries. Without this Vite Rollup threw
  // every dep into one giant index.js and the home surface couldn't
  // paint until the whole tour overlay + supabase auth + radix
  // primitives had downloaded. Per-vendor chunks let the browser
  // parallelize fetches and cache vendors independently of app code
  // so a one-line studio change doesn't bust the React-19 cache.
  build: {
    chunkSizeWarningLimit: 700,
    rollupOptions: {
      output: {
        // Pull large vendor families into named chunks so the browser
        // can parallel-fetch and cache them independently of app code.
        // React core stays in the catchall `vendor` chunk because
        // splitting it into its own chunk causes a circular import
        // with vendor-supabase / vendor-tour, which Rollup warns about
        // and which costs us the HTTP/2 stream parallelism we wanted.
        manualChunks: (id) => {
          if (!id.includes('node_modules')) return undefined;
          if (id.includes('react-joyride') || id.includes('react-floater') || id.includes('@gilbarbara'))
            return 'vendor-tour';
          if (id.includes('@supabase')) return 'vendor-supabase';
          if (id.includes('@radix-ui')) return 'vendor-radix';
          if (id.includes('framer-motion') || id.includes('motion-dom') || id.includes('motion-utils'))
            return 'vendor-motion';
          if (id.includes('lucide-react')) return 'vendor-icons';
          if (id.includes('zustand') || id.includes('immer')) return 'vendor-state';
          // Charts and Stripe are only needed by lazily loaded surfaces
          // (billing, admin console); keep them out of the shared vendor
          // chunk that every visitor downloads before sign-in (audit F-1).
          if (id.includes('recharts') || id.includes('/d3-') || id.includes('victory-vendor')) return 'vendor-charts';
          if (id.includes('@stripe')) return 'vendor-stripe';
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
