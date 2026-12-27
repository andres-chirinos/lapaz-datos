import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { defineConfig, chromium } from '@playwright/test';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = 4329;

function normalizeBasePath(raw) {
  const trimmed = String(raw ?? '').trim();
  if (!trimmed) return '/lapaz-datos/';
  if (trimmed === '/') return '/';
  const cleaned = trimmed.replace(/^\/+|\/+$/g, '');
  return cleaned ? `/${cleaned}/` : '/';
}

const BASE_PATH = normalizeBasePath(process.env.BASE_PATH || '/lapaz-datos/');
const ORIGIN = `http://127.0.0.1:${PORT}`;

const FALLBACK_CHROMIUM_PATHS = [
  '/opt/ms-playwright/chromium-1255/chrome-linux64/chrome',
  '/opt/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell',
  '/usr/bin/google-chrome',
  '/usr/bin/google-chrome-stable',
];

export function resolveChromiumExecutable() {
  const envPath = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || process.env.CHROME_EXECUTABLE;
  if (envPath && fs.existsSync(envPath)) return envPath;
  try {
    const defaultPath = chromium.executablePath();
    if (defaultPath && fs.existsSync(defaultPath)) return undefined;
  } catch {
    // Fallback below
  }
  return FALLBACK_CHROMIUM_PATHS.find((p) => fs.existsSync(p));
}

const executablePath = resolveChromiumExecutable();
const skipBuild = process.env.PLAYWRIGHT_SKIP_BUILD === '1';

export default defineConfig({
  testDir: path.join(__dirname, 'tests'),
  testMatch: '**/*.spec.mjs',
  timeout: 30_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: ORIGIN,
    headless: true,
    viewport: { width: 1440, height: 900 },
    locale: 'es-BO',
    launchOptions: executablePath ? { executablePath } : {},
  },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
  webServer: {
    command: skipBuild
      ? `BASE_PATH=${BASE_PATH} npx astro preview --host 127.0.0.1 --port ${PORT}`
      : `BASE_PATH=${BASE_PATH} npm run build && BASE_PATH=${BASE_PATH} npx astro preview --host 127.0.0.1 --port ${PORT}`,
    cwd: __dirname,
    url: `${ORIGIN}${BASE_PATH}`,
    timeout: 120_000,
    reuseExistingServer: !process.env.CI,
  },
});
