/**
 * Vista 4 — Datos (9 pestañas de una palabra + filtro sin acentos + tabla ordenable
 * Modern Web Guidance + 14 descargas CSV offline + catálogo transparente de fuentes).
 */

import {
  escapeHtml,
  fmtDec,
  fmtInt,
  fmtNumberSmart,
  fmtYear,
  initSortableTable,
  initTabBar,
  normalizeText,
  renderScopeBadge,
} from '../lib/ui.js';
import { fetchJson, getBasePath, resolveDataUrl } from './runtime.js';

const ALLOWED_META_VIEWS = new Set(['indicadores', 'territorio', 'datos', 'metas']);

function sanitizeExternalUrl(raw) {
  if (!raw || typeof raw !== 'string') return '';
  try {
    const parsed = new URL(raw.trim());
    return parsed.protocol === 'https:' || parsed.protocol === 'http:' ? parsed.href : '';
  } catch {
    return '';
  }
}

function fmtPct(v) {
  return v !== null && v !== undefined && Number.isFinite(Number(v)) ? `${fmtDec(v, 1)} %` : 'Sin dato';
}

function fmtBool(v) {
  if (v === true) return 'Sí';
  if (v === false) return 'No';
  return 'Sin dato';
}

function fmtText(raw) {
  const s = String(raw ?? '').trim();
  return s ? escapeHtml(s) : 'Sin dato';
}

function renderStatusBadge(estado, label) {
  const tone =
    estado === 'con-datos' || estado === 'fuente-candidata' || estado === 'brecha'
      ? estado
      : 'brecha';
  return `<span class="scope-badge scope-badge--${tone}">${escapeHtml(label || 'Brecha')}</span>`;
}

function buildMetaLinks(row) {
  const base = getBasePath();
  const metaHref = `${base}metas/?desafio=${encodeURIComponent(row.desafio || '')}&q=${encodeURIComponent(row.id || '')}`;
  const links = [`<a href="${escapeHtml(metaHref)}">Ver meta</a>`];

  if (row.enlaceVista && ALLOWED_META_VIEWS.has(row.enlaceVista)) {
    const qs = row.enlaceParametro ? `?${String(row.enlaceParametro).replace(/^\?/, '')}` : '';
    const targetHref = `${base}${row.enlaceVista}/${qs}`;
    const label =
      row.enlaceVista === 'datos'
        ? 'Ver datos'
        : row.enlaceVista === 'territorio'
          ? 'Ver mapa'
          : 'Ver gráfico';
    links.push(`<a href="${escapeHtml(targetHref)}">${label}</a>`);
  }

  return `<span style="display:inline-flex;flex-wrap:wrap;gap:6px 10px;">${links.join('')}</span>`;
}

const TAB_CONFIG = {
  catalogo: {
    badge: 'Catálogo',
    subtitle: (d) => {
      const conDatos = d.catalogo.filter((r) => r.tieneDatos).length;
      const soloIndice = d.catalogo.length - conDatos;
      return `Índice unificado sin duplicados de los ${fmtInt(d.catalogo.length)} cuadros municipales del GAMLP (${fmtInt(conDatos)} con serie histórica disponible y ${fmtInt(soloIndice)} solo en índice).`;
    },
    caption: 'Catálogo unificado de cuadros estadísticos municipales de La Paz',
    downloads: [
      { label: 'Descargar catálogo CSV', href: 'data/descargas/catalogo-sit-indice.csv', file: 'catalogo-sit-indice.csv' },
      { label: 'Descargar observaciones CSV', href: 'data/descargas/catalogo-sit-observaciones.csv', file: 'catalogo-sit-observaciones.csv' },
    ],
    searchExtra: (r) => [r.codigoTabla, r.cdrId, r.desafioId, r.tieneDatos ? 'con datos serie' : 'solo indice'],
    columns: [
      { key: 'titulo', label: 'Cuadro', type: 'text' },
      { key: 'capituloNombre', label: 'Capítulo', type: 'text' },
      { key: 'nivelLabel', label: 'Ámbito', type: 'text', render: (r) => renderScopeBadge(r.nivelTipo, r.nivelLabel) },
      { key: 'anioMin', label: 'Desde', type: 'number', fmt: fmtYear },
      { key: 'anioMax', label: 'Hasta', type: 'number', fmt: fmtYear },
      { key: 'filas', label: 'Registros', type: 'number', fmt: fmtInt },
      { key: 'unidad', label: 'Unidad', type: 'text' },
      { key: 'fuente', label: 'Fuente', type: 'text' },
      {
        key: 'id',
        label: 'Enlace',
        type: 'text',
        sortable: false,
        render: (r) => {
          if (r.tieneDatos && r.id) {
            const href = `${getBasePath()}indicadores/?catalogo=${encodeURIComponent(r.id)}`;
            return `<a href="${escapeHtml(href)}">Ver gráfico</a>`;
          }
          const safeUrl = sanitizeExternalUrl(r.portalUrl);
          return safeUrl
            ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">Referencia externa</a>`
            : 'Solo índice';
        },
      },
    ],
  },
  metas: {
    badge: 'Metas',
    subtitle: (d) => {
      const conDatos = d.metas.filter((m) => m.estado === 'con-datos').length;
      const candidatas = d.metas.filter((m) => m.estado === 'fuente-candidata').length;
      const brechas = d.metas.filter((m) => m.estado === 'brecha').length;
      return `Seguimiento de ${fmtInt(d.metas.length)} indicadores de ciudad sostenible y fichas de educación urbana: ${fmtInt(conDatos)} con datos, ${fmtInt(candidatas)} con fuente candidata y ${fmtInt(brechas)} brechas identificadas.`;
    },
    caption: 'Matriz de metas de ciudad sostenible y fichas de educación urbana',
    downloads: [
      { label: 'Matriz de metas CSV', href: 'data/descargas/dataton-metas-u4ssc.csv', file: 'dataton-metas-u4ssc.csv' },
      { label: 'Evaluación por desafío CSV', href: 'data/descargas/dataton-desafios-scorecard.csv', file: 'dataton-desafios-scorecard.csv' },
    ],
    searchExtra: (r) => [r.desafio, r.desafioTitulo, r.tipo],
    columns: [
      { key: 'id', label: 'Código', type: 'text' },
      { key: 'desafioCorto', label: 'Desafío', type: 'text' },
      { key: 'categoria', label: 'Categoría', type: 'text' },
      { key: 'nombre', label: 'Indicador', type: 'text' },
      { key: 'estadoLabel', label: 'Estado', type: 'text', render: (r) => renderStatusBadge(r.estado, r.estadoLabel) },
      { key: 'nivelAntes', label: 'Antes', type: 'number', fmt: fmtInt },
      { key: 'nivelActual', label: 'Actual', type: 'number', fmt: fmtInt },
      { key: 'fuenteResumen', label: 'Respaldo', type: 'text' },
      { key: 'brecha', label: 'Brecha', type: 'text' },
      {
        key: 'enlace',
        label: 'Enlace',
        type: 'text',
        sortable: false,
        render: (r) => buildMetaLinks(r),
      },
    ],
  },
  anuario: {
    badge: 'Anuario',
    subtitle: (d) =>
      `Catálogo completo de las ${fmtInt(d.anuario.length)} series oficiales del Anuario Estadístico Municipal del GAMLP (ordenadas por código de tabla).`,
    caption: 'Series oficiales del Anuario Estadístico Municipal del GAMLP',
    downloads: [
      { label: 'Descargar catálogo CSV', href: 'data/descargas/anuario-gamlp-catalogo.csv', file: 'anuario-gamlp-catalogo.csv' },
      { label: 'Descargar observaciones CSV', href: 'data/descargas/anuario-gamlp-observaciones.csv', file: 'anuario-gamlp-observaciones.csv' },
    ],
    columns: [
      { key: 'titulo', label: 'Serie', type: 'text' },
      { key: 'categoriaNombre', label: 'Categoría', type: 'text' },
      { key: 'nivelLabel', label: 'Ámbito', type: 'text', render: (r) => renderScopeBadge(r.nivelTipo, r.nivelLabel) },
      { key: 'anioMin', label: 'Desde', type: 'number', fmt: fmtYear },
      { key: 'anioMax', label: 'Hasta', type: 'number', fmt: fmtYear },
      { key: 'filas', label: 'Registros', type: 'number', fmt: fmtInt },
      { key: 'unidad', label: 'Unidad', type: 'text' },
      { key: 'fuenteNombre', label: 'Fuente', type: 'text' },
    ],
  },
  indicadores: {
    badge: 'Indicadores',
    subtitle: (d) =>
      `${fmtInt(d.indicadores.length)} indicadores municipales y sectoriales verificados (Censo 2024, Censo 2012, base digital, salud, seguridad, economía, vivienda, educación y ambiente).`,
    caption: 'Indicadores municipales y de contexto de Nuestra Señora de La Paz',
    downloads: [
      { label: 'Descargar indicadores CSV', href: 'data/descargas/indicadores-federados.csv', file: 'indicadores-federados.csv' },
      { label: 'Base digital CSV', href: 'data/descargas/dataton-base-digital.csv', file: 'dataton-base-digital.csv' },
    ],
    columns: [
      { key: 'indicador', label: 'Indicador', type: 'text' },
      { key: 'tema', label: 'Tema', type: 'text' },
      { key: 'nivelLabel', label: 'Ámbito', type: 'text', render: (r) => renderScopeBadge(r.nivelTipo, r.nivelLabel) },
      { key: 'anio', label: 'Año', type: 'number', fmt: fmtYear },
      { key: 'periodoLabel', label: 'Periodo', type: 'text' },
      { key: 'desagregacion', label: 'Desagregación', type: 'text' },
      { key: 'valor', label: 'Valor', type: 'number', fmt: fmtNumberSmart },
      { key: 'unidad', label: 'Unidad', type: 'text' },
      { key: 'fuenteNombre', label: 'Fuente', type: 'text' },
    ],
  },
  territorio: {
    badge: 'Territorio',
    subtitle: (d) =>
      `Indicadores consolidados para los ${fmtInt(d.territorioMacro.length)} macrodistritos y ${fmtInt(d.territorioDist.length)} distritos municipales de La Paz, incluyendo educación urbana 2024.`,
    caption: 'Indicadores consolidados por unidad territorial de La Paz',
    downloads: [
      { label: 'Macrodistritos CSV', href: 'data/descargas/territorio-macrodistritos.csv', file: 'territorio-macrodistritos.csv' },
      { label: 'Distritos CSV', href: 'data/descargas/territorio-distritos.csv', file: 'territorio-distritos.csv' },
    ],
    columns: [
      { key: 'nombre', label: 'Territorio', type: 'text' },
      { key: 'tipo', label: 'Tipo', type: 'text' },
      { key: 'superficieHa', label: 'Superficie (ha)', type: 'number', fmt: (v) => fmtDec(v, 1) },
      { key: 'poblacionProyectada', label: 'Población (2025)', type: 'number', fmt: fmtInt },
      { key: 'robos2025', label: 'Robos (2025)', type: 'number', fmt: fmtInt },
      { key: 'empresas', label: 'Empresas', type: 'number', fmt: fmtInt },
      { key: 'puntosFinancieros', label: 'Puntos ASFI', type: 'number', fmt: fmtInt },
      { key: 'precioM2Usd', label: 'Precio (USD/m²)', type: 'number', fmt: fmtInt },
      { key: 'unidadesEducativas', label: 'Unidades educativas', type: 'number', fmt: fmtInt },
      { key: 'estudiantes2024', label: 'Estudiantes (2024)', type: 'number', fmt: fmtInt },
      { key: 'ueInternetPct', label: 'Internet escolar (%)', type: 'number', fmt: fmtPct },
      { key: 'ueLaboratorioPct', label: 'Laboratorios (%)', type: 'number', fmt: fmtPct },
    ],
  },
  educacion: {
    badge: 'Educación',
    subtitle: (d) =>
      `Directorio municipal de ${fmtInt(d.educacion.length)} registros de unidades educativas (2024), matrícula, turnos e infraestructura escolar básica.`,
    caption: 'Directorio de unidades educativas e infraestructura escolar de La Paz (2024)',
    downloads: [
      { label: 'Descargar educación CSV', href: 'data/descargas/dataton-educacion-urbana.csv', file: 'dataton-educacion-urbana.csv' },
    ],
    columns: [
      { key: 'codigoSie', label: 'Código SIE', type: 'text' },
      { key: 'nombre', label: 'Unidad educativa', type: 'text' },
      { key: 'tipoCentro', label: 'Tipo', type: 'text' },
      { key: 'propiedad', label: 'Propiedad', type: 'text' },
      { key: 'macrodistritoNombre', label: 'Macrodistrito', type: 'text' },
      { key: 'distritoCodigo', label: 'Distrito', type: 'number', fmt: fmtInt },
      { key: 'zona', label: 'Zona', type: 'text' },
      { key: 'turno', label: 'Turno', type: 'text' },
      { key: 'niveles', label: 'Niveles', type: 'text' },
      { key: 'totalEstudiantes', label: 'Estudiantes', type: 'number', fmt: fmtInt },
      { key: 'aulas', label: 'Aulas', type: 'number', fmt: fmtInt },
      {
        key: 'tieneInternet',
        label: 'Internet',
        type: 'text',
        sortValue: (r) => fmtBool(r.tieneInternet),
        render: (r) => escapeHtml(fmtBool(r.tieneInternet)),
      },
      {
        key: 'tieneLaboratorio',
        label: 'Laboratorio',
        type: 'text',
        sortValue: (r) => fmtBool(r.tieneLaboratorio),
        render: (r) => escapeHtml(fmtBool(r.tieneLaboratorio)),
      },
      { key: 'computadorasFuncionando', label: 'Equipos activos', type: 'number', fmt: fmtInt },
      {
        key: 'accesoSillaRuedas',
        label: 'Accesibilidad',
        type: 'text',
        sortValue: (r) => fmtBool(r.accesoSillaRuedas),
        render: (r) => escapeHtml(fmtBool(r.accesoSillaRuedas)),
      },
    ],
  },
  aire: {
    badge: 'Aire',
    subtitle: (d) => {
      const years = d.aireMensual.map((r) => r.anio).filter((y) => Number.isFinite(y));
      const span = years.length ? ` (${Math.min(...years)}–${Math.max(...years)})` : '';
      return `Serie mensual de Índice de Calidad del Aire (ICA) en las ${fmtInt(d.aireEstaciones.length)} estaciones verificadas${span}.`;
    },
    caption: 'Monitoreo mensual de calidad del aire en La Paz',
    downloads: [
      { label: 'Estaciones CSV', href: 'data/descargas/calidad-aire-estaciones.csv', file: 'calidad-aire-estaciones.csv' },
      { label: 'Serie mensual CSV', href: 'data/descargas/calidad-aire-mensual.csv', file: 'calidad-aire-mensual.csv' },
    ],
    columns: [
      { key: 'estacion', label: 'Estación', type: 'text' },
      { key: 'anio', label: 'Año', type: 'number', fmt: fmtYear },
      { key: 'mes', label: 'Mes', type: 'number', render: (r) => escapeHtml(r.mesNombre) },
      { key: 'icaPromedio', label: 'ICA promedio', type: 'number', fmt: (v) => fmtDec(v, 2) },
      { key: 'icaMax', label: 'ICA máximo', type: 'number', fmt: (v) => fmtDec(v, 2) },
      { key: 'diasMedidos', label: 'Días medidos', type: 'number', fmt: fmtInt },
      { key: 'calidad', label: 'Calidad', type: 'text' },
    ],
  },
  catastral: {
    badge: 'Catastral',
    subtitle: (d) => {
      const zonas = new Set(d.catastral.map((r) => r.distritoCatastral).filter(Boolean)).size;
      return `Registros del Anuario GAMLP desagregados por los ${fmtInt(zonas)} distritos catastrales (último año disponible por serie).`;
    },
    caption: (d) => {
      const zonas = new Set(d.catastral.map((r) => r.distritoCatastral).filter(Boolean)).size;
      return `Registros catastrales municipales por distrito catastral (${fmtInt(zonas)} zonas)`;
    },
    downloads: [
      { label: 'Descargar observaciones CSV', href: 'data/descargas/anuario-gamlp-observaciones.csv', file: 'anuario-gamlp-observaciones.csv' },
    ],
    columns: [
      { key: 'distritoCatastral', label: 'Distrito catastral', type: 'text' },
      { key: 'serie', label: 'Serie', type: 'text' },
      { key: 'anio', label: 'Año', type: 'number', fmt: fmtYear },
      { key: 'valor', label: 'Valor', type: 'number', fmt: fmtNumberSmart },
      { key: 'unidad', label: 'Unidad', type: 'text' },
    ],
  },
  fuentes: {
    badge: 'Fuentes',
    subtitle: (d) => {
      const total = d.fuentes.length;
      const disp = d.fuentes.filter((f) => f.estadoTipo === 'ingestado').length;
      const dept = d.fuentes.filter((f) => f.estadoTipo === 'contexto-departamental').length;
      const ref = d.fuentes.filter((f) => f.estadoTipo === 'solo-catalogo').length;
      return `Registro transparente de las ${fmtInt(total)} fuentes públicas auditadas: ${fmtInt(disp)} disponibles localmente, ${fmtInt(dept)} de contexto departamental y ${fmtInt(ref)} de referencia externa sin datos inventados.`;
    },
    caption: (d) => `Catálogo completo de las ${fmtInt(d.fuentes.length)} fuentes públicas auditadas`,
    downloads: [
      { label: 'Descargar catálogo de fuentes CSV', href: 'data/descargas/catalogo-fuentes.csv', file: 'catalogo-fuentes.csv' },
    ],
    columns: [
      { key: 'nombre', label: 'Fuente', type: 'text' },
      { key: 'tema', label: 'Tema', type: 'text' },
      { key: 'estadoLabel', label: 'Estado', type: 'text', render: (r) => renderScopeBadge(r.estadoTipo, r.estadoLabel) },
      { key: 'nivelLabel', label: 'Ámbito', type: 'text' },
      { key: 'registros', label: 'Registros', type: 'number', fmt: fmtInt },
      { key: 'cobertura', label: 'Cobertura', type: 'text' },
      { key: 'detalle', label: 'Detalle', type: 'text' },
      {
        key: 'urlExterna',
        label: 'Enlace',
        type: 'text',
        sortable: false,
        render: (r) => {
          const safeUrl = sanitizeExternalUrl(r.urlExterna);
          return safeUrl
            ? `<a href="${escapeHtml(safeUrl)}" target="_blank" rel="noopener noreferrer">Abrir enlace</a>`
            : 'Sin enlace';
        },
      },
    ],
  },
};

async function initDatos() {
  const tabList = document.getElementById('datos-tabs');
  const tableEl = document.getElementById('tbl-datos');
  if (!tabList || !tableEl) return;

  const data = await fetchJson('data/datos.json');

  const badgeEl = document.getElementById('datos-tab-badge');
  const subtitleEl = document.getElementById('datos-tab-subtitle');
  const captionEl = document.getElementById('datos-table-caption');
  const catastralNote = document.getElementById('datos-catastral-note');
  const subToggle = document.getElementById('datos-subtoggle');
  const filterInput = document.getElementById('datos-filter');
  const countEl = document.getElementById('datos-count');
  const downloadsEl = document.getElementById('datos-active-downloads');
  const sortStatus = document.getElementById('datos-sort-status');

  let activeTab = 'catalogo';
  let activeTerrSub = 'macrodistritos';

  const getRowsForTab = () => {
    if (activeTab === 'catalogo') return data.catalogo;
    if (activeTab === 'metas') return data.metas;
    if (activeTab === 'anuario') return data.anuario;
    if (activeTab === 'indicadores') return data.indicadores;
    if (activeTab === 'territorio') {
      return activeTerrSub === 'macrodistritos' ? data.territorioMacro : data.territorioDist;
    }
    if (activeTab === 'educacion') return data.educacion;
    if (activeTab === 'aire') return data.aireMensual;
    if (activeTab === 'catastral') return data.catastral;
    if (activeTab === 'fuentes') return data.fuentes;
    return [];
  };

  const applyFilter = () => {
    const query = normalizeText(filterInput?.value || '');
    const tokens = query ? query.split(/\s+/).filter(Boolean) : [];
    const rows = [...tableEl.tBodies[0].rows];
    let visible = 0;

    for (const tr of rows) {
      const hay = tr.dataset.search || '';
      const matches = tokens.length === 0 || tokens.every((t) => hay.includes(t));
      tr.hidden = !matches;
      if (matches) visible += 1;
    }

    if (countEl) {
      countEl.textContent = `Mostrando ${fmtInt(visible)} de ${fmtInt(rows.length)} registros`;
    }
  };

  const renderTab = () => {
    const cfg = TAB_CONFIG[activeTab] || TAB_CONFIG.catalogo;
    const rows = getRowsForTab();

    if (badgeEl) badgeEl.textContent = cfg.badge;
    if (subtitleEl) subtitleEl.textContent = typeof cfg.subtitle === 'function' ? cfg.subtitle(data) : cfg.subtitle;
    if (captionEl) captionEl.textContent = typeof cfg.caption === 'function' ? cfg.caption(data) : cfg.caption;
    if (catastralNote) catastralNote.hidden = activeTab !== 'catastral';
    if (subToggle) subToggle.hidden = activeTab !== 'territorio';
    if (sortStatus) sortStatus.textContent = '';

    if (downloadsEl) {
      downloadsEl.innerHTML = cfg.downloads
        .map(
          (d) =>
            `<a class="editorial-btn" href="${escapeHtml(resolveDataUrl(d.href))}" download="${escapeHtml(d.file)}">${escapeHtml(d.label)}</a>`,
        )
        .join('');
    }

    // Encabezados sin aria-sort inicial (primera activación ordena ascendente y reordena filas)
    tableEl.tHead.innerHTML = `<tr>${cfg.columns
      .map((c) => {
        const isNum = c.type === 'number';
        if (c.sortable === false) {
          return `<th scope="col" class="${isNum ? 'num' : ''}">${escapeHtml(c.label)}</th>`;
        }
        return `<th scope="col" data-type="${c.type}" class="${isNum ? 'num' : ''}">
          <button type="button" commandfor="tbl-datos" command="--sort" aria-description="Ordenable">
            <span class="th-label">${escapeHtml(c.label)}</span>
            <span class="sort-indicator" aria-hidden="true"></span>
          </button>
        </th>`;
      })
      .join('')}</tr>`;

    tableEl.tBodies[0].innerHTML = rows
      .map((r) => {
        const searchParts = typeof cfg.searchExtra === 'function' ? [...cfg.searchExtra(r)] : [];
        const tds = cfg.columns
          .map((c) => {
            const raw = r[c.key];
            const sortRaw = typeof c.sortValue === 'function' ? c.sortValue(r) : raw;
            const isNum = c.type === 'number';
            const dataVal = sortRaw === null || sortRaw === undefined ? '' : String(sortRaw);
            let cellHtml;
            if (typeof c.render === 'function') {
              cellHtml = c.render(r);
            } else if (isNum) {
              cellHtml = c.fmt ? c.fmt(raw) : fmtInt(raw);
            } else {
              cellHtml = fmtText(raw);
            }
            if (c.key !== 'urlExterna' && c.key !== 'enlace' && c.key !== 'id') {
              searchParts.push(String(sortRaw ?? ''));
              if (c.key === 'mes' && r.mesNombre) searchParts.push(r.mesNombre);
            } else if (activeTab === 'metas' && c.key === 'id') {
              searchParts.push(String(r.id ?? ''));
            }
            return `<td class="${isNum ? 'num' : ''}" data-value="${escapeHtml(dataVal)}">${cellHtml}</td>`;
          })
          .join('');
        const searchKey = normalizeText(searchParts.filter(Boolean).join(' '));
        return `<tr data-search="${escapeHtml(searchKey)}">${tds}</tr>`;
      })
      .join('');

    initSortableTable(tableEl, sortStatus);
    applyFilter();
  };

  const tabCtrl = initTabBar(tabList, (tab) => {
    activeTab = tab.dataset.tab || 'catalogo';
    if (filterInput) filterInput.value = '';
    renderTab();
  });

  subToggle?.addEventListener('click', (ev) => {
    const btn = ev.target?.closest?.('button[data-sub]');
    if (!btn) return;
    activeTerrSub = btn.dataset.sub;
    for (const b of subToggle.querySelectorAll('button[data-sub]')) {
      b.setAttribute('aria-pressed', b.dataset.sub === activeTerrSub ? 'true' : 'false');
    }
    renderTab();
  });

  filterInput?.addEventListener('input', applyFilter);

  const params = new URLSearchParams(window.location.search);
  const urlTab = params.get('tab');
  if (urlTab && TAB_CONFIG[urlTab]) {
    tabCtrl?.activateByValue('tab', urlTab);
  } else {
    renderTab();
  }
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initDatos, { once: true });
} else {
  initDatos();
}
