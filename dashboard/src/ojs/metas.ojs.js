/**
 * Vista — Metas (Observable JS Runtime + Inspector + Plot).
 * Renderiza 3 gráficos editoriales reactivos con escalas explícitas (0 advertencias de Plot):
 *  1) Desafíos: cobertura apilada (Con datos, Fuente candidata, Brecha) con selección cruzada.
 *  2) Preparación: dumbbell línea base vs actual verificable (escala 0–7, franja humana 5–7).
 *  3) Calidad: dumbbell de 8 dimensiones verificables (nulos declarados como «No medible»).
 * Sincroniza filtros de URL (?desafio, ?estado, ?tipo, ?q), tarjetas y matriz ordenable.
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
import {
  escapeHtml,
  fmtDec,
  fmtInt,
  initSortableTable,
  normalizeText,
} from '../lib/ui.js';
import {
  DIMENSIONES_CALIDAD,
  toKebabEstadoCobertura,
} from '../data/catalog.js';

const STATUS_SERIES = Object.freeze([
  { key: 'conDatos', label: 'Con datos', fill: PALETTE.navy },
  { key: 'fuenteCandidata', label: 'Fuente candidata', fill: PALETTE.ochre },
  { key: 'brecha', label: 'Brecha', fill: '#D8D5CC' },
]);

function fmtPctValue(v) {
  if (v === null || v === undefined || !Number.isFinite(Number(v))) return 'No medible';
  return `${fmtDec(Number(v) * 100, 1)} %`;
}

function getDeltaInfo(antes, actual) {
  const hasAntes = antes !== null && antes !== undefined && Number.isFinite(Number(antes));
  const hasActual = actual !== null && actual !== undefined && Number.isFinite(Number(actual));
  if (!hasAntes || !hasActual) {
    if (hasActual) return { text: 'Nueva medición', tone: 'up' };
    return { text: '—', tone: 'muted' };
  }
  const diff = (Number(actual) - Number(antes)) * 100;
  if (Math.abs(diff) < 0.05) return { text: 'Sin cambio', tone: 'muted' };
  const label = fmtDec(Math.abs(diff), 1);
  return diff > 0
    ? { text: `+${label} pp`, tone: 'up' }
    : { text: `−${label} pp`, tone: 'down' };
}

function formatTipoShort(tipo) {
  return tipo === 'Fichas de educación' ? 'Educación' : String(tipo || '');
}

function normalizeEstadoParam(raw) {
  const s = normalizeText(raw).replace(/_/g, '-');
  if (s === 'con-datos' || s === 'fuente-candidata' || s === 'brecha') return s;
  if (s === 'con datos') return 'con-datos';
  if (s === 'fuente candidata') return 'fuente-candidata';
  if (raw) {
    const mapped = toKebabEstadoCobertura(raw);
    if (mapped === 'con-datos' || mapped === 'fuente-candidata') return mapped;
  }
  return '';
}

function normalizeTipoParam(raw) {
  const s = normalizeText(raw);
  if (!s) return '';
  if (s === 'inteligente') return 'Inteligente';
  if (s === 'estructural') return 'Estructural';
  if (s === 'sostenible') return 'Sostenible';
  if (s === 'educacion' || s === 'fichas de educacion') return 'Fichas de educación';
  return '';
}

function attachDesafioBarClicks(container, onSelect) {
  if (!container) return;
  container.addEventListener('click', (ev) => {
    const target = ev.target?.closest?.('rect, circle, text');
    if (!target || !container.contains(target)) return;
    const titleEl = target.querySelector?.('title') || target.parentElement?.querySelector?.('title');
    const titleText = titleEl?.textContent || '';
    const match = /\b(D[1-5])\b/.exec(titleText);
    if (match) {
      onSelect(match[1], true);
    }
  });
}

async function initMetas() {
  const root = document.getElementById('metas-root');
  if (!root) return;

  const data = await fetchJson('data/metas.json');
  const validDesafios = new Set(data.desafios.map((d) => d.id));
  const nivelMap = new Map(data.niveles.map((n) => [Number(n.nivel), String(n.nombre)]));
  const maxAutoNivel = Math.max(
    ...data.niveles.filter((n) => !n.revisionHumana).map((n) => Number(n.nivel)),
    5,
  );
  const defaultDesafioId = data.desafios[0]?.id || 'D1';

  const ojs = createOjsRuntime();
  const { main } = ojs;

  // Referencias del DOM
  const desafiosHost = document.getElementById('chart-metas-desafios');
  const desafiosResetBtn = document.getElementById('metas-desafios-reset');
  const chipButtons = [...document.querySelectorAll('#metas-desafio-chips [data-desafio]')];

  const preparacionHost = document.getElementById('chart-metas-preparacion');
  const readinessButtons = [...document.querySelectorAll('#metas-readiness-list [data-readiness-desafio]')];

  const calidadHost = document.getElementById('chart-metas-calidad');
  const calidadSelect = document.getElementById('metas-calidad-select');
  const calidadBadge = document.getElementById('metas-calidad-badge');
  const calidadSubtitle = document.getElementById('metas-calidad-subtitle');
  const scorecardGrid = document.getElementById('metas-scorecard-grid');

  const matrizBadge = document.getElementById('metas-matriz-badge');
  const filterDesafio = document.getElementById('metas-filter-desafio');
  const filterEstado = document.getElementById('metas-filter-estado');
  const filterTipo = document.getElementById('metas-filter-tipo');
  const filterSearch = document.getElementById('metas-filter');
  const resetFiltersBtn = document.getElementById('metas-filters-reset');
  const countEl = document.getElementById('metas-count');
  const emptyStateEl = document.getElementById('metas-empty-state');
  const tableEl = document.getElementById('tbl-metas');
  const sortStatusEl = document.getElementById('metas-sort-status');
  const tableRows = tableEl?.tBodies[0] ? [...tableEl.tBodies[0].rows] : [];

  // Estado inicial desde parámetros de URL
  const params = new URLSearchParams(window.location.search);
  const rawDesafio = String(params.get('desafio') || '').trim().toUpperCase();
  const initialDesafio = validDesafios.has(rawDesafio) ? rawDesafio : '';
  const initialEstado = normalizeEstadoParam(params.get('estado'));
  const initialTipo = normalizeTipoParam(params.get('tipo'));
  const initialQuery = String(params.get('q') || '').trim();
  const initialCalidad = initialDesafio || defaultDesafioId;

  if (filterDesafio) filterDesafio.value = initialDesafio;
  if (filterEstado) filterEstado.value = initialEstado;
  if (filterTipo) filterTipo.value = initialTipo;
  if (filterSearch) filterSearch.value = initialQuery;
  if (calidadSelect) calidadSelect.value = initialCalidad;

  // Celdas base reactivas en Observable Runtime
  main.define('metasData', [], () => data);
  main.define('selectedDesafio', [], () => initialDesafio);
  main.define('calidadDesafio', [], () => initialCalidad);

  const syncUrlParams = () => {
    const next = new URLSearchParams();
    const dVal = filterDesafio?.value || '';
    const eVal = filterEstado?.value || '';
    const tVal = filterTipo?.value || '';
    const qVal = (filterSearch?.value || '').trim();
    if (dVal) next.set('desafio', dVal);
    if (eVal) next.set('estado', eVal);
    if (tVal) next.set('tipo', tVal === 'Fichas de educación' ? 'educacion' : tVal);
    if (qVal) next.set('q', qVal);
    const qs = next.toString();
    const newUrl = `${window.location.pathname}${qs ? `?${qs}` : ''}${window.location.hash}`;
    window.history.replaceState(null, '', newUrl);
  };

  const syncDesafioUi = (activeId) => {
    if (desafiosResetBtn) desafiosResetBtn.hidden = !activeId;
    for (const btn of chipButtons) {
      const isActive = (btn.dataset.desafio || '') === activeId;
      btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
    }
    for (const btn of readinessButtons) {
      const isActive = Boolean(activeId) && btn.dataset.readinessDesafio === activeId;
      btn.setAttribute('aria-pressed', isActive ? 'true' : 'false');
      btn.style.background = isActive ? 'var(--accent-soft)' : '';
      btn.style.borderColor = isActive ? '#C7DAE6' : 'transparent';
    }
  };

  const applyTableFilters = (updateUrl = true) => {
    const dVal = filterDesafio?.value || '';
    const eVal = filterEstado?.value || '';
    const tVal = filterTipo?.value || '';
    const qNorm = normalizeText(filterSearch?.value || '');
    const tokens = qNorm ? qNorm.split(/\s+/).filter(Boolean) : [];

    let visible = 0;
    for (const row of tableRows) {
      const matchD = !dVal || row.dataset.desafio === dVal;
      const matchE = !eVal || row.dataset.estado === eVal;
      const matchT = !tVal || row.dataset.tipo === tVal;
      const hay = row.dataset.search || '';
      const matchQ = !tokens.length || tokens.every((tk) => hay.includes(tk));
      const show = matchD && matchE && matchT && matchQ;
      row.hidden = !show;
      if (show) visible += 1;
    }

    const total = tableRows.length;
    const hasFilter = Boolean(dVal || eVal || tVal || qNorm);
    if (resetFiltersBtn) resetFiltersBtn.hidden = !hasFilter;
    if (matrizBadge) {
      matrizBadge.textContent = `${fmtInt(visible)} ${visible === 1 ? 'registro' : 'registros'}`;
    }
    if (countEl) {
      countEl.textContent = hasFilter
        ? `Mostrando ${fmtInt(visible)} de ${fmtInt(total)} registros`
        : `Mostrando ${fmtInt(total)} de ${fmtInt(total)} registros`;
    }
    if (emptyStateEl) {
      emptyStateEl.hidden = visible > 0;
    }
    if (tableEl) {
      tableEl.hidden = visible === 0;
    }

    if (updateUrl) syncUrlParams();
  };

  const setActiveDesafio = (nextId, toggle = false) => {
    const current = filterDesafio?.value || '';
    const target = toggle && nextId && current === nextId ? '' : nextId;
    const cleanTarget = target && validDesafios.has(target) ? target : '';

    if (filterDesafio) filterDesafio.value = cleanTarget;
    main.redefine('selectedDesafio', [], () => cleanTarget);
    syncDesafioUi(cleanTarget);

    if (cleanTarget) {
      if (calidadSelect) calidadSelect.value = cleanTarget;
      main.redefine('calidadDesafio', [], () => cleanTarget);
    }

    applyTableFilters(true);
  };

  // 1. Gráfico Desafíos (barras apiladas horizontales deterministas con [x1, x2])
  defineResponsivePlotCell(
    ojs,
    desafiosHost,
    'desafiosChart',
    ['metasData', 'selectedDesafio'],
    (width, d, activeId) => {
      const rows = d.desafios || [];
      if (!rows.length) return null;
      const compact = width < 440;
      const yDomain = rows.map((r) => `${r.id} · ${r.tituloCorto}`);
      const maxTotal = Math.max(...rows.map((r) => Number(r.totalIndicadores) || 0), 1);
      const xMax = Math.ceil((maxTotal * 1.15) / 5) * 5;

      const segments = [];
      for (const r of rows) {
        const label = `${r.id} · ${r.tituloCorto}`;
        let cursor = 0;
        for (const s of STATUS_SERIES) {
          const val = Number(r[s.key]) || 0;
          if (val <= 0) continue;
          segments.push({
            id: r.id,
            label,
            estado: s.label,
            fill: s.fill,
            x1: cursor,
            x2: cursor + val,
            cantidad: val,
            total: r.totalIndicadores,
          });
          cursor += val;
        }
      }

      const totals = rows.map((r) => ({
        id: r.id,
        label: `${r.id} · ${r.tituloCorto}`,
        total: Number(r.totalIndicadores) || 0,
      }));

      return Plot.plot({
        width,
        height: compact ? 235 : 250,
        marginLeft: compact ? 118 : 142,
        marginRight: 38,
        marginTop: 10,
        marginBottom: 28,
        style: PLOT_STYLE,
        x: {
          type: 'linear',
          domain: [0, xMax],
          grid: true,
          label: null,
          ticks: 5,
        },
        y: {
          type: 'band',
          domain: yDomain,
          padding: 0.28,
          label: null,
          tickFormat: (v) => truncateLabel(v, compact ? 19 : 22),
        },
        marks: [
          Plot.barX(segments, {
            x1: 'x1',
            x2: 'x2',
            y: 'label',
            fill: 'fill',
            stroke: PALETTE.surface,
            strokeWidth: 0.75,
            fillOpacity: (seg) => (!activeId || seg.id === activeId ? 1 : 0.34),
            cursor: 'pointer',
            title: (seg) =>
              `${seg.label} · ${seg.estado}: ${fmtInt(seg.cantidad)} de ${fmtInt(seg.total)} (clic para filtrar)`,
          }),
          Plot.text(totals, {
            x: 'total',
            y: 'label',
            text: (t) => fmtInt(t.total),
            dx: 6,
            textAnchor: 'start',
            fill: (t) => (!activeId || t.id === activeId ? PALETTE.slate : PALETTE.slateLight),
            fontSize: 11,
            fontWeight: 600,
          }),
          Plot.ruleX([0], { stroke: PALETTE.borderStrong }),
        ],
      });
    },
  );

  attachDesafioBarClicks(desafiosHost, setActiveDesafio);

  // 2. Gráfico Preparación (dumbbell 0–7 con franja de revisión humana 5–7)
  defineResponsivePlotCell(
    ojs,
    preparacionHost,
    'preparacionChart',
    ['metasData', 'selectedDesafio'],
    (width, d, activeId) => {
      const rows = d.desafios || [];
      if (!rows.length) return null;
      const compact = width < 440;
      const yDomain = rows.map((r) => `${r.id} · ${r.tituloCorto}`);
      const items = rows.map((r) => ({
        ...r,
        label: `${r.id} · ${r.tituloCorto}`,
      }));

      return Plot.plot({
        width,
        height: compact ? 235 : 250,
        marginLeft: compact ? 118 : 142,
        marginRight: 18,
        marginTop: 26,
        marginBottom: 28,
        style: PLOT_STYLE,
        x: {
          type: 'linear',
          domain: [0, 7],
          ticks: [0, 1, 2, 3, 4, 5, 6, 7],
          tickFormat: (v) => String(v),
          grid: true,
          label: null,
        },
        y: {
          type: 'band',
          domain: yDomain,
          padding: 0.28,
          label: null,
          tickFormat: (v) => truncateLabel(v, compact ? 19 : 22),
        },
        marks: [
          Plot.rectX([{ x1: maxAutoNivel, x2: 7 }], {
            x1: 'x1',
            x2: 'x2',
            fill: '#F4F3EF',
            stroke: '#E4E2DC',
            strokeWidth: 0.75,
          }),
          Plot.text([{ x: 6, label: 'Revisión humana' }], {
            x: 'x',
            frameAnchor: 'top',
            dy: -10,
            text: 'label',
            fill: PALETTE.slate,
            fontSize: 10,
            fontWeight: 600,
          }),
          Plot.ruleX([maxAutoNivel], {
            stroke: PALETTE.terracotta,
            strokeDasharray: '4,3',
            strokeWidth: 1.4,
          }),
          Plot.link(items, {
            x1: 'nivelAntes',
            x2: 'nivelActual',
            y: 'label',
            stroke: (r) => (r.nivelActual > r.nivelAntes ? PALETTE.navyMid : PALETTE.borderStrong),
            strokeWidth: 2.5,
            strokeOpacity: (r) => (!activeId || r.id === activeId ? 1 : 0.35),
          }),
          // Aro hueco primero para que sea visible incluso cuando antes === actual
          Plot.dot(items, {
            x: 'nivelAntes',
            y: 'label',
            r: 6.5,
            fill: PALETTE.surface,
            stroke: PALETTE.slate,
            strokeWidth: 1.8,
            strokeOpacity: (r) => (!activeId || r.id === activeId ? 1 : 0.35),
            cursor: 'pointer',
            title: (r) =>
              `${r.label} · Línea base: ${r.nivelAntes} (${nivelMap.get(r.nivelAntes) || r.nivelAntesNombre})`,
          }),
          Plot.dot(items, {
            x: 'nivelActual',
            y: 'label',
            r: 4,
            fill: PALETTE.navy,
            stroke: PALETTE.surface,
            strokeWidth: 1,
            fillOpacity: (r) => (!activeId || r.id === activeId ? 1 : 0.35),
            cursor: 'pointer',
            title: (r) =>
              `${r.label} · Actual verificable: ${r.nivelActual} (${nivelMap.get(r.nivelActual) || r.nivelActualNombre}) · Línea base: ${r.nivelAntes} (${r.nivelAntesNombre})`,
          }),
        ],
      });
    },
  );

  attachDesafioBarClicks(preparacionHost, setActiveDesafio);

  // 3. Panel de Calidad (8 dimensiones con trato honesto de valores nulos)
  main.define('calidadSpec', ['metasData', 'calidadDesafio'], (d, targetId) => {
    const desafio = d.desafios.find((item) => item.id === targetId) || d.desafios[0];
    const dims = DIMENSIONES_CALIDAD.map((metaDim) => {
      const found = desafio?.dimensiones?.find((x) => x.id === metaDim.id);
      const antes =
        found?.antes !== null && found?.antes !== undefined && Number.isFinite(Number(found.antes))
          ? Number(found.antes)
          : null;
      const actual =
        found?.actual !== null && found?.actual !== undefined && Number.isFinite(Number(found.actual))
          ? Number(found.actual)
          : null;
      return {
        id: metaDim.id,
        nombre: metaDim.nombre,
        antes,
        actual,
        antesPct: antes !== null ? antes * 100 : null,
        actualPct: actual !== null ? actual * 100 : null,
      };
    });

    if (desafio) {
      if (calidadBadge) calidadBadge.textContent = `${desafio.id} · ${desafio.tituloCorto}`;
      if (calidadSubtitle) {
        calidadSubtitle.textContent = `${desafio.titulo} · Tipo: ${formatTipoShort(desafio.tipo)} · Responsable: ${desafio.responsable}.`;
      }
      if (calidadSelect && calidadSelect.value !== desafio.id) {
        calidadSelect.value = desafio.id;
      }
    }

    if (scorecardGrid) {
      scorecardGrid.innerHTML = dims
        .map((dim) => {
          const measurable = dim.actualPct !== null;
          const delta = getDeltaInfo(dim.antes, dim.actual);
          const deltaColor =
            delta.tone === 'down'
              ? 'var(--danger)'
              : delta.tone === 'muted'
                ? 'var(--ink-subtle)'
                : 'var(--accent)';
          const meterHtml = measurable
            ? `<progress class="readiness-meter${delta.tone === 'down' ? ' readiness-meter--warn' : ''}" max="100" value="${Math.max(0, Math.min(100, dim.actualPct)).toFixed(1)}" aria-label="${escapeHtml(dim.nombre)}: ${escapeHtml(fmtPctValue(dim.actual))}"></progress>`
            : '';
          const valueStyle = measurable ? '' : ' style="color:var(--ink-muted);font-size:1rem;"';
          return `<article class="scorecard-item">
            <div class="scorecard-item-head">
              <span class="scorecard-item-label">${escapeHtml(dim.nombre)}</span>
              <span class="scorecard-item-delta" style="color:${deltaColor};">${escapeHtml(delta.text)}</span>
            </div>
            <p class="scorecard-item-value"${valueStyle}>${escapeHtml(fmtPctValue(dim.actual))}</p>
            ${meterHtml}
            <p class="scorecard-item-note">Base: ${escapeHtml(fmtPctValue(dim.antes))}</p>
          </article>`;
        })
        .join('');
    }

    return { desafio, dims };
  });

  defineResponsivePlotCell(
    ojs,
    calidadHost,
    'calidadChart',
    ['calidadSpec'],
    (width, { dims }) => {
      if (!dims?.length) return null;
      const compact = width < 480;
      const yDomain = dims.map((dim) => dim.nombre);

      const paired = dims.filter((dim) => dim.antesPct !== null && dim.actualPct !== null);
      const baseOnly = dims.filter((dim) => dim.antesPct !== null);
      const actualOnly = dims.filter((dim) => dim.actualPct !== null);
      const unmeasurable = dims.filter((dim) => dim.antesPct === null && dim.actualPct === null);
      const actualUnmeasurable = dims.filter((dim) => dim.antesPct !== null && dim.actualPct === null);

      const valueLabels = actualOnly.map((dim) => {
        const isDrop = dim.antesPct !== null && dim.actualPct < dim.antesPct;
        return {
          ...dim,
          text: `${fmtDec(dim.actualPct, 1)} %`,
          isDrop,
        };
      });
      const labelsRight = valueLabels.filter((dim) => !dim.isDrop);
      const labelsLeft = valueLabels.filter((dim) => dim.isDrop);

      return Plot.plot({
        width,
        height: compact ? 290 : 300,
        marginLeft: compact ? 104 : 122,
        marginRight: compact ? 56 : 64,
        marginTop: 12,
        marginBottom: 30,
        style: PLOT_STYLE,
        x: {
          type: 'linear',
          domain: [0, 100],
          ticks: [0, 25, 50, 75, 100],
          tickFormat: (v) => `${v} %`,
          grid: true,
          label: null,
        },
        y: {
          type: 'band',
          domain: yDomain,
          padding: 0.3,
          label: null,
          tickFormat: (v) => truncateLabel(v, compact ? 13 : 18),
        },
        marks: [
          Plot.ruleX([0], { stroke: PALETTE.borderStrong }),
          Plot.link(paired, {
            x1: 'antesPct',
            x2: 'actualPct',
            y: 'nombre',
            stroke: (dim) =>
              dim.actualPct < dim.antesPct
                ? PALETTE.terracotta
                : dim.actualPct > dim.antesPct
                  ? PALETTE.navyMid
                  : PALETTE.borderStrong,
            strokeWidth: 2.5,
          }),
          Plot.dot(baseOnly, {
            x: 'antesPct',
            y: 'nombre',
            r: 6.5,
            fill: PALETTE.surface,
            stroke: PALETTE.slate,
            strokeWidth: 1.8,
            title: (dim) =>
              `${dim.nombre} · Línea base: ${fmtPctValue(dim.antes)}`,
          }),
          Plot.dot(actualOnly, {
            x: 'actualPct',
            y: 'nombre',
            r: 4,
            fill: (dim) =>
              dim.antesPct !== null && dim.actualPct < dim.antesPct
                ? PALETTE.terracotta
                : PALETTE.navy,
            stroke: PALETTE.surface,
            strokeWidth: 1,
            title: (dim) =>
              `${dim.nombre} · Actual: ${fmtPctValue(dim.actual)} · Base: ${fmtPctValue(dim.antes)}`,
          }),
          Plot.text(labelsRight, {
            x: 'actualPct',
            y: 'nombre',
            text: 'text',
            dx: 9,
            textAnchor: 'start',
            fill: PALETTE.slate,
            fontSize: 11,
            fontWeight: 500,
          }),
          Plot.text(labelsLeft, {
            x: 'actualPct',
            y: 'nombre',
            text: 'text',
            dx: -9,
            textAnchor: 'end',
            fill: PALETTE.terracotta,
            fontSize: 11,
            fontWeight: 600,
          }),
          Plot.text(unmeasurable, {
            x: () => 2,
            y: 'nombre',
            text: () => 'No medible',
            textAnchor: 'start',
            fill: PALETTE.slateLight,
            fontSize: 11,
            fontStyle: 'italic',
          }),
          Plot.text(actualUnmeasurable, {
            x: (dim) => Math.min(82, dim.antesPct + 4),
            y: 'nombre',
            text: () => 'Actual: no medible',
            textAnchor: 'start',
            fill: PALETTE.slateLight,
            fontSize: 10,
            fontStyle: 'italic',
          }),
        ],
      });
    },
  );

  // Enlazar botones y controles
  desafiosResetBtn?.addEventListener('click', () => setActiveDesafio('', false));

  for (const btn of chipButtons) {
    btn.addEventListener('click', () => {
      setActiveDesafio(btn.dataset.desafio || '', false);
    });
  }

  for (const btn of readinessButtons) {
    btn.addEventListener('click', () => {
      setActiveDesafio(btn.dataset.readinessDesafio || '', true);
    });
  }

  calidadSelect?.addEventListener('change', () => {
    const val = calidadSelect.value;
    if (validDesafios.has(val)) {
      main.redefine('calidadDesafio', [], () => val);
    }
  });

  filterDesafio?.addEventListener('change', () => {
    setActiveDesafio(filterDesafio.value, false);
  });

  filterEstado?.addEventListener('change', () => applyTableFilters(true));
  filterTipo?.addEventListener('change', () => applyTableFilters(true));

  let searchRaf = 0;
  filterSearch?.addEventListener('input', () => {
    if (searchRaf) cancelAnimationFrame(searchRaf);
    searchRaf = requestAnimationFrame(() => {
      searchRaf = 0;
      applyTableFilters(true);
    });
  });

  resetFiltersBtn?.addEventListener('click', () => {
    if (filterEstado) filterEstado.value = '';
    if (filterTipo) filterTipo.value = '';
    if (filterSearch) filterSearch.value = '';
    setActiveDesafio('', false);
  });

  // Ordenamiento accesible de la tabla (command="--sort" + fallback feature-detectado)
  initSortableTable(tableEl, sortStatusEl);

  // Aplicar estado inicial (UI de desafío + filtros URL sin sobrescribir query)
  syncDesafioUi(initialDesafio);
  applyTableFilters(false);
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initMetas, { once: true });
} else {
  initMetas();
}
