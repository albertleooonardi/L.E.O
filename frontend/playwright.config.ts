import { defineConfig } from '@playwright/test';
declare const process: { env: Record<string, string | undefined> }; // Node global; the project has no @types/node

export default defineConfig({
  testDir: './tests',
  // PW_CHANNEL=chrome runs the tests in the installed Google Chrome instead of Playwright's own Chromium.
  use: { baseURL: 'http://127.0.0.1:4332', reducedMotion: 'reduce', ...(process.env.PW_CHANNEL ? { channel: process.env.PW_CHANNEL } : {}) },
  webServer: {
    command: 'npm run build && python3 -m http.server 4332 --bind 127.0.0.1 --directory dist',
    stdout: 'pipe',
    url: 'http://127.0.0.1:4332',
  },
});
