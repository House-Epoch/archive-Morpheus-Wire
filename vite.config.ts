import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development the page runs on Vite and the API on server.mjs (npm run dev:server, port 3000).
// npm run dev:studio (mode studio) instead sends /api and /oauth to the live homepage (LIVE_HOMEPAGE, default
// https://morpheuswire.io) and /studio-api to the local
// Studio operator (npm run studio, port 3100): the real accounts and cloud services, without the homepage's secrets.
export default defineConfig(({ mode }) => {
const live = mode === 'studio' ? process.env.LIVE_HOMEPAGE || 'https://morpheuswire.io' : null;
const toLive = live ? {
  target: live, changeOrigin: true, secure: true,
  // The live API takes changes only from its own origin.
  configure: (proxy: { on: (event: 'proxyReq', handler: (req: { setHeader: (k: string, v: string) => void }) => void) => void }) =>
    proxy.on('proxyReq', req => req.setHeader('origin', live)),
} : null;

return {
  plugins: [react()],
  // Bundled fonts (Manrope, JetBrains Mono) ship as files, never inlined as data: URLs: the Studio's CSP allows fonts from
  // 'self' only (studio/server.mjs coldCsp), and small subsets would otherwise be inlined and blocked.
  build: { assetsInlineLimit: (file: string) => (/\.woff2?$/.test(file) ? false : undefined) },
  server: {
    port: 5180,
    // The local stores (chats, logs, attachments, sketches) are never served by the dev server (security review: they were readable at
    // /.data-loop/...); the defaults stay denied too.
    fs: { deny: ['.env', '.env.*', '*.{crt,pem}', '**/.git/**', '**/.data/**', '**/.data-loop/**', '**/.data-repair/**'] },
    proxy: toLive
      ? {
        '/api': toLive, '/oauth': toLive, '/studio-api': 'http://localhost:' + (process.env.STUDIO_PORT || 3106),
        // The cloud MCP service allows browser calls only from the live homepage origin, so the Connectors page reaches
        // it through this same-origin proxy (src/CloudConnectors.tsx uses /cloud-mcp in studio mode only).
        '/cloud-mcp': {
          target: process.env.MORPHEUS_CLOUD_ORIGIN || 'https://morpheus-cloud-mcp-production.up.railway.app',
          changeOrigin: true, secure: true, rewrite: (path: string) => path.replace(/^\/cloud-mcp/, ''),
          configure: toLive!.configure,
        },
      }
      : { '/api': 'http://localhost:3000' },
  },
};
});
