/**
 * Mapa vectorial 100% offline de Nuestra Señora de La Paz (D3-geo + TopoJSON).
 *
 * Invariantes clave:
 *  - Nivel `macrodistritos`: siempre renderiza exactamente 9 <path class="map-unit">.
 *  - Nivel `distritos`: siempre renderiza exactamente 23 <path class="map-unit">.
 *  - Encuadre `urbano` vs `municipio`: mantiene los 9/23 <path> en el DOM con <clipPath>
 *    y reajusta `geoMercator().fitExtent()` incluyendo las 3 estaciones de aire para que
 *    La Paz (SIARH) quede dentro del encuadre urbano.
 *  - Accesibilidad completa: cada polígono y estación admite clic y teclado (Enter / Espacio).
 */

import * as d3 from 'd3';
import { feature } from 'topojson-client';
import { fmtDec, fmtInt } from './ui.js';

const RAMPS = Object.freeze({
  navy: ['#EBF2F6', '#C5DCE9', '#8EB7CF', '#4D85A7', '#1D4E6E'],
  terracotta: ['#F9ECEA', '#EBC5BF', '#DB968B', '#CA6B5C', '#B84A39'],
});

const NO_DATA_FILL = '#F4F3EF';

function formatMetricValue(value, metricSpec) {
  if (value === null || value === undefined || !Number.isFinite(Number(value))) {
    return 'Sin dato';
  }
  const num = Number(value);
  const formatted = metricSpec.decimals > 0 ? fmtDec(num, metricSpec.decimals) : fmtInt(num);
  return metricSpec.unit ? `${formatted} ${metricSpec.unit}` : formatted;
}

function stationColor(ica) {
  if (!Number.isFinite(Number(ica))) return '#5A626A';
  if (ica <= 50) return '#1D4E6E';
  if (ica <= 100) return '#C27D2C';
  return '#B84A39';
}

export function renderTerritorioMap(container, legendContainer, options) {
  const {
    macroTopo,
    distTopo,
    macroRows,
    distRows,
    stationsGeo,
    infraGeo,
    schoolsGeo = null,
    level,
    zoom,
    metricSpec,
    showAir,
    showInfra,
    showSchools = false,
    selectedUnitId,
    selectedStationId,
    onSelectUnit,
    onSelectStation,
    restoreFocus = null,
  } = options;

  const width = 680;
  const height = 520;
  const pad = 22;

  const isMacro = level === 'macrodistritos';
  const topo = isMacro ? macroTopo : distTopo;
  const objName = isMacro ? 'macrodistritos' : 'distritos';
  const fc = feature(topo, topo.objects[objName]);
  const features = fc.features;

  const rowMap = new Map(
    (isMacro ? macroRows : distRows).map((r) => [String(r.codigo), r]),
  );

  const getId = (f) => String(isMacro ? f.properties.cod_macro : f.properties.cod_distrito);
  const getName = (f) => String(f.properties.nombre);
  const getTipo = (f) => String(f.properties.tipo || 'Urbano');

  // Fit target: Urbano incluye las 3 estaciones de aire para no recortar SIARH (-68.018835)
  const urbanFeatures = features.filter((f) => getTipo(f) === 'Urbano');
  const fitFeatures =
    zoom === 'urbano'
      ? [...urbanFeatures, ...(stationsGeo?.features || [])]
      : features;

  const projection = d3.geoMercator().fitExtent(
    [
      [pad, pad],
      [width - pad, height - pad],
    ],
    { type: 'FeatureCollection', features: fitFeatures },
  );
  const pathGen = d3.geoPath(projection);

  // Escala cuantitativa de 5 pasos editoriales
  const values = features
    .map((f) => {
      const row = rowMap.get(getId(f));
      const v = row?.[metricSpec.id];
      return v !== null && v !== undefined && Number.isFinite(Number(v)) ? Number(v) : null;
    })
    .filter((v) => v !== null);

  const minVal = values.length ? Math.min(...values) : 0;
  const maxVal = values.length ? Math.max(...values) : 1;
  const ramp = RAMPS[metricSpec.palette] || RAMPS.navy;
  const domainMax = maxVal > minVal ? maxVal : minVal + 1;
  const scale = d3.scaleQuantize().domain([minVal, domainMax]).range(ramp);

  // Construir SVG limpio
  const unitLabel = isMacro
    ? `${fmtInt(features.length)} macrodistritos`
    : `${fmtInt(features.length)} distritos municipales`;
  const svg = d3
    .create('svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('class', 'territorio-map-svg')
    .attr('role', 'img')
    .attr(
      'aria-label',
      `Mapa vectorial offline de ${unitLabel} de La Paz (${zoom === 'urbano' ? 'encuadre urbano' : 'municipio completo'})`,
    );

  const clipId = `map-clip-${level}`;
  svg
    .append('defs')
    .append('clipPath')
    .attr('id', clipId)
    .append('rect')
    .attr('x', 0)
    .attr('y', 0)
    .attr('width', width)
    .attr('height', height);

  const rootG = svg.append('g').attr('clip-path', `url(#${clipId})`);

  // Capa de polígonos (siempre 9 en macrodistritos, 23 en distritos)
  const unitsG = rootG.append('g').attr('class', 'map-units-layer');
  for (const f of features) {
    const unitId = getId(f);
    const unitName = getName(f);
    const unitTipo = getTipo(f);
    const row = rowMap.get(unitId);
    const rawVal = row?.[metricSpec.id];
    const hasVal = rawVal !== null && rawVal !== undefined && Number.isFinite(Number(rawVal));
    const fill = hasVal ? scale(Number(rawVal)) : NO_DATA_FILL;
    const isSelected = String(selectedUnitId ?? '') === unitId;
    const formattedVal = formatMetricValue(rawVal, metricSpec);

    const p = unitsG
      .append('path')
      .attr('d', pathGen(f))
      .attr('class', 'map-unit')
      .attr('fill', fill)
      .attr('stroke', isSelected ? '#16181A' : '#FFFFFF')
      .attr('stroke-width', isSelected ? 2.2 : isMacro ? 1.1 : 0.85)
      .attr('tabindex', '0')
      .attr('role', 'button')
      .attr('aria-pressed', isSelected ? 'true' : 'false')
      .attr('aria-label', `${unitName} (${unitTipo}): ${formattedVal}`)
      .attr('data-unit-id', unitId)
      .attr('data-unit-name', unitName)
      .attr('data-unit-level', level)
      .attr('data-unit-tipo', unitTipo);

    p.append('title').text(`${unitName} (${unitTipo}) · ${metricSpec.label}: ${formattedVal}`);

    p.on('click', () => onSelectUnit(unitId, { fromKeyboard: false }));
    p.on('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        onSelectUnit(unitId, { fromKeyboard: true });
      }
    });
  }

  // Etiquetas sutiles en modo Macrodistritos para orientación editorial
  if (isMacro) {
    const labelsG = rootG.append('g').attr('class', 'map-labels-layer').attr('pointer-events', 'none');
    for (const f of features) {
      const tipo = getTipo(f);
      if (zoom === 'urbano' && tipo !== 'Urbano') continue;
      const [cx, cy] = pathGen.centroid(f);
      if (!Number.isFinite(cx) || !Number.isFinite(cy)) continue;
      labelsG
        .append('text')
        .attr('x', cx)
        .attr('y', cy)
        .attr('text-anchor', 'middle')
        .attr('dominant-baseline', 'central')
        .attr('font-size', zoom === 'urbano' ? 11 : 9.5)
        .attr('font-weight', 600)
        .attr('fill', '#16181A')
        .attr('stroke', 'rgba(255,255,255,0.88)')
        .attr('stroke-width', 3)
        .attr('paint-order', 'stroke')
        .text(getName(f));
    }
  }

  // Capa opcional de unidades educativas (estrictamente pointer-events="none")
  if (showSchools && schoolsGeo?.features?.length) {
    const schoolsG = rootG.append('g').attr('class', 'map-schools-layer').attr('pointer-events', 'none');
    const schoolRadius = zoom === 'municipio' ? 2.1 : 2.8;
    for (const sch of schoolsGeo.features) {
      const coords = sch.geometry?.coordinates;
      if (!coords) continue;
      const projected = projection(coords);
      if (!projected || !Number.isFinite(projected[0]) || !Number.isFinite(projected[1])) continue;
      const [px, py] = projected;
      schoolsG
        .append('circle')
        .attr('class', 'map-school-point')
        .attr('cx', px.toFixed(1))
        .attr('cy', py.toFixed(1))
        .attr('r', schoolRadius)
        .attr('fill', '#5A626A')
        .attr('fill-opacity', 0.78)
        .attr('stroke', '#FFFFFF')
        .attr('stroke-width', 0.75);
    }
  }

  // Capa opcional de infraestructura cívica (29 puntos: 19 Teleférico + 10 Justicia)
  if (showInfra && infraGeo?.features?.length) {
    const infraG = rootG.append('g').attr('class', 'map-infra-layer').attr('pointer-events', 'none');
    for (const pt of infraGeo.features) {
      const coords = pt.geometry?.coordinates;
      if (!coords) continue;
      const projected = projection(coords);
      if (!projected || !Number.isFinite(projected[0]) || !Number.isFinite(projected[1])) continue;
      const [px, py] = projected;
      const tipo = pt.properties?.tipo || '';
      const nombre = pt.properties?.nombre || '';
      const entidad = pt.properties?.linea_o_entidad || '';
      const isTeleferico = tipo.toLowerCase().includes('telef');

      const g = infraG
        .append('g')
        .attr('class', 'map-infra-point')
        .attr('data-infra-tipo', tipo)
        .attr('transform', `translate(${px.toFixed(1)}, ${py.toFixed(1)})`);

      if (isTeleferico) {
        g.append('rect')
          .attr('x', -3.5)
          .attr('y', -3.5)
          .attr('width', 7)
          .attr('height', 7)
          .attr('transform', 'rotate(45)')
          .attr('fill', '#1D4E6E')
          .attr('stroke', '#FFFFFF')
          .attr('stroke-width', 1);
      } else {
        g.append('circle')
          .attr('r', 4)
          .attr('fill', '#C27D2C')
          .attr('stroke', '#FFFFFF')
          .attr('stroke-width', 1);
      }
      g.append('title').text(`${nombre} · ${tipo} (${entidad})`);
    }
  }

  // Capa de estaciones de calidad del aire (3 puntos verificados)
  if (showAir && stationsGeo?.features?.length) {
    const airG = rootG.append('g').attr('class', 'map-stations-layer');
    for (const st of stationsGeo.features) {
      const coords = st.geometry?.coordinates;
      if (!coords) continue;
      const projected = projection(coords);
      if (!projected || !Number.isFinite(projected[0]) || !Number.isFinite(projected[1])) continue;
      const [px, py] = projected;
      const stId = String(st.properties?.estacion_id || '');
      const stName = String(st.properties?.nombre || '');
      const ica = Number(st.properties?.ica_promedio);
      const obs = Number(st.properties?.observaciones);
      const fill = stationColor(ica);
      const isSel = selectedStationId === stId;

      const g = airG
        .append('g')
        .attr('class', 'map-station')
        .attr('tabindex', '0')
        .attr('role', 'button')
        .attr('aria-pressed', isSel ? 'true' : 'false')
        .attr('aria-label', `Estación ${stName}: ICA promedio ${fmtDec(ica, 1)}`)
        .attr('data-station-id', stId)
        .attr('data-station-name', stName)
        .attr('transform', `translate(${px.toFixed(1)}, ${py.toFixed(1)})`);

      const haloRadius = isSel
        ? zoom === 'municipio'
          ? 7
          : 10
        : zoom === 'municipio'
          ? 5.5
          : 8;
      const coreRadius = zoom === 'municipio' ? 3.5 : 5;

      g.append('circle')
        .attr('r', haloRadius)
        .attr('fill', fill)
        .attr('fill-opacity', 0.22)
        .attr('pointer-events', 'none');

      g.append('circle')
        .attr('r', coreRadius)
        .attr('fill', fill)
        .attr('stroke', isSel ? '#16181A' : '#FFFFFF')
        .attr('stroke-width', isSel ? 2 : 1.5);

      g.append('title').text(`${stName} · ICA promedio ${fmtDec(ica, 1)} (${fmtInt(obs)} lecturas)`);

      g.on('click', (event) => {
        event.stopPropagation();
        onSelectStation(stId, { fromKeyboard: false });
      });
      g.on('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          event.stopPropagation();
          onSelectStation(stId, { fromKeyboard: true });
        }
      });
    }
  }

  container.replaceChildren(svg.node());

  if (restoreFocus?.id) {
    const attr = restoreFocus.type === 'station' ? 'data-station-id' : 'data-unit-id';
    const safeId =
      typeof CSS !== 'undefined' && typeof CSS.escape === 'function'
        ? CSS.escape(String(restoreFocus.id))
        : String(restoreFocus.id).replace(/"/g, '\\"');
    const target = container.querySelector(`[${attr}="${safeId}"]`);
    if (target && typeof target.focus === 'function') {
      target.focus({ preventScroll: true });
    }
  }

  // Leyenda editorial debajo del mapa
  if (legendContainer) {
    const hasMissing = values.length < features.length;
    const minStr = formatMetricValue(minVal, { ...metricSpec, unit: '' });
    const maxStr = formatMetricValue(maxVal, { ...metricSpec, unit: '' });
    const swatches = ramp
      .map((hex) => `<span class="legend-box" style="background:${hex}"></span>`)
      .join('');
    const missingHtml = hasMissing
      ? `<span class="legend-swatch"><span class="legend-box" style="background:${NO_DATA_FILL}"></span> Sin dato</span>`
      : '';
    const airCount = stationsGeo?.features?.length ?? 0;
    const infraCount = infraGeo?.features?.length ?? 0;
    const schoolsCount = schoolsGeo?.features?.length ?? 0;
    const airLegend = showAir
      ? `<span class="legend-swatch"><span class="legend-box" style="background:#C27D2C;border-radius:99px"></span> Estaciones de aire (${fmtInt(airCount)})</span>`
      : '';
    const infraLegend = showInfra
      ? `<span class="legend-swatch"><span class="legend-box" style="background:#1D4E6E;transform:rotate(45deg);width:9px;height:9px"></span> Teleférico y justicia (${fmtInt(infraCount)})</span>`
      : '';
    const schoolsLegend =
      showSchools && schoolsCount > 0
        ? `<span class="legend-swatch"><span class="legend-box" style="background:#5A626A;border-radius:99px;width:9px;height:9px"></span> Unidades educativas (${fmtInt(schoolsCount)})</span>`
        : '';

    legendContainer.innerHTML = `
      <span class="legend-swatches">
        <strong>${metricSpec.label}:</strong>
        <span>${minStr}</span>
        <span style="display:inline-flex;gap:2px">${swatches}</span>
        <span>${maxStr} ${metricSpec.unit}</span>
        ${missingHtml}
      </span>
      <span class="legend-swatches">${airLegend}${infraLegend}${schoolsLegend}</span>
    `;
  }
}
