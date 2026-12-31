import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// From frontend/: npx vite --config tests/dashboard/harness/vite.config.ts
export default defineConfig({
  root: import.meta.dirname,
  plugins: [react(), tailwindcss()],
  // The canonical examples live beside frontend/.
  server: { host: '127.0.0.1', port: 15186, strictPort: true, fs: { allow: ['../../../..'] } },
})
