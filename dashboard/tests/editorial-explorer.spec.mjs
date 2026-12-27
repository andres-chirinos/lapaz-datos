import { test, expect } from '@playwright/test';

const BASE_PATH = (process.env.BASE_PATH || '/lapaz-datos/').replace(/\/?$/, '/');
const LOCAL_URL_RE = /^(?:http:\/\/(?:127\.0\.0\.1|localhost):4329(?:\/|$)|data:|blob:)/;
const SINGLE_WORD_RE = /^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+$/;
const FORBIDDEN_JARGON_RE =
  /\b(?:ODKN|OKF|ODCS|Plane\s*0|Drift|XKOS|Crosswalk|DuckDB|SQL|Tier\s*[12]|st\/v1|ine-dpa|1:0|SHA-?256|RFC[- ]?4180|cuarentena|datapackage|tableschema|parquet|openapi|MCP|fue_reparado|esquema_taxonomico|codigo_ine_[a-z0-9_]+|dab_[a-z0-9_]+)\b/i;
const SNAKE_CASE_RE = /\b[a-z0-9]+_[a-z0-9_]+\b/gi;

const ROUTES = [
  { path: `${BASE_PATH}`, title: 'Resumen', minSvgs: 3 },
  { path: `${BASE_PATH}indicadores/`, title: 'Indicadores', minSvgs: 1 },
  { path: `${BASE_PATH}territorio/`, title: 'Territorio', minSvgs: 2 },
  { path: `${BASE_PATH}datos/`, title: 'Datos', minSvgs: 0 },
];

function attachGuards(page) {
  const consoleErrors = [];
  const pageErrors = [];
  const badResponses = [];
  const externalRequests = [];
  const woffResponses = [];

  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text());
  });
  page.on('pageerror', (err) => {
    pageErrors.push(err.message);
  });
  page.on('request', (req) => {
    const url = req.url();
    if (!LOCAL_URL_RE.test(url)) {
      externalRequests.push(url);
    }
  });
  page.on('response', (res) => {
    const url = res.url();
    if (LOCAL_URL_RE.test(url) && res.status() >= 400) {
      badResponses.push(`${res.status()} ${url}`);
    }
    if (url.endsWith('.woff2')) {
      woffResponses.push({ url, status: res.status() });
    }
  });

  return {
    assertClean: () => {
      expect(consoleErrors, `console.error: ${consoleErrors.join('; ')}`).toEqual([]);
      expect(pageErrors, `pageerror: ${pageErrors.join('; ')}`).toEqual([]);
      expect(badResponses, `HTTP >= 400: ${badResponses.join('; ')}`).toEqual([]);
      expect(externalRequests, `External requests: ${externalRequests.join('; ')}`).toEqual([]);
    },
    woffResponses,
  };
}

async function assertCleanCopyAndSingleWord(page, contextLabel) {
  const audit = await page.evaluate(() => {
    const isVisible = (el) => {
      if (!el || el.closest('[hidden]')) return false;
      const style = window.getComputedStyle(el);
      if (style.display === 'none' || style.visibility === 'hidden') return false;
      return el.getClientRects().length > 0;
    };
    const headings = [...document.querySelectorAll('header nav a, main h1, main h2, main h3, [role="tab"]')]
      .filter(isVisible)
      .map((el) => ({ tag: el.tagName.toLowerCase(), role: el.getAttribute('role') || '', text: el.innerText.trim() }))
      .filter((x) => x.text.length > 0);
    return {
      headings,
      bodyText: document.body.innerText,
    };
  });

  for (const h of audit.headings) {
    expect(
      SINGLE_WORD_RE.test(h.text),
      `[${contextLabel}] Non-single-word title in <${h.tag}${h.role ? ` role=${h.role}` : ''}>: "${h.text}"`,
    ).toBe(true);
  }

  const jargonMatch = FORBIDDEN_JARGON_RE.exec(audit.bodyText);
  expect(jargonMatch, `[${contextLabel}] Forbidden jargon leaked: ${jargonMatch?.[0]}`).toBeNull();

  SNAKE_CASE_RE.lastIndex = 0;
  const snakeMatch = SNAKE_CASE_RE.exec(audit.bodyText);
  expect(snakeMatch, `[${contextLabel}] snake_case leaked: ${snakeMatch?.[0]}`).toBeNull();
}

async function assertZeroPlotWarnings(page, contextLabel) {
  const warnings = await page.evaluate(() => {
    const found = [];
    for (const el of document.querySelectorAll('[aria-label*="Warning"], [aria-label*="warning"]')) {
      found.push(el.getAttribute('aria-label') || 'Warning');
    }
    for (const t of document.querySelectorAll('svg title')) {
      const txt = t.textContent || '';
      if (/warning|scale.*ordinal/i.test(txt)) found.push(txt);
    }
    return found;
  });
  expect(warnings, `[${contextLabel}] Observable Plot warnings detected: ${warnings.join('; ')}`).toEqual([]);
}

test.describe('Explorador Editorial de La Paz (Offline-First)', () => {
  test('1-7. Rutas, tokens editoriales, fuentes locales, cero jerga, títulos de una palabra, SVGs y 0 overflow (1440x900 y 390x844)', async ({
    page,
  }) => {
    const guards = attachGuards(page);

    for (const route of ROUTES) {
      await page.setViewportSize({ width: 1440, height: 900 });
      const res = await page.goto(route.path, { waitUntil: 'networkidle' });
      expect(res?.status(), `HTTP 200 on ${route.path}`).toBe(200);

      // Brand outside <nav>
      const brand = page.locator('header > .site-header-inner > a.site-brand');
      await expect(brand).toContainText('La Paz');
      await expect(brand).toContainText('Municipio de Nuestra Señora de La Paz');

      // Nav links exact & aria-current="page" on active only
      const navLinks = page.locator('header nav a');
      await expect(navLinks).toHaveText(['Resumen', 'Indicadores', 'Territorio', 'Datos']);
      const activeNav = page.locator('header nav a[aria-current="page"]');
      await expect(activeNav).toHaveCount(1);
      await expect(activeNav).toHaveText(route.title);

      // H1 matches route
      await expect(page.locator('main h1')).toHaveText(route.title);

      // Design tokens (#FAFAF8 body, #FFFFFF cards, 0 box-shadow)
      const tokens = await page.evaluate(() => {
        const bodyBg = getComputedStyle(document.body).backgroundColor;
        const card = document.querySelector('.editorial-card, .card');
        const cardBg = card ? getComputedStyle(card).backgroundColor : null;
        const cardShadow = card ? getComputedStyle(card).boxShadow : null;
        return { bodyBg, cardBg, cardShadow };
      });
      expect(tokens.bodyBg).toBe('rgb(250, 250, 248)');
      expect(tokens.cardBg).toBe('rgb(255, 255, 255)');
      expect(tokens.cardShadow).toBe('none');

      // Wait for SVG hydration if expected
      if (route.minSvgs > 0) {
        await expect(async () => {
          const count = await page.locator('main svg').count();
          expect(count).toBeGreaterThanOrEqual(route.minSvgs);
        }).toPass();
      }

      await assertCleanCopyAndSingleWord(page, `${route.title} desktop`);
      await assertZeroPlotWarnings(page, `${route.title} desktop`);

      // Desktop 1440x900 zero overflow
      const desktopOverflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(desktopOverflow, `Desktop overflow on ${route.path}`).toBeLessThanOrEqual(1);

      // Mobile 390x844 zero overflow
      await page.setViewportSize({ width: 390, height: 844 });
      await page.waitForTimeout(180);
      const mobileOverflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(mobileOverflow, `Mobile 390x844 overflow on ${route.path}`).toBeLessThanOrEqual(1);
    }

    // Local Fontsource woff2 verified (200 on first load, 304 on cached routes)
    expect(guards.woffResponses.length).toBeGreaterThan(0);
    expect(guards.woffResponses.some((w) => w.status === 200)).toBe(true);
    for (const w of guards.woffResponses) {
      expect(w.status).toBeLessThan(400);
    }
    guards.assertClean();
  });

  test('8. Buscador global <dialog closedby="any"> (botón, Esc, Ctrl+K, sin acentos, backdrop y navegación)', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    await page.goto(BASE_PATH, { waitUntil: 'networkidle' });

    const dialog = page.locator('#search-dialog');
    await expect(dialog).toHaveAttribute('closedby', 'any');

    // Open via navbar button
    await page.click('#nav-search-btn');
    await expect(dialog).toBeVisible();

    // Close via Escape
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();

    // Reopen via Control+k
    await page.keyboard.press('Control+k');
    await expect(dialog).toBeVisible();

    // Accent-insensitive query ("Periferica" -> "Periférica")
    await page.fill('#search-dialog-input', 'Periferica');
    const results = page.locator('#search-dialog-results a.search-result-link');
    await expect(results.first()).toBeVisible();
    await expect(results.first()).toContainText('Periférica');
    await assertCleanCopyAndSingleWord(page, 'Search dialog open');

    // Backdrop click dismissal (top-left corner outside dialog box)
    await page.mouse.click(8, 8);
    await expect(dialog).toBeHidden();

    // Reopen, search "Aire" and navigate to result under BASE_PATH
    await page.keyboard.press('Control+k');
    await page.fill('#search-dialog-input', 'Garaje Municipal');
    const firstResult = page.locator('#search-dialog-results a.search-result-link').first();
    await expect(firstResult).toBeVisible();
    await firstResult.click();
    await page.waitForLoadState('networkidle');
    expect(page.url()).toContain(`${BASE_PATH}territorio/`);

    guards.assertClean();
  });

  test('9. /indicadores/: cambio de categoría GAMLP, guardia catastral, Federados y Contexto departamental/nacional', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    await page.goto(`${BASE_PATH}indicadores/`, { waitUntil: 'networkidle' });

    // Switch to Category 4 (Catastro) and verify catastral series & guard callout
    await page.selectOption('#ind-gamlp-cat', '4');
    await page.selectOption('#ind-gamlp-serie', '3.03.01.01.01');
    await expect(page.locator('#ind-gamlp-guard')).toBeVisible();
    await expect(page.locator('#ind-gamlp-guard')).toContainText('42 distritos catastrales');
    await expect(page.locator('#chart-ind-gamlp svg')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Anuario Catastro');
    await assertCleanCopyAndSingleWord(page, 'Indicadores Anuario');

    // Switch to Federados tab and switch theme
    await page.click('#tab-ind-federados');
    await expect(page.locator('#panel-ind-federados')).toBeVisible();
    await page.selectOption('#ind-fed-tema', 'Economía');
    await expect(page.locator('#chart-ind-fed svg')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Federados');
    await assertCleanCopyAndSingleWord(page, 'Indicadores Federados');

    // Switch to Contexto tab and verify explicit departmental & national badges
    await page.click('#tab-ind-contexto');
    await expect(page.locator('#panel-ind-contexto')).toBeVisible();
    await expect(page.locator('#panel-ind-contexto')).toContainText('Contexto departamental');
    await expect(page.locator('#panel-ind-contexto')).toContainText('Contexto nacional');
    await expect(page.locator('#chart-ind-ctx-dept svg[viewBox]')).toBeVisible();
    await expect(page.locator('#chart-ind-ctx-nac svg[viewBox]')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Contexto');
    await assertCleanCopyAndSingleWord(page, 'Indicadores Contexto');

    guards.assertClean();
  });

  test('10. /territorio/: mapa offline 9↔23, zoom Urbano↔Municipio, 3 estaciones, 29 puntos cívicos, clic y teclado Enter/Space', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    await page.goto(`${BASE_PATH}territorio/`, { waitUntil: 'networkidle' });

    // Exact 9 Macrodistritos
    const units = page.locator('.territorio-map-svg path.map-unit');
    await expect(units).toHaveCount(9);

    // 3 air quality stations visible by default
    const stations = page.locator('.territorio-map-svg g.map-station');
    await expect(stations).toHaveCount(3);

    // Toggle Urbano -> Municipio and verify geometry d changes while preserving all 9 paths
    const dBefore = await units.first().getAttribute('d');
    await page.click('#territorio-zoom-group button[data-zoom="municipio"]');
    await expect(units).toHaveCount(9);
    const dAfter = await units.first().getAttribute('d');
    expect(dAfter).not.toBe(dBefore);

    // Back to Urbano
    await page.click('#territorio-zoom-group button[data-zoom="urbano"]');
    await expect(units).toHaveCount(9);

    // Toggle Civic Infrastructure (29 points)
    await page.check('#toggle-infra');
    await expect(page.locator('.territorio-map-svg g.map-infra-point')).toHaveCount(29);

    // Switch metric to Precio mediano (USD/m²) exercising Sin dato on Zongo
    await page.selectOption('#territorio-metric', 'precioM2Usd');
    await expect(page.locator('#territorio-map-legend')).toContainText('Sin dato');

    // Pointer click on Sur (cod_macro=5) -> detail aside (outside svg/table) updates
    const surPath = page.locator('path.map-unit[data-unit-name="Sur"]');
    await surPath.click();
    const detailAside = page.locator('#territorio-detail');
    await expect(detailAside).toContainText('Sur');
    await expect(detailAside).toContainText('4.784,77 ha');

    // Independent keyboard Enter on Cotahuma -> detail aside updates to Cotahuma
    const cotahumaPath = page.locator('path.map-unit[data-unit-name="Cotahuma"]');
    await cotahumaPath.focus();
    await page.keyboard.press('Enter');
    await expect(detailAside).toContainText('Cotahuma');

    // Independent keyboard Space on Centro -> detail aside updates to Centro
    const centroPath = page.locator('path.map-unit[data-unit-name="Centro"]');
    await centroPath.focus();
    await page.keyboard.press('Space');
    await expect(detailAside).toContainText('Centro');

    // Switch to Distritos tab -> exact 23 polygons
    await page.click('#tab-distritos');
    await expect(units).toHaveCount(23);
    await expect(page.locator('#tbl-territorio tbody tr')).toHaveCount(23);

    // Visible notes for 42 Distritos Catastrales & 168 non-polygon residuals
    const bodyText = await page.evaluate(() => document.body.innerText);
    expect(bodyText).toContain('42 distritos catastrales');
    expect(bodyText).toContain('Otro (130)');
    expect(bodyText).toContain('Varios (15)');

    await assertZeroPlotWarnings(page, 'Territorio');
    await assertCleanCopyAndSingleWord(page, 'Territorio');
    guards.assertClean();
  });

  test('11. /datos/: 6 pestañas, filtro sin acentos, tabla ordenable Modern Web Guidance, descargas CSV offline y 32 Fuentes', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    await page.goto(`${BASE_PATH}datos/`, { waitUntil: 'networkidle' });

    // Cycle all 6 tabs verifying clean copy
    const tabIds = [
      'tab-datos-anuario',
      'tab-datos-indicadores',
      'tab-datos-territorio',
      'tab-datos-aire',
      'tab-datos-catastral',
      'tab-datos-fuentes',
    ];

    for (const id of tabIds) {
      await page.click(`#${id}`);
      await expect(page.locator('#tbl-datos tbody tr').first()).toBeVisible();
      await assertCleanCopyAndSingleWord(page, `Datos ${id}`);
    }

    // Verify 32 sources on Fuentes tab including Referencia externa with 0 registros
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(32);
    const fuentesText = await page.locator('#tbl-datos').innerText();
    expect(fuentesText).toContain('Referencia externa');
    expect(fuentesText).toContain('Abrir enlace');

    // Switch back to Anuario to test filter + sort + CSV downloads
    await page.click('#tab-datos-anuario');
    const totalRows = await page.locator('#tbl-datos tbody tr').count();
    expect(totalRows).toBe(60);

    // Filter rows (accent-insensitive)
    await page.fill('#datos-filter', 'museo');
    const filteredVisible = await page.locator('#tbl-datos tbody tr:not([hidden])').count();
    expect(filteredVisible).toBeGreaterThan(0);
    expect(filteredVisible).toBeLessThan(totalRows);

    // Clear filter
    await page.fill('#datos-filter', '');
    await expect(page.locator('#tbl-datos tbody tr:not([hidden])')).toHaveCount(60);

    // Modern Web Guidance sortable table check on col 0 ("Serie")
    const firstTh = page.locator('#tbl-datos thead th').first();
    const firstBtn = firstTh.locator('button[command="--sort"]');
    expect(await firstTh.getAttribute('aria-sort')).toBeNull();
    const firstRowBefore = await page.locator('#tbl-datos tbody tr').first().innerText();

    // First click -> ascending + real DOM reorder + only 1 th[aria-sort] + 0 aria-sort="none"
    await firstBtn.click();
    await expect(firstTh).toHaveAttribute('aria-sort', 'ascending');
    await expect(page.locator('#tbl-datos thead th[aria-sort]')).toHaveCount(1);
    await expect(page.locator('#tbl-datos thead th[aria-sort="none"]')).toHaveCount(0);
    const firstRowAsc = await page.locator('#tbl-datos tbody tr').first().innerText();
    expect(firstRowAsc).not.toBe(firstRowBefore);

    // Second click -> descending + DOM order flips
    await firstBtn.click();
    await expect(firstTh).toHaveAttribute('aria-sort', 'descending');
    const firstRowDesc = await page.locator('#tbl-datos tbody tr').first().innerText();
    expect(firstRowDesc).not.toBe(firstRowAsc);

    // Verify ALL 8 offline CSV download links return HTTP 200 with valid content
    const csvLinks = await page.locator('.download-grid a[download]').evaluateAll((els) =>
      els.map((a) => a.getAttribute('href')),
    );
    expect(csvLinks.length).toBe(8);
    for (const href of csvLinks) {
      const resp = await page.request.get(href);
      expect(resp.status(), `CSV download HTTP 200 for ${href}`).toBe(200);
      const body = await resp.text();
      expect(body.split('\n').length, `CSV non-empty for ${href}`).toBeGreaterThan(2);
    }

    guards.assertClean();
  });
});
