/**
 * Vista 2 — Indicadores (Anuario GAMLP 60 series + 21 fuentes federadas + Contexto).
 * Todos los gráficos de Observable Plot declaran escalas y dominios explícitos (0 advertencias).
 */

import { Plot, PALETTE, PLOT_STYLE, fetchJson, mountReactivePlot, truncateLabel } from './runtime.js';
import { escapeHtml, fmtCompact, fmtDec, fmtInt, fmtNumberSmart, initTabBar } from '../lib/ui.js';

const BADGE_CLASSES = {
  municipal: 'scope-badge--municipal',
  macrodistrito: 'scope-badge--macrodistrito',
  'distrito-municipal': 'scope-badge--distrito-municipal',
  'distrito-catastral': 'scope-badge--distrito-catastral',
  estacion: 'scope-badge--estacion',
  departamental: 'scope-badge--departamental',
  nacional: 'scope-badge--nacional',
};

function setBadge(el, nivelTipo, nivelLabel) {
  if (!el) return;
  el.className = `scope-badge ${BADGE_CLASSES[nivelTipo] || 'scope-badge--municipal'}`;
  el.textContent = nivelLabel || 'Municipal';
}

async function initIndicadores() {
  const tabList = document.getElementById('indicadores-tabs');
  if (!tabList) return;

  const data = await fetchJson('data/indicadores.json');
  const catCache = new Map();

  const loadCategoryObs = async (catId) => {
    if (catCache.has(catId)) return catCache.get(catId);
    const slice = await fetchJson(`data/gamlp/cat-${catId}.json`);
    catCache.set(catId, slice.observaciones || []);
    return catCache.get(catId);
  };

  // --- Panel switching ---
  const panels = {
    anuario: document.getElementById('panel-ind-anuario'),
    federados: document.getElementById('panel-ind-federados'),
    contexto: document.getElementById('panel-ind-contexto'),
  };

  let contextRendered = false;
  const tabCtrl = initTabBar(tabList, (activeTab) => {
    const target = activeTab.dataset.panel;
    for (const [k, el] of Object.entries(panels)) {
      if (el) el.hidden = k !== target;
    }
    if (target === 'federados') renderFedChart();
    if (target === 'contexto' && !contextRendered) {
      contextRendered = true;
      renderContextDept();
      renderContextNac();
    }
  });

  // =========================================================================
  // PANEL 1: ANUARIO GAMLP (9 categorías, 60 series)
  // =========================================================================
  const catSelect = document.getElementById('ind-gamlp-cat');
  const serieSelect = document.getElementById('ind-gamlp-serie');
  const guardBox = document.getElementById('ind-gamlp-guard');
  const badgeEl = document.getElementById('ind-gamlp-badge');
  const codeEl = document.getElementById('ind-gamlp-code');
  const titleEl = document.getElementById('ind-gamlp-title');
  const sourceEl = document.getElementById('ind-gamlp-source');
  const spanEl = document.getElementById('ind-gamlp-span');
  const factsEl = document.getElementById('ind-gamlp-facts');
  const breakSubEl = document.getElementById('ind-gamlp-breakdown-sub');
  const chartHost = document.getElementById('chart-ind-gamlp');
  const breakHost = document.getElementById('chart-ind-gamlp-breakdown');

  let disposeGamlp = () => {};
  let disposeGamlpBreak = () => {};

  if (catSelect) {
    catSelect.innerHTML = data.categoriasGamlp
      .map((c) => `<option value="${c.id}">${c.id}. ${escapeHtml(c.nombre)} (${c.cantidadSeries} series)</option>`)
      .join('');
  }

  const populateSeriesForCat = (catId, preferredCode = null) => {
    const list = data.seriesGamlp.filter((s) => s.categoriaId === Number(catId));
    if (serieSelect) {
      serieSelect.innerHTML = list
        .map(
          (s) =>
            `<option value="${escapeHtml(s.codigoTabla)}">${escapeHtml(s.codigoTabla)} · ${escapeHtml(s.titulo)} (${s.anioMin}–${s.anioMax})</option>`,
        )
        .join('');
      if (preferredCode && list.some((s) => s.codigoTabla === preferredCode)) {
        serieSelect.value = preferredCode;
      }
    }
  };

  const renderGamlpSeries = async () => {
    const code = serieSelect?.value;
    const meta = data.seriesGamlp.find((s) => s.codigoTabla === code) || data.seriesGamlp[0];
    if (!meta) return;

    setBadge(badgeEl, meta.nivelTipo, meta.nivelLabel);
    if (codeEl) codeEl.textContent = `Tabla ${meta.codigoTabla}`;
    if (titleEl) titleEl.textContent = meta.titulo;
    if (sourceEl) sourceEl.textContent = `Fuente: ${meta.fuenteNombre}`;
    if (spanEl) spanEl.textContent = `Cobertura: ${meta.anioMin}–${meta.anioMax} · Unidad: ${meta.unidad}`;

    if (guardBox) {
      if (meta.esCatastral) {
        guardBox.hidden = false;
        guardBox.textContent =
          'Aviso catastral: esta serie emplea los 42 distritos catastrales del GAMLP y no se cruza espacialmente con los 23 distritos municipales.';
      } else if (meta.esDepartamental) {
        guardBox.hidden = false;
        guardBox.textContent =
          'Contexto departamental: esta serie oficial del Anuario corresponde al departamento de La Paz y se presenta separada de los totales municipales.';
      } else {
        guardBox.hidden = true;
      }
    }

    const summary = data.gamlpSeriesResumen[meta.codigoTabla];
    const annual = (summary?.serie || []).filter(
      (d) => Number.isFinite(Number(d.anio)) && Number.isFinite(Number(d.valor)),
    );

    disposeGamlp();
    disposeGamlp = mountReactivePlot(chartHost, (width) => {
      const compact = width < 460;
      if (annual.length >= 2) {
        const years = annual.map((d) => d.anio);
        const minV = Math.min(0, ...annual.map((d) => d.valor));
        const maxV = Math.max(...annual.map((d) => d.valor), 1) * 1.12;
        return Plot.plot({
          width,
          height: compact ? 250 : 300,
          marginLeft: compact ? 52 : 64,
          marginRight: 18,
          marginTop: 14,
          marginBottom: 34,
          style: PLOT_STYLE,
          x: {
            type: 'linear',
            domain: [Math.min(...years), Math.max(...years)],
            ticks: Math.min(annual.length, compact ? 5 : 8),
            tickFormat: (d) => String(Math.round(d)),
            label: null,
          },
          y: {
            type: 'linear',
            domain: [minV, maxV],
            grid: true,
            label: null,
            tickFormat: fmtCompact,
          },
          marks: [
            Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
            Plot.areaY(annual, { x: 'anio', y: 'valor', fill: PALETTE.navy, fillOpacity: 0.1 }),
            Plot.lineY(annual, { x: 'anio', y: 'valor', stroke: PALETTE.navy, strokeWidth: 2 }),
            Plot.dot(annual, {
              x: 'anio',
              y: 'valor',
              r: 3.2,
              fill: PALETTE.navy,
              stroke: PALETTE.surface,
              strokeWidth: 1,
              title: (d) => `${d.anio} (${d.estadoAnio}): ${fmtNumberSmart(d.valor)} ${meta.unidad}`,
            }),
          ],
        });
      }
      const single = annual.map((d) => ({ etiqueta: String(d.anio), valor: d.valor }));
      const maxV = Math.max(...single.map((d) => d.valor), 1) * 1.15;
      return Plot.plot({
        width,
        height: 220,
        marginLeft: 56,
        marginRight: 20,
        style: PLOT_STYLE,
        x: { type: 'band', domain: single.map((d) => d.etiqueta), label: null },
        y: { type: 'linear', domain: [0, maxV], grid: true, tickFormat: fmtCompact },
        marks: [Plot.barY(single, { x: 'etiqueta', y: 'valor', fill: PALETTE.navy })],
      });
    });

    const latestPoint = annual.at(-1);
    if (factsEl) {
      factsEl.innerHTML = `
        <dt>Último año</dt><dd>${latestPoint ? escapeHtml(String(latestPoint.anio)) : 'Sin dato'}</dd>
        <dt>Valor (${summary?.agregacion === 'promedio' ? 'promedio' : 'total'})</dt><dd>${latestPoint ? `${fmtNumberSmart(latestPoint.valor)} ${escapeHtml(meta.unidad)}` : 'Sin dato'}</dd>
        <dt>Ámbito territorial</dt><dd>${escapeHtml(meta.nivelLabel)}</dd>
        <dt>Observaciones</dt><dd>${fmtInt(meta.filas)}</dd>
      `;
    }

    // Cargar desglose del último año desde el slice de categoría
    const catObs = await loadCategoryObs(meta.categoriaId);
    const seriesObs = catObs.filter((r) => r.codigoTabla === meta.codigoTabla && r.valor !== null);
    const maxYear = latestPoint?.anio ?? Math.max(...seriesObs.map((r) => r.anio || 0));
    const latestRows = seriesObs.filter((r) => r.anio === maxYear);

    const grouped = new Map();
    for (const r of latestRows) {
      const key =
        r.macroNombre ||
        (r.unidadTerritorial && r.unidadTerritorial !== 'Municipio de La Paz' ? r.unidadTerritorial : '') ||
        r.categoriaValor ||
        r.indicador ||
        'Total';
      grouped.set(key, (grouped.get(key) || 0) + Number(r.valor));
    }
    const topBars = [...grouped.entries()]
      .map(([etiqueta, valor]) => ({ etiqueta, valor }))
      .filter((d) => Number.isFinite(d.valor))
      .sort((a, b) => b.valor - a.valor)
      .slice(0, 8);

    if (breakSubEl) {
      breakSubEl.textContent =
        topBars.length > 1
          ? `Principales desagregaciones en ${maxYear} (${meta.unidad}).`
          : `Corte ${maxYear} de la serie (${meta.unidad}).`;
    }

    disposeGamlpBreak();
    if (topBars.length >= 2) {
      const domainLabels = topBars.map((d) => d.etiqueta);
      const maxBar = Math.max(...topBars.map((d) => d.valor), 1);
      disposeGamlpBreak = mountReactivePlot(breakHost, (width) => {
        const compact = width < 360;
        return Plot.plot({
          width,
          height: Math.max(160, topBars.length * 26 + 34),
          marginLeft: compact ? 86 : 112,
          marginRight: 44,
          marginTop: 4,
          marginBottom: 24,
          style: PLOT_STYLE,
          x: { type: 'linear', domain: [0, maxBar * 1.18], ticks: 3, tickFormat: fmtCompact, grid: true, label: null },
          y: {
            type: 'band',
            domain: domainLabels,
            label: null,
            tickFormat: (d) => truncateLabel(d, compact ? 13 : 16),
          },
          marks: [
            Plot.barX(topBars, {
              x: 'valor',
              y: 'etiqueta',
              fill: PALETTE.navyMid,
              rx: 2,
              title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)} ${meta.unidad}`,
            }),
          ],
        });
      });
    } else if (breakHost) {
      breakHost.replaceChildren();
    }
  };

  catSelect?.addEventListener('change', () => {
    populateSeriesForCat(catSelect.value);
    renderGamlpSeries();
  });
  serieSelect?.addEventListener('change', () => renderGamlpSeries());

  // =========================================================================
  // PANEL 2: INDICADORES FEDERADOS (14 temas, 21 fuentes)
  // =========================================================================
  const fedTemaSel = document.getElementById('ind-fed-tema');
  const fedFuenteSel = document.getElementById('ind-fed-fuente');
  const fedIndSel = document.getElementById('ind-fed-indicador');
  const fedBadge = document.getElementById('ind-fed-badge');
  const fedTitle = document.getElementById('ind-fed-title');
  const fedSource = document.getElementById('ind-fed-source');
  const fedUnit = document.getElementById('ind-fed-unit');
  const fedFacts = document.getElementById('ind-fed-facts');
  const fedHost = document.getElementById('chart-ind-fed');

  let disposeFed = () => {};

  if (fedTemaSel) {
    fedTemaSel.innerHTML = [
      `<option value="Todos">Todos los temas (${data.federados.length} registros)</option>`,
      ...data.temasFederados.map(
        (t) => `<option value="${escapeHtml(t.tema)}">${escapeHtml(t.tema)} (${t.registros})</option>`,
      ),
    ].join('');
    fedTemaSel.value = 'Salud';
  }

  const getFilteredByTema = () => {
    const tema = fedTemaSel?.value || 'Todos';
    return tema === 'Todos' ? data.federados : data.federados.filter((r) => r.tema === tema);
  };

  const populateFedFuentes = () => {
    const rows = getFilteredByTema();
    const fuentes = [...new Set(rows.map((r) => r.fuenteNombre))].sort((a, b) => a.localeCompare(b, 'es'));
    if (fedFuenteSel) {
      fedFuenteSel.innerHTML = fuentes.map((f) => `<option value="${escapeHtml(f)}">${escapeHtml(f)}</option>`).join('');
    }
    populateFedIndicadores();
  };

  const populateFedIndicadores = () => {
    const fuente = fedFuenteSel?.value;
    const rows = getFilteredByTema().filter((r) => r.fuenteNombre === fuente);
    const inds = [...new Set(rows.map((r) => r.indicador))].sort((a, b) => a.localeCompare(b, 'es'));
    if (fedIndSel) {
      fedIndSel.innerHTML = inds.map((i) => `<option value="${escapeHtml(i)}">${escapeHtml(i)}</option>`).join('');
    }
  };

  const renderFedChart = () => {
    const fuente = fedFuenteSel?.value;
    const ind = fedIndSel?.value;
    const rows = getFilteredByTema().filter(
      (r) => r.fuenteNombre === fuente && r.indicador === ind && r.valor !== null && Number.isFinite(r.valor),
    );
    const sample = rows[0];
    if (!sample) return;

    setBadge(fedBadge, sample.nivelTipo, sample.nivelLabel);
    if (fedTitle) fedTitle.textContent = sample.indicador;
    if (fedSource) fedSource.textContent = `Fuente: ${sample.fuenteNombre}`;
    if (fedUnit) fedUnit.textContent = `Unidad: ${sample.unidad} · Tema: ${sample.tema}`;

    const years = [...new Set(rows.map((r) => r.anio).filter((y) => Number.isFinite(y)))].sort((a, b) => a - b);
    const useTimeSeries = years.length >= 3;

    disposeFed();
    disposeFed = mountReactivePlot(fedHost, (width) => {
      const compact = width < 460;
      if (useTimeSeries) {
        // Agrupar por año si existen varias desagregaciones
        const byYear = new Map();
        for (const r of rows) {
          if (!Number.isFinite(r.anio)) continue;
          const prev = byYear.get(r.anio) || { anio: r.anio, sum: 0, count: 0 };
          prev.sum += r.valor;
          prev.count += 1;
          byYear.set(r.anio, prev);
        }
        const isRate = /(%|tasa|índice|promedio|bs|usd)/i.test(sample.unidad);
        const pts = [...byYear.values()]
          .sort((a, b) => a.anio - b.anio)
          .map((p) => ({ anio: p.anio, valor: isRate ? p.sum / p.count : p.sum }));
        const minV = Math.min(0, ...pts.map((p) => p.valor));
        const maxV = Math.max(...pts.map((p) => p.valor), 1) * 1.12;
        return Plot.plot({
          width,
          height: compact ? 250 : 295,
          marginLeft: compact ? 52 : 64,
          marginRight: 18,
          marginTop: 14,
          marginBottom: 34,
          style: PLOT_STYLE,
          x: {
            type: 'linear',
            domain: [years[0], years[years.length - 1]],
            ticks: Math.min(years.length, compact ? 5 : 8),
            tickFormat: (d) => String(Math.round(d)),
            label: null,
          },
          y: { type: 'linear', domain: [minV, maxV], grid: true, tickFormat: fmtCompact, label: null },
          marks: [
            Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
            Plot.areaY(pts, { x: 'anio', y: 'valor', fill: PALETTE.navy, fillOpacity: 0.1 }),
            Plot.lineY(pts, { x: 'anio', y: 'valor', stroke: PALETTE.navy, strokeWidth: 2 }),
            Plot.dot(pts, {
              x: 'anio',
              y: 'valor',
              r: 3,
              fill: PALETTE.navy,
              title: (d) => `${d.anio}: ${fmtNumberSmart(d.valor)} ${sample.unidad}`,
            }),
          ],
        });
      }

      // Barras horizontales por desagregación o macrodistrito (top 12)
      const latestY = years.at(-1);
      const scoped = latestY ? rows.filter((r) => r.anio === latestY) : rows;
      const bars = scoped
        .map((r) => ({
          etiqueta: r.macrodistritoNombre || (r.desagregacion !== 'Total' ? r.desagregacion : `${r.anio || 'Valor'}`),
          valor: r.valor,
        }))
        .sort((a, b) => b.valor - a.valor)
        .slice(0, 12);
      const domain = bars.map((b) => b.etiqueta);
      const maxV = Math.max(...bars.map((b) => b.valor), 1);

      return Plot.plot({
        width,
        height: Math.max(180, bars.length * 28 + 38),
        marginLeft: compact ? 102 : 148,
        marginRight: 52,
        marginTop: 8,
        marginBottom: 28,
        style: PLOT_STYLE,
        x: { type: 'linear', domain: [0, maxV * 1.18], grid: true, ticks: 4, tickFormat: fmtCompact, label: null },
        y: { type: 'band', domain, label: null, tickFormat: (d) => truncateLabel(d, compact ? 15 : 22) },
        marks: [
          Plot.barX(bars, {
            x: 'valor',
            y: 'etiqueta',
            fill: sample.nivelTipo === 'departamental' ? PALETTE.ochre : PALETTE.navy,
            rx: 2,
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)} ${sample.unidad}`,
          }),
          Plot.text(bars, {
            x: 'valor',
            y: 'etiqueta',
            text: (d) => fmtNumberSmart(d.valor),
            dx: 5,
            textAnchor: 'start',
            fill: PALETTE.slate,
            fontSize: 11,
          }),
        ],
      });
    });

    if (fedFacts) {
      const sortedLatest = [...rows].sort((a, b) => (b.anio ?? 0) - (a.anio ?? 0) || (b.valor ?? 0) - (a.valor ?? 0));
      const top = sortedLatest.slice(0, 6);
      fedFacts.innerHTML = [
        `<dt>Ámbito</dt><dd>${escapeHtml(sample.nivelLabel)}</dd>`,
        `<dt>Periodo</dt><dd>${escapeHtml(sample.periodoLabel)}</dd>`,
        `<dt>Registros</dt><dd>${fmtInt(rows.length)}</dd>`,
        ...top.map((r) => {
          const lbl =
            r.macrodistritoNombre ||
            (r.desagregacion && r.desagregacion !== 'Total' ? r.desagregacion : String(r.anio || 'Dato'));
          return `<dt>${escapeHtml(truncateLabel(lbl, 28))} (${r.anio || ''})</dt><dd>${fmtNumberSmart(r.valor)} ${escapeHtml(r.unidad)}</dd>`;
        }),
      ].join('');
    }
  };

  fedTemaSel?.addEventListener('change', () => {
    populateFedFuentes();
    renderFedChart();
  });
  fedFuenteSel?.addEventListener('change', () => {
    populateFedIndicadores();
    renderFedChart();
  });
  fedIndSel?.addEventListener('change', () => renderFedChart());

  // =========================================================================
  // PANEL 3: CONTEXTO DEPARTAMENTAL Y NACIONAL
  // =========================================================================
  const ctxDeptSel = document.getElementById('ind-ctx-dept-select');
  const ctxDeptSub = document.getElementById('ind-ctx-dept-sub');
  const ctxDeptSrc = document.getElementById('ind-ctx-dept-source');
  const ctxDeptHost = document.getElementById('chart-ind-ctx-dept');

  const ctxNacSel = document.getElementById('ind-ctx-nac-select');
  const ctxNacSub = document.getElementById('ind-ctx-nac-sub');
  const ctxNacSrc = document.getElementById('ind-ctx-nac-source');
  const ctxNacHost = document.getElementById('chart-ind-ctx-nac');

  let disposeCtxDept = () => {};
  let disposeCtxNac = () => {};

  const renderContextDept = () => {
    const mode = ctxDeptSel?.value || 'comex';
    disposeCtxDept();

    if (mode === 'comex') {
      const pts = data.contextoSeries.comex.filter((d) => Number.isFinite(d.anio) && Number.isFinite(d.valor));
      if (ctxDeptSub) ctxDeptSub.textContent = 'Exportaciones e importaciones del departamento de La Paz (2021–2026, millones de USD).';
      if (ctxDeptSrc) ctxDeptSrc.textContent = 'Fuente: Comercio Exterior de Bolivia (INE)';
      const years = pts.map((d) => d.anio);
      const maxV = Math.max(...pts.map((d) => d.valor), 1) * 1.12;
      disposeCtxDept = mountReactivePlot(ctxDeptHost, (width) =>
        Plot.plot({
          width,
          height: 270,
          marginLeft: 56,
          marginRight: 18,
          marginTop: 12,
          marginBottom: 32,
          style: PLOT_STYLE,
          x: {
            type: 'linear',
            domain: [Math.min(...years), Math.max(...years)],
            ticks: 6,
            tickFormat: (d) => String(Math.round(d)),
            label: null,
          },
          y: { type: 'linear', domain: [0, maxV], grid: true, tickFormat: fmtCompact, label: 'M USD' },
          color: {
            type: 'categorical',
            domain: ['Exportaciones', 'Importaciones'],
            range: [PALETTE.ochre, PALETTE.slate],
            legend: true,
          },
          marks: [
            Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
            Plot.lineY(pts, { x: 'anio', y: 'valor', stroke: 'serie', strokeWidth: 2 }),
            Plot.dot(pts, {
              x: 'anio',
              y: 'valor',
              fill: 'serie',
              r: 3.2,
              title: (d) => `${d.serie} ${d.anio}: ${fmtDec(d.valor, 1)} M USD`,
            }),
          ],
        }),
      );
      return;
    }

    const pts = (mode === 'ley348' ? data.contextoSeries.ley348 : data.contextoSeries.pibDepartamental).filter(
      (d) => Number.isFinite(d.anio) && Number.isFinite(d.valor),
    );
    if (ctxDeptSub) {
      ctxDeptSub.textContent =
        mode === 'ley348'
          ? 'Causas ingresadas por delitos de la Ley 348 en el departamento de La Paz (2013–2026).'
          : 'Producto Interno Bruto a precios básicos del departamento de La Paz (Anuario GAMLP / INE).';
    }
    if (ctxDeptSrc) {
      ctxDeptSrc.textContent = mode === 'ley348' ? 'Fuente: Observatorio del Órgano Judicial' : 'Fuente: Anuario GAMLP / INE';
    }
    const years = pts.map((d) => d.anio);
    const maxV = Math.max(...pts.map((d) => d.valor), 1) * 1.12;
    disposeCtxDept = mountReactivePlot(ctxDeptHost, (width) =>
      Plot.plot({
        width,
        height: 270,
        marginLeft: 58,
        marginRight: 18,
        marginTop: 12,
        marginBottom: 32,
        style: PLOT_STYLE,
        x: {
          type: 'linear',
          domain: [Math.min(...years), Math.max(...years)],
          ticks: 6,
          tickFormat: (d) => String(Math.round(d)),
          label: null,
        },
        y: { type: 'linear', domain: [0, maxV], grid: true, tickFormat: fmtCompact, label: null },
        marks: [
          Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
          Plot.lineY(pts, { x: 'anio', y: 'valor', stroke: PALETTE.ochre, strokeWidth: 2 }),
          Plot.dot(pts, {
            x: 'anio',
            y: 'valor',
            fill: PALETTE.ochre,
            r: 3,
            title: (d) => `${d.anio}: ${fmtNumberSmart(d.valor)}`,
          }),
        ],
      }),
    );
  };

  const renderContextNac = () => {
    const mode = ctxNacSel?.value || 'ipc';
    disposeCtxNac();

    if (mode === 'ipc') {
      const pts = data.contextoSeries.ipcBolivia.filter((d) => Number.isFinite(d.anio) && Number.isFinite(d.valor));
      if (ctxNacSub) ctxNacSub.textContent = 'Variación interanual del Índice de Precios al Consumidor (IPC) de Bolivia a 12 meses (%).';
      if (ctxNacSrc) ctxNacSrc.textContent = 'Fuente: Instituto Nacional de Estadística (INE)';
      const years = pts.map((d) => d.anio);
      const minV = Math.min(0, ...pts.map((d) => d.valor)) - 1;
      const maxV = Math.max(...pts.map((d) => d.valor), 5) * 1.15;
      disposeCtxNac = mountReactivePlot(ctxNacHost, (width) =>
        Plot.plot({
          width,
          height: 270,
          marginLeft: 48,
          marginRight: 18,
          marginTop: 12,
          marginBottom: 32,
          style: PLOT_STYLE,
          x: {
            type: 'linear',
            domain: [Math.min(...years), Math.max(...years)],
            ticks: 6,
            tickFormat: (d) => String(Math.round(d)),
            label: null,
          },
          y: { type: 'linear', domain: [minV, maxV], grid: true, tickFormat: (d) => `${d} %`, label: null },
          marks: [
            Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
            Plot.lineY(pts, { x: 'anio', y: 'valor', stroke: PALETTE.terracotta, strokeWidth: 2 }),
            Plot.dot(pts, {
              x: 'anio',
              y: 'valor',
              fill: PALETTE.terracotta,
              r: 3.2,
              title: (d) => `${d.anio}: ${fmtDec(d.valor, 2)} %`,
            }),
          ],
        }),
      );
      return;
    }

    // Líneas de pobreza Bolivia (Anuario 2.02.01)
    const pts = data.contextoSeries.pobrezaBolivia.filter(
      (d) => Number.isFinite(d.anio) && Number.isFinite(d.valor) && d.nivelTipo === 'nacional',
    );
    const cats = [...new Set(pts.map((d) => d.categoria))].slice(0, 4);
    const filtered = pts.filter((d) => cats.includes(d.categoria));
    if (ctxNacSub) ctxNacSub.textContent = 'Líneas de pobreza moderada y extrema en Bolivia urbana y rural (Bs/persona/mes).';
    if (ctxNacSrc) ctxNacSrc.textContent = 'Fuente: Anuario Estadístico GAMLP / INE';
    const years = filtered.map((d) => d.anio);
    const maxV = Math.max(...filtered.map((d) => d.valor), 1) * 1.12;
    disposeCtxNac = mountReactivePlot(ctxNacHost, (width) =>
      Plot.plot({
        width,
        height: 270,
        marginLeft: 56,
        marginRight: 18,
        marginTop: 12,
        marginBottom: 32,
        style: PLOT_STYLE,
        x: {
          type: 'linear',
          domain: [Math.min(...years), Math.max(...years)],
          ticks: 6,
          tickFormat: (d) => String(Math.round(d)),
          label: null,
        },
        y: { type: 'linear', domain: [0, maxV], grid: true, tickFormat: fmtCompact, label: 'Bs' },
        color: {
          type: 'categorical',
          domain: cats,
          range: PALETTE.series.slice(0, cats.length),
          legend: true,
        },
        marks: [
          Plot.lineY(filtered, { x: 'anio', y: 'valor', stroke: 'categoria', strokeWidth: 1.8 }),
          Plot.dot(filtered, {
            x: 'anio',
            y: 'valor',
            fill: 'categoria',
            r: 2.5,
            title: (d) => `${d.categoria} (${d.anio}): ${fmtDec(d.valor, 1)} Bs`,
          }),
        ],
      }),
    );
  };

  ctxDeptSel?.addEventListener('change', renderContextDept);
  ctxNacSel?.addEventListener('change', renderContextNac);

  // Inicialización respetando parámetros URL del buscador global
  const params = new URLSearchParams(window.location.search);
  const urlVista = params.get('vista');
  const urlCat = params.get('categoria');
  const urlSerie = params.get('serie');
  const urlTema = params.get('tema');

  const initialCat = urlCat && data.categoriasGamlp.some((c) => String(c.id) === urlCat) ? Number(urlCat) : 9;
  if (catSelect) catSelect.value = String(initialCat);
  populateSeriesForCat(initialCat, urlSerie);
  await renderGamlpSeries();

  if (urlTema && data.temasFederados.some((t) => t.tema === urlTema) && fedTemaSel) {
    fedTemaSel.value = urlTema;
  }
  populateFedFuentes();

  if (urlVista === 'federados') {
    tabCtrl?.activateByValue('panel', 'federados');
  } else if (urlVista === 'contexto') {
    tabCtrl?.activateByValue('panel', 'contexto');
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initIndicadores, { once: true });
} else {
  initIndicadores();
}
