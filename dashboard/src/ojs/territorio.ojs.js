/**
 * Vista 3 — Territorio (Mapa vectorial offline 9↔23 + encuadre Urbano↔Municipio +
 * estaciones de aire + infraestructura cívica + panel de detalle + tabla ordenable +
 * gráfico de aire reactivo con Observable JS Runtime + Inspector).
 */

import { TERRITORIO_METRICS } from '../data/catalog.js';
import { renderTerritorioMap } from '../lib/map.js';
import { escapeHtml, fmtDec, fmtInt, initSortableTable, initTabBar } from '../lib/ui.js';
import { Plot, PALETTE, PLOT_STYLE, createOjsRuntime, defineResponsivePlotCell, fetchJson } from './runtime.js';

const METRICS_BY_ID = new Map(TERRITORIO_METRICS.map((m) => [m.id, m]));
const fmtPct = (v) =>
  v !== null && v !== undefined && Number.isFinite(Number(v)) ? `${fmtDec(v, 1)} %` : 'Sin dato';

async function initTerritorio() {
  const mapStage = document.getElementById('territorio-map-stage');
  if (!mapStage) return;

  const [territorioData, macroTopo, distTopo, stationsGeo, infraGeo] = await Promise.all([
    fetchJson('data/territorio.json'),
    fetchJson('data/geo/macrodistritos.topojson'),
    fetchJson('data/geo/distritos.topojson'),
    fetchJson('data/geo/estaciones_aire.geojson'),
    fetchJson('data/geo/infraestructura_lapaz.geojson'),
  ]);

  let schoolsGeo = null;
  let schoolsGeoPromise = null;

  const ensureSchoolsGeo = async () => {
    if (schoolsGeo) return schoolsGeo;
    if (!schoolsGeoPromise) {
      schoolsGeoPromise = fetchJson('data/geo/unidades_educativas.geojson')
        .then((geo) => {
          schoolsGeo = geo;
          return geo;
        })
        .catch((err) => {
          schoolsGeoPromise = null;
          throw err;
        });
    }
    return schoolsGeoPromise;
  };

  const legendEl = document.getElementById('territorio-map-legend');
  const levelTabs = document.getElementById('territorio-level-tabs');
  const levelBadge = document.getElementById('territorio-level-badge');
  const zoomGroup = document.getElementById('territorio-zoom-group');
  const metricSelect = document.getElementById('territorio-metric');
  const toggleAir = document.getElementById('toggle-aire');
  const toggleInfra = document.getElementById('toggle-infra');
  const toggleSchools = document.getElementById('toggle-escuelas');

  const detailAside = document.getElementById('territorio-detail');
  const detailBadge = document.getElementById('detail-badge');
  const detailName = document.getElementById('detail-name');
  const detailSub = document.getElementById('detail-sub');
  const detailFacts = document.getElementById('detail-facts');
  const detailActionWrap = document.getElementById('detail-action-wrap');

  const defaultDetailSnapshot = {
    badgeClass: detailBadge?.className || 'scope-badge scope-badge--municipal',
    badgeText: detailBadge?.textContent || 'Municipal',
    nameText: detailName?.textContent || 'Municipio de Nuestra Señora de La Paz',
    subText: detailSub?.textContent || '',
    factsHtml: detailFacts?.innerHTML || '',
  };

  const renderDefaultDetail = () => {
    if (detailAside) {
      delete detailAside.dataset.selectedUnitId;
      delete detailAside.dataset.selectedUnitName;
    }
    if (detailBadge) {
      detailBadge.className = defaultDetailSnapshot.badgeClass;
      detailBadge.textContent = defaultDetailSnapshot.badgeText;
    }
    if (detailName) detailName.textContent = defaultDetailSnapshot.nameText;
    if (detailSub) detailSub.textContent = defaultDetailSnapshot.subText;
    if (detailFacts) detailFacts.innerHTML = defaultDetailSnapshot.factsHtml;
    if (detailActionWrap) detailActionWrap.innerHTML = '';
  };

  const tableEl = document.getElementById('tbl-territorio');
  const tableSub = document.getElementById('territorio-table-sub');
  const sortStatus = document.getElementById('territorio-sort-status');
  const airChartHost = document.getElementById('chart-territorio-aire');

  const state = {
    level: 'macrodistritos',
    zoom: 'urbano',
    metricId: 'poblacionProyectada',
    showAir: true,
    showInfra: false,
    showSchools: false,
    selectedUnitId: null,
    selectedStationId: null,
  };

  // Observable JS Runtime + Inspector para el gráfico mensual de calidad del aire
  const ojs = createOjsRuntime();
  const { main } = ojs;
  main.define('airStationsData', [], () => territorioData.calidadAireMensual);
  main.define('selectedStationName', [], () => null);

  defineResponsivePlotCell(
    ojs,
    airChartHost,
    'territorioAireChart',
    ['airStationsData', 'selectedStationName'],
    (width, rawMensual, activeStation) => {
      const airPts = (rawMensual || [])
        .filter((d) => Number.isFinite(d.anio) && Number.isFinite(d.mes) && Number.isFinite(d.icaPromedio))
        .map((d) => ({ ...d, date: new Date(Date.UTC(d.anio, d.mes - 1, 1)) }));
      if (!airPts.length) return null;

      const stationDomain = [...new Set(airPts.map((d) => d.estacion))].sort((a, b) =>
        a.localeCompare(b, 'es'),
      );
      const stationPalette = [PALETTE.navy, PALETTE.terracotta, PALETTE.ochre, PALETTE.navyMid, PALETTE.slate];
      const stationRange = stationDomain.map((_, i) => stationPalette[i % stationPalette.length]);
      const maxIca = Math.max(...airPts.map((d) => d.icaPromedio), 110);
      const compact = width < 480;

      const marks = [
        Plot.ruleY([50], { stroke: PALETTE.navyMid, strokeDasharray: '4,3', strokeOpacity: 0.7 }),
        Plot.ruleY([100], { stroke: PALETTE.ochre, strokeDasharray: '4,3', strokeOpacity: 0.75 }),
      ];

      if (activeStation && stationDomain.includes(activeStation)) {
        const otherPts = airPts.filter((d) => d.estacion !== activeStation);
        const activePts = airPts.filter((d) => d.estacion === activeStation);
        if (otherPts.length) {
          marks.push(
            Plot.lineY(otherPts, {
              x: 'date',
              y: 'icaPromedio',
              stroke: 'estacion',
              strokeWidth: 1.4,
              strokeOpacity: 0.25,
            }),
            Plot.dot(otherPts, {
              x: 'date',
              y: 'icaPromedio',
              fill: 'estacion',
              fillOpacity: 0.25,
              r: 2,
              title: (d) => `${d.estacion} · ${d.mesNombre} ${d.anio}: ICA ${fmtDec(d.icaPromedio, 1)} (${d.calidad})`,
            }),
          );
        }
        if (activePts.length) {
          marks.push(
            Plot.lineY(activePts, {
              x: 'date',
              y: 'icaPromedio',
              stroke: 'estacion',
              strokeWidth: 2.5,
            }),
            Plot.dot(activePts, {
              x: 'date',
              y: 'icaPromedio',
              fill: 'estacion',
              r: 3,
              title: (d) => `${d.estacion} · ${d.mesNombre} ${d.anio}: ICA ${fmtDec(d.icaPromedio, 1)} (${d.calidad})`,
            }),
          );
        }
      } else {
        marks.push(
          Plot.lineY(airPts, { x: 'date', y: 'icaPromedio', stroke: 'estacion', strokeWidth: 1.8 }),
          Plot.dot(airPts, {
            x: 'date',
            y: 'icaPromedio',
            fill: 'estacion',
            r: 2.4,
            title: (d) => `${d.estacion} · ${d.mesNombre} ${d.anio}: ICA ${fmtDec(d.icaPromedio, 1)} (${d.calidad})`,
          }),
        );
      }

      return Plot.plot({
        width,
        height: compact ? 240 : 270,
        marginLeft: 46,
        marginRight: 18,
        marginTop: 28,
        marginBottom: 32,
        style: PLOT_STYLE,
        x: { type: 'utc', label: null, ticks: compact ? 5 : 9 },
        y: { type: 'linear', domain: [0, Math.ceil(maxIca / 10) * 10], grid: true, label: 'ICA mensual' },
        color: {
          type: 'categorical',
          domain: stationDomain,
          range: stationRange,
          legend: true,
        },
        marks,
      });
    },
  );

  const getActiveRows = () =>
    state.level === 'macrodistritos' ? territorioData.macrodistritos : territorioData.distritos;

  const updateZoomButtons = () => {
    if (!zoomGroup) return;
    for (const btn of zoomGroup.querySelectorAll('button[data-zoom]')) {
      btn.setAttribute('aria-pressed', btn.dataset.zoom === state.zoom ? 'true' : 'false');
    }
  };

  const syncMetricOptionsForLevel = () => {
    if (!metricSelect) return;
    for (const opt of metricSelect.options) {
      const onlyMacro = opt.dataset.scope === 'macrodistritos';
      opt.hidden = state.level === 'distritos' && onlyMacro;
      opt.disabled = state.level === 'distritos' && onlyMacro;
    }
    const activeOpt = [...metricSelect.options].find((o) => o.value === state.metricId);
    if (!activeOpt || activeOpt.disabled) {
      state.metricId = 'poblacionProyectada';
    }
    metricSelect.value = state.metricId;
  };

  const renderDetailForUnit = (unitId) => {
    const rows = getActiveRows();
    const row = rows.find((r) => String(r.codigo) === String(unitId));
    if (!row) return;

    if (detailAside) {
      detailAside.dataset.selectedUnitId = String(row.codigo);
      detailAside.dataset.selectedUnitName = row.nombre;
    }
    if (detailBadge) {
      detailBadge.className = `scope-badge ${row.tipo === 'Rural' ? 'scope-badge--departamental' : 'scope-badge--municipal'}`;
      detailBadge.textContent = row.tipo;
    }
    if (detailName) detailName.textContent = row.nombre;
    if (detailSub) {
      detailSub.textContent =
        state.level === 'macrodistritos'
          ? `Macrodistrito ${row.codigo} · ${row.numDistritos} ${row.numDistritos === 1 ? 'distrito municipal' : 'distritos municipales'} (${row.tipo.toLowerCase()}).`
          : `Macrodistrito ${row.macrodistritoNombre} · Subalcaldía ${row.subalcaldia} (${row.tipo.toLowerCase()}).`;
    }

    const precioTxt =
      row.precioM2Usd !== null && Number.isFinite(row.precioM2Usd)
        ? `${fmtInt(row.precioM2Usd)} USD/m²`
        : 'Sin dato';
    const estudiantesTxt =
      row.estudiantes2024 !== null && row.estudiantes2024 !== undefined && Number.isFinite(Number(row.estudiantes2024))
        ? `${fmtInt(row.estudiantes2024)} est.`
        : 'Sin dato';

    const extraRows =
      state.level === 'macrodistritos'
        ? `
          <dt>Desayuno escolar (2024)</dt><dd>${fmtInt(row.desayunoEscolar2024)} est.</dd>
          <dt>Luminarias nuevas (2024)</dt><dd>${fmtInt(row.luminariasNuevas2024)}</dd>
        `
        : '';

    if (detailFacts) {
      detailFacts.innerHTML = `
        <dt>Superficie geodésica</dt><dd>${fmtDec(row.superficieHa, 2)} ha</dd>
        <dt>Población proyectada (2025)</dt><dd>${fmtInt(row.poblacionProyectada)} hab.</dd>
        <dt>Empresas formales (SEPREC)</dt><dd>${fmtInt(row.empresas)}</dd>
        <dt>Puntos financieros (ASFI)</dt><dd>${fmtInt(row.puntosFinancieros)}</dd>
        <dt>Denuncias por robo (2025)</dt><dd>${fmtInt(row.robos2025)}</dd>
        <dt>Ofertas inmobiliarias</dt><dd>${fmtInt(row.ofertasInmobiliarias)}</dd>
        <dt>Precio mediano de venta</dt><dd>${precioTxt}</dd>
        <dt>Estaciones Mi Teleférico</dt><dd>${fmtInt(row.estacionesTeleferico)}</dd>
        <dt>Estaciones de servicio (ANH)</dt><dd>${fmtInt(row.estacionesCombustible)}</dd>
        <dt>Oficinas de justicia</dt><dd>${fmtInt(row.oficinasJusticia)}</dd>
        <dt>Unidades educativas</dt><dd>${fmtInt(row.unidadesEducativas)}</dd>
        <dt>Estudiantes (2024)</dt><dd>${estudiantesTxt}</dd>
        <dt>Internet escolar (%)</dt><dd>${fmtPct(row.ueInternetPct)}</dd>
        <dt>Laboratorios (%)</dt><dd>${fmtPct(row.ueLaboratorioPct)}</dd>
        ${extraRows}
      `;
    }

    if (detailActionWrap) {
      if (row.tipo === 'Rural' && state.zoom === 'urbano') {
        detailActionWrap.innerHTML = `<button type="button" class="editorial-btn" id="detail-switch-municipio">Ver en encuadre Municipio</button>`;
        document.getElementById('detail-switch-municipio')?.addEventListener('click', () => {
          state.zoom = 'municipio';
          updateZoomButtons();
          redrawMap();
          renderDetailForUnit(unitId);
        });
      } else {
        detailActionWrap.innerHTML = '';
      }
    }
  };

  const renderDetailForStation = (stationId) => {
    const st = territorioData.estacionesAire.find((s) => s.codigo === stationId);
    if (!st) return;

    if (detailAside) {
      detailAside.dataset.selectedUnitId = st.codigo;
      detailAside.dataset.selectedUnitName = st.nombre;
    }
    if (detailBadge) {
      detailBadge.className = 'scope-badge scope-badge--estacion';
      detailBadge.textContent = 'Estación';
    }
    if (detailName) detailName.textContent = st.nombre;
    if (detailSub) {
      detailSub.textContent = `${st.fuente} · Macrodistrito ${st.macrodistritoNombre}, Distrito ${st.distritoCodigo}.`;
    }
    if (detailFacts) {
      detailFacts.innerHTML = `
        <dt>ICA promedio histórico</dt><dd>${fmtDec(st.icaPromedio, 2)}</dd>
        <dt>Último registro ICA</dt><dd>${fmtDec(st.icaUltimo, 2)}</dd>
        <dt>Lecturas verificadas</dt><dd>${fmtInt(st.observaciones)}</dd>
        <dt>Cobertura temporal</dt><dd>${escapeHtml(st.fechaMin)} a ${escapeHtml(st.fechaMax)}</dd>
        <dt>Macrodistrito</dt><dd>${escapeHtml(st.macrodistritoNombre)}</dd>
        <dt>Distrito municipal</dt><dd>Distrito ${fmtInt(st.distritoCodigo)}</dd>
      `;
    }
    if (detailActionWrap) detailActionWrap.innerHTML = '';
  };

  const syncTableSelection = () => {
    if (!tableEl?.tBodies[0]) return;
    for (const tr of tableEl.tBodies[0].rows) {
      const match = state.selectedUnitId !== null && tr.dataset.unitId === String(state.selectedUnitId);
      tr.classList.toggle('is-selected', match);
      if (match) {
        tr.setAttribute('aria-current', 'true');
      } else {
        tr.removeAttribute('aria-current');
      }
    }
  };

  const selectUnit = (unitId, opts = {}) => {
    state.selectedUnitId = String(unitId);
    state.selectedStationId = null;
    main.redefine('selectedStationName', [], () => null);
    redrawMap(opts.fromKeyboard ? { type: 'unit', id: state.selectedUnitId } : null);
    renderDetailForUnit(unitId);
    syncTableSelection();
  };

  const selectStation = (stationId, opts = {}) => {
    state.selectedStationId = String(stationId);
    state.selectedUnitId = null;
    const st = territorioData.estacionesAire.find((s) => s.codigo === stationId);
    main.redefine('selectedStationName', [], () => st?.nombre ?? null);
    redrawMap(opts.fromKeyboard ? { type: 'station', id: state.selectedStationId } : null);
    renderDetailForStation(stationId);
    syncTableSelection();
  };

  const renderTable = () => {
    if (!tableEl) return;
    const isMacro = state.level === 'macrodistritos';
    const rows = [...getActiveRows()].sort((a, b) => (b.poblacionProyectada || 0) - (a.poblacionProyectada || 0));

    if (tableSub) {
      tableSub.textContent = isMacro
        ? `${fmtInt(rows.length)} macrodistritos ordenables por columna`
        : `${fmtInt(rows.length)} distritos municipales ordenables por columna`;
    }

    const cols = isMacro
      ? [
          { key: 'nombre', label: 'Macrodistrito', type: 'text' },
          { key: 'tipo', label: 'Tipo', type: 'text' },
          { key: 'superficieHa', label: 'Superficie (ha)', type: 'number', fmt: (v) => fmtDec(v, 1) },
          { key: 'poblacionProyectada', label: 'Población (2025)', type: 'number', fmt: fmtInt },
          { key: 'empresas', label: 'Empresas', type: 'number', fmt: fmtInt },
          { key: 'puntosFinancieros', label: 'Puntos ASFI', type: 'number', fmt: fmtInt },
          { key: 'robos2025', label: 'Robos (2025)', type: 'number', fmt: fmtInt },
          { key: 'precioM2Usd', label: 'Precio (USD/m²)', type: 'number', fmt: fmtInt },
          { key: 'unidadesEducativas', label: 'Unidades educativas', type: 'number', fmt: fmtInt },
          { key: 'estudiantes2024', label: 'Estudiantes (2024)', type: 'number', fmt: fmtInt },
          { key: 'ueInternetPct', label: 'Internet escolar (%)', type: 'number', fmt: fmtPct },
          { key: 'ueLaboratorioPct', label: 'Laboratorios (%)', type: 'number', fmt: fmtPct },
        ]
      : [
          { key: 'nombre', label: 'Distrito', type: 'text' },
          { key: 'macrodistritoNombre', label: 'Macrodistrito', type: 'text' },
          { key: 'subalcaldia', label: 'Subalcaldía', type: 'text' },
          { key: 'tipo', label: 'Tipo', type: 'text' },
          { key: 'superficieHa', label: 'Superficie (ha)', type: 'number', fmt: (v) => fmtDec(v, 1) },
          { key: 'poblacionProyectada', label: 'Población (2025)', type: 'number', fmt: fmtInt },
          { key: 'empresas', label: 'Empresas', type: 'number', fmt: fmtInt },
          { key: 'robos2025', label: 'Robos (2025)', type: 'number', fmt: fmtInt },
          { key: 'precioM2Usd', label: 'Precio (USD/m²)', type: 'number', fmt: fmtInt },
          { key: 'unidadesEducativas', label: 'Unidades educativas', type: 'number', fmt: fmtInt },
          { key: 'estudiantes2024', label: 'Estudiantes (2024)', type: 'number', fmt: fmtInt },
          { key: 'ueInternetPct', label: 'Internet escolar (%)', type: 'number', fmt: fmtPct },
          { key: 'ueLaboratorioPct', label: 'Laboratorios (%)', type: 'number', fmt: fmtPct },
        ];

    const theadHtml = `<tr>${cols
      .map(
        (c) => `<th scope="col" data-type="${c.type}" class="${c.type === 'number' ? 'num' : ''}">
          <button type="button" commandfor="tbl-territorio" command="--sort" aria-description="Ordenable">
            <span class="th-label">${escapeHtml(c.label)}</span>
            <span class="sort-indicator" aria-hidden="true"></span>
          </button>
        </th>`,
      )
      .join('')}</tr>`;

    const tbodyHtml = rows
      .map((r) => {
        const tds = cols
          .map((c, colIdx) => {
            const raw = r[c.key];
            const isNum = c.type === 'number';
            const dataVal = raw === null || raw === undefined ? '' : String(raw);
            const display = isNum ? (c.fmt ? c.fmt(raw) : fmtInt(raw)) : escapeHtml(raw ?? 'Sin dato');
            const cellContent =
              colIdx === 0
                ? `<button type="button" class="table-row-select-btn" data-unit-id="${r.codigo}">${display}</button>`
                : display;
            return `<td class="${isNum ? 'num' : ''}" data-value="${escapeHtml(dataVal)}">${cellContent}</td>`;
          })
          .join('');
        return `<tr data-unit-id="${r.codigo}" style="cursor:pointer">${tds}</tr>`;
      })
      .join('');

    tableEl.tHead.innerHTML = theadHtml;
    tableEl.tBodies[0].innerHTML = tbodyHtml;

    for (const tr of tableEl.tBodies[0].rows) {
      const btn = tr.querySelector('button.table-row-select-btn');
      btn?.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const id = btn.dataset.unitId || tr.dataset.unitId;
        if (id) selectUnit(id);
      });
      tr.addEventListener('click', () => {
        const id = tr.dataset.unitId;
        if (id) selectUnit(id);
      });
    }

    initSortableTable(tableEl, sortStatus);
    syncTableSelection();
  };

  const redrawMap = (restoreFocus = null) => {
    const metricSpec = METRICS_BY_ID.get(state.metricId) || TERRITORIO_METRICS[0];
    if (levelBadge) {
      levelBadge.className = `scope-badge ${
        state.level === 'macrodistritos' ? 'scope-badge--macrodistrito' : 'scope-badge--distrito-municipal'
      }`;
      levelBadge.textContent = state.level === 'macrodistritos' ? 'Macrodistrito' : 'Distrito municipal';
    }
    renderTerritorioMap(mapStage, legendEl, {
      macroTopo,
      distTopo,
      macroRows: territorioData.macrodistritos,
      distRows: territorioData.distritos,
      stationsGeo,
      infraGeo,
      schoolsGeo,
      level: state.level,
      zoom: state.zoom,
      metricSpec,
      showAir: state.showAir,
      showInfra: state.showInfra,
      showSchools: state.showSchools,
      selectedUnitId: state.selectedUnitId,
      selectedStationId: state.selectedStationId,
      onSelectUnit: selectUnit,
      onSelectStation: selectStation,
      restoreFocus,
    });
  };

  // Pestañas Macrodistritos ↔ Distritos
  const levelCtrl = initTabBar(levelTabs, (tab) => {
    const nextLevel = tab.dataset.level;
    if (nextLevel === state.level) return;
    state.level = nextLevel;
    state.selectedUnitId = null;
    state.selectedStationId = null;
    renderDefaultDetail();
    main.redefine('selectedStationName', [], () => null);
    syncMetricOptionsForLevel();
    redrawMap();
    renderTable();
  });

  // Encuadre Urbano ↔ Municipio
  zoomGroup?.addEventListener('click', (ev) => {
    const btn = ev.target?.closest?.('button[data-zoom]');
    if (!btn) return;
    const nextZoom = btn.dataset.zoom;
    if (nextZoom === state.zoom) return;
    state.zoom = nextZoom;
    updateZoomButtons();
    redrawMap();
    if (state.selectedUnitId !== null) {
      renderDetailForUnit(state.selectedUnitId);
    }
  });

  metricSelect?.addEventListener('change', () => {
    state.metricId = metricSelect.value;
    redrawMap();
  });

  toggleAir?.addEventListener('change', () => {
    state.showAir = Boolean(toggleAir.checked);
    redrawMap();
  });

  toggleInfra?.addEventListener('change', () => {
    state.showInfra = Boolean(toggleInfra.checked);
    redrawMap();
  });

  toggleSchools?.addEventListener('change', async () => {
    const wantSchools = Boolean(toggleSchools.checked);
    state.showSchools = wantSchools;
    if (wantSchools && !schoolsGeo) {
      try {
        await ensureSchoolsGeo();
      } catch (err) {
        console.error(err);
        state.showSchools = false;
        toggleSchools.checked = false;
        return;
      }
      if (!state.showSchools) return;
    }
    redrawMap();
  });

  // Aplicar parámetros de URL del buscador global y de /metas/ si están presentes
  const params = new URLSearchParams(window.location.search);
  const urlNivel = params.get('nivel');
  const urlMetrica = params.get('metrica');
  const urlUnidad = params.get('unidad');
  const urlEstacion = params.get('estacion');

  if (urlNivel === 'distritos') {
    levelCtrl?.activateByValue('level', 'distritos');
  }

  if (urlMetrica && METRICS_BY_ID.has(urlMetrica)) {
    state.metricId = urlMetrica;
  } else if (urlMetrica === 'estacionesAire') {
    state.showAir = true;
    if (toggleAir) toggleAir.checked = true;
  }

  syncMetricOptionsForLevel();
  updateZoomButtons();
  redrawMap();
  renderTable();

  if (urlEstacion) {
    selectStation(urlEstacion);
  } else if (urlUnidad) {
    selectUnit(urlUnidad);
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initTerritorio, { once: true });
} else {
  initTerritorio();
}
