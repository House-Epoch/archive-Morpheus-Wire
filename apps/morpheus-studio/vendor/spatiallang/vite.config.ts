import { defineConfig, type Plugin } from 'vite';
import react from '@vitejs/plugin-react';
import { handleSpatialHttpRequest } from './src/core/http_api.js';

const ROOT = process.cwd();

function spatialApiPlugin(): Plugin {
  return {
    name: 'spatial-api-middleware',
    configureServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const handled = await handleSpatialHttpRequest(req, res, ROOT);
        if (!handled) next();
      });
    },
    configurePreviewServer(server) {
      server.middlewares.use(async (req, res, next) => {
        const handled = await handleSpatialHttpRequest(req, res, ROOT);
        if (!handled) next();
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), spatialApiPlugin()],
  build: {
    outDir: 'dist-web',
  },
});
