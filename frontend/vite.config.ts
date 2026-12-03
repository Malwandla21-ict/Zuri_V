import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Where the dev server forwards API calls. The backend only needs to listen on
// this PC; phones and other devices go through the dev server.
// 127.0.0.1 rather than "localhost": uvicorn listens on IPv4 only, and "localhost"
// makes Node try IPv6 (::1) first.
const apiTarget = process.env.API_PROXY_TARGET ?? 'http://127.0.0.1:7860'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Read .env from the repo root, so backend and frontend share one file locally.
  // Only variables starting with VITE_ ever reach browser code, so secrets stay private.
  envDir: '..',
  server: {
    proxy: {
      '/api': apiTarget,
      '/media': apiTarget,
    },
  },
})
