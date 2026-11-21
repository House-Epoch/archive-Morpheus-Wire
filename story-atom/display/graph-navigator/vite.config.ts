import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';

// `npm run dev`  → standalone demo (index.html + demo/)
// `npm run build` → library: dist/graph-navigator.js + dist/graph-navigator.css
export default defineConfig({
  plugins: [tailwindcss()],
  server: { port: 5181 },
  build: {
    lib: { entry: 'src/index.ts', formats: ['es'], fileName: 'graph-navigator', cssFileName: 'graph-navigator' },
    rollupOptions: { external: ['pixi.js', 'd3-force', 'motion'] },
  },
});
