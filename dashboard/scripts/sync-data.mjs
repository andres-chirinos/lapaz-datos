#!/usr/bin/env node
/**
 * Sincronización estrictamente read-only desde ../data/ (y licencia de ../odkn/index.md)
 * hacia dashboard/public/data/ (ignorado por git).
 *
 * Garantías:
 *  - Nunca modifica ../data/ ni ../odkn/.
 *  - Pre-agrega JSON compactos y sanitizados para las 4 vistas editoriales.
 *  - Copia las 4 geometrías offline y los 8 CSV completos con nombres kebab-case.
 *  - Ejecuta una auto-auditoría de cero jerga técnica y cero snake_case antes de salir 0.
 */

import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  CATEGORIA_GAMLP,
  DOWNLOAD_MANIFEST,
  MESES_ES,
  formatCategoriaValor,
  formatDimension,
  formatEstadoAnio,
  formatEstadoFuente,
  formatNivelTerritorial,
  formatPeriodo,
} from '../src/data/catalog.js';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DASHBOARD_DIR = path.resolve(__dirname, '..');
const REPO_ROOT = path.resolve(DASHBOARD_DIR, '..');
const DATA_DIR = path.join(REPO_ROOT, 'data');
const NORMALIZED_DIR = path.join(DATA_DIR, 'normalized');
const GEO_SRC_DIR = path.join(DATA_DIR, 'geo');
const OUT_DIR = path.join(DASHBOARD_DIR, 'public', 'data');

const FORBIDDEN_JARGON_RE =
  /\b(?:ODKN|OKF|ODCS|Plane\s*0|Drift|XKOS|Crosswalk|DuckDB|SQL|Tier\s*[12]|st\/v1|ine-dpa|1:0|SHA-?256|RFC[- ]?4180|cuarentena|datapackage|tableschema|parquet|openapi|MCP|fue_reparado|esquema_taxonomico|codigo_ine_[a-z0-9_]+|dab_[a-z0-9_]+)\b/i;
const SNAKE_CASE_RE = /\b[a-z0-9]+_[a-z0-9_]+\b/gi;
const HREF_ONLY_KEYS = new Set(['urlFuente', 'urlExterna', 'href']);

const RATE_UNIT_RE = /(%|porcentaje|tasa|índice|indice|promedio|µg|ug\/m|mg\/m|bs\/persona|usd\/m|hab\/|por\s+100|años)/i;

function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = '';
  let inQuotes = false;

  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(field);
      field = '';
    } else if (ch === '\n') {
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else if (ch !== '\r') {
      field += ch;
    }
  }
  if (field.length > 0 || row.length > 0) {
    row.push(field);
    rows.push(row);
  }
  if (rows.length === 0) return [];
  const headers = rows[0].map((h) => h.trim());
  const out = [];
  for (let r = 1; r < rows.length; r += 1) {
    const cols = rows[r];
    if (cols.length === 1 && cols[0] === '') continue;
    const obj = {};
    for (let c = 0; c < headers.length; c += 1) {
      obj[headers[c]] = cols[c] ?? '';
    }
    out.push(obj);
  }
  return out;
}

function readCsvFile(filename) {
  const fullPath = path.join(NORMALIZED_DIR, filename);
  const raw = fs.readFileSync(fullPath, 'utf8');
  return parseCsv(raw);
}

function toNumber(raw) {
  const s = String(raw ?? '').trim();
  if (!s) return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

function toInt(raw) {
  const n = toNumber(raw);
  return n === null ? null : Math.round(n);
}

function toKebabNivel(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  if (key === 'distrito_municipal') return 'distrito-municipal';
  if (key === 'distrito_catastral') return 'distrito-catastral';
  if (key === 'macrodistrito') return 'macrodistrito';
  if (key === 'estacion') return 'estacion';
  if (key === 'departamental') return 'departamental';
  if (key === 'nacional') return 'nacional';
  return 'municipal';
}

function toKebabEstado(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  if (key === 'contexto_departamental') return 'contexto-departamental';
  if (key === 'solo_catalogo') return 'solo-catalogo';
  return 'ingestado';
}

function cleanCodigoTabla(raw) {
  return String(raw ?? '').trim().replace(/\.csv$/i, '');
}

function cleanTextForPublic(raw) {
  let s = String(raw ?? '').trim().replace(/\s+/g, ' ');
  if (!s) return '';
  // Guard against any accidental snake_case or technical terms in notes
  s = s.replace(/\bdab_id=\d+\b/gi, 'registro oficial');
  s = s.replace(/\bdab_anr_id=\d+\b/gi, 'edición oficial');
  s = s.replace(/\banr=\d+\b/gi, 'edición');
  s = s.replace(/\bine-dpa\b/gi, 'división político-administrativa INE');
  s = s.replace(/\b([a-z0-9]+)_([a-z0-9_]+)\b/gi, (m) => m.replace(/_/g, ' '));
  return s;
}

function cleanSeriesTitle(raw) {
  const s = cleanTextForPublic(raw);
  if (!s) return '';
  const letters = s.replace(/[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ]/g, '');
  const upperLetters = s.replace(/[^A-ZÁÉÍÓÚÜÑ]/g, '');
  // Convert screaming ALL-CAPS GAMLP titles to readable Spanish sentence case while keeping acronyms
  if (letters.length > 10 && upperLetters.length / letters.length > 0.72) {
    const lower = s.toLowerCase();
    let res = lower.charAt(0).toUpperCase() + lower.slice(1);
    const keepWords = [
      ['la paz', 'La Paz'],
      ['bolivia', 'Bolivia'],
      ['gamlp', 'GAMLP'],
      ['ine', 'INE'],
      ['pib', 'PIB'],
      ['pm10', 'PM10'],
      ['pm2.5', 'PM2.5'],
      ['no2', 'NO2'],
      ['o3', 'O3'],
      ['ufv', 'UFV'],
      ['usd', 'USD'],
      ['bs', 'Bs'],
      ['covid', 'COVID'],
      ['epi', 'EPI'],
      ['felcv', 'FELCV'],
      ['ica', 'ICA'],
      ['siarh', 'SIARH'],
      ['snis', 'SNIS'],
      ['ong', 'ONG'],
      ['asfi', 'ASFI'],
      ['anh', 'ANH'],
      ['seprec', 'SEPREC'],
      ['ley 348', 'Ley 348'],
      ['macrodistrito sur', 'Macrodistrito Sur'],
      ['san antonio', 'San Antonio'],
      ['max paredes', 'Max Paredes'],
      ['cotahuma', 'Cotahuma'],
      ['periférica', 'Periférica'],
      ['periferica', 'Periférica'],
      ['mallasa', 'Mallasa'],
      ['hampaturi', 'Hampaturi'],
      ['zongo', 'Zongo'],
      ['municipal', 'municipal'],
    ];
    for (const [needle, repl] of keepWords) {
      res = res.replace(new RegExp(`\\b${needle}\\b`, 'gi'), repl);
    }
    return res;
  }
  return s;
}

function readOdknLicense() {
  const odknIndex = path.join(REPO_ROOT, 'odkn', 'index.md');
  if (!fs.existsSync(odknIndex)) return 'CC-BY-4.0';
  const raw = fs.readFileSync(odknIndex, 'utf8');
  const m = /^license:\s*["']?([^"'\n]+)["']?/m.exec(raw);
  return m ? m[1].trim() : 'CC-BY-4.0';
}

function writeJson(relPath, payload) {
  const target = path.join(OUT_DIR, relPath);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.writeFileSync(target, `${JSON.stringify(payload, null, 2)}\n`, 'utf8');
}

function scanObjectForLeaks(obj, label, violations = [], currentPath = '') {
  if (obj === null || obj === undefined) return violations;
  if (typeof obj === 'string') {
    const keyName = currentPath.split('.').pop()?.replace(/\[\d+\]$/, '') || '';
    if (HREF_ONLY_KEYS.has(keyName)) return violations;
    const jMatch = FORBIDDEN_JARGON_RE.exec(obj);
    if (jMatch) {
      violations.push(`[${label}] ${currentPath}: forbidden jargon "${jMatch[0]}" in "${obj.slice(0, 120)}"`);
    }
    SNAKE_CASE_RE.lastIndex = 0;
    const sMatch = SNAKE_CASE_RE.exec(obj);
    if (sMatch) {
      violations.push(`[${label}] ${currentPath}: snake_case "${sMatch[0]}" in "${obj.slice(0, 120)}"`);
    }
    return violations;
  }
  if (Array.isArray(obj)) {
    for (let i = 0; i < obj.length; i += 1) {
      scanObjectForLeaks(obj[i], label, violations, `${currentPath}[${i}]`);
    }
    return violations;
  }
  if (typeof obj === 'object') {
    for (const [k, v] of Object.entries(obj)) {
      scanObjectForLeaks(v, label, violations, currentPath ? `${currentPath}.${k}` : k);
    }
  }
  return violations;
}

function main() {
  const manifest = JSON.parse(fs.readFileSync(path.join(DATA_DIR, 'manifest.json'), 'utf8'));
  const reconciliation = JSON.parse(
    fs.readFileSync(path.join(DATA_DIR, 'processed', 'reconciliation_report.json'), 'utf8'),
  );
  const license = readOdknLicense();

  // Read all 8 normalized CSVs strictly read-only
  const gamlpCatalogo = readCsvFile('gamlp_catalogo.csv');
  const gamlpObs = readCsvFile('gamlp_observaciones.csv');
  const macroRows = readCsvFile('territorio_macrodistritos.csv');
  const distRows = readCsvFile('territorio_distritos.csv');
  const aireEstaciones = readCsvFile('calidad_aire_estaciones.csv');
  const aireMensual = readCsvFile('calidad_aire_mensual.csv');
  const federadoRows = readCsvFile('federado_indicadores.csv');
  const fuentesRows = readCsvFile('fuentes_catalogo.csv');

  // Clean and recreate ONLY dashboard/public/data/
  fs.rmSync(OUT_DIR, { recursive: true, force: true });
  fs.mkdirSync(path.join(OUT_DIR, 'geo'), { recursive: true });
  fs.mkdirSync(path.join(OUT_DIR, 'descargas'), { recursive: true });
  fs.mkdirSync(path.join(OUT_DIR, 'gamlp'), { recursive: true });

  // Copy 4 offline geo files verbatim
  const geoFiles = [
    'macrodistritos.topojson',
    'distritos.topojson',
    'estaciones_aire.geojson',
    'infraestructura_lapaz.geojson',
  ];
  for (const gf of geoFiles) {
    fs.copyFileSync(path.join(GEO_SRC_DIR, gf), path.join(OUT_DIR, 'geo', gf));
  }

  // Copy all 8 full CSVs to descargas/ with clean kebab-case filenames
  const manifestByPath = new Map(manifest.files.map((f) => [path.basename(f.path), f]));
  const descargas = DOWNLOAD_MANIFEST.map((item) => {
    const src = path.join(NORMALIZED_DIR, item.sourceFile);
    const dst = path.join(OUT_DIR, 'descargas', item.downloadFile);
    fs.copyFileSync(src, dst);
    const stat = fs.statSync(dst);
    const mInfo = manifestByPath.get(item.sourceFile);
    return {
      id: item.id,
      titulo: item.titulo,
      descripcion: item.descripcion,
      tab: item.tab,
      filas: mInfo?.rows ?? 0,
      bytes: stat.size,
      archivo: item.downloadFile,
      href: `data/descargas/${item.downloadFile}`,
    };
  });

  // Lookup helpers
  const macroNameByCode = new Map(macroRows.map((r) => [String(r.macrodistrito_codigo), r.macrodistrito_nombre]));
  const catalogBySerieId = new Map();
  const seriesMetaList = gamlpCatalogo.map((r) => {
    const catId = toInt(r.categoria_id) ?? 1;
    const catInfo = CATEGORIA_GAMLP[catId] || { nombre: r.categoria_nombre, corta: 'Otros' };
    const codigoTabla = cleanCodigoTabla(r.codigo_tabla);
    const titulo = cleanSeriesTitle(r.titulo);
    const nivelTipo = toKebabNivel(r.nivel_territorial);
    const item = {
      codigoTabla,
      titulo,
      categoriaId: catId,
      categoriaNombre: catInfo.nombre,
      categoriaCorta: catInfo.corta,
      fuenteNombre: cleanTextForPublic(r.fuente_nombre) || 'GAMLP',
      anioMin: toInt(r.anio_min),
      anioMax: toInt(r.anio_max),
      nivelTipo,
      nivelLabel: formatNivelTerritorial(r.nivel_territorial),
      unidad: cleanTextForPublic(r.unidad) || 'unidades',
      filas: toInt(r.filas) ?? 0,
      notasCalidad: cleanTextForPublic(r.notas_calidad),
      esCatastral: nivelTipo === 'distrito-catastral',
      esDepartamental: nivelTipo === 'departamental',
    };
    catalogBySerieId.set(r.serie_id, item);
    return item;
  });

  // Group GAMLP observations by serie and by category
  const obsByCodigo = new Map();
  const obsByCat = new Map();
  const catastralLatestMap = new Map();
  const macroBonus = {
    desayunoEscolar2024: new Map(),
    luminariasNuevas2024: new Map(),
    asfaltosM22024: new Map(),
  };

  for (const r of gamlpObs) {
    const meta = catalogBySerieId.get(r.serie_id);
    if (!meta) continue;
    const valor = toNumber(r.valor);
    const anio = toInt(r.anio);
    const nivelTipo = toKebabNivel(r.nivel_territorial);
    const cleanRow = {
      codigoTabla: meta.codigoTabla,
      anio,
      estadoAnio: formatEstadoAnio(r.estado_anio),
      nivelTipo,
      nivelLabel: formatNivelTerritorial(r.nivel_territorial),
      macroCodigo: toInt(r.macrodistrito_codigo),
      macroNombre: cleanTextForPublic(r.macrodistrito_nombre),
      distritoCodigo: toInt(r.distrito_codigo),
      unidadTerritorial: cleanTextForPublic(r.unidad_territorial_raw),
      dimensionLabel: formatDimension(r.dimension),
      categoriaValor: formatCategoriaValor(r.categoria_valor),
      indicador: cleanTextForPublic(r.indicador),
      valor,
      unidad: cleanTextForPublic(r.unidad) || meta.unidad,
    };

    if (!obsByCodigo.has(meta.codigoTabla)) obsByCodigo.set(meta.codigoTabla, []);
    obsByCodigo.get(meta.codigoTabla).push(cleanRow);

    if (!obsByCat.has(meta.categoriaId)) obsByCat.set(meta.categoriaId, []);
    obsByCat.get(meta.categoriaId).push(cleanRow);

    // Track 2024 macrodistrito bonus metrics
    if (anio === 2024 && valor !== null && cleanRow.macroCodigo !== null) {
      if (r.serie_id === 'gamlp_3_02_02_04_03') {
        macroBonus.desayunoEscolar2024.set(
          cleanRow.macroCodigo,
          (macroBonus.desayunoEscolar2024.get(cleanRow.macroCodigo) || 0) + valor,
        );
      } else if (r.serie_id === 'gamlp_3_02_03_03_01') {
        macroBonus.luminariasNuevas2024.set(
          cleanRow.macroCodigo,
          (macroBonus.luminariasNuevas2024.get(cleanRow.macroCodigo) || 0) + valor,
        );
      } else if (r.serie_id === 'gamlp_3_02_01_02_01') {
        macroBonus.asfaltosM22024.set(
          cleanRow.macroCodigo,
          (macroBonus.asfaltosM22024.get(cleanRow.macroCodigo) || 0) + valor,
        );
      }
    }

    // Track catastral latest year per series
    if (nivelTipo === 'distrito-catastral' && valor !== null && anio !== null) {
      const prevMax = catastralLatestMap.get(meta.codigoTabla) ?? -Infinity;
      if (anio > prevMax) catastralLatestMap.set(meta.codigoTabla, anio);
    }
  }

  // Write per-category GAMLP slices (cat-1..cat-9.json)
  for (let catId = 1; catId <= 9; catId += 1) {
    const rows = obsByCat.get(catId) || [];
    writeJson(`gamlp/cat-${catId}.json`, {
      categoriaId: catId,
      categoriaNombre: CATEGORIA_GAMLP[catId].nombre,
      observaciones: rows,
    });
  }

  // Pre-aggregate annual summary for all 60 GAMLP series
  const gamlpSeriesResumen = {};
  for (const meta of seriesMetaList) {
    const rows = (obsByCodigo.get(meta.codigoTabla) || []).filter((r) => r.anio !== null && r.valor !== null);
    const isRate = RATE_UNIT_RE.test(meta.unidad);
    const byYear = new Map();
    for (const r of rows) {
      if (!byYear.has(r.anio)) {
        byYear.set(r.anio, { anio: r.anio, sum: 0, count: 0, estadoAnio: r.estadoAnio, nivelTipo: r.nivelTipo });
      }
      const bucket = byYear.get(r.anio);
      bucket.sum += r.valor;
      bucket.count += 1;
    }
    const annual = [...byYear.values()]
      .sort((a, b) => a.anio - b.anio)
      .map((b) => ({
        anio: b.anio,
        valor: Number((isRate ? b.sum / b.count : b.sum).toFixed(2)),
        estadoAnio: b.estadoAnio,
      }));
    gamlpSeriesResumen[meta.codigoTabla] = {
      agregacion: isRate ? 'promedio' : 'suma',
      serie: annual,
    };
  }

  // Sanitize territorial tables
  const macrodistritos = macroRows
    .map((r) => {
      const codigo = toInt(r.macrodistrito_codigo);
      return {
        codigo,
        nombre: cleanTextForPublic(r.macrodistrito_nombre),
        tipo: cleanTextForPublic(r.tipo),
        superficieHa: toNumber(r.superficie_ha),
        superficieHaRaw: toNumber(r.superficie_ha_raw),
        numDistritos: toInt(r.num_distritos),
        poblacionProyectada: toInt(r.poblacion_reciente),
        robos2025: toInt(r.robos_2025),
        empresas: toInt(r.empresas_seprec),
        puntosFinancieros: toInt(r.puntos_financieros_asfi),
        estacionesCombustible: toInt(r.estaciones_combustible),
        estacionesTeleferico: toInt(r.estaciones_teleferico),
        oficinasJusticia: toInt(r.oficinas_justicia),
        ofertasInmobiliarias: toInt(r.ofertas_inmobiliarias),
        precioM2Usd: toNumber(r.precio_m2_venta_usd_mediana),
        estacionesAire: toInt(r.estaciones_aire),
        desayunoEscolar2024: Math.round(macroBonus.desayunoEscolar2024.get(codigo) || 0),
        luminariasNuevas2024: Math.round(macroBonus.luminariasNuevas2024.get(codigo) || 0),
        asfaltosM22024: Math.round(macroBonus.asfaltosM22024.get(codigo) || 0),
      };
    })
    .sort((a, b) => a.codigo - b.codigo);

  const distritos = distRows
    .map((r) => ({
      codigo: toInt(r.distrito_codigo),
      nombre: cleanTextForPublic(r.distrito_nombre),
      macrodistritoCodigo: toInt(r.macrodistrito_codigo),
      macrodistritoNombre: cleanTextForPublic(r.macrodistrito_nombre),
      subalcaldia: cleanTextForPublic(r.subalcaldia),
      tipo: cleanTextForPublic(r.tipo),
      superficieHa: toNumber(r.superficie_ha),
      poblacionProyectada: toInt(r.poblacion_reciente),
      robos2025: toInt(r.robos_2025),
      empresas: toInt(r.empresas_seprec),
      puntosFinancieros: toInt(r.puntos_financieros_asfi),
      estacionesCombustible: toInt(r.estaciones_combustible),
      estacionesTeleferico: toInt(r.estaciones_teleferico),
      oficinasJusticia: toInt(r.oficinas_justicia),
      ofertasInmobiliarias: toInt(r.ofertas_inmobiliarias),
      precioM2Usd: toNumber(r.precio_m2_venta_usd_mediana),
      estacionesAire: toInt(r.estaciones_aire),
    }))
    .sort((a, b) => a.codigo - b.codigo);

  // Sanitize air quality stations & monthly series
  const estacionesAire = aireEstaciones.map((r) => ({
    codigo: cleanTextForPublic(r.estacion_id),
    nombre: cleanTextForPublic(r.estacion_nombre),
    fuente: cleanTextForPublic(r.fuente),
    lat: toNumber(r.lat),
    lon: toNumber(r.lon),
    macrodistritoCodigo: toInt(r.macrodistrito_codigo),
    macrodistritoNombre: cleanTextForPublic(r.macrodistrito_nombre),
    distritoCodigo: toInt(r.distrito_codigo),
    fechaMin: cleanTextForPublic(r.fecha_min),
    fechaMax: cleanTextForPublic(r.fecha_max),
    observaciones: toInt(r.observaciones) ?? 0,
    icaPromedio: toNumber(r.ica_promedio),
    icaUltimo: toNumber(r.ica_ultimo),
  }));

  const calidadAireMensual = aireMensual
    .map((r) => {
      const anio = toInt(r.anio);
      const mes = toInt(r.mes);
      return {
        estacion: cleanTextForPublic(r.estacion_nombre),
        anio,
        mes,
        mesNombre: mes && mes >= 1 && mes <= 12 ? MESES_ES[mes - 1] : String(mes ?? ''),
        fecha: anio && mes ? `${anio}-${String(mes).padStart(2, '0')}` : '',
        icaPromedio: toNumber(r.ica_promedio),
        icaMax: toNumber(r.ica_max),
        diasMedidos: toInt(r.dias_medidos) ?? 0,
        calidad: cleanTextForPublic(r.categoria_ica),
      };
    })
    .sort((a, b) => (a.anio - b.anio) || (a.mes - b.mes) || a.estacion.localeCompare(b.estacion, 'es'));

  // Sanitize federated indicators (zero fuente_id, zero repositorio, zero snake_case)
  const federados = federadoRows.map((r, idx) => {
    const nivelTipo = toKebabNivel(r.nivel_territorial);
    const macroCod = toInt(r.macrodistrito_codigo);
    const distCod = toInt(r.distrito_codigo);
    let desag = cleanTextForPublic(r.desagregacion) || 'Total';
    // Shorten extremely long INE canasta pipe labels cleanly
    if (desag.includes('|')) {
      const parts = desag.split('|').map((p) => p.trim()).filter(Boolean);
      desag = parts.slice(-2).join(' · ');
    }
    return {
      id: idx + 1,
      fuenteNombre: cleanTextForPublic(r.fuente_nombre),
      tema: cleanTextForPublic(r.tema),
      indicador: cleanTextForPublic(r.indicador),
      anio: toInt(r.anio),
      periodoLabel: formatPeriodo(r.periodo),
      nivelTipo,
      nivelLabel: formatNivelTerritorial(r.nivel_territorial),
      macrodistritoCodigo: macroCod,
      macrodistritoNombre: macroCod ? (macroNameByCode.get(String(macroCod)) || '') : '',
      distritoCodigo: distCod,
      desagregacion: desag,
      valor: toNumber(r.valor),
      unidad: cleanTextForPublic(r.unidad),
      urlFuente: String(r.url_fuente ?? '').trim(),
    };
  });

  // Sanitize sources catalog (32 sources, zero fuente_id, zero repositorio, href-only urlExterna)
  const estadoOrder = { ingestado: 0, 'contexto-departamental': 1, 'solo-catalogo': 2 };
  const fuentes = fuentesRows
    .map((r) => {
      const estadoTipo = toKebabEstado(r.estado);
      const nivelTipo = toKebabNivel(r.nivel_territorial);
      const registros = toInt(r.registros_lapaz) ?? 0;
      return {
        nombre: cleanTextForPublic(r.nombre),
        tema: cleanTextForPublic(r.tema),
        estadoTipo,
        estadoLabel: formatEstadoFuente(r.estado),
        nivelTipo,
        nivelLabel: formatNivelTerritorial(r.nivel_territorial),
        registros,
        cobertura: cleanTextForPublic(r.cobertura_temporal) || 'Sin corte local',
        detalle:
          cleanTextForPublic(r.motivo_catalogo) ||
          (estadoTipo === 'contexto-departamental'
            ? 'Contexto departamental de referencia para La Paz'
            : 'Datos municipales disponibles para consulta y descarga'),
        urlExterna: String(r.url_externa ?? '').trim(),
      };
    })
    .sort(
      (a, b) =>
        (estadoOrder[a.estadoTipo] ?? 9) - (estadoOrder[b.estadoTipo] ?? 9) ||
        b.registros - a.registros ||
        a.nombre.localeCompare(b.nombre, 'es'),
    );

  // Totals & meta.json
  const totalSuperficieHa = Number(macrodistritos.reduce((acc, m) => acc + (m.superficieHa || 0), 0).toFixed(2));
  const totalPoblacionPry = macrodistritos.reduce((acc, m) => acc + (m.poblacionProyectada || 0), 0);
  const totalAireObs = estacionesAire.reduce((acc, s) => acc + (s.observaciones || 0), 0);
  const censoPobRow = federados.find((r) => r.indicador === 'Población censada 2024');
  const censoVivRow = federados.find((r) => r.indicador === 'Total de viviendas censadas');
  const censoUrbRow = federados.find((r) => r.indicador === 'Población en área urbana');

  const fechaCorte = String(manifest.generated_at || '2026-12-27T00:00:00Z').slice(0, 10);
  const fuentesDisponibles = fuentes.filter((f) => f.estadoTipo === 'ingestado').length;
  const fuentesDepartamentales = fuentes.filter((f) => f.estadoTipo === 'contexto-departamental').length;
  const fuentesReferencia = fuentes.filter((f) => f.estadoTipo === 'solo-catalogo').length;

  const meta = {
    municipio: manifest.municipio_nombre || 'Nuestra Señora de La Paz',
    codigoDpa: manifest.municipio_codigo || '020101',
    fechaCorte,
    generadoEn: manifest.generated_at,
    licencia: license,
    totales: {
      poblacionCenso2024: censoPobRow?.valor ?? 757431,
      viviendasCenso2024: censoVivRow?.valor ?? 312222,
      urbanaPctCenso2024: censoUrbRow?.valor ?? 99,
      poblacionProyectada2025: totalPoblacionPry,
      superficieHa: totalSuperficieHa,
      seriesGamlp: seriesMetaList.length,
      observacionesGamlp: gamlpObs.length,
      indicadoresFederados: federados.length,
      macrodistritos: macrodistritos.length,
      distritos: distritos.length,
      estacionesAire: estacionesAire.length,
      observacionesAire: totalAireObs,
      fuentesAuditadas: fuentes.length,
      fuentesDisponibles,
      fuentesDepartamentales,
      fuentesReferencia,
      puntosCivicos: 29,
      residuosTerritoriales: 168,
      filasCatastrales: 2520,
    },
  };

  // Build resumen.json
  const censoIndicadoresDeseados = [
    { key: 'Hogares con energía eléctrica', label: 'Energía eléctrica' },
    { key: 'Tasa de alfabetismo (15 y más años)', label: 'Alfabetismo (15+)' },
    { key: 'Hogares con telefonía fija o celular', label: 'Telefonía' },
    { key: 'Población con acceso a agua mejorada', label: 'Agua mejorada' },
    { key: 'Hogares con baño o servicio sanitario', label: 'Servicio sanitario' },
    { key: 'Población con saneamiento mejorado', label: 'Saneamiento mejorado' },
    { key: 'Hogares con agua por cañería de red', label: 'Agua por cañería' },
    { key: 'Hogares con internet móvil o fijo', label: 'Internet' },
    { key: 'Cobertura de salud', label: 'Cobertura de salud' },
    { key: 'Hogares con vivienda propia', label: 'Vivienda propia' },
    { key: 'Hogares con gas por cañería a domicilio', label: 'Gas por cañería' },
  ];

  const censoServicios = censoIndicadoresDeseados
    .map((spec) => {
      const hit = federados.find((r) => r.indicador === spec.key && r.nivelTipo === 'municipal');
      return hit && hit.valor !== null ? { etiqueta: spec.label, valor: hit.valor, unidad: '%' } : null;
    })
    .filter(Boolean)
    .sort((a, b) => b.valor - a.valor);

  const snisConsultasAnual = federados
    .filter((r) => r.indicador === 'Consultas externas atendidas (SNIS)' && r.anio !== null && r.valor !== null)
    .map((r) => ({ anio: r.anio, valor: r.valor }))
    .sort((a, b) => a.anio - b.anio);

  const residuosAnual = gamlpSeriesResumen['3.01.01.02.08']?.serie || [];
  const museosAnual = gamlpSeriesResumen['3.04.03.02.07']?.serie || [];

  const comexExp = federados
    .filter((r) => r.indicador === 'Exportaciones del departamento de La Paz' && r.anio !== null && r.valor !== null)
    .sort((a, b) => a.anio - b.anio);
  const comexImp = federados
    .filter((r) => r.indicador === 'Importaciones CIF del departamento de La Paz' && r.anio !== null && r.valor !== null)
    .sort((a, b) => a.anio - b.anio);
  const ley348 = federados
    .filter((r) => r.indicador.startsWith('Causas ingresadas por delitos Ley 348') && r.anio !== null && r.valor !== null)
    .sort((a, b) => a.anio - b.anio);
  const ipcBolivia = federados
    .filter((r) => r.indicador.startsWith('Variación interanual del IPC') && r.anio !== null && r.valor !== null)
    .sort((a, b) => a.anio - b.anio);

  const resumen = {
    meta,
    kpis: [
      {
        id: 'poblacion',
        label: 'Población censada',
        value: '757.431',
        note: 'Censo 2024 (INE) · 312.222 viviendas · 99 % urbana',
      },
      {
        id: 'territorio',
        label: 'Superficie municipal',
        value: '303.120 ha',
        note: '9 macrodistritos y 23 distritos municipales',
      },
      {
        id: 'series',
        label: 'Anuario municipal',
        value: '60',
        note: 'Series oficiales GAMLP (1992–2025) · 16.999 registros',
      },
      {
        id: 'aire',
        label: 'Monitoreo del aire',
        value: '24.471',
        note: 'Lecturas ICA en 3 estaciones verificadas (2016–2026)',
      },
    ],
    evolucionSeries: [
      {
        id: 'residuos',
        label: 'Residuos sólidos recolectados (toneladas/año)',
        fuente: 'Anuario Estadístico Municipal GAMLP',
        unidad: 'toneladas',
        ambito: 'Municipal',
        puntos: residuosAnual,
      },
      {
        id: 'snis',
        label: 'Consultas externas atendidas en salud (SNIS)',
        fuente: 'Sistema Nacional de Información en Salud (SNIS)',
        unidad: 'consultas',
        ambito: 'Municipal',
        puntos: snisConsultasAnual,
      },
      {
        id: 'museos',
        label: 'Visitas a museos municipales (GAMLP)',
        fuente: 'Anuario Estadístico Municipal GAMLP',
        unidad: 'visitas',
        ambito: 'Municipal',
        puntos: museosAnual,
      },
    ],
    macrodistritos: macrodistritos.map((m) => ({
      codigo: m.codigo,
      nombre: m.nombre,
      tipo: m.tipo,
      superficieHa: m.superficieHa,
      poblacionProyectada: m.poblacionProyectada,
      empresas: m.empresas,
      robos2025: m.robos2025,
      precioM2Usd: m.precioM2Usd,
      ofertasInmobiliarias: m.ofertasInmobiliarias,
    })),
    calidadAireMensual,
    censoServicios,
    contexto: {
      cobertura: {
        categoriasGamlp: 9,
        seriesGamlp: seriesMetaList.length,
        fuentesDisponibles,
        fuentesDepartamentales,
        fuentesReferencia,
        fuentesAuditadas: fuentes.length,
      },
      departamental: {
        poblacionDepartamento: 3022566,
        exportacionesUltimo: comexExp.at(-1) || null,
        importacionesUltimo: comexImp.at(-1) || null,
        ley348Ultimo: ley348.at(-1) || null,
      },
      nacional: {
        ipcUltimo: ipcBolivia.at(-1) || null,
        ipcPenultimo: ipcBolivia.at(-2) || null,
      },
    },
  };

  // Build indicadores.json
  const categoriasGamlp = Object.entries(CATEGORIA_GAMLP).map(([idStr, info]) => {
    const id = Number(idStr);
    const series = seriesMetaList.filter((s) => s.categoriaId === id);
    const yearsMin = series.map((s) => s.anioMin).filter((y) => y !== null);
    const yearsMax = series.map((s) => s.anioMax).filter((y) => y !== null);
    return {
      id,
      nombre: info.nombre,
      corta: info.corta,
      cantidadSeries: series.length,
      anioMin: yearsMin.length ? Math.min(...yearsMin) : null,
      anioMax: yearsMax.length ? Math.max(...yearsMax) : null,
    };
  });

  const temaCounts = new Map();
  for (const f of federados) {
    if (!temaCounts.has(f.tema)) {
      temaCounts.set(f.tema, { tema: f.tema, registros: 0, fuentes: new Set() });
    }
    const bucket = temaCounts.get(f.tema);
    bucket.registros += 1;
    bucket.fuentes.add(f.fuenteNombre);
  }
  const temasFederados = [...temaCounts.values()]
    .map((t) => ({ tema: t.tema, registros: t.registros, cantidadFuentes: t.fuentes.size }))
    .sort((a, b) => a.tema.localeCompare(b.tema, 'es'));

  const pibDeptAnual = gamlpSeriesResumen['2.07.01']?.serie || [];
  const pobrezaSerie = (obsByCodigo.get('2.02.01') || [])
    .filter((r) => r.anio !== null && r.valor !== null)
    .map((r) => ({
      anio: r.anio,
      categoria: `${r.unidadTerritorial} · ${r.categoriaValor}`,
      nivelTipo: r.nivelTipo,
      valor: r.valor,
      unidad: r.unidad,
    }));

  const indicadores = {
    categoriasGamlp,
    seriesGamlp: seriesMetaList,
    gamlpSeriesResumen,
    temasFederados,
    federados,
    contextoSeries: {
      comex: [
        ...comexExp.map((r) => ({ anio: r.anio, serie: 'Exportaciones', valor: r.valor })),
        ...comexImp.map((r) => ({ anio: r.anio, serie: 'Importaciones', valor: r.valor })),
      ],
      ley348: ley348.map((r) => ({ anio: r.anio, valor: r.valor })),
      pibDepartamental: pibDeptAnual,
      ipcBolivia: ipcBolivia.map((r) => ({ anio: r.anio, valor: r.valor })),
      pobrezaBolivia: pobrezaSerie,
    },
  };

  // Build territorio.json
  const residualCounts = reconciliation?.gamlp?.unmapped_macrodistrito_residuals || {
    Otro: 130,
    Varios: 15,
    'Varios Macrodistritos': 13,
    'Sur - Mallasa': 10,
  };
  const residualDetalle = Object.entries(residualCounts).map(([etiqueta, filas]) => ({
    etiqueta: cleanTextForPublic(etiqueta),
    filas: Number(filas),
  }));
  const residualTotal = residualDetalle.reduce((acc, r) => acc + r.filas, 0);

  const territorio = {
    macrodistritos,
    distritos,
    estacionesAire,
    calidadAireMensual,
    notasTerritoriales: {
      surGeodesia:
        'La superficie geodésica del Macrodistrito Sur fue verificada en 4.784,77 ha (suma exacta de los Distritos 18, 19 y 21), frente al registro histórico parcial de 2.305 ha.',
      poblacionNota:
        'La desagregación por macrodistrito y distrito municipal corresponde a la proyección demográfica del Anuario GAMLP 2025 (1.004.626 habitantes); el total oficial del Censo 2024 (INE) para el municipio es de 757.431 habitantes.',
      catastral: {
        series: 4,
        filas: 2520,
        distritosCatastrales: 42,
        nota: 'Las 4 series de catastro municipal del Anuario GAMLP (2.520 registros) utilizan 42 distritos catastrales con zonificación fiscal propia. No se cruzan espacialmente con los 23 distritos municipales de este mapa y se consultan en la pestaña Catastral de Datos.',
      },
      residuos: {
        total: residualTotal,
        detalle: residualDetalle,
        nota: 'En el Anuario GAMLP se preservan 168 registros macrodistritales con etiquetas agregadas que no corresponden a un polígono único.',
      },
      siarhSnap:
        'La estación La Paz (SIARH) se asocia al Distrito 19 (Macrodistrito Sur), ubicada a 228,7 metros del límite poligonal urbano.',
    },
  };

  // Build datos.json (pre-formatted tables, initial ordering distinct from col-0 alphabetical)
  const anuarioTabla = [...seriesMetaList]
    .sort((a, b) => a.codigoTabla.localeCompare(b.codigoTabla, 'es', { numeric: true }))
    .map((s) => ({
      codigoTabla: s.codigoTabla,
      titulo: s.titulo,
      categoriaNombre: s.categoriaNombre,
      nivelTipo: s.nivelTipo,
      nivelLabel: s.nivelLabel,
      anioMin: s.anioMin,
      anioMax: s.anioMax,
      filas: s.filas,
      unidad: s.unidad,
      fuenteNombre: s.fuenteNombre,
    }));

  const indicadoresTabla = [...federados]
    .sort(
      (a, b) =>
        (b.anio ?? 0) - (a.anio ?? 0) ||
        a.tema.localeCompare(b.tema, 'es') ||
        a.indicador.localeCompare(b.indicador, 'es'),
    )
    .map((f) => ({
      indicador: f.indicador,
      tema: f.tema,
      nivelTipo: f.nivelTipo,
      nivelLabel: f.nivelLabel,
      anio: f.anio,
      periodoLabel: f.periodoLabel,
      desagregacion: f.desagregacion,
      valor: f.valor,
      unidad: f.unidad,
      fuenteNombre: f.fuenteNombre,
    }));

  const territorioMacroTabla = [...macrodistritos].sort(
    (a, b) => (b.poblacionProyectada ?? 0) - (a.poblacionProyectada ?? 0),
  );
  const territorioDistTabla = [...distritos].sort(
    (a, b) => (b.poblacionProyectada ?? 0) - (a.poblacionProyectada ?? 0),
  );

  const aireMensualTabla = [...calidadAireMensual].sort(
    (a, b) => (b.anio - a.anio) || (b.mes - a.mes) || a.estacion.localeCompare(b.estacion, 'es'),
  );

  // Catastral table: latest year per series across all 42 Distritos Catastrales
  const catastralRows = [];
  for (const meta of seriesMetaList.filter((s) => s.esCatastral)) {
    const latestYear = catastralLatestMap.get(meta.codigoTabla);
    const rows = (obsByCodigo.get(meta.codigoTabla) || []).filter(
      (r) => r.anio === latestYear && r.valor !== null,
    );
    for (const r of rows) {
      catastralRows.push({
        distritoCatastral: r.unidadTerritorial || r.categoriaValor,
        serie: meta.titulo,
        codigoTabla: meta.codigoTabla,
        anio: r.anio,
        valor: r.valor,
        unidad: r.unidad,
      });
    }
  }
  catastralRows.sort((a, b) => (b.anio - a.anio) || ((b.valor ?? 0) - (a.valor ?? 0)));

  const datos = {
    anuario: anuarioTabla,
    indicadores: indicadoresTabla,
    territorioMacro: territorioMacroTabla,
    territorioDist: territorioDistTabla,
    aireEstaciones: estacionesAire,
    aireMensual: aireMensualTabla,
    catastral: catastralRows,
    fuentes,
    descargas,
  };

  // Build search-index.json
  const searchIndex = [];
  searchIndex.push(
    {
      tipo: 'Vista',
      titulo: 'Resumen',
      subtitulo: 'Panorama municipal de población, servicios, territorio y calidad del aire',
      ambito: 'Municipal',
      ruta: '',
      keywords: 'resumen inicio kpi censo 2024 poblacion aire macrodistritos',
    },
    {
      tipo: 'Vista',
      titulo: 'Indicadores',
      subtitulo: '60 series del Anuario GAMLP e indicadores sectoriales de La Paz',
      ambito: 'Municipal',
      ruta: 'indicadores/',
      keywords: 'indicadores anuario gamlp salud educacion economia seguridad vivienda',
    },
    {
      tipo: 'Vista',
      titulo: 'Territorio',
      subtitulo: 'Mapa offline de 9 macrodistritos, 23 distritos municipales y estaciones de aire',
      ambito: 'Municipal',
      ruta: 'territorio/',
      keywords: 'territorio mapa macrodistritos distritos urbano municipio teleferico estaciones aire',
    },
    {
      tipo: 'Vista',
      titulo: 'Datos',
      subtitulo: 'Tablas filtrables, ordenables, catálogo de 32 fuentes y descargas CSV',
      ambito: 'Municipal',
      ruta: 'datos/',
      keywords: 'datos tablas descargas csv fuentes catastral anuario',
    },
  );

  for (const m of macrodistritos) {
    searchIndex.push({
      tipo: 'Macrodistrito',
      titulo: m.nombre,
      subtitulo: `Macrodistrito ${m.tipo.toLowerCase()} · ${m.numDistritos} distritos · ${m.superficieHa} ha`,
      ambito: 'Macrodistrito',
      ruta: `territorio/?nivel=macrodistritos&unidad=${m.codigo}`,
      keywords: `macrodistrito ${m.nombre} ${m.tipo} territorio`,
    });
  }

  for (const d of distritos) {
    searchIndex.push({
      tipo: 'Distrito',
      titulo: d.nombre,
      subtitulo: `Macrodistrito ${d.macrodistritoNombre} · Subalcaldía ${d.subalcaldia}`,
      ambito: 'Distrito municipal',
      ruta: `territorio/?nivel=distritos&unidad=${d.codigo}`,
      keywords: `distrito ${d.nombre} ${d.macrodistritoNombre} ${d.subalcaldia} ${d.tipo}`,
    });
  }

  for (const s of estacionesAire) {
    searchIndex.push({
      tipo: 'Aire',
      titulo: s.nombre,
      subtitulo: `${s.fuente} · Macrodistrito ${s.macrodistritoNombre} · ${s.observaciones} lecturas ICA`,
      ambito: 'Estación de monitoreo',
      ruta: `territorio/?estacion=${encodeURIComponent(s.codigo)}`,
      keywords: `calidad del aire ica estacion ${s.nombre} ${s.macrodistritoNombre} ${s.fuente}`,
    });
  }

  for (const s of seriesMetaList) {
    searchIndex.push({
      tipo: 'Anuario',
      titulo: s.titulo,
      subtitulo: `${s.categoriaNombre} · ${s.anioMin}–${s.anioMax} · ${s.fuenteNombre}`,
      ambito: s.nivelLabel,
      ruta: `indicadores/?vista=anuario&categoria=${s.categoriaId}&serie=${encodeURIComponent(s.codigoTabla)}`,
      keywords: `${s.codigoTabla} ${s.categoriaNombre} ${s.nivelLabel} ${s.esCatastral ? 'catastral 42 distritos catastrales' : ''}`,
    });
  }

  // Distinct federated indicators for search
  const seenFed = new Set();
  for (const f of federados) {
    const key = `${f.tema}|${f.indicador}|${f.fuenteNombre}`;
    if (seenFed.has(key)) continue;
    seenFed.add(key);
    searchIndex.push({
      tipo: 'Indicador',
      titulo: f.indicador,
      subtitulo: `${f.tema} · ${f.fuenteNombre}`,
      ambito: f.nivelLabel,
      ruta: `indicadores/?vista=federados&tema=${encodeURIComponent(f.tema)}`,
      keywords: `${f.tema} ${f.fuenteNombre} ${f.nivelLabel}`,
    });
  }

  for (const f of fuentes) {
    searchIndex.push({
      tipo: 'Fuente',
      titulo: f.nombre,
      subtitulo: `${f.tema} · ${f.estadoLabel} · ${f.cobertura}`,
      ambito: f.nivelLabel,
      ruta: 'datos/?tab=fuentes',
      keywords: `fuente ${f.tema} ${f.estadoLabel} ${f.nombre}`,
    });
  }

  // Build-time zero-jargon & zero-snake_case self-check BEFORE writing final OK
  const artifactsToScan = [
    ['meta.json', meta],
    ['resumen.json', resumen],
    ['indicadores.json', indicadores],
    ['territorio.json', territorio],
    ['datos.json', datos],
    ['search-index.json', searchIndex],
  ];

  const violations = [];
  for (const [name, payload] of artifactsToScan) {
    scanObjectForLeaks(payload, name, violations);
  }
  for (let catId = 1; catId <= 9; catId += 1) {
    scanObjectForLeaks(obsByCat.get(catId) || [], `gamlp/cat-${catId}.json`, violations);
  }

  if (violations.length > 0) {
    console.error(`[sync-data] ERROR: Se detectaron ${violations.length} filtraciones de jerga o snake_case:`);
    for (const v of violations.slice(0, 30)) {
      console.error(`  - ${v}`);
    }
    process.exit(1);
  }

  writeJson('meta.json', meta);
  writeJson('resumen.json', resumen);
  writeJson('indicadores.json', indicadores);
  writeJson('territorio.json', territorio);
  writeJson('datos.json', datos);
  writeJson('search-index.json', searchIndex);

  console.log(
    `[sync-data] OK: ${seriesMetaList.length} series GAMLP, ${federados.length} indicadores federados, ` +
      `${macrodistritos.length} macrodistritos, ${distritos.length} distritos, ${estacionesAire.length} estaciones de aire, ` +
      `${fuentes.length} fuentes, ${searchIndex.length} entradas de búsqueda (0 filtraciones).`,
  );
}

main();
