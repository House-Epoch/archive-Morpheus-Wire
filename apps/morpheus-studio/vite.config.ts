import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vitest/config';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ENGINE = `http://127.0.0.1:${process.env.MORPHEUS_ENGINE_PORT || 7700}`;

// Story Atom's Graph Navigator library (built to its dist/). Same resolution order as engine/deps.mjs.
const storyAtomRoot = [process.env.MORPHEUS_STORYATOM_ROOT, path.join(__dirname, 'vendor', 'story-atom-mcp'), path.resolve(__dirname, '../../../../Repos to port from/storyatom-cloud-mcp')]
  .filter(Boolean).find(p => fs.existsSync(path.join(p as string, 'display/graph-navigator/dist/graph-navigator.js'))) as string;
if (!storyAtomRoot) throw new Error('Story Atom graph navigator not built: run `npm run build` in display/graph-navigator of the Story Atom MCP');
const NAV = path.join(storyAtomRoot, 'display/graph-navigator/dist');

export default defineConfig({
  base: './',
  plugins: [react()],
  resolve: {
    alias: [
      // the navigator's CSS is already compiled (Tailwind 4); it is imported ?raw so this app's Tailwind 3 never re-processes it
      { find: /^@storyatom\/graph-navigator\/style\.css/, replacement: path.join(NAV, 'graph-navigator.css').replace(/\\/g, '/') },
      { find: '@storyatom/graph-navigator', replacement: path.join(NAV, 'graph-navigator.js') },
      { find: '@', replacement: path.resolve(__dirname, './src') },
    ],
    dedupe: ['pixi.js', 'd3-force', 'motion', 'react', 'react-dom'],
  },
  // The UI only talks to the local engine; the dev server is loopback only.
  server: {
    host: '127.0.0.1', port: Number(process.env.STUDIO_PORT || 5173), strictPort: true,
    proxy: { '/api': { target: ENGINE, changeOrigin: false, ws: false } },
    fs: { allow: [__dirname, NAV] },
    watch: { ignored: ['**/release/**', '**/vendor/**'] },
  },
  build: { chunkSizeWarningLimit: 1500, outDir: 'dist' },
  test: { environment: 'jsdom', setupFiles: ['./src/testSetup.ts'] },
});
