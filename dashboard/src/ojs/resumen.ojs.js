/**
 * Vista 1 — Resumen (Observable JS Runtime + Inspector + Plot).
 * Renderiza 5 gráficos editoriales reactivos con escalas explícitas (0 advertencias de Plot).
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
import { fmtCompact, fmtDec, fmtInt, fmtNumberSmart } from '../lib/ui.js';

const MACRO_COLORS = {
  poblacionProyectada: PALETTE.navy,
  empresas: PALETTE.navy,
  robos2025: PALETTE.terracotta,
  precioM2Usd: PALETTE.navyMid,
  estudiantes2024: PALETTE.navy,
  ueInternetPct: PALETTE.navyMid,
  ueLaboratorioPct: PALETTE.ochre,
};

async function initResumen() {
  const root = document.getElementById('resumen-root');
  if (!root) return;

  const data = await fetchJson('data/resumen.json');
  const ojs = createOjsRuntime();
  const { main } = ojs;

  const metasHost = document.getElementById('chart-resumen-metas');
  const metasFilter = document.getElementById('resumen-metas-filter');
  const metasCaption = document.getElementById('resumen-metas-caption');

  const evoHost = document.getElementById('chart-resumen-evolucion');
  const evoSelect = document.getElementById('resumen-evo-select');
  const evoBadge = document.getElementById('resumen-evo-badge');
  const evoSubtitle = document.getElementById('resumen-evo-subtitle');
  const evoSource = document.getElementById('resumen-evo-source');
  const evoLatest = document.getElementById('resumen-evo-latest');

  const macroHost = document.getElementById('chart-resumen-macro');
  const macroSelect = document.getElementById('resumen-macro-select');
  const macroSubtitle = document.getElementById('resumen-macro-subtitle');

  const aireHost = document.getElementById('chart-resumen-aire');
  const seguridadHost = document.getElementById('chart-resumen-seguridad');

  // Celdas base de datos y estado reactivo en Observable Runtime
  main.define('resumenData', [], () => data);
  main.define('metasFilterId', [], () => metasFilter?.value || 'todas');
  main.define('evolucionMetric', [], () => evoSelect?.value || data.evolucionSeries?.[0]?.id || 'residuos');
  main.define('macroMetric', [], () => macroSelect?.value || data.macroSeries?.[0]?.id || 'empresas');

  // 1. Gráfico Metas: brechas y logros ciudadanos en escala 0–100 % (D1–D5)
  main.define('metasBenchmarkSpec', ['resumenData', 'metasFilterId'], (d, filterId) => {
    const all = (d.metasBenchmarks || []).filter((r) => Number.isFinite(Number(r.valor)));
    const rows = filterId && filterId !== 'todas' ? all.filter((r) => r.desafio === filterId) : all;

    if (metasCaption) {
      if (filterId && filterId !== 'todas') {
        const metaInfo = (d.metasTablero || []).find((m) => m.id === filterId);
        const title = metaInfo ? `${metaInfo.id} · ${metaInfo.tituloCorto}` : filterId;
        metasCaption.textContent = `Indicadores ciudadanos verificados de ${title} en escala 0–100 % (${rows.length} indicadores).`;
      } else {
        metasCaption.textContent =
          'Indicadores ciudadanos en escala 0–100 % ordenados de mayor brecha a mayor cobertura (líneas de referencia: 50 % y 80 %).';
      }
    }

    return {
      rows,
      domainY: rows.map((r) => r.etiqueta),
    };
  });

  defineResponsivePlotCell(
    ojs,
    metasHost,
    'metasChart',
    ['metasBenchmarkSpec'],
    (width, { rows, domainY }) => {
      if (!rows.length) return null;
      const compact = width < 560;
      const rowHeight = compact ? 27 : 25;
      const height = Math.max(150, rows.length * rowHeight + 48);

      return Plot.plot({
        width,
        height,
        marginLeft: compact ? 156 : 252,
        marginRight: 52,
        marginTop: 8,
        marginBottom: 28,
        style: PLOT_STYLE,
        x: {
          type: 'linear',
          domain: [0, 108],
          grid: true,
          label: null,
          ticks: [0, 25, 50, 75, 100],
          tickFormat: (v) => `${v} %`,
        },
        y: {
          type: 'band',
          domain: domainY,
          label: null,
          tickFormat: (v) => truncateLabel(v, compact ? 24 : 38),
        },
        color: {
          type: 'categorical',
          domain: ['Prioridad (< 50 %)', 'En progreso (50–79 %)', 'Cobertura alta (≥ 80 %)'],
          range: [PALETTE.terracotta, PALETTE.ochre, PALETTE.navy],
          legend: true,
        },
        marks: [
          Plot.ruleX([50], { stroke: PALETTE.terracotta, strokeDasharray: '3,3', strokeOpacity: 0.45 }),
          Plot.ruleX([80], { stroke: PALETTE.navy, strokeDasharray: '3,3', strokeOpacity: 0.35 }),
          Plot.barX(rows, {
            x: (d) => Math.max(d.valor, 0.4),
            y: 'etiqueta',
            fill: 'estado',
            rx: 2,
            insetTop: 2,
            insetBottom: 2,
            title: (row) => `${row.etiqueta}: ${fmtDec(row.valor, 1)} % · ${row.detalle} (${row.fuente})`,
          }),
          Plot.text(rows, {
            x: (d) => Math.max(d.valor, 0.4),
            y: 'etiqueta',
            text: (row) => `${fmtDec(row.valor, 1)} %`,
            dx: 6,
            textAnchor: 'start',
            fill: (row) => (row.valor < 50 ? PALETTE.terracotta : PALETTE.slate),
            fontSize: 11,
            fontWeight: (row) => (row.valor < 50 ? 600 : 400),
          }),
        ],
      });
    },
  );

  metasFilter?.addEventListener('change', () => {
    main.redefine('metasFilterId', [], () => metasFilter.value);
  });

  // 2. Gráfico Evolución (celda reactiva + Inspector)
  main.define('evolucionSpec', ['resumenData', 'evolucionMetric'], (d, metricId) => {
    const spec = d.evolucionSeries.find((s) => s.id === metricId) || d.evolucionSeries[0];
    const points = (spec?.puntos || []).filter(
      (pt) => Number.isFinite(Number(pt.anio)) && Number.isFinite(Number(pt.valor)),
    );
    const last = points.at(-1);

    if (evoBadge && spec) {
      const isNacional = /nacional/i.test(spec.ambito || '');
      const isDept = /departamental/i.test(spec.ambito || '');
      evoBadge.className = `scope-badge ${
        isNacional ? 'scope-badge--nacional' : isDept ? 'scope-badge--departamental' : 'scope-badge--municipal'
      }`;
      evoBadge.textContent = spec.ambito || 'Municipal';
    }

    if (evoSubtitle && spec) {
      const firstYear = points[0]?.anio ?? '';
      const lastYear = last?.anio ?? '';
      evoSubtitle.textContent = `${spec.label} (${firstYear}–${lastYear}).`;
    }
    if (evoSource && spec) evoSource.textContent = `Fuente: ${spec.fuente}`;
    if (evoLatest && last && spec) {
      evoLatest.textContent = `${last.anio}: ${fmtNumberSmart(last.valor)} ${spec.unidad}`;
    }

    return { spec, points };
  });

  defineResponsivePlotCell(ojs, evoHost, 'evolucionChart', ['evolucionSpec'], (width, { spec, points }) => {
    if (!points.length || !spec) return null;
    const compact = width < 460;
    const rawMin = Math.min(0, ...points.map((d) => Number(d.valor)));
    const minY = rawMin < 0 ? rawMin * 1.12 : 0;
    const maxY = Math.max(...points.map((d) => Number(d.valor)), 1) * 1.12;
    const years = points.map((d) => Number(d.anio));
    const lineColor = /nacional/i.test(spec.ambito || '') || spec.id === 'violenciaFamiliar' ? PALETTE.terracotta : PALETTE.navy;

    return Plot.plot({
      width,
      height: compact ? 240 : 280,
      marginLeft: compact ? 48 : 60,
      marginRight: 18,
      marginTop: 14,
      marginBottom: 34,
      style: PLOT_STYLE,
      x: {
        type: 'linear',
        domain: [Math.min(...years), Math.max(...years)],
        label: null,
        ticks: Math.min(new Set(years).size, compact ? 5 : 8),
        tickFormat: (d) => String(Math.round(d)),
      },
      y: {
        type: 'linear',
        domain: [minY, maxY],
        grid: true,
        label: null,
        tickFormat: fmtCompact,
      },
      marks: [
        Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
        Plot.areaY(points, {
          x: 'anio',
          y: 'valor',
          fill: lineColor,
          fillOpacity: 0.1,
        }),
        Plot.lineY(points, {
          x: 'anio',
          y: 'valor',
          stroke: lineColor,
          strokeWidth: 2,
        }),
        Plot.dot(points, {
          x: 'anio',
          y: 'valor',
          r: 3,
          fill: lineColor,
          stroke: PALETTE.surface,
          strokeWidth: 1,
          title: (d) => `${d.anio}: ${fmtNumberSmart(d.valor)} ${spec.unidad}`,
        }),
      ],
    });
  });

  evoSelect?.addEventListener('change', () => {
    main.redefine('evolucionMetric', [], () => evoSelect.value);
  });

  // 3. Gráfico Macrodistritos (celda reactiva + Inspector, metadatos dinámicos desde resumen.json)
  main.define('macroSpec', ['resumenData', 'macroMetric'], (d, metricKey) => {
    const metaRow = (d.macroSeries || []).find((m) => m.id === metricKey) || d.macroSeries?.[0] || {
      id: metricKey,
      label: metricKey,
      unit: '',
      decimals: 0,
    };
    const spec = {
      ...metaRow,
      color: MACRO_COLORS[metaRow.id] || PALETTE.navy,
    };
    const rows = d.macrodistritos
      .filter((row) => row[spec.id] !== null && Number.isFinite(Number(row[spec.id])))
      .sort((a, b) => Number(b[spec.id]) - Number(a[spec.id]));

    if (macroSubtitle) {
      const missingCount = d.macrodistritos.length - rows.length;
      const missingNote = missingCount > 0 ? ` (${missingCount} sin dato)` : '';
      macroSubtitle.textContent = `${spec.label} por macrodistrito${missingNote}.`;
    }

    const maxRaw = Math.max(...rows.map((r) => Number(r[spec.id])), 1);
    return {
      metricKey: spec.id,
      spec,
      rows,
      domainNames: rows.map((r) => r.nombre),
      maxVal: spec.unit === '%' ? Math.max(maxRaw * 1.16, 100) : maxRaw * 1.18,
    };
  });

  defineResponsivePlotCell(
    ojs,
    macroHost,
    'macroChart',
    ['macroSpec'],
    (width, { metricKey, spec, rows, domainNames, maxVal }) => {
      if (!rows.length) return null;
      const compact = width < 420;
      const fmtVal = (v) =>
        spec.unit === '%'
          ? `${fmtDec(v, spec.decimals ?? 1)} %`
          : spec.decimals > 0
            ? fmtDec(v, spec.decimals)
            : fmtInt(v);

      return Plot.plot({
        width,
        height: 280,
        marginLeft: compact ? 88 : 102,
        marginRight: compact ? 54 : 66,
        marginTop: 8,
        marginBottom: 28,
        style: PLOT_STYLE,
        x: {
          type: 'linear',
          domain: [0, maxVal],
          grid: true,
          label: null,
          ticks: 4,
          tickFormat: spec.unit === '%' ? (v) => `${v} %` : fmtCompact,
        },
        y: {
          type: 'band',
          domain: domainNames,
          label: null,
          tickFormat: (d) => truncateLabel(d, compact ? 13 : 16),
        },
        marks: [
          Plot.barX(rows, {
            x: metricKey,
            y: 'nombre',
            fill: (d) => (d.tipo === 'Rural' ? PALETTE.ochre : spec.color),
            rx: 2,
            title: (d) => `${d.nombre} (${d.tipo}): ${fmtVal(d[metricKey])}${spec.unit && spec.unit !== '%' ? ` ${spec.unit}` : ''}`,
          }),
          Plot.text(rows, {
            x: metricKey,
            y: 'nombre',
            text: (d) => fmtVal(d[metricKey]),
            dx: 5,
            textAnchor: 'start',
            fill: PALETTE.slate,
            fontSize: 11,
          }),
        ],
      });
    },
  );

  macroSelect?.addEventListener('change', () => {
    main.redefine('macroMetric', [], () => macroSelect.value);
  });

  // 4. Gráfico Calidad del Aire mensual — Meta D4
  defineResponsivePlotCell(ojs, aireHost, 'aireChart', ['resumenData'], (width, d) => {
    const airPoints = d.calidadAireMensual
      .filter((row) => Number.isFinite(row.anio) && Number.isFinite(row.mes) && Number.isFinite(row.icaPromedio))
      .map((row) => ({
        ...row,
        date: new Date(Date.UTC(row.anio, row.mes - 1, 1)),
      }));
    if (!airPoints.length) return null;

    const stationDomain = [...new Set(airPoints.map((row) => row.estacion))].sort((a, b) =>
      a.localeCompare(b, 'es'),
    );
    const stationPalette = [PALETTE.navy, PALETTE.terracotta, PALETTE.ochre, PALETTE.navyMid, PALETTE.slate];
    const stationRange = stationDomain.map((_, i) => stationPalette[i % stationPalette.length]);
    const airMax = Math.max(...airPoints.map((row) => row.icaPromedio), 110);
    const compact = width < 460;

    return Plot.plot({
      width,
      height: compact ? 250 : 275,
      marginLeft: 46,
      marginRight: 16,
      marginTop: 28,
      marginBottom: 32,
      style: PLOT_STYLE,
      x: {
        type: 'utc',
        label: null,
        ticks: compact ? 5 : 8,
      },
      y: {
        type: 'linear',
        domain: [0, Math.ceil(airMax / 10) * 10],
        grid: true,
        label: 'ICA',
      },
      color: {
        type: 'categorical',
        domain: stationDomain,
        range: stationRange,
        legend: true,
      },
      marks: [
        Plot.ruleY([50], { stroke: PALETTE.navyMid, strokeDasharray: '4,3', strokeOpacity: 0.7 }),
        Plot.ruleY([100], { stroke: PALETTE.ochre, strokeDasharray: '4,3', strokeOpacity: 0.75 }),
        Plot.lineY(airPoints, {
          x: 'date',
          y: 'icaPromedio',
          stroke: 'estacion',
          strokeWidth: 1.8,
        }),
        Plot.dot(airPoints, {
          x: 'date',
          y: 'icaPromedio',
          fill: 'estacion',
          r: 2.3,
          title: (row) => `${row.estacion} · ${row.mesNombre} ${row.anio}: ICA ${fmtDec(row.icaPromedio, 1)} (${row.calidad})`,
        }),
      ],
    });
  });

  // 5. Gráfico Seguridad ciudadana — Meta D3 (OBSCD municipal 2019–2025)
  defineResponsivePlotCell(ojs, seguridadHost, 'seguridadChart', ['resumenData'], (width, d) => {
    const pts = (d.seguridadSerie || []).filter(
      (row) => Number.isFinite(Number(row.anio)) && Number.isFinite(Number(row.valor)),
    );
    if (!pts.length) return null;

    const years = [...new Set(pts.map((r) => Number(r.anio)))].sort((a, b) => a - b);
    const categories = [
      'Violencia familiar',
      'Delitos contra la propiedad',
      'Delitos contra las personas',
      'Delitos contra la libertad sexual',
    ].filter((c) => pts.some((r) => r.categoria === c));
    const maxY = Math.max(...pts.map((r) => Number(r.valor)), 1) * 1.12;
    const compact = width < 460;

    return Plot.plot({
      width,
      height: compact ? 250 : 275,
      marginLeft: compact ? 46 : 54,
      marginRight: 18,
      marginTop: 18,
      marginBottom: 32,
      style: PLOT_STYLE,
      x: {
        type: 'linear',
        domain: [years[0], years.at(-1)],
        label: null,
        ticks: compact ? Math.min(years.length, 4) : years.length,
        tickFormat: (v) => String(Math.round(v)),
      },
      y: {
        type: 'linear',
        domain: [0, maxY],
        grid: true,
        label: null,
        tickFormat: fmtCompact,
      },
      color: {
        type: 'categorical',
        domain: categories,
        range: [PALETTE.terracotta, PALETTE.navy, PALETTE.ochre, PALETTE.navyMid].slice(0, categories.length),
        legend: true,
      },
      marks: [
        Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
        Plot.lineY(pts, {
          x: 'anio',
          y: 'valor',
          stroke: 'categoria',
          strokeWidth: 2,
        }),
        Plot.dot(pts, {
          x: 'anio',
          y: 'valor',
          fill: 'categoria',
          stroke: PALETTE.surface,
          strokeWidth: 1,
          r: 3,
          title: (row) => `${row.categoria} (${row.anio}): ${fmtInt(row.valor)} denuncias`,
        }),
      ],
    });
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initResumen, { once: true });
} else {
  initResumen();
}
