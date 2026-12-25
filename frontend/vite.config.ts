import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

const loopback = { host: '127.0.0.1', port: 5174, strictPort: true }

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: loopback,
  preview: loopback,
  test: {
    environment: 'jsdom',
    include: ['tests/**/*.test.{ts,tsx}'],
    setupFiles: ['./tests/shell/setup.ts'],
  },
})
