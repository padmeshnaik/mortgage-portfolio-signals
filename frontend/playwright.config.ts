import { defineConfig } from 'playwright/test'

const port = process.env.MPS_E2E_PORT ?? '5173'
if (!/^\d{4,5}$/.test(port) || Number(port) > 65535) throw new Error('Invalid E2E port')
const baseURL = 'http://127.0.0.1:' + port
export default defineConfig({
  testDir: './e2e',
  testMatch: '**/*.e2e.ts',
  outputDir: '.cache/playwright',
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 12_000 },
  reporter: 'list',
  forbidOnly: !!process.env.CI,
  use: {
    baseURL,
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1440, height: 960 } } },
    { name: 'narrow', use: { viewport: { width: 360, height: 800 } } },
  ],
  webServer: {
    command: `npm run dev -- --mode e2e --host 127.0.0.1 --port ${port} --strictPort`,
    url: baseURL,
    // An ordinary dev server on this port could proxy to the development database.
    reuseExistingServer: false,
    timeout: 60_000,
  },
})
