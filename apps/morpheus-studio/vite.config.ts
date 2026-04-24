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

const GATEWAY_PROXY_TARGET =
  process.env.MORPHEUS_GATEWAY_URL
  || process.env.VITE_GATEWAY_URL
  || "http://127.0.0.1:8000";

const cloudParityProxy = {
  "/auth": {
    target: GATEWAY_PROXY_TARGET,
    changeOrigin: true,
  },
  "/bridge": {
    target: GATEWAY_PROXY_TARGET,
    changeOrigin: true,
  },
  "/api": {
    target: GATEWAY_PROXY_TARGET,
    changeOrigin: true,
  },
  "/runtime": {
    target: GATEWAY_PROXY_TARGET,
    changeOrigin: true,
    ws: true,
  },
  "/health": {
    target: GATEWAY_PROXY_TARGET,
    changeOrigin: true,
  },
  "/ready": {
    target: GATEWAY_PROXY_TARGET,
    changeOrigin: true,
  },
};

// https://vite.dev/config/
export default defineConfig({
  base: process.env.MORPHEUS_VITE_BASE ?? '/',
  plugins: [react()],
  // Keep the browser on the Vite origin while proxying the same route surface
  // that production uses. That makes local browser QA and Playwright hit
  // /auth, /bridge, /runtime, and /api exactly the way Railway does.
  server: {
    proxy: cloudParityProxy,
  },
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
});
