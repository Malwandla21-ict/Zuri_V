import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Read .env from the repo root, so backend and frontend share one file locally.
  // Only variables starting with VITE_ ever reach browser code, so HF_TOKEN stays private.
  envDir: '..',
})
