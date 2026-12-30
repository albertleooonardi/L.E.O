import { defineConfig } from '@playwright/test'

// Uses the installed Google Chrome, so no browser download is needed.
export default defineConfig({
  testDir: '.',
  workers: 3, // each spec file has its own server, port, and database
  timeout: 60_000,
  outputDir: 'test-results',
  use: { channel: 'chrome', viewport: { width: 1280, height: 900 }, screenshot: 'only-on-failure' },
})
