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
  CAPITULOS_SIT,
  CATEGORIA_GAMLP,
  DESAFIOS_U4SSC,
  DIMENSIONES_CALIDAD,
  DOWNLOAD_MANIFEST,
  MESES_ES,
  NIVELES_PREPARACION,
  formatCategoriaValor,
  formatDimension,
  formatEstadoAnio,
  formatEstadoCobertura,
  formatEstadoFuente,
  formatNivelPreparacion,
  formatNivelTerritorial,
  formatPeriodo,
  formatTipoDesafio,
  toKebabEstadoCobertura,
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
const HREF_ONLY_KEYS = new Set(['urlFuente', 'urlExterna', 'href', 'portalUrl']);
const PII_KEY_RE = /(?:email|correo|telefono|celular|ci_director|director|ci_numero|cedula|nombre_contacto)/i;
const EMAIL_VALUE_RE = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
const CATALOGO_SLICE_MAX_BYTES = 500_000;

const RATE_UNIT_RE = /(%|porcentaje|tasa|índice|indice|promedio|µg|ug\/m|mg\/m|bs\/persona|usd\/m|hab\/|por\s+100|años)/i;

const ES_INT_FMT = new Intl.NumberFormat('es-BO', { maximumFractionDigits: 0 });
const ES_DEC1_FMT = new Intl.NumberFormat('es-BO', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const ES_DEC2_FMT = new Intl.NumberFormat('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function fmtEsInt(v) {
  return Number.isFinite(Number(v)) ? ES_INT_FMT.format(Number(v)) : 'Sin dato';
}

function fmtEsDec(v, digits = 1) {
  if (!Number.isFinite(Number(v))) return 'Sin dato';
  if (digits === 2) return ES_DEC2_FMT.format(Number(v));
  if (digits === 1) return ES_DEC1_FMT.format(Number(v));
  return new Intl.NumberFormat('es-BO', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number(v));
}

function formatListaEs(items) {
  if (!items.length) return '';
  if (items.length === 1) return String(items[0]);
  return `${items.slice(0, -1).join(', ')} y ${items.at(-1)}`;
}

function requireNumericIndicator(rows, indicador, nivelTipo = null) {
  const row = rows.find(
    (r) =>
      r.indicador === indicador &&
      (nivelTipo ? r.nivelTipo === nivelTipo : true) &&
      Number.isFinite(r.valor),
  );
  if (!row) {
    throw new Error(`[sync-data] Indicador requerido ausente en federado_indicadores.csv: "${indicador}"`);
  }
  return row;
}

function computeResidualsFromObs(obsRows) {
  const counts = {};
  for (const r of obsRows) {
    const nivel = String(r.nivel_territorial ?? '').trim().toLowerCase();
    const macroCod = String(r.macrodistrito_codigo ?? '').trim();
    const rawUnit = String(r.unidad_territorial_raw ?? '').trim();
    if (nivel === 'macrodistrito' && !macroCod && rawUnit) {
      counts[rawUnit] = (counts[rawUnit] || 0) + 1;
    }
  }
  return counts;
}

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

function toBoolOrNull(raw) {
  const s = String(raw ?? '').trim().toLowerCase();
  if (s === 'true' || s === '1' || s === 'si' || s === 'sí') return true;
  if (s === 'false' || s === '0' || s === 'no') return false;
  return null;
}

function normalizeSearchText(raw) {
  return String(raw ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();
}

function toKebabChartKind(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  return key.replace(/_/g, '-') || 'serie-temporal';
}

function toKebabGanador(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  if (key === 'solo_anuario' || key === 'solo-anuario') return 'solo-anuario';
  if (key === 'solo_sit' || key === 'solo-sit') return 'solo-sit';
  if (key === 'anuario') return 'anuario';
  return 'sit';
}

function inferCapituloFromCodigo(codigoTabla) {
  const first = String(codigoTabla ?? '').trim().charAt(0);
  if (first === '1') return 1;
  if (first === '2') return 2;
  if (first === '4') return 4;
  return 3;
}

function cleanWoodFloorParquet(str) {
  // Normaliza únicamente la acepción arquitectónica de pisos de madera (RAE: «parqué»),
  // sin tocar menciones técnicas como «.parquet» o «archivo parquet».
  let s = str;
  s = s.replace(/(machimbre\/)parquet\b/gi, '$1Parqué');
  s = s.replace(/\bparquet(\s+de\s+madera|\s+moradillo)/gi, (_, rest) => `Parqué${rest}`);
  s = s.replace(/\b(para\s+)parquet\b/gi, '$1parqué');
  return s;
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
  s = cleanWoodFloorParquet(s);
  s = s.replace(/\b([a-z0-9]+)_([a-z0-9_]+)\b/gi, (m) => m.replace(/_/g, ' '));
  return s;
}

function cleanMetaText(raw) {
  let s = cleanTextForPublic(raw);
  if (!s) return '';
  s = s.replace(/\.csv\b/gi, '');
  s = s.replace(/\bgeodatos-censo-2024\b/gi, 'Censo 2024');
  s = s.replace(/\btramites-bo\b/gi, 'catálogo oficial de trámites');
  s = s.replace(/\bseprec-data\b/gi, 'SEPREC');
  s = s.replace(/\bportales-mp\b/gi, 'Ministerio Público');
  s = s.replace(/\belecciones-bolivia\b/gi, 'OEP');
  s = s.replace(/\bt\s+taf>15\b/gi, 'tasa de alfabetismo 15+');
  s = s.replace(/\bt_taf>15\b/gi, 'tasa de alfabetismo 15+');
  s = s.replace(/\bCenso 2024 \(Censo 2024\)/g, 'Censo 2024');
  s = s.replace(/\bSEPREC \(SEPREC, (\d{4})\)/g, 'SEPREC ($1)');
  s = s.replace(/\bMinisterio Público \(Ministerio Público, (\d{4})\)/g, 'Ministerio Público ($1)');
  s = s.replace(/\bOEP \/ OEP:/g, 'OEP:');
  s = s.replace(/^(Candidato SIT \d+: )(.+)$/, (_, prefix, title) => `${prefix}${cleanSeriesTitle(title)}`);
  s = s.replace(/\s+/g, ' ').trim();
  return s;
}

function normalizeMetaLink(rawVista, rawParam) {
  let vista = String(rawVista ?? '').trim();
  let param = String(rawParam ?? '').trim();
  if (!vista) return { enlaceVista: '', enlaceParametro: '' };

  // Strip .csv from serie= references so deep links match codigoTabla
  param = param.replace(/(serie=[^&]+)\.csv\b/gi, '$1');

  if (vista === 'territorio') {
    param = param.replace(/\bmetrica=empresasSeprec\b/g, 'metrica=empresas');
    param = param.replace(/\bmetrica=precioM2Venta\b/g, 'metrica=precioM2Usd');
  } else if (vista === 'datos') {
    const sitMatch = /^paquete=sit&cuadro=(\d+)$/i.exec(param);
    if (sitMatch) {
      return {
        enlaceVista: 'indicadores',
        enlaceParametro: `catalogo=sit:${sitMatch[1]}`,
      };
    }
    if (/^paquete=dataton&tabla=base_digital$/i.test(param)) {
      return {
        enlaceVista: 'datos',
        enlaceParametro: 'tab=indicadores',
      };
    }
    param = param.replace(/_/g, '-');
  }
  return { enlaceVista: vista, enlaceParametro: param };
}

function assertNoPiiInGeoJson(geojson, label) {
  const features = Array.isArray(geojson?.features) ? geojson.features : [];
  for (let i = 0; i < features.length; i += 1) {
    const props = features[i]?.properties || {};
    for (const [k, v] of Object.entries(props)) {
      if (PII_KEY_RE.test(k)) {
        throw new Error(`[sync-data] PII key detectada en ${label} feature[${i}]: "${k}"`);
      }
      if (typeof v === 'string' && EMAIL_VALUE_RE.test(v)) {
        throw new Error(`[sync-data] Posible correo electrónico en ${label} feature[${i}].${k}`);
      }
    }
  }
}

function assertCleanUtf8LfCsv(filePath, label) {
  const buf = fs.readFileSync(filePath);
  if (buf.length >= 3 && buf[0] === 0xef && buf[1] === 0xbb && buf[2] === 0xbf) {
    throw new Error(`[sync-data] CSV con BOM UTF-8 no permitido: ${label}`);
  }
  if (buf.includes(0x0d)) {
    throw new Error(`[sync-data] CSV con saltos CRLF no permitido: ${label}`);
  }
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
      ['senamhi', 'SENAMHI'],
      ['agetic', 'AGETIC'],
      ['emaverde', 'EMAVERDE'],
      ['sedes', 'SEDES'],
      ['dedh', 'DEDH'],
      ['smci', 'SMCI'],
      ['cpv', 'CPV'],
      ['nbi', 'NBI'],
      ['idh', 'IDH'],
      ['tic', 'TIC'],
      ['u4ssc', 'U4SSC'],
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

function writeJson(relPath, payload, { compact = false } = {}) {
  const target = path.join(OUT_DIR, relPath);
  fs.mkdirSync(path.dirname(target), { recursive: true });
  const serialized = compact ? JSON.stringify(payload) : JSON.stringify(payload, null, 2);
  fs.writeFileSync(target, `${serialized}\n`, 'utf8');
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
      SNAKE_CASE_RE.lastIndex = 0;
      if (SNAKE_CASE_RE.test(k) && !/^\d+$/.test(k)) {
        violations.push(`[${label}] ${currentPath ? `${currentPath}.${k}` : k}: snake_case key "${k}"`);
      }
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

  // Read all 14 normalized CSVs strictly read-only
  const gamlpCatalogo = readCsvFile('gamlp_catalogo.csv');
  const gamlpObs = readCsvFile('gamlp_observaciones.csv');
  const macroRows = readCsvFile('territorio_macrodistritos.csv');
  const distRows = readCsvFile('territorio_distritos.csv');
  const aireEstaciones = readCsvFile('calidad_aire_estaciones.csv');
  const aireMensual = readCsvFile('calidad_aire_mensual.csv');
  const federadoRows = readCsvFile('federado_indicadores.csv');
  const fuentesRows = readCsvFile('fuentes_catalogo.csv');
  const sitIndiceRows = readCsvFile('catalogo_sit_indice.csv');
  const sitObsRows = readCsvFile('catalogo_sit_observaciones.csv');
  const metasRows = readCsvFile('dataton_metas_u4ssc.csv');
  const desafiosRows = readCsvFile('dataton_desafios_scorecard.csv');
  const baseDigitalRows = readCsvFile('dataton_base_digital.csv');
  const educacionRows = readCsvFile('dataton_educacion_urbana.csv');

  const infraGeo = JSON.parse(fs.readFileSync(path.join(GEO_SRC_DIR, 'infraestructura_lapaz.geojson'), 'utf8'));
  const infraFeatures = Array.isArray(infraGeo?.features) ? infraGeo.features : [];
  const puntosCivicosTotal = infraFeatures.length;
  const puntosTeleferico = infraFeatures.filter((f) =>
    String(f.properties?.tipo ?? '').toLowerCase().includes('telef'),
  ).length;
  const puntosJusticia = puntosCivicosTotal - puntosTeleferico;

  const escuelasGeo = JSON.parse(fs.readFileSync(path.join(GEO_SRC_DIR, 'unidades_educativas.geojson'), 'utf8'));
  assertNoPiiInGeoJson(escuelasGeo, 'unidades_educativas.geojson');
  const escuelasGeoCount = Array.isArray(escuelasGeo?.features) ? escuelasGeo.features.length : 0;

  // Clean and recreate ONLY dashboard/public/data/
  fs.rmSync(OUT_DIR, { recursive: true, force: true });
  fs.mkdirSync(path.join(OUT_DIR, 'geo'), { recursive: true });
  fs.mkdirSync(path.join(OUT_DIR, 'descargas'), { recursive: true });
  fs.mkdirSync(path.join(OUT_DIR, 'gamlp'), { recursive: true });
  fs.mkdirSync(path.join(OUT_DIR, 'catalogo'), { recursive: true });

  // Copy 5 offline geo files verbatim
  const geoFiles = [
    'macrodistritos.topojson',
    'distritos.topojson',
    'estaciones_aire.geojson',
    'infraestructura_lapaz.geojson',
    'unidades_educativas.geojson',
  ];
  for (const gf of geoFiles) {
    fs.copyFileSync(path.join(GEO_SRC_DIR, gf), path.join(OUT_DIR, 'geo', gf));
  }

  // Copy all 14 full CSVs verbatim to descargas/ and verify UTF-8 sin BOM + LF
  const manifestByPath = new Map(manifest.files.map((f) => [path.basename(f.path), f]));
  const descargaFileStats = new Map();
  for (const item of DOWNLOAD_MANIFEST) {
    const src = path.join(NORMALIZED_DIR, item.sourceFile);
    const dst = path.join(OUT_DIR, 'descargas', item.downloadFile);
    fs.copyFileSync(src, dst);
    assertCleanUtf8LfCsv(dst, item.downloadFile);
    descargaFileStats.set(item.id, fs.statSync(dst).size);
  }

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

  // Enrich series metadata dynamically with mixed territorial scope flags
  for (const meta of seriesMetaList) {
    const sRows = obsByCodigo.get(meta.codigoTabla) || [];
    const nivelesPresentes = [...new Set(sRows.map((r) => r.nivelTipo).filter(Boolean))];
    meta.tieneContextoNacional = nivelesPresentes.includes('nacional');
    meta.esAmbitoMixto = nivelesPresentes.length > 1;
    meta.filasMunicipales = sRows.filter((r) => r.nivelTipo !== 'nacional' && r.nivelTipo !== 'departamental').length;
    meta.filasNacionales = sRows.filter((r) => r.nivelTipo === 'nacional').length;
  }

  // Write minified per-category GAMLP slices (cat-1..cat-9.json)
  for (let catId = 1; catId <= 9; catId += 1) {
    const rows = obsByCat.get(catId) || [];
    writeJson(
      `gamlp/cat-${catId}.json`,
      {
        categoriaId: catId,
        categoriaNombre: CATEGORIA_GAMLP[catId].nombre,
        observaciones: rows,
      },
      { compact: true },
    );
  }

  // Pre-aggregate annual summary for all 60 GAMLP series (excluding national rows on mixed series & respecting unit consistency)
  const gamlpSeriesResumen = {};
  for (const meta of seriesMetaList) {
    const allRows = (obsByCodigo.get(meta.codigoTabla) || []).filter((r) => r.anio !== null && r.valor !== null);
    const hasNonNacional = allRows.some((r) => r.nivelTipo !== 'nacional');
    let rows =
      meta.tieneContextoNacional && hasNonNacional
        ? allRows.filter((r) => r.nivelTipo !== 'nacional')
        : allRows;

    let unidadResumen = meta.unidad;
    let indicadorResumen = null;
    const distinctUnits = [...new Set(rows.map((r) => r.unidad).filter(Boolean))];
    if (distinctUnits.length > 1) {
      if (meta.unidad === 'mixta' && rows.some((r) => r.indicador === 'Incidencia de pobreza moderada')) {
        indicadorResumen = 'Incidencia de pobreza moderada';
        rows = rows.filter((r) => r.indicador === indicadorResumen);
        unidadResumen = rows[0]?.unidad || '%';
      } else {
        const unitCounts = new Map();
        for (const r of rows) unitCounts.set(r.unidad, (unitCounts.get(r.unidad) || 0) + 1);
        const modalUnit = [...unitCounts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
        if (modalUnit) {
          rows = rows.filter((r) => r.unidad === modalUnit);
          unidadResumen = modalUnit;
        }
      }
    }

    const isRate = RATE_UNIT_RE.test(unidadResumen);
    const byYear = new Map();
    for (const r of rows) {
      if (!byYear.has(r.anio)) {
        byYear.set(r.anio, { anio: r.anio, sum: 0, count: 0, estadoAnio: r.estadoAnio });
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
      unidadResumen,
      indicadorResumen,
      excluyeNacional: Boolean(meta.tieneContextoNacional && hasNonNacional),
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
        unidadesEducativas: toInt(r.unidades_educativas),
        estudiantes2024: toInt(r.estudiantes_2024),
        ueInternetPct: toNumber(r.ue_con_internet_pct),
        ueLaboratorioPct: toNumber(r.ue_con_laboratorio_pct),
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
      unidadesEducativas: toInt(r.unidades_educativas),
      estudiantes2024: toInt(r.estudiantes_2024),
      ueInternetPct: toNumber(r.ue_con_internet_pct),
      ueLaboratorioPct: toNumber(r.ue_con_laboratorio_pct),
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
    // Shorten extremely long INE canasta pipe labels while preserving the product name
    if (desag.includes('|')) {
      const parts = desag.split('|').map((p) => p.trim()).filter(Boolean);
      if (parts.length >= 4 && /^\d+$/.test(parts[parts.length - 1])) {
        desag = `${parts[parts.length - 3]} (${parts[parts.length - 2]})`;
      } else {
        desag = parts.slice(-2).join(' · ');
      }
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

  // Totals & meta.json (100% derived from CSVs, GeoJSON & reconciliation_report.json)
  const totalSuperficieHa = Number(macrodistritos.reduce((acc, m) => acc + (m.superficieHa || 0), 0).toFixed(2));
  const totalPoblacionPry = macrodistritos.reduce((acc, m) => acc + (m.poblacionProyectada || 0), 0);
  const totalAireObs = estacionesAire.reduce((acc, s) => acc + (s.observaciones || 0), 0);

  const censoPobRow = requireNumericIndicator(federados, 'Población censada 2024', 'municipal');
  const censoVivRow = requireNumericIndicator(federados, 'Total de viviendas censadas', 'municipal');
  const censoUrbRow = requireNumericIndicator(federados, 'Población en área urbana', 'municipal');
  const pobDeptRow = requireNumericIndicator(
    federados,
    'Población departamental de La Paz (Censo 2024)',
    'departamental',
  );

  // Residual macrodistrito rows: exact reconciliation key with dynamic CSV fallback (never hardcoded)
  const reconResiduals = reconciliation?.gamlp?.residual_macrodistrito_rows;
  const residualCounts =
    reconResiduals && typeof reconResiduals === 'object' && Object.keys(reconResiduals).length > 0
      ? reconResiduals
      : computeResidualsFromObs(gamlpObs);
  const residualDetalle = Object.entries(residualCounts)
    .map(([etiqueta, filas]) => ({
      etiqueta: cleanTextForPublic(etiqueta),
      filas: Number(filas),
    }))
    .sort((a, b) => b.filas - a.filas || a.etiqueta.localeCompare(b.etiqueta, 'es'));
  const residualTotal = residualDetalle.reduce((acc, r) => acc + r.filas, 0);

  // Catastral counts derived directly from gamlp_observaciones.csv
  const catastralObsRows = gamlpObs.filter(
    (r) => String(r.nivel_territorial ?? '').trim().toLowerCase() === 'distrito_catastral',
  );
  const filasCatastrales = catastralObsRows.length;
  const seriesCatastralesCount = new Set(catastralObsRows.map((r) => r.serie_id)).size;
  const distritosCatastralesCount = new Set(
    catastralObsRows.map((r) => String(r.unidad_territorial_raw ?? '').trim()).filter(Boolean),
  ).size;

  // Dynamic year spans & category count
  const gamlpMinYears = seriesMetaList.map((s) => s.anioMin).filter((y) => Number.isFinite(y));
  const gamlpMaxYears = seriesMetaList.map((s) => s.anioMax).filter((y) => Number.isFinite(y));
  const gamlpAnioMin = gamlpMinYears.length ? Math.min(...gamlpMinYears) : null;
  const gamlpAnioMax = gamlpMaxYears.length ? Math.max(...gamlpMaxYears) : null;

  const airMonthlyYears = calidadAireMensual.map((d) => d.anio).filter((y) => Number.isFinite(y));
  const airStationYears = estacionesAire
    .flatMap((s) => [Number(String(s.fechaMin || '').slice(0, 4)), Number(String(s.fechaMax || '').slice(0, 4))])
    .filter((y) => Number.isFinite(y));
  const airAllYears = airMonthlyYears.length ? airMonthlyYears : airStationYears;
  const aireAnioMin = airAllYears.length ? Math.min(...airAllYears) : null;
  const aireAnioMax = airAllYears.length ? Math.max(...airAllYears) : null;

  const categoriasGamlpCount = new Set(seriesMetaList.map((s) => s.categoriaId)).size;

  const fechaCorte = String(manifest.generated_at || '').slice(0, 10);
  const fuentesDisponibles = fuentes.filter((f) => f.estadoTipo === 'ingestado').length;
  const fuentesDepartamentales = fuentes.filter((f) => f.estadoTipo === 'contexto-departamental').length;
  const fuentesReferencia = fuentes.filter((f) => f.estadoTipo === 'solo-catalogo').length;

  // Build D1–D5 Desafíos & 94 U4SSC+D5 Metas (strictly read-only from dataton_*.csv)
  const desafioById = new Map();
  const desafiosU4ssc = desafiosRows
    .map((r) => {
      const id = String(r.desafio ?? '').trim().toUpperCase();
      const dict = DESAFIOS_U4SSC[id] || {};
      const nivelAntes = toInt(r.nivel_antes) ?? 0;
      const nivelActual = toInt(r.nivel_actual) ?? 0;
      const dimensiones = DIMENSIONES_CALIDAD.map((dim) => ({
        id: dim.id,
        nombre: dim.nombre,
        antes: toNumber(r[`${dim.id}_antes`]),
        actual: toNumber(r[`${dim.id}_actual`]),
      }));
      const obj = {
        id,
        slug: cleanTextForPublic(r.slug || dict.slug || id.toLowerCase()),
        titulo: cleanTextForPublic(r.titulo || dict.titulo || id),
        tituloCorto: dict.tituloCorto || id,
        tipo: formatTipoDesafio(r.tipo_indicadores || dict.tipo),
        responsable: cleanTextForPublic(r.responsable || dict.responsable),
        fechaLineaBase: cleanTextForPublic(r.fecha_linea_base),
        totalIndicadores: toInt(r.total_indicadores) ?? 0,
        conDatos: toInt(r.con_datos) ?? 0,
        fuenteCandidata: toInt(r.fuente_candidata) ?? 0,
        brecha: toInt(r.brecha) ?? 0,
        nivelAntes,
        nivelAntesNombre: cleanTextForPublic(r.nivel_antes_nombre) || formatNivelPreparacion(nivelAntes),
        nivelActual,
        nivelActualNombre: cleanTextForPublic(r.nivel_actual_nombre) || formatNivelPreparacion(nivelActual),
        revisionHumanaPendiente: toBoolOrNull(r.revision_humana_pendiente) ?? true,
        dimensiones,
      };
      desafioById.set(id, obj);
      return obj;
    })
    .sort((a, b) => a.id.localeCompare(b.id, 'es', { numeric: true }));

  const metasIndicadores = metasRows.map((r) => {
    const desafio = String(r.desafio ?? '').trim().toUpperCase();
    const dInfo = desafioById.get(desafio) || DESAFIOS_U4SSC[desafio] || {};
    const estado = toKebabEstadoCobertura(r.estado_cobertura);
    const { enlaceVista, enlaceParametro } = normalizeMetaLink(r.enlace_vista, r.enlace_parametro);
    return {
      id: cleanTextForPublic(r.meta_id),
      desafio,
      desafioTitulo: dInfo.titulo || desafio,
      desafioCorto: dInfo.tituloCorto || desafio,
      categoria: cleanTextForPublic(r.categoria),
      tipo: formatTipoDesafio(r.tipo),
      nombre: cleanTextForPublic(r.nombre),
      estado,
      estadoLabel: formatEstadoCobertura(r.estado_cobertura),
      nivelAntes: toInt(r.nivel_antes) ?? 0,
      nivelActual: toInt(r.nivel_actual) ?? 0,
      revisionHumana: toBoolOrNull(r.revision_humana_pendiente) ?? true,
      fuenteResumen: cleanMetaText(r.fuente_resumen),
      brecha: cleanMetaText(r.brecha_convocatoria),
      enlaceVista,
      enlaceParametro,
      disponibilidadLaPaz: cleanTextForPublic(r.disponibilidad_la_paz),
    };
  });

  // Reverse lookup from SIT cuadro / Anuario codigoTabla to primary desafioId linked from metas
  const desafioBySitCdr = new Map();
  const desafioByCodigoTabla = new Map();
  for (const m of metasIndicadores) {
    const cdrMatch = /(?:^|&)catalogo=sit:(\d+)(?:&|$)/.exec(m.enlaceParametro);
    if (cdrMatch && !desafioBySitCdr.has(cdrMatch[1])) {
      desafioBySitCdr.set(cdrMatch[1], m.desafio);
    }
    const serieMatch = /(?:^|&)serie=([^&]+)/.exec(m.enlaceParametro);
    if (serieMatch) {
      const code = cleanCodigoTabla(decodeURIComponent(serieMatch[1]));
      if (code && !desafioByCodigoTabla.has(code)) {
        desafioByCodigoTabla.set(code, m.desafio);
      }
    }
  }

  const metasConDatosCount = metasIndicadores.filter((m) => m.estado === 'con-datos').length;
  const metasCandidatasCount = metasIndicadores.filter((m) => m.estado === 'fuente-candidata').length;
  const metasBrechasCount = metasIndicadores.filter((m) => m.estado === 'brecha').length;
  const metasFichasD5Count = metasIndicadores.filter((m) => m.desafio === 'D5').length;
  const metasU4sscCount = metasIndicadores.length - metasFichasD5Count;
  const metasMaxNivel = metasIndicadores.reduce((acc, m) => Math.max(acc, m.nivelActual), 0);
  const fechaLineaBase = desafiosU4ssc[0]?.fechaLineaBase || fechaCorte;

  const metasPayload = {
    fechaCorte,
    fechaLineaBase,
    kpis: [
      {
        id: 'evaluados',
        label: 'Indicadores evaluados',
        value: fmtEsInt(metasU4sscCount),
        note: `Marco U4SSC (D1–D4) y ${fmtEsInt(metasFichasD5Count)} fichas de educación (D5)`,
      },
      {
        id: 'cobertura',
        label: 'Con datos',
        value: fmtEsInt(metasConDatosCount),
        note: `${fmtEsInt(metasCandidatasCount)} con fuente candidata · ${fmtEsInt(metasBrechasCount)} brechas`,
      },
      {
        id: 'desafios',
        label: 'Desafíos',
        value: fmtEsInt(desafiosU4ssc.length),
        note: 'Evaluación reproducible en 8 dimensiones de calidad',
      },
      {
        id: 'nivel',
        label: 'Nivel verificable',
        value: `Máximo ${fmtEsInt(Math.min(5, Math.max(5, metasMaxNivel)))}`,
        note: `Tope automático en 5 (actual ${fmtEsInt(metasMaxNivel)}) · niveles 6–7 revisión humana`,
      },
    ],
    desafios: desafiosU4ssc,
    niveles: NIVELES_PREPARACION,
    indicadores: metasIndicadores,
  };

  // Build unified deduplicated Catalog Index (618 entries) + sharded catalogo/*.json slices
  const catIdByCodigoTabla = new Map(seriesMetaList.map((s) => [s.codigoTabla, s.categoriaId]));
  const sitMetaByCdr = new Map();
  const sitObsByCdr = new Map();
  const anuarioWinnerCdrs = new Set();

  for (const r of sitIndiceRows) {
    const cdrId = String(r.cdr_id ?? '').trim();
    const ganador = toKebabGanador(r.dedup_fuente_ganadora);
    if (cdrId) {
      sitMetaByCdr.set(cdrId, { ganador, codigoTabla: cleanCodigoTabla(r.codigo_tabla) });
      if (ganador === 'anuario' || ganador === 'solo-anuario') {
        anuarioWinnerCdrs.add(cdrId);
      }
    }
  }

  for (const r of sitObsRows) {
    const cdrId = String(r.cdr_id ?? '').trim();
    if (!cdrId) continue;
    if (anuarioWinnerCdrs.has(cdrId)) {
      throw new Error(`[sync-data] Duplicación prohibida: cdrId=${cdrId} tiene ganador anuario pero aparece en catalogo_sit_observaciones.csv`);
    }
    const valor = toNumber(r.valor);
    if (valor === null) continue;
    const anio = toInt(r.anio);
    const periodo = cleanTextForPublic(r.periodo);
    const nivelTipo = toKebabNivel(r.nivel_territorial);
    const macroCodigo = toInt(r.macrodistrito_codigo);
    const distritoCodigo = toInt(r.distrito_codigo);
    const unidadTerritorial = cleanTextForPublic(r.unidad_territorial_raw);
    const dimension = r.dimension ? cleanWoodFloorParquet(formatDimension(r.dimension)) : '';
    const categoria = r.categoria ? cleanWoodFloorParquet(formatCategoriaValor(r.categoria)) : '';

    const compactObs = { anio, nivelTipo, valor };
    if (periodo && periodo !== String(anio ?? '')) compactObs.periodo = formatPeriodo(r.periodo);
    if (macroCodigo !== null) compactObs.macroCodigo = macroCodigo;
    if (distritoCodigo !== null) compactObs.distritoCodigo = distritoCodigo;
    if (unidadTerritorial) compactObs.unidadTerritorial = unidadTerritorial;
    if (dimension && dimension !== 'Total') compactObs.dimension = dimension;
    if (categoria && categoria !== 'Total') compactObs.categoria = categoria;

    if (!sitObsByCdr.has(cdrId)) sitObsByCdr.set(cdrId, []);
    sitObsByCdr.get(cdrId).push(compactObs);
  }

  // Shard SIT observations by chapter keeping every slice <= 500 KiB and keeping each cuadro intact
  const sitSliceKeyByCdr = new Map();
  const catalogoSlices = new Map(); // sliceKey -> { sliceKey, capitulo, cuadros }
  const cdrsByChapter = new Map([[1, []], [2, []], [3, []], [4, []]]);

  for (const r of sitIndiceRows) {
    const cdrId = String(r.cdr_id ?? '').trim();
    const ganador = toKebabGanador(r.dedup_fuente_ganadora);
    if (!cdrId || ganador === 'anuario' || ganador === 'solo-anuario') continue;
    if (!sitObsByCdr.has(cdrId)) continue;
    const cap = toInt(r.capitulo) || 3;
    const safeCap = CAPITULOS_SIT[cap] ? cap : 3;
    cdrsByChapter.get(safeCap).push(cdrId);
  }

  for (const [cap, rawCdrs] of cdrsByChapter.entries()) {
    const sortedCdrs = [...new Set(rawCdrs)].sort((a, b) => Number(a) - Number(b));
    if (!sortedCdrs.length) continue;

    // Pre-serialize each cuadro once to measure exact UTF-8 byte sizes
    const serializedCuadros = sortedCdrs.map((cdrId) => {
      const rows = sitObsByCdr.get(cdrId);
      const bytes = Buffer.byteLength(`"${cdrId}":${JSON.stringify(rows)},`, 'utf8');
      return { cdrId, rows, bytes };
    });

    const totalChapterBytes = serializedCuadros.reduce((acc, c) => acc + c.bytes, 64);
    if (totalChapterBytes <= CATALOGO_SLICE_MAX_BYTES) {
      const sliceKey = `catalogo/cap-${cap}.json`;
      const cuadros = {};
      for (const c of serializedCuadros) {
        cuadros[c.cdrId] = c.rows;
        sitSliceKeyByCdr.set(c.cdrId, sliceKey);
      }
      catalogoSlices.set(sliceKey, { sliceKey, capitulo: cap, cuadros });
    } else {
      let part = 0;
      let bucketBytes = 64;
      let bucketCuadros = {};
      const flushBucket = () => {
        if (!Object.keys(bucketCuadros).length) return;
        const sliceKey = `catalogo/cap-${cap}-${part}.json`;
        catalogoSlices.set(sliceKey, { sliceKey, capitulo: cap, cuadros: bucketCuadros });
        for (const id of Object.keys(bucketCuadros)) {
          sitSliceKeyByCdr.set(id, sliceKey);
        }
        part += 1;
        bucketBytes = 64;
        bucketCuadros = {};
      };
      for (const c of serializedCuadros) {
        if (Object.keys(bucketCuadros).length > 0 && bucketBytes + c.bytes > CATALOGO_SLICE_MAX_BYTES) {
          flushBucket();
        }
        bucketCuadros[c.cdrId] = c.rows;
        bucketBytes += c.bytes;
      }
      flushBucket();
    }
  }

  const catalogoIndex = sitIndiceRows.map((r) => {
    const cdrId = String(r.cdr_id ?? '').trim();
    const codigoTabla = cleanCodigoTabla(r.codigo_tabla);
    const ganador = toKebabGanador(r.dedup_fuente_ganadora);
    const isAnuarioWinner = ganador === 'anuario' || ganador === 'solo-anuario';
    const id = isAnuarioWinner ? `anuario:${codigoTabla}` : `sit:${cdrId}`;
    const rawCap = toInt(r.capitulo);
    const capitulo = rawCap && CAPITULOS_SIT[rawCap] ? rawCap : inferCapituloFromCodigo(codigoTabla);
    const capituloNombre = CAPITULOS_SIT[capitulo]?.nombre || cleanTextForPublic(r.capitulo_nombre) || 'Grandes cifras';
    const titulo = cleanSeriesTitle(r.titulo);
    const unidad = cleanTextForPublic(r.unidad) || 'unidades';
    const fuente = cleanTextForPublic(r.fuente) || 'GAMLP';
    const portalUrl = String(r.portal_url ?? '').trim();
    const tieneDatos = toBoolOrNull(r.tiene_datos) === true;

    let sliceKey = null;
    if (tieneDatos) {
      if (isAnuarioWinner) {
        const catId = catIdByCodigoTabla.get(codigoTabla);
        if (!catId || !obsByCodigo.has(codigoTabla)) {
          throw new Error(`[sync-data] Entrada de catálogo ${id} marcada con datos pero ausente en gamlp/cat-*.json`);
        }
        sliceKey = `gamlp/cat-${catId}.json`;
      } else {
        sliceKey = sitSliceKeyByCdr.get(cdrId) || null;
        if (!sliceKey) {
          throw new Error(`[sync-data] Entrada de catálogo ${id} marcada con datos pero sin slice en catalogo/*.json`);
        }
      }
    }

    const desafioId = (cdrId && desafioBySitCdr.get(cdrId)) || (codigoTabla && desafioByCodigoTabla.get(codigoTabla)) || null;
    const nivelTipo = toKebabNivel(r.nivel_territorial);
    const nivelLabel = formatNivelTerritorial(r.nivel_territorial);
    const searchText = normalizeSearchText(
      `${titulo} ${capituloNombre} ${fuente} ${codigoTabla} ${cdrId} ${unidad} ${nivelLabel} ${desafioId || ''}`,
    );

    return {
      id,
      cdrId,
      codigoTabla,
      dabId: String(r.dab_id ?? '').trim(),
      capitulo,
      capituloNombre,
      titulo,
      unidad,
      fuente,
      portalUrl,
      tieneDatos,
      anioMin: toInt(r.anio_min),
      anioMax: toInt(r.anio_max),
      aniosDistintos: toInt(r.anios_distintos) ?? 0,
      nivelTipo,
      nivelLabel,
      filas: toInt(r.filas) ?? 0,
      chartKind: toKebabChartKind(r.chart_kind),
      esTasaNoAditiva: toBoolOrNull(r.es_tasa_no_aditiva) === true,
      ganador,
      sliceKey,
      desafioId,
      searchText,
    };
  });

  // Sort catalog index stably by chapter, then numeric cdrId / codigoTabla
  catalogoIndex.sort(
    (a, b) =>
      a.capitulo - b.capitulo ||
      (Number(a.cdrId || 999999) - Number(b.cdrId || 999999)) ||
      a.codigoTabla.localeCompare(b.codigoTabla, 'es', { numeric: true }),
  );

  // Verify unique IDs in catalogoIndex
  const seenCatIds = new Set();
  for (const item of catalogoIndex) {
    if (seenCatIds.has(item.id)) {
      throw new Error(`[sync-data] ID duplicado en catalogo-index.json: ${item.id}`);
    }
    seenCatIds.add(item.id);
  }

  const catalogoConDatosCount = catalogoIndex.filter((c) => c.tieneDatos).length;
  const catalogoSoloIndiceCount = catalogoIndex.length - catalogoConDatosCount;
  const catalogoNuevosSitCount = catalogoIndex.filter((c) => c.ganador === 'solo-sit').length;

  const capitulosSit = Object.values(CAPITULOS_SIT).map((cap) => {
    const items = catalogoIndex.filter((c) => c.capitulo === cap.id);
    const conDatos = items.filter((c) => c.tieneDatos).length;
    return {
      id: cap.id,
      nombre: cap.nombre,
      corta: cap.corta,
      total: items.length,
      conDatos,
      soloIndice: items.length - conDatos,
    };
  });

  // Sanitize 435 D5 Education schools (zero PII, zero snake_case)
  const educacionTabla = educacionRows
    .map((r) => ({
      codigoSie: cleanTextForPublic(r.codigo_sie),
      nombre: cleanTextForPublic(r.unidad_educativa),
      tipoCentro: cleanTextForPublic(r.tipo_centro),
      propiedad: cleanTextForPublic(r.propiedad),
      macrodistritoCodigo: toInt(r.macrodistrito_codigo),
      macrodistritoNombre: cleanTextForPublic(r.macrodistrito_nombre),
      distritoCodigo: toInt(r.distrito_codigo),
      zona: cleanTextForPublic(r.zona),
      turno: cleanTextForPublic(r.turno),
      niveles: cleanTextForPublic(r.niveles),
      totalEstudiantes: toInt(r.total_estudiantes) ?? 0,
      inicial: toInt(r.inicial) ?? 0,
      primaria: toInt(r.primaria) ?? 0,
      secundaria: toInt(r.secundaria) ?? 0,
      aulas: toInt(r.aulas),
      tieneInternet: toBoolOrNull(r.tiene_internet),
      tieneLaboratorio: toBoolOrNull(r.tiene_laboratorio),
      computadorasTotal: toInt(r.computadoras_total),
      computadorasFuncionando: toInt(r.computadoras_funcionando),
      accesoSillaRuedas: toBoolOrNull(r.acceso_silla_ruedas),
      tieneAgua: toBoolOrNull(r.tiene_agua),
      tieneElectricidad: toBoolOrNull(r.tiene_electricidad),
      reciclaje: toBoolOrNull(r.reciclaje),
      lat: toNumber(r.lat),
      lon: toNumber(r.lon),
      geoValidado: toBoolOrNull(r.geo_validado) === true,
    }))
    .sort((a, b) => (b.totalEstudiantes ?? 0) - (a.totalEstudiantes ?? 0) || a.nombre.localeCompare(b.nombre, 'es'));

  const eduActivasMacro = macrodistritos.reduce((acc, m) => acc + (m.unidadesEducativas || 0), 0);
  const eduEstMacro = macrodistritos.reduce((acc, m) => acc + (m.estudiantes2024 || 0), 0);
  const eduActivasDist = distritos.reduce((acc, d) => acc + (d.unidadesEducativas || 0), 0);
  const eduEstDist = distritos.reduce((acc, d) => acc + (d.estudiantes2024 || 0), 0);
  const eduValidadasPoligono = educacionTabla.filter((e) => e.geoValidado).length;

  const meta = {
    municipio: manifest.municipio_nombre || 'Nuestra Señora de La Paz',
    codigoDpa: manifest.municipio_codigo || '020101',
    fechaCorte,
    generadoEn: manifest.generated_at,
    licencia: license,
    totales: {
      anioCenso: censoPobRow.anio,
      poblacionCenso2024: censoPobRow.valor,
      viviendasCenso2024: censoVivRow.valor,
      urbanaPctCenso2024: censoUrbRow.valor,
      poblacionDepartamentoCenso2024: pobDeptRow.valor,
      poblacionProyectada2025: totalPoblacionPry,
      superficieHa: totalSuperficieHa,
      categoriasGamlp: categoriasGamlpCount,
      seriesGamlp: seriesMetaList.length,
      gamlpAnioMin,
      gamlpAnioMax,
      observacionesGamlp: gamlpObs.length,
      catalogoCuadros: catalogoIndex.length,
      catalogoConDatos: catalogoConDatosCount,
      catalogoSoloIndice: catalogoSoloIndiceCount,
      catalogoObservaciones: sitObsRows.length,
      indicadoresFederados: federados.length,
      macrodistritos: macrodistritos.length,
      distritos: distritos.length,
      estacionesAire: estacionesAire.length,
      observacionesAire: totalAireObs,
      aireAnioMin,
      aireAnioMax,
      unidadesEducativas: eduActivasMacro,
      estudiantes2024: eduEstMacro,
      educacionTotalRegistros: educacionTabla.length,
      educacionGeorreferenciada: escuelasGeoCount,
      metasTotal: metasIndicadores.length,
      metasEvaluados: metasU4sscCount,
      metasConDatos: metasConDatosCount,
      metasCandidatas: metasCandidatasCount,
      metasBrechas: metasBrechasCount,
      desafiosCount: desafiosU4ssc.length,
      fuentesAuditadas: fuentes.length,
      fuentesDisponibles,
      fuentesDepartamentales,
      fuentesReferencia,
      puntosCivicos: puntosCivicosTotal,
      puntosTeleferico,
      puntosJusticia,
      residuosTerritoriales: residualTotal,
      seriesCatastrales: seriesCatastralesCount,
      filasCatastrales,
      distritosCatastrales: distritosCatastralesCount,
      archivosDescarga: DOWNLOAD_MANIFEST.length,
    },
  };

  // Assemble dynamic download metadata using computed meta.totales
  const dynamicDownloadCopy = {
    'gamlp-catalogo': {
      descripcion: `Metadatos de las ${fmtEsInt(meta.totales.seriesGamlp)} series oficiales del Anuario Estadístico Municipal.`,
    },
    'gamlp-observaciones': {
      descripcion: `Serie completa normalizada de las ${fmtEsInt(meta.totales.seriesGamlp)} tablas municipales (${meta.totales.gamlpAnioMin}–${meta.totales.gamlpAnioMax}).`,
    },
    'indicadores-federados': {
      descripcion: `Indicadores de Censo ${meta.totales.anioCenso}, salud, economía, seguridad, vivienda, conectividad y educación.`,
    },
    'territorio-macrodistritos': {
      titulo: `Indicadores por macrodistrito (${fmtEsInt(meta.totales.macrodistritos)} unidades)`,
    },
    'territorio-distritos': {
      titulo: `Indicadores por distrito municipal (${fmtEsInt(meta.totales.distritos)} unidades)`,
    },
    'calidad-aire-estaciones': {
      descripcion: `Ubicación, cobertura temporal y promedios de las ${fmtEsInt(meta.totales.estacionesAire)} estaciones verificadas.`,
    },
    'calidad-aire-mensual': {
      descripcion: `Promedios y máximos mensuales de ICA por estación (${meta.totales.aireAnioMin}–${meta.totales.aireAnioMax}).`,
    },
    'catalogo-fuentes': {
      descripcion: `Registro completo de las ${fmtEsInt(meta.totales.fuentesAuditadas)} fuentes auditadas (disponibles y referencia externa).`,
    },
    'catalogo-sit-indice': {
      descripcion: `Índice unificado de ${fmtEsInt(meta.totales.catalogoCuadros)} cuadros estadísticos municipales y del Anuario GAMLP.`,
    },
    'catalogo-sit-observaciones': {
      descripcion: `${fmtEsInt(meta.totales.catalogoObservaciones)} observaciones normalizadas de cuadros estadísticos municipales sin duplicación.`,
    },
    'dataton-metas-u4ssc': {
      descripcion: `${fmtEsInt(meta.totales.metasEvaluados)} indicadores de ciudad sostenible y ${fmtEsInt(metasFichasD5Count)} fichas de educación por desafío.`,
    },
    'dataton-desafios-scorecard': {
      descripcion: `Evaluación de los ${fmtEsInt(meta.totales.desafiosCount)} desafíos urbanos en ocho dimensiones verificables.`,
    },
    'dataton-educacion-urbana': {
      descripcion: `${fmtEsInt(meta.totales.educacionTotalRegistros)} unidades educativas (2024) con matrícula, infraestructura y conectividad.`,
    },
  };
  const descargas = DOWNLOAD_MANIFEST.map((item) => {
    const mInfo = manifestByPath.get(item.sourceFile);
    const dyn = dynamicDownloadCopy[item.id] || {};
    return {
      id: item.id,
      titulo: dyn.titulo || item.titulo,
      descripcion: dyn.descripcion || item.descripcion,
      tab: item.tab,
      filas: mInfo?.rows ?? 0,
      bytes: descargaFileStats.get(item.id) ?? 0,
      archivo: item.downloadFile,
      href: `data/descargas/${item.downloadFile}`,
    };
  });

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

  const latestMunicipalRow = (indicador) => {
    const matches = federados.filter(
      (r) => r.indicador === indicador && r.nivelTipo === 'municipal' && Number.isFinite(r.valor),
    );
    if (!matches.length) return null;
    matches.sort((a, b) => (b.anio ?? 0) - (a.anio ?? 0));
    return matches[0];
  };

  const eduBoolStat = (field) => {
    let yes = 0;
    let known = 0;
    for (const row of educacionTabla) {
      if (row[field] === true || row[field] === false) {
        known += 1;
        if (row[field] === true) yes += 1;
      }
    }
    return {
      yes,
      known,
      pct: known > 0 ? Number(((100 * yes) / known).toFixed(1)) : null,
    };
  };

  const eduInternetStat = eduBoolStat('tieneInternet');
  const eduLabStat = eduBoolStat('tieneLaboratorio');
  const eduSillaStat = eduBoolStat('accesoSillaRuedas');
  const eduAguaStat = eduBoolStat('tieneAgua');
  const eduElecStat = eduBoolStat('tieneElectricidad');
  const eduCompTotal = educacionTabla.reduce((acc, r) => acc + (r.computadorasTotal || 0), 0);
  const eduCompFunc = educacionTabla.reduce((acc, r) => acc + (r.computadorasFuncionando || 0), 0);
  const eduCompPct = eduCompTotal > 0 ? Number(((100 * eduCompFunc) / eduCompTotal).toFixed(1)) : null;

  // Latest air quality month across active verified stations
  const MESES_CORTOS = {
    1: 'ene.',
    2: 'feb.',
    3: 'mar.',
    4: 'abr.',
    5: 'may.',
    6: 'jun.',
    7: 'jul.',
    8: 'ago.',
    9: 'sep.',
    10: 'oct.',
    11: 'nov.',
    12: 'dic.',
  };
  const maxAirYm = Math.max(
    ...calidadAireMensual
      .filter((r) => Number.isFinite(r.anio) && Number.isFinite(r.mes) && Number.isFinite(r.icaPromedio))
      .map((r) => r.anio * 100 + r.mes),
    0,
  );
  const latestAirRows = calidadAireMensual.filter(
    (r) => r.anio * 100 + r.mes === maxAirYm && Number.isFinite(r.icaPromedio),
  );
  const latestAirAvg = latestAirRows.length
    ? Number((latestAirRows.reduce((acc, r) => acc + r.icaPromedio, 0) / latestAirRows.length).toFixed(1))
    : null;
  const latestAirCat =
    latestAirAvg === null ? 'Sin dato' : latestAirAvg <= 50 ? 'Buena' : latestAirAvg <= 100 ? 'Regular' : 'Mala';
  const latestAirPeriod =
    latestAirRows.length && latestAirRows[0]
      ? `${MESES_CORTOS[latestAirRows[0].mes] || ''} ${latestAirRows[0].anio}`.trim()
      : '';

  const internetHogares = latestMunicipalRow('Hogares con internet móvil o fijo');
  const telefoniaHogares = latestMunicipalRow('Hogares con telefonía fija o celular');
  const electricidadHogares = latestMunicipalRow('Hogares con energía eléctrica');
  const saludCobertura = latestMunicipalRow('Cobertura de salud');
  const alfabetismo = latestMunicipalRow('Tasa de alfabetismo (15 y más años)');
  const asistenciaEscolar = latestMunicipalRow('Tasa de asistencia escolar (4–17 años)');
  const ocupacionLaboral = latestMunicipalRow('Tasa de ocupación');
  const viviendaPropia = latestMunicipalRow('Hogares con vivienda propia');
  const aguaCaneria = latestMunicipalRow('Hogares con agua por cañería de red');
  const saneamientoMejorado = latestMunicipalRow('Población con saneamiento mejorado');
  const gasCaneria = latestMunicipalRow('Hogares con gas por cañería a domicilio');
  const tramitesPublicados = latestMunicipalRow('Trámites municipales publicados por el GAMLP');
  const tramitesVirtuales = latestMunicipalRow('Trámites municipales disponibles en modalidad virtual');
  const empresasMunicipio = latestMunicipalRow('Empresas registradas en el municipio de La Paz');
  const robosMunicipio = latestMunicipalRow('Denuncias por robo registradas en el municipio');
  const violenciaMpMunicipio = latestMunicipalRow('Casos de violencia familiar o doméstica registrados');
  const telefericoEstaciones = latestMunicipalRow('Estaciones de Mi Teleférico dentro del municipio de La Paz');

  const tramitesTotalNum = tramitesPublicados?.valor ?? 0;
  const tramitesVirtNum = tramitesVirtuales?.valor ?? 0;
  const tramitesVirtPct = tramitesTotalNum > 0 ? Number(((100 * tramitesVirtNum) / tramitesTotalNum).toFixed(1)) : 0;

  const snisConsultasAnual = federados
    .filter((r) => r.indicador === 'Consultas externas atendidas (SNIS)' && r.anio !== null && r.valor !== null)
    .map((r) => ({ anio: r.anio, valor: r.valor }))
    .sort((a, b) => a.anio - b.anio);

  const residuosAnual = gamlpSeriesResumen['3.01.01.02.08']?.serie || [];
  const museosAnual = gamlpSeriesResumen['3.04.03.02.07']?.serie || [];

  // Municipal security trends (OBSCD, 2019–2025)
  const seguridadSpecs = [
    {
      indicador: 'LA PAZ: DENUNCIAS DE VIOLENCIA FAMILIAR(1), POR AÑO, SEGÚN MUNICIPIO, 2019 – 2025(p)',
      categoria: 'Violencia familiar',
    },
    {
      indicador: 'LA PAZ: DENUNCIAS DE DELITOS CONTRA LA PROPIEDAD(1), POR AÑO, SEGÚN MUNICIPIO, 2019 – 2025(p)',
      categoria: 'Delitos contra la propiedad',
    },
    {
      indicador: 'LA PAZ: DENUNCIAS DE DELITOS CONTRA LAS PERSONAS(1), POR AÑO, SEGÚN MUNICIPIO, 2019 – 2025(p)',
      categoria: 'Delitos contra las personas',
    },
    {
      indicador: 'LA PAZ: DENUNCIAS DE DELITOS CONTRA LA LIBERTAD SEXUAL(1), POR AÑO, SEGÚN MUNICIPIO, 2019 – 2025(p)',
      categoria: 'Delitos contra la libertad sexual',
    },
  ];
  const seguridadSerie = [];
  for (const spec of seguridadSpecs) {
    const pts = federados
      .filter((r) => r.indicador === spec.indicador && r.nivelTipo === 'municipal' && r.anio !== null && r.valor !== null)
      .sort((a, b) => a.anio - b.anio);
    for (const p of pts) {
      seguridadSerie.push({
        anio: p.anio,
        categoria: spec.categoria,
        valor: p.valor,
      });
    }
  }
  const violenciaFamiliarAnual = seguridadSerie
    .filter((r) => r.categoria === 'Violencia familiar')
    .map((r) => ({ anio: r.anio, valor: r.valor }));

  // Featured new series from SIT catalog (temperatura ambiente promedio, cdr_id=215) & Base Digital (Ciudadanía Digital)
  const temperaturaAnual = (sitObsByCdr.get('215') || [])
    .filter((r) => r.anio !== null && /promedio/i.test(r.categoria || ''))
    .map((r) => ({ anio: r.anio, valor: r.valor }))
    .sort((a, b) => a.anio - b.anio);

  const ciudadaniaAnual = baseDigitalRows
    .filter((r) => r.serie_id === 'd1-cd-aprobaciones' && toInt(r.anio) !== null && toNumber(r.valor) !== null)
    .map((r) => ({ anio: toInt(r.anio), valor: toNumber(r.valor) }))
    .sort((a, b) => a.anio - b.anio);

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

  const resumenDesafioById = new Map(desafiosU4ssc.map((d) => [d.id, d]));
  const residuosUltimo = residuosAnual.at(-1);

  const metasTablero = [
    {
      id: 'D1',
      tituloCorto: resumenDesafioById.get('D1')?.tituloCorto || 'Digital',
      titulo: resumenDesafioById.get('D1')?.titulo || 'Base digital',
      titularValor: internetHogares ? `${fmtEsDec(internetHogares.valor, 1)} %` : 'Sin dato',
      titularEtiqueta: `Hogares con internet (${internetHogares?.anio ?? meta.totales.anioCenso})`,
      titularEstado: 'alto',
      metricas: [
        {
          etiqueta: 'Trámites en línea',
          valor: `${fmtEsInt(tramitesVirtNum)} de ${fmtEsInt(tramitesTotalNum)}`,
          alerta: tramitesVirtNum === 0,
        },
        {
          etiqueta: 'Telefonía en hogares',
          valor: telefoniaHogares ? `${fmtEsDec(telefoniaHogares.valor, 1)} %` : 'Sin dato',
        },
        {
          etiqueta: 'Metas con datos',
          valor: `${fmtEsInt(resumenDesafioById.get('D1')?.conDatos)} / ${fmtEsInt(resumenDesafioById.get('D1')?.totalIndicadores)}`,
        },
      ],
      conDatos: resumenDesafioById.get('D1')?.conDatos ?? 0,
      total: resumenDesafioById.get('D1')?.totalIndicadores ?? 0,
      nivelAntes: resumenDesafioById.get('D1')?.nivelAntes ?? 0,
      nivelActual: resumenDesafioById.get('D1')?.nivelActual ?? 0,
      nivelActualNombre: resumenDesafioById.get('D1')?.nivelActualNombre || '',
    },
    {
      id: 'D2',
      tituloCorto: resumenDesafioById.get('D2')?.tituloCorto || 'Servicios',
      titulo: resumenDesafioById.get('D2')?.titulo || 'Servicios urbanos',
      titularValor: eduInternetStat.pct !== null ? `${fmtEsDec(eduInternetStat.pct, 1)} %` : 'Sin dato',
      titularEtiqueta: `Escuelas con internet (${fmtEsInt(eduInternetStat.yes)}/${fmtEsInt(eduInternetStat.known)})`,
      titularEstado: 'alerta',
      metricas: [
        {
          etiqueta: 'Con laboratorio',
          valor: eduLabStat.pct !== null ? `${fmtEsDec(eduLabStat.pct, 1)} %` : 'Sin dato',
        },
        {
          etiqueta: 'Equipos operativos',
          valor: eduCompPct !== null ? `${fmtEsDec(eduCompPct, 1)} %` : 'Sin dato',
        },
        {
          etiqueta: 'Metas con datos',
          valor: `${fmtEsInt(resumenDesafioById.get('D2')?.conDatos)} / ${fmtEsInt(resumenDesafioById.get('D2')?.totalIndicadores)}`,
        },
      ],
      conDatos: resumenDesafioById.get('D2')?.conDatos ?? 0,
      total: resumenDesafioById.get('D2')?.totalIndicadores ?? 0,
      nivelAntes: resumenDesafioById.get('D2')?.nivelAntes ?? 0,
      nivelActual: resumenDesafioById.get('D2')?.nivelActual ?? 0,
      nivelActualNombre: resumenDesafioById.get('D2')?.nivelActualNombre || '',
    },
    {
      id: 'D3',
      tituloCorto: resumenDesafioById.get('D3')?.tituloCorto || 'Bienestar',
      titulo: resumenDesafioById.get('D3')?.titulo || 'Oportunidades y bienestar',
      titularValor: saludCobertura ? `${fmtEsDec(saludCobertura.valor, 1)} %` : 'Sin dato',
      titularEtiqueta: `Cobertura de salud (${saludCobertura?.anio ?? meta.totales.anioCenso})`,
      titularEstado: 'medio',
      metricas: [
        {
          etiqueta: 'Energía eléctrica',
          valor: electricidadHogares ? `${fmtEsDec(electricidadHogares.valor, 1)} %` : 'Sin dato',
        },
        {
          etiqueta: 'Empresas formales',
          valor: empresasMunicipio ? fmtEsInt(empresasMunicipio.valor) : 'Sin dato',
        },
        {
          etiqueta: `Robos (${robosMunicipio?.anio ?? 2025})`,
          valor: robosMunicipio ? fmtEsInt(robosMunicipio.valor) : 'Sin dato',
          alerta: true,
        },
      ],
      conDatos: resumenDesafioById.get('D3')?.conDatos ?? 0,
      total: resumenDesafioById.get('D3')?.totalIndicadores ?? 0,
      nivelAntes: resumenDesafioById.get('D3')?.nivelAntes ?? 0,
      nivelActual: resumenDesafioById.get('D3')?.nivelActual ?? 0,
      nivelActualNombre: resumenDesafioById.get('D3')?.nivelActualNombre || '',
    },
    {
      id: 'D4',
      tituloCorto: resumenDesafioById.get('D4')?.tituloCorto || 'Sostenibilidad',
      titulo: resumenDesafioById.get('D4')?.titulo || 'Sostenibilidad y resiliencia',
      titularValor: aguaCaneria ? `${fmtEsDec(aguaCaneria.valor, 1)} %` : 'Sin dato',
      titularEtiqueta: `Agua por cañería (${aguaCaneria?.anio ?? meta.totales.anioCenso})`,
      titularEstado: 'alto',
      metricas: [
        {
          etiqueta: 'Saneamiento mejorado',
          valor: saneamientoMejorado ? `${fmtEsDec(saneamientoMejorado.valor, 1)} %` : 'Sin dato',
        },
        {
          etiqueta: `Residuos (${residuosUltimo?.anio ?? 2024})`,
          valor: residuosUltimo ? `${fmtEsInt(residuosUltimo.valor)} t` : 'Sin dato',
        },
        {
          etiqueta: 'Mi Teleférico',
          valor: telefericoEstaciones ? `${fmtEsInt(telefericoEstaciones.valor)} est.` : 'Sin dato',
        },
      ],
      conDatos: resumenDesafioById.get('D4')?.conDatos ?? 0,
      total: resumenDesafioById.get('D4')?.totalIndicadores ?? 0,
      nivelAntes: resumenDesafioById.get('D4')?.nivelAntes ?? 0,
      nivelActual: resumenDesafioById.get('D4')?.nivelActual ?? 0,
      nivelActualNombre: resumenDesafioById.get('D4')?.nivelActualNombre || '',
    },
    {
      id: 'D5',
      tituloCorto: resumenDesafioById.get('D5')?.tituloCorto || 'Educación',
      titulo: resumenDesafioById.get('D5')?.titulo || 'Educación urbana',
      titularValor: fmtEsInt(meta.totales.estudiantes2024),
      titularEtiqueta: `Estudiantes en ${fmtEsInt(meta.totales.unidadesEducativas)} U.E. (2024)`,
      titularEstado: 'alto',
      metricas: [
        {
          etiqueta: 'Asistencia (4–17 años)',
          valor: asistenciaEscolar ? `${fmtEsDec(asistenciaEscolar.valor, 1)} %` : 'Sin dato',
        },
        {
          etiqueta: 'Acceso silla de ruedas',
          valor: eduSillaStat.pct !== null ? `${fmtEsDec(eduSillaStat.pct, 1)} %` : 'Sin dato',
          alerta: eduSillaStat.pct !== null && eduSillaStat.pct < 50,
        },
        {
          etiqueta: 'Agua en escuelas',
          valor: eduAguaStat.pct !== null ? `${fmtEsDec(eduAguaStat.pct, 1)} %` : 'Sin dato',
        },
      ],
      conDatos: resumenDesafioById.get('D5')?.conDatos ?? 0,
      total: resumenDesafioById.get('D5')?.totalIndicadores ?? 0,
      nivelAntes: resumenDesafioById.get('D5')?.nivelAntes ?? 0,
      nivelActual: resumenDesafioById.get('D5')?.nivelActual ?? 0,
      nivelActualNombre: resumenDesafioById.get('D5')?.nivelActualNombre || '',
    },
  ];

  const classifyBenchmark = (val) =>
    val < 50 ? 'Prioridad (< 50 %)' : val < 80 ? 'En progreso (50–79 %)' : 'Cobertura alta (≥ 80 %)';

  const rawBenchmarks = [
    {
      id: 'd1-tramites',
      desafio: 'D1',
      desafioCorto: 'Digital',
      etiqueta: 'D1 · Trámites municipales en línea',
      valor: tramitesVirtPct,
      detalle: `${fmtEsInt(tramitesVirtNum)} de ${fmtEsInt(tramitesTotalNum)} trámites publicados (2026)`,
      fuente: 'Catálogo de Trámites GAMLP',
    },
    {
      id: 'd5-silla',
      desafio: 'D5',
      desafioCorto: 'Educación',
      etiqueta: 'D5 · Escuelas con silla de ruedas',
      valor: eduSillaStat.pct,
      detalle: `${fmtEsInt(eduSillaStat.yes)} de ${fmtEsInt(eduSillaStat.known)} escuelas relevadas (2024)`,
      fuente: 'BD EDU DAT (DEDH)',
    },
    {
      id: 'd2-ue-internet',
      desafio: 'D2',
      desafioCorto: 'Servicios',
      etiqueta: 'D2 · Escuelas con internet',
      valor: eduInternetStat.pct,
      detalle: `${fmtEsInt(eduInternetStat.yes)} de ${fmtEsInt(eduInternetStat.known)} escuelas relevadas (2024)`,
      fuente: 'BD EDU DAT (DEDH)',
    },
    {
      id: 'd4-gas',
      desafio: 'D4',
      desafioCorto: 'Sostenibilidad',
      etiqueta: 'D4 · Hogares con gas por cañería',
      valor: gasCaneria?.valor ?? null,
      detalle: `Censo ${gasCaneria?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
    {
      id: 'd2-ue-lab',
      desafio: 'D2',
      desafioCorto: 'Servicios',
      etiqueta: 'D2 · Escuelas con laboratorio',
      valor: eduLabStat.pct,
      detalle: `${fmtEsInt(eduLabStat.yes)} de ${fmtEsInt(eduLabStat.known)} escuelas relevadas (2024)`,
      fuente: 'BD EDU DAT (DEDH)',
    },
    {
      id: 'd3-vivienda',
      desafio: 'D3',
      desafioCorto: 'Bienestar',
      etiqueta: 'D3 · Hogares con vivienda propia',
      valor: viviendaPropia?.valor ?? null,
      detalle: `Censo ${viviendaPropia?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
    {
      id: 'd2-ue-comp',
      desafio: 'D2',
      desafioCorto: 'Servicios',
      etiqueta: 'D2 · Computadoras escolares operativas',
      valor: eduCompPct,
      detalle: `${fmtEsInt(eduCompFunc)} de ${fmtEsInt(eduCompTotal)} equipos relevados (2024)`,
      fuente: 'BD EDU DAT (DEDH)',
    },
    {
      id: 'd3-ocupacion',
      desafio: 'D3',
      desafioCorto: 'Bienestar',
      etiqueta: 'D3 · Tasa de ocupación laboral',
      valor: ocupacionLaboral?.valor ?? null,
      detalle: `Censo ${ocupacionLaboral?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
    {
      id: 'd3-salud',
      desafio: 'D3',
      desafioCorto: 'Bienestar',
      etiqueta: 'D3 · Cobertura de salud',
      valor: saludCobertura?.valor ?? null,
      detalle: `Censo ${saludCobertura?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
    {
      id: 'd1-internet',
      desafio: 'D1',
      desafioCorto: 'Digital',
      etiqueta: 'D1 · Hogares con internet',
      valor: internetHogares?.valor ?? null,
      detalle: `Censo ${internetHogares?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
    {
      id: 'd4-agua',
      desafio: 'D4',
      desafioCorto: 'Sostenibilidad',
      etiqueta: 'D4 · Hogares con agua por cañería',
      valor: aguaCaneria?.valor ?? null,
      detalle: `Censo ${aguaCaneria?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
    {
      id: 'd4-saneamiento',
      desafio: 'D4',
      desafioCorto: 'Sostenibilidad',
      etiqueta: 'D4 · Saneamiento mejorado',
      valor: saneamientoMejorado?.valor ?? null,
      detalle: `Censo ${saneamientoMejorado?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
    {
      id: 'd5-asistencia',
      desafio: 'D5',
      desafioCorto: 'Educación',
      etiqueta: 'D5 · Asistencia escolar (4–17 años)',
      valor: asistenciaEscolar?.valor ?? null,
      detalle: `Censo ${asistenciaEscolar?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
    {
      id: 'd3-electricidad',
      desafio: 'D3',
      desafioCorto: 'Bienestar',
      etiqueta: 'D3 · Hogares con energía eléctrica',
      valor: electricidadHogares?.valor ?? null,
      detalle: `Censo ${electricidadHogares?.anio ?? meta.totales.anioCenso} (INE)`,
      fuente: 'Censo 2024 (INE)',
    },
  ];

  const metasBenchmarks = rawBenchmarks
    .filter((b) => b.valor !== null && Number.isFinite(Number(b.valor)))
    .map((b) => ({
      ...b,
      valor: Number(b.valor),
      estado: classifyBenchmark(Number(b.valor)),
    }))
    .sort((a, b) => a.valor - b.valor || a.etiqueta.localeCompare(b.etiqueta, 'es'));

  const resumen = {
    meta,
    kpis: [
      {
        id: 'digital',
        label: 'Internet en hogares',
        value: internetHogares ? `${fmtEsDec(internetHogares.valor, 1)} %` : 'Sin dato',
        note: `Meta D1 · ${fmtEsInt(tramitesVirtNum)} de ${fmtEsInt(tramitesTotalNum)} trámites municipales en línea (GAMLP ${tramitesPublicados?.anio ?? 2026})`,
      },
      {
        id: 'bienestar',
        label: 'Cobertura de salud',
        value: saludCobertura ? `${fmtEsDec(saludCobertura.valor, 1)} %` : 'Sin dato',
        note: `Meta D3 · ${fmtEsInt(meta.totales.poblacionCenso2024)} hab. (Censo ${meta.totales.anioCenso}) · ${alfabetismo ? `${fmtEsDec(alfabetismo.valor, 1)} %` : 'Sin dato'} alfabetismo`,
      },
      {
        id: 'sostenibilidad',
        label: 'Calidad del aire',
        value: latestAirAvg !== null ? `ICA ${fmtEsDec(latestAirAvg, 1)}` : 'Sin dato',
        note: `Meta D4 · ${latestAirCat} (${latestAirPeriod}) · ${aguaCaneria ? `${fmtEsDec(aguaCaneria.valor, 1)} %` : 'Sin dato'} agua por cañería`,
      },
      {
        id: 'educacion',
        label: 'Escuelas con internet',
        value: eduInternetStat.pct !== null ? `${fmtEsDec(eduInternetStat.pct, 1)} %` : 'Sin dato',
        note: `Metas D2 y D5 · ${fmtEsInt(eduInternetStat.yes)} de ${fmtEsInt(eduInternetStat.known)} relevadas · ${fmtEsInt(meta.totales.estudiantes2024)} estudiantes`,
      },
    ],
    aireUltimoResumen: {
      icaPromedio: latestAirAvg,
      calidad: latestAirCat,
      periodo: latestAirPeriod,
      estacionesActivas: latestAirRows.length,
    },
    seguridadResumen: {
      anioUltimo: Math.max(...seguridadSerie.map((r) => r.anio), 2025),
      violenciaFamiliarUltimo: violenciaFamiliarAnual.at(-1)?.valor ?? null,
      violenciaMpUltimo: violenciaMpMunicipio?.valor ?? null,
      robosMpUltimo: robosMunicipio?.valor ?? null,
    },
    seguridadSerie,
    metasTablero,
    metasBenchmarks,
    evolucionSeries: [
      {
        id: 'residuos',
        metaId: 'D4',
        label: 'D4 · Residuos sólidos recolectados (toneladas/año)',
        fuente: 'Anuario Estadístico Municipal GAMLP',
        unidad: 'toneladas',
        ambito: 'Municipal',
        puntos: residuosAnual,
      },
      {
        id: 'snis',
        metaId: 'D3',
        label: 'D3 · Consultas externas atendidas en salud (SNIS)',
        fuente: 'Sistema Nacional de Información en Salud (SNIS)',
        unidad: 'consultas',
        ambito: 'Municipal',
        puntos: snisConsultasAnual,
      },
      ...(violenciaFamiliarAnual.length
        ? [
            {
              id: 'violenciaFamiliar',
              metaId: 'D3',
              label: 'D3 · Denuncias de violencia familiar (OBSCD)',
              fuente: 'Observatorio Boliviano de Seguridad Ciudadana (OBSCD)',
              unidad: 'denuncias',
              ambito: 'Municipal',
              puntos: violenciaFamiliarAnual,
            },
          ]
        : []),
      {
        id: 'museos',
        metaId: 'D5',
        label: 'D5 · Visitas a museos municipales (GAMLP)',
        fuente: 'Anuario Estadístico Municipal GAMLP',
        unidad: 'visitas',
        ambito: 'Municipal',
        puntos: museosAnual,
      },
      ...(temperaturaAnual.length
        ? [
            {
              id: 'temperatura',
              metaId: 'D4',
              label: 'D4 · Temperatura ambiente promedio anual (°C)',
              fuente: 'SENAMHI · Catálogo Estadístico GAMLP',
              unidad: '°C',
              ambito: 'Municipal',
              puntos: temperaturaAnual,
            },
          ]
        : []),
      ...(ciudadaniaAnual.length
        ? [
            {
              id: 'ciudadaniaDigital',
              metaId: 'D1',
              label: 'D1 · Aprobaciones en Ciudadanía Digital (contexto nacional)',
              fuente: 'AGETIC · Base Digital',
              unidad: 'aprobaciones',
              ambito: 'Contexto nacional',
              puntos: ciudadaniaAnual,
            },
          ]
        : []),
    ],
    macroSeries: [
      { id: 'empresas', metaId: 'D3', label: 'D3 · Empresas formales (SEPREC)', unit: 'empresas', decimals: 0 },
      { id: 'robos2025', metaId: 'D3', label: 'D3 · Denuncias por robo (2025)', unit: 'casos', decimals: 0 },
      { id: 'estudiantes2024', metaId: 'D5', label: 'D5 · Estudiantes inscritos (2024)', unit: 'estudiantes', decimals: 0 },
      { id: 'ueInternetPct', metaId: 'D2', label: 'D2 · Unidades educativas con internet (%)', unit: '%', decimals: 1 },
      { id: 'ueLaboratorioPct', metaId: 'D2', label: 'D2 · Unidades educativas con laboratorio (%)', unit: '%', decimals: 1 },
      { id: 'precioM2Usd', metaId: 'D3', label: 'D3 · Precio mediano de vivienda (USD/m²)', unit: 'USD/m²', decimals: 0 },
      { id: 'poblacionProyectada', metaId: 'D3', label: 'D3 · Población proyectada (2025)', unit: 'hab.', decimals: 0 },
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
      unidadesEducativas: m.unidadesEducativas,
      estudiantes2024: m.estudiantes2024,
      ueInternetPct: m.ueInternetPct,
      ueLaboratorioPct: m.ueLaboratorioPct,
    })),
    metasResumen: desafiosU4ssc.map((d) => ({
      id: d.id,
      tituloCorto: d.tituloCorto,
      titulo: d.titulo,
      conDatos: d.conDatos,
      fuenteCandidata: d.fuenteCandidata,
      brecha: d.brecha,
      total: d.totalIndicadores,
      nivelAntes: d.nivelAntes,
      nivelActual: d.nivelActual,
      nivelActualNombre: d.nivelActualNombre,
    })),
    totalesCatalogo: {
      totalCuadros: catalogoIndex.length,
      conDatos: catalogoConDatosCount,
      soloIndice: catalogoSoloIndiceCount,
      nuevosSit: catalogoNuevosSitCount,
      seriesAnuario: seriesMetaList.length,
      observacionesSit: sitObsRows.length,
      observacionesTotal: gamlpObs.length + sitObsRows.length,
    },
    calidadAireMensual,
    censoServicios,
    contexto: {
      cobertura: {
        categoriasGamlp: meta.totales.categoriasGamlp,
        seriesGamlp: meta.totales.seriesGamlp,
        catalogoCuadros: catalogoIndex.length,
        fuentesDisponibles,
        fuentesDepartamentales,
        fuentesReferencia,
        fuentesAuditadas: fuentes.length,
      },
      departamental: {
        poblacionDepartamento: meta.totales.poblacionDepartamentoCenso2024,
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
    catalogoTotal: catalogoIndex.length,
    catalogoConDatos: catalogoConDatosCount,
    capitulosSit,
    desafiosU4ssc: desafiosU4ssc.map((d) => ({
      id: d.id,
      slug: d.slug,
      tituloCorto: d.tituloCorto,
      titulo: d.titulo,
      tipo: d.tipo,
      totalIndicadores: d.totalIndicadores,
      conDatos: d.conDatos,
      fuenteCandidata: d.fuenteCandidata,
      brecha: d.brecha,
      nivelActual: d.nivelActual,
      nivelActualNombre: d.nivelActualNombre,
    })),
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
    resumenConteos: {
      seriesCatastrales: seriesCatastralesCount,
      filasCatastrales,
      distritosCatastrales: distritosCatastralesCount,
      distritosMunicipales: distritos.length,
      catalogoCuadros: catalogoIndex.length,
      catalogoConDatos: catalogoConDatosCount,
    },
  };

  // Build territorio.json (all notes derived dynamically from data/ and reconciliation_report.json)
  const surCorr = reconciliation?.geo?.geodesic_area_corrections?.[0];
  const surMacro =
    macrodistritos.find((m) => m.codigo === (surCorr?.cod_macro ?? null)) ||
    macrodistritos.find((m) => Math.abs((m.superficieHa ?? 0) - (m.superficieHaRaw ?? 0)) > 100);
  const surNombre = cleanTextForPublic(surCorr?.nombre || surMacro?.nombre || '');
  const surGeoHa = surCorr?.geodesic_ha ?? surMacro?.superficieHa;
  const surRawHa = surCorr?.raw_ha ?? surMacro?.superficieHaRaw;
  const surDistCodigos = surMacro
    ? distritos
        .filter((d) => d.macrodistritoCodigo === surMacro.codigo)
        .map((d) => d.codigo)
        .sort((a, b) => a - b)
    : [];
  const surDistTexto = surDistCodigos.length
    ? ` (suma exacta de los Distritos ${formatListaEs(surDistCodigos)})`
    : '';
  const surGeodesia =
    surNombre && Number.isFinite(Number(surGeoHa)) && Number.isFinite(Number(surRawHa))
      ? `La superficie geodésica del Macrodistrito ${surNombre} fue verificada en ${fmtEsDec(surGeoHa, 2)} ha${surDistTexto}, frente al registro histórico parcial de ${fmtEsInt(surRawHa)} ha.`
      : 'Las superficies de macrodistritos y distritos corresponden al cálculo geodésico verificado sobre la cartografía oficial.';

  const snapInfo = reconciliation?.air_quality?.spatial_snaps?.[0];
  const siarhSnap = snapInfo
    ? `La estación ${cleanTextForPublic(snapInfo.estacion_nombre)} se asocia al ${cleanTextForPublic(snapInfo.snapped_to_distrito)} (Macrodistrito ${cleanTextForPublic(snapInfo.snapped_to_macrodistrito)}), ubicada a ${fmtEsDec(snapInfo.distance_m, 1)} metros del límite poligonal urbano.`
    : 'Las estaciones de monitoreo de calidad del aire se asignan espacialmente al macrodistrito y distrito municipal correspondiente.';

  const territorio = {
    macrodistritos,
    distritos,
    estacionesAire,
    calidadAireMensual,
    educacionResumen: {
      totalRegistros: educacionTabla.length,
      unidadesActivasMacro: eduActivasMacro,
      estudiantesMacro: eduEstMacro,
      unidadesActivasDistrito: eduActivasDist,
      estudiantesDistrito: eduEstDist,
      georreferenciadas: escuelasGeoCount,
      validadasPoligono: eduValidadasPoligono,
    },
    notasTerritoriales: {
      surGeodesia,
      poblacionNota: `La desagregación por macrodistrito y distrito municipal corresponde a la proyección demográfica del Anuario GAMLP ${meta.totales.gamlpAnioMax} (${fmtEsInt(meta.totales.poblacionProyectada2025)} habitantes); el total oficial del Censo ${meta.totales.anioCenso} (INE) para el municipio es de ${fmtEsInt(meta.totales.poblacionCenso2024)} habitantes.`,
      catastral: {
        series: seriesCatastralesCount,
        filas: filasCatastrales,
        distritosCatastrales: distritosCatastralesCount,
        nota: `Las ${fmtEsInt(seriesCatastralesCount)} series de catastro municipal del Anuario GAMLP (${fmtEsInt(filasCatastrales)} registros) utilizan ${fmtEsInt(distritosCatastralesCount)} distritos catastrales con zonificación fiscal propia. No se cruzan espacialmente con los ${fmtEsInt(distritos.length)} distritos municipales de este mapa y se consultan en la pestaña Catastral de Datos.`,
      },
      residuos: {
        total: residualTotal,
        detalle: residualDetalle,
        nota: `En el Anuario GAMLP se preservan ${fmtEsInt(residualTotal)} registros macrodistritales con etiquetas agregadas que no corresponden a un polígono único.`,
      },
      siarhSnap,
      educacion: `El registro educativo 2024 incluye ${fmtEsInt(educacionTabla.length)} unidades educativas (${fmtEsInt(eduActivasMacro)} activas por macrodistrito y ${fmtEsInt(eduEstMacro)} estudiantes). Se georreferencian ${fmtEsInt(escuelasGeoCount)} escuelas con coordenadas validadas en el mapa.`,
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
  for (const sMeta of seriesMetaList.filter((s) => s.esCatastral)) {
    const latestYear = catastralLatestMap.get(sMeta.codigoTabla);
    const rows = (obsByCodigo.get(sMeta.codigoTabla) || []).filter(
      (r) => r.anio === latestYear && r.valor !== null,
    );
    for (const r of rows) {
      catastralRows.push({
        distritoCatastral: r.unidadTerritorial || r.categoriaValor,
        serie: sMeta.titulo,
        codigoTabla: sMeta.codigoTabla,
        anio: r.anio,
        valor: r.valor,
        unidad: r.unidad,
      });
    }
  }
  catastralRows.sort((a, b) => (b.anio - a.anio) || ((b.valor ?? 0) - (a.valor ?? 0)));

  const catalogoTabla = [...catalogoIndex]
    .sort((a, b) => a.capitulo - b.capitulo || (b.filas - a.filas) || a.titulo.localeCompare(b.titulo, 'es'))
    .map((c) => ({
      id: c.id,
      cdrId: c.cdrId,
      codigoTabla: c.codigoTabla,
      capitulo: c.capitulo,
      capituloNombre: c.capituloNombre,
      titulo: c.titulo,
      unidad: c.unidad,
      fuente: c.fuente,
      portalUrl: c.portalUrl,
      tieneDatos: c.tieneDatos,
      anioMin: c.anioMin,
      anioMax: c.anioMax,
      nivelTipo: c.nivelTipo,
      nivelLabel: c.nivelLabel,
      filas: c.filas,
      ganador: c.ganador,
      desafioId: c.desafioId,
    }));

  const datos = {
    anuario: anuarioTabla,
    indicadores: indicadoresTabla,
    territorioMacro: territorioMacroTabla,
    territorioDist: territorioDistTabla,
    aireEstaciones: estacionesAire,
    aireMensual: aireMensualTabla,
    catastral: catastralRows,
    catalogo: catalogoTabla,
    metas: metasIndicadores,
    educacion: educacionTabla,
    fuentes,
    descargas,
  };

  // Build compact search-index.json (minified, includes Metas, 5 Desafíos, 94 Metas, and all 618 Catalog cuadros)
  const searchIndex = [];
  searchIndex.push(
    {
      tipo: 'Vista',
      titulo: 'Resumen',
      subtitulo: 'Panorama municipal de población, servicios, territorio y calidad del aire',
      ambito: 'Municipal',
      ruta: '',
      keywords: 'resumen inicio censo 2024 poblacion aire macrodistritos',
    },
    {
      tipo: 'Vista',
      titulo: 'Metas',
      subtitulo: `Seguimiento de ${fmtEsInt(metasU4sscCount)} indicadores de ciudad sostenible y ${fmtEsInt(metasFichasD5Count)} fichas educativas`,
      ambito: 'Municipal',
      ruta: 'metas/',
      keywords: 'metas u4ssc desafios sostenible educacion brechas',
    },
    {
      tipo: 'Vista',
      titulo: 'Indicadores',
      subtitulo: `${fmtEsInt(catalogoIndex.length)} cuadros del catálogo municipal y series sectoriales de La Paz`,
      ambito: 'Municipal',
      ruta: 'indicadores/',
      keywords: 'indicadores catalogo anuario gamlp salud educacion economia',
    },
    {
      tipo: 'Vista',
      titulo: 'Territorio',
      subtitulo: `Mapa offline de ${fmtEsInt(meta.totales.macrodistritos)} macrodistritos, ${fmtEsInt(meta.totales.distritos)} distritos, aire y escuelas`,
      ambito: 'Municipal',
      ruta: 'territorio/',
      keywords: 'territorio mapa macrodistritos distritos urbano escuelas aire',
    },
    {
      tipo: 'Vista',
      titulo: 'Datos',
      subtitulo: `Tablas ordenables, ${fmtEsInt(meta.totales.fuentesAuditadas)} fuentes y ${fmtEsInt(DOWNLOAD_MANIFEST.length)} descargas CSV`,
      ambito: 'Municipal',
      ruta: 'datos/',
      keywords: 'datos tablas descargas csv fuentes catastral catalogo metas educacion',
    },
  );

  for (const d of desafiosU4ssc) {
    searchIndex.push({
      tipo: 'Desafío',
      titulo: `${d.id} · ${d.tituloCorto}`,
      subtitulo: `${d.titulo} · ${d.conDatos}/${d.totalIndicadores} con datos`,
      ambito: d.tipo,
      ruta: `metas/?desafio=${d.id}`,
      keywords: `desafio ${d.id} ${d.tituloCorto}`,
    });
  }

  for (const m of metasIndicadores) {
    searchIndex.push({
      tipo: 'Meta',
      titulo: `${m.id} · ${m.nombre}`,
      subtitulo: `${m.desafioCorto} · ${m.estadoLabel} · ${m.categoria}`,
      ambito: `Nivel ${m.nivelActual}`,
      ruta: `metas/?desafio=${m.desafio}&q=${encodeURIComponent(m.id)}`,
      keywords: m.id,
    });
  }

  for (const m of macrodistritos) {
    searchIndex.push({
      tipo: 'Macrodistrito',
      titulo: m.nombre,
      subtitulo: `Macrodistrito ${m.tipo.toLowerCase()} · ${m.numDistritos} ${m.numDistritos === 1 ? 'distrito municipal' : 'distritos municipales'} · ${m.superficieHa} ha`,
      ambito: 'Macrodistrito',
      ruta: `territorio/?nivel=macrodistritos&unidad=${m.codigo}`,
      keywords: `macrodistrito ${m.tipo}`,
    });
  }

  for (const d of distritos) {
    searchIndex.push({
      tipo: 'Distrito',
      titulo: d.nombre,
      subtitulo: `Macrodistrito ${d.macrodistritoNombre} · Subalcaldía ${d.subalcaldia}`,
      ambito: 'Distrito municipal',
      ruta: `territorio/?nivel=distritos&unidad=${d.codigo}`,
      keywords: `${d.macrodistritoNombre} ${d.subalcaldia}`,
    });
  }

  for (const s of estacionesAire) {
    searchIndex.push({
      tipo: 'Aire',
      titulo: s.nombre,
      subtitulo: `${s.fuente} · Macrodistrito ${s.macrodistritoNombre} · ${s.observaciones} lecturas ICA`,
      ambito: 'Estación de monitoreo',
      ruta: `territorio/?estacion=${encodeURIComponent(s.codigo)}`,
      keywords: `aire ica estacion`,
    });
  }

  for (const c of catalogoIndex) {
    const isAnuario = c.ganador === 'anuario' || c.ganador === 'solo-anuario';
    const years = c.anioMin && c.anioMax ? `${c.anioMin}–${c.anioMax}` : c.tieneDatos ? 'Con datos' : 'Índice';
    searchIndex.push({
      tipo: isAnuario ? 'Anuario' : 'Catálogo',
      titulo: c.titulo,
      subtitulo: `${c.capituloNombre} · ${years}`,
      ambito: c.nivelLabel,
      ruta: `indicadores/?catalogo=${encodeURIComponent(c.id)}`,
      keywords: [c.codigoTabla, c.cdrId ? `cuadro ${c.cdrId}` : '', c.nivelTipo === 'distrito-catastral' ? 'catastral' : '']
        .filter(Boolean)
        .join(' '),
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
      keywords: f.tema,
    });
  }

  for (const f of fuentes) {
    searchIndex.push({
      tipo: 'Fuente',
      titulo: f.nombre,
      subtitulo: `${f.tema} · ${f.estadoLabel} · ${f.cobertura}`,
      ambito: f.nivelLabel,
      ruta: 'datos/?tab=fuentes',
      keywords: f.tema,
    });
  }

  // Build-time zero-jargon & zero-snake_case self-check BEFORE writing final JSON outputs
  const artifactsToScan = [
    ['meta.json', meta],
    ['resumen.json', resumen],
    ['indicadores.json', indicadores],
    ['territorio.json', territorio],
    ['datos.json', datos],
    ['search-index.json', searchIndex],
    ['metas.json', metasPayload],
    ['catalogo-index.json', catalogoIndex],
  ];

  const violations = [];
  for (const [name, payload] of artifactsToScan) {
    scanObjectForLeaks(payload, name, violations);
  }
  for (let catId = 1; catId <= 9; catId += 1) {
    scanObjectForLeaks(obsByCat.get(catId) || [], `gamlp/cat-${catId}.json`, violations);
  }
  for (const [sliceKey, slicePayload] of catalogoSlices.entries()) {
    scanObjectForLeaks(slicePayload, sliceKey, violations);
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
  writeJson('search-index.json', searchIndex, { compact: true });
  writeJson('metas.json', metasPayload);
  writeJson('catalogo-index.json', catalogoIndex, { compact: true });
  for (const [sliceKey, slicePayload] of catalogoSlices.entries()) {
    writeJson(sliceKey, slicePayload, { compact: true });
  }

  // Final integrity assertion: every tieneDatos entry in catalogo-index.json resolves to an existing file on disk
  for (const c of catalogoIndex) {
    if (!c.tieneDatos) continue;
    const target = path.join(OUT_DIR, c.sliceKey);
    if (!fs.existsSync(target)) {
      throw new Error(`[sync-data] Slice faltante en disco para ${c.id}: ${c.sliceKey}`);
    }
  }

  console.log(
    `[sync-data] OK: ${seriesMetaList.length} series GAMLP, ${catalogoIndex.length} cuadros catálogo ` +
      `(${catalogoConDatosCount} con datos, ${catalogoSlices.size} slices), ${metasIndicadores.length} metas (${desafiosU4ssc.length} desafíos), ` +
      `${educacionTabla.length} escuelas (${escuelasGeoCount} geo), ${federados.length} indicadores federados, ` +
      `${fuentes.length} fuentes, ${DOWNLOAD_MANIFEST.length} CSVs, ${searchIndex.length} entradas de búsqueda (0 filtraciones).`,
  );
}

main();
