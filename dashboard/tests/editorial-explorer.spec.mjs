import { test, expect } from '@playwright/test';

const BASE_PATH = (process.env.BASE_PATH || '/lapaz-datos/').replace(/\/?$/, '/');
const LOCAL_URL_RE = /^(?:http:\/\/(?:127\.0\.0\.1|localhost):4329(?:\/|$)|data:|blob:)/;
const SINGLE_WORD_RE = /^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+$/;
const FORBIDDEN_JARGON_RE =
  /\b(?:ODKN|OKF|ODCS|Plane\s*0|Drift|XKOS|Crosswalk|DuckDB|SQL|Tier\s*[12]|st\/v1|ine-dpa|1:0|SHA-?256|RFC[- ]?4180|cuarentena|datapackage|tableschema|parquet|openapi|MCP|fue_reparado|esquema_taxonomico|codigo_ine_[a-z0-9_]+|dab_[a-z0-9_]+)\b/i;
const SNAKE_CASE_RE = /\b[a-z0-9]+_[a-z0-9_]+\b/gi;

const NAV_TITLES = ['Resumen', 'Metas', 'Indicadores', 'Territorio', 'Datos'];
const ROUTES = [
  { path: `${BASE_PATH}`, title: 'Resumen', minSvgs: 5 },
  { path: `${BASE_PATH}metas/`, title: 'Metas', minSvgs: 3 },
  { path: `${BASE_PATH}indicadores/`, title: 'Indicadores', minSvgs: 1 },
  { path: `${BASE_PATH}territorio/`, title: 'Territorio', minSvgs: 2 },
  { path: `${BASE_PATH}datos/`, title: 'Datos', minSvgs: 0 },
];

function escapeRegExp(str) {
  return str.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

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
    const headings = [
      ...document.querySelectorAll(
        'header nav a, main h1, main h2, main h3, [role="tab"], #ind-cat-chips button.chip-btn',
      ),
    ]
      .filter(isVisible)
      .map((el) => ({
        tag: el.tagName.toLowerCase(),
        role: el.getAttribute('role') || '',
        text: el.innerText.trim(),
      }))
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
  test('1-7. 5 rutas, tokens editoriales, fuentes locales, cero jerga, títulos de una palabra, SVGs y 0 overflow (1440x900 y 390x844)', async ({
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

      // Nav links exact (5 views) & aria-current="page" on active only
      const navLinks = page.locator('header nav a');
      await expect(navLinks).toHaveText(NAV_TITLES);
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

      // Genuine Observable Inspector charts mount cleanly with 0 .observablehq--inspect leaks
      await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);

      if (route.title === 'Resumen') {
        // Verify dynamic Meta-based citizen/authority KPI parity against synced resumen.json
        const [metaResp, resumenResp] = await Promise.all([
          page.request.get(`${BASE_PATH}data/meta.json`),
          page.request.get(`${BASE_PATH}data/resumen.json`),
        ]);
        expect(metaResp.status()).toBe(200);
        expect(resumenResp.status()).toBe(200);
        const metaJson = await metaResp.json();
        const resumenJson = await resumenResp.json();

        expect(resumenJson.kpis).toHaveLength(4);
        expect(resumenJson.kpis.map((k) => k.id)).toEqual(['digital', 'bienestar', 'sostenibilidad', 'educacion']);
        expect(resumenJson.kpis[0].value).toMatch(/%$/);
        expect(resumenJson.kpis[1].value).toMatch(/%$/);
        expect(resumenJson.kpis[2].value).toMatch(/^ICA /);
        expect(resumenJson.kpis[3].value).toMatch(/%$/);
        expect(resumenJson.metasTablero).toHaveLength(5);
        expect(resumenJson.metasBenchmarks.length).toBeGreaterThanOrEqual(10);
        expect(resumenJson.seguridadSerie.length).toBeGreaterThanOrEqual(20);
        expect(metaJson.totales.metasTotal).toBe(94);
        await expect(page.locator('.kpi-item .kpi-value')).toHaveText(resumenJson.kpis.map((k) => k.value));

        // Verify all 5 Resumen charts mount via Observable Inspector (Metas, Evolución, Macrodistritos, Aire, Seguridad)
        await expect(page.locator('.chart-host > .observablehq svg[viewBox]')).toHaveCount(5);
        await expect(page.locator('#chart-resumen-metas > .observablehq svg[viewBox]')).toBeVisible();
        await expect(page.locator('#chart-resumen-seguridad > .observablehq svg[viewBox]')).toBeVisible();
        await expect(page.locator('main a.editorial-btn[href$="metas/"]')).toHaveText('Ver metas');
        await expect(page.locator('main .metas-citizen-grid a.meta-citizen-card[href*="metas/?desafio="]')).toHaveCount(5);

        // Metas benchmark filter switches cleanly (D1, D5, back to todas)
        for (const desafioId of ['D1', 'D5', 'todas']) {
          await page.selectOption('#resumen-metas-filter', desafioId);
          await expect(page.locator('#chart-resumen-metas > .observablehq svg[viewBox]')).toBeVisible();
          await assertZeroPlotWarnings(page, `Resumen Metas ${desafioId}`);
        }

        // Evolución switches incl. violenciaFamiliar, snis, temperatura & ciudadaniaDigital series
        for (const [evoId, expectedBadge] of [
          ['snis', 'Municipal'],
          ['violenciaFamiliar', 'Municipal'],
          ['temperatura', 'Municipal'],
          ['ciudadaniaDigital', 'Contexto nacional'],
        ]) {
          await page.selectOption('#resumen-evo-select', evoId);
          await expect(page.locator('#chart-resumen-evolucion > .observablehq svg[viewBox]')).toBeVisible();
          await expect(page.locator('#resumen-evo-badge')).toContainText(expectedBadge);
          await assertZeroPlotWarnings(page, `Resumen Evolución ${evoId}`);
        }

        // Macrodistritos switches incl. D5 estudiantes2024 & D2 ueLaboratorioPct
        for (const macroId of ['robos2025', 'estudiantes2024', 'ueLaboratorioPct']) {
          await page.selectOption('#resumen-macro-select', macroId);
          await expect(page.locator('#chart-resumen-macro > .observablehq svg[viewBox]')).toBeVisible();
          await assertZeroPlotWarnings(page, `Resumen Macrodistritos ${macroId}`);
        }
        await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);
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

  test('8. Buscador global <dialog closedby="any"> (sit:215, Meta D3-08, Desafío D5, teclado y XSS)', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    await page.goto(BASE_PATH, { waitUntil: 'networkidle' });

    const searchResp = await page.request.get(`${BASE_PATH}data/search-index.json`);
    expect(searchResp.status()).toBe(200);
    const searchIndex = await searchResp.json();
    expect(searchIndex.length).toBeGreaterThanOrEqual(900);

    const dialog = page.locator('#search-dialog');
    await expect(dialog).toHaveAttribute('closedby', 'any');

    // Open via navbar button & close via Escape
    await page.click('#nav-search-btn');
    await expect(dialog).toBeVisible();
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

    // New index coverage: cuadro sit:215 (Temperatura), Meta U4SSC (D3-08), Desafío (D5)
    await page.fill('#search-dialog-input', 'cuadro 215');
    await expect(results.first()).toBeVisible();
    await expect(results.first()).toContainText('Temperatura ambiente');
    await expect(results.first()).toHaveAttribute('href', /indicadores\/\?catalogo=sit%3A215/);

    await page.fill('#search-dialog-input', 'D3-08');
    await expect(results.first()).toBeVisible();
    await expect(results.first()).toContainText('D3-08');
    await expect(results.first()).toHaveAttribute('href', /metas\/\?desafio=D3&q=D3-08/);

    await page.fill('#search-dialog-input', 'desafio D5');
    await expect(results.first()).toBeVisible();
    await expect(results.first()).toContainText('D5');
    await expect(results.first()).toContainText('Educación');
    await expect(results.first()).toHaveAttribute('href', /metas\/\?desafio=D5/);

    // Backdrop click dismissal (top-left corner outside dialog box)
    await page.mouse.click(8, 8);
    await expect(dialog).toBeHidden();

    // Edge cases: whitespace query, zero-results state, XSS payload & regex metacharacters
    await page.keyboard.press('Control+k');
    await expect(dialog).toBeVisible();
    await page.fill('#search-dialog-input', '   ');
    await expect(results.first()).toBeVisible();

    await page.fill('#search-dialog-input', 'zzzzxyznomatch123');
    await expect(results).toHaveCount(0);

    await page.fill('#search-dialog-input', '<img src=x onerror="window.__xss=1">');
    await expect(results).toHaveCount(0);
    expect(
      await page.evaluate(() => ({
        xss: window.__xss ?? null,
        imgs: document.querySelectorAll('#search-dialog-results img').length,
      })),
    ).toEqual({
      xss: null,
      imgs: 0,
    });

    await page.fill('#search-dialog-input', '[.*+?^${}()|[\\]\\\\]');
    await expect(results).toHaveCount(0);

    // Keyboard ArrowDown / ArrowUp highlight movement + Enter navigation under BASE_PATH
    await page.fill('#search-dialog-input', 'Distrito');
    await expect(results.nth(1)).toBeVisible();
    await expect(results.nth(0)).toHaveClass(/is-active/);
    await page.keyboard.press('ArrowDown');
    await expect(results.nth(1)).toHaveClass(/is-active/);
    await page.keyboard.press('ArrowUp');
    await expect(results.nth(0)).toHaveClass(/is-active/);

    await page.fill('#search-dialog-input', 'Garaje Municipal');
    await expect(results.first()).toBeVisible();
    await Promise.all([
      page.waitForURL(new RegExp(`${escapeRegExp(BASE_PATH)}territorio/`)),
      page.keyboard.press('Enter'),
    ]);
    expect(page.url()).toContain(`${BASE_PATH}territorio/`);

    guards.assertClean();
  });

  test('9. /metas/: KPIs dinámicos, Desafíos cross-filter, Preparación <=5, Calidad D1/D2/D5, Matriz y navegación a gráfico', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    const metasResp = await page.request.get(`${BASE_PATH}data/metas.json`);
    expect(metasResp.status()).toBe(200);
    const metasJson = await metasResp.json();
    const byDesafio = new Map(metasJson.desafios.map((d) => [d.id, d]));

    await page.goto(`${BASE_PATH}metas/`, { waitUntil: 'networkidle' });

    // Dynamic KPIs & level cap callout (automatic cap <= 5, human review 6 & 7)
    await expect(page.locator('.kpi-item .kpi-value')).toHaveText(metasJson.kpis.map((k) => k.value));
    await expect(page.locator('.kpi-item').first()).toContainText('91');
    await expect(page.locator('.kpi-item').nth(2)).toContainText('5');
    await expect(page.locator('.kpi-item').nth(3)).toContainText('5');
    const calloutText = await page.locator('.editorial-callout').first().innerText();
    expect(calloutText).toMatch(/0\s*\([^)]+\)\s*a\s*5/);
    expect(calloutText).toMatch(/6\s*\([^)]+\)\s*y\s*7/);
    expect(calloutText).toMatch(/revisión humana/i);

    // Readiness chart domain 0..7, shaded "Revisión humana", cap 5, <progress max="5">
    await expect(page.locator('#chart-metas-preparacion > .observablehq svg[viewBox]')).toBeVisible();
    const prepSvgText = await page.locator('#chart-metas-preparacion > .observablehq svg').textContent();
    expect(prepSvgText || '').toContain('Revisión humana');
    expect(prepSvgText || '').toMatch(/Tope automático.*5|5/);
    const meters = await page.locator('#metas-readiness-list progress.readiness-meter').evaluateAll((els) =>
      els.map((el) => ({ max: Number(el.getAttribute('max')), value: Number(el.getAttribute('value')) })),
    );
    expect(meters.length).toBe(metasJson.desafios.length);
    for (const m of meters) {
      expect(m.max).toBe(5);
      expect(m.value).toBeLessThanOrEqual(5);
    }

    // Stacked Desafíos bar chart click cross-filters Calidad & Matriz
    await expect(page.locator('#chart-metas-desafios > .observablehq svg[viewBox]')).toBeVisible();
    const d1Bar = page
      .locator('#chart-metas-desafios svg rect')
      .filter({ has: page.locator('title', { hasText: /\bD1\b/ }) })
      .first();
    await d1Bar.click();
    await expect(page.locator('#metas-calidad-select')).toHaveValue('D1');
    await expect(page.locator('#metas-filter-desafio')).toHaveValue('D1');
    await expect(page.locator('#tbl-metas tbody tr:not([hidden])')).toHaveCount(byDesafio.get('D1').totalIndicadores);
    await expect(page.locator('#metas-desafios-reset')).toBeVisible();
    await page.click('#metas-desafios-reset');
    await expect(page.locator('#tbl-metas tbody tr:not([hidden])')).toHaveCount(metasJson.indicadores.length);

    // Calidad 8-dimension selector: D1, D2 (honest "No medible"), D5
    for (const dId of ['D1', 'D2', 'D5']) {
      await page.selectOption('#metas-calidad-select', dId);
      await expect(page.locator('#chart-metas-calidad > .observablehq svg[viewBox]')).toBeVisible();
      await expect(page.locator('#metas-scorecard-grid .scorecard-item')).toHaveCount(8);
      await assertZeroPlotWarnings(page, `Metas Calidad ${dId}`);
      if (dId === 'D2') {
        const d2Nulls = byDesafio.get('D2').dimensiones.filter((x) => x.actual === null).length;
        expect(d2Nulls).toBeGreaterThan(0);
        await expect(
          page.locator('#metas-scorecard-grid .scorecard-item-value', { hasText: 'No medible' }),
        ).toHaveCount(d2Nulls);
        await expect(async () => {
          const svgNoMedible = await page
            .locator('#chart-metas-calidad svg text', { hasText: 'No medible' })
            .count();
          expect(svgNoMedible).toBeGreaterThanOrEqual(d2Nulls);
        }).toPass();
      }
      if (dId === 'D5') {
        await expect(page.locator('#metas-scorecard-grid')).toContainText(/[−+-]\d+,\d+ pp/);
      }
    }

    // Matriz filters: Desafío, Estado, Tipo, accent-insensitive search
    await page.selectOption('#metas-filter-desafio', 'D3');
    await expect(page.locator('#tbl-metas tbody tr:not([hidden])')).toHaveCount(byDesafio.get('D3').totalIndicadores);
    await page.selectOption('#metas-filter-estado', 'con-datos');
    await expect(page.locator('#tbl-metas tbody tr:not([hidden])')).toHaveCount(byDesafio.get('D3').conDatos);
    await page.click('#metas-filters-reset');
    await page.selectOption('#metas-filter-tipo', 'Fichas de educación');
    await expect(page.locator('#tbl-metas tbody tr:not([hidden])')).toHaveCount(byDesafio.get('D5').totalIndicadores);
    await page.click('#metas-filters-reset');
    await page.fill('#metas-filter', 'educacion');
    const eduMatches = await page.locator('#tbl-metas tbody tr:not([hidden])').count();
    expect(eduMatches).toBeGreaterThanOrEqual(byDesafio.get('D5').totalIndicadores);
    await page.fill('#metas-filter', '');

    // Sorting with command="--sort" & single aria-sort invariant
    const prepTh = page.locator('#tbl-metas thead th').nth(6);
    await prepTh.locator('button[command="--sort"]').click();
    await expect(prepTh).toHaveAttribute('aria-sort', 'ascending');
    await expect(page.locator('#tbl-metas thead th[aria-sort]')).toHaveCount(1);
    await expect(page.locator('#tbl-metas thead th[aria-sort="none"]')).toHaveCount(0);
    await expect(page.locator('#metas-sort-status')).not.toBeEmpty();
    const firstAsc = await page.locator('#tbl-metas tbody tr').first().innerText();
    await prepTh.locator('button[command="--sort"]').click();
    await expect(prepTh).toHaveAttribute('aria-sort', 'descending');
    const firstDesc = await page.locator('#tbl-metas tbody tr').first().innerText();
    expect(firstDesc).not.toBe(firstAsc);

    // URL pre-filters (?desafio=D1&estado=con-datos)
    await page.goto(`${BASE_PATH}metas/?desafio=D1&estado=con-datos`, { waitUntil: 'networkidle' });
    await expect(page.locator('#metas-filter-desafio')).toHaveValue('D1');
    await expect(page.locator('#metas-filter-estado')).toHaveValue('con-datos');
    await expect(page.locator('#tbl-metas tbody tr:not([hidden])')).toHaveCount(byDesafio.get('D1').conDatos);

    // Clicking a "Ver gráfico" link navigates cleanly to /indicadores/ with a rendered SVG chart
    const chartLink = page.locator('#tbl-metas tbody tr:not([hidden]) a', { hasText: 'Ver gráfico' }).first();
    await expect(chartLink).toBeVisible();
    await Promise.all([
      page.waitForURL(new RegExp(`${escapeRegExp(BASE_PATH)}indicadores/`)),
      chartLink.click(),
    ]);
    await expect(async () => {
      const svgs = await page.locator('main .chart-host > .observablehq svg[viewBox]:visible').count();
      expect(svgs).toBeGreaterThanOrEqual(1);
    }).toPass();
    await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);
    await assertZeroPlotWarnings(page, 'Metas -> Indicadores Ver gráfico');
    await assertCleanCopyAndSingleWord(page, 'Metas -> Indicadores Ver gráfico');

    guards.assertClean();
  });

  test('10. /indicadores/: Catálogo unificado (618), chips, capítulos 1–4, carrera async, deep links, GAP-1 Federados, Datatón y Contexto', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    const catIdxResp = await page.request.get(`${BASE_PATH}data/catalogo-index.json`);
    expect(catIdxResp.status()).toBe(200);
    const catIdx = await catIdxResp.json();
    const totalCuadros = catIdx.length;
    const totalConDatos = catIdx.filter((c) => c.tieneDatos).length;
    expect(totalCuadros).toBe(618);
    expect(totalConDatos).toBe(510);

    await page.goto(`${BASE_PATH}indicadores/`, { waitUntil: 'networkidle' });

    // Tabs renamed: Catálogo (default), Federados, Contexto
    await expect(page.locator('#indicadores-tabs [role="tab"]')).toHaveText(['Catálogo', 'Federados', 'Contexto']);
    await expect(page.locator('#tab-ind-catalogo')).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#ind-cat-only-data')).toBeChecked();
    await expect(page.locator('#ind-cat-cuadro option')).toHaveCount(totalConDatos);
    await expect(page.locator('#ind-cat-count')).toContainText(String(totalConDatos));

    // Quick topic chip filters (single Spanish word)
    for (const topic of ['Clima', 'Educación', 'Residuos']) {
      await page.click(`#ind-cat-chips button.chip-btn[data-topic="${topic}"]`);
      await expect(page.locator(`#ind-cat-chips button.chip-btn[data-topic="${topic}"]`)).toHaveAttribute(
        'aria-pressed',
        'true',
      );
      const count = await page.locator('#ind-cat-cuadro option').count();
      expect(count, `Chip ${topic} must match >= 1 cuadro`).toBeGreaterThan(0);
      expect(count).toBeLessThan(totalConDatos);
    }
    await page.click('#ind-cat-chips button.chip-btn[data-topic="Todos"]');

    // Chapters 1–4 switching cleanly (incl. sit:215 and sit:561 7,377 rows)
    for (const cap of ['1', '2', '3', '4']) {
      await page.selectOption('#ind-cat-capitulo', cap);
      const capCount = await page.locator('#ind-cat-cuadro option').count();
      expect(capCount, `Chapter ${cap} must have cuadros`).toBeGreaterThan(0);
      await expect(page.locator('#chart-ind-cat > .observablehq svg[viewBox]')).toBeVisible();
    }
    await page.selectOption('#ind-cat-capitulo', '1');
    await page.selectOption('#ind-cat-cuadro', 'sit:215');
    await expect(page.locator('#ind-cat-title')).toContainText('Temperatura ambiente');
    await expect(page.locator('#chart-ind-cat > .observablehq svg[viewBox]')).toBeVisible();

    await page.selectOption('#ind-cat-capitulo', '4');
    await page.selectOption('#ind-cat-cuadro', 'sit:561');
    await expect(page.locator('#ind-cat-facts')).toContainText('7.377');
    await expect(page.locator('#chart-ind-cat > .observablehq svg[viewBox]')).toBeVisible();

    // Desafío filter + accent-insensitive search
    await page.selectOption('#ind-cat-capitulo', 'Todos');
    await page.selectOption('#ind-cat-desafio', 'D3');
    const d3Count = await page.locator('#ind-cat-cuadro option').count();
    expect(d3Count).toBeGreaterThan(0);
    await page.selectOption('#ind-cat-desafio', 'Todos');
    await page.fill('#ind-cat-search', 'educacion');
    const eduSearchCount = await page.locator('#ind-cat-cuadro option').count();
    expect(eduSearchCount).toBeGreaterThan(0);
    await page.fill('#ind-cat-search', '');

    // Toggle "Solo con datos" off -> all 618 cuadros, verify index-only sit:161 and sit:136
    await page.uncheck('#ind-cat-only-data');
    await expect(page.locator('#ind-cat-cuadro option')).toHaveCount(totalCuadros);
    for (const indexOnlyId of ['sit:161', 'sit:136']) {
      await page.selectOption('#ind-cat-cuadro', indexOnlyId);
      await expect(page.locator('#ind-cat-empty')).toBeVisible();
      const link = page.locator('#ind-cat-empty-link');
      await expect(link).toBeVisible();
      expect(await link.getAttribute('href')).toMatch(/^https:\/\//);
      expect(await link.getAttribute('target')).toBe('_blank');
      expect(await link.getAttribute('rel')).toBe('noopener noreferrer');
    }
    await page.check('#ind-cat-only-data');

    // Backward-compatible deep links
    await page.goto(`${BASE_PATH}indicadores/?catalogo=anuario:3.01.01.01.07`, { waitUntil: 'networkidle' });
    await expect(page.locator('#ind-cat-cuadro')).toHaveValue('sit:504');
    await expect(page.locator('#chart-ind-cat > .observablehq svg[viewBox]')).toBeVisible();

    await page.goto(`${BASE_PATH}indicadores/?categoria=4&serie=3.03.01.01.01`, { waitUntil: 'networkidle' });
    await expect(page.locator('#ind-cat-guard')).toBeVisible();
    await expect(page.locator('#ind-cat-guard')).toContainText('42 distritos catastrales');
    await expect(page.locator('#chart-ind-cat > .observablehq svg[viewBox]')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Catastro deep link');

    // Async race guard: delay cap-4-1.json (sit:561) while switching quickly to sit:215
    await page.goto(`${BASE_PATH}indicadores/?catalogo=sit:215`, { waitUntil: 'networkidle' });
    await expect(page.locator('#ind-cat-title')).toContainText('Temperatura ambiente');

    let delayedCap4Hits = 0;
    const cap4RouteHandler = async (route) => {
      delayedCap4Hits += 1;
      await new Promise((r) => setTimeout(r, 550));
      await route.continue();
    };
    await page.route('**/data/catalogo/cap-4-1.json', cap4RouteHandler);

    await page.evaluate(() => {
      window.__staleCatMutations = [];
      const titleNode = document.getElementById('ind-cat-title');
      const selectNode = document.getElementById('ind-cat-cuadro');
      const checkStale = () => {
        const txt = titleNode?.textContent || '';
        if (selectNode?.value === 'sit:215' && /plazas y parques/i.test(txt)) {
          window.__staleCatMutations.push(txt);
        }
      };
      const obs = new MutationObserver(checkStale);
      if (titleNode) obs.observe(titleNode, { childList: true, characterData: true, subtree: true });
      window.__catRaceObserver = obs;
    });

    const cap4RespPromise = page.waitForResponse((res) => res.url().includes('/data/catalogo/cap-4-1.json'));
    await page.selectOption('#ind-cat-cuadro', 'sit:561');
    await page.waitForTimeout(40);
    await page.selectOption('#ind-cat-cuadro', 'sit:215');

    await cap4RespPromise;
    await expect(page.locator('#ind-cat-title')).toContainText('Temperatura ambiente');
    await expect(page.locator('#chart-ind-cat > .observablehq svg[viewBox]')).toBeVisible();
    await page.waitForTimeout(100);

    const staleMutations = await page.evaluate(() => {
      window.__catRaceObserver?.disconnect();
      delete window.__catRaceObserver;
      const stale = window.__staleCatMutations || [];
      delete window.__staleCatMutations;
      return stale;
    });
    await page.unroute('**/data/catalogo/cap-4-1.json', cap4RouteHandler);
    expect(delayedCap4Hits).toBe(1);
    expect(staleMutations).toEqual([]);

    // Anuario statistical guards preserved inside unified Catálogo
    // 2.02.03 (%) averaged (<= 100%, never 400.1%)
    await page.selectOption('#ind-cat-cuadro', 'anuario:2.02.03');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-cat-breakdown > .observablehq svg title').allTextContents();
      expect(titles.length).toBeGreaterThanOrEqual(2);
      expect(titles.some((t) => /%/.test(t))).toBe(true);
      for (const txt of titles) {
        const m = /:\s*([\d.,]+)\s*%/.exec(txt);
        if (m) {
          const val = Number(m[1].replace(/\./g, '').replace(',', '.'));
          expect(val, `2.02.03 breakdown % must be <= 100 (got "${txt}")`).toBeLessThanOrEqual(100);
        }
      }
    }).toPass();

    // 3.01.01.03.01 (sit:491, O3 µgO3/m³) concentrations averaged (<= 50)
    await page.selectOption('#ind-cat-cuadro', 'sit:491');
    await expect(page.locator('#chart-ind-cat > .observablehq svg[viewBox]')).toBeVisible();
    await expect(async () => {
      const titles = await page.locator('#chart-ind-cat-breakdown > .observablehq svg title').allTextContents();
      expect(titles.length).toBeGreaterThanOrEqual(2);
      for (const txt of titles) {
        const m = /:\s*([\d.,]+)\s*µgO3/.exec(txt);
        if (m) {
          const val = Number(m[1].replace(/\./g, '').replace(',', '.'));
          expect(val, `sit:491 mean O3 must be <= 50 (got "${txt}")`).toBeLessThanOrEqual(50);
        }
      }
    }).toPass();

    // 2.02.01 mixed municipal + national poverty lines separated
    await page.selectOption('#ind-cat-cuadro', 'anuario:2.02.01');
    await expect(page.locator('#ind-cat-guard')).toBeVisible();
    await expect(page.locator('#ind-cat-guard')).toContainText('Contexto nacional');
    await expect(page.locator('#ind-cat-badge')).toContainText('Contexto nacional');
    await expect(async () => {
      const facts20201 = await page.locator('#ind-cat-facts').innerText();
      expect(facts20201).not.toContain('684,7');
      expect(facts20201).toContain('1.092');
    }).toPass();
    await expect(async () => {
      const titles = await page.locator('#chart-ind-cat-breakdown > .observablehq svg title').allTextContents();
      expect(titles.length).toBe(6);
      for (const txt of titles) {
        const m = /:\s*([\d.,]+)\s*Bs/.exec(txt);
        if (m) {
          const val = Number(m[1].replace(/\./g, '').replace(',', '.'));
          expect(val, `2.02.01 bar must not sum poverty+extreme (got "${txt}")`).toBeLessThanOrEqual(1200);
        }
      }
    }).toPass();

    // 2.07.01 departamental PIB renders top 10 economic sectors
    await page.selectOption('#ind-cat-cuadro', 'anuario:2.07.01');
    await expect(page.locator('#ind-cat-guard')).toBeVisible();
    await expect(page.locator('#ind-cat-guard')).toContainText('Contexto departamental');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-cat-breakdown > .observablehq svg title').allTextContents();
      expect(titles.length).toBe(10);
      expect(titles.join(' | ')).toContain('Comercio');
    }).toPass();
    await assertCleanCopyAndSingleWord(page, 'Indicadores Catálogo');
    await assertZeroPlotWarnings(page, 'Indicadores Catálogo');

    // Switch to Federados tab
    await page.click('#tab-ind-federados');
    await expect(page.locator('#panel-ind-federados')).toBeVisible();
    await page.selectOption('#ind-fed-tema', 'Economía');
    await expect(page.locator('#chart-ind-fed > .observablehq svg[viewBox]')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Federados');
    await assertCleanCopyAndSingleWord(page, 'Indicadores Federados');

    // Negative bar Censo 2024 (-0,1 %)
    await page.selectOption('#ind-fed-tema', 'Demografía');
    await page.selectOption('#ind-fed-fuente', 'Censo de Población y Vivienda 2024 (INE)');
    await page.selectOption('#ind-fed-indicador', 'Tasa anual de crecimiento intercensal 2012–2024');
    await expect(async () => {
      const negMetrics = await page.evaluate(() => {
        const svg = document.querySelector('#chart-ind-fed > .observablehq svg[viewBox]');
        if (!svg) return null;
        const svgRect = svg.getBoundingClientRect();
        const rect = [...svg.querySelectorAll('rect')].find((r) => r.getBoundingClientRect().width > 2);
        const negText = [...svg.querySelectorAll('text')].find((t) => /-0[,.]1/.test(t.textContent || ''));
        return {
          svg: { left: svgRect.left, right: svgRect.right },
          bar: rect
            ? {
                left: rect.getBoundingClientRect().left,
                right: rect.getBoundingClientRect().right,
                width: rect.getBoundingClientRect().width,
              }
            : null,
          label: negText
            ? {
                left: negText.getBoundingClientRect().left,
                right: negText.getBoundingClientRect().right,
                text: negText.textContent,
              }
            : null,
        };
      });
      expect(negMetrics?.bar?.width).toBeGreaterThan(5);
      expect(negMetrics.bar.left).toBeGreaterThanOrEqual(negMetrics.svg.left - 1);
      expect(negMetrics.bar.right).toBeLessThanOrEqual(negMetrics.svg.right + 1);
      expect(negMetrics?.label?.text).toMatch(/-0[,.]1/);
      expect(negMetrics.label.left).toBeGreaterThanOrEqual(negMetrics.svg.left - 1);
      expect(negMetrics.label.right).toBeLessThanOrEqual(negMetrics.svg.right + 1);
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores Censo 2024 -0.1%');

    // GAP-1 Regressions: Federados time-series aggregation accuracy & INE product names
    // 1. SERECÍ mortality: 2010 must show 6.486 (NOT 12.949)
    await page.selectOption('#ind-fed-tema', 'Salud');
    await page.selectOption('#ind-fed-fuente', 'Mortalidad Municipal (SERECÍ / SNIS)');
    await page.selectOption('#ind-fed-indicador', 'Defunciones registradas (SERECÍ)');
    await expect(async () => {
      const joined = (await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents()).join(' | ');
      expect(joined).toContain('Total (2010): 6.486');
      expect(joined).not.toContain('12.949');
    }).toPass();

    // 2. COVID-19 mortality: 2021 must show 1.686 (NOT 3.368)
    await page.selectOption('#ind-fed-indicador', 'Defunciones asociadas a COVID-19');
    await expect(async () => {
      const joined = (await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents()).join(' | ');
      expect(joined).toContain('Total (2021): 1.686');
      expect(joined).not.toContain('3.368');
    }).toPass();

    // 3. OBSC La Paz crime: separate Municipal vs Departamental lines
    await page.selectOption('#ind-fed-tema', 'Seguridad');
    await page.selectOption('#ind-fed-fuente', 'Observatorio Boliviano de Seguridad Ciudadana');
    await page.selectOption(
      '#ind-fed-indicador',
      'LA PAZ: DENUNCIAS DE VIOLENCIA FAMILIAR(1), POR AÑO, SEGÚN MUNICIPIO, 2019 – 2025(p)',
    );
    await expect(page.locator('#ind-fed-badge')).toContainText('Municipal · Contexto departamental');
    await expect(async () => {
      const joined = (await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents()).join(' | ');
      expect(joined).toContain('Municipio de La Paz (2019): 4.007');
      expect(joined).toContain('Departamento de La Paz (2019): 7.917');
      expect(joined).not.toContain('11.924');
    }).toPass();

    // 4. OBSC Bolivia rate: single canonical unit
    await page.selectOption(
      '#ind-fed-indicador',
      'BOLIVIA: TASA DE DENUNCIAS DE VIOLENCIA FAMILIAR, POR AÑO, SEGÚN MUNICIPIOS CAPITALES DE DEPARTAMENTO Y EL ALTO, 2019 – 2025(p)',
    );
    await expect(page.locator('#ind-fed-unit')).toContainText('Por 100 mil habitantes');
    await expect(async () => {
      const joined = (await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents()).join(' | ');
      expect(joined).toContain('Por 100 mil habitantes');
      expect(joined).not.toContain('Por 100 Km2');
      expect(joined).not.toContain('631,3');
    }).toPass();

    // 5. ASFI Cartera de créditos: distinct sector lines
    await page.selectOption('#ind-fed-tema', 'Economía');
    await page.selectOption('#ind-fed-fuente', 'Cartera de Créditos Municipal (ASFI)');
    await page.selectOption('#ind-fed-indicador', 'Cartera de créditos por sector económico');
    await expect(async () => {
      const joined = (await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents()).join(' | ');
      expect(joined).toContain('Comercio');
      expect(joined).toContain('Productivo');
      expect(joined).toContain('Servicios');
      expect(joined).not.toContain('461,1');
    }).toPass();

    // 6. INE Canasta: preserves real product names
    await page.selectOption('#ind-fed-fuente', 'Precios Promedio Conurbación La Paz (INE)');
    await page.selectOption('#ind-fed-indicador', 'Precio promedio de producto de canasta (Conurbación La Paz)');
    await expect(page.locator('#ind-fed-facts')).not.toContainText('UNIDAD(es) · 1');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents();
      const joined = titles.join(' | ');
      const productNames = new Set(
        titles
          .map((t) => t.split(/\s*\(/)[0]?.trim())
          .filter((name) => name && name.length >= 4 && !/^(UNIDAD|KILO|LIBRA|LITRO)/i.test(name)),
      );
      expect(productNames.size).toBeGreaterThanOrEqual(3);
      expect(joined).not.toMatch(/\b(UNIDAD|KILO|LIBRA|LITRO)\(es\)\s*·\s*\d+/i);
    }).toPass();

    // 7. Datatón D1 & D5 federated series
    await page.selectOption('#ind-fed-tema', 'Conectividad');
    await page.selectOption('#ind-fed-fuente', 'Datatón Punto Cero — Base Digital (F005)');
    await page.selectOption('#ind-fed-indicador', 'Líneas telefónicas fijas en servicio');
    await expect(page.locator('#chart-ind-fed > .observablehq svg[viewBox]')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Datatón D1 F005');

    await page.selectOption('#ind-fed-tema', 'Educación');
    await page.selectOption('#ind-fed-fuente', 'Datatón Punto Cero — DEDH BD EDU DAT');
    await page.selectOption('#ind-fed-indicador', 'Estudiantes matriculados por macrodistrito (BD EDU DAT 2024)');
    await expect(page.locator('#chart-ind-fed > .observablehq svg[viewBox]')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Datatón D5 Educación');

    // Switch to Contexto tab
    await page.click('#tab-ind-contexto');
    await expect(page.locator('#panel-ind-contexto')).toBeVisible();
    await expect(page.locator('#panel-ind-contexto')).toContainText('Contexto departamental');
    await expect(page.locator('#panel-ind-contexto')).toContainText('Contexto nacional');
    for (const opt of ['ley348', 'pib']) {
      await page.selectOption('#ind-ctx-dept-select', opt);
      await expect(page.locator('#chart-ind-ctx-dept > .observablehq svg[viewBox]')).toBeVisible();
      await assertZeroPlotWarnings(page, `Indicadores Contexto dept ${opt}`);
    }
    await page.selectOption('#ind-ctx-nac-select', 'pobreza');
    await expect(page.locator('#chart-ind-ctx-nac > .observablehq svg[viewBox]')).toBeVisible();
    await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);
    await assertZeroPlotWarnings(page, 'Indicadores Contexto nac pobreza');
    await assertCleanCopyAndSingleWord(page, 'Indicadores Contexto');

    guards.assertClean();
  });

  test('11. /territorio/: mapa offline 9↔23, D5 educación, toggle 204 escuelas, estaciones y teclado', async ({
    page,
  }) => {
    const guards = attachGuards(page);

    // Deep link ?metrica=estudiantes2024 hydrates cleanly
    await page.goto(`${BASE_PATH}territorio/?metrica=estudiantes2024`, { waitUntil: 'networkidle' });
    await expect(page.locator('#territorio-metric')).toHaveValue('estudiantes2024');
    await expect(page.locator('#toggle-escuelas')).not.toBeChecked();

    // Verify all 4 D5 education metrics exist in metricSelect, Detalle & Desglose, plus Notas -> Educación
    for (const mId of ['estudiantes2024', 'unidadesEducativas', 'ueInternetPct', 'ueLaboratorioPct']) {
      await expect(page.locator(`#territorio-metric option[value="${mId}"]`)).toHaveCount(1);
    }
    await expect(page.locator('#detail-facts')).toContainText('Educación urbana');
    await expect(page.locator('#tbl-territorio thead')).toContainText('Unidades educativas');
    await expect(page.locator('#tbl-territorio thead')).toContainText('Estudiantes');
    await expect(page.locator('main h3', { hasText: 'Educación' })).toBeVisible();

    // Exact 9 Macrodistritos & 3 air quality stations
    const units = page.locator('.territorio-map-svg path.map-unit');
    await expect(units).toHaveCount(9);
    const stations = page.locator('.territorio-map-svg g.map-station');
    await expect(stations).toHaveCount(3);

    // Toggle Unidades educativas (204 non-interactive markers + legend swatch)
    await page.check('#toggle-escuelas');
    await expect(page.locator('.territorio-map-svg g.map-schools-layer')).toHaveAttribute('pointer-events', 'none');
    await expect(page.locator('.territorio-map-svg g.map-schools-layer circle')).toHaveCount(204);
    await expect(page.locator('#territorio-map-legend')).toContainText('Unidades educativas');

    // Toggle Urbano -> Municipio and verify geometry d changes while polygons & stations remain clickable
    const dBefore = await units.first().getAttribute('d');
    await page.click('#territorio-zoom-group button[data-zoom="municipio"]');
    await expect(units).toHaveCount(9);
    const dAfter = await units.first().getAttribute('d');
    expect(dAfter).not.toBe(dBefore);

    const detailAside = page.locator('#territorio-detail');
    await page.locator('path.map-unit[data-unit-name="Sur"]').click();
    await expect(detailAside).toContainText('Sur');
    await expect(detailAside).toContainText('4.784,77 ha');
    await expect(detailAside).toContainText('Estudiantes');

    for (const stationName of ['Garaje Municipal', 'Hospital Los Pinos', 'La Paz (SIARH)']) {
      await page.locator(`.territorio-map-svg g.map-station[data-station-name="${stationName}"]`).click();
      await expect(detailAside).toContainText('Estación');
      await expect(detailAside).toContainText(stationName);
    }

    // Toggle Civic Infrastructure (29 points) and verify San Antonio remains clickable with schools + infra enabled
    await page.check('#toggle-infra');
    await expect(page.locator('.territorio-map-svg g.map-infra-layer')).toHaveAttribute('pointer-events', 'none');
    await expect(page.locator('.territorio-map-svg g.map-infra-point')).toHaveCount(29);
    await page.locator('path.map-unit[data-unit-name="San Antonio"]').click();
    await expect(detailAside).toContainText('San Antonio');

    // Back to Urbano
    await page.click('#territorio-zoom-group button[data-zoom="urbano"]');
    await expect(units).toHaveCount(9);
    await expect(page.locator('.territorio-map-svg g.map-infra-point')).toHaveCount(29);
    await expect(page.locator('.territorio-map-svg g.map-schools-layer circle')).toHaveCount(204);

    // Switch metric to Precio mediano (USD/m²) exercising Sin dato on Zongo
    await page.selectOption('#territorio-metric', 'precioM2Usd');
    await expect(page.locator('#territorio-map-legend')).toContainText('Sin dato');

    // Pointer click & keyboard Enter/Space
    await page.locator('path.map-unit[data-unit-name="Sur"]').click();
    await expect(detailAside).toContainText('Sur');

    const cotahumaPath = page.locator('path.map-unit[data-unit-name="Cotahuma"]');
    await cotahumaPath.focus();
    await page.keyboard.press('Enter');
    await expect(detailAside).toContainText('Cotahuma');
    await expect(cotahumaPath).toBeFocused();

    const centroPath = page.locator('path.map-unit[data-unit-name="Centro"]');
    await centroPath.focus();
    await page.keyboard.press('Space');
    await expect(detailAside).toContainText('Centro');
    await expect(centroPath).toBeFocused();

    // Rural Zongo singular wording & #detail-switch-municipio CTA
    await page.selectOption('#territorio-metric', 'desayunoEscolar2024');
    await page.click('#tbl-territorio tbody tr[data-unit-id="9"]');
    await expect(detailAside).toContainText('Zongo');
    await expect(detailAside).toContainText('1 distrito municipal');
    await expect(detailAside).not.toContainText('1 distritos municipales');
    await page.locator('#detail-switch-municipio').click();
    await expect(page.locator('#territorio-zoom-group button[data-zoom="municipio"]')).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(0);
    await page.click('#territorio-zoom-group button[data-zoom="urbano"]');
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(1);

    // Air station click updates Observable Inspector chart
    await stations.first().click();
    await expect(detailAside).toContainText('Estación');
    await expect(page.locator('#chart-territorio-aire > .observablehq svg[viewBox]')).toBeVisible();
    await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);

    // Switch to Distritos (23 rows), verify reset & sort
    await page.click('#tbl-territorio tbody tr[data-unit-id="9"]');
    await page.click('#tab-distritos');
    await expect(units).toHaveCount(23);
    await expect(page.locator('#tbl-territorio tbody tr')).toHaveCount(23);
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(0);
    await expect(page.locator('#detail-name')).toHaveText('Municipio de Nuestra Señora de La Paz');
    expect(await detailAside.getAttribute('data-selected-unit-id')).toBeNull();
    await expect(page.locator('#territorio-metric')).toHaveValue('poblacionProyectada');

    const rowBtns = page.locator('#tbl-territorio tbody tr button.table-row-select-btn');
    await expect(rowBtns).toHaveCount(23);
    const firstRowLabel = (await rowBtns.first().innerText()).trim();
    await rowBtns.first().focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#detail-name')).toHaveText(firstRowLabel);

    const terrSortTh = page.locator('#tbl-territorio thead th').first();
    const terrRowBeforeSort = await page.locator('#tbl-territorio tbody tr').first().innerText();
    await terrSortTh.locator('button[command="--sort"]').click();
    await expect(terrSortTh).toHaveAttribute('aria-sort', 'ascending');
    expect(await page.locator('#tbl-territorio tbody tr').first().innerText()).not.toBe(terrRowBeforeSort);
    await expect(page.locator('#territorio-sort-status')).not.toBeEmpty();

    // Distritos clickable with infra + schools enabled
    await page.locator('path.map-unit[data-unit-name="Distrito 1"]').click();
    await expect(detailAside).toContainText('Distrito 1');
    await page.locator('path.map-unit[data-unit-name="Distrito 3"]').click();
    await expect(detailAside).toContainText('Distrito 3');

    const bodyText = await page.evaluate(() => document.body.innerText);
    expect(bodyText).toContain('42 distritos catastrales');
    expect(bodyText).toContain('Otro (130)');
    expect(bodyText).toContain('Varios (15)');

    await assertZeroPlotWarnings(page, 'Territorio');
    await assertCleanCopyAndSingleWord(page, 'Territorio');
    guards.assertClean();
  });

  test('12. /datos/: 9 pestañas, deep links, enlaces sanitizados, filtro/ordenamiento y 14 CSV offline UTF-8 LF', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    const datosResp = await page.request.get(`${BASE_PATH}data/datos.json`);
    expect(datosResp.status()).toBe(200);
    const datosJson = await datosResp.json();

    await page.goto(`${BASE_PATH}datos/`, { waitUntil: 'networkidle' });

    // Default tab is Catálogo
    const tabs = page.locator('#datos-tabs [role="tab"]');
    await expect(tabs).toHaveText([
      'Catálogo',
      'Metas',
      'Anuario',
      'Indicadores',
      'Territorio',
      'Educación',
      'Aire',
      'Catastral',
      'Fuentes',
    ]);
    await expect(page.locator('#tab-datos-catalogo')).toHaveAttribute('aria-selected', 'true');

    // Cycle all 9 tabs verifying exact row counts, #datos-subtoggle visibility, clean copy & fmtYear
    const tabExpectations = [
      { id: 'tab-datos-catalogo', rows: datosJson.catalogo.length, yearCols: [3, 4] },
      { id: 'tab-datos-metas', rows: datosJson.metas.length },
      { id: 'tab-datos-anuario', rows: datosJson.anuario.length, yearCols: [3, 4] },
      { id: 'tab-datos-indicadores', rows: datosJson.indicadores.length, yearCols: [3] },
      { id: 'tab-datos-territorio', rows: datosJson.territorioMacro.length, showSub: true },
      { id: 'tab-datos-educacion', rows: datosJson.educacion.length },
      { id: 'tab-datos-aire', rows: datosJson.aireMensual.length, yearCols: [1] },
      { id: 'tab-datos-catastral', rows: datosJson.catastral.length, yearCols: [2], showCatNote: true },
      { id: 'tab-datos-fuentes', rows: datosJson.fuentes.length },
    ];

    for (const spec of tabExpectations) {
      await page.click(`#${spec.id}`);
      await expect(page.locator('#tbl-datos tbody tr').first()).toBeVisible();
      await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(spec.rows);
      if (spec.showSub) {
        await expect(page.locator('#datos-subtoggle')).toBeVisible();
      } else {
        await expect(page.locator('#datos-subtoggle')).toBeHidden();
      }
      if (spec.showCatNote) {
        await expect(page.locator('#datos-catastral-note')).toBeVisible();
      } else {
        await expect(page.locator('#datos-catastral-note')).toBeHidden();
      }
      if (spec.yearCols) {
        const firstCells = await page.locator('#tbl-datos tbody tr').first().locator('td').allInnerTexts();
        for (const colIdx of spec.yearCols) {
          const val = firstCells[colIdx].trim();
          if (val && val !== '—' && val !== 'Sin dato') {
            expect(val, `${spec.id} col ${colIdx} year`).toMatch(/^\d{4}$/);
            expect(val, `${spec.id} col ${colIdx} no dot`).not.toContain('.');
          }
        }
      }
      await assertCleanCopyAndSingleWord(page, `Datos ${spec.id}`);
    }

    // Fuentes links strictly sanitized https:/http: with target="_blank" rel="noopener noreferrer"
    const fuentesText = await page.locator('#tbl-datos').innerText();
    expect(fuentesText).toContain('Referencia externa');
    expect(fuentesText).toContain('Abrir enlace');
    const externalLinks = await page.locator('#tbl-datos tbody a').evaluateAll((els) =>
      els.map((a) => ({
        href: a.getAttribute('href') || '',
        target: a.getAttribute('target') || '',
        rel: a.getAttribute('rel') || '',
      })),
    );
    expect(externalLinks.length).toBe(datosJson.fuentes.length);
    for (const lnk of externalLinks) {
      expect(lnk.href).toMatch(/^https?:\/\//);
      expect(lnk.target).toBe('_blank');
      expect(lnk.rel).toBe('noopener noreferrer');
    }

    // Catálogo external links sanitized
    await page.click('#tab-datos-catalogo');
    const catExtLinks = await page
      .locator('#tbl-datos tbody a[target="_blank"]')
      .evaluateAll((els) => els.map((a) => ({ href: a.getAttribute('href') || '', rel: a.getAttribute('rel') || '' })));
    expect(catExtLinks.length).toBeGreaterThan(0);
    for (const lnk of catExtLinks) {
      expect(lnk.href).toMatch(/^https?:\/\//);
      expect(lnk.rel).toBe('noopener noreferrer');
    }

    // Deep links ?tab=educacion and ?tab=catastral
    await page.goto(`${BASE_PATH}datos/?tab=educacion`, { waitUntil: 'networkidle' });
    await expect(page.locator('#tab-datos-educacion')).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(datosJson.educacion.length);
    await expect(page.locator('#datos-subtoggle')).toBeHidden();

    await page.goto(`${BASE_PATH}datos/?tab=catastral`, { waitUntil: 'networkidle' });
    await expect(page.locator('#tab-datos-catastral')).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#datos-catastral-note')).toBeVisible();
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(datosJson.catastral.length);

    // Territorio sub-toggle (9 <-> 23)
    await page.click('#tab-datos-territorio');
    await expect(page.locator('#datos-subtoggle')).toBeVisible();
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(datosJson.territorioMacro.length);
    await page.click('#datos-subtoggle button[data-sub="distritos"]');
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(datosJson.territorioDist.length);
    await page.click('#datos-subtoggle button[data-sub="macrodistritos"]');
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(datosJson.territorioMacro.length);

    // Filter-then-sort + single aria-sort invariant on Anuario
    await page.click('#tab-datos-anuario');
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(datosJson.anuario.length);
    await page.fill('#datos-filter', 'museo');
    const filteredVisible = await page.locator('#tbl-datos tbody tr:not([hidden])').count();
    expect(filteredVisible).toBeGreaterThan(0);
    expect(filteredVisible).toBeLessThan(datosJson.anuario.length);

    const firstTh = page.locator('#tbl-datos thead th').first();
    const firstBtn = firstTh.locator('button[command="--sort"]');
    expect(await firstTh.getAttribute('aria-sort')).toBeNull();

    await firstBtn.click();
    await expect(firstTh).toHaveAttribute('aria-sort', 'ascending');
    await expect(page.locator('#tbl-datos tbody tr:not([hidden])')).toHaveCount(filteredVisible);
    await expect(page.locator('#datos-sort-status')).toContainText(String(filteredVisible));

    await page.fill('#datos-filter', '');
    await expect(page.locator('#tbl-datos tbody tr:not([hidden])')).toHaveCount(datosJson.anuario.length);
    const firstRowAsc = await page.locator('#tbl-datos tbody tr').first().innerText();

    await firstBtn.click();
    await expect(firstTh).toHaveAttribute('aria-sort', 'descending');
    expect(await page.locator('#tbl-datos tbody tr').first().innerText()).not.toBe(firstRowAsc);

    const sixthTh = page.locator('#tbl-datos thead th').nth(5);
    await sixthTh.locator('button[command="--sort"]').click();
    await expect(sixthTh).toHaveAttribute('aria-sort', 'ascending');
    expect(await firstTh.getAttribute('aria-sort')).toBeNull();
    await expect(page.locator('#tbl-datos thead th[aria-sort]')).toHaveCount(1);
    await expect(page.locator('#tbl-datos thead th[aria-sort="none"]')).toHaveCount(0);

    // Verify ALL 14 offline CSV download links return HTTP 200, UTF-8 without BOM, LF-only, non-empty
    const csvLinks = await page.locator('.download-grid a[download]').evaluateAll((els) =>
      els.map((a) => a.getAttribute('href')),
    );
    expect(csvLinks.length).toBe(14);
    expect(csvLinks.length).toBe(datosJson.descargas.length);
    for (const href of csvLinks) {
      const resp = await page.request.get(href);
      expect(resp.status(), `CSV download HTTP 200 for ${href}`).toBe(200);
      const rawBuf = await resp.body();
      expect(
        rawBuf.length >= 3 && rawBuf[0] === 0xef && rawBuf[1] === 0xbb && rawBuf[2] === 0xbf,
        `CSV must not have UTF-8 BOM: ${href}`,
      ).toBe(false);
      expect(rawBuf.includes(0x0d), `CSV must use LF-only line endings (no CR): ${href}`).toBe(false);
      expect(rawBuf.toString('utf8').split('\n').length, `CSV non-empty for ${href}`).toBeGreaterThan(2);
    }

    guards.assertClean();
  });

  test('13. Pulido editorial: etiqueta ICA sin solape, selects alineados y JSON minificados (gamlp + catalogo)', async ({
    page,
  }) => {
    const guards = attachGuards(page);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(BASE_PATH, { waitUntil: 'networkidle' });

    const macroHeaderBox = await page.evaluate(() => {
      const sel = document.getElementById('resumen-macro-select');
      const head = sel?.closest('.card-head');
      const h2 = head?.querySelector('h2');
      if (!sel || !h2) return null;
      const sr = sel.getBoundingClientRect();
      const hr = h2.getBoundingClientRect();
      return { selectTop: sr.top, selectBottom: sr.bottom, h2Top: hr.top, h2Bottom: hr.bottom };
    });
    expect(macroHeaderBox).not.toBeNull();
    expect(Math.abs(macroHeaderBox.selectTop - macroHeaderBox.h2Top)).toBeLessThan(18);

    const aireClearance = await page.evaluate(() => {
      const svg = document.querySelector('#chart-resumen-aire > .observablehq svg[viewBox]');
      if (!svg) return null;
      const texts = [...svg.querySelectorAll('text')].map((el) => ({
        text: (el.textContent || '').trim(),
        rect: el.getBoundingClientRect(),
      }));
      const icaLabel = texts.find((t) => /ICA/.test(t.text));
      const numericTicks = texts
        .filter((t) => /^\d+$/.test(t.text) && Number(t.text) > 0)
        .sort((a, b) => a.rect.top - b.rect.top);
      const topTick = numericTicks[0];
      if (!icaLabel || !topTick) return null;
      const overlaps =
        icaLabel.rect.left < topTick.rect.right &&
        icaLabel.rect.right > topTick.rect.left &&
        icaLabel.rect.top < topTick.rect.bottom &&
        icaLabel.rect.bottom > topTick.rect.top;
      return { icaText: icaLabel.text, topTickText: topTick.text, overlaps };
    });
    expect(aireClearance).not.toBeNull();
    expect(aireClearance.overlaps).toBe(false);

    // Minified GAMLP & Catálogo SIT JSON slices (single-line JSON)
    for (const [relPath, maxBytes] of [
      ['data/gamlp/cat-1.json', 1_700_000],
      ['data/catalogo/cap-1.json', 100_000],
    ]) {
      const resp = await page.request.get(`${BASE_PATH}${relPath}`);
      expect(resp.status(), `HTTP 200 on ${relPath}`).toBe(200);
      const text = await resp.text();
      expect(text.trim().split('\n').length, `${relPath} must be minified single-line`).toBe(1);
      expect(Buffer.byteLength(text, 'utf8'), `${relPath} byte budget`).toBeLessThan(maxBytes);
    }

    guards.assertClean();
  });
});
