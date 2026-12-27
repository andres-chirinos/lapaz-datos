/**
 * Vista 2 — Indicadores (Observable JS Runtime + Inspector + Plot).
 * Anuario GAMLP + fuentes federadas + Contexto departamental y nacional.
 * Todos los gráficos declaran escalas y dominios explícitos (0 advertencias de Plot).
 */

import {
  Plot,
  PALETTE,
  PLOT_STYLE,
  createOjsRuntime,
  defineResponsivePlotCell,
  fetchJson,
  truncateLabel,
} from './runtime.js';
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

function compactScopeLabel(r) {
  const shortUt = (r.unidadTerritorial || r.macroNombre || '')
    .replace(/^Municipio de La Paz$/i, 'La Paz (Mun.)')
    .replace(/^BOLIVIA URBANA$/i, 'Bolivia urbana')
    .replace(/^BOLIVIA RURAL$/i, 'Bolivia rural');
  const shortCat = (r.categoriaValor || '')
    .replace(/^LÍNEAS DE POBREZA EXTREMA$/i, 'Pobreza extrema')
    .replace(/^LÍNEAS DE POBREZA$/i, 'Pobreza moderada');
  return shortCat && shortCat !== 'Total' ? `${shortUt} · ${shortCat}` : shortUt || 'Total';
}

function formatPovertyLineName(raw) {
  const s = String(raw || '').trim();
  if (/extrema/i.test(s)) return 'Pobreza extrema';
  if (/pobreza/i.test(s)) return 'Pobreza moderada';
  return s || 'Serie';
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

  const tabCtrl = initTabBar(tabList, (activeTab) => {
    const target = activeTab.dataset.panel;
    for (const [k, el] of Object.entries(panels)) {
      if (el) el.hidden = k !== target;
    }
  });

  // --- Controls ---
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

  const fedTemaSel = document.getElementById('ind-fed-tema');
  const fedFuenteSel = document.getElementById('ind-fed-fuente');
  const fedIndSel = document.getElementById('ind-fed-indicador');
  const fedBadge = document.getElementById('ind-fed-badge');
  const fedTitle = document.getElementById('ind-fed-title');
  const fedSource = document.getElementById('ind-fed-source');
  const fedUnit = document.getElementById('ind-fed-unit');
  const fedFacts = document.getElementById('ind-fed-facts');
  const fedHost = document.getElementById('chart-ind-fed');

  const ctxDeptSel = document.getElementById('ind-ctx-dept-select');
  const ctxDeptSub = document.getElementById('ind-ctx-dept-sub');
  const ctxDeptSrc = document.getElementById('ind-ctx-dept-source');
  const ctxDeptHost = document.getElementById('chart-ind-ctx-dept');

  const ctxNacSel = document.getElementById('ind-ctx-nac-select');
  const ctxNacSub = document.getElementById('ind-ctx-nac-sub');
  const ctxNacSrc = document.getElementById('ind-ctx-nac-source');
  const ctxNacHost = document.getElementById('chart-ind-ctx-nac');

  // --- Populate selectors respecting URL params BEFORE defining Observable cells ---
  const params = new URLSearchParams(window.location.search);
  const urlVista = params.get('vista');
  const urlCat = params.get('categoria');
  const urlSerie = params.get('serie');
  const urlTema = params.get('tema');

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

  const initialCat = urlCat && data.categoriasGamlp.some((c) => String(c.id) === urlCat) ? Number(urlCat) : 9;
  if (catSelect) catSelect.value = String(initialCat);
  populateSeriesForCat(initialCat, urlSerie);

  if (fedTemaSel) {
    fedTemaSel.innerHTML = [
      `<option value="Todos">Todos los temas (${data.federados.length} registros)</option>`,
      ...data.temasFederados.map(
        (t) => `<option value="${escapeHtml(t.tema)}">${escapeHtml(t.tema)} (${t.registros})</option>`,
      ),
    ].join('');
    fedTemaSel.value = urlTema && data.temasFederados.some((t) => t.tema === urlTema) ? urlTema : 'Salud';
  }

  const getFilteredByTema = (temaVal) => {
    const tema = temaVal || 'Todos';
    return tema === 'Todos' ? data.federados : data.federados.filter((r) => r.tema === tema);
  };

  const populateFedIndicadores = () => {
    const fuente = fedFuenteSel?.value;
    const rows = getFilteredByTema(fedTemaSel?.value).filter((r) => r.fuenteNombre === fuente);
    const inds = [...new Set(rows.map((r) => r.indicador))].sort((a, b) => a.localeCompare(b, 'es'));
    if (fedIndSel) {
      fedIndSel.innerHTML = inds.map((i) => `<option value="${escapeHtml(i)}">${escapeHtml(i)}</option>`).join('');
    }
  };

  const populateFedFuentes = () => {
    const rows = getFilteredByTema(fedTemaSel?.value);
    const fuentes = [...new Set(rows.map((r) => r.fuenteNombre))].sort((a, b) => a.localeCompare(b, 'es'));
    if (fedFuenteSel) {
      fedFuenteSel.innerHTML = fuentes.map((f) => `<option value="${escapeHtml(f)}">${escapeHtml(f)}</option>`).join('');
    }
    populateFedIndicadores();
  };

  populateFedFuentes();

  // Activar pestaña de URL ANTES de crear celdas Plot para que el contenedor activo tenga ancho > 0
  if (urlVista === 'federados') {
    tabCtrl?.activateByValue('panel', 'federados');
  } else if (urlVista === 'contexto') {
    tabCtrl?.activateByValue('panel', 'contexto');
  }

  // =========================================================================
  // OBSERVABLE JS RUNTIME + INSPECTOR (5 gráficos reactivos)
  // =========================================================================
  const ojs = createOjsRuntime();
  const { main } = ojs;

  main.define('indicadoresData', [], () => data);
  main.define('gamlpCategory', [], () => Number(catSelect?.value || initialCat));
  main.define('gamlpSeries', [], () => serieSelect?.value || '');
  main.define('fedTheme', [], () => fedTemaSel?.value || 'Todos');
  main.define('fedSource', [], () => fedFuenteSel?.value || '');
  main.define('fedIndicator', [], () => fedIndSel?.value || '');
  main.define('ctxDept', [], () => ctxDeptSel?.value || 'comex');
  main.define('ctxNac', [], () => ctxNacSel?.value || 'ipc');

  // =========================================================================
  // PANEL 1: ANUARIO GAMLP (Serie histórica + Desglose último corte)
  // =========================================================================
  let gamlpReqId = 0;

  main.define('gamlpSeriesBundle', ['indicadoresData', 'gamlpCategory', 'gamlpSeries'], async (d, _catId, code) => {
    const reqId = gamlpReqId;
    const meta = d.seriesGamlp.find((s) => s.codigoTabla === code) || d.seriesGamlp[0];
    if (!meta) return null;

    const summary = d.gamlpSeriesResumen[meta.codigoTabla];
    const effectiveUnit = summary?.unidadResumen || meta.unidad;
    const annual = (summary?.serie || []).filter(
      (pt) => Number.isFinite(Number(pt.anio)) && Number.isFinite(Number(pt.valor)),
    );
    const latestPoint = annual.at(-1);

    const catObs = await loadCategoryObs(meta.categoriaId);
    if (
      reqId !== gamlpReqId ||
      (serieSelect?.value && serieSelect.value !== meta.codigoTabla) ||
      (catSelect?.value && String(catSelect.value) !== String(meta.categoriaId))
    ) {
      return null;
    }
    const seriesObs = catObs.filter((r) => r.codigoTabla === meta.codigoTabla && r.valor !== null);

    if (meta.tieneContextoNacional) {
      setBadge(badgeEl, 'nacional', 'Municipal · Contexto nacional');
    } else {
      setBadge(badgeEl, meta.nivelTipo, meta.nivelLabel);
    }
    if (codeEl) codeEl.textContent = `Tabla ${meta.codigoTabla}`;
    if (titleEl) titleEl.textContent = meta.titulo;
    if (sourceEl) sourceEl.textContent = `Fuente: ${meta.fuenteNombre}`;
    if (spanEl) spanEl.textContent = `Cobertura: ${meta.anioMin}–${meta.anioMax} · Unidad: ${effectiveUnit}`;

    if (guardBox) {
      if (meta.esCatastral) {
        const catDistCount = d.resumenConteos?.distritosCatastrales;
        const munDistCount = d.resumenConteos?.distritosMunicipales;
        guardBox.hidden = false;
        guardBox.textContent =
          catDistCount && munDistCount
            ? `Aviso catastral: esta serie emplea los ${fmtInt(catDistCount)} distritos catastrales del GAMLP y no se cruza espacialmente con los ${fmtInt(munDistCount)} distritos municipales.`
            : 'Aviso catastral: esta serie emplea distritos catastrales del GAMLP y no se cruza espacialmente con los distritos municipales.';
      } else if (meta.tieneContextoNacional) {
        guardBox.hidden = false;
        guardBox.textContent =
          'Contexto nacional: esta serie incluye referencias nacionales (Bolivia urbana y rural) separadas del ámbito municipal. La serie histórica muestra exclusivamente el Municipio de La Paz y el desglose separa cada línea de pobreza por ámbito.';
      } else if (meta.esDepartamental) {
        guardBox.hidden = false;
        guardBox.textContent =
          'Contexto departamental: esta serie oficial del Anuario corresponde al departamento de La Paz y se presenta separada de los totales municipales.';
      } else {
        guardBox.hidden = true;
        guardBox.textContent = '';
      }
    }

    const maxYear = latestPoint?.anio ?? Math.max(...seriesObs.map((r) => r.anio || 0));
    const latestRows = seriesObs.filter((r) => r.anio === maxYear);

    // Pure municipal lines for mixed municipal + national series (e.g. 2.02.01)
    let municipalLines = null;
    if (meta.tieneContextoNacional) {
      const munRows = seriesObs
        .filter((r) => r.nivelTipo !== 'nacional' && Number.isFinite(r.anio) && Number.isFinite(r.valor))
        .map((r) => ({
          anio: r.anio,
          estadoAnio: r.estadoAnio,
          linea: formatPovertyLineName(r.categoriaValor),
          valor: r.valor,
        }))
        .sort((a, b) => a.anio - b.anio || a.linea.localeCompare(b.linea, 'es'));

      if (munRows.length) {
        municipalLines = munRows;
      }
    }

    if (factsEl) {
      if (meta.tieneContextoNacional && municipalLines) {
        const latestMun = municipalLines.filter((r) => r.anio === maxYear);
        const modRow = latestMun.find((r) => r.linea === 'Pobreza moderada');
        const extRow = latestMun.find((r) => r.linea === 'Pobreza extrema');
        factsEl.innerHTML = `
          <dt>Último año</dt><dd>${escapeHtml(String(maxYear))}</dd>
          ${modRow ? `<dt>Pobreza moderada (La Paz)</dt><dd>${fmtNumberSmart(modRow.valor)} ${escapeHtml(effectiveUnit)}</dd>` : ''}
          ${extRow ? `<dt>Pobreza extrema (La Paz)</dt><dd>${fmtNumberSmart(extRow.valor)} ${escapeHtml(effectiveUnit)}</dd>` : ''}
          <dt>Ámbito territorial</dt><dd>Municipal y contexto nacional</dd>
          <dt>Observaciones</dt><dd>${fmtInt(meta.filas)} (${fmtInt(meta.filasMunicipales)} municipal · ${fmtInt(meta.filasNacionales)} nacional)</dd>
        `;
      } else {
        const valLabel = summary?.indicadorResumen
          ? `${summary.indicadorResumen} (${summary.agregacion === 'promedio' ? 'promedio' : 'total'})`
          : `Valor (${summary?.agregacion === 'promedio' ? 'promedio' : 'total'})`;
        factsEl.innerHTML = `
          <dt>Último año</dt><dd>${latestPoint ? escapeHtml(String(latestPoint.anio)) : 'Sin dato'}</dd>
          <dt>${escapeHtml(valLabel)}</dt><dd>${latestPoint ? `${fmtNumberSmart(latestPoint.valor)} ${escapeHtml(effectiveUnit)}` : 'Sin dato'}</dd>
          <dt>Ámbito territorial</dt><dd>${escapeHtml(meta.nivelLabel)}</dd>
          <dt>Observaciones</dt><dd>${fmtInt(meta.filas)}</dd>
        `;
      }
    }

    // Breakdown grouping (mean vs sum, unit-consistent, zero collapse on single-territory tables)
    const isAvg = summary?.agregacion === 'promedio';
    const scopedLatest = summary?.indicadorResumen
      ? latestRows.filter((r) => r.indicador === summary.indicadorResumen)
      : summary?.unidadResumen && summary.unidadResumen !== meta.unidad
        ? latestRows.filter((r) => r.unidad === summary.unidadResumen)
        : latestRows;

    const distinctMacros = new Set(scopedLatest.map((r) => r.macroNombre).filter(Boolean));
    const distinctTerr = new Set(scopedLatest.map((r) => r.unidadTerritorial).filter(Boolean));
    const distinctCats = new Set(
      scopedLatest.map((r) => r.categoriaValor).filter((c) => c && c !== 'Total'),
    );
    const distinctNiveles = new Set(scopedLatest.map((r) => r.nivelTipo).filter(Boolean));
    const isMixedScope = distinctNiveles.size > 1;

    let groupMode = 'fallback';
    if (isMixedScope && distinctCats.size > 1) {
      groupMode = 'mixed-compound';
    } else if (isAvg && distinctCats.size > 1 && (distinctMacros.size > 1 || distinctTerr.size > 1)) {
      groupMode = 'category';
    } else if (distinctMacros.size > 1) {
      groupMode = 'macro';
    } else if (distinctTerr.size > 1) {
      groupMode = 'territory';
    } else if (distinctCats.size > 1) {
      groupMode = 'category';
    }

    const grouped = new Map();
    for (const r of scopedLatest) {
      let key = 'Total';
      if (groupMode === 'mixed-compound') key = compactScopeLabel(r);
      else if (groupMode === 'category') key = r.categoriaValor || r.indicador || 'Total';
      else if (groupMode === 'macro') key = r.macroNombre || r.unidadTerritorial || 'Otro';
      else if (groupMode === 'territory') key = r.unidadTerritorial || r.categoriaValor || 'Total';
      else key = r.indicador || r.categoriaValor || 'Total';

      const prev = grouped.get(key) || { sum: 0, count: 0, nivelTipo: r.nivelTipo };
      prev.sum += Number(r.valor);
      prev.count += 1;
      grouped.set(key, prev);
    }

    const topBars = [...grouped.entries()]
      .map(([etiqueta, b]) => ({
        etiqueta,
        valor: Number((isAvg ? b.sum / b.count : b.sum).toFixed(2)),
        nivelTipo: b.nivelTipo,
      }))
      .filter((row) => Number.isFinite(row.valor))
      .sort((a, b) => b.valor - a.valor)
      .slice(0, 10);

    if (breakSubEl) {
      if (isMixedScope) {
        breakSubEl.textContent = `Comparación municipal y contexto nacional en ${maxYear} (${effectiveUnit}).`;
      } else if (topBars.length > 1) {
        breakSubEl.textContent = isAvg
          ? `Promedio por desagregación en ${maxYear} (${effectiveUnit}).`
          : `Principales desagregaciones en ${maxYear} (${effectiveUnit}).`;
      } else {
        breakSubEl.textContent = `Corte ${maxYear} de la serie (${effectiveUnit}).`;
      }
    }

    return {
      meta,
      summary,
      effectiveUnit,
      annual,
      municipalLines,
      topBars,
      isMixedScope,
    };
  });

  defineResponsivePlotCell(ojs, chartHost, 'gamlpChart', ['gamlpSeriesBundle'], (width, bundle) => {
    if (!bundle) return null;
    const { meta, effectiveUnit, annual, municipalLines } = bundle;
    const compact = width < 460;

    if (meta.tieneContextoNacional && municipalLines?.length) {
      const years = municipalLines.map((d) => d.anio);
      const maxV = Math.max(...municipalLines.map((d) => d.valor), 1) * 1.12;
      const lineDomain = [...new Set(municipalLines.map((d) => d.linea))];
      const lineColors = [PALETTE.navy, PALETTE.ochre, PALETTE.terracotta, PALETTE.slate];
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
          ticks: Math.min(new Set(years).size, compact ? 5 : 8),
          tickFormat: (d) => String(Math.round(d)),
          label: null,
        },
        y: {
          type: 'linear',
          domain: [0, maxV],
          grid: true,
          label: null,
          tickFormat: fmtCompact,
        },
        color: {
          type: 'categorical',
          domain: lineDomain,
          range: lineDomain.map((_, i) => lineColors[i % lineColors.length]),
          legend: true,
        },
        marks: [
          Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
          Plot.lineY(municipalLines, { x: 'anio', y: 'valor', stroke: 'linea', strokeWidth: 2 }),
          Plot.dot(municipalLines, {
            x: 'anio',
            y: 'valor',
            r: 3.2,
            fill: 'linea',
            stroke: PALETTE.surface,
            strokeWidth: 1,
            title: (d) => `La Paz · ${d.linea} (${d.anio}): ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
          }),
        ],
      });
    }

    if (annual.length >= 2) {
      const years = annual.map((d) => d.anio);
      const rawMin = Math.min(0, ...annual.map((d) => d.valor));
      const minV = rawMin < 0 ? rawMin * 1.12 : 0;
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
            title: (d) => `${d.anio} (${d.estadoAnio}): ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
          }),
        ],
      });
    }

    const single = annual.map((d) => ({ etiqueta: String(d.anio), valor: d.valor }));
    if (!single.length) return null;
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

  defineResponsivePlotCell(ojs, breakHost, 'gamlpBreakdownChart', ['gamlpSeriesBundle'], (width, bundle) => {
    if (!bundle || !bundle.topBars || bundle.topBars.length < 2) return null;
    const { topBars, effectiveUnit, isMixedScope } = bundle;
    const domainLabels = topBars.map((d) => d.etiqueta);
    const rawMin = Math.min(...topBars.map((d) => d.valor));
    const rawMax = Math.max(...topBars.map((d) => d.valor));
    const span = Math.max(Math.abs(rawMin), Math.abs(rawMax), 1);
    const domainMin = rawMin < 0 ? rawMin - span * 0.25 : 0;
    const domainMax = rawMax > 0 ? rawMax * 1.18 : rawMin < 0 ? span * 0.2 : 1;
    const compact = width < 360;

    const marks = [Plot.ruleX([0], { stroke: PALETTE.borderStrong })];
    if (isMixedScope) {
      const munBars = topBars.filter((d) => d.nivelTipo !== 'nacional');
      const nacBars = topBars.filter((d) => d.nivelTipo === 'nacional');
      if (munBars.length) {
        marks.push(
          Plot.barX(munBars, {
            x: 'valor',
            y: 'etiqueta',
            fill: PALETTE.navy,
            rx: 2,
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
          }),
        );
      }
      if (nacBars.length) {
        marks.push(
          Plot.barX(nacBars, {
            x: 'valor',
            y: 'etiqueta',
            fill: PALETTE.terracotta,
            rx: 2,
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
          }),
        );
      }
    } else {
      const posBars = topBars.filter((d) => d.valor >= 0);
      const negBars = topBars.filter((d) => d.valor < 0);
      if (posBars.length) {
        marks.push(
          Plot.barX(posBars, {
            x: 'valor',
            y: 'etiqueta',
            fill: PALETTE.navyMid,
            rx: 2,
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
          }),
        );
      }
      if (negBars.length) {
        marks.push(
          Plot.barX(negBars, {
            x: 'valor',
            y: 'etiqueta',
            fill: PALETTE.terracotta,
            rx: 2,
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
          }),
        );
      }
    }

    return Plot.plot({
      width,
      height: Math.max(160, topBars.length * 26 + 34),
      marginLeft: compact ? 104 : isMixedScope ? 148 : 126,
      marginRight: 44,
      marginTop: 4,
      marginBottom: 24,
      style: PLOT_STYLE,
      x: { type: 'linear', domain: [domainMin, domainMax], ticks: 3, tickFormat: fmtCompact, grid: true, label: null },
      y: {
        type: 'band',
        domain: domainLabels,
        label: null,
        tickFormat: (d) => truncateLabel(d, compact ? 14 : isMixedScope ? 24 : 20),
      },
      marks,
    });
  });

  catSelect?.addEventListener('change', () => {
    gamlpReqId += 1;
    populateSeriesForCat(catSelect.value);
    main.redefine('gamlpCategory', [], () => Number(catSelect.value));
    main.redefine('gamlpSeries', [], () => serieSelect?.value || '');
  });
  serieSelect?.addEventListener('change', () => {
    gamlpReqId += 1;
    main.redefine('gamlpSeries', [], () => serieSelect.value);
  });

  // =========================================================================
  // PANEL 2: INDICADORES FEDERADOS (celda reactiva + barras negativas sin recorte)
  // =========================================================================
  main.define('fedSeriesState', ['indicadoresData', 'fedTheme', 'fedSource', 'fedIndicator'], (d, tema, fuente, ind) => {
    const baseRows = tema === 'Todos' ? d.federados : d.federados.filter((r) => r.tema === tema);
    const allRows = baseRows.filter(
      (r) => r.fuenteNombre === fuente && r.indicador === ind && r.valor !== null && Number.isFinite(r.valor),
    );
    if (!allRows.length) return null;

    // 1. Unit consistency guard: never blend or sum incompatible units (e.g. "Por 100 Km2" vs "Por 100 mil habitantes")
    const unitCounts = new Map();
    for (const r of allRows) {
      const u = r.unidad || 'valor';
      unitCounts.set(u, (unitCounts.get(u) || 0) + 1);
    }
    let effectiveUnit = allRows[0].unidad || 'valor';
    if (unitCounts.size > 1) {
      const per100k = [...unitCounts.keys()].find((u) => /100\s*mil/i.test(u));
      effectiveUnit =
        per100k ||
        [...unitCounts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'es'))[0][0];
    }
    const rows = unitCounts.size > 1 ? allRows.filter((r) => (r.unidad || 'valor') === effectiveUnit) : allRows;
    const sample = rows[0];
    if (!sample) return null;

    // 2. Scope separation guard: detect mixed scopes (e.g. departamental + municipal)
    const distinctNiveles = [...new Set(rows.map((r) => r.nivelTipo).filter(Boolean))];
    const hasMixedScope = distinctNiveles.length > 1;
    const hasMunAndDept = distinctNiveles.includes('municipal') && distinctNiveles.includes('departamental');
    const badgeTipo = hasMunAndDept ? 'departamental' : sample.nivelTipo;
    const badgeLabel = hasMunAndDept
      ? 'Municipal · Contexto departamental'
      : hasMixedScope
        ? distinctNiveles.map((n) => rows.find((r) => r.nivelTipo === n)?.nivelLabel || n).join(' · ')
        : sample.nivelLabel;

    setBadge(fedBadge, badgeTipo, badgeLabel);
    if (fedTitle) fedTitle.textContent = sample.indicador;
    if (fedSource) fedSource.textContent = `Fuente: ${sample.fuenteNombre}`;
    if (fedUnit) fedUnit.textContent = `Unidad: ${effectiveUnit} · Tema: ${sample.tema}`;

    if (fedFacts) {
      const sortedLatest = [...rows].sort((a, b) => (b.anio ?? 0) - (a.anio ?? 0) || (b.valor ?? 0) - (a.valor ?? 0));
      const top = sortedLatest.slice(0, 6);
      fedFacts.innerHTML = [
        `<dt>Ámbito</dt><dd>${escapeHtml(badgeLabel)}</dd>`,
        `<dt>Periodo</dt><dd>${escapeHtml(sample.periodoLabel)}</dd>`,
        `<dt>Registros</dt><dd>${fmtInt(rows.length)}</dd>`,
        ...top.map((r) => {
          const lbl = hasMixedScope
            ? r.nivelTipo === 'departamental'
              ? 'Departamento de La Paz'
              : r.nivelTipo === 'municipal'
                ? 'Municipio de La Paz'
                : r.nivelLabel
            : r.macrodistritoNombre ||
              (r.desagregacion && r.desagregacion !== 'Total' ? r.desagregacion : String(r.anio || 'Dato'));
          return `<dt>${escapeHtml(truncateLabel(lbl, 34))} (${r.anio || ''})</dt><dd>${fmtNumberSmart(r.valor)} ${escapeHtml(effectiveUnit)}</dd>`;
        }),
      ].join('');
    }

    const years = [...new Set(rows.map((r) => r.anio).filter((y) => Number.isFinite(y)))].sort((a, b) => a - b);
    return { rows, sample, effectiveUnit, hasMixedScope, years, useTimeSeries: years.length >= 3 };
  });

  defineResponsivePlotCell(ojs, fedHost, 'fedChart', ['fedSeriesState'], (width, state) => {
    if (!state) return null;
    const { rows, sample, effectiveUnit, hasMixedScope, years, useTimeSeries } = state;
    const compact = width < 460;
    const isRate = /(%|tasa|índice|promedio|por\s+100|bs\/|usd\/)/i.test(effectiveUnit);
    const multiPalette = [PALETTE.navy, PALETTE.ochre, PALETTE.terracotta, PALETTE.navyMid, PALETTE.slate, '#4B7A6B'];

    if (useTimeSeries) {
      const renderMultiLine = (seriesPts, seriesDomain) => {
        const rawMin = Math.min(0, ...seriesPts.map((p) => p.valor));
        const minV = rawMin < 0 ? rawMin * 1.12 : 0;
        const maxV = Math.max(...seriesPts.map((p) => p.valor), 1) * 1.12;
        return Plot.plot({
          width,
          height: compact ? 260 : 305,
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
          color: {
            type: 'categorical',
            domain: seriesDomain,
            range: seriesDomain.map((_, i) => multiPalette[i % multiPalette.length]),
            legend: true,
          },
          marks: [
            Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
            Plot.lineY(seriesPts, { x: 'anio', y: 'valor', stroke: 'serie', strokeWidth: 2 }),
            Plot.dot(seriesPts, {
              x: 'anio',
              y: 'valor',
              r: 3,
              fill: 'serie',
              stroke: PALETTE.surface,
              strokeWidth: 1,
              title: (d) => `${d.serie} (${d.anio}): ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
            }),
          ],
        });
      };

      // Case A: Mixed territorial scopes (e.g. departamental + municipal) -> distinct scope lines, never summed
      if (hasMixedScope) {
        const scopeName = (r) =>
          r.nivelTipo === 'municipal'
            ? 'Municipio de La Paz'
            : r.nivelTipo === 'departamental'
              ? 'Departamento de La Paz'
              : r.nivelLabel || 'Ámbito';
        const byScopeYear = new Map();
        for (const r of rows) {
          if (!Number.isFinite(r.anio)) continue;
          const s = scopeName(r);
          const key = `${s}::${r.anio}`;
          const prev = byScopeYear.get(key) || { serie: s, anio: r.anio, sum: 0, count: 0 };
          prev.sum += r.valor;
          prev.count += 1;
          byScopeYear.set(key, prev);
        }
        const seriesPts = [...byScopeYear.values()]
          .map((p) => ({ serie: p.serie, anio: p.anio, valor: isRate ? p.sum / p.count : p.sum }))
          .sort((a, b) => a.anio - b.anio || a.serie.localeCompare(b.serie, 'es'));
        const present = [...new Set(seriesPts.map((p) => p.serie))];
        const preferred = ['Municipio de La Paz', 'Departamento de La Paz'];
        const domain = [
          ...preferred.filter((k) => present.includes(k)),
          ...present.filter((k) => !preferred.includes(k)).sort((a, b) => a.localeCompare(b, 'es')),
        ];
        return renderMultiLine(seriesPts, domain);
      }

      // Case B: Distinct desagregacion categories (including Total + Hombres/Mujeres, ASFI sectors, INE canasta products)
      const distinctDesags = [...new Set(rows.map((r) => r.desagregacion || 'Total'))];
      if (distinctDesags.length >= 2 && distinctDesags.length <= 6) {
        const byCatYear = new Map();
        for (const r of rows) {
          if (!Number.isFinite(r.anio)) continue;
          const cat = r.desagregacion || 'Total';
          const key = `${cat}::${r.anio}`;
          const prev = byCatYear.get(key) || { serie: cat, anio: r.anio, sum: 0, count: 0 };
          prev.sum += r.valor;
          prev.count += 1;
          byCatYear.set(key, prev);
        }
        const seriesPts = [...byCatYear.values()]
          .map((p) => ({ serie: p.serie, anio: p.anio, valor: isRate ? p.sum / p.count : p.sum }))
          .sort((a, b) => a.anio - b.anio || a.serie.localeCompare(b.serie, 'es'));
        const totalKey = distinctDesags.find((d) => /^total$/i.test(d.trim()));
        const others = distinctDesags
          .filter((d) => d !== totalKey)
          .sort((a, b) => a.localeCompare(b, 'es'));
        const domain = totalKey ? [totalKey, ...others] : others;
        return renderMultiLine(seriesPts, domain);
      }

      // Case C: > 6 categories with an explicit Total row -> isolate Total so sub-breakdowns are never double-counted
      const hasTotalRow = distinctDesags.some((d) => /^total$/i.test(d.trim()));
      const aggSource = hasTotalRow ? rows.filter((r) => /^total$/i.test((r.desagregacion || '').trim())) : rows;

      const byYear = new Map();
      for (const r of aggSource) {
        if (!Number.isFinite(r.anio)) continue;
        const prev = byYear.get(r.anio) || { anio: r.anio, sum: 0, count: 0 };
        prev.sum += r.valor;
        prev.count += 1;
        byYear.set(r.anio, prev);
      }
      const pts = [...byYear.values()]
        .sort((a, b) => a.anio - b.anio)
        .map((p) => ({ anio: p.anio, valor: isRate ? p.sum / p.count : p.sum }));
      const rawMin = Math.min(0, ...pts.map((p) => p.valor));
      const minV = rawMin < 0 ? rawMin * 1.12 : 0;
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
            title: (d) => `${d.anio}: ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
          }),
        ],
      });
    }

    // Barras horizontales con soporte completo para valores negativos (ej. Censo 2024 -0,1 %)
    const latestY = years.at(-1);
    const scoped = latestY ? rows.filter((r) => r.anio === latestY) : rows;
    const bars = scoped
      .map((r) => ({
        etiqueta: r.macrodistritoNombre || (r.desagregacion !== 'Total' ? r.desagregacion : `${r.anio || 'Valor'}`),
        valor: r.valor,
      }))
      .sort((a, b) => b.valor - a.valor)
      .slice(0, 12);
    if (!bars.length) return null;

    const domain = bars.map((b) => b.etiqueta);
    const rawMin = Math.min(...bars.map((b) => b.valor));
    const rawMax = Math.max(...bars.map((b) => b.valor));
    const hasNeg = rawMin < 0;
    const hasPos = rawMax > 0;
    const span = Math.max(Math.abs(rawMin), Math.abs(rawMax), 0.1);
    const domainMin = hasNeg ? rawMin - span * 0.45 : 0;
    const domainMax = hasPos ? rawMax * 1.18 : hasNeg ? span * 0.25 : 1;

    const posBars = bars.filter((b) => b.valor >= 0);
    const negBars = bars.filter((b) => b.valor < 0);
    const baseFill = sample.nivelTipo === 'departamental' ? PALETTE.ochre : PALETTE.navy;

    return Plot.plot({
      width,
      height: Math.max(180, bars.length * 28 + 38),
      marginLeft: compact ? 102 : 148,
      marginRight: 52,
      marginTop: 8,
      marginBottom: 28,
      style: PLOT_STYLE,
      x: { type: 'linear', domain: [domainMin, domainMax], grid: true, ticks: 4, tickFormat: fmtCompact, label: null },
      y: { type: 'band', domain, label: null, tickFormat: (d) => truncateLabel(d, compact ? 15 : 22) },
      marks: [
        Plot.ruleX([0], { stroke: PALETTE.borderStrong }),
        ...(posBars.length
          ? [
              Plot.barX(posBars, {
                x: 'valor',
                y: 'etiqueta',
                fill: baseFill,
                rx: 2,
                title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
              }),
              Plot.text(posBars, {
                x: 'valor',
                y: 'etiqueta',
                text: (d) => fmtNumberSmart(d.valor),
                dx: 5,
                textAnchor: 'start',
                fill: PALETTE.slate,
                fontSize: 11,
              }),
            ]
          : []),
        ...(negBars.length
          ? [
              Plot.barX(negBars, {
                x: 'valor',
                y: 'etiqueta',
                fill: PALETTE.terracotta,
                rx: 2,
                title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)} ${effectiveUnit}`,
              }),
              Plot.text(negBars, {
                x: 'valor',
                y: 'etiqueta',
                text: (d) => fmtNumberSmart(d.valor),
                dx: -5,
                textAnchor: 'end',
                fill: PALETTE.terracotta,
                fontSize: 11,
              }),
            ]
          : []),
      ],
    });
  });

  fedTemaSel?.addEventListener('change', () => {
    populateFedFuentes();
    main.redefine('fedTheme', [], () => fedTemaSel.value);
    main.redefine('fedSource', [], () => fedFuenteSel?.value || '');
    main.redefine('fedIndicator', [], () => fedIndSel?.value || '');
  });
  fedFuenteSel?.addEventListener('change', () => {
    populateFedIndicadores();
    main.redefine('fedSource', [], () => fedFuenteSel.value);
    main.redefine('fedIndicator', [], () => fedIndSel?.value || '');
  });
  fedIndSel?.addEventListener('change', () => {
    main.redefine('fedIndicator', [], () => fedIndSel.value);
  });

  // =========================================================================
  // PANEL 3: CONTEXTO DEPARTAMENTAL Y NACIONAL (2 celdas reactivas + Inspector)
  // =========================================================================
  main.define('ctxDeptState', ['indicadoresData', 'ctxDept'], (d, mode) => {
    if (mode === 'comex') {
      const pts = d.contextoSeries.comex.filter((row) => Number.isFinite(row.anio) && Number.isFinite(row.valor));
      const years = pts.map((row) => row.anio);
      const span = years.length ? `${Math.min(...years)}–${Math.max(...years)}` : '';
      if (ctxDeptSub) ctxDeptSub.textContent = `Exportaciones e importaciones del departamento de La Paz (${span}, millones de USD).`;
      if (ctxDeptSrc) ctxDeptSrc.textContent = 'Fuente: Comercio Exterior de Bolivia (INE)';
      return { mode, pts };
    }
    const pts = (mode === 'ley348' ? d.contextoSeries.ley348 : d.contextoSeries.pibDepartamental).filter(
      (row) => Number.isFinite(row.anio) && Number.isFinite(row.valor),
    );
    const years = pts.map((row) => row.anio);
    const span = years.length ? `${Math.min(...years)}–${Math.max(...years)}` : '';
    if (ctxDeptSub) {
      ctxDeptSub.textContent =
        mode === 'ley348'
          ? `Causas ingresadas por delitos de la Ley 348 en el departamento de La Paz (${span}).`
          : 'Producto Interno Bruto a precios básicos del departamento de La Paz (Anuario GAMLP / INE).';
    }
    if (ctxDeptSrc) {
      ctxDeptSrc.textContent = mode === 'ley348' ? 'Fuente: Observatorio del Órgano Judicial' : 'Fuente: Anuario GAMLP / INE';
    }
    return { mode, pts };
  });

  defineResponsivePlotCell(ojs, ctxDeptHost, 'ctxDeptChart', ['ctxDeptState'], (width, { mode, pts }) => {
    if (!pts.length) return null;
    const years = pts.map((d) => d.anio);
    const maxV = Math.max(...pts.map((d) => d.valor), 1) * 1.12;

    if (mode === 'comex') {
      return Plot.plot({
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
      });
    }

    return Plot.plot({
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
    });
  });

  main.define('ctxNacState', ['indicadoresData', 'ctxNac'], (d, mode) => {
    if (mode === 'ipc') {
      const pts = d.contextoSeries.ipcBolivia.filter((row) => Number.isFinite(row.anio) && Number.isFinite(row.valor));
      if (ctxNacSub) ctxNacSub.textContent = 'Variación interanual del Índice de Precios al Consumidor (IPC) de Bolivia a 12 meses (%).';
      if (ctxNacSrc) ctxNacSrc.textContent = 'Fuente: Instituto Nacional de Estadística (INE)';
      return { mode, pts, cats: [], filtered: [] };
    }
    const pts = d.contextoSeries.pobrezaBolivia.filter(
      (row) => Number.isFinite(row.anio) && Number.isFinite(row.valor) && row.nivelTipo === 'nacional',
    );
    const cats = [...new Set(pts.map((row) => row.categoria))].slice(0, 4);
    const filtered = pts.filter((row) => cats.includes(row.categoria));
    if (ctxNacSub) ctxNacSub.textContent = 'Líneas de pobreza moderada y extrema en Bolivia urbana y rural (Bs/persona/mes).';
    if (ctxNacSrc) ctxNacSrc.textContent = 'Fuente: Anuario Estadístico GAMLP / INE';
    return { mode, pts, cats, filtered };
  });

  defineResponsivePlotCell(ojs, ctxNacHost, 'ctxNacChart', ['ctxNacState'], (width, { mode, pts, cats, filtered }) => {
    if (mode === 'ipc') {
      if (!pts.length) return null;
      const years = pts.map((d) => d.anio);
      const minV = Math.min(0, ...pts.map((d) => d.valor)) - 1;
      const maxV = Math.max(...pts.map((d) => d.valor), 5) * 1.15;
      return Plot.plot({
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
      });
    }

    if (!filtered.length) return null;
    const years = filtered.map((d) => d.anio);
    const maxV = Math.max(...filtered.map((d) => d.valor), 1) * 1.12;
    return Plot.plot({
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
    });
  });

  ctxDeptSel?.addEventListener('change', () => {
    main.redefine('ctxDept', [], () => ctxDeptSel.value);
  });
  ctxNacSel?.addEventListener('change', () => {
    main.redefine('ctxNac', [], () => ctxNacSel.value);
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initIndicadores, { once: true });
} else {
  initIndicadores();
}
