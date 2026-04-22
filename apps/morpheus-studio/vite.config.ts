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

// https://vite.dev/config/
export default defineConfig({
  base: process.env.MORPHEUS_VITE_BASE ?? '/',
  plugins: [react()],
  define: {
    __APP_COMMIT__: JSON.stringify(APP_COMMIT),
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
});
