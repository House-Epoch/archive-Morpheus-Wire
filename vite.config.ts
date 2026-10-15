import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development the page runs on Vite and the API on server.mjs (npm run dev:server, port 3000).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5180,
    proxy: { '/api': 'http://localhost:3000' },
  },
});
