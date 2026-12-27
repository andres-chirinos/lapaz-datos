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

      // Genuine Observable Inspector charts mount cleanly with 0 .observablehq--inspect leaks
      await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);

      if (route.title === 'Resumen') {
        // Verify dynamic KPI parity against synced meta.json & resumen.json (zero hardcoded magic literals)
        const [metaResp, resumenResp] = await Promise.all([
          page.request.get(`${BASE_PATH}data/meta.json`),
          page.request.get(`${BASE_PATH}data/resumen.json`),
        ]);
        expect(metaResp.status()).toBe(200);
        expect(resumenResp.status()).toBe(200);
        const metaJson = await metaResp.json();
        const resumenJson = await resumenResp.json();
        const esFmt = new Intl.NumberFormat('es-BO', { maximumFractionDigits: 0 });

        expect(resumenJson.kpis[0].value).toBe(esFmt.format(Math.round(metaJson.totales.poblacionCenso2024)));
        expect(resumenJson.kpis[1].value).toBe(`${esFmt.format(Math.round(metaJson.totales.superficieHa))} ha`);
        expect(resumenJson.kpis[2].value).toBe(esFmt.format(metaJson.totales.seriesGamlp));
        expect(resumenJson.kpis[3].value).toBe(esFmt.format(metaJson.totales.observacionesAire));
        await expect(page.locator('.kpi-item .kpi-value')).toHaveText(resumenJson.kpis.map((k) => k.value));

        // Verify all 4 Resumen charts mount via Observable Inspector & react in-place via main.redefine
        await expect(page.locator('.chart-host > .observablehq svg[viewBox]')).toHaveCount(4);
        await page.selectOption('#resumen-evo-select', 'snis');
        await expect(page.locator('#chart-resumen-evolucion > .observablehq')).toHaveCount(1);
        await expect(page.locator('#chart-resumen-evolucion > .observablehq svg[viewBox]')).toBeVisible();
        await page.selectOption('#resumen-macro-select', 'empresas');
        await expect(page.locator('#chart-resumen-macro > .observablehq')).toHaveCount(1);
        await expect(page.locator('#chart-resumen-macro > .observablehq svg[viewBox]')).toBeVisible();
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

  test('9. /indicadores/: catastro, tasas/O3 sin sumar, ámbito mixto 2.02.01, PIB 2.07.01, barra negativa Censo -0,1% y Contexto', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    await page.goto(`${BASE_PATH}indicadores/`, { waitUntil: 'networkidle' });

    // Switch to Category 4 (Catastro) and verify catastral series & guard callout
    await page.selectOption('#ind-gamlp-cat', '4');
    await page.selectOption('#ind-gamlp-serie', '3.03.01.01.01');
    await expect(page.locator('#ind-gamlp-guard')).toBeVisible();
    await expect(page.locator('#ind-gamlp-guard')).toContainText('42 distritos catastrales');
    await expect(page.locator('#chart-ind-gamlp > .observablehq svg')).toBeVisible();
    await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);
    await assertZeroPlotWarnings(page, 'Indicadores Anuario Catastro');
    await assertCleanCopyAndSingleWord(page, 'Indicadores Anuario');

    // Regression: 2.02.03 (%) breakdown values must be averaged (<= 100%, never 400.1%)
    await page.selectOption('#ind-gamlp-cat', '1');
    await page.selectOption('#ind-gamlp-serie', '2.02.03');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-gamlp-breakdown > .observablehq svg title').allTextContents();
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
    await assertZeroPlotWarnings(page, 'Indicadores 2.02.03');

    // Regression: 3.01.01.03.01 (O3 µgO3/m³) concentrations must be averaged (<= 50, never 115)
    await page.selectOption('#ind-gamlp-cat', '8');
    await page.selectOption('#ind-gamlp-serie', '3.01.01.03.01');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-gamlp-breakdown > .observablehq svg title').allTextContents();
      expect(titles.length).toBeGreaterThanOrEqual(2);
      expect(titles.some((t) => /µgO3/.test(t))).toBe(true);
      for (const txt of titles) {
        const m = /:\s*([\d.,]+)\s*µgO3/.exec(txt);
        if (m) {
          const val = Number(m[1].replace(/\./g, '').replace(',', '.'));
          expect(val, `3.01.01.03.01 mean O3 must be <= 50 (got "${txt}")`).toBeLessThanOrEqual(50);
        }
      }
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores 3.01.01.03.01');

    // Regression: 2.02.01 mixed municipal + national poverty lines separated with national guard & 6 un-summed bars
    await page.selectOption('#ind-gamlp-cat', '1');
    await page.selectOption('#ind-gamlp-serie', '2.02.01');
    await expect(page.locator('#ind-gamlp-guard')).toBeVisible();
    await expect(page.locator('#ind-gamlp-guard')).toContainText('Contexto nacional');
    await expect(page.locator('#ind-gamlp-badge')).toContainText('Contexto nacional');
    await expect(async () => {
      const facts20201 = await page.locator('#ind-gamlp-facts').innerText();
      expect(facts20201).not.toContain('684,7');
      expect(facts20201).toContain('1.092');
    }).toPass();
    await expect(page.locator('#chart-ind-gamlp > .observablehq svg[viewBox]')).toBeVisible();
    await expect(async () => {
      const titles = await page.locator('#chart-ind-gamlp-breakdown > .observablehq svg title').allTextContents();
      expect(titles.length).toBe(6);
      for (const txt of titles) {
        const m = /:\s*([\d.,]+)\s*Bs/.exec(txt);
        if (m) {
          const val = Number(m[1].replace(/\./g, '').replace(',', '.'));
          expect(val, `2.02.01 bar must not sum poverty+extreme (got "${txt}")`).toBeLessThanOrEqual(1200);
        }
      }
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores 2.02.01');

    // Regression: 2.07.01 departamental PIB renders top 10 economic sectors in breakdown SVG
    await page.selectOption('#ind-gamlp-serie', '2.07.01');
    await expect(page.locator('#ind-gamlp-guard')).toBeVisible();
    await expect(page.locator('#ind-gamlp-guard')).toContainText('Contexto departamental');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-gamlp-breakdown > .observablehq svg title').allTextContents();
      expect(titles.length).toBe(10);
      expect(titles.join(' | ')).toContain('Comercio');
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores 2.07.01');

    // Switch to Federados tab and verify Economía + negative bar Censo 2024 (-0,1 %)
    await page.click('#tab-ind-federados');
    await expect(page.locator('#panel-ind-federados')).toBeVisible();
    await page.selectOption('#ind-fed-tema', 'Economía');
    await expect(page.locator('#chart-ind-fed > .observablehq svg')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Federados');
    await assertCleanCopyAndSingleWord(page, 'Indicadores Federados');

    await page.selectOption('#ind-fed-tema', 'Demografía');
    await page.selectOption('#ind-fed-fuente', 'Censo de Población y Vivienda 2024 (INE)');
    await page.selectOption('#ind-fed-indicador', 'Tasa anual de crecimiento intercensal 2012–2024');
    await expect(async () => {
      const negMetrics = await page.evaluate(() => {
        const svg = document.querySelector('#chart-ind-fed > .observablehq svg');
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

    // Switch to Contexto tab and verify explicit departmental & national badges + Observable Inspector SVGs
    await page.click('#tab-ind-contexto');
    await expect(page.locator('#panel-ind-contexto')).toBeVisible();
    await expect(page.locator('#panel-ind-contexto')).toContainText('Contexto departamental');
    await expect(page.locator('#panel-ind-contexto')).toContainText('Contexto nacional');
    await expect(page.locator('#chart-ind-ctx-dept > .observablehq svg[viewBox]')).toBeVisible();
    await expect(page.locator('#chart-ind-ctx-nac > .observablehq svg[viewBox]')).toBeVisible();
    await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);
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

    // Regression: in Municipio zoom, decorative translucent station halo must NOT intercept clicks on Sur,
    // all 3 scaled air quality monitoring stations remain clickable without force, and enabling
    // non-interactive civic infrastructure markers must NOT intercept clicks on San Antonio.
    const detailAside = page.locator('#territorio-detail');
    await page.locator('path.map-unit[data-unit-name="Sur"]').click();
    await expect(detailAside).toContainText('Sur');
    await expect(detailAside).toContainText('4.784,77 ha');

    for (const stationName of ['Garaje Municipal', 'Hospital Los Pinos', 'La Paz (SIARH)']) {
      await page
        .locator(`.territorio-map-svg g.map-station[data-station-name="${stationName}"]`)
        .click();
      await expect(detailAside).toContainText('Estación');
      await expect(detailAside).toContainText(stationName);
    }

    // Toggle Civic Infrastructure (29 points) and verify San Antonio remains clickable in Municipio zoom
    await page.check('#toggle-infra');
    await expect(page.locator('.territorio-map-svg g.map-infra-layer')).toHaveAttribute(
      'pointer-events',
      'none',
    );
    await expect(page.locator('.territorio-map-svg g.map-infra-point')).toHaveCount(29);
    await page.locator('path.map-unit[data-unit-name="San Antonio"]').click();
    await expect(detailAside).toContainText('San Antonio');

    // Back to Urbano (keeping Civic Infrastructure enabled)
    await page.click('#territorio-zoom-group button[data-zoom="urbano"]');
    await expect(units).toHaveCount(9);
    await expect(page.locator('.territorio-map-svg g.map-infra-point')).toHaveCount(29);

    // Switch metric to Precio mediano (USD/m²) exercising Sin dato on Zongo
    await page.selectOption('#territorio-metric', 'precioM2Usd');
    await expect(page.locator('#territorio-map-legend')).toContainText('Sin dato');

    // Pointer click on Sur (cod_macro=5) -> detail aside (outside svg/table) updates
    const surPath = page.locator('path.map-unit[data-unit-name="Sur"]');
    await surPath.click();
    await expect(detailAside).toContainText('Sur');
    await expect(detailAside).toContainText('4.784,77 ha');

    // Independent keyboard Enter on Cotahuma -> detail aside updates & focus stays on Cotahuma path
    const cotahumaPath = page.locator('path.map-unit[data-unit-name="Cotahuma"]');
    await cotahumaPath.focus();
    await page.keyboard.press('Enter');
    await expect(detailAside).toContainText('Cotahuma');
    await expect(page.locator('path.map-unit[data-unit-name="Cotahuma"]')).toBeFocused();

    // Independent keyboard Space on Centro -> detail aside updates & focus stays on Centro path
    const centroPath = page.locator('path.map-unit[data-unit-name="Centro"]');
    await centroPath.focus();
    await page.keyboard.press('Space');
    await expect(detailAside).toContainText('Centro');
    await expect(page.locator('path.map-unit[data-unit-name="Centro"]')).toBeFocused();

    // Regression: rural Zongo zoom CTA disappears when clicking top Municipio button and reappears on Urbano
    await page.click('#tbl-territorio tbody tr[data-unit-id="9"]');
    await expect(detailAside).toContainText('Zongo');
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(1);
    await page.click('#territorio-zoom-group button[data-zoom="municipio"]');
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(0);
    await page.click('#territorio-zoom-group button[data-zoom="urbano"]');
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(1);

    // Click an air quality station -> detail updates AND Observable Inspector air chart reacts cleanly
    await stations.first().click();
    await expect(detailAside).toContainText('Estación');
    await expect(page.locator('#chart-territorio-aire > .observablehq svg[viewBox]')).toBeVisible();
    await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);

    // Switch to Distritos tab -> exact 23 polygons & stale CTA cleared
    await page.click('#tab-distritos');
    await expect(units).toHaveCount(23);
    await expect(page.locator('#tbl-territorio tbody tr')).toHaveCount(23);
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(0);

    // Regression: with Civic Infrastructure enabled in Distritos + Urbano, Distrito 1 & Distrito 3 click cleanly
    await expect(page.locator('.territorio-map-svg g.map-infra-point')).toHaveCount(29);
    await page.locator('path.map-unit[data-unit-name="Distrito 1"]').click();
    await expect(detailAside).toContainText('Distrito 1');
    await page.locator('path.map-unit[data-unit-name="Distrito 3"]').click();
    await expect(detailAside).toContainText('Distrito 3');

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
