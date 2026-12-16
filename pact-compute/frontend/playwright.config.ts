import { defineConfig } from '@playwright/test';

// `console` needs only a local server (python scripts/e2e.py starts a throwaway one). `gpu` also needs a runner on a real
// NVIDIA GPU (scripts/browser_validation.py).
const GPU = /(exchange|workspace)\.spec\.ts/;

export default defineConfig({
  testDir: './e2e',
  timeout: 210_000,
  expect: { timeout: 20_000 },
  workers: 1,
  reporter: 'list',
  projects: [
    { name: 'console', testIgnore: GPU }, 
    { name: 'gpu', testMatch: GPU, use: { viewport: { width: 1600, height: 1050 } } }],
  use: {
    baseURL: process.env.PACT_TEST_URL || 'http://127.0.0.1:8765',
    channel: process.env.PACT_TEST_BROWSER || 'msedge',
    viewport: { width: 1440, height: 1050 },
    screenshot: 'only-on-failure',
    actionTimeout: 12000,
  },
});
