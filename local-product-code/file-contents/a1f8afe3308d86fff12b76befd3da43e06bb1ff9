import { defineConfig } from 'vite';
import tailwindcss from '@tailwindcss/vite';

// `npm run build:module` → the navigator as one browser ES module with pixi.js, d3-force and motion inside, plus its stylesheet:
// ../../dist/navigator/graph-navigator.js + graph-navigator.css. The service serves these at /sdk/navigator/ so a host page
// (Morpheus Studio) runs exactly the navigator this service ships, never a copy of its own.
export default defineConfig({
  plugins: [tailwindcss()],
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    outDir: '../../dist/navigator', emptyOutDir: true,
    lib: { entry: 'src/module.ts', formats: ['es'], fileName: () => 'graph-navigator.js', cssFileName: 'graph-navigator' },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
