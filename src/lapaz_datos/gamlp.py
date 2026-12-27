"""GAMLP 60-series Statistical Yearbook extractor and defect-hardened normalizer (F2–F3).

Resolves all 60 canonical series from the GAMLP Open Data API (`sitservicios.lapaz.bo`)
across editions (`dab_anr_id` 4 -> 3 -> 2) by canonical table code, preserving
`datos-abiertos-lapaz` (`anr=2`, `dab_id` 2..61) provenance, applying deterministic
anomaly reconciliation, and emitting tidy UTF-8 observations plus an audit log.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any

import httpx

CATALOG_URL = (
    "https://sitservicios.lapaz.bo/proxy2.jsp"
    "?url=http://gmlpsr00036:8081/dato-abierto/anuario"
)
DOWNLOAD_URL_TEMPLATE = (
    "https://sitservicios.lapaz.bo/proxy2.jsp"
    "?url=http://gmlpsr00036:8081/dato-abierto/download/{dab_id}&494399419"
)

CATALOGO_COLUMNS = [
    "serie_id",
    "codigo_tabla",
    "dab_id_actual",
    "dab_anr_id",
    "dab_id_ref_anr2",
    "titulo",
    "categoria_id",
    "categoria_nombre",
    "fuente_raw",
    "fuente_codigo",
    "fuente_nombre",
    "anio_min",
    "anio_max",
    "nivel_territorial",
    "unidad",
    "filas",
    "url_descarga",
    "notas_calidad",
]

OBSERVACIONES_COLUMNS = [
    "serie_id",
    "codigo_tabla",
    "categoria_id",
    "anio",
    "estado_anio",
    "nivel_territorial",
    "macrodistrito_codigo",
    "macrodistrito_nombre",
    "distrito_codigo",
    "unidad_territorial_raw",
    "dimension",
    "categoria_valor",
    "indicador",
    "valor",
    "valor_raw",
    "unidad",
]

# Canonical 9 thematic categories (datos-abiertos-lapaz/classifications/categorias-tematicas.csv)
CATEGORIAS_TEMATICAS: dict[int, str] = {
    1: "Población, Pobreza y Economía",
    2: "Salud, Nutrición y Deportes",
    3: "Educación y Alimentación Escolar",
    4: "Catastro y Administración Territorial",
    5: "Infraestructura, Vialidad y Espacio Público",
    6: "Seguridad Ciudadana y Alumbrado Público",
    7: "Culturas y Turismo",
    8: "Calidad del Aire y Monitoreo Ambiental",
    9: "Gestión de Residuos Sólidos",
}

# Canonical 16 institutional sources (datos-abiertos-lapaz/classifications/fuentes-institucionales.csv)
FUENTES_INSTITUCIONALES: dict[str, str] = {
    "GAMLP": "Gobierno Autónomo Municipal de La Paz",
    "GAMLP-EMAVIAS": "Empresa Municipal de Asfaltos y Vías",
    "GAMLP-EMAVERDE": "Empresa Municipal de Áreas Verdes, Parques y Forestación",
    "GAMLP-SIREMU": "Sistema de Regulación y Supervisión Municipal",
    "GAMLP-SMCT": "Secretaría Municipal de Culturas y Turismo",
    "GAMLP-SMDE": "Secretaría Municipal de Desarrollo Económico",
    "GAMLP-SMEDS": "Secretaría Municipal de Educación y Desarrollo Social",
    "GAMLP-SMGAER": "Secretaría Municipal de Gestión Ambiental y Energías Renovables",
    "GAMLP-SMGIR": "Secretaría Municipal de Gestión Integral de Riesgos",
    "GAMLP-SMIP": "Secretaría Municipal de Infraestructura Pública",
    "GAMLP-SMMSC": "Secretaría Municipal de Movilidad y Seguridad Ciudadana",
    "GAMLP-SMP": "Secretaría Municipal de Planificación",
    "GAMLP-SMSD": "Secretaría Municipal de Salud y Deportes",
    "GAMLP-SUBALCALDIAS": "Subalcaldías",
    "INE": "Instituto Nacional de Estadística",
    "UDAPE": "Unidad de Análisis de Políticas Sociales y Económicas",
}

# Canonical Macrodistrito lookup (aligned with lapaz:macrodistritos_2020)
MACRODISTRITOS: dict[str, tuple[str, str]] = {
    "cotahuma": ("1", "Cotahuma"),
    "max paredes": ("2", "Max Paredes"),
    "periferica": ("3", "Periférica"),
    "san antonio": ("4", "San Antonio"),
    "sur": ("5", "Sur"),
    "mallasa": ("6", "Mallasa"),
    "centro": ("7", "Centro"),
    "hampaturi": ("8", "Hampaturi"),
    "zongo": ("9", "Zongo"),
}

# Authoritative municipal district -> macrodistrito mapping (sit:distritos2016, Ley 166/2016)
DISTRITO_TO_MACRO: dict[int, tuple[str, str]] = {
    1: ("7", "Centro"),
    2: ("7", "Centro"),
    3: ("1", "Cotahuma"),
    4: ("1", "Cotahuma"),
    5: ("1", "Cotahuma"),
    6: ("1", "Cotahuma"),
    7: ("2", "Max Paredes"),
    8: ("2", "Max Paredes"),
    9: ("2", "Max Paredes"),
    10: ("2", "Max Paredes"),
    11: ("3", "Periférica"),
    12: ("3", "Periférica"),
    13: ("3", "Periférica"),
    14: ("4", "San Antonio"),
    15: ("4", "San Antonio"),
    16: ("4", "San Antonio"),
    17: ("4", "San Antonio"),
    18: ("5", "Sur"),
    19: ("5", "Sur"),
    21: ("5", "Sur"),
    20: ("6", "Mallasa"),
    22: ("8", "Hampaturi"),
    23: ("9", "Zongo"),
}

MACRO_RESIDUALS: set[str] = {
    "otro",
    "varios",
    "varios macrodistritos",
    "sur - mallasa",
}

# Embedded anr=2 reference lineage (datos-abiertos-lapaz/datasets/series-anuario-estadistico.csv)
# Keeps CI self-contained even without a local checkout of datos-abiertos-lapaz.
ANR2_REFERENCE_MAP: dict[str, int] = {
    "2.01.02.csv": 2,
    "2.01.03.csv": 3,
    "2.01.05.csv": 4,
    "2.02.01.csv": 5,
    "2.02.02.csv": 6,
    "2.02.03.csv": 7,
    "2.03.01.csv": 8,
    "2.07.01.csv": 9,
    "2.07.02.csv": 10,
    "3.02.02.01.02.csv": 11,
    "3.02.02.02.06.csv": 12,
    "3.02.02.04.03.csv": 13,
    "3.02.02.04.08.csv": 14,
    "3.02.02.04.10.csv": 15,
    "3.02.02.04.14.csv": 16,
    "3.02.03.01.03.csv": 17,
    "3.02.03.01.07.csv": 18,
    "3.02.03.01.08.csv": 19,
    "3.02.03.01.09.csv": 20,
    "3.02.03.01.10.csv": 21,
    "3.03.01.01.06.csv": 22,
    "3.03.01.01.03.csv": 23,
    "3.03.01.01.02.csv": 24,
    "3.03.01.01.01.csv": 25,
    "3.02.03.03.05.csv": 26,
    "3.02.03.03.04.csv": 27,
    "3.02.03.03.03.csv": 28,
    "3.02.03.03.01.csv": 29,
    "3.03.01.06.33.csv": 30,
    "3.03.01.04.01.csv": 31,
    "3.03.01.01.14.csv": 32,
    "3.03.01.01.13.csv": 33,
    "3.03.01.01.12.csv": 34,
    "3.03.01.01.10.csv": 35,
    "3.03.01.01.09.csv": 36,
    "3.03.01.06.34.csv": 37,
    "3.03.02.01.14.csv": 38,
    "3.03.02.01.08.csv": 39,
    "3.03.02.01.07.csv": 40,
    "3.03.02.01.06.csv": 41,
    "3.04.01.02.01.csv": 42,
    "3.01.01.01.07.csv": 43,
    "3.01.01.03.04.csv": 44,
    "3.01.01.03.01.csv": 45,
    "3.01.01.03.03.csv": 46,
    "3.01.01.03.02.csv": 47,
    "3.01.01.02.03.csv": 48,
    "3.04.03.01.02.csv": 49,
    "3.03.01.03.01.csv": 50,
    "3.04.03.02.08.csv": 51,
    "3.04.03.02.13.csv": 52,
    "3.04.03.02.14.csv": 53,
    "3.04.03.02.07.csv": 54,
    "4.04.csv": 55,
    "3.01.01.02.07.csv": 56,
    "3.01.01.02.06.csv": 57,
    "3.01.01.02.10.csv": 58,
    "3.01.01.02.08.csv": 59,
    "3.01.01.02.09.csv": 60,
    "3.02.02.04.11.csv": 61,
}


def _strip_accents_lower(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    ascii_str = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", ascii_str).strip().lower()


def _normalize_fuente_key(raw: str) -> str:
    cleaned = re.sub(r"\s+", " ", raw.strip())
    cleaned = re.sub(r"^fuente\s*:\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace("–", "-").replace("—", "-")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return _strip_accents_lower(cleaned)


# All 46 empirically verified raw dab_fuente variants (32 anr=2 + 14 anr=3/4)
_RAW_FUENTE_VARIANTS: list[tuple[str, str, bool]] = [
    # --- 32 stripped variants from anr=2 (fuentes-normalizacion.csv) ---
    ("Empresa Municipal de Asfaltos y Vías", "GAMLP-EMAVIAS", False),
    ("Empresa Municipal de Áreas Verdes, Parques y Forestación", "GAMLP-EMAVERDE", False),
    ("Fuente: Sistema de Regulación y Supervisión Municipal", "GAMLP-SIREMU", False),
    ("Sistema de Regulación y Supervisión Municipal", "GAMLP-SIREMU", False),
    ("Instituto Nacional de Estadística", "INE", False),
    (
        "Instituto Nacional de Estadística - Censo Nacional de Población y Vivienda 1992 Y 2001 - Secretaría Municipal de Planificación, Encuesta Municipal ODS 2018",
        "INE+GAMLP-SMP",
        False,
    ),
    (
        "Instituto Nacional de Estadística - Censo Nacional de Población y Vivienda 2001, Secretaría Municipal de Planificación - Encuesta Municipal ODS – 2018",
        "INE+GAMLP-SMP",
        False,
    ),
    (
        "Instituto Nacional de Estadística - UDAPE en base a datos del INE (Encuesta de Presupuestos Familiares 1990, Encuesta de EVI-FIS 1997, Encuesta de Hogares Programa Medición de Condiciones de Vida)",
        "INE+UDAPE",
        False,
    ),
    ("Secretaria Municipal de Planificación", "GAMLP-SMP", False),
    ("Secretaría Municipal de Culturas y Turismo - Dirección de Turismo", "GAMLP-SMCT", False),
    (
        "Secretaría Municipal de Desarrollo Económico - Dirección de Actividades Económicas y Mercados",
        "GAMLP-SMDE",
        False,
    ),
    (
        "Secretaría Municipal de Desarrollo Económico - Dirección de Mercados y Comercio en Vías Públicas - Base de Datos SIGAE",
        "GAMLP-SMDE",
        False,
    ),
    (
        "Secretaría Municipal de Educación y Desarrollo Social - Dirección de Educación",
        "GAMLP-SMEDS",
        False,
    ),
    ("Secretaría Municipal de Gestión Ambiental y Energías Renovables", "GAMLP-SMGAER", False),
    (
        "Secretaría Municipal de Gestión Ambiental y Energías Renovables - Dirección de Prevención y Control Ambiental",
        "GAMLP-SMGAER",
        False,
    ),
    (
        "Secretaría Municipal de Gestión Integral de Riesgos - Laboratorio de Suelos y Materiales",
        "GAMLP-SMGIR",
        False,
    ),
    ("Secretaría Municipal de Infraestructura Pública - Dirección de Mantenimiento", "GAMLP-SMIP", False),
    ("Secretaría Municipal de Infraestructura Pública - Plan Integral de Barrios", "GAMLP-SMIP", False),
    (
        "Secretaría Municipal de Movilidad y Seguridad Ciudadana - Dirección de Seguridad Ciudadana",
        "GAMLP-SMMSC",
        False,
    ),
    (
        "Secretaría Municipal de Planificación  - Dirección de Política Urbana y Territorial - Base de datos SITV2",
        "GAMLP-SMP",
        False,
    ),
    (
        "Secretaría Municipal de Planificación - Dirección de Administración y Control Territorial",
        "GAMLP-SMP",
        False,
    ),
    (
        "Secretaría Municipal de Planificación - Dirección de Análisis y Políticas - Encuesta Municipal ODS 2018",
        "GAMLP-SMP",
        False,
    ),
    (
        "Secretaría Municipal de Planificación - Dirección de Investigación, Información y Estadísticas Municipales",
        "GAMLP-SMP",
        False,
    ),
    (
        "Secretaría Municipal de Planificación - Dirección de Investigación, Información y Estadísticas Municipales - Encuesta Municipal SISMA 2011, 2012, 2014 y 2016",
        "GAMLP-SMP",
        False,
    ),
    (
        "Secretaría Municipal de Planificación - Dirección de Investigación, Información y Estadísticas Municipales - Línea Base Histórica de Inversión Municipal",
        "GAMLP-SMP",
        False,
    ),
    (
        "Secretaría Municipal de Planificación - Dirección de Política Urbana y Territorial",
        "GAMLP-SMP",
        False,
    ),
    (
        "Secretaría Municipal de Planificación - Dirección de Política Urbana y Territorial - Base de datos SIT V2 - SERCAT V2",
        "GAMLP-SMP",
        False,
    ),
    (
        "Secretaría Municipal de Planificación e Instituto Nacional de Estadística - Censo Nacional de Población y Vivienda 1992, 2001",
        "GAMLP-SMP+INE",
        False,
    ),
    (
        "Secretaría Municipal de Salud y Deportes - Laboratorio de Alimentos y Bebidas",
        "GAMLP-SMSD",
        False,
    ),
    ("Secretaría Municipal de Salud y Deportes – Dirección de Deportes", "GAMLP-SMSD", False),
    ("Subalcaldías", "GAMLP-SUBALCALDIAS", False),
    (
        "Unidad de Análisis de Políticas Sociales y Económicas - Instituto Nacional de Estadística",
        "UDAPE+INE",
        False,
    ),
    # --- 14 NEW variants discovered live in anr=3 (1) and anr=4 (13) ---
    (
        "Instituto Nacional de Estadística - Censo Nacional de Población y Vivienda 1992 Y 2001 - Secretaría Municipal de Planificación, Encuesta Municipal 2018 y 2023",
        "INE+GAMLP-SMP",
        True,
    ),
    (
        "Instituto Nacional de Estadística- UDAPE en base a datos del INE (Encuesta de Presupuestos Familiares 1990, Encuesta de EVI-FIS 1997, Encuesta de Hogares Programa Medición de Condiciones de Vida). Encuesta de Presupuestos Familiares 2015-2016",
        "INE+UDAPE",
        True,
    ),
    (
        "Instituto Nacional de Estadística. Censo Nacional de Población y Vivienda 1992 y 2001 - Secretaría Municipal de Planificación. Encuesta Municipal de Hogares 2018 y 2023",
        "INE+GAMLP-SMP",
        True,
    ),
    (
        "Secretaría Municipal de Culturas y Turismo - Dirección de Turismo y Espacios Culturales",
        "GAMLP-SMCT",
        True,
    ),
    ("Secretaría Municipal de Gestión Ambiental", "GAMLP-SMGAER", True),
    (
        "Secretaría Municipal de Gestión Ambiental - Dirección de Prevención y Control Ambiental",
        "GAMLP-SMGAER",
        True,
    ),
    ("Secretaría Municipal de Infraestructura Pública", "GAMLP-SMIP", True),
    (
        "Secretaría Municipal de Movilidad y Seguridad Ciudadana - Dirección de Seguridad Ciudadana - Unidad de Prevención Situacional",
        "GAMLP-SMMSC",
        True,
    ),
    ("Secretaría Municipal de Planificación - Autoridad Catastral Municipal", "GAMLP-SMP", True),
    (
        "Secretaría Municipal de Planificación - Dirección de Desarrollo y Administración Territorial",
        "GAMLP-SMP",
        True,
    ),
    (
        "Secretaría Municipal de Planificación - Dirección de Investigación, Información y Estadísticas Municipales - Encuesta Municipal ODS 2018",
        "GAMLP-SMP",
        True,
    ),
    (
        "Secretaría Municipal de Planificación - Instituto Nacional de Estadística. Censo Nacional de Población y Vivienda 1992, 2001",
        "GAMLP-SMP+INE",
        True,
    ),
    (
        "Secretaría Municipal de Resiliencia y Gestión de Vulnerabilidades - Laboratorio de Suelos y Materiales",
        "GAMLP-SMGIR",
        True,
    ),
    (
        "Unidad de Análisis de Políticas Sociales y Económicas con base en información del Instituto Nacional de Estadística",
        "UDAPE+INE",
        True,
    ),
]

FUENTE_EXACT_MAP: dict[str, tuple[str, bool]] = {
    _normalize_fuente_key(raw): (code, is_new)
    for raw, code, is_new in _RAW_FUENTE_VARIANTS
}

_FUENTE_REGEX_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"asfaltos\s+y\s+vias|emavias"), "GAMLP-EMAVIAS"),
    (re.compile(r"areas\s+verdes|emaverde"), "GAMLP-EMAVERDE"),
    (re.compile(r"regulacion\s+y\s+supervision|siremu"), "GAMLP-SIREMU"),
    (re.compile(r"culturas\s+y\s+turismo"), "GAMLP-SMCT"),
    (re.compile(r"desarrollo\s+economico"), "GAMLP-SMDE"),
    (re.compile(r"educacion\s+y\s+desarrollo\s+social"), "GAMLP-SMEDS"),
    (re.compile(r"gestion\s+ambiental"), "GAMLP-SMGAER"),
    (re.compile(r"gestion\s+integral\s+de\s+riesgos|resiliencia\s+y\s+gestion\s+de\s+vulnerabilidades"), "GAMLP-SMGIR"),
    (re.compile(r"infraestructura\s+publica"), "GAMLP-SMIP"),
    (re.compile(r"movilidad\s+y\s+seguridad"), "GAMLP-SMMSC"),
    (re.compile(r"secretaria\s+municipal\s+de\s+planificacion"), "GAMLP-SMP"),
    (re.compile(r"salud\s+y\s+deportes"), "GAMLP-SMSD"),
    (re.compile(r"subalcaldias"), "GAMLP-SUBALCALDIAS"),
    (re.compile(r"unidad\s+de\s+analisis\s+de\s+politicas\s+sociales|udape"), "UDAPE"),
    (re.compile(r"instituto\s+nacional\s+de\s+estadistica|\bine\b"), "INE"),
]


def normalize_fuente(raw: str) -> tuple[str, str, str]:
    """Map raw `dab_fuente` to `(fuente_codigo, fuente_nombre, match_mode)`.

    `match_mode` is one of `"exact_anr2"`, `"exact_anr34"`, or `"regex_fallback"`.
    """
    key = _normalize_fuente_key(raw)
    if key in FUENTE_EXACT_MAP:
        code, is_new = FUENTE_EXACT_MAP[key]
        mode = "exact_anr34" if is_new else "exact_anr2"
    else:
        hits: list[tuple[int, str]] = []
        for pattern, code_candidate in _FUENTE_REGEX_RULES:
            m = pattern.search(key)
            if m:
                hits.append((m.start(), code_candidate))
        hits.sort(key=lambda item: item[0])
        deduped: list[str] = []
        for _, c in hits:
            if c not in deduped:
                deduped.append(c)
        code = "+".join(deduped) if deduped else "GAMLP"
        mode = "regex_fallback"

    names = [FUENTES_INSTITUCIONALES[part] for part in code.split("+")]
    return code, " / ".join(names), mode


@dataclass(frozen=True)
class SeriesSpec:
    """Canonical metadata & normalization configuration per GAMLP table code."""

    nivel_territorial: str
    unidad: str
    indicador: str
    header_override: bool = False


# Complete 60-series canonical registry keyed by canonical codigo_tabla
SERIES_SPECS: dict[str, SeriesSpec] = {
    "2.01.02.csv": SeriesSpec("municipal", "personas", "Población por sexo y grupos de edad"),
    "2.01.03.csv": SeriesSpec("distrito_municipal", "personas", "Población por macrodistrito y distrito"),
    "2.01.05.csv": SeriesSpec(
        "distrito_municipal",
        "%",
        "Tasa de dependencia demográfica",
        header_override=True,
    ),
    "2.02.01.csv": SeriesSpec("municipal", "Bs/persona/mes", "Líneas de pobreza y pobreza extrema"),
    "2.02.02.csv": SeriesSpec("departamental", "mixta", "Perfil de pobreza por departamento y área"),
    "2.02.03.csv": SeriesSpec("distrito_municipal", "%", "Población según necesidades básicas insatisfechas"),
    "2.03.01.csv": SeriesSpec("macrodistrito", "%", "Ocupación principal de la población"),
    "2.07.01.csv": SeriesSpec("departamental", "miles de Bs (1990)", "Producto Interno Bruto a precios constantes"),
    "2.07.02.csv": SeriesSpec("departamental", "miles de Bs", "Producto Interno Bruto a precios corrientes"),
    "3.02.02.01.02.csv": SeriesSpec("distrito_municipal", "personas", "Vendedores de mercados registrados"),
    "3.02.02.02.06.csv": SeriesSpec("distrito_municipal", "personas", "Gremiales en vía pública"),
    "3.02.02.04.03.csv": SeriesSpec("macrodistrito", "estudiantes", "Estudiantes efectivos con desayuno escolar"),
    "3.02.02.04.08.csv": SeriesSpec(
        "macrodistrito", "unidades educativas", "Unidades educativas con desayuno escolar por turno"
    ),
    "3.02.02.04.10.csv": SeriesSpec(
        "macrodistrito", "unidades educativas", "Unidades educativas con desayuno escolar por nivel"
    ),
    "3.02.02.04.14.csv": SeriesSpec("macrodistrito", "%", "Percepción sobre utilidad del desayuno escolar"),
    "3.02.03.01.03.csv": SeriesSpec("macrodistrito", "módulos", "Refacción y mantenimiento de módulos policiales"),
    "3.02.03.01.07.csv": SeriesSpec("distrito_municipal", "personas", "Personal policial en estaciones y módulos"),
    "3.02.03.01.08.csv": SeriesSpec("macrodistrito", "infraestructuras", "Condición de infraestructuras policiales"),
    "3.02.03.01.09.csv": SeriesSpec("macrodistrito", "módulos", "Estado de funcionamiento de módulos policiales"),
    "3.02.03.01.10.csv": SeriesSpec("macrodistrito", "conexiones", "Servicios básicos en módulos policiales"),
    "3.03.01.01.06.csv": SeriesSpec(
        "distrito_catastral", "inmuebles", "Inmuebles municipales registrados", header_override=True
    ),
    "3.03.01.01.03.csv": SeriesSpec(
        "distrito_catastral", "predios", "Predios registrados", header_override=True
    ),
    "3.03.01.01.02.csv": SeriesSpec(
        "distrito_catastral", "trámites", "Trámites de certificación catastral de propiedad horizontal"
    ),
    "3.03.01.01.01.csv": SeriesSpec("distrito_catastral", "certificaciones", "Certificaciones catastrales emitidas"),
    "3.02.03.03.05.csv": SeriesSpec("macrodistrito", "puntos", "Puntos nuevos habilitados para luminarias"),
    "3.02.03.03.04.csv": SeriesSpec("macrodistrito", "luminarias", "Luminarias reacondicionadas e instaladas"),
    "3.02.03.03.03.csv": SeriesSpec("macrodistrito", "luminarias", "Mantenimiento de luminarias"),
    "3.02.03.03.01.csv": SeriesSpec("macrodistrito", "luminarias", "Instalación de nuevas luminarias"),
    "3.03.01.06.33.csv": SeriesSpec("macrodistrito", "muestras", "Muestras procesadas por laboratorio de suelos"),
    "3.03.01.04.01.csv": SeriesSpec("macrodistrito", "áreas", "Áreas intervenidas por el Plan Integral de Barrios"),
    "3.03.01.01.14.csv": SeriesSpec("macrodistrito", "trámites", "Regularización de trazos viales aprobados"),
    "3.03.01.01.13.csv": SeriesSpec("macrodistrito", "planos", "Planos de división y partición aprobados"),
    "3.03.01.01.12.csv": SeriesSpec("macrodistrito", "aprobaciones", "Remodelaciones aprobadas"),
    "3.03.01.01.10.csv": SeriesSpec("macrodistrito", "planos", "Aprobación de planos as built"),
    "3.03.01.01.09.csv": SeriesSpec("macrodistrito", "permisos", "Aprobación de permisos de construcción"),
    "3.03.01.06.34.csv": SeriesSpec(
        "macrodistrito", "inspecciones y muestras", "Control de alimentos y bebidas"
    ),
    "3.03.02.01.14.csv": SeriesSpec("macrodistrito", "vías", "Vías empedradas"),
    "3.03.02.01.08.csv": SeriesSpec("macrodistrito", "m²", "Superficie de recapeos ejecutados"),
    "3.03.02.01.07.csv": SeriesSpec("macrodistrito", "m²", "Superficie de bacheos y recapeos"),
    "3.03.02.01.06.csv": SeriesSpec(
        "macrodistrito",
        "m²",
        "Superficie de asfaltos y bacheos ejecutados",
        header_override=True,
    ),
    "3.04.01.02.01.csv": SeriesSpec(
        "municipal", "actividades / personas", "Programa deporte recreativo"
    ),
    "3.01.01.01.07.csv": SeriesSpec(
        "municipal", "campañas", "Campañas de concientización en gestión de residuos"
    ),
    "3.01.01.03.04.csv": SeriesSpec("estacion", "µg/m³", "Concentración de PM10 en campañas de San Juan"),
    "3.01.01.03.01.csv": SeriesSpec(
        "estacion",
        "µgO3/m³",
        "Concentración promedio anual de ozono troposférico (O3)",
        header_override=True,
    ),
    "3.01.01.03.03.csv": SeriesSpec("estacion", "µg/m³", "Concentración promedio anual de PM10"),
    "3.01.01.03.02.csv": SeriesSpec(
        "estacion", "µgNO2/m³", "Concentración promedio anual de dióxido de nitrógeno (NO2)"
    ),
    "3.01.01.02.03.csv": SeriesSpec("municipal", "equipos", "Equipamiento urbano nuevo para residuos sólidos"),
    "3.04.03.01.02.csv": SeriesSpec("municipal", "Bs", "Inversión programada y ejecutada en museos municipales"),
    "3.03.01.03.01.csv": SeriesSpec(
        "municipal", "equipamientos", "Nuevos equipamientos recreativos y ornamentales EMAVERDE"
    ),
    "3.04.03.02.08.csv": SeriesSpec("municipal", "participantes", "Participantes en programas especiales de museos"),
    "3.04.03.02.13.csv": SeriesSpec("municipal", "personas", "Asistencia a bibliotecas municipales"),
    "3.04.03.02.14.csv": SeriesSpec("municipal", "personas", "Consultas bibliográficas en bibliotecas municipales"),
    "3.04.03.02.07.csv": SeriesSpec("municipal", "visitas", "Visitas al espacio interactivo y museos municipales"),
    "4.04.csv": SeriesSpec("macrodistrito", "miradores", "Principales miradores turísticos del municipio"),
    "3.01.01.02.07.csv": SeriesSpec("municipal", "toneladas", "Recolección y transporte de residuos de poda"),
    "3.01.01.02.06.csv": SeriesSpec("municipal", "toneladas", "Recolección y transporte de residuos patógenos"),
    "3.01.01.02.10.csv": SeriesSpec(
        "macrodistrito", "kg", "Residuos reciclables recuperados de unidades educativas"
    ),
    "3.01.01.02.08.csv": SeriesSpec("municipal", "toneladas", "Residuos sólidos transportados a rellenos sanitarios"),
    "3.01.01.02.09.csv": SeriesSpec(
        "municipal", "toneladas", "Residuos transportados al relleno sanitario por particulares"
    ),
    "3.02.02.04.11.csv": SeriesSpec(
        "municipal", "%", "Seguimiento al estado nutricional de niños y adolescentes"
    ),
}

# Wide-table column metadata for 2.02.02.csv (7 numeric indicator columns)
WIDE_2_02_02_COLUMNS: list[tuple[re.Pattern[str], str, str]] = [
    (re.compile(r"poblacion\s+total|n[°ºo]\s*de\s+personas|personas\s*\(en\s+miles\)"), "Población estimada", "miles de personas"),
    (re.compile(r"%\s*de\s+personas|porcentaje.*personas"), "Porcentaje de población", "%"),
    (re.compile(r"incidencia.*pobreza\s+moderada|pobreza\s+moderada"), "Incidencia de pobreza moderada", "%"),
    (re.compile(r"incidencia.*pobreza\s+extrema|pobreza\s+extrema"), "Incidencia de pobreza extrema", "%"),
    (re.compile(r"brecha"), "Brecha de pobreza", "%"),
    (re.compile(r"severidad"), "Severidad de pobreza", "%"),
    (re.compile(r"gini"), "Índice de Gini", "índice"),
    (re.compile(r"ingreso\s+per"), "Ingreso per cápita del hogar", "Bs"),
]

MISSING_TOKENS: set[str] = {
    "",
    "-",
    "--",
    "—",
    "–",
    "−",
    "n.d.",
    "n.d",
    "n/d",
    "n.a.",
    "n.a",
    "n/a",
    "n.r.",
    "n.r",
    "s/d",
    "s.d.",
}

_THOUSANDS_RE = re.compile(r"^-?[1-9]\d{0,2}(\.\d{3})+(,\d+)?$")
_ALT_THOUSANDS_RE = re.compile(r"^-?[1-9]\d{3,}\.\d{3}(,\d+)?$")
_SPACE_THOUSANDS_RE = re.compile(r"^-?[1-9]\d{0,2}(?: \d{3})+(,\d+)?$")
_PLAIN_INT_OR_COMMA_RE = re.compile(r"^-?\d+(,\d+)?$")
_DOT_DECIMAL_RE = re.compile(r"^-?(?:0|[1-9]\d*)\.\d+$")
_YEAR_RE = re.compile(r"^((?:19|20)\d{2})(?:\s*\(([^)]+)\))?$")


def canonical_table_code(dab_nombre_archivo: str) -> str:
    """Strip leading numeric timestamp prefix (e.g. `1744834843899_2.01.05.csv` -> `2.01.05.csv`)."""
    return re.sub(r"^\d+_", "", dab_nombre_archivo.strip())


def make_serie_id(codigo_tabla: str) -> str:
    """Deterministic ASCII-safe series identifier across all Anuario editions."""
    return "gamlp_" + codigo_tabla.removesuffix(".csv").replace(".", "_")


def decode_gamlp_bytes(raw_bytes: bytes) -> tuple[str, str]:
    """Decode raw CSV bytes via `utf-8-sig` -> `cp1252` -> `latin-1` fallback.

    Returns `(decoded_text, detected_encoding)` where `detected_encoding` is
    one of `"utf-8-bom"`, `"utf-8"`, `"cp1252"`, or `"latin-1"`.
    """
    has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
    try:
        text = raw_bytes.decode("utf-8-sig")
        return text, ("utf-8-bom" if has_bom else "utf-8")
    except UnicodeDecodeError:
        payload = raw_bytes[3:] if has_bom else raw_bytes
        try:
            text = payload.decode("cp1252")
            return text, "cp1252"
        except UnicodeDecodeError:
            text = payload.decode("latin-1")
            return text, "latin-1"


def parse_spanish_number(raw: str) -> tuple[float | None, str]:
    """Parse Spanish-formatted numbers (`.`/NBSP thousands, `,` decimal, `%` suffix, negatives/accounting parens, missing tokens).

    Returns `(value, status)` where `status` is `"ok"`, `"missing"`, or `"dot_decimal_fallback"`.
    Raises `ValueError` on genuinely unparseable strings (zero silent drops).
    """
    s = raw.replace("\xa0", " ").replace("\u202f", " ").replace("\u2009", " ").strip()
    if s.lower() in MISSING_TOKENS:
        return None, "missing"

    cleaned = s.rstrip("%").strip()
    if cleaned.lower() in MISSING_TOKENS:
        return None, "missing"

    # Accounting negative notation: `(123,4)` -> `-123,4`
    if cleaned.startswith("(") and cleaned.endswith(")") and len(cleaned) > 2:
        inner = cleaned[1:-1].strip().rstrip("%").strip()
        if inner and not inner.startswith(("+", "-", "−", "–", "—")):
            cleaned = "-" + inner

    # Normalize Unicode minus / en-dash / em-dash prefix and optional leading '+'
    if cleaned.startswith(("−", "–", "—")):
        cleaned = "-" + cleaned[1:].lstrip()
    elif cleaned.startswith("+"):
        cleaned = cleaned[1:].lstrip()

    if _THOUSANDS_RE.match(cleaned) or _ALT_THOUSANDS_RE.match(cleaned):
        normalized = cleaned.replace(".", "").replace(",", ".")
        return float(normalized), "ok"
    if _SPACE_THOUSANDS_RE.match(cleaned):
        normalized = cleaned.replace(" ", "").replace(",", ".")
        return float(normalized), "ok"
    if _PLAIN_INT_OR_COMMA_RE.match(cleaned):
        normalized = cleaned.replace(",", ".")
        return float(normalized), "ok"
    if _DOT_DECIMAL_RE.match(cleaned):
        return float(cleaned), "dot_decimal_fallback"

    raise ValueError(f"Unparseable Spanish numeric token: {raw!r}")


def parse_year(raw: str) -> tuple[int, str, bool]:
    """Parse GAMLP year strings, handling `20101` typo and `(p)`/`(pry)`/`(1)` annotations.

    Returns `(anio, estado_anio, was_repaired)`.
    """
    s = re.sub(r"\s+", " ", raw.strip())
    if s == "20101":
        return 2010, "observado", True

    m = _YEAR_RE.match(s)
    if not m:
        raise ValueError(f"Unparseable year token: {raw!r}")

    anio = int(m.group(1))
    annot = (m.group(2) or "").strip().lower()
    if not annot:
        estado = "observado"
    elif annot == "pry":
        estado = "proyectado"
    elif annot == "p":
        estado = "provisional"
    elif annot == "1":
        estado = "nota_1"
    else:
        estado = f"nota_{annot}"
    return anio, estado, False


def resolve_catalog_editions(
    records: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Resolve 60 canonical series choosing highest `dab_anr_id` (`4 -> 3 -> 2`) per `codigo_tabla`."""
    active = [r for r in records if str(r.get("dab_estado", "")).strip().upper() == "A"]
    editions_discovered: Counter[str] = Counter()
    by_code: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for rec in active:
        anr_id = int(rec["dab_anr_id"])
        editions_discovered[str(anr_id)] += 1
        code = canonical_table_code(str(rec["dab_nombre_archivo"]))
        by_code[code].append(rec)

    resolved: list[dict[str, Any]] = []
    edition_resolution: Counter[str] = Counter()
    fallback_series: list[dict[str, Any]] = []

    max_anr = max((int(k) for k in editions_discovered), default=4)

    for code, items in by_code.items():
        items_sorted = sorted(items, key=lambda r: (int(r["dab_anr_id"]), int(r["dab_id"])), reverse=True)
        chosen = dict(items_sorted[0])
        chosen_anr = int(chosen["dab_anr_id"])
        edition_resolution[str(chosen_anr)] += 1

        anr2_matches = [r for r in items if int(r["dab_anr_id"]) == 2]
        dab_id_ref_anr2 = int(anr2_matches[0]["dab_id"]) if anr2_matches else ANR2_REFERENCE_MAP.get(code, 0)

        chosen["codigo_tabla"] = code
        chosen["dab_id_ref_anr2"] = dab_id_ref_anr2
        resolved.append(chosen)

        if chosen_anr < max_anr:
            fallback_series.append(
                {
                    "codigo_tabla": code,
                    "resolved_anr": chosen_anr,
                    "dab_id": int(chosen["dab_id"]),
                    "reason": f"absent_in_anr{max_anr}",
                }
            )

    resolved.sort(key=lambda r: (int(r["dab_id_ref_anr2"]), r["codigo_tabla"]))

    meta = {
        "editions_discovered": dict(sorted(editions_discovered.items())),
        "resolved_series_count": len(resolved),
        "edition_resolution": dict(sorted(edition_resolution.items(), reverse=True)),
        "fallback_series": sorted(fallback_series, key=lambda x: x["codigo_tabla"]),
    }
    return resolved, meta


def _clean_header(header: str) -> str:
    return re.sub(r"\s+", " ", header.strip())


def _norm_dim_name(header: str) -> str:
    clean = _strip_accents_lower(_clean_header(header))
    clean = re.sub(r"[^a-z0-9]+", "_", clean).strip("_")
    return clean


def _clean_cell_text(val: str) -> tuple[str, bool]:
    cleaned = re.sub(r"\s+", " ", val.strip())
    if "Macrodsitrito" in cleaned:
        return cleaned.replace("Macrodsitrito", "Macrodistrito"), True
    if "macrodsitrito" in cleaned:
        return cleaned.replace("macrodsitrito", "macrodistrito"), True
    return cleaned, False


def _match_wide_2_02_02(header: str) -> tuple[str, str]:
    key = _strip_accents_lower(header)
    for pattern, label, unit in WIDE_2_02_02_COLUMNS:
        if pattern.search(key):
            return label, unit
    return _clean_header(header), "valor"


def _parse_district_number(raw: str) -> int:
    m = re.search(r"\d+", raw.strip())
    if not m:
        raise ValueError(f"Could not extract district number from {raw!r}")
    d = int(m.group())
    if not (1 <= d <= 23):
        raise ValueError(f"Municipal district out of bounds (1..23): {d} from {raw!r}")
    return d


def parse_series_csv(
    codigo_tabla: str,
    dab_id: int,
    dab_anr_id: int,
    dab_dac_id: int,
    raw_bytes: bytes,
    recon: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Decode and normalize a single GAMLP CSV into tidy observation dicts."""
    spec = SERIES_SPECS[codigo_tabla]
    serie_id = make_serie_id(codigo_tabla)

    effective_cat = 9 if codigo_tabla == "3.01.01.02.08.csv" else int(dab_dac_id)
    text, encoding = decode_gamlp_bytes(raw_bytes)
    head_lower = text.lstrip()[:64].lower()
    if head_lower.startswith(("<!doctype", "<html", "<?xml")):
        raise ValueError(
            f"HTML/XML error payload returned instead of CSV for {codigo_tabla} (dab_id={dab_id})"
        )

    recon["encoding_counts"][encoding] = recon["encoding_counts"].get(encoding, 0) + 1
    if encoding == "cp1252":
        recon["cp1252_files"].append({"codigo_tabla": codigo_tabla, "dab_id": dab_id})

    reader = csv.reader(io.StringIO(text), delimiter=";")
    rows_raw = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows_raw:
        raise ValueError(f"Empty CSV for {codigo_tabla} (dab_id={dab_id})")

    headers = [_clean_header(h) for h in rows_raw[0]]
    headers_norm = [_strip_accents_lower(h) for h in headers]
    data_rows = rows_raw[1:]
    recon["raw_rows_read"] += len(data_rows)

    observations: list[dict[str, Any]] = []
    macro_dist_mismatches = 0
    cell_typos_count = 0
    subtotals_removed = 0
    year_typos_count = 0
    years_seen: set[int] = set()

    # Record header/unit overrides when raw header differs from canonical indicator/unit
    if spec.header_override and headers:
        raw_val_header = headers[-1]
        if codigo_tabla in {"2.01.05.csv", "3.03.02.01.06.csv", "3.01.01.03.01.csv"} or (
            codigo_tabla in {"3.03.01.01.06.csv", "3.03.01.01.03.csv"}
            and "certific" in _strip_accents_lower(raw_val_header)
        ):
            recon["header_and_unit_overrides"].append(
                {
                    "codigo_tabla": codigo_tabla,
                    "dab_id": dab_id,
                    "raw_header": raw_val_header,
                    "canonical_indicador": spec.indicador,
                    "canonical_unidad": spec.unidad,
                }
            )

    # Special case 1: 4.04.csv (Miradores turísticos — point inventory without AÑO or numeric column)
    if codigo_tabla == "4.04.csv":
        macro_idx = next(
            (i for i, h in enumerate(headers_norm) if "macrodistr" in h),
            None,
        )
        if len(headers) < 2 or macro_idx is None:
            raise ValueError(
                f"Malformed CSV header for {codigo_tabla} (dab_id={dab_id}): expected >=2 columns with macrodistrito, got {headers!r}"
            )
        if not data_rows:
            raise ValueError(f"Empty data rows for {codigo_tabla} (dab_id={dab_id})")
        for row in data_rows:
            if len(row) < len(headers):
                row = row + [""] * (len(headers) - len(row))
            raw_macro = row[macro_idx].strip() if macro_idx is not None else ""
            macro_key = _strip_accents_lower(raw_macro)
            if macro_key in MACRODISTRITOS:
                cod_m, nom_m = MACRODISTRITOS[macro_key]
            else:
                cod_m, nom_m = "", ""
                if raw_macro:
                    recon["residual_macrodistrito_rows"][raw_macro] = (
                        recon["residual_macrodistrito_rows"].get(raw_macro, 0) + 1
                    )

            dims: list[str] = []
            vals: list[str] = []
            for idx, h in enumerate(headers):
                if idx == macro_idx or headers_norm[idx] in {"id", "nro"}:
                    continue
                cleaned_val, had_typo = _clean_cell_text(row[idx])
                if had_typo:
                    cell_typos_count += 1
                dims.append(_norm_dim_name(h))
                vals.append(cleaned_val)

            years_seen.add(2024)
            observations.append(
                {
                    "serie_id": serie_id,
                    "codigo_tabla": codigo_tabla,
                    "categoria_id": effective_cat,
                    "anio": 2024,
                    "estado_anio": "provisional",
                    "nivel_territorial": "macrodistrito",
                    "macrodistrito_codigo": cod_m,
                    "macrodistrito_nombre": nom_m,
                    "distrito_codigo": "",
                    "unidad_territorial_raw": raw_macro or "Municipio de La Paz",
                    "dimension": "|".join(dims),
                    "categoria_valor": "|".join(vals),
                    "indicador": spec.indicador,
                    "valor": 1.0,
                    "valor_raw": "1",
                    "unidad": spec.unidad,
                }
            )

        recon["tidy_rows_emitted"] += len(observations)
        return observations, {
            "anio_min": min(years_seen),
            "anio_max": max(years_seen),
            "filas": len(observations),
            "encoding": encoding,
        }

    # Locate year column
    year_idx = next(
        (i for i, h in enumerate(headers_norm) if h in {"ano", "anio", "gestion"}),
        0,
    )

    # Special case 2: 2.02.02.csv (Wide multi-indicator table: 7 numeric columns)
    if codigo_tabla == "2.02.02.csv":
        depto_idx = next((i for i, h in enumerate(headers_norm) if "depart" in h), 1)
        area_idx = next((i for i, h in enumerate(headers_norm) if "area" in h), 2)
        id_indices = {i for i, h in enumerate(headers_norm) if h in {"id", "nro"}}
        non_val_indices = {year_idx, depto_idx, area_idx} | id_indices
        val_indices = [i for i in range(len(headers)) if i not in non_val_indices]

        for row in data_rows:
            if len(row) < len(headers):
                row = row + [""] * (len(headers) - len(row))
            anio, estado_anio, yr_repaired = parse_year(row[year_idx])
            if yr_repaired:
                year_typos_count += 1
            years_seen.add(anio)
            depto = re.sub(r"\s+", " ", row[depto_idx].strip())
            area = re.sub(r"\s+", " ", row[area_idx].strip())
            ut_raw = f"{depto} - {area}"

            for v_idx in val_indices:
                ind_label, ind_unit = _match_wide_2_02_02(headers[v_idx])
                v_raw = row[v_idx].strip()
                val_num, status = parse_spanish_number(v_raw)
                if status == "missing":
                    recon["missing_value_tokens_nullified"]["total"] += 1
                    tok = v_raw if v_raw else "<empty>"
                    recon["missing_value_tokens_nullified"]["by_token"][tok] = (
                        recon["missing_value_tokens_nullified"]["by_token"].get(tok, 0) + 1
                    )
                observations.append(
                    {
                        "serie_id": serie_id,
                        "codigo_tabla": codigo_tabla,
                        "categoria_id": effective_cat,
                        "anio": anio,
                        "estado_anio": estado_anio,
                        "nivel_territorial": "departamental",
                        "macrodistrito_codigo": "",
                        "macrodistrito_nombre": "",
                        "distrito_codigo": "",
                        "unidad_territorial_raw": ut_raw,
                        "dimension": "departamento|area",
                        "categoria_valor": f"{depto}|{area}",
                        "indicador": ind_label,
                        "valor": val_num,
                        "valor_raw": v_raw,
                        "unidad": ind_unit,
                    }
                )

        recon["tidy_rows_emitted"] += len(observations)
        return observations, {
            "anio_min": min(years_seen),
            "anio_max": max(years_seen),
            "filas": len(observations),
            "encoding": encoding,
        }

    # Standard tidy extraction (remaining 58 series: last column is numeric value)
    val_idx = len(headers) - 1

    macro_idx = next(
        (i for i, h in enumerate(headers_norm) if i != val_idx and "macrodistr" in h),
        None,
    )
    dist_idx = next(
        (
            i
            for i, h in enumerate(headers_norm)
            if i != val_idx and ("distrito" in h and "macrodistr" not in h)
        ),
        None,
    )
    codigo_est_idx = next(
        (
            i
            for i, h in enumerate(headers_norm)
            if i != val_idx and (h in {"codigo", "cod", "sigla"} or ("codigo" in h and "estacion" in h))
        ),
        None,
    )
    estacion_idx = next(
        (
            i
            for i, h in enumerate(headers_norm)
            if i != val_idx and i != codigo_est_idx and "estacion" in h
        ),
        None,
    )
    nivel_idx = next(
        (i for i, h in enumerate(headers_norm) if i != val_idx and h in {"nivel", "area", "ambito"}),
        None,
    )

    id_indices = {i for i, h in enumerate(headers_norm) if h in {"id", "nro"}}
    territorial_indices: set[int] = {year_idx, val_idx} | id_indices
    if spec.nivel_territorial == "distrito_catastral" and dist_idx is not None:
        territorial_indices.add(dist_idx)
    elif spec.nivel_territorial == "distrito_municipal":
        if macro_idx is not None:
            territorial_indices.add(macro_idx)
        if dist_idx is not None:
            territorial_indices.add(dist_idx)
    elif spec.nivel_territorial == "macrodistrito" and macro_idx is not None:
        territorial_indices.add(macro_idx)
    elif spec.nivel_territorial == "estacion":
        if estacion_idx is not None:
            territorial_indices.add(estacion_idx)
        if codigo_est_idx is not None:
            territorial_indices.add(codigo_est_idx)
        if dist_idx is not None:
            territorial_indices.add(dist_idx)
    elif codigo_tabla == "2.02.01.csv" and nivel_idx is not None:
        territorial_indices.add(nivel_idx)

    dim_indices = [i for i in range(len(headers)) if i not in territorial_indices]

    for row in data_rows:
        if len(row) < len(headers):
            row = row + [""] * (len(headers) - len(row))

        # Defensive subtotal dedup for 3.04.03.02.14.csv (anr=2 dab_id=53)
        if codigo_tabla == "3.04.03.02.14.csv":
            if any(re.match(r"^total\s+telecentros", row[i].strip(), re.IGNORECASE) for i in dim_indices):
                subtotals_removed += 1
                continue

        anio, estado_anio, yr_repaired = parse_year(row[year_idx])
        if yr_repaired:
            year_typos_count += 1
        years_seen.add(anio)

        row_nivel = spec.nivel_territorial
        cod_m = ""
        nom_m = ""
        cod_d = ""
        ut_raw = "Municipio de La Paz"

        if spec.nivel_territorial == "distrito_catastral":
            # HARD GUARD: never place catastral IDs (1..47) into municipal distrito_codigo
            raw_cat = row[dist_idx].strip() if dist_idx is not None else ""
            if raw_cat and not raw_cat.lower().startswith("distrito"):
                ut_raw = f"Distrito Catastral {raw_cat}"
            else:
                ut_raw = raw_cat or "Distrito Catastral"
        elif spec.nivel_territorial == "distrito_municipal":
            raw_d = row[dist_idx].strip() if dist_idx is not None else ""
            raw_m = row[macro_idx].strip() if macro_idx is not None else ""
            d_num = _parse_district_number(raw_d)
            cod_d = str(d_num)
            cod_m, nom_m = DISTRITO_TO_MACRO[d_num]
            if raw_m:
                raw_m_key = _strip_accents_lower(raw_m)
                if raw_m_key in MACRODISTRITOS and MACRODISTRITOS[raw_m_key][0] != cod_m:
                    macro_dist_mismatches += 1
                    ut_raw = f"Distrito {d_num} ({raw_m})"
                else:
                    ut_raw = f"Distrito {d_num} ({nom_m})"
            else:
                ut_raw = f"Distrito {d_num}"
        elif spec.nivel_territorial == "macrodistrito":
            raw_m = re.sub(r"\s+", " ", row[macro_idx].strip()) if macro_idx is not None else ""
            m_key = _strip_accents_lower(raw_m)
            if m_key in MACRODISTRITOS:
                cod_m, nom_m = MACRODISTRITOS[m_key]
                ut_raw = raw_m
            elif m_key in MACRO_RESIDUALS:
                ut_raw = raw_m
                recon["residual_macrodistrito_rows"][raw_m] = (
                    recon["residual_macrodistrito_rows"].get(raw_m, 0) + 1
                )
            else:
                ut_raw = raw_m or "No especificado"
                recon["residual_macrodistrito_rows"][ut_raw] = (
                    recon["residual_macrodistrito_rows"].get(ut_raw, 0) + 1
                )
        elif spec.nivel_territorial == "estacion":
            est_name = re.sub(r"\s+", " ", row[estacion_idx].strip()) if estacion_idx is not None else ""
            est_code = row[codigo_est_idx].strip() if codigo_est_idx is not None else ""
            ut_raw = f"{est_name} ({est_code})" if est_code else est_name
            if dist_idx is not None and row[dist_idx].strip():
                d_match = re.search(r"\d+", row[dist_idx].strip())
                if d_match:
                    d_num = int(d_match.group())
                    if d_num in DISTRITO_TO_MACRO:
                        cod_d = str(d_num)
                        cod_m, nom_m = DISTRITO_TO_MACRO[d_num]
        elif spec.nivel_territorial == "departamental":
            ut_raw = "Departamento de La Paz"
        elif codigo_tabla == "2.02.01.csv":
            raw_niv = re.sub(r"\s+", " ", row[nivel_idx].strip()) if nivel_idx is not None else ""
            if _strip_accents_lower(raw_niv) == "municipio de la paz":
                row_nivel = "municipal"
                ut_raw = "Municipio de La Paz"
            else:
                row_nivel = "nacional"
                ut_raw = raw_niv
        else:
            ut_raw = "Municipio de La Paz"

        dims: list[str] = []
        vals: list[str] = []
        for idx in dim_indices:
            cleaned_val, had_typo = _clean_cell_text(row[idx])
            if had_typo:
                cell_typos_count += 1
            dims.append(_norm_dim_name(headers[idx]))
            vals.append(cleaned_val)

        # Row-specific unit for 3.04.01.02.01.csv (actividades vs personas)
        row_unit = spec.unidad
        if codigo_tabla == "3.04.01.02.01.csv":
            detalle_norm = _strip_accents_lower("|".join(vals))
            row_unit = "actividades" if "numero" in detalle_norm else "personas"

        v_raw = row[val_idx].strip()
        val_num, status = parse_spanish_number(v_raw)
        if status == "missing":
            recon["missing_value_tokens_nullified"]["total"] += 1
            tok = v_raw if v_raw else "<empty>"
            recon["missing_value_tokens_nullified"]["by_token"][tok] = (
                recon["missing_value_tokens_nullified"]["by_token"].get(tok, 0) + 1
            )

        observations.append(
            {
                "serie_id": serie_id,
                "codigo_tabla": codigo_tabla,
                "categoria_id": effective_cat,
                "anio": anio,
                "estado_anio": estado_anio,
                "nivel_territorial": row_nivel,
                "macrodistrito_codigo": cod_m,
                "macrodistrito_nombre": nom_m,
                "distrito_codigo": cod_d,
                "unidad_territorial_raw": ut_raw,
                "dimension": "|".join(dims),
                "categoria_valor": "|".join(vals),
                "indicador": spec.indicador,
                "valor": val_num,
                "valor_raw": v_raw,
                "unidad": row_unit,
            }
        )

    if macro_dist_mismatches > 0:
        recon["macrodistrito_distrito_mismatches_repaired"].append(
            {
                "codigo_tabla": codigo_tabla,
                "dab_id": dab_id,
                "rows_repaired": macro_dist_mismatches,
                "detail": "Macrodistrito derivado canónicamente desde distrito municipal (repara inconsistencia en origen)",
            }
        )
    if cell_typos_count > 0:
        recon["cell_typos_repaired"].append(
            {
                "codigo_tabla": codigo_tabla,
                "dab_id": dab_id,
                "rows": cell_typos_count,
                "detail": "Macrodsitrito -> Macrodistrito",
            }
        )
    if subtotals_removed > 0:
        recon["subtotal_rows_deduplicated"].append(
            {
                "codigo_tabla": codigo_tabla,
                "dab_id": dab_id,
                "rows_removed": subtotals_removed,
                "detail": "Total Telecentros Municipales subtotal deduplicated",
            }
        )
    if year_typos_count > 0:
        recon["year_typos_repaired"].append(
            {
                "codigo_tabla": codigo_tabla,
                "dab_id": dab_id,
                "rows": year_typos_count,
                "detail": "20101 -> 2010",
            }
        )

    # Detect non-trivial interior year gaps for annual continuous series (e.g. 3.02.03.01.07 missing 2021)
    if codigo_tabla == "3.02.03.01.07.csv" and years_seen:
        expected_span = set(range(min(years_seen), max(years_seen) + 1))
        missing_yrs = sorted(expected_span - years_seen)
        if missing_yrs:
            recon["missing_year_gaps"].append(
                {"codigo_tabla": codigo_tabla, "dab_id": dab_id, "missing_years": missing_yrs}
            )

    recon["tidy_rows_emitted"] += len(observations)
    return observations, {
        "anio_min": min(years_seen),
        "anio_max": max(years_seen),
        "filas": len(observations),
        "encoding": encoding,
        "macro_dist_mismatches": macro_dist_mismatches,
        "missing_2021": codigo_tabla == "3.02.03.01.07.csv" and 2021 not in years_seen,
    }


def _http_with_retries(
    client: httpx.Client,
    method: str,
    url: str,
    *,
    json_body: dict[str, Any] | None = None,
    retries: int = 3,
    backoff: float = 1.0,
) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(retries):
        try:
            resp = client.request(method, url, json=json_body)
            resp.raise_for_status()
            return resp
        except (httpx.HTTPError, TimeoutError) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(backoff * (2**attempt))
    assert last_exc is not None
    raise last_exc


def extract_gamlp(
    polite_delay: float = 0.4,
    timeout: float = 45.0,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Fetch and normalize all 60 canonical GAMLP Statistical Yearbook series."""
    recon: dict[str, Any] = {
        "editions_discovered": {},
        "resolved_series_count": 0,
        "edition_resolution": {},
        "fallback_series": [],
        "duplicate_sha256_detected": [],
        "dab5_poverty_recovery": {},
        "category_reclassifications": [],
        "encoding_counts": {"utf-8": 0, "utf-8-bom": 0, "cp1252": 0},
        "cp1252_files": [],
        "macrodistrito_distrito_mismatches_repaired": [],
        "header_and_unit_overrides": [],
        "title_typos_repaired": [],
        "cell_typos_repaired": [],
        "year_typos_repaired": [],
        "subtotal_rows_deduplicated": [],
        "missing_year_gaps": [],
        "new_fuente_variants_mapped": 0,
        "fuente_regex_fallbacks": [],
        "residual_macrodistrito_rows": {},
        "catastral_district_series_guarded": [
            "3.03.01.01.01.csv",
            "3.03.01.01.02.csv",
            "3.03.01.01.03.csv",
            "3.03.01.01.06.csv",
        ],
        "missing_value_tokens_nullified": {"total": 0, "by_token": {}},
        "raw_rows_read": 0,
        "tidy_rows_emitted": 0,
        "silent_drops": 0,
    }

    with httpx.Client(verify=False, timeout=timeout, follow_redirects=True) as client:
        cat_resp = _http_with_retries(client, "POST", CATALOG_URL, json_body={})
        raw_catalog = cat_resp.json()
        if not isinstance(raw_catalog, list) or len(raw_catalog) < 60:
            raise ValueError(f"Unexpected GAMLP catalog payload size: {len(raw_catalog) if isinstance(raw_catalog, list) else type(raw_catalog)}")

        resolved, meta = resolve_catalog_editions(raw_catalog)
        recon.update(meta)
        if len(resolved) != 60:
            raise ValueError(f"Expected 60 canonical GAMLP series, resolved {len(resolved)}")

        catalogo_rows: list[dict[str, Any]] = []
        all_observations: list[dict[str, Any]] = []
        seen_hashes: dict[str, str] = {}
        new_variants_seen: set[str] = set()

        for idx, rec in enumerate(resolved):
            if idx > 0 and polite_delay > 0:
                time.sleep(polite_delay)

            codigo_tabla = rec["codigo_tabla"]
            dab_id = int(rec["dab_id"])
            dab_anr_id = int(rec["dab_anr_id"])
            dab_id_ref_anr2 = int(rec["dab_id_ref_anr2"])
            raw_dac_id = int(rec["dab_dac_id"])
            url = DOWNLOAD_URL_TEMPLATE.format(dab_id=dab_id)

            resp = _http_with_retries(client, "GET", url)
            raw_bytes = resp.content
            if not raw_bytes:
                raise ValueError(f"Empty download for {codigo_tabla} (dab_id={dab_id})")

            sha = hashlib.sha256(raw_bytes).hexdigest()
            if sha in seen_hashes:
                recon["duplicate_sha256_detected"].append(
                    {"codigo_tabla": codigo_tabla, "dab_id": dab_id, "duplicate_of": seen_hashes[sha], "sha256": sha}
                )
            else:
                seen_hashes[sha] = codigo_tabla

            obs_rows, stats = parse_series_csv(
                codigo_tabla=codigo_tabla,
                dab_id=dab_id,
                dab_anr_id=dab_anr_id,
                dab_dac_id=raw_dac_id,
                raw_bytes=raw_bytes,
                recon=recon,
            )
            all_observations.extend(obs_rows)

            # Title normalization + 20224 typo fix
            raw_titulo = re.sub(r"\s+", " ", str(rec.get("dab_titulo", "")).strip())
            titulo = raw_titulo
            if "20224" in titulo:
                titulo = re.sub(r"2010-20224\s*\(p\)", "2010-2024 (p)", titulo)
                titulo = titulo.replace("20224", "2024")
                recon["title_typos_repaired"].append(
                    {"codigo_tabla": codigo_tabla, "dab_id": dab_id, "raw": raw_titulo, "fixed": titulo}
                )

            # Category reclassification (dab_id=59 / 160 -> 9)
            effective_cat = 9 if codigo_tabla == "3.01.01.02.08.csv" else raw_dac_id
            notas: list[str] = []
            if codigo_tabla == "3.01.01.02.08.csv" and raw_dac_id != 9:
                recon["category_reclassifications"].append(
                    {
                        "codigo_tabla": codigo_tabla,
                        "dab_id": dab_id,
                        "raw_dac_id": raw_dac_id,
                        "canonical_dac_id": 9,
                        "rule": "clasificacion-anomala-dab59",
                    }
                )
                notas.append("Reclasificada de categoría 4 a 9")

            if codigo_tabla == "2.02.01.csv" and dab_anr_id >= 4:
                recon["dab5_poverty_recovery"] = {
                    "codigo_tabla": codigo_tabla,
                    "anr2_broken_dab_id": 5,
                    "resolved_dab_id": dab_id,
                    "resolved_anr": dab_anr_id,
                    "rows_recovered": stats["filas"],
                }
                notas.append("Recuperada vía edición 4 (reemplaza serie duplicada de edición anterior)")

            if dab_anr_id < 4:
                notas.append(f"Serie obtenida de edición {dab_anr_id} por ausencia en edición 4")

            spec = SERIES_SPECS[codigo_tabla]
            if spec.nivel_territorial == "distrito_catastral":
                notas.append("Incluye 42 distritos catastrales (distintos de los 23 distritos municipales)")
            elif spec.nivel_territorial == "departamental":
                notas.append("Contexto departamental")
            elif codigo_tabla == "2.02.01.csv":
                notas.append("Incluye referencia nacional (Bolivia urbana y rural) además del municipio")

            if stats.get("macro_dist_mismatches"):
                notas.append("Macrodistrito corregido según distrito municipal oficial")
            if stats.get("missing_2021"):
                notas.append("Año 2021 ausente en la fuente oficial")

            fuente_raw = str(rec.get("dab_fuente", "")).strip()
            fuente_codigo, fuente_nombre, match_mode = normalize_fuente(fuente_raw)
            if match_mode == "exact_anr34":
                new_variants_seen.add(_normalize_fuente_key(fuente_raw))
            elif match_mode == "regex_fallback":
                recon["fuente_regex_fallbacks"].append(
                    {"codigo_tabla": codigo_tabla, "fuente_raw": fuente_raw, "fuente_codigo": fuente_codigo}
                )

            catalogo_rows.append(
                {
                    "serie_id": make_serie_id(codigo_tabla),
                    "codigo_tabla": codigo_tabla,
                    "dab_id_actual": dab_id,
                    "dab_anr_id": dab_anr_id,
                    "dab_id_ref_anr2": dab_id_ref_anr2,
                    "titulo": titulo,
                    "categoria_id": effective_cat,
                    "categoria_nombre": CATEGORIAS_TEMATICAS[effective_cat],
                    "fuente_raw": fuente_raw,
                    "fuente_codigo": fuente_codigo,
                    "fuente_nombre": fuente_nombre,
                    "anio_min": stats["anio_min"],
                    "anio_max": stats["anio_max"],
                    "nivel_territorial": spec.nivel_territorial,
                    "unidad": spec.unidad,
                    "filas": stats["filas"],
                    "url_descarga": url,
                    "notas_calidad": " | ".join(notas),
                }
            )

        recon["new_fuente_variants_mapped"] = len(new_variants_seen)

    if recon["duplicate_sha256_detected"]:
        raise ValueError(f"Duplicate CSV SHA-256 detected in GAMLP download: {recon['duplicate_sha256_detected']}")

    catalogo_rows.sort(key=lambda r: (int(r["dab_id_ref_anr2"]), r["serie_id"]))
    all_observations.sort(
        key=lambda r: (
            str(r["serie_id"]),
            int(r["anio"]),
            str(r["estado_anio"]),
            str(r["nivel_territorial"]),
            str(r["macrodistrito_codigo"]),
            str(r["distrito_codigo"]),
            str(r["unidad_territorial_raw"]),
            str(r["dimension"]),
            str(r["categoria_valor"]),
            str(r["indicador"]),
            str(r["unidad"]),
            str(r["valor_raw"]),
        )
    )
    return catalogo_rows, all_observations, recon
