/**
 * Vista 2 — Indicadores (Observable JS Runtime + Inspector + Plot).
 * Catálogo unificado GAMLP (618 cuadros) + fuentes federadas + Contexto departamental y nacional.
 * Todos los gráficos declaran escalas y dominios explícitos (0 advertencias de Plot).
 */

import {
  Plot,
  PALETTE,
  PLOT_STYLE,
  createOjsRuntime,
  defineResponsivePlotCell,
  fetchJson,
  getBasePath,
  truncateLabel,
} from './runtime.js';
import { escapeHtml, fmtCompact, fmtDec, fmtInt, fmtNumberSmart, initTabBar, normalizeText } from '../lib/ui.js';

const BADGE_CLASSES = {
  municipal: 'scope-badge--municipal',
  macrodistrito: 'scope-badge--macrodistrito',
  'distrito-municipal': 'scope-badge--distrito-municipal',
  'distrito-catastral': 'scope-badge--distrito-catastral',
  estacion: 'scope-badge--estacion',
  departamental: 'scope-badge--departamental',
  nacional: 'scope-badge--nacional',
};

const MULTI_PALETTE = [PALETTE.navy, PALETTE.ochre, PALETTE.terracotta, PALETTE.navyMid, PALETTE.slate, '#4B7A6B'];

const TOPIC_PATTERNS = {
  Clima: /\b(clima\w*|temperatura\w*|precipitacion\w*|humedad|lluvia\w*|viento\w*|radiacion|meteorolog\w*|ozono|pm10|pm2|dioxido|calidad del aire|monitoreo|ambiente|ambiental\w*|aire|san juan|forest\w*|arbol\w*|verde\w*|emision\w*)\b/,
  Población: /\b(poblacion\w*|demograf\w*|habitante\w*|nacimient\w*|defuncion\w*|mortalidad|fecundidad|migracion|censo|grupos? de edad|esperanza de vida)\b/,
  Pobreza: /\b(pobreza\w*|gini|nbi|necesidades basicas|desigualdad|linea de pobreza|indigencia|vulnerab\w*)\b/,
  Empleo: /\b(empleo\w*|desempleo|ocupacion\w*|laboral\w*|trabajador\w*|trabajo|salario\w*|ingreso\w*|remuneracion\w*|desocupad\w*|actividad economica|pib|producto interno|empresa\w*|feria\w*)\b/,
  Educación: /\b(educa\w*|escuel\w*|colegio\w*|estudiant\w*|docent\w*|matricula\w*|alfabet\w*|desayuno escolar|alimento complementario|biblioteca\w*|universidad\w*|aula\w*|primaria|secundaria|beca\w*)\b/,
  Salud: /\b(salud|hospital\w*|medic\w*|enferm\w*|vacuna\w*|nutricion\w*|discapacidad|seguro de salud|matern\w*|infantil|consulta\w*|covid|epidemi\w*|farmac\w*|sanitar\w*|odontolog\w*|parto\w*|embarazo\w*|mortalidad|morbilidad|centro de salud)\b/,
  Residuos: /\b(residuo\w*|basura|relleno\w*|recicl\w*|aseo|limpieza|desech\w*|alpacoma|saka churu|sak´a churu|compost\w*)\b/,
  Seguridad: /\b(seguridad|polici\w*|delit\w*|robo\w*|violencia|accidente\w*|transito|felcc|felcv|alumbrado|iluminacion|luminaria\w*|camara\w*|modulo\w*|estacion\w* integral\w*|defensoria|intenden\w*|decomis\w*)\b/,
  Cultura: /\b(cultura\w*|museo\w*|teatro\w*|patrimonio|turism\w*|mirador\w*|biblioteca\w*|festival\w*|arte|artistic\w*|folkl\w*|danza|musica|libro\w*|casa de la cultura|espacio interactivo|cinemateca|fiesta|entrada)\b/,
};

const RATE_UNIT_RE = /(%|°c|grados?\s+cent|tasa|índice|indice|promedio|por\s+100|bs\/|usd\/|µg|μg|mg\/|hab\/|km2|km²|en porcentaje)/i;
const TOTAL_CAT_RE = /^(total|general|municipio de la paz)$/i;

function setBadge(el, nivelTipo, nivelLabel) {
  if (!el) return;
  el.className = `scope-badge ${BADGE_CLASSES[nivelTipo] || 'scope-badge--municipal'}`;
  el.textContent = nivelLabel || 'Municipal';
}

function sanitizeExternalUrl(raw) {
  const s = String(raw || '').trim();
  if (!s) return null;
  try {
    const u = new URL(s);
    if (u.protocol !== 'https:') return null;
    return u.toString();
  } catch {
    return null;
  }
}

function compactScopeLabel(r) {
  const shortUt = (r.unidadTerritorial || r.macroNombre || '')
    .replace(/^Municipio de La Paz$/i, 'La Paz (Mun.)')
    .replace(/^BOLIVIA URBANA$/i, 'Bolivia urbana')
    .replace(/^BOLIVIA RURAL$/i, 'Bolivia rural');
  const shortCat = (r.categoria || '')
    .replace(/^LÍNEAS DE POBREZA EXTREMA$/i, 'Pobreza extrema')
    .replace(/^LÍNEAS DE POBREZA$/i, 'Pobreza moderada');
  return shortCat && !TOTAL_CAT_RE.test(shortCat.trim()) ? `${shortUt} · ${shortCat}` : shortUt || 'Total';
}

function formatPovertyLineName(raw) {
  const s = String(raw || '').trim();
  if (/extrema/i.test(s)) return 'Pobreza extrema';
  if (/pobreza/i.test(s)) return 'Pobreza moderada';
  return s || 'Serie';
}

function matchesTopic(item, topic) {
  if (!topic || topic === 'Todos') return true;
  const re = TOPIC_PATTERNS[topic];
  if (!re) return true;
  const titleNorm = normalizeText(item.titulo);
  if (re.test(titleNorm)) return true;
  if (topic === 'Clima' && /senamhi/i.test(item.fuente || '')) return true;
  return false;
}

function computeSafeLinearDomain(minRaw, maxRaw, { includeZero = true, padNeg = 0.12, padPos = 0.12 } = {}) {
  let minV = includeZero ? Math.min(0, minRaw) : minRaw;
  let maxV = includeZero ? Math.max(0, maxRaw) : maxRaw;
  if (!Number.isFinite(minV)) minV = 0;
  if (!Number.isFinite(maxV)) maxV = 1;
  if (minV < 0) minV *= 1 + padNeg;
  if (maxV > 0) maxV *= 1 + padPos;
  if (minV === maxV) {
    if (minV === 0) return [0, 1];
    return minV > 0 ? [0, minV * 1.15] : [minV * 1.15, 0];
  }
  return [minV, maxV];
}

function rankTopSeries(mapEntries, maxSeries = 6) {
  const ranked = [...mapEntries].sort((a, b) => {
    const aPriority = /^(total|promedio|temperatura ambiente promedio)/i.test(a.key.trim()) ? 1 : 0;
    const bPriority = /^(total|promedio|temperatura ambiente promedio)/i.test(b.key.trim()) ? 1 : 0;
    if (aPriority !== bPriority) return bPriority - aPriority;
    if (b.yearsCount !== a.yearsCount) return b.yearsCount - a.yearsCount;
    return Math.abs(b.latestAbs) - Math.abs(a.latestAbs);
  });
  return {
    selected: ranked.slice(0, maxSeries).map((e) => e.key),
    totalSeries: ranked.length,
  };
}

function resolveCatalogItemFromParams(catalogIndex, seriesGamlp, params) {
  const urlCatalogo = params.get('catalogo');
  const urlCat = params.get('categoria');
  const urlSerie = params.get('serie');

  if (urlCatalogo) {
    const raw = urlCatalogo.trim();
    let hit = catalogIndex.find((c) => c.id === raw);
    if (hit) return hit;
    if (raw.startsWith('anuario:')) {
      const code = raw.slice('anuario:'.length).trim();
      hit = catalogIndex.find((c) => c.codigoTabla === code);
      if (hit) return hit;
    }
    if (raw.startsWith('sit:')) {
      const cdrId = raw.slice('sit:'.length).trim();
      hit = catalogIndex.find((c) => String(c.cdrId) === cdrId);
      if (hit) return hit;
    }
  }

  if (urlSerie) {
    const hit = catalogIndex.find((c) => c.codigoTabla === urlSerie.trim());
    if (hit) return hit;
  }

  if (urlCat) {
    const catSeries = seriesGamlp.filter((s) => String(s.categoriaId) === urlCat.trim());
    if (catSeries.length) {
      const targetCode = catSeries[0].codigoTabla;
      const hit = catalogIndex.find((c) => c.codigoTabla === targetCode);
      if (hit) return hit;
    }
  }

  return null;
}

function normalizeRows(rawRows, item) {
  return (rawRows || [])
    .map((r) => ({
      anio: r.anio !== null && r.anio !== undefined && Number.isFinite(Number(r.anio)) ? Number(r.anio) : null,
      periodo: r.periodo || '',
      estadoAnio: r.estadoAnio || '',
      nivelTipo: r.nivelTipo || item.nivelTipo || 'municipal',
      nivelLabel: r.nivelLabel || item.nivelLabel || 'Municipal',
      macroNombre: r.macroNombre || '',
      unidadTerritorial: r.unidadTerritorial || r.macroNombre || '',
      categoria: String(r.categoriaValor ?? r.categoria ?? 'Total').trim() || 'Total',
      indicador: r.indicador || '',
      dimension: r.dimensionLabel ?? r.dimension ?? '',
      unidad: r.unidad || item.unidad || '',
      valor: r.valor === null || r.valor === undefined || r.valor === '' ? Number.NaN : Number(r.valor),
    }))
    .filter((r) => Number.isFinite(r.valor));
}

function scopeDisplayName(nivelTipo, fallback) {
  if (nivelTipo === 'municipal') return 'Municipal';
  if (nivelTipo === 'macrodistrito') return 'Macrodistrito';
  if (nivelTipo === 'distrito-municipal') return 'Distrito municipal';
  if (nivelTipo === 'distrito-catastral') return 'Distrito catastral';
  if (nivelTipo === 'estacion') return 'Estación de monitoreo';
  if (nivelTipo === 'departamental') return 'Contexto departamental';
  if (nivelTipo === 'nacional') return 'Contexto nacional';
  return fallback || 'Municipal';
}

function formatCatalogCode(item) {
  if (item.codigoTabla) return `Tabla ${item.codigoTabla}`;
  if (item.cdrId) return `Cuadro ${item.cdrId}`;
  return '';
}

function unitShort(unit) {
  const u = String(unit || '').trim();
  if (!u || u === 'N/D' || u === 'unidades') return u === 'N/D' ? '' : u;
  if (/^grados?\s+cent/i.test(u)) return '°C';
  if (/^porcentaje$/i.test(u)) return '%';
  return u;
}

async function initIndicadores() {
  const tabList = document.getElementById('indicadores-tabs');
  if (!tabList) return;

  const basePath = document.getElementById('panel-ind-catalogo')?.dataset?.base || getBasePath();
  const data = await fetchJson('data/indicadores.json');

  // --- Lazy catalog index & slice cache ---
  let catalogIndex = null;
  let catalogPromise = null;
  const sliceCache = new Map();

  const ensureCatalogIndex = async () => {
    if (catalogIndex) return catalogIndex;
    if (!catalogPromise) {
      catalogPromise = fetchJson('data/catalogo-index.json').then((arr) => {
        catalogIndex = Array.isArray(arr) ? arr : [];
        return catalogIndex;
      });
    }
    return catalogPromise;
  };

  const loadSliceRows = async (item) => {
    if (!item?.tieneDatos || !item.sliceKey) return [];
    let payload = sliceCache.get(item.sliceKey);
    if (!payload) {
      payload = await fetchJson(`data/${item.sliceKey}`);
      sliceCache.set(item.sliceKey, payload);
    }
    if (item.sliceKey.startsWith('gamlp/')) {
      const matched = (payload.observaciones || []).filter((r) => r.codigoTabla === item.codigoTabla);
      return normalizeRows(matched, item);
    }
    const raw = payload.cuadros?.[String(item.cdrId)] || [];
    return normalizeRows(raw, item);
  };

  // --- Panels & Tabs ---
  const panels = {
    catalogo: document.getElementById('panel-ind-catalogo'),
    federados: document.getElementById('panel-ind-federados'),
    contexto: document.getElementById('panel-ind-contexto'),
  };

  // --- Catalog DOM ---
  const chipBar = document.getElementById('ind-cat-chips');
  const capSelect = document.getElementById('ind-cat-capitulo');
  const desafioSelect = document.getElementById('ind-cat-desafio');
  const searchInput = document.getElementById('ind-cat-search');
  const onlyDataCheck = document.getElementById('ind-cat-only-data');
  const cuadroSelect = document.getElementById('ind-cat-cuadro');
  const countEl = document.getElementById('ind-cat-count');
  const guardBox = document.getElementById('ind-cat-guard');

  const badgeEl = document.getElementById('ind-cat-badge');
  const codeEl = document.getElementById('ind-cat-code');
  const titleEl = document.getElementById('ind-cat-title');
  const noteEl = document.getElementById('ind-cat-note');
  const sourceEl = document.getElementById('ind-cat-source');
  const spanEl = document.getElementById('ind-cat-span');
  const emptyBox = document.getElementById('ind-cat-empty');
  const emptyText = document.getElementById('ind-cat-empty-text');
  const emptyLink = document.getElementById('ind-cat-empty-link');
  const factsEl = document.getElementById('ind-cat-facts');
  const breakSubEl = document.getElementById('ind-cat-breakdown-sub');
  const chartHost = document.getElementById('chart-ind-cat');
  const breakHost = document.getElementById('chart-ind-cat-breakdown');
  const desafioLinkWrap = document.getElementById('ind-cat-desafio-link');
  const desafioAnchor = document.getElementById('ind-cat-desafio-anchor');

  // --- Federados DOM (preserved IDs) ---
  const fedTemaSel = document.getElementById('ind-fed-tema');
  const fedFuenteSel = document.getElementById('ind-fed-fuente');
  const fedIndSel = document.getElementById('ind-fed-indicador');
  const fedBadge = document.getElementById('ind-fed-badge');
  const fedTitle = document.getElementById('ind-fed-title');
  const fedSource = document.getElementById('ind-fed-source');
  const fedUnit = document.getElementById('ind-fed-unit');
  const fedFacts = document.getElementById('ind-fed-facts');
  const fedHost = document.getElementById('chart-ind-fed');

  // --- Contexto DOM (preserved IDs) ---
  const ctxDeptSel = document.getElementById('ind-ctx-dept-select');
  const ctxDeptSub = document.getElementById('ind-ctx-dept-sub');
  const ctxDeptSrc = document.getElementById('ind-ctx-dept-source');
  const ctxDeptHost = document.getElementById('chart-ind-ctx-dept');

  const ctxNacSel = document.getElementById('ind-ctx-nac-select');
  const ctxNacSub = document.getElementById('ind-ctx-nac-sub');
  const ctxNacSrc = document.getElementById('ind-ctx-nac-source');
  const ctxNacHost = document.getElementById('chart-ind-ctx-nac');

  // --- URL Params ---
  const params = new URLSearchParams(window.location.search);
  const urlVista = params.get('vista');
  const urlTema = params.get('tema');
  const urlDesafio = params.get('desafio');

  let activeTopic = 'Todos';
  let catalogHydrated = false;
  let catReqId = 0;

  const getFilteredCatalog = () => {
    const list = catalogIndex || [];
    const capVal = capSelect?.value || 'Todos';
    const desVal = desafioSelect?.value || 'Todos';
    const onlyData = Boolean(onlyDataCheck?.checked);
    const qTokens = normalizeText(searchInput?.value || '')
      .split(/\s+/)
      .filter(Boolean);

    return list.filter((item) => {
      if (onlyData && !item.tieneDatos) return false;
      if (capVal !== 'Todos' && String(item.capitulo) !== capVal) return false;
      if (desVal !== 'Todos' && item.desafioId !== desVal) return false;
      if (!matchesTopic(item, activeTopic)) return false;
      if (qTokens.length) {
        const hay = normalizeText(`${item.searchText || ''} ${item.titulo || ''} ${item.codigoTabla || ''} ${item.cdrId || ''}`);
        if (!qTokens.every((tok) => hay.includes(tok))) return false;
      }
      return true;
    });
  };

  const renderCuadroOptions = (preferredId = null) => {
    const totalAll = catalogIndex?.length || 0;
    const filtered = getFilteredCatalog();
    const withDataCount = filtered.filter((c) => c.tieneDatos).length;

    if (countEl) {
      if (filtered.length === 0) {
        countEl.textContent = '· 0 cuadros coinciden';
      } else if (onlyDataCheck?.checked) {
        countEl.textContent = `· ${fmtInt(filtered.length)} cuadros con datos (de ${fmtInt(totalAll)})`;
      } else {
        countEl.textContent = `· Mostrando ${fmtInt(filtered.length)} de ${fmtInt(totalAll)} (${fmtInt(withDataCount)} con datos)`;
      }
    }

    if (!cuadroSelect) return '';

    if (!filtered.length) {
      cuadroSelect.innerHTML = '<option value="">Sin cuadros para los filtros actuales</option>';
      cuadroSelect.disabled = true;
      return '';
    }

    cuadroSelect.disabled = false;
    cuadroSelect.innerHTML = filtered
      .map((item) => {
        const prefix = item.codigoTabla ? `${item.codigoTabla}` : `#${item.cdrId}`;
        const years = item.tieneDatos && item.anioMin ? ` (${item.anioMin}${item.anioMax && item.anioMax !== item.anioMin ? `–${item.anioMax}` : ''})` : ' (índice)';
        return `<option value="${escapeHtml(item.id)}">${escapeHtml(prefix)} · ${escapeHtml(truncateLabel(item.titulo, 92))}${escapeHtml(years)}</option>`;
      })
      .join('');

    if (preferredId && filtered.some((c) => c.id === preferredId)) {
      cuadroSelect.value = preferredId;
    } else if (filtered.some((c) => c.id === 'sit:215')) {
      cuadroSelect.value = 'sit:215';
    } else {
      cuadroSelect.value = filtered[0].id;
    }
    return cuadroSelect.value;
  };

  const populateCatalogInitial = async (ojsMain = null) => {
    const idx = await ensureCatalogIndex();
    if (catalogHydrated) return;
    catalogHydrated = true;

    const targetItem = resolveCatalogItemFromParams(idx, data.seriesGamlp, params);

    if (urlDesafio && data.desafiosU4ssc?.some((d) => d.id === urlDesafio) && !targetItem) {
      if (desafioSelect) desafioSelect.value = urlDesafio;
    }

    // If URL targets an index-only cuadro, automatically show index-only entries so it renders cleanly.
    if (targetItem && !targetItem.tieneDatos && onlyDataCheck) {
      onlyDataCheck.checked = false;
    }

    const selectedId = renderCuadroOptions(targetItem?.id || null);
    if (ojsMain) {
      ojsMain.redefine('catalogId', [], () => selectedId);
    }
  };

  // --- Populate Federados BEFORE creating Observable cells ---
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

  // --- Determine initial active tab (activate BEFORE defining Plot cells) ---
  const initialTab = urlVista === 'federados' ? 'federados' : urlVista === 'contexto' ? 'contexto' : 'catalogo';

  const ojs = createOjsRuntime();
  const { main } = ojs;

  const tabCtrl = initTabBar(tabList, async (activeTab) => {
    const target = activeTab.dataset.panel;
    for (const [k, el] of Object.entries(panels)) {
      if (el) el.hidden = k !== target;
    }
    if (target === 'catalogo' && !catalogHydrated) {
      catReqId += 1;
      await populateCatalogInitial(main);
    }
  });

  if (initialTab === 'federados') {
    tabCtrl?.activateByValue('panel', 'federados');
  } else if (initialTab === 'contexto') {
    tabCtrl?.activateByValue('panel', 'contexto');
  } else {
    // Default tab is Catálogo: load catalogo-index.json immediately for first paint
    await populateCatalogInitial(null);
  }

  // =========================================================================
  // OBSERVABLE JS RUNTIME + INSPECTOR
  // =========================================================================
  main.define('indicadoresData', [], () => data);
  main.define('catalogId', [], () => cuadroSelect?.value || '');
  main.define('catalogFilterKey', [], () => `${desafioSelect?.value || 'Todos'}|${capSelect?.value || 'Todos'}|${activeTopic}`);
  main.define('fedTheme', [], () => fedTemaSel?.value || 'Todos');
  main.define('fedSource', [], () => fedFuenteSel?.value || '');
  main.define('fedIndicator', [], () => fedIndSel?.value || '');
  main.define('ctxDept', [], () => ctxDeptSel?.value || 'comex');
  main.define('ctxNac', [], () => ctxNacSel?.value || 'ipc');

  // =========================================================================
  // PANEL 1: CATÁLOGO UNIFICADO GAMLP (618 cuadros)
  // =========================================================================
  const setEmptyState = (show, text = '', url = null, ctaLabel = 'Abrir en portal GAMLP') => {
    if (emptyBox) emptyBox.hidden = !show;
    if (chartHost) chartHost.hidden = show;
    if (emptyText) emptyText.textContent = text;
    if (emptyLink) {
      const safe = sanitizeExternalUrl(url);
      if (show && safe) {
        emptyLink.hidden = false;
        emptyLink.href = safe;
        emptyLink.textContent = ctaLabel;
      } else if (show && url && url.startsWith(basePath)) {
        emptyLink.hidden = false;
        emptyLink.href = url;
        emptyLink.textContent = ctaLabel;
      } else {
        emptyLink.hidden = true;
        emptyLink.removeAttribute('href');
      }
    }
  };

  main.define('catalogBundle', ['indicadoresData', 'catalogId', 'catalogFilterKey'], async (d, selectedId) => {
    const reqId = catReqId;
    if (!catalogHydrated) return null;

    if (!selectedId) {
      const desVal = desafioSelect?.value || 'Todos';
      if (guardBox) {
        guardBox.hidden = true;
        guardBox.textContent = '';
      }
      if (badgeEl) setBadge(badgeEl, 'municipal', 'Catálogo');
      if (codeEl) codeEl.textContent = '';
      if (titleEl) titleEl.textContent = 'Ningún cuadro coincide con los filtros actuales.';
      if (noteEl) {
        noteEl.hidden = true;
        noteEl.textContent = '';
      }
      if (sourceEl) sourceEl.textContent = 'Fuente: Catálogo Estadístico Municipal GAMLP';
      if (spanEl) spanEl.textContent = '';
      if (factsEl) factsEl.innerHTML = '<dt>Resultados</dt><dd>0 cuadros</dd>';
      if (breakSubEl) breakSubEl.textContent = 'Ajuste el filtro de capítulo, desafío, tema o búsqueda.';
      if (desafioLinkWrap) desafioLinkWrap.hidden = true;

      if (desVal !== 'Todos') {
        const desMeta = d.desafiosU4ssc?.find((x) => x.id === desVal);
        setEmptyState(
          true,
          `No hay cuadros del catálogo municipal directamente asignados a ${desVal}${desMeta ? ` (${desMeta.tituloCorto})` : ''}. Puede revisar las fuentes y metas en la vista Metas.`,
          `${basePath}metas/?desafio=${encodeURIComponent(desVal)}`,
          `Ver ${desVal} en Metas`,
        );
      } else {
        setEmptyState(true, 'Pruebe limpiando el texto de búsqueda o desactivando "Solo con datos" para ver también los registros de índice.');
      }
      return { empty: true };
    }

    const item = catalogIndex?.find((c) => c.id === selectedId);
    if (!item) return null;

    const gamlpMeta = item.codigoTabla ? d.seriesGamlp.find((s) => s.codigoTabla === item.codigoTabla) : null;
    const summary = item.codigoTabla ? d.gamlpSeriesResumen[item.codigoTabla] : null;

    // Fetch slice lazily with race guard
    const rows = await loadSliceRows(item);
    if (reqId !== catReqId || (cuadroSelect?.value && cuadroSelect.value !== item.id)) {
      return null;
    }

    // Common header metadata
    if (codeEl) codeEl.textContent = formatCatalogCode(item);
    if (titleEl) titleEl.textContent = item.titulo;
    if (sourceEl) sourceEl.textContent = `Fuente: ${item.fuente || gamlpMeta?.fuenteNombre || 'GAMLP'}`;

    if (desafioLinkWrap && desafioAnchor) {
      if (item.desafioId) {
        desafioLinkWrap.hidden = false;
        desafioAnchor.href = `${basePath}metas/?desafio=${encodeURIComponent(item.desafioId)}`;
        desafioAnchor.textContent = `Ver desafío ${item.desafioId} en Metas`;
      } else {
        desafioLinkWrap.hidden = true;
      }
    }

    // Directory / index-only cuadro (no tabular series)
    if (!item.tieneDatos || !rows.length) {
      setBadge(badgeEl, item.nivelTipo, item.nivelLabel);
      if (guardBox) {
        guardBox.hidden = true;
        guardBox.textContent = '';
      }
      if (noteEl) {
        noteEl.hidden = true;
        noteEl.textContent = '';
      }
      if (spanEl) spanEl.textContent = 'Registro de índice · Sin serie numérica local';
      if (breakSubEl) breakSubEl.textContent = 'Ficha catalogada sin tabla numérica descargable.';
      if (factsEl) {
        factsEl.innerHTML = [
          `<dt>Estado</dt><dd>Solo índice</dd>`,
          `<dt>Capítulo</dt><dd>${escapeHtml(item.capituloNombre)}</dd>`,
          `<dt>Ámbito</dt><dd>${escapeHtml(item.nivelLabel)}</dd>`,
          item.desafioId ? `<dt>Desafío</dt><dd>${escapeHtml(item.desafioId)}</dd>` : '',
        ].filter(Boolean).join('');
      }
      setEmptyState(
        true,
        'Este cuadro figura como referencia de índice o directorio en el portal estadístico del GAMLP y no cuenta con una serie numérica tabular local.',
        item.portalUrl,
        'Abrir en portal GAMLP',
      );
      return { empty: true };
    }

    setEmptyState(false);

    // 1. Analytical guards (catastral, mixed national 2.02.01, departamental, nacional)
    const isMixedPoverty = Boolean(gamlpMeta?.tieneContextoNacional);
    const isCatastral = Boolean(gamlpMeta?.esCatastral || item.nivelTipo === 'distrito-catastral');
    const isDepartamental = Boolean(gamlpMeta?.esDepartamental || item.nivelTipo === 'departamental');
    const isNacional = item.nivelTipo === 'nacional';

    if (guardBox) {
      if (isCatastral) {
        const catDistCount = d.resumenConteos?.distritosCatastrales;
        const munDistCount = d.resumenConteos?.distritosMunicipales;
        guardBox.hidden = false;
        guardBox.textContent =
          catDistCount && munDistCount
            ? `Aviso catastral: este cuadro emplea los ${fmtInt(catDistCount)} distritos catastrales del GAMLP y no se cruza espacialmente con los ${fmtInt(munDistCount)} distritos municipales.`
            : 'Aviso catastral: este cuadro emplea distritos catastrales del GAMLP y no se cruza espacialmente con los distritos municipales.';
      } else if (isMixedPoverty) {
        guardBox.hidden = false;
        guardBox.textContent =
          'Contexto nacional: este cuadro incluye referencias nacionales (Bolivia urbana y rural) separadas del ámbito municipal. El gráfico muestra exclusivamente el Municipio de La Paz y el desglose separa cada línea de pobreza por ámbito.';
      } else if (isDepartamental) {
        guardBox.hidden = false;
        guardBox.textContent =
          'Contexto departamental: este cuadro corresponde al ámbito departamental y se presenta separado de los totales municipales.';
      } else if (isNacional) {
        guardBox.hidden = false;
        guardBox.textContent =
          'Contexto nacional: este cuadro corresponde a una referencia nacional y no representa una cifra exclusiva del municipio de La Paz.';
      } else {
        guardBox.hidden = true;
        guardBox.textContent = '';
      }
    }

    // 2. Unit consistency guard (never blend incompatible units like %, Bs, miles de personas)
    const unitCounts = new Map();
    for (const r of rows) {
      const u = String(r.unidad || '').trim();
      if (u) unitCounts.set(u, (unitCounts.get(u) || 0) + 1);
    }
    let effectiveUnit = unitShort(summary?.unidadResumen || item.unidad || '');
    let scopedRows = rows;
    if (unitCounts.size > 1) {
      const preferred = summary?.unidadResumen && unitCounts.has(summary.unidadResumen)
        ? summary.unidadResumen
        : [...unitCounts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0], 'es'))[0][0];
      effectiveUnit = unitShort(preferred);
      scopedRows = rows.filter((r) => String(r.unidad || '').trim() === preferred);
    } else if (summary?.unidadResumen && !item.sliceKey.startsWith('catalogo/')) {
      effectiveUnit = unitShort(summary.unidadResumen);
    }

    const distinctNiveles = [...new Set(scopedRows.map((r) => r.nivelTipo).filter(Boolean))];
    const hasMixedScope = distinctNiveles.length > 1;
    if (isMixedPoverty) {
      setBadge(badgeEl, 'nacional', 'Municipal · Contexto nacional');
    } else if (hasMixedScope) {
      const hasMun = distinctNiveles.includes('municipal');
      const hasSub = distinctNiveles.some((n) => n === 'macrodistrito' || n === 'distrito-municipal');
      setBadge(badgeEl, distinctNiveles[0], hasMun && hasSub ? 'Municipal y desagregado' : scopeDisplayName(distinctNiveles[0], item.nivelLabel));
    } else {
      setBadge(badgeEl, item.nivelTipo, item.nivelLabel);
    }

    const unitSuffix = effectiveUnit ? ` ${effectiveUnit}` : '';
    const years = [...new Set(scopedRows.map((r) => r.anio).filter((y) => Number.isFinite(y)))].sort((a, b) => a - b);
    const maxYear = years.at(-1) ?? null;
    if (spanEl) {
      const cov = years.length >= 2 ? `${years[0]}–${years.at(-1)}` : years.length === 1 ? `${years[0]}` : 'Sin año';
      spanEl.textContent = effectiveUnit ? `Cobertura: ${cov} · Unidad: ${effectiveUnit}` : `Cobertura: ${cov}`;
    }

    const isNonAdditive = Boolean(
      item.esTasaNoAditiva || summary?.agregacion === 'promedio' || RATE_UNIT_RE.test(item.unidad || '') || RATE_UNIT_RE.test(effectiveUnit),
    );

    if (noteEl) {
      noteEl.hidden = true;
      noteEl.textContent = '';
    }

    // 3A. Special case: 2.02.01 mixed municipal + national poverty lines
    if (isMixedPoverty) {
      const municipalLines = scopedRows
        .filter((r) => r.nivelTipo !== 'nacional' && Number.isFinite(r.anio))
        .map((r) => ({
          anio: r.anio,
          estadoAnio: r.estadoAnio,
          linea: formatPovertyLineName(r.categoria),
          valor: r.valor,
        }))
        .sort((a, b) => a.anio - b.anio || a.linea.localeCompare(b.linea, 'es'));

      const latestYear = maxYear ?? municipalLines.at(-1)?.anio;
      const latestAll = scopedRows.filter((r) => r.anio === latestYear);
      const grouped = new Map();
      for (const r of latestAll) {
        const key = compactScopeLabel(r);
        const prev = grouped.get(key) || { sum: 0, count: 0, nivelTipo: r.nivelTipo };
        prev.sum += r.valor;
        prev.count += 1;
        grouped.set(key, prev);
      }
      const topBars = [...grouped.entries()]
        .map(([etiqueta, b]) => ({
          etiqueta,
          valor: Number((b.sum / b.count).toFixed(2)),
          nivelTipo: b.nivelTipo,
        }))
        .sort((a, b) => b.valor - a.valor)
        .slice(0, 10);

      if (factsEl) {
        const latestMun = municipalLines.filter((r) => r.anio === latestYear);
        const modRow = latestMun.find((r) => r.linea === 'Pobreza moderada');
        const extRow = latestMun.find((r) => r.linea === 'Pobreza extrema');
        factsEl.innerHTML = [
          `<dt>Último año</dt><dd>${escapeHtml(String(latestYear ?? 'Sin dato'))}</dd>`,
          modRow ? `<dt>Pobreza moderada (La Paz)</dt><dd>${fmtNumberSmart(modRow.valor)}${escapeHtml(unitSuffix)}</dd>` : '',
          extRow ? `<dt>Pobreza extrema (La Paz)</dt><dd>${fmtNumberSmart(extRow.valor)}${escapeHtml(unitSuffix)}</dd>` : '',
          `<dt>Ámbito territorial</dt><dd>Municipal y contexto nacional</dd>`,
          `<dt>Observaciones</dt><dd>${fmtInt(item.filas)} (${fmtInt(gamlpMeta.filasMunicipales)} municipal · ${fmtInt(gamlpMeta.filasNacionales)} nacional)</dd>`,
        ].filter(Boolean).join('');
      }
      if (breakSubEl) {
        breakSubEl.textContent = `Comparación municipal y contexto nacional en ${latestYear} (${effectiveUnit}).`;
      }

      return {
        mode: 'mixed-poverty',
        item,
        effectiveUnit,
        municipalLines,
        topBars,
        isMixedScope: true,
      };
    }

    // 3B. Temporal series (>= 2 distinct years)
    if (years.length >= 2) {
      // For mixed territorial scopes (municipal + macro/distrito), isolate municipal rows for annual totals/lines
      const temporalRows = hasMixedScope && scopedRows.some((r) => r.nivelTipo === 'municipal')
        ? scopedRows.filter((r) => r.nivelTipo === 'municipal')
        : scopedRows;

      // Filter to summary indicador if present (Anuario tables with multiple sub-indicators)
      const indicatorFiltered = summary?.indicadorResumen
        ? temporalRows.filter((r) => r.indicador === summary.indicadorResumen)
        : temporalRows;
      const activeTemporal = indicatorFiltered.length ? indicatorFiltered : temporalRows;

      const distinctCats = [...new Set(activeTemporal.map((r) => r.categoria).filter((c) => c && !TOTAL_CAT_RE.test(c)))];
      const distinctTerrs = [...new Set(activeTemporal.map((r) => r.unidadTerritorial).filter(Boolean))];
      const hasExplicitTotal = activeTemporal.some((r) => TOTAL_CAT_RE.test(r.categoria));

      let chartMode = 'single-line';
      let seriesPoints = [];
      let seriesDomain = [];
      let annualPoints = [];

      // Non-additive (rates, °C, %, indices, averages): NEVER sum across categories or territories
      if (isNonAdditive) {
        const useCat = distinctCats.length >= 2;
        const useTerr = !useCat && distinctTerrs.length >= 2;

        if (useCat || useTerr) {
          const keyOf = (r) => (useCat ? r.categoria : r.unidadTerritorial || 'Total');
          const byKeyYear = new Map();
          const metaMap = new Map();
          for (const r of activeTemporal) {
            if (!Number.isFinite(r.anio)) continue;
            const k = keyOf(r);
            const mk = `${k}::${r.anio}`;
            const prev = byKeyYear.get(mk) || { serie: k, anio: r.anio, sum: 0, count: 0 };
            prev.sum += r.valor;
            prev.count += 1;
            byKeyYear.set(mk, prev);

            const mm = metaMap.get(k) || { key: k, years: new Set(), latestAnio: -Infinity, latestAbs: 0 };
            mm.years.add(r.anio);
            if (r.anio >= mm.latestAnio) {
              mm.latestAnio = r.anio;
              mm.latestAbs = Math.abs(prev.sum / prev.count);
            }
            metaMap.set(k, mm);
          }

          const { selected, totalSeries } = rankTopSeries(
            [...metaMap.values()].map((m) => ({ key: m.key, yearsCount: m.years.size, latestAbs: m.latestAbs })),
            6,
          );
          const selectedSet = new Set(selected);
          seriesPoints = [...byKeyYear.values()]
            .filter((p) => selectedSet.has(p.serie))
            .map((p) => ({ serie: p.serie, anio: p.anio, valor: Number((p.sum / p.count).toFixed(2)) }))
            .sort((a, b) => a.anio - b.anio || a.serie.localeCompare(b.serie, 'es'));
          seriesDomain = selected.filter((k) => seriesPoints.some((p) => p.serie === k));
          chartMode = seriesDomain.length >= 2 ? 'multi-line' : 'single-line';

          if (chartMode === 'single-line') {
            annualPoints = seriesPoints.map((p) => ({ anio: p.anio, valor: p.valor, estadoAnio: '' }));
          } else if (totalSeries > selected.length && noteEl) {
            noteEl.hidden = false;
            noteEl.textContent = `Mostrando las ${selected.length} desagregaciones principales de ${totalSeries} (valores promediados, nunca sumados).`;
          }
        } else {
          const byYear = new Map();
          for (const r of activeTemporal) {
            if (!Number.isFinite(r.anio)) continue;
            const prev = byYear.get(r.anio) || { anio: r.anio, sum: 0, count: 0, estadoAnio: r.estadoAnio };
            prev.sum += r.valor;
            prev.count += 1;
            byYear.set(r.anio, prev);
          }
          annualPoints = [...byYear.values()]
            .sort((a, b) => a.anio - b.anio)
            .map((p) => ({ anio: p.anio, valor: Number((p.sum / p.count).toFixed(2)), estadoAnio: p.estadoAnio }));
        }
      } else if (summary?.serie?.length >= 2) {
        // Additive Anuario series: preserve authoritative summary annual series
        annualPoints = summary.serie
          .filter((pt) => Number.isFinite(Number(pt.anio)) && Number.isFinite(Number(pt.valor)))
          .map((pt) => ({ anio: Number(pt.anio), valor: Number(pt.valor), estadoAnio: pt.estadoAnio || '' }));
      } else if (distinctCats.length >= 2 && distinctCats.length <= 5 && !hasExplicitTotal) {
        const byKeyYear = new Map();
        for (const r of activeTemporal) {
          if (!Number.isFinite(r.anio)) continue;
          const k = r.categoria || 'Total';
          const mk = `${k}::${r.anio}`;
          const prev = byKeyYear.get(mk) || { serie: k, anio: r.anio, sum: 0 };
          prev.sum += r.valor;
          byKeyYear.set(mk, prev);
        }
        seriesPoints = [...byKeyYear.values()]
          .map((p) => ({ serie: p.serie, anio: p.anio, valor: Number(p.sum.toFixed(2)) }))
          .sort((a, b) => a.anio - b.anio || a.serie.localeCompare(b.serie, 'es'));
        seriesDomain = [...new Set(seriesPoints.map((p) => p.serie))];
        chartMode = seriesDomain.length >= 2 ? 'multi-line' : 'single-line';
        if (chartMode === 'single-line') {
          annualPoints = seriesPoints.map((p) => ({ anio: p.anio, valor: p.valor, estadoAnio: '' }));
        }
      } else {
        // Additive total: isolate explicit Total rows or sum within single consistent territorial level
        let sumSource = hasExplicitTotal ? activeTemporal.filter((r) => TOTAL_CAT_RE.test(r.categoria)) : activeTemporal;
        if (!hasExplicitTotal && hasMixedScope) {
          const levelOrder = ['municipal', 'macrodistrito', 'distrito-municipal', 'estacion', 'departamental', 'nacional'];
          const chosenLevel = levelOrder.find((lv) => sumSource.some((r) => r.nivelTipo === lv));
          if (chosenLevel) sumSource = sumSource.filter((r) => r.nivelTipo === chosenLevel);
        }
        const byYear = new Map();
        for (const r of sumSource) {
          if (!Number.isFinite(r.anio)) continue;
          const prev = byYear.get(r.anio) || { anio: r.anio, sum: 0, estadoAnio: r.estadoAnio };
          prev.sum += r.valor;
          byYear.set(r.anio, prev);
        }
        annualPoints = [...byYear.values()]
          .sort((a, b) => a.anio - b.anio)
          .map((p) => ({ anio: p.anio, valor: Number(p.sum.toFixed(2)), estadoAnio: p.estadoAnio }));
      }

      // Breakdown for latest year (mean when non-additive, sum when additive)
      const latestYear = maxYear;
      const latestRowsRaw = scopedRows.filter((r) => r.anio === latestYear);
      const latestByInd = summary?.indicadorResumen
        ? latestRowsRaw.filter((r) => r.indicador === summary.indicadorResumen)
        : latestRowsRaw;
      let breakRows = latestByInd.length ? latestByInd : latestRowsRaw;

      // For mixed scopes in breakdown, prefer granular sub-units over duplicate municipal total
      if (hasMixedScope) {
        const subPriority = ['distrito-municipal', 'macrodistrito', 'estacion', 'distrito-catastral'];
        const chosen = subPriority.find((lv) => breakRows.some((r) => r.nivelTipo === lv));
        if (chosen) breakRows = breakRows.filter((r) => r.nivelTipo === chosen);
      }

      const bMacros = new Set(breakRows.map((r) => r.macroNombre).filter(Boolean));
      const bTerrs = new Set(breakRows.map((r) => r.unidadTerritorial).filter(Boolean));
      const bCats = new Set(breakRows.map((r) => r.categoria).filter((c) => c && !TOTAL_CAT_RE.test(c)));

      let groupMode = 'fallback';
      if (isNonAdditive && bCats.size > 1 && (bMacros.size > 1 || bTerrs.size > 1)) groupMode = 'category';
      else if (bMacros.size > 1) groupMode = 'macro';
      else if (bTerrs.size > 1) groupMode = 'territory';
      else if (bCats.size > 1) groupMode = 'category';

      const grouped = new Map();
      for (const r of breakRows) {
        let key = 'Total';
        if (groupMode === 'macro') key = r.macroNombre || r.unidadTerritorial || 'Otro';
        else if (groupMode === 'territory') key = r.unidadTerritorial || r.categoria || 'Total';
        else if (groupMode === 'category') key = r.categoria || r.indicador || 'Total';
        else key = r.indicador || r.categoria || 'Total';

        const prev = grouped.get(key) || { sum: 0, count: 0 };
        prev.sum += r.valor;
        prev.count += 1;
        grouped.set(key, prev);
      }

      const topBars = [...grouped.entries()]
        .map(([etiqueta, b]) => ({
          etiqueta,
          valor: Number((isNonAdditive ? b.sum / b.count : b.sum).toFixed(2)),
        }))
        .filter((r) => Number.isFinite(r.valor))
        .sort((a, b) => b.valor - a.valor)
        .slice(0, 10);

      // Build facts
      if (factsEl) {
        const latestPt = annualPoints.at(-1);
        const latestVals = seriesPoints.filter((p) => p.anio === latestYear);
        let valRowHtml = '';
        if (chartMode === 'single-line' && latestPt) {
          const valLabel = isNonAdditive ? 'Valor (promedio)' : 'Valor (total)';
          valRowHtml = `<dt>${valLabel}</dt><dd>${fmtNumberSmart(latestPt.valor)}${escapeHtml(unitSuffix)}</dd>`;
        } else if (latestVals.length) {
          const topLatest = [...latestVals].sort((a, b) => b.valor - a.valor).slice(0, 3);
          valRowHtml = topLatest
            .map((p) => `<dt>${escapeHtml(truncateLabel(p.serie, 28))} (${p.anio})</dt><dd>${fmtNumberSmart(p.valor)}${escapeHtml(unitSuffix)}</dd>`)
            .join('');
        }
        factsEl.innerHTML = [
          `<dt>Último año</dt><dd>${escapeHtml(String(latestYear ?? 'Sin dato'))}</dd>`,
          valRowHtml,
          `<dt>Capítulo</dt><dd>${escapeHtml(item.capituloNombre)}</dd>`,
          `<dt>Ámbito territorial</dt><dd>${escapeHtml(item.nivelLabel)}</dd>`,
          `<dt>Observaciones</dt><dd>${fmtInt(item.filas)}</dd>`,
        ].filter(Boolean).join('');
      }

      if (breakSubEl) {
        if (topBars.length >= 2) {
          breakSubEl.textContent = isNonAdditive
            ? `Promedio por desagregación en ${latestYear}${effectiveUnit ? ` (${effectiveUnit})` : ''}.`
            : `Principales desagregaciones en ${latestYear}${effectiveUnit ? ` (${effectiveUnit})` : ''}.`;
        } else {
          breakSubEl.textContent = `Corte ${latestYear} del cuadro${effectiveUnit ? ` (${effectiveUnit})` : ''}.`;
        }
      }

      return {
        mode: chartMode,
        item,
        effectiveUnit,
        years,
        annualPoints,
        seriesPoints,
        seriesDomain,
        topBars,
        isMixedScope: false,
      };
    }

    // 3C. Single-year / cross-section (horizontal bar chart)
    let crossRows = scopedRows;
    if (hasMixedScope) {
      const subPriority = ['distrito-municipal', 'macrodistrito', 'estacion', 'distrito-catastral'];
      const chosen = subPriority.find((lv) => crossRows.some((r) => r.nivelTipo === lv));
      if (chosen) crossRows = crossRows.filter((r) => r.nivelTipo === chosen);
    }

    const cTerrs = new Set(crossRows.map((r) => r.unidadTerritorial).filter(Boolean));
    const cCats = new Set(crossRows.map((r) => r.categoria).filter((c) => c && !TOTAL_CAT_RE.test(c)));
    const useTerr = cTerrs.size >= 2;
    const grouped = new Map();
    for (const r of crossRows) {
      const key = useTerr
        ? r.unidadTerritorial || r.categoria || 'Total'
        : cCats.size >= 1
          ? r.categoria || 'Total'
          : r.indicador || String(r.anio || 'Total');
      const prev = grouped.get(key) || { sum: 0, count: 0 };
      prev.sum += r.valor;
      prev.count += 1;
      grouped.set(key, prev);
    }
    const barRows = [...grouped.entries()]
      .map(([etiqueta, b]) => ({
        etiqueta,
        valor: Number((isNonAdditive ? b.sum / b.count : b.sum).toFixed(2)),
      }))
      .sort((a, b) => b.valor - a.valor);
    const crossBars = barRows.slice(0, 12);

    if (noteEl && barRows.length > crossBars.length) {
      noteEl.hidden = false;
      noteEl.textContent = `Mostrando los ${crossBars.length} valores principales de ${barRows.length}.`;
    }

    if (factsEl) {
      const maxRow = barRows[0];
      const minRow = barRows.at(-1);
      factsEl.innerHTML = [
        `<dt>Año de corte</dt><dd>${escapeHtml(String(maxYear ?? 'Sin dato'))}</dd>`,
        maxRow ? `<dt>Mayor (${escapeHtml(truncateLabel(maxRow.etiqueta, 18))})</dt><dd>${fmtNumberSmart(maxRow.valor)}${escapeHtml(unitSuffix)}</dd>` : '',
        minRow && barRows.length > 1 ? `<dt>Menor (${escapeHtml(truncateLabel(minRow.etiqueta, 18))})</dt><dd>${fmtNumberSmart(minRow.valor)}${escapeHtml(unitSuffix)}</dd>` : '',
        `<dt>Capítulo</dt><dd>${escapeHtml(item.capituloNombre)}</dd>`,
        `<dt>Ámbito territorial</dt><dd>${escapeHtml(item.nivelLabel)}</dd>`,
        `<dt>Observaciones</dt><dd>${fmtInt(item.filas)}</dd>`,
      ].filter(Boolean).join('');
    }
    if (breakSubEl) {
      breakSubEl.textContent = `Resumen estadístico del corte ${maxYear ?? ''}${effectiveUnit ? ` (${effectiveUnit})` : ''}.`;
    }

    return {
      mode: 'cross-bar',
      item,
      effectiveUnit,
      crossBars,
      topBars: [],
    };
  });

  defineResponsivePlotCell(ojs, chartHost, 'catalogChart', ['catalogBundle'], (width, bundle) => {
    if (!bundle || bundle.empty) return null;
    const compact = width < 460;
    const unitSuffix = bundle.effectiveUnit ? ` ${bundle.effectiveUnit}` : '';

    if (bundle.mode === 'mixed-poverty' && bundle.municipalLines?.length) {
      const pts = bundle.municipalLines;
      const ys = pts.map((d) => d.anio);
      const [minV, maxV] = computeSafeLinearDomain(
        Math.min(...pts.map((d) => d.valor)),
        Math.max(...pts.map((d) => d.valor)),
        { includeZero: true },
      );
      const lineDomain = [...new Set(pts.map((d) => d.linea))];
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
          domain: [Math.min(...ys), Math.max(...ys)],
          ticks: Math.min(new Set(ys).size, compact ? 5 : 8),
          tickFormat: (d) => String(Math.round(d)),
          label: null,
        },
        y: { type: 'linear', domain: [minV, maxV], grid: true, label: null, tickFormat: fmtCompact },
        color: {
          type: 'categorical',
          domain: lineDomain,
          range: lineDomain.map((_, i) => MULTI_PALETTE[i % MULTI_PALETTE.length]),
          legend: true,
        },
        marks: [
          Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
          Plot.lineY(pts, { x: 'anio', y: 'valor', stroke: 'linea', strokeWidth: 2 }),
          Plot.dot(pts, {
            x: 'anio',
            y: 'valor',
            r: 3.2,
            fill: 'linea',
            stroke: PALETTE.surface,
            strokeWidth: 1,
            title: (d) => `La Paz · ${d.linea} (${d.anio}): ${fmtNumberSmart(d.valor)}${unitSuffix}`,
          }),
        ],
      });
    }

    if (bundle.mode === 'multi-line' && bundle.seriesPoints?.length) {
      const pts = bundle.seriesPoints;
      const ys = pts.map((d) => d.anio);
      const minX = Math.min(...ys);
      const maxX = Math.max(...ys);
      const rawMin = Math.min(...pts.map((d) => d.valor));
      const rawMax = Math.max(...pts.map((d) => d.valor));
      const [minV, maxV] = computeSafeLinearDomain(rawMin, rawMax, { includeZero: rawMin >= 0 });
      const domain = bundle.seriesDomain;
      if (minX === maxX) return null;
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
          domain: [minX, maxX],
          ticks: Math.min(new Set(ys).size, compact ? 5 : 8),
          tickFormat: (d) => String(Math.round(d)),
          label: null,
        },
        y: { type: 'linear', domain: [minV, maxV], grid: true, label: null, tickFormat: fmtCompact },
        color: {
          type: 'categorical',
          domain,
          range: domain.map((_, i) => MULTI_PALETTE[i % MULTI_PALETTE.length]),
          legend: true,
        },
        marks: [
          Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
          Plot.lineY(pts, { x: 'anio', y: 'valor', stroke: 'serie', strokeWidth: 2 }),
          Plot.dot(pts, {
            x: 'anio',
            y: 'valor',
            r: 3,
            fill: 'serie',
            stroke: PALETTE.surface,
            strokeWidth: 1,
            title: (d) => `${d.serie} (${d.anio}): ${fmtNumberSmart(d.valor)}${unitSuffix}`,
          }),
        ],
      });
    }

    if (bundle.mode === 'single-line' && bundle.annualPoints?.length >= 2) {
      const pts = bundle.annualPoints;
      const ys = pts.map((d) => d.anio);
      const minX = Math.min(...ys);
      const maxX = Math.max(...ys);
      const [minV, maxV] = computeSafeLinearDomain(
        Math.min(...pts.map((d) => d.valor)),
        Math.max(...pts.map((d) => d.valor)),
        { includeZero: true },
      );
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
          domain: [minX, maxX],
          ticks: Math.min(pts.length, compact ? 5 : 8),
          tickFormat: (d) => String(Math.round(d)),
          label: null,
        },
        y: { type: 'linear', domain: [minV, maxV], grid: true, label: null, tickFormat: fmtCompact },
        marks: [
          Plot.ruleY([0], { stroke: PALETTE.borderStrong }),
          Plot.areaY(pts, { x: 'anio', y: 'valor', fill: PALETTE.navy, fillOpacity: 0.1 }),
          Plot.lineY(pts, { x: 'anio', y: 'valor', stroke: PALETTE.navy, strokeWidth: 2 }),
          Plot.dot(pts, {
            x: 'anio',
            y: 'valor',
            r: 3.2,
            fill: PALETTE.navy,
            stroke: PALETTE.surface,
            strokeWidth: 1,
            title: (d) => `${d.anio}${d.estadoAnio ? ` (${d.estadoAnio})` : ''}: ${fmtNumberSmart(d.valor)}${unitSuffix}`,
          }),
        ],
      });
    }

    if (bundle.mode === 'cross-bar' && bundle.crossBars?.length) {
      const bars = bundle.crossBars;
      const domainLabels = bars.map((d) => d.etiqueta);
      const rawMin = Math.min(...bars.map((d) => d.valor));
      const rawMax = Math.max(...bars.map((d) => d.valor));
      const hasNeg = rawMin < 0;
      const hasPos = rawMax > 0;
      const span = Math.max(Math.abs(rawMin), Math.abs(rawMax), 0.1);
      const domainMin = hasNeg ? rawMin - span * 0.45 : 0;
      const domainMax = hasPos ? rawMax * 1.18 : hasNeg ? span * 0.25 : 1;
      const posBars = bars.filter((d) => d.valor >= 0);
      const negBars = bars.filter((d) => d.valor < 0);

      return Plot.plot({
        width,
        height: Math.max(200, bars.length * 28 + 38),
        marginLeft: compact ? 112 : 168,
        marginRight: 52,
        marginTop: 10,
        marginBottom: 28,
        style: PLOT_STYLE,
        x: { type: 'linear', domain: [domainMin, domainMax], ticks: 4, tickFormat: fmtCompact, grid: true, label: null },
        y: { type: 'band', domain: domainLabels, label: null, tickFormat: (d) => truncateLabel(d, compact ? 16 : 26) },
        marks: [
          Plot.ruleX([0], { stroke: PALETTE.borderStrong }),
          ...(posBars.length
            ? [
                Plot.barX(posBars, {
                  x: 'valor',
                  y: 'etiqueta',
                  fill: bundle.item.nivelTipo === 'departamental' ? PALETTE.ochre : PALETTE.navy,
                  rx: 2,
                  title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)}${unitSuffix}`,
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
                  title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)}${unitSuffix}`,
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
    }

    return null;
  });

  defineResponsivePlotCell(ojs, breakHost, 'catalogBreakdownChart', ['catalogBundle'], (width, bundle) => {
    if (!bundle || bundle.empty || !bundle.topBars || bundle.topBars.length < 2) return null;
    const { topBars, effectiveUnit, isMixedScope } = bundle;
    const unitSuffix = effectiveUnit ? ` ${effectiveUnit}` : '';
    const domainLabels = topBars.map((d) => d.etiqueta);
    const rawMin = Math.min(...topBars.map((d) => d.valor));
    const rawMax = Math.max(...topBars.map((d) => d.valor));
    const span = Math.max(Math.abs(rawMin), Math.abs(rawMax), 1);
    const domainMin = rawMin < 0 ? rawMin - span * 0.28 : 0;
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
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)}${unitSuffix}`,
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
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)}${unitSuffix}`,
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
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)}${unitSuffix}`,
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
            title: (d) => `${d.etiqueta}: ${fmtNumberSmart(d.valor)}${unitSuffix}`,
          }),
        );
      }
    }

    return Plot.plot({
      width,
      height: Math.max(160, topBars.length * 26 + 34),
      marginLeft: compact ? 116 : isMixedScope ? 168 : 158,
      marginRight: 44,
      marginTop: 4,
      marginBottom: 24,
      style: PLOT_STYLE,
      x: { type: 'linear', domain: [domainMin, domainMax], ticks: 3, tickFormat: fmtCompact, grid: true, label: null },
      y: {
        type: 'band',
        domain: domainLabels,
        label: null,
        tickFormat: (d) => truncateLabel(d, compact ? 16 : isMixedScope ? 28 : 26),
      },
      marks,
    });
  });

  // Wire Catálogo filter controls with synchronous race guard
  const refreshCatalogList = () => {
    catReqId += 1;
    const prevId = cuadroSelect?.value || null;
    const nextId = renderCuadroOptions(prevId);
    main.redefine('catalogFilterKey', [], () => `${desafioSelect?.value || 'Todos'}|${capSelect?.value || 'Todos'}|${activeTopic}`);
    main.redefine('catalogId', [], () => nextId);
  };

  chipBar?.addEventListener('click', (ev) => {
    const btn = ev.target?.closest?.('button.chip-btn');
    if (!btn) return;
    activeTopic = btn.dataset.topic || 'Todos';
    for (const el of chipBar.querySelectorAll('button.chip-btn')) {
      el.setAttribute('aria-pressed', el === btn ? 'true' : 'false');
    }
    refreshCatalogList();
  });

  capSelect?.addEventListener('change', refreshCatalogList);
  desafioSelect?.addEventListener('change', refreshCatalogList);
  onlyDataCheck?.addEventListener('change', refreshCatalogList);
  searchInput?.addEventListener('input', refreshCatalogList);
  cuadroSelect?.addEventListener('change', () => {
    catReqId += 1;
    main.redefine('catalogId', [], () => cuadroSelect.value);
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
            range: seriesDomain.map((_, i) => MULTI_PALETTE[i % MULTI_PALETTE.length]),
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

      // Case A: Mixed territorial scopes (e.g. departamental + municipal / nacional) -> distinct scope lines, never summed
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
