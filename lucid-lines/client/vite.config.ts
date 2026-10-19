import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: true, // expose to host.docker.internal for REP-WEB
    port: 5173,
    // REP-Box reaches the dev server as host.docker.internal
    allowedHosts: ['host.docker.internal', 'localhost', '.local'],
    proxy: {
      '/api': {
        // Default local API (PORT=3100; 3000 is often used by other services).
        // Override for REP-WEB against prod: VITE_API_PROXY=https://lucid-lines-api-production.up.railway.app
        target: process.env.VITE_API_PROXY || 'http://localhost:3100',
        changeOrigin: true,
        secure: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})
