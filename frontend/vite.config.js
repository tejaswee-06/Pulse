import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // Absolute asset paths: the app uses real routes (/app/customers ...), so the host must serve index.html for
  // unknown paths (Vite dev/preview and the included nginx.conf already do).
  base: '/',
  build: { chunkSizeWarningLimit: 900 },
  // Local development: the FastAPI backend runs on :8000 and is proxied so the app uses same-origin /api.
  server: { proxy: { '/api': { target: process.env.PULSE_API_PROXY || 'http://localhost:8000', changeOrigin: true } } },
  preview: { proxy: { '/api': { target: process.env.PULSE_API_PROXY || 'http://localhost:8000', changeOrigin: true } } },
  test: { environment: 'jsdom', include: ['src/**/*.test.{js,jsx}'] },
})
