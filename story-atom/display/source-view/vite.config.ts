import { defineConfig } from 'vite';

// `npm run dev`  → standalone demo (index.html + demo/)
// `npm run build` → library: dist/source-view.js + dist/source-view.css
export default defineConfig({
  server: { port: 5182 },
  build: {
    lib: { entry: 'src/index.ts', formats: ['es'], fileName: 'source-view', cssFileName: 'source-view' },
    rollupOptions: { external: [/^js-tiktoken/] },
  },
});
