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
};

async function initResumen() {
  const root = document.getElementById('resumen-root');
  if (!root) return;

  const data = await fetchJson('data/resumen.json');
  const ojs = createOjsRuntime();
  const { main } = ojs;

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
  const censoHost = document.getElementById('chart-resumen-censo');
  const metasHost = document.getElementById('chart-resumen-metas');

  // Celdas base de datos y estado reactivo en Observable Runtime
  main.define('resumenData', [], () => data);
  main.define('evolucionMetric', [], () => evoSelect?.value || data.evolucionSeries?.[0]?.id || 'residuos');
  main.define('macroMetric', [], () => macroSelect?.value || data.macroSeries?.[0]?.id || 'poblacionProyectada');

  // 1. Gráfico Evolución (celda reactiva + Inspector)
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
    const lineColor = /nacional/i.test(spec.ambito || '') ? PALETTE.terracotta : PALETTE.navy;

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

  // 2. Gráfico Macrodistritos (celda reactiva + Inspector, metadatos dinámicos desde resumen.json)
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

  // 3. Gráfico Calidad del Aire mensual (celda reactiva + Inspector, dominio dinámico)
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

  // 4. Gráfico Censo Servicios y Conectividad (celda reactiva + Inspector)
  defineResponsivePlotCell(ojs, censoHost, 'censoChart', ['resumenData'], (width, d) => {
    const censoRows = d.censoServicios.filter((row) => Number.isFinite(row.valor));
    if (!censoRows.length) return null;
    const censoDomain = censoRows.map((row) => row.etiqueta);
    const compact = width < 460;

    return Plot.plot({
      width,
      height: 275,
      marginLeft: compact ? 116 : 144,
      marginRight: 48,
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
        domain: censoDomain,
        label: null,
        tickFormat: (v) => truncateLabel(v, compact ? 17 : 22),
      },
      marks: [
        Plot.barX(censoRows, {
          x: 'valor',
          y: 'etiqueta',
          fill: PALETTE.navy,
          rx: 2,
          title: (row) => `${row.etiqueta}: ${fmtDec(row.valor, 1)} %`,
        }),
        Plot.text(censoRows, {
          x: 'valor',
          y: 'etiqueta',
          text: (row) => `${fmtDec(row.valor, 1)} %`,
          dx: 5,
          textAnchor: 'start',
          fill: PALETTE.slate,
          fontSize: 11,
        }),
      ],
    });
  });

  // 5. Gráfico Metas (cobertura apilada por desafío D1–D5)
  defineResponsivePlotCell(ojs, metasHost, 'metasChart', ['resumenData'], (width, d) => {
    const list = d.metasResumen || [];
    if (!list.length) return null;
    const compact = width < 460;

    const stacked = [];
    const yDomain = list.map((m) => `${m.id} · ${m.tituloCorto}`);
    let maxTotal = 1;
    for (const m of list) {
      const label = `${m.id} · ${m.tituloCorto}`;
      const c = Number(m.conDatos || 0);
      const f = Number(m.fuenteCandidata || 0);
      const b = Number(m.brecha || 0);
      maxTotal = Math.max(maxTotal, c + f + b);
      if (c > 0) stacked.push({ desafio: label, estado: 'Con datos', x0: 0, x1: c, cantidad: c, total: m.total });
      if (f > 0) stacked.push({ desafio: label, estado: 'Fuente candidata', x0: c, x1: c + f, cantidad: f, total: m.total });
      if (b > 0) stacked.push({ desafio: label, estado: 'Brecha', x0: c + f, x1: c + f + b, cantidad: b, total: m.total });
    }

    return Plot.plot({
      width,
      height: compact ? 220 : 210,
      marginLeft: compact ? 104 : 134,
      marginRight: 22,
      marginTop: 8,
      marginBottom: 28,
      style: PLOT_STYLE,
      x: {
        type: 'linear',
        domain: [0, Math.ceil(maxTotal * 1.05)],
        grid: true,
        label: null,
        tickFormat: (v) => fmtInt(v),
      },
      y: {
        type: 'band',
        domain: yDomain,
        label: null,
        tickFormat: (v) => truncateLabel(v, compact ? 15 : 20),
      },
      color: {
        type: 'categorical',
        domain: ['Con datos', 'Fuente candidata', 'Brecha'],
        range: [PALETTE.navy, PALETTE.ochre, PALETTE.borderStrong],
        legend: true,
      },
      marks: [
        Plot.barX(stacked, {
          x1: 'x0',
          x2: 'x1',
          y: 'desafio',
          fill: 'estado',
          insetTop: 2,
          insetBottom: 2,
          title: (row) => `${row.desafio} · ${row.estado}: ${fmtInt(row.cantidad)} de ${fmtInt(row.total)}`,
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
