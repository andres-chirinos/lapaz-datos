/**
 * Catálogo semántico en español para el explorador editorial de La Paz.
 * Centraliza etiquetas legibles, categorías y métricas para evitar exponer
 * claves internas o términos técnicos en la interfaz pública.
 */

export const NIVEL_TERRITORIAL_LABELS = Object.freeze({
  municipal: 'Municipal',
  macrodistrito: 'Macrodistrito',
  distrito_municipal: 'Distrito municipal',
  distrito_catastral: 'Distrito catastral',
  estacion: 'Estación de monitoreo',
  departamental: 'Contexto departamental',
  nacional: 'Contexto nacional',
});

export const NIVEL_TERRITORIAL_BADGES = Object.freeze({
  municipal: { label: 'Municipal', tone: 'municipal' },
  macrodistrito: { label: 'Macrodistrito', tone: 'macrodistrito' },
  distrito_municipal: { label: 'Distrito', tone: 'distrito' },
  distrito_catastral: { label: 'Catastral', tone: 'catastral' },
  estacion: { label: 'Estación', tone: 'estacion' },
  departamental: { label: 'Contexto departamental', tone: 'departamental' },
  nacional: { label: 'Contexto nacional', tone: 'nacional' },
});

export const ESTADO_FUENTE_LABELS = Object.freeze({
  ingestado: 'Disponible',
  contexto_departamental: 'Contexto departamental',
  solo_catalogo: 'Referencia externa',
});

export const ESTADO_ANIO_LABELS = Object.freeze({
  observado: 'Observado',
  provisional: 'Provisional',
  proyectado: 'Proyectado',
});

export const TIPO_TERRITORIO_LABELS = Object.freeze({
  Urbano: 'Urbano',
  Rural: 'Rural',
});

export const CATEGORIA_ICA_LABELS = Object.freeze({
  Buena: 'Buena (0–50)',
  Regular: 'Regular (51–100)',
  Mala: 'Mala (>100)',
});

export const CATEGORIA_GAMLP = Object.freeze({
  1: { nombre: 'Población, Pobreza y Economía', corta: 'Población' },
  2: { nombre: 'Salud, Nutrición y Deportes', corta: 'Salud' },
  3: { nombre: 'Educación y Alimentación Escolar', corta: 'Educación' },
  4: { nombre: 'Catastro y Administración Territorial', corta: 'Catastro' },
  5: { nombre: 'Infraestructura, Vialidad y Espacio Público', corta: 'Infraestructura' },
  6: { nombre: 'Seguridad Ciudadana y Alumbrado Público', corta: 'Seguridad' },
  7: { nombre: 'Culturas y Turismo', corta: 'Culturas' },
  8: { nombre: 'Calidad del Aire y Monitoreo Ambiental', corta: 'Aire' },
  9: { nombre: 'Gestión de Residuos Sólidos', corta: 'Residuos' },
});

export const PERIODO_LABELS = Object.freeze({
  anual: 'Anual',
  corte_2025: 'Corte 2025',
  corte_2026: 'Corte 2026',
  '2013-2019': 'Periodo 2013–2019',
  '2026-W51': 'Semana 51 (2026)',
});

export const MESES_ES = Object.freeze([
  'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
  'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
]);

export function formatPeriodo(raw) {
  const key = String(raw ?? '').trim();
  if (!key) return 'Sin periodo';
  if (PERIODO_LABELS[key]) return PERIODO_LABELS[key];
  const corteMatch = /^corte_(\d{4})$/i.exec(key);
  if (corteMatch) return `Corte ${corteMatch[1]}`;
  const weekMatch = /^(\d{4})-W(\d{2})$/i.exec(key);
  if (weekMatch) return `Semana ${Number(weekMatch[2])} (${weekMatch[1]})`;
  const ymMatch = /^(\d{4})-(\d{2})$/.exec(key);
  if (ymMatch) {
    const m = Number(ymMatch[2]);
    return m >= 1 && m <= 12 ? `${MESES_ES[m - 1]} ${ymMatch[1]}` : key;
  }
  return key.replace(/_/g, ' ');
}

export function formatNivelTerritorial(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  return NIVEL_TERRITORIAL_LABELS[key] || 'Municipal';
}

export function getScopeBadgeInfo(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  return NIVEL_TERRITORIAL_BADGES[key] || NIVEL_TERRITORIAL_BADGES.municipal;
}

export function formatEstadoFuente(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  return ESTADO_FUENTE_LABELS[key] || 'Disponible';
}

export function formatEstadoAnio(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  return ESTADO_ANIO_LABELS[key] || 'Observado';
}

export const DIMENSION_LABELS = Object.freeze({
  'actividad_economica|sexo': 'Actividad económica y sexo',
  actividades_y_programas_especiales_en_museos: 'Actividades y programas en museos',
  'actividades|detalle': 'Actividades y detalle',
  bibliotecas_municipales: 'Bibliotecas municipales',
  campanas: 'Campañas',
  condicion_de_las_infraestructuras_policiales: 'Condición de infraestructuras policiales',
  'departamento|area': 'Departamento y área',
  descripcion: 'Descripción',
  equipamiento_urbano: 'Equipamiento urbano',
  estado_de_las_estaciones_integrales_y_modulos_policiales: 'Estado de estaciones y módulos policiales',
  estado_nutricional: 'Estado nutricional',
  'grupos_de_edad|sexo': 'Grupos de edad y sexo',
  intervenciones: 'Intervenciones',
  inversion: 'Inversión',
  mes: 'Mes',
  'miradores|ubicacion': 'Miradores y ubicación',
  'muestra|control_de_alimentos_y_bebidas': 'Muestra y control de alimentos',
  museos_municipales: 'Museos municipales',
  nivel: 'Nivel educativo',
  'producto_interno_bruto_a_precios_basicos|actividad_economica|descripcion': 'PIB por actividad económica',
  servicios_basicos_disponibles: 'Servicios básicos disponibles',
  sexo: 'Sexo',
  tipo: 'Tipo',
  tipo_mantenimiento: 'Tipo de mantenimiento',
  tipologia: 'Tipología',
  'tipos|descripcion': 'Tipos y descripción',
  turno: 'Turno escolar',
});

export function formatDimension(raw) {
  const key = String(raw ?? '').trim();
  if (!key) return 'Total';
  if (DIMENSION_LABELS[key]) return DIMENSION_LABELS[key];
  const clean = key.replace(/\|/g, ' · ').replace(/_/g, ' ');
  return clean.charAt(0).toUpperCase() + clean.slice(1);
}

export function formatCategoriaValor(raw) {
  const val = String(raw ?? '').trim();
  if (!val) return 'Total';
  const parts = val
    .split('|')
    .map((p) => p.trim().replace(/_/g, ' '))
    .filter(Boolean);
  const dedup = [];
  for (const p of parts) {
    if (!dedup.some((prev) => prev.toLowerCase() === p.toLowerCase())) {
      dedup.push(p);
    }
  }
  if (dedup.length >= 2 && /^producto interno bruto/i.test(dedup[0])) {
    return dedup[dedup.length - 1];
  }
  return dedup.join(' · ') || 'Total';
}

export const TERRITORIO_METRICS = Object.freeze([
  { id: 'poblacionProyectada', label: 'Población proyectada (GAMLP 2025)', unit: 'hab.', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'superficieHa', label: 'Superficie geodésica (ha)', unit: 'ha', decimals: 1, palette: 'navy', scope: 'ambos' },
  { id: 'empresas', label: 'Empresas formales (SEPREC)', unit: 'empresas', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'robos2025', label: 'Denuncias por robo (2025)', unit: 'casos', decimals: 0, palette: 'terracotta', scope: 'ambos' },
  { id: 'precioM2Usd', label: 'Precio mediano de venta (USD/m²)', unit: 'USD/m²', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'ofertasInmobiliarias', label: 'Ofertas inmobiliarias', unit: 'avisos', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'puntosFinancieros', label: 'Puntos financieros (ASFI)', unit: 'puntos', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'estacionesTeleferico', label: 'Estaciones Mi Teleférico', unit: 'estaciones', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'estacionesCombustible', label: 'Estaciones de servicio (ANH)', unit: 'estaciones', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'oficinasJusticia', label: 'Oficinas de atención y justicia', unit: 'oficinas', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'desayunoEscolar2024', label: 'Estudiantes desayuno escolar (2024)', unit: 'estudiantes', decimals: 0, palette: 'navy', scope: 'macrodistritos' },
  { id: 'luminariasNuevas2024', label: 'Luminarias nuevas instaladas (2024)', unit: 'luminarias', decimals: 0, palette: 'navy', scope: 'macrodistritos' },
  { id: 'estudiantes2024', label: 'Estudiantes inscritos (2024)', unit: 'estudiantes', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'unidadesEducativas', label: 'Unidades educativas (2024)', unit: 'escuelas', decimals: 0, palette: 'navy', scope: 'ambos' },
  { id: 'ueInternetPct', label: 'Unidades con internet (%)', unit: '%', decimals: 1, palette: 'navy', scope: 'ambos' },
  { id: 'ueLaboratorioPct', label: 'Unidades con laboratorio (%)', unit: '%', decimals: 1, palette: 'navy', scope: 'ambos' },
]);

export const TIPO_DESAFIO_LABELS = Object.freeze({
  SMART: 'Inteligente',
  ESTRUCTURAL: 'Estructural',
  SOSTENIBLE: 'Sostenible',
  FICHA_D5: 'Fichas de educación',
});

export const DESAFIOS_U4SSC = Object.freeze({
  D1: {
    id: 'D1',
    slug: 'base-digital',
    tituloCorto: 'Digital',
    titulo: 'La base digital de una ciudad que funciona',
    tipo: 'Inteligente',
    responsable: 'SMCI, por medio de la DICI y la UITD, con la UIIEM',
  },
  D2: {
    id: 'D2',
    slug: 'servicios-urbanos',
    tituloCorto: 'Servicios',
    titulo: 'Servicios urbanos inteligentes para una ciudad que aprende',
    tipo: 'Inteligente',
    responsable: 'Otras secretarías municipales y empresas de servicios (participación planificada para 2027)',
  },
  D3: {
    id: 'D3',
    slug: 'oportunidades-bienestar',
    tituloCorto: 'Bienestar',
    titulo: 'La estructura profunda de una ciudad de oportunidades y bienestar',
    tipo: 'Estructural',
    responsable: 'Otras secretarías municipales y entidades nacionales (participación planificada para 2027)',
  },
  D4: {
    id: 'D4',
    slug: 'sostenibilidad-resiliencia',
    tituloCorto: 'Sostenibilidad',
    titulo: 'Sostenibilidad para una ciudad que respira, se mueve y resiste',
    tipo: 'Sostenible',
    responsable: 'Otras secretarías municipales, empresas de servicios y entidades nacionales (participación planificada para 2027)',
  },
  D5: {
    id: 'D5',
    slug: 'educacion-urbana',
    tituloCorto: 'Educación',
    titulo: 'Educación urbana para una ciudad que aprende',
    tipo: 'Fichas de educación',
    responsable: 'Dirección de Educación y Desarrollo Humano (DEDH), punto focal',
  },
});

export const CAPITULOS_SIT = Object.freeze({
  1: { id: 1, nombre: 'Aspectos generales', corta: 'Generales' },
  2: { id: 2, nombre: 'Información general', corta: 'Información' },
  3: { id: 3, nombre: 'Grandes cifras', corta: 'Cifras' },
  4: { id: 4, nombre: 'Anexos', corta: 'Anexos' },
});

export const NIVELES_PREPARACION = Object.freeze([
  { nivel: 0, nombre: 'Desconocido', revisionHumana: false },
  { nivel: 1, nombre: 'Identificado', revisionHumana: false },
  { nivel: 2, nombre: 'Documentado', revisionHumana: false },
  { nivel: 3, nombre: 'Depurado', revisionHumana: false },
  { nivel: 4, nombre: 'Conectable', revisionHumana: false },
  { nivel: 5, nombre: 'Reutilizable', revisionHumana: false },
  { nivel: 6, nombre: 'Accionable', revisionHumana: true },
  { nivel: 7, nombre: 'Listo para Ciudad Inteligente', revisionHumana: true },
]);

export const ESTADO_COBERTURA_LABELS = Object.freeze({
  con_datos: 'Con datos',
  fuente_candidata: 'Fuente candidata',
  brecha: 'Brecha',
  'con-datos': 'Con datos',
  'fuente-candidata': 'Fuente candidata',
});

export const DIMENSIONES_CALIDAD = Object.freeze([
  { id: 'completitud', nombre: 'Completitud' },
  { id: 'validez', nombre: 'Validez' },
  { id: 'unicidad', nombre: 'Unicidad' },
  { id: 'consistencia', nombre: 'Consistencia' },
  { id: 'territorialidad', nombre: 'Territorialidad' },
  { id: 'documentacion', nombre: 'Documentación' },
  { id: 'trazabilidad', nombre: 'Trazabilidad' },
  { id: 'accesibilidad', nombre: 'Accesibilidad' },
]);

export function formatTipoDesafio(raw) {
  const key = String(raw ?? '').trim().toUpperCase();
  return TIPO_DESAFIO_LABELS[key] || String(raw ?? '').trim() || 'General';
}

export function formatEstadoCobertura(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  return ESTADO_COBERTURA_LABELS[key] || 'Brecha';
}

export function toKebabEstadoCobertura(raw) {
  const key = String(raw ?? '').trim().toLowerCase();
  if (key === 'con_datos' || key === 'con-datos') return 'con-datos';
  if (key === 'fuente_candidata' || key === 'fuente-candidata') return 'fuente-candidata';
  return 'brecha';
}

export function formatNivelPreparacion(nivel) {
  const n = Number(nivel);
  const entry = NIVELES_PREPARACION.find((item) => item.nivel === n);
  return entry ? entry.nombre : 'Desconocido';
}

export const COLUMN_LABELS = Object.freeze({
  codigoTabla: 'Código',
  cdrId: 'Cuadro',
  titulo: 'Serie',
  categoriaNombre: 'Categoría',
  capituloNombre: 'Capítulo',
  fuenteNombre: 'Fuente',
  fuente: 'Fuente',
  nivelLabel: 'Ámbito',
  anioMin: 'Desde',
  anioMax: 'Hasta',
  unidad: 'Unidad',
  filas: 'Registros',
  tema: 'Tema',
  indicador: 'Indicador',
  desagregacion: 'Desagregación',
  anio: 'Año',
  periodoLabel: 'Periodo',
  valor: 'Valor',
  nombre: 'Territorio',
  macrodistritoNombre: 'Macrodistrito',
  subalcaldia: 'Subalcaldía',
  tipo: 'Tipo',
  superficieHa: 'Superficie (ha)',
  poblacionProyectada: 'Población (2025)',
  robos2025: 'Robos (2025)',
  empresas: 'Empresas',
  puntosFinancieros: 'Puntos ASFI',
  precioM2Usd: 'Precio (USD/m²)',
  unidadesEducativas: 'Unidades educativas',
  estudiantes2024: 'Estudiantes (2024)',
  ueInternetPct: 'Internet (%)',
  ueLaboratorioPct: 'Laboratorio (%)',
  estacion: 'Estación',
  mesNombre: 'Mes',
  icaPromedio: 'ICA promedio',
  icaMax: 'ICA máximo',
  diasMedidos: 'Días medidos',
  calidad: 'Calidad',
  distritoCatastral: 'Distrito catastral',
  estadoLabel: 'Estado',
  registros: 'Registros',
  cobertura: 'Cobertura',
  detalle: 'Detalle',
  enlace: 'Enlace',
  desafioCorto: 'Desafío',
  categoria: 'Categoría',
  nivelAntes: 'Antes',
  nivelActual: 'Actual',
  fuenteResumen: 'Respaldo',
  brecha: 'Brecha',
  codigoSie: 'Código SIE',
  propiedad: 'Propiedad',
  zona: 'Zona',
  turno: 'Turno',
  niveles: 'Niveles',
  totalEstudiantes: 'Estudiantes',
  aulas: 'Aulas',
  tieneInternet: 'Internet',
  tieneLaboratorio: 'Laboratorio',
  computadorasFuncionando: 'Equipos activos',
  accesoSillaRuedas: 'Accesibilidad',
  tieneDatos: 'Con serie',
});

export const DOWNLOAD_MANIFEST = Object.freeze([
  {
    id: 'gamlp-catalogo',
    sourceFile: 'gamlp_catalogo.csv',
    downloadFile: 'anuario-gamlp-catalogo.csv',
    titulo: 'Catálogo del Anuario Municipal (GAMLP)',
    descripcion: 'Metadatos de las series oficiales del Anuario Estadístico Municipal.',
    tab: 'anuario',
  },
  {
    id: 'gamlp-observaciones',
    sourceFile: 'gamlp_observaciones.csv',
    downloadFile: 'anuario-gamlp-observaciones.csv',
    titulo: 'Observaciones del Anuario Municipal (GAMLP)',
    descripcion: 'Serie completa normalizada de las tablas oficiales municipales.',
    tab: 'anuario',
  },
  {
    id: 'indicadores-federados',
    sourceFile: 'federado_indicadores.csv',
    downloadFile: 'indicadores-federados.csv',
    titulo: 'Indicadores municipales y sectoriales',
    descripcion: 'Indicadores de censo, salud, economía, seguridad, vivienda y movilidad.',
    tab: 'indicadores',
  },
  {
    id: 'territorio-macrodistritos',
    sourceFile: 'territorio_macrodistritos.csv',
    downloadFile: 'territorio-macrodistritos.csv',
    titulo: 'Indicadores por macrodistrito',
    descripcion: 'Superficie geodésica, población proyectada y actividad por macrodistrito.',
    tab: 'territorio',
  },
  {
    id: 'territorio-distritos',
    sourceFile: 'territorio_distritos.csv',
    downloadFile: 'territorio-distritos.csv',
    titulo: 'Indicadores por distrito municipal',
    descripcion: 'Desagregación territorial por distrito municipal y subalcaldía.',
    tab: 'territorio',
  },
  {
    id: 'calidad-aire-estaciones',
    sourceFile: 'calidad_aire_estaciones.csv',
    downloadFile: 'calidad-aire-estaciones.csv',
    titulo: 'Estaciones de monitoreo de calidad del aire',
    descripcion: 'Ubicación, cobertura temporal y promedios de las estaciones verificadas.',
    tab: 'aire',
  },
  {
    id: 'calidad-aire-mensual',
    sourceFile: 'calidad_aire_mensual.csv',
    downloadFile: 'calidad-aire-mensual.csv',
    titulo: 'Serie mensual de calidad del aire (ICA)',
    descripcion: 'Promedios y máximos mensuales de ICA por estación.',
    tab: 'aire',
  },
  {
    id: 'catalogo-fuentes',
    sourceFile: 'fuentes_catalogo.csv',
    downloadFile: 'catalogo-fuentes.csv',
    titulo: 'Catálogo de fuentes públicas',
    descripcion: 'Registro completo de las fuentes auditadas (disponibles y referencia externa).',
    tab: 'fuentes',
  },
  {
    id: 'catalogo-sit-indice',
    sourceFile: 'catalogo_sit_indice.csv',
    downloadFile: 'catalogo-sit-indice.csv',
    titulo: 'Catálogo unificado municipal (GAMLP)',
    descripcion: 'Índice consolidado de cuadros estadísticos del municipio y el Anuario GAMLP.',
    tab: 'catalogo',
  },
  {
    id: 'catalogo-sit-observaciones',
    sourceFile: 'catalogo_sit_observaciones.csv',
    downloadFile: 'catalogo-sit-observaciones.csv',
    titulo: 'Observaciones del catálogo municipal (GAMLP)',
    descripcion: 'Registros históricos normalizados de los cuadros estadísticos municipales.',
    tab: 'catalogo',
  },
  {
    id: 'dataton-metas-u4ssc',
    sourceFile: 'dataton_metas_u4ssc.csv',
    downloadFile: 'dataton-metas-u4ssc.csv',
    titulo: 'Matriz de metas de ciudad sostenible',
    descripcion: 'Seguimiento de indicadores de ciudad sostenible y fichas de educación por desafío.',
    tab: 'metas',
  },
  {
    id: 'dataton-desafios-scorecard',
    sourceFile: 'dataton_desafios_scorecard.csv',
    downloadFile: 'dataton-desafios-scorecard.csv',
    titulo: 'Evaluación por desafío urbano',
    descripcion: 'Puntajes reproducibles en ocho dimensiones de calidad y nivel de preparación.',
    tab: 'metas',
  },
  {
    id: 'dataton-base-digital',
    sourceFile: 'dataton_base_digital.csv',
    downloadFile: 'dataton-base-digital.csv',
    titulo: 'Base digital y conectividad',
    descripcion: 'Series de telefonía fija, fibra óptica, kioscos, trámites digitales y Censo 2012.',
    tab: 'indicadores',
  },
  {
    id: 'dataton-educacion-urbana',
    sourceFile: 'dataton_educacion_urbana.csv',
    downloadFile: 'dataton-educacion-urbana.csv',
    titulo: 'Educación urbana e infraestructura (2024)',
    descripcion: 'Directorio municipal de unidades educativas, matrícula y equipamiento escolar.',
    tab: 'educacion',
  },
]);
