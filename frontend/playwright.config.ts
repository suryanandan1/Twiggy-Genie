import { defineConfig, devices } from '@playwright/test'
import { existsSync } from 'node:fs'

// Browser tests of the whole app: the production build of this frontend with
// the real backend, started on a new temporary database and with a rule-based
// stand-in for the AI model (backend/tests/e2e_server.py). See docs/TESTING.md.
//
//   npm run test:e2e
const FRONTEND = 'http://localhost:4173'
const BACKEND = 'http://localhost:8020'
const BUILD = 'node_modules/.cache/e2e-dist'

const inVenv = ['.venv/Scripts/python.exe', '.venv/bin/python'].find((path) =>
  existsSync(`../backend/${path}`),
)
const python = inVenv ? `"${inVenv}"` : 'python' // CI installs without a venv

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'test-results',
  // Every test has its own user, cart and clock, so they can run side by side.
  fullyParallel: true,
  workers: 2,
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [['github'], ['html', { open: 'never' }]] : [['list']],
  expect: { timeout: 10_000 },
  use: {
    baseURL: FRONTEND,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    // Times have to be shown in IST wherever the browser is.
    timezoneId: 'America/New_York',
  },
  projects: [
    {
      name: 'desktop',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1360, height: 860 } },
    },
    { name: 'phone', use: devices['Pixel 7'] },
  ],
  webServer: [
    {
      command: `${python} -m tests.e2e_server --port 8020 --origin ${FRONTEND}`,
      cwd: '../backend',
      url: `${BACKEND}/ready`,
      timeout: 90_000,
    },
    {
      command: `npx vite build --outDir ${BUILD} --emptyOutDir && npx vite preview --outDir ${BUILD} --port 4173 --strictPort`,
      env: { VITE_API_BASE_URL: BACKEND },
      url: FRONTEND,
      timeout: 90_000,
    },
  ],
})
