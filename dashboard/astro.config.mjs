import { defineConfig } from 'astro/config';

function normalizeBasePath(raw) {
  const trimmed = String(raw ?? '').trim();
  if (!trimmed) return '/lapaz-datos/';
  if (trimmed === '/') return '/';
  const cleaned = trimmed.replace(/^\/+|\/+$/g, '');
  return cleaned ? `/${cleaned}/` : '/';
}

export default defineConfig({
  site: process.env.SITE_URL || 'https://andres-chirinos.github.io',
  base: normalizeBasePath(process.env.BASE_PATH),
  output: 'static',
  trailingSlash: 'always',
  build: {
    assets: '_astro',
    inlineStylesheets: 'auto',
  },
  server: {
    allowedHosts: ['.trycloudflare.com'],
  },
});
