import react from '@vitejs/plugin-react'
import { loadEnv, type Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/ and https://vitest.dev/config/
export default defineConfig(({ mode }) => ({
  plugins: [react(), contentSecurityPolicy(loadEnv(mode, '.').VITE_API_BASE_URL)],
  server: {
    port: 5173,
    // Fail instead of silently moving to another port: the backend's
    // CORS_ORIGINS allows exactly http://localhost:5173 in development.
    strictPort: true,
  },
  build: {
    rolldownOptions: {
      output: {
        codeSplitting: {
          // React changes rarely. In a file of its own it stays in the visitor's
          // browser cache when a new version of the app is published.
          groups: [
            {
              name: 'react',
              test: /node_modules[\\/](react|react-dom|react-router|scheduler)[\\/]/,
            },
          ],
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./tests/setup.ts'],
    include: ['tests/**/*.test.{ts,tsx}'],
    // Creating the pretend browser (jsdom) takes longer than all tests together,
    // so each worker makes one and keeps it. Tests therefore clean up after
    // themselves: tests/setup.ts and tests/renderApp.tsx.
    isolate: false,
    maxWorkers: 2,
    testTimeout: 15_000,
  },
}))

/**
 * Tells the browser what the built page may load: our own scripts, and data
 * only from our API. If somebody ever managed to inject a script or an image
 * link, it could not run or send the login token elsewhere (DECISIONS, D-063).
 *
 * Only in the build: the dev server needs inline scripts for hot reloading.
 */
function contentSecurityPolicy(apiBaseUrl = 'http://localhost:8000'): Plugin {
  const policy = [
    "default-src 'self'",
    "style-src 'self' 'unsafe-inline'", // Material UI writes <style> elements
    "img-src 'self' data:",
    `connect-src 'self' ${apiBaseUrl}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
  ]
  return {
    name: 'content-security-policy',
    apply: 'build',
    transformIndexHtml: () => [
      {
        tag: 'meta',
        attrs: { 'http-equiv': 'Content-Security-Policy', content: policy.join('; ') },
        injectTo: 'head-prepend',
      },
    ],
  }
}
