/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Forward API calls to the FastAPI backend during development (avoids CORS).
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
  test: {
    // Unit and component tests (npm test). The API is mocked; tests never call the backend.
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    include: ['src/**/*.test.{ts,tsx}'],
  },
})
