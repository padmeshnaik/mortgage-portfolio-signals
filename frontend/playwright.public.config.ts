import { defineConfig } from 'playwright/test'
import config from './playwright.config'

const baseURL = 'http://127.0.0.1:15175'
export default defineConfig({
  ...config,
  testMatch: '**/public.e2e.ts',
  use: { ...config.use, baseURL },
  webServer: {
    command: 'node ../scripts/public/preview.mjs',
    url: baseURL,
    reuseExistingServer: false,
    timeout: 90000,
  },
})
