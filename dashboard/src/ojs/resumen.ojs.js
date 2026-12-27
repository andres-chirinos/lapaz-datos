/**
 * Vista 1 — Resumen (Observable JS Runtime + Inspector + Plot).
 * Renderiza 4 gráficos editoriales reactivos con escalas explícitas (0 advertencias de Plot).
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
import { fmtCompact, fmtDec, fmtInt } from '../lib/ui.js';

const MACRO_METRIC_META = {
  poblacionProyectada: {
    label: 'Población proyectada GAMLP 2025 (habitantes)',
    unit: 'hab.',
    decimals: 0,
    color: PALETTE.navy,
  },
  empresas: {
    label: 'Empresas formales registradas (SEPREC)',
    unit: 'empresas',
    decimals: 0,
    color: PALETTE.navy,
  },
  robos2025: {
    label: 'Denuncias por robo geolocalizadas (2025)',
    unit: 'casos',
    decimals: 0,
    color: PALETTE.terracotta,
  },
  precioM2Usd: {
    label: 'Precio mediano de venta inmobiliaria (USD/m²)',
    unit: 'USD/m²',
    decimals: 0,
    color: PALETTE.navyMid,
  },
};

async function initResumen() {
  const root = document.getElementById('resumen-root');
  if (!root) return;

  const data = await fetchJson('data/resumen.json');
  const ojs = createOjsRuntime();
  const { main } = ojs;

  const evoHost = document.getElementById('chart-resumen-evolucion');
  const evoSelect = document.getElementById('resumen-evo-select');
  const evoSubtitle = document.getElementById('resumen-evo-subtitle');
  const evoSource = document.getElementById('resumen-evo-source');
  const evoLatest = document.getElementById('resumen-evo-latest');

  const macroHost = document.getElementById('chart-resumen-macro');
  const macroSelect = document.getElementById('resumen-macro-select');
  const macroSubtitle = document.getElementById('resumen-macro-subtitle');

  const aireHost = document.getElementById('chart-resumen-aire');
  const censoHost = document.getElementById('chart-resumen-censo');

  // Celdas base de datos y estado reactivo en Observable Runtime
  main.define('resumenData', [], () => data);
  main.define('evolucionMetric', [], () => evoSelect?.value || 'residuos');
  main.define('macroMetric', [], () => macroSelect?.value || 'poblacionProyectada');

  // 1. Gráfico Evolución (celda reactiva + Inspector)
  main.define('evolucionSpec', ['resumenData', 'evolucionMetric'], (d, metricId) => {
    const spec = d.evolucionSeries.find((s) => s.id === metricId) || d.evolucionSeries[0];
    const points = (spec?.puntos || []).filter(
      (pt) => Number.isFinite(Number(pt.anio)) && Number.isFinite(Number(pt.valor)),
    );
    const last = points.at(-1);

    if (evoSubtitle && spec) {
      const firstYear = points[0]?.anio ?? '';
      const lastYear = last?.anio ?? '';
      evoSubtitle.textContent = `${spec.label} (${firstYear}–${lastYear}).`;
    }
    if (evoSource && spec) evoSource.textContent = `Fuente: ${spec.fuente}`;
    if (evoLatest && last && spec) {
      evoLatest.textContent = `${last.anio}: ${fmtInt(last.valor)} ${spec.unidad}`;
    }

    return { spec, points };
  });

  defineResponsivePlotCell(ojs, evoHost, 'evolucionChart', ['evolucionSpec'], (width, { spec, points }) => {
    if (!points.length || !spec) return null;
    const compact = width < 460;
    const minY = 0;
    const maxY = Math.max(...points.map((d) => d.valor), 1) * 1.1;
    const years = points.map((d) => d.anio);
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
        ticks: compact ? 5 : 8,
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
          fill: PALETTE.navy,
          fillOpacity: 0.1,
        }),
        Plot.lineY(points, {
          x: 'anio',
          y: 'valor',
          stroke: PALETTE.navy,
          strokeWidth: 2,
        }),
        Plot.dot(points, {
          x: 'anio',
          y: 'valor',
          r: 3,
          fill: PALETTE.navy,
          stroke: PALETTE.surface,
          strokeWidth: 1,
          title: (d) => `${d.anio}: ${fmtInt(d.valor)} ${spec.unidad}`,
        }),
      ],
    });
  });

  evoSelect?.addEventListener('change', () => {
    main.redefine('evolucionMetric', [], () => evoSelect.value);
  });

  // 2. Gráfico Macrodistritos (celda reactiva + Inspector)
  main.define('macroSpec', ['resumenData', 'macroMetric'], (d, metricKey) => {
    const spec = MACRO_METRIC_META[metricKey] || MACRO_METRIC_META.poblacionProyectada;
    const rows = d.macrodistritos
      .filter((row) => row[metricKey] !== null && Number.isFinite(Number(row[metricKey])))
      .sort((a, b) => Number(b[metricKey]) - Number(a[metricKey]));

    if (macroSubtitle) {
      macroSubtitle.textContent = `${spec.label} por macrodistrito.`;
    }

    return {
      metricKey,
      spec,
      rows,
      domainNames: rows.map((r) => r.nombre),
      maxVal: Math.max(...rows.map((r) => Number(r[metricKey])), 1),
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
      return Plot.plot({
        width,
        height: 280,
        marginLeft: compact ? 88 : 102,
        marginRight: compact ? 52 : 64,
        marginTop: 8,
        marginBottom: 28,
        style: PLOT_STYLE,
        x: {
          type: 'linear',
          domain: [0, maxVal * 1.18],
          grid: true,
          label: null,
          ticks: 4,
          tickFormat: fmtCompact,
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
            title: (d) => `${d.nombre} (${d.tipo}): ${fmtInt(d[metricKey])} ${spec.unit}`,
          }),
          Plot.text(rows, {
            x: metricKey,
            y: 'nombre',
            text: (d) => (spec.decimals > 0 ? fmtDec(d[metricKey], spec.decimals) : fmtInt(d[metricKey])),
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
      marginLeft: 42,
      marginRight: 16,
      marginTop: 12,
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
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initResumen, { once: true });
} else {
  initResumen();
}
