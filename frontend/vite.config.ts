import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const DJANGO = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, './src'),
    },
  },
  server: {
    // Explicit IPv4. On Windows, Node resolves "localhost" to ::1 only, which
    // makes 127.0.0.1:5173 unreachable and differs between machines.
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    // Requests to /api are forwarded to Django, so the browser only ever sees
    // one origin. Session and CSRF cookies then work with no CORS setup.
    proxy: {
      '/api': { target: DJANGO, changeOrigin: false },
      '/media': { target: DJANGO, changeOrigin: false },
      '/verify': { target: DJANGO, changeOrigin: false },
    },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
  },
})
