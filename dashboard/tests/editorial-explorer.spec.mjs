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

    // Edge cases (GAP-4): whitespace query, zero-results state, XSS payload & regex metacharacters
    await page.keyboard.press('Control+k');
    await expect(dialog).toBeVisible();
    await page.fill('#search-dialog-input', '   ');
    await expect(results.first()).toBeVisible();

    await page.fill('#search-dialog-input', 'zzzzxyznomatch123');
    await expect(results).toHaveCount(0);

    await page.fill('#search-dialog-input', '<img src=x onerror="window.__xss=1">');
    await expect(results).toHaveCount(0);
    expect(await page.evaluate(() => ({ xss: window.__xss ?? null, imgs: document.querySelectorAll('#search-dialog-results img').length }))).toEqual({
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
    const firstResult = page.locator('#search-dialog-results a.search-result-link').first();
    await expect(firstResult).toBeVisible();
    await Promise.all([
      page.waitForURL(new RegExp(`${BASE_PATH.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}territorio/`)),
      page.keyboard.press('Enter'),
    ]);
    expect(page.url()).toContain(`${BASE_PATH}territorio/`);

    guards.assertClean();
  });

  test('9. /indicadores/: catastro, tasas/O3 sin sumar, ámbito mixto 2.02.01, PIB 2.07.01, barra negativa Censo -0,1% y Contexto', async ({
    page,
  }) => {
    const guards = attachGuards(page);
    await page.goto(`${BASE_PATH}indicadores/`, { waitUntil: 'networkidle' });

    // Regression (BUG-1 / GAP-5): rapid category switching Cat 9 -> Cat 4 (delayed 550ms) -> Cat 2
    // must never flash stale Cat 4 metadata or catastral guard once Cat 2 is selected.
    let delayedCat4Hits = 0;
    const cat4RouteHandler = async (route) => {
      delayedCat4Hits += 1;
      await new Promise((r) => setTimeout(r, 550));
      await route.continue();
    };
    await page.route('**/data/gamlp/cat-4.json', cat4RouteHandler);

    await page.selectOption('#ind-gamlp-cat', '9');
    await expect(page.locator('#ind-gamlp-code')).toContainText('Tabla 3.01.01.');

    await page.evaluate(() => {
      window.__staleCat4Mutations = [];
      const codeNode = document.getElementById('ind-gamlp-code');
      const guardNode = document.getElementById('ind-gamlp-guard');
      const catNode = document.getElementById('ind-gamlp-cat');
      const recordIfStale = () => {
        const codeTxt = codeNode?.textContent || '';
        const guardTxt = guardNode?.textContent || '';
        const guardVisible = guardNode ? !guardNode.hidden : false;
        if (
          catNode?.value === '2' &&
          (codeTxt.includes('3.03.01.01.') || guardVisible || guardTxt.includes('Aviso catastral'))
        ) {
          window.__staleCat4Mutations.push({ codeTxt, guardTxt, guardVisible });
        }
      };
      const obs = new MutationObserver(recordIfStale);
      if (codeNode) obs.observe(codeNode, { childList: true, characterData: true, subtree: true });
      if (guardNode) {
        obs.observe(guardNode, {
          attributes: true,
          attributeFilter: ['hidden'],
          childList: true,
          characterData: true,
          subtree: true,
        });
      }
      window.__cat4RaceObserver = obs;
    });

    const cat4RespPromise = page.waitForResponse((res) => res.url().includes('/data/gamlp/cat-4.json'));
    await page.selectOption('#ind-gamlp-cat', '4');
    await page.waitForTimeout(40);
    await page.selectOption('#ind-gamlp-cat', '2');

    await cat4RespPromise;
    await expect(page.locator('#ind-gamlp-code')).toContainText('Tabla 3.03.01.06.');
    await expect(page.locator('#chart-ind-gamlp > .observablehq svg')).toBeVisible();
    await page.waitForTimeout(100);

    const raceResult = await page.evaluate(() => {
      window.__cat4RaceObserver?.disconnect();
      delete window.__cat4RaceObserver;
      const guardNode = document.getElementById('ind-gamlp-guard');
      const stale = window.__staleCat4Mutations || [];
      delete window.__staleCat4Mutations;
      return {
        stale,
        guardHidden: guardNode?.hidden ?? null,
        guardText: guardNode?.textContent ?? null,
      };
    });
    await page.unroute('**/data/gamlp/cat-4.json', cat4RouteHandler);

    expect(delayedCat4Hits).toBe(1);
    expect(raceResult.stale).toEqual([]);
    expect(raceResult.guardHidden).toBe(true);
    expect(raceResult.guardText).toBe('');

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
    await expect(page.locator('#chart-ind-fed > .observablehq svg[viewBox]')).toBeVisible();
    await assertZeroPlotWarnings(page, 'Indicadores Federados');
    await assertCleanCopyAndSingleWord(page, 'Indicadores Federados');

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
    // 1. SERECÍ mortality: 2010 must show 6.486 (NOT 2x double-counted 12.949)
    await page.selectOption('#ind-fed-tema', 'Salud');
    await page.selectOption('#ind-fed-fuente', 'Mortalidad Municipal (SERECÍ / SNIS)');
    await page.selectOption('#ind-fed-indicador', 'Defunciones registradas (SERECÍ)');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents();
      const joined = titles.join(' | ');
      expect(joined).toContain('Total (2010): 6.486');
      expect(joined).not.toContain('12.949');
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores SERECÍ');

    // 2. COVID-19 mortality: 2021 must show 1.686 (NOT 3.368)
    await page.selectOption('#ind-fed-indicador', 'Defunciones asociadas a COVID-19');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents();
      const joined = titles.join(' | ');
      expect(joined).toContain('Total (2021): 1.686');
      expect(joined).not.toContain('3.368');
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores COVID-19');

    // 3. OBSC La Paz crime: separate Municipal vs Departamental lines (never summed 11.924) + mixed badge
    await page.selectOption('#ind-fed-tema', 'Seguridad');
    await page.selectOption('#ind-fed-fuente', 'Observatorio Boliviano de Seguridad Ciudadana');
    await page.selectOption(
      '#ind-fed-indicador',
      'LA PAZ: DENUNCIAS DE VIOLENCIA FAMILIAR(1), POR AÑO, SEGÚN MUNICIPIO, 2019 – 2025(p)',
    );
    await expect(page.locator('#ind-fed-badge')).toContainText('Municipal · Contexto departamental');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents();
      const joined = titles.join(' | ');
      expect(joined).toContain('Municipio de La Paz (2019): 4.007');
      expect(joined).toContain('Departamento de La Paz (2019): 7.917');
      expect(joined).not.toContain('11.924');
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores OBSC La Paz');

    // 4. OBSC Bolivia rate: single canonical unit (Por 100 mil habitantes), never summing Por 100 Km2 + Por 100 mil hab
    await page.selectOption(
      '#ind-fed-indicador',
      'BOLIVIA: TASA DE DENUNCIAS DE VIOLENCIA FAMILIAR, POR AÑO, SEGÚN MUNICIPIOS CAPITALES DE DEPARTAMENTO Y EL ALTO, 2019 – 2025(p)',
    );
    await expect(page.locator('#ind-fed-unit')).toContainText('Por 100 mil habitantes');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents();
      const joined = titles.join(' | ');
      expect(joined).toContain('Por 100 mil habitantes');
      expect(joined).not.toContain('Por 100 Km2');
      expect(joined).not.toContain('631,3');
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores OBSC Bolivia');

    // 5. ASFI Cartera de créditos: distinct sector lines (never averaged to 461,1)
    await page.selectOption('#ind-fed-tema', 'Economía');
    await page.selectOption('#ind-fed-fuente', 'Cartera de Créditos Municipal (ASFI)');
    await page.selectOption('#ind-fed-indicador', 'Cartera de créditos por sector económico');
    await expect(async () => {
      const titles = await page.locator('#chart-ind-fed > .observablehq svg title').allTextContents();
      const joined = titles.join(' | ');
      expect(joined).toContain('Comercio');
      expect(joined).toContain('Productivo');
      expect(joined).toContain('Servicios');
      expect(joined).not.toContain('461,1');
    }).toPass();
    await assertZeroPlotWarnings(page, 'Indicadores ASFI');

    // 6. INE Canasta: preserves real product names (not anonymous "UNIDAD(es) · 1")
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
    await assertZeroPlotWarnings(page, 'Indicadores INE Canasta');

    // Switch to Contexto tab and verify explicit departmental & national badges + ALL selector options
    await page.click('#tab-ind-contexto');
    await expect(page.locator('#panel-ind-contexto')).toBeVisible();
    await expect(page.locator('#panel-ind-contexto')).toContainText('Contexto departamental');
    await expect(page.locator('#panel-ind-contexto')).toContainText('Contexto nacional');
    await expect(page.locator('#chart-ind-ctx-dept > .observablehq svg[viewBox]')).toBeVisible();
    await expect(page.locator('#chart-ind-ctx-nac > .observablehq svg[viewBox]')).toBeVisible();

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

    // Regression (GAP-2): rural Zongo singular wording, direct CTA click switching zoom to municipio, and top button toggle
    await page.selectOption('#territorio-metric', 'desayunoEscolar2024');
    await page.click('#tbl-territorio tbody tr[data-unit-id="9"]');
    await expect(detailAside).toContainText('Zongo');
    await expect(detailAside).toContainText('1 distrito municipal');
    await expect(detailAside).not.toContainText('1 distritos municipales');
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(1);

    // Click #detail-switch-municipio directly -> switches zoom to municipio & removes CTA
    await page.locator('#detail-switch-municipio').click();
    await expect(page.locator('#territorio-zoom-group button[data-zoom="municipio"]')).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(0);

    // Back to Urbano restores CTA on Zongo
    await page.click('#territorio-zoom-group button[data-zoom="urbano"]');
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(1);

    // Click an air quality station -> detail updates AND Observable Inspector air chart reacts cleanly
    await stations.first().click();
    await expect(detailAside).toContainText('Estación');
    await expect(page.locator('#chart-territorio-aire > .observablehq svg[viewBox]')).toBeVisible();
    await expect(page.locator('.observablehq--inspect:visible')).toHaveCount(0);

    // Re-select Zongo (with macro-only metric desayunoEscolar2024 active), then switch to Distritos:
    // verify detail resets to municipal default (NOT stale Zongo), metric auto-resets to poblacionProyectada, and 23 rows render
    await page.click('#tbl-territorio tbody tr[data-unit-id="9"]');
    await expect(detailAside).toContainText('Zongo');
    await page.click('#tab-distritos');
    await expect(units).toHaveCount(23);
    await expect(page.locator('#tbl-territorio tbody tr')).toHaveCount(23);
    await expect(page.locator('#detail-switch-municipio')).toHaveCount(0);
    await expect(page.locator('#detail-name')).toHaveText('Municipio de Nuestra Señora de La Paz');
    expect(await detailAside.getAttribute('data-selected-unit-id')).toBeNull();
    await expect(page.locator('#territorio-metric')).toHaveValue('poblacionProyectada');

    // Keyboard row selection & column sorting on #tbl-territorio (GAP-2)
    const rowBtns = page.locator('#tbl-territorio tbody tr button.table-row-select-btn');
    await expect(rowBtns).toHaveCount(23);
    const firstRowBtn = rowBtns.first();
    const firstRowLabel = (await firstRowBtn.innerText()).trim();
    await firstRowBtn.focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#detail-name')).toHaveText(firstRowLabel);

    const terrSortTh = page.locator('#tbl-territorio thead th').first();
    const terrRowBeforeSort = await page.locator('#tbl-territorio tbody tr').first().innerText();
    await terrSortTh.locator('button[command="--sort"]').click();
    await expect(terrSortTh).toHaveAttribute('aria-sort', 'ascending');
    const terrRowAfterSort = await page.locator('#tbl-territorio tbody tr').first().innerText();
    expect(terrRowAfterSort).not.toBe(terrRowBeforeSort);
    await expect(page.locator('#territorio-sort-status')).not.toBeEmpty();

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

    // Verify 32 sources on Fuentes tab including Referencia externa with 0 registros + link security (GAP-3)
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(32);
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
    expect(externalLinks.length).toBe(32);
    for (const lnk of externalLinks) {
      expect(lnk.href).toMatch(/^https:\/\//);
      expect(lnk.target).toBe('_blank');
      expect(lnk.rel).toBe('noopener noreferrer');
    }

    // Exercise Territorio sub-toggle (Macrodistritos 9 <-> Distritos 23) (GAP-3)
    await page.click('#tab-datos-territorio');
    await expect(page.locator('#datos-subtoggle')).toBeVisible();
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(9);
    await page.click('#datos-subtoggle button[data-sub="distritos"]');
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(23);
    await page.click('#datos-subtoggle button[data-sub="macrodistritos"]');
    await expect(page.locator('#tbl-datos tbody tr')).toHaveCount(9);

    // Switch back to Anuario to test filter-then-sort, multi-column aria-sort, and CSV encoding (GAP-3)
    await page.click('#tab-datos-anuario');
    const totalRows = await page.locator('#tbl-datos tbody tr').count();
    expect(totalRows).toBe(60);

    // Filter rows (accent-insensitive), then sort WHILE filter is active (tbody.moveBefore preserves hidden state)
    await page.fill('#datos-filter', 'museo');
    const filteredVisible = await page.locator('#tbl-datos tbody tr:not([hidden])').count();
    expect(filteredVisible).toBeGreaterThan(0);
    expect(filteredVisible).toBeLessThan(totalRows);

    const firstTh = page.locator('#tbl-datos thead th').first();
    const firstBtn = firstTh.locator('button[command="--sort"]');
    expect(await firstTh.getAttribute('aria-sort')).toBeNull();

    await firstBtn.click();
    await expect(firstTh).toHaveAttribute('aria-sort', 'ascending');
    await expect(page.locator('#tbl-datos tbody tr:not([hidden])')).toHaveCount(filteredVisible);
    await expect(page.locator('#datos-sort-status')).toContainText(String(filteredVisible));

    // Clear filter -> all 60 sorted rows restore
    await page.fill('#datos-filter', '');
    await expect(page.locator('#tbl-datos tbody tr:not([hidden])')).toHaveCount(60);
    const firstRowAsc = await page.locator('#tbl-datos tbody tr').first().innerText();

    // Second click -> descending + DOM order flips
    await firstBtn.click();
    await expect(firstTh).toHaveAttribute('aria-sort', 'descending');
    const firstRowDesc = await page.locator('#tbl-datos tbody tr').first().innerText();
    expect(firstRowDesc).not.toBe(firstRowAsc);

    // Switch sort column to col 5 ("Registros") -> single aria-sort invariant
    const sixthTh = page.locator('#tbl-datos thead th').nth(5);
    await sixthTh.locator('button[command="--sort"]').click();
    await expect(sixthTh).toHaveAttribute('aria-sort', 'ascending');
    expect(await firstTh.getAttribute('aria-sort')).toBeNull();
    await expect(page.locator('#tbl-datos thead th[aria-sort]')).toHaveCount(1);
    await expect(page.locator('#tbl-datos thead th[aria-sort="none"]')).toHaveCount(0);

    // Verify ALL 8 offline CSV download links return HTTP 200, UTF-8 without BOM, LF-only, non-empty
    const csvLinks = await page.locator('.download-grid a[download]').evaluateAll((els) =>
      els.map((a) => a.getAttribute('href')),
    );
    expect(csvLinks.length).toBe(8);
    for (const href of csvLinks) {
      const resp = await page.request.get(href);
      expect(resp.status(), `CSV download HTTP 200 for ${href}`).toBe(200);
      const rawBuf = await resp.body();
      expect(
        rawBuf.length >= 3 && rawBuf[0] === 0xef && rawBuf[1] === 0xbb && rawBuf[2] === 0xbf,
        `CSV must not have UTF-8 BOM: ${href}`,
      ).toBe(false);
      expect(rawBuf.includes(0x0d), `CSV must use LF-only line endings (no CR): ${href}`).toBe(false);
      const body = rawBuf.toString('utf8');
      expect(body.split('\n').length, `CSV non-empty for ${href}`).toBeGreaterThan(2);
    }

    guards.assertClean();
  });

  test('12. Pulido editorial: etiqueta ICA sin solape, selects alineados, años sin punto de miles, toggle oculto y JSON minificado', async ({
    page,
  }) => {
    const guards = attachGuards(page);

    // 1. Resumen: Macrodistritos <select> sits inline with h2 on desktop 1440px, and Aire ↑ ICA does not overlap top tick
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

    // 2. Datos: #datos-subtoggle hidden on non-Territorio tabs, visible on Territorio; years formatted without dot separators
    await page.goto(`${BASE_PATH}datos/`, { waitUntil: 'networkidle' });
    await expect(page.locator('#datos-subtoggle')).toBeHidden();
    const firstAnuarioRow = await page.locator('#tbl-datos tbody tr').first().locator('td').allInnerTexts();
    expect(firstAnuarioRow[3]).toMatch(/^\d{4}$/);
    expect(firstAnuarioRow[4]).toMatch(/^\d{4}$/);
    expect(firstAnuarioRow[3]).not.toContain('.');
    expect(firstAnuarioRow[4]).not.toContain('.');

    await page.click('#tab-datos-aire');
    await expect(page.locator('#datos-subtoggle')).toBeHidden();
    const firstAireYear = await page.locator('#tbl-datos tbody tr').first().locator('td').nth(1).innerText();
    expect(firstAireYear.trim()).toMatch(/^\d{4}$/);

    await page.click('#tab-datos-territorio');
    await expect(page.locator('#datos-subtoggle')).toBeVisible();

    await page.click('#tab-datos-fuentes');
    await expect(page.locator('#datos-subtoggle')).toBeHidden();

    // 3. Minified GAMLP category JSON slice (single-line JSON, significantly smaller than pretty-printed)
    const cat1Resp = await page.request.get(`${BASE_PATH}data/gamlp/cat-1.json`);
    expect(cat1Resp.status()).toBe(200);
    const cat1Text = await cat1Resp.text();
    expect(cat1Text.trim().split('\n').length).toBe(1);
    expect(Buffer.byteLength(cat1Text, 'utf8')).toBeLessThan(1_700_000);

    guards.assertClean();
  });
});
