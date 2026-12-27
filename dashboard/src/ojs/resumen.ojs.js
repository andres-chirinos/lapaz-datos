/**
 * Vista 1 — Resumen (Observable Runtime + Plot).
 * Renderiza 4 gráficos editoriales responsivos con escalas explícitas (0 advertencias de Plot).
 */

import { Plot, PALETTE, PLOT_STYLE, createOjsRuntime, fetchJson, mountReactivePlot, truncateLabel } from './runtime.js';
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
  const { main } = createOjsRuntime(root);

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

  // 1. Gráfico Evolución (Observable Runtime cell)
  let activeEvoId = evoSelect?.value || 'residuos';
  let disposeEvo = () => {};

  const renderEvolucion = () => {
    disposeEvo();
    const spec = data.evolucionSeries.find((s) => s.id === activeEvoId) || data.evolucionSeries[0];
    const points = (spec?.puntos || []).filter(
      (d) => Number.isFinite(Number(d.anio)) && Number.isFinite(Number(d.valor)),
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

    disposeEvo = mountReactivePlot(evoHost, (width) => {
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
  };

  renderEvolucion();
  evoSelect?.addEventListener('change', () => {
    activeEvoId = evoSelect.value;
    renderEvolucion();
  });

  // 2. Gráfico Macrodistritos
  let activeMacroKey = macroSelect?.value || 'poblacionProyectada';
  let disposeMacro = () => {};

  const renderMacro = () => {
    disposeMacro();
    const spec = MACRO_METRIC_META[activeMacroKey] || MACRO_METRIC_META.poblacionProyectada;
    const rows = data.macrodistritos
      .filter((d) => d[activeMacroKey] !== null && Number.isFinite(Number(d[activeMacroKey])))
      .sort((a, b) => Number(b[activeMacroKey]) - Number(a[activeMacroKey]));

    if (macroSubtitle) {
      macroSubtitle.textContent = `${spec.label} por macrodistrito.`;
    }

    const domainNames = rows.map((r) => r.nombre);
    const maxVal = Math.max(...rows.map((r) => Number(r[activeMacroKey])), 1);

    disposeMacro = mountReactivePlot(macroHost, (width) => {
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
            x: activeMacroKey,
            y: 'nombre',
            fill: (d) => (d.tipo === 'Rural' ? PALETTE.ochre : spec.color),
            rx: 2,
            title: (d) => `${d.nombre} (${d.tipo}): ${fmtInt(d[activeMacroKey])} ${spec.unit}`,
          }),
          Plot.text(rows, {
            x: activeMacroKey,
            y: 'nombre',
            text: (d) => (spec.decimals > 0 ? fmtDec(d[activeMacroKey], spec.decimals) : fmtInt(d[activeMacroKey])),
            dx: 5,
            textAnchor: 'start',
            fill: PALETTE.slate,
            fontSize: 11,
          }),
        ],
      });
    });
  };

  renderMacro();
  macroSelect?.addEventListener('change', () => {
    activeMacroKey = macroSelect.value;
    renderMacro();
  });

  // 3. Gráfico Calidad del Aire mensual (2016–2026)
  const airPoints = data.calidadAireMensual
    .filter((d) => Number.isFinite(d.anio) && Number.isFinite(d.mes) && Number.isFinite(d.icaPromedio))
    .map((d) => ({
      ...d,
      date: new Date(Date.UTC(d.anio, d.mes - 1, 1)),
    }));
  const stationDomain = ['Garaje Municipal', 'Hospital Los Pinos', 'La Paz (SIARH)'];
  const airMax = Math.max(...airPoints.map((d) => d.icaPromedio), 110);

  mountReactivePlot(aireHost, (width) => {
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
        range: [PALETTE.navy, PALETTE.terracotta, PALETTE.ochre],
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
          title: (d) => `${d.estacion} · ${d.mesNombre} ${d.anio}: ICA ${fmtDec(d.icaPromedio, 1)} (${d.calidad})`,
        }),
      ],
    });
  });

  // 4. Gráfico Censo 2024 Servicios y Conectividad (%)
  const censoRows = data.censoServicios.filter((d) => Number.isFinite(d.valor));
  const censoDomain = censoRows.map((d) => d.etiqueta);

  mountReactivePlot(censoHost, (width) => {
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
        tickFormat: (d) => `${d} %`,
      },
      y: {
        type: 'band',
        domain: censoDomain,
        label: null,
        tickFormat: (d) => truncateLabel(d, compact ? 17 : 22),
      },
      marks: [
        Plot.barX(censoRows, {
          x: 'valor',
          y: 'etiqueta',
          fill: PALETTE.navy,
          rx: 2,
          title: (d) => `${d.etiqueta}: ${fmtDec(d.valor, 1)} %`,
        }),
        Plot.text(censoRows, {
          x: 'valor',
          y: 'etiqueta',
          text: (d) => `${fmtDec(d.valor, 1)} %`,
          dx: 5,
          textAnchor: 'start',
          fill: PALETTE.slate,
          fontSize: 11,
        }),
      ],
    });
  });

  // Registrar estado en Observable Runtime para compatibilidad reactiva
  main.define('resumenData', [], () => data);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initResumen, { once: true });
} else {
  initResumen();
}
