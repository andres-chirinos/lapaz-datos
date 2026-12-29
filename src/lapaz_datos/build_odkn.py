"""Deterministic federated ODKN v0.4 / OKF v0.3 knowledge package builder (M2: F10–F12).

Reads normalized snapshots, geometries, manifest, and reconciliation audit strictly
read-only from ``data/`` and generates a self-descriptive, interlinked ODKN v0.4 /
OKF v0.3 bundle under ``odkn/`` including:

- Root ``odkn/index.md`` (with 26 federated CURIE prefixes and ``type_map``) and ``odkn/log.md``
- 15 vendored CSV datasets (100% parity with ``data/manifest.json``) + Plane 0 Frictionless v2, Table Schema 2.0, and ODCS v3.2 contracts
- 7 CSV-backed Classifications and 5 standalone XKOS Crosswalks (with ``M:N`` weights & ``1:0`` residuals)
- 15 selective Contract-First DRY ``Variable`` concepts synchronized via ``odkn schema-index``
- 10 data-quality ``Rule`` concepts grounded dynamically in ``reconciliation_report.json``
- 5 sanctioned DuckDB ``Attested Computation`` concepts
- Plane 2/3 ``.odkn/{access,policy,drift}/`` sidecars profiled via ``odkn profile --strict``

Agent Trust Boundary: every generated concept sets ``status: draft`` and
``generated: { by: "lapaz-datos/build-odkn", at: "<RFC3339>" }`` with ZERO ``verified[]``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import re
import shutil
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pyarrow as pa
import yaml
from odkn.contracts import sync_schema_indexes
from odkn.profiler import profile_bundle_dir

from lapaz_datos.gamlp import (
    CATEGORIAS_TEMATICAS,
    FUENTES_INSTITUCIONALES,
    _RAW_FUENTE_VARIANTS,
)
from lapaz_datos.pipeline import DATASET_SCHEMAS, _sanitize_csv_text

GENERATED_BY = "lapaz-datos/build-odkn"
BUNDLE_BASE_URI = "https://andres-chirinos.github.io/lapaz-datos/odkn/"
RAW_REPO_BASE_URL = "https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main"
TABLE_SCHEMA_META = "https://specs.frictionlessdata.io/schemas/table-schema.json"

BUNDLE_PREFIXES: dict[str, str] = {
    "dct": "http://purl.org/dc/terms/",
    "dcat": "http://www.w3.org/ns/dcat#",
    "skos": "http://www.w3.org/2004/02/skos/core#",
    "xkos": "http://rdf-vocabulary.ddialliance.org/xkos#",
    "prov": "http://www.w3.org/ns/prov#",
    "qudt": "http://qudt.org/vocab/unit/",
    "schema": "https://schema.org/",
    "wd": "https://www.wikidata.org/wiki/",
    "epsg": "https://epsg.io/",
    "ine-dpa": "https://datos.bo/bundles/ine-dpa/",
    "datos-bo": "https://datos.bo/bundles/",
    "gamlp": "https://sitservicios.lapaz.bo/portal-estadistico/",
    "gamlp-anuario": "https://andres-chirinos.github.io/datos-abiertos-lapaz/",
    "catalogo-lapaz": "https://andres-chirinos.github.io/catalogo-lapaz/knowledge/",
    "dataton-lapaz": "https://github.com/Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero/",
    "geodatos": "https://andres-chirinos.github.io/geodatos/odkn/",
    "obscd": "https://andres-chirinos.github.io/obscd/odkn/",
    "obs-oj": "https://andres-chirinos.github.io/obs-organo-judicial/odkn/",
    "snis": "https://github.com/andres-chirinos/snis/",
    "inmo": "https://datos.bo/bundles/inmobiliaria-bo/",
    "seprec": "https://datos.bo/bundles/seprec-data/",
    "comb": "https://datos.bo/bundles/bo-combustible/",
    "ine-data": "https://datos.bo/bundles/ine-data/",
    "ciencia": "https://andres-chirinos.github.io/ciencia/knowledge/",
    "bocomex": "https://github.com/andres-chirinos/bo-comex/",
    "sismos": "https://github.com/andres-chirinos/sismos/bundles/consolidado/",
}


class _NoAliasSafeDumper(yaml.SafeDumper):
    """YAML SafeDumper that never emits anchors/aliases."""

    def ignore_aliases(self, data: Any) -> bool:
        return True


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> tuple[str, int]:
    raw = path.read_bytes()
    return _sha256_bytes(raw), len(raw)


def _write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.endswith("\n"):
        normalized += "\n"
    path.write_text(normalized, encoding="utf-8", newline="\n")


def _write_json(path: Path, obj: Any) -> None:
    text = json.dumps(obj, indent=2, ensure_ascii=False) + "\n"
    _write_text_lf(path, text)


def _write_yaml(path: Path, obj: Any) -> None:
    text = yaml.dump(
        obj,
        Dumper=_NoAliasSafeDumper,
        sort_keys=False,
        allow_unicode=True,
        width=1000,
    )
    _write_text_lf(path, text)


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=fieldnames,
        lineterminator="\n",
        quoting=csv.QUOTE_MINIMAL,
    )
    writer.writeheader()
    for row in rows:
        out: dict[str, str] = {}
        for col in fieldnames:
            val = row.get(col)
            if val is None:
                out[col] = ""
            elif isinstance(val, (int, float)) and not isinstance(val, bool):
                if isinstance(val, float) and not math.isfinite(val):
                    out[col] = ""
                else:
                    out[col] = str(val)
            else:
                out[col] = _sanitize_csv_text(str(val))
        writer.writerow(out)
    _write_text_lf(path, buf.getvalue())


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _render_markdown_with_frontmatter(frontmatter: dict[str, Any], body: str) -> str:
    fm_yaml = yaml.dump(
        frontmatter,
        Dumper=_NoAliasSafeDumper,
        sort_keys=False,
        allow_unicode=True,
        width=1000,
    ).rstrip("\n")
    return f"---\n{fm_yaml}\n---\n\n{body.strip()}\n"


_STRICT_RFC3339_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-](?:[01]\d|2[0-3]):[0-5]\d)$"
)


def _fmt_es_int(value: int) -> str:
    return f"{int(value):,}".replace(",", ".")


def _fmt_es_float(value: float, decimals: int = 2) -> str:
    formatted = f"{float(value):,.{decimals}f}"
    return formatted.replace(",", "_").replace(".", ",").replace("_", ".")


def _normalize_rfc3339_utc(raw: str) -> tuple[str, datetime]:
    if not isinstance(raw, str):
        raise ValueError(
            "Invalid RFC 3339 timestamp: expected string with explicit timezone offset."
        )
    cleaned = raw.strip()
    if not cleaned or not _STRICT_RFC3339_RE.match(cleaned):
        raise ValueError(
            f"Invalid RFC 3339 timestamp {raw!r}: expected YYYY-MM-DDTHH:MM:SSZ or "
            "YYYY-MM-DDTHH:MM:SS±HH:MM with explicit timezone offset."
        )
    iso_str = cleaned.replace("t", "T")
    if iso_str.endswith(("Z", "z")):
        iso_str = iso_str[:-1] + "+00:00"
    dt = datetime.fromisoformat(iso_str).astimezone(timezone.utc).replace(microsecond=0)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ"), dt


def _compute_max_bytes_hint(byte_size: int) -> int:
    """Return a clean tabular max_bytes_hint >= byte_size (at least 1 MiB)."""
    one_mib = 1_048_576
    if byte_size <= one_mib:
        return one_mib
    mibs = math.ceil(byte_size / one_mib) + 1
    return mibs * one_mib


def _compute_topojson_bbox(topo_path: Path) -> list[float]:
    topo = json.loads(topo_path.read_text(encoding="utf-8"))
    if isinstance(topo.get("bbox"), list) and len(topo["bbox"]) == 4:
        vals = [float(v) for v in topo["bbox"]]
        if not all(math.isfinite(v) for v in vals) or vals[0] > vals[2] or vals[1] > vals[3]:
            raise ValueError(f"Invalid or non-finite TopoJSON bbox in {topo_path}: {vals!r}")
        return [round(v, 6) for v in vals]
    transform = topo.get("transform") or {}
    scale = transform.get("scale", [1.0, 1.0])
    translate = transform.get("translate", [0.0, 0.0])
    min_lon = float("inf")
    min_lat = float("inf")
    max_lon = float("-inf")
    max_lat = float("-inf")
    for arc in topo.get("arcs", []):
        x = 0.0
        y = 0.0
        for dx, dy in arc:
            x += float(dx)
            y += float(dy)
            lon = x * float(scale[0]) + float(translate[0])
            lat = y * float(scale[1]) + float(translate[1])
            if not (math.isfinite(lon) and math.isfinite(lat)):
                raise ValueError(f"Non-finite TopoJSON coordinate in {topo_path}")
            if lon < min_lon:
                min_lon = lon
            if lon > max_lon:
                max_lon = lon
            if lat < min_lat:
                min_lat = lat
            if lat > max_lat:
                max_lat = lat
    bounds = [min_lon, min_lat, max_lon, max_lat]
    if not all(math.isfinite(v) for v in bounds):
        raise ValueError(f"Empty or non-finite TopoJSON arc bounds in {topo_path}")
    return [round(v, 6) for v in bounds]


def _compute_geojson_points_bbox(geojson_path: Path) -> list[float]:
    fc = json.loads(geojson_path.read_text(encoding="utf-8"))
    min_lon = float("inf")
    min_lat = float("inf")
    max_lon = float("-inf")
    max_lat = float("-inf")
    for feat in fc.get("features", []):
        geom = feat.get("geometry") or {}
        if geom.get("type") == "Point":
            lon_raw, lat_raw = geom["coordinates"][:2]
            lon, lat = float(lon_raw), float(lat_raw)
            if not (math.isfinite(lon) and math.isfinite(lat)):
                raise ValueError(f"Non-finite GeoJSON point coordinate in {geojson_path}")
            min_lon = min(min_lon, lon)
            max_lon = max(max_lon, lon)
            min_lat = min(min_lat, lat)
            max_lat = max(max_lat, lat)
    bounds = [min_lon, min_lat, max_lon, max_lat]
    if not all(math.isfinite(v) for v in bounds):
        raise ValueError(f"Empty or non-finite GeoJSON point bounds in {geojson_path}")
    return [round(v, 6) for v in bounds]


def _arrow_to_tableschema_type(arrow_type: pa.DataType, col_name: str) -> str:
    if pa.types.is_boolean(arrow_type):
        return "boolean"
    if pa.types.is_integer(arrow_type):
        return "integer"
    if pa.types.is_floating(arrow_type):
        return "number"
    if col_name in {"fecha_min", "fecha_max", "fecha_linea_base"}:
        return "date"
    return "string"


def _arrow_to_odcs_type(arrow_type: pa.DataType, col_name: str) -> str:
    if pa.types.is_boolean(arrow_type):
        return "boolean"
    if pa.types.is_integer(arrow_type):
        return "integer"
    if pa.types.is_floating(arrow_type):
        return "number"
    if col_name in {"fecha_min", "fecha_max", "fecha_linea_base"}:
        return "date"
    return "string"


FIELD_DESCRIPTIONS: dict[str, dict[str, str]] = {
    "gamlp_catalogo": {
        "serie_id": "Identificador canónico estable de la serie normalizada del Anuario Estadístico GAMLP.",
        "codigo_tabla": "Código jerárquico oficial del cuadro CSV del Anuario Estadístico Municipal.",
        "dab_id_actual": "Identificador numérico del recurso descargado en la edición vigente del portal GAMLP.",
        "dab_anr_id": "Identificador de la edición del Anuario Estadístico utilizada (4 vigente o 3 respaldo).",
        "dab_id_ref_anr2": "Identificador histórico dab_id en la edición anr=2 para trazabilidad con datos-abiertos-lapaz.",
        "titulo": "Título normalizado de la serie estadística y cobertura temporal declarada.",
        "categoria_id": "Código entero (1 a 9) de la categoría temática canónica del GAMLP tras reclasificación.",
        "categoria_nombre": "Nombre oficial en español de la categoría temática asignada.",
        "fuente_raw": "Cadena textual original de la fuente institucional declarada en el catálogo GAMLP.",
        "fuente_codigo": "Código institucional normalizado (coautorías unidas con '+'; desagregables vía crosswalk).",
        "fuente_nombre": "Nombre institucional completo correspondiente al código normalizado.",
        "anio_min": "Primer año con observaciones registradas en la serie normalizada.",
        "anio_max": "Último año con observaciones registradas en la serie normalizada.",
        "nivel_territorial": "Granularidad territorial predominante de la serie estadística.",
        "unidad": "Unidad de medida canónica del indicador principal de la serie.",
        "filas": "Cantidad de filas de observaciones normalizadas emitidas para la serie.",
        "url_descarga": "URL pública del servicio proxy del GAMLP empleada para descargar la serie.",
        "notas_calidad": "Anotaciones de auditoría sobre correcciones de encabezado, categoría o cobertura.",
    },
    "gamlp_observaciones": {
        "serie_id": "Identificador canónico de la serie a la que pertenece la observación.",
        "codigo_tabla": "Código jerárquico del cuadro estadístico de origen en el Anuario GAMLP.",
        "categoria_id": "Código entero (1 a 9) de la categoría temática canónica.",
        "anio": "Año calendario de referencia de la observación estadística.",
        "estado_anio": "Estado de publicación del dato anual (definitivo, preliminar o proyectado).",
        "nivel_territorial": "Nivel geográfico explícito (municipal, macrodistrito, distrito_municipal, distrito_catastral, estacion, departamental o nacional).",
        "macrodistrito_codigo": "Código oficial (1 a 9) del Macrodistrito de La Paz; vacío en residuos 1:0 o niveles no macrodistritales.",
        "macrodistrito_nombre": "Nombre canónico del Macrodistrito de La Paz; vacío cuando no corresponde a polígono oficial.",
        "distrito_codigo": "Código oficial (1 a 23) del Distrito Municipal (Ley 166/2016); siempre vacío en series catastrales.",
        "unidad_territorial_raw": "Etiqueta territorial preservada textualmente desde el archivo de origen antes de normalización.",
        "dimension": "Nombre de la dimensión categórica secundaria del cuadro estadístico, cuando existe.",
        "categoria_valor": "Valor de la dimensión categórica secundaria para la observación.",
        "indicador": "Nombre normalizado de la variable o indicador medido en la fila.",
        "valor": "Valor numérico decimal normalizado; vacío cuando el origen reporta faltante (n.d., n.a., n.r.).",
        "valor_raw": "Representación textual original del valor antes de normalización numérica española.",
        "unidad": "Unidad de medida normalizada de la observación.",
    },
    "catalogo_sit_indice": {
        "cdr_id": "Identificador numérico del cuadro en el Portal Estadístico SIT GAMLP (vacío solo en registros solo_anuario).",
        "codigo_tabla": "Código jerárquico del cuadro en el Anuario Estadístico GAMLP cuando existe correspondencia.",
        "dab_id": "Identificador dab_id en el catálogo del Anuario Estadístico GAMLP vinculado al cuadro SIT.",
        "capitulo": "Número de capítulo (1 a 4) en la taxonomía editorial del Portal Estadístico SIT GAMLP.",
        "capitulo_nombre": "Nombre oficial del capítulo SIT (Aspectos Generales, Información General, Grandes Cifras o Anexos).",
        "cdr_orden": "Posición ordinal editorial del cuadro dentro del índice del Portal Estadístico SIT.",
        "titulo": "Título normalizado del cuadro estadístico municipal.",
        "unidad": "Unidad de medida extraída del descriptor datapackage.yaml del bundle de origen.",
        "fuente": "Institución o dependencia productora declarada en el índice SIT o en el Anuario.",
        "portal_url": "Enlace público al cuadro en el Portal Estadístico SIT del GAMLP.",
        "bundle": "Nombre del bundle hermano dentro de catalogo-lapaz que almacena los datos del cuadro.",
        "tiene_datos": "Indica si el cuadro expone observaciones numéricas estructuradas ingestables (false en directorios o sin bundle).",
        "anio_min": "Primer año calendario observado o proyectado en la serie del cuadro.",
        "anio_max": "Último año calendario observado o proyectado en la serie del cuadro.",
        "anios_distintos": "Cantidad de años distintos cubiertos por el cuadro.",
        "nivel_territorial": "Nivel territorial predominante de las observaciones del cuadro.",
        "filas": "Cantidad de filas de observaciones normalizadas emitidas para el cuadro.",
        "chart_kind": "Tipo de visualización sugerida según la estructura dimensional del cuadro.",
        "es_tasa_no_aditiva": "Indica si la medida es intensiva/tasa y no debe agregarse por suma simple.",
        "dedup_fuente_ganadora": "Fuente seleccionada tras deduplicación SIT vs Anuario (sit, anuario, solo_sit o solo_anuario).",
        "dedup_motivo": "Explicación auditable de la regla que decidió la fuente ganadora.",
        "notas_calidad": "Etiquetas explícitas de anomalías de origen detectadas (etiqueta_anio_en_dimension, multilista_omitida, etc.).",
    },
    "catalogo_sit_observaciones": {
        "cdr_id": "Identificador numérico del cuadro en el Portal Estadístico SIT GAMLP (clave de unión con catalogo_sit_indice).",
        "codigo_tabla": "Código jerárquico del Anuario GAMLP presente únicamente en los cuadros donde gana SIT.",
        "anio": "Año calendario de referencia de la observación (incluye proyecciones oficiales hasta 2034 en cdr_id=628).",
        "periodo": "Etiqueta temporal o corte del registro (año, mes o periodo reportado).",
        "nivel_territorial": "Nivel geográfico explícito (municipal, macrodistrito, distrito_municipal, distrito_catastral, estacion, departamental o nacional).",
        "macrodistrito_codigo": "Código oficial (1 a 9) del Macrodistrito cuando aplica; vacío en niveles no macrodistritales o residuos.",
        "distrito_codigo": "Código oficial (1 a 23) del Distrito Municipal (Ley 166/2016); vacío en series catastrales.",
        "unidad_territorial_raw": "Etiqueta territorial original preservada textualmente desde el cuadro de origen.",
        "dimension": "Nombre de la dimensión categórica principal o eje de desagregación de la fila.",
        "categoria": "Valor o etiqueta de la categoría dimensional asociada a la observación.",
        "valor": "Valor numérico decimal normalizado (puntos decimales verificados sin inflación 1000x).",
    },
    "catalogo_sit_crosswalk": {
        "cdr_id": "Identificador único del cuadro en el Portal Estadístico SIT GAMLP.",
        "codigo_tabla": "Código jerárquico oficial del cuadro homólogo en el Anuario Estadístico GAMLP.",
        "serie_id": "Identificador canónico de la serie en gamlp_catalogo.",
        "dab_id": "Identificador numérico dab_id del recurso del Anuario Estadístico vinculado.",
        "match_method": "Método determinista de emparejamiento (dab_id o titulo_normalizado).",
        "dedup_fuente_ganadora": "Fuente ganadora de la deduplicación para este par (sit o anuario).",
        "sit_anio_min": "Primer año disponible en la versión del Portal Estadístico SIT.",
        "sit_anio_max": "Último año disponible en la versión del Portal Estadístico SIT.",
        "sit_anios_distintos": "Cantidad de años distintos disponibles en SIT.",
        "sit_filas": "Cantidad de filas normalizadas en la versión SIT.",
        "anuario_anio_min": "Primer año disponible en la versión del Anuario Estadístico GAMLP.",
        "anuario_anio_max": "Último año disponible en la versión del Anuario Estadístico GAMLP.",
        "anuario_anios_distintos": "Cantidad de años distintos disponibles en el Anuario.",
        "anuario_filas": "Cantidad de filas normalizadas en la versión del Anuario.",
        "motivo": "Justificación detallada de la decisión de deduplicación entre SIT y Anuario.",
    },
    "dataton_base_digital": {
        "serie_id": "Identificador canónico de la serie de conectividad, ciudadanía digital o indicadores CPV 2012.",
        "fuente_catalogo_id": "Identificador de referencia en el catálogo de fuentes del Datatón (ej. F005, F012).",
        "indicador_u4ssc": "Código(s) de meta U4SSC relacionados con la serie (ej. D1-02, D3-11; separados por ';' si aplica).",
        "tema": "Eje temático de la serie (Infraestructura TIC, Ciudadanía Digital o Demografía y Educación).",
        "indicador": "Nombre descriptivo en español del indicador reportado.",
        "anio": "Año calendario de referencia del dato.",
        "periodo": "Etiqueta de corte temporal o periodo específico de publicación.",
        "nivel_territorial": "Ámbito geográfico explícito (nacional, departamental o municipal 020101).",
        "desagregacion": "Estrato, departamento, sistema u operador al que corresponde el valor.",
        "valor": "Valor numérico normalizado del indicador.",
        "unidad": "Unidad de medida de la observación.",
        "fuente_archivo": "Nombre exacto del archivo CSV fuente dentro del repositorio dataton-lapaz-2026-punto-cero.",
        "notas": "Advertencias metodológicas sobre alcance territorial, OCR, solapamiento o comparabilidad.",
    },
    "dataton_educacion_urbana": {
        "codigo_sie": "Código único del Sistema de Información Educativa (SIE); cadena con ceros preservados (vacío en 15 UEs sin SIE).",
        "unidad_educativa": "Denominación oficial de la Unidad Educativa urbana o rural en La Paz.",
        "tipo_centro": "Tipo de centro o establecimiento educativo reportado en BD EDU DAT.",
        "propiedad": "Titularidad o dependencia administrativa del establecimiento (ej. GAMLP).",
        "macrodistrito_codigo": "Código oficial (1 a 9) del Macrodistrito reconciliado jerárquicamente desde Distrito.",
        "macrodistrito_nombre": "Nombre canónico del Macrodistrito reconciliado.",
        "distrito_codigo": "Código oficial (1 a 23) del Distrito Municipal (Ley 166/2016) cuando está reportado.",
        "zona": "Nombre del barrio o zona donde se ubica el establecimiento.",
        "turno": "Turno(s) de funcionamiento de la Unidad Educativa.",
        "niveles": "Niveles educativos atendidos (Inicial, Primaria, Secundaria).",
        "total_estudiantes": "Matrícula total de estudiantes reportada para la gestión 2024.",
        "inicial": "Estudiantes matriculados en nivel inicial.",
        "primaria": "Estudiantes matriculados en nivel primaria.",
        "secundaria": "Estudiantes matriculados en nivel secundaria.",
        "aulas": "Cantidad de aulas físicas registradas en infraestructura 2024.",
        "tiene_internet": "Indicador booleano de disponibilidad de conexión a Internet (vacío si no reportado).",
        "tiene_laboratorio": "Indicador booleano de disponibilidad de laboratorio (vacío si no reportado).",
        "computadoras_total": "Número total de computadoras registradas en el establecimiento.",
        "computadoras_funcionando": "Número de computadoras en estado operativo.",
        "acceso_silla_ruedas": "Indicador booleano de accesibilidad física para silla de ruedas (vacío si no reportado).",
        "tiene_agua": "Indicador booleano de acceso a servicio de agua (vacío si no reportado).",
        "tiene_electricidad": "Indicador booleano de acceso a energía eléctrica (vacío si no reportado).",
        "reciclaje": "Indicador booleano de práctica o programa de reciclaje en el establecimiento.",
        "lat": "Latitud geográfica WGS84 (EPSG:4326) convertida desde DMS/decimal dentro del bbox municipal.",
        "lon": "Longitud geográfica WGS84 (EPSG:4326) convertida desde DMS/decimal dentro del bbox municipal.",
        "geo_validado": "Indica si la coordenada cae estrictamente dentro de un polígono oficial TopoJSON de La Paz.",
    },
    "dataton_metas_u4ssc": {
        "meta_id": "Identificador único de la meta o ficha del Datatón Urbano Punto Cero (D1-01..D5-03).",
        "desafio": "Código del desafío temático contenedor (D1 a D5).",
        "categoria": "Subcategoría temática U4SSC o educativa dentro del desafío.",
        "tipo": "Tipo de indicador según el marco del Datatón (ej. SMART o ficha educativa).",
        "nombre": "Nombre descriptivo de la meta o indicador evaluado.",
        "disponibilidad_bolivia": "Evaluación cualitativa de disponibilidad nacional en la convocatoria del Datatón.",
        "disponibilidad_la_paz": "Evaluación cualitativa de disponibilidad local en La Paz reportada por la convocatoria.",
        "fuentes_candidatas": "Fuentes públicas candidatas identificadas originalmente en el inventario del Datatón.",
        "fuentes_catalogo": "Códigos de catálogo (Fxxx) asociados a la meta.",
        "productor_fuente": "Entidad(es) productora(s) de la fuente candidata o vigente.",
        "responsable_desafio": "Unidad municipal designada como responsable institucional del desafío.",
        "brecha_convocatoria": "Descripción textual de la brecha técnica declarada en la convocatoria.",
        "estado_cobertura": "Estado auditado de cobertura en el paquete (con_datos, fuente_candidata o brecha).",
        "nivel_antes": "Nivel inicial de preparación de datos (0 a 7) en la línea base del Datatón.",
        "nivel_actual": "Nivel actual de preparación auditado automáticamente con tope estricto 0 a 5.",
        "revision_humana_pendiente": "Bandera booleana que exige revisión institucional humana para cualquier nivel 6 o 7.",
        "enlace_vista": "Identificador de vista destino sugerida en el explorador editorial.",
        "enlace_parametro": "Cadena de parámetros de consulta para enlazar la meta con la vista correspondiente.",
        "fuente_resumen": "Resumen verificable de la evidencia o cuadro candidato (Anuario GAMLP o Catálogo SIT).",
    },
    "dataton_desafios_scorecard": {
        "desafio": "Código canónico del desafío del Datatón Urbano Punto Cero (D1 a D5).",
        "slug": "Identificador URL estable del desafío.",
        "titulo": "Título oficial en español del desafío.",
        "tipo_indicadores": "Clasificación del conjunto de indicadores del desafío.",
        "total_indicadores": "Número total de metas o fichas asociadas al desafío.",
        "con_datos": "Cantidad de metas con datos normalizados efectivamente integrados en este paquete.",
        "fuente_candidata": "Cantidad de metas con fuente candidata identificada (incluyendo cruces con Catálogo SIT).",
        "brecha": "Cantidad de metas sin datos ni fuente candidata automatizada verificada.",
        "nivel_antes": "Nivel de preparación inicial del desafío (escala 0 a 7).",
        "nivel_antes_nombre": "Etiqueta nominal del nivel de preparación inicial.",
        "nivel_actual": "Nivel actual de preparación calculado automáticamente (tope estricto 0 a 5).",
        "nivel_actual_nombre": "Etiqueta nominal del nivel actual (Identificado, Documentado, Depurado, etc.).",
        "revision_humana_pendiente": "Indica que el avance hacia niveles 6 o 7 requiere revisión humana institucional.",
        "responsable": "Dependencia municipal responsable según los anexos del Datatón.",
        "fecha_linea_base": "Fecha ISO (YYYY-MM-DD) de corte de la línea base del desafío.",
        "completitud_antes": "Proporción de completitud en línea base (0 a 1).",
        "completitud_actual": "Proporción de completitud tras normalización (0 a 1).",
        "validez_antes": "Proporción de validez en línea base (0 a 1).",
        "validez_actual": "Proporción de validez tras normalización (0 a 1).",
        "unicidad_antes": "Proporción de unicidad en línea base (0 a 1).",
        "unicidad_actual": "Proporción de unicidad tras normalización (0 a 1).",
        "consistencia_antes": "Proporción de consistencia en línea base (0 a 1).",
        "consistencia_actual": "Proporción de consistencia tras normalización (0 a 1).",
        "territorialidad_antes": "Proporción de territorialidad municipal en línea base (0 a 1).",
        "territorialidad_actual": "Proporción de territorialidad municipal tras normalización (0 a 1).",
        "documentacion_antes": "Proporción de documentación estructurada en línea base (0 a 1).",
        "documentacion_actual": "Proporción de documentación estructurada actual (0 a 1).",
        "trazabilidad_antes": "Proporción de trazabilidad documental en línea base (0 a 1).",
        "trazabilidad_actual": "Proporción de trazabilidad documental actual (0 a 1).",
        "accesibilidad_antes": "Proporción de accesibilidad abierta en línea base (0 a 1).",
        "accesibilidad_actual": "Proporción de accesibilidad abierta actual (0 a 1).",
    },
    "territorio_macrodistritos": {
        "macrodistrito_codigo": "Código oficial del Macrodistrito de Nuestra Señora de La Paz (1 a 9).",
        "macrodistrito_nombre": "Nombre canónico en español del Macrodistrito.",
        "tipo": "Clasificación territorial del Macrodistrito (Urbano o Rural).",
        "superficie_ha": "Superficie geodésica real en hectáreas calculada sobre polígono WGS84 sin simplificar (corrige Sur).",
        "superficie_ha_raw": "Atributo ha bruto reportado en la capa WFS lapaz:macrodistritos_2020.",
        "num_distritos": "Cantidad de distritos municipales (Ley 166/2016) contenidos en el Macrodistrito.",
        "poblacion_reciente": "Población más reciente agregada por Macrodistrito según series municipales vigentes.",
        "robos_2025": "Número de hechos de robo 2025 del Ministerio Público asignados por punto en polígono.",
        "empresas_seprec": "Cantidad de unidades económicas formales SEPREC geolocalizadas en el Macrodistrito.",
        "puntos_financieros_asfi": "Cantidad de puntos de atención financiera ASFI geolocalizados en el Macrodistrito.",
        "estaciones_combustible": "Cantidad de estaciones de servicio ANH geolocalizadas dentro del Macrodistrito.",
        "estaciones_teleferico": "Cantidad de estaciones de Mi Teleférico cubiertas por el polígono del Macrodistrito.",
        "oficinas_justicia": "Cantidad de oficinas geolocalizadas de atención y justicia (OBS-OJ/FELCV) en el Macrodistrito.",
        "ofertas_inmobiliarias": "Cantidad de ofertas inmobiliarias activas (inmobiliaria-bo) geolocalizadas en el Macrodistrito.",
        "precio_m2_venta_usd_mediana": "Mediana del precio de venta por metro cuadrado en dólares estadounidenses (USD/m²).",
        "estaciones_aire": "Cantidad de estaciones verificadas de monitoreo de calidad del aire asignadas al Macrodistrito.",
        "unidades_educativas": "Cantidad de Unidades Educativas activas (D5 BD EDU DAT, excluyendo cerradas/límite) en el Macrodistrito.",
        "estudiantes_2024": "Matrícula estudiantil total 2024 agregada de las Unidades Educativas activas del Macrodistrito.",
        "ue_con_internet_pct": "Porcentaje de Unidades Educativas activas con dato reportado que cuentan con conexión a Internet.",
        "ue_con_laboratorio_pct": "Porcentaje de Unidades Educativas activas con dato reportado que disponen de laboratorio.",
    },
    "territorio_distritos": {
        "distrito_codigo": "Código oficial del Distrito Municipal de La Paz (1 a 23, Ley Municipal Autonómica 166/2016).",
        "distrito_nombre": "Nombre oficial del Distrito Municipal (Distrito 1 a Distrito 23).",
        "macrodistrito_codigo": "Código oficial (1 a 9) del Macrodistrito al que pertenece el Distrito Municipal.",
        "macrodistrito_nombre": "Nombre canónico del Macrodistrito contenedor.",
        "subalcaldia": "Nombre de la Subalcaldía responsable de la administración del Distrito.",
        "tipo": "Clasificación territorial del Distrito Municipal (Urbano o Rural).",
        "superficie_ha": "Superficie geodésica real en hectáreas calculada sobre el polígono sit:distritos2016.",
        "poblacion_reciente": "Población más reciente registrada para el Distrito Municipal.",
        "robos_2025": "Número de hechos de robo 2025 del Ministerio Público geolocalizados en el Distrito.",
        "empresas_seprec": "Cantidad de empresas formales SEPREC geolocalizadas en el Distrito.",
        "puntos_financieros_asfi": "Cantidad de puntos de atención financiera ASFI geolocalizados en el Distrito.",
        "estaciones_combustible": "Cantidad de estaciones de servicio ANH geolocalizadas en el Distrito.",
        "estaciones_teleferico": "Cantidad de estaciones de Mi Teleférico cubiertas por el polígono del Distrito.",
        "oficinas_justicia": "Cantidad de oficinas de atención y justicia (OBS-OJ/FELCV) geolocalizadas en el Distrito.",
        "ofertas_inmobiliarias": "Cantidad de ofertas inmobiliarias activas geolocalizadas en el Distrito.",
        "precio_m2_venta_usd_mediana": "Mediana del precio de venta inmobiliaria por metro cuadrado en USD/m².",
        "estaciones_aire": "Cantidad de estaciones verificadas de monitoreo de calidad del aire asignadas al Distrito.",
        "unidades_educativas": "Cantidad de Unidades Educativas activas (D5 BD EDU DAT, excluyendo cerradas/límite) en el Distrito Municipal.",
        "estudiantes_2024": "Matrícula estudiantil total 2024 agregada de las Unidades Educativas activas del Distrito Municipal.",
        "ue_con_internet_pct": "Porcentaje de Unidades Educativas activas con dato reportado que cuentan con conexión a Internet.",
        "ue_con_laboratorio_pct": "Porcentaje de Unidades Educativas activas con dato reportado que disponen de laboratorio.",
    },
    "calidad_aire_estaciones": {
        "estacion_id": "Identificador único estable de la estación de monitoreo de calidad del aire en La Paz.",
        "estacion_nombre": "Nombre descriptivo de la estación de monitoreo ambiental.",
        "fuente": "Red u organismo público responsable del monitoreo (GAMLP o SIARH MMAyA).",
        "lat": "Latitud geográfica WGS84 (EPSG:4326) de la estación en grados decimales.",
        "lon": "Longitud geográfica WGS84 (EPSG:4326) de la estación en grados decimales.",
        "macrodistrito_codigo": "Código oficial (1 a 9) del Macrodistrito donde opera o se asigna la estación.",
        "macrodistrito_nombre": "Nombre canónico del Macrodistrito asignado.",
        "distrito_codigo": "Código oficial (1 a 23) del Distrito Municipal asignado.",
        "fecha_min": "Fecha ISO (YYYY-MM-DD) de la primera medición disponible para la estación.",
        "fecha_max": "Fecha ISO (YYYY-MM-DD) de la última medición disponible para la estación.",
        "observaciones": "Número total de registros históricos reales de ICA disponibles para la estación.",
        "ica_promedio": "Índice de Calidad del Aire (ICA) promedio histórico de la estación.",
        "ica_ultimo": "Último valor observado del Índice de Calidad del Aire (ICA) en el corte disponible.",
    },
    "calidad_aire_mensual": {
        "estacion_id": "Identificador único de la estación de monitoreo de calidad del aire.",
        "estacion_nombre": "Nombre descriptivo de la estación de monitoreo.",
        "anio": "Año calendario de la agregación mensual.",
        "mes": "Mes calendario (1 a 12) de la agregación mensual.",
        "ica_promedio": "Promedio mensual del Índice de Calidad del Aire (ICA) para la estación.",
        "ica_max": "Valor máximo del Índice de Calidad del Aire (ICA) observado durante el mes.",
        "dias_medidos": "Cantidad de días con mediciones válidas registradas en el mes.",
        "categoria_ica": "Clasificación cualitativa de calidad del aire según rango del ICA promedio mensual.",
    },
    "federado_indicadores": {
        "fuente_id": "Identificador canónico de la fuente federada en el catálogo del ecosistema datos-bo.",
        "fuente_nombre": "Nombre legible en español de la fuente estadística o repositorio federado.",
        "tema": "Eje temático sectorial del indicador (Demografía, Salud, Seguridad, Economía, Vivienda, etc.).",
        "indicador": "Descripción clara del indicador o medida agregada para La Paz.",
        "anio": "Año calendario de referencia del indicador.",
        "periodo": "Etiqueta de corte o periodicidad del registro (anual, corte_2025, corte_2026, etc.).",
        "nivel_territorial": "Ámbito territorial explícito (municipal, macrodistrito, departamental o nacional).",
        "macrodistrito_codigo": "Código oficial del Macrodistrito (1 a 9) cuando el indicador está desagregado por zona.",
        "distrito_codigo": "Código oficial del Distrito Municipal (1 a 23) cuando existe desagregación distrital.",
        "desagregacion": "Categoría o estrato analítico de la fila (sexo, modalidad, sector, grupo, total, etc.).",
        "valor": "Valor numérico normalizado del indicador.",
        "unidad": "Unidad de medida del indicador.",
        "repositorio": "Identificador del repositorio público de procedencia en GitHub.",
        "url_fuente": "URL pública verificada de la fuente de datos o paquete de origen.",
    },
    "fuentes_catalogo": {
        "fuente_id": "Identificador único estable de la fuente auditada del ecosistema datos-bo y repositorios hermanos.",
        "nombre": "Nombre legible en español de la fuente o conjunto de datos.",
        "repositorio": "Repositorio GitHub o entidad mantenedora de la fuente.",
        "tema": "Categoría temática principal de la fuente.",
        "estado": "Estado de integración en el snapshot (ingestado, contexto_departamental o solo_catalogo).",
        "nivel_territorial": "Granularidad territorial principal disponible en la fuente.",
        "registros_lapaz": "Cantidad de registros reales procesados para La Paz (0 cuando es solo_catalogo).",
        "cobertura_temporal": "Rango temporal cubierto por la fuente o instantánea auditada.",
        "motivo_catalogo": "Justificación transparente cuando la fuente permanece como solo_catalogo sin datos inventados.",
        "url_externa": "Enlace público externo al repositorio, portal o conjunto de datos original.",
    },
}


@dataclass(frozen=True)
class DatasetConfig:
    dataset_id: str
    slug: str
    csv_name: str
    parquet_name: str
    title: str
    description: str
    domain: str
    accrual_periodicity: str
    tags: list[str]
    primary_key: str | list[str] | None
    lineage: list[dict[str, str]]
    relations: list[dict[str, str]]
    extra_remote_distributions: list[dict[str, str]]
    summary_prose: str
    related_links_md: list[str]


DATASET_CONFIGS: list[DatasetConfig] = [
    DatasetConfig(
        dataset_id="gamlp_catalogo",
        slug="gamlp-anuario-catalogo",
        csv_name="gamlp_catalogo.csv",
        parquet_name="gamlp_catalogo.parquet",
        title="Catálogo Normalizado del Anuario Estadístico Municipal de La Paz",
        description=(
            "Inventario canónico de las 60 series estadísticas del Anuario Estadístico Municipal "
            "del GAMLP resueltas a la edición más reciente (anr 4→3→2) con trazabilidad completa."
        ),
        domain="estadisticas-municipales",
        accrual_periodicity="P1Y",
        tags=["dataset", "catalogo", "gamlp", "anuario-estadistico", "lapaz", "TLP:CLEAR"],
        primary_key="serie_id",
        lineage=[
            {
                "relation": "prov:wasDerivedFrom",
                "ref": "gamlp-anuario:datasets/catalogo-anuario-estadistico",
            },
            {
                "relation": "prov:wasDerivedFrom",
                "ref": "gamlp-anuario:datasets/series-anuario-estadistico",
            },
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "dcat:theme", "path": "/classifications/categorias-tematicas.md"},
            {"predicate": "skos:related", "path": "/classifications/fuentes-institucionales-gamlp.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Consolida los metadatos normalizados de las **60 series canónicas** del Anuario "
            "Estadístico Municipal del GAMLP, preservando la correspondencia histórica con "
            "`datos-abiertos-lapaz` (`anr=2`, `dab_id` 2..61) e incorporando la resolución "
            "prioritaria de las ediciones más recientes (`anr=4` y respaldo `anr=3`), la "
            "recuperación de `2.02.01.csv` (`dab_id=5`→`168`) y la reclasificación explícita de "
            "`dab_id=59` hacia Gestión de Residuos Sólidos."
        ),
        related_links_md=[
            "[Observaciones del Anuario GAMLP](gamlp-anuario-observaciones.md)",
            "[Clasificación de Categorías Temáticas](../classifications/categorias-tematicas.md)",
            "[Clasificación de Fuentes Institucionales GAMLP](../classifications/fuentes-institucionales-gamlp.md)",
            "[Crosswalk de Normalización de Fuentes](../crosswalks/fuentes-gamlp-normalizacion.md)",
            "[Regla de Normalización GAMLP](../rules/normalizacion-gamlp.md)",
            "[Regla de Reclasificación dab_id=59](../rules/reclasificacion-dab59.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="gamlp_observaciones",
        slug="gamlp-anuario-observaciones",
        csv_name="gamlp_observaciones.csv",
        parquet_name="gamlp_observaciones.parquet",
        title="Observaciones Normalizadas del Anuario Estadístico Municipal de La Paz",
        description=(
            "Tabla larga normalizada con las observaciones anuales de las 60 series del Anuario "
            "Estadístico Municipal del GAMLP, con separación explícita de niveles territoriales y cero pérdidas silenciosas."
        ),
        domain="estadisticas-municipales",
        accrual_periodicity="P1Y",
        tags=["dataset", "observaciones", "gamlp", "anuario-estadistico", "lapaz", "TLP:CLEAR"],
        primary_key=None,
        lineage=[
            {"relation": "prov:wasDerivedFrom", "path": "/datasets/gamlp-anuario-catalogo.md"},
            {
                "relation": "prov:wasDerivedFrom",
                "ref": "gamlp-anuario:datasets/series-anuario-estadistico",
            },
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "skos:related", "path": "/classifications/macrodistritos-lapaz.md"},
            {"predicate": "skos:related", "path": "/classifications/distritos-municipales-lapaz.md"},
            {"predicate": "dcat:theme", "path": "/classifications/categorias-tematicas.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Contiene la serie histórica consolidada en formato largo (`tidy`) para las 60 series "
            "del Anuario Estadístico Municipal del GAMLP. Preserva el valor textual bruto junto al "
            "valor numérico estandarizado, separa estrictamente las series de distritos catastrales "
            "(`nivel_territorial = distrito_catastral`) de los 23 distritos municipales (Ley 166/2016), "
            "repara la corrupción de `dab_id=133` y retiene explícitamente los residuos territoriales "
            "`1:0` (`Otro`, `Varios`, `Varios Macrodistritos`, `Sur - Mallasa`)."
        ),
        related_links_md=[
            "[Catálogo del Anuario GAMLP](gamlp-anuario-catalogo.md)",
            "[Crosswalk de Variantes de Macrodistritos](../crosswalks/macrodistritos-variantes-texto.md)",
            "[Regla de Distritos Catastrales](../rules/regla-distritos-catastrales.md)",
            "[Regla de Residuos Territoriales](../rules/residuos-territoriales.md)",
            "[Regla de Reparación dab_id=133](../rules/reparacion-dab133-gremiales.md)",
            "[Computación de Cobertura Macrodistrital](../computations/cobertura-gamlp-macrodistritos.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="territorio_macrodistritos",
        slug="territorio-macrodistritos",
        csv_name="territorio_macrodistritos.csv",
        parquet_name="territorio_macrodistritos.parquet",
        title="Indicadores y Superficie Geodésica de los 9 Macrodistritos de La Paz",
        description=(
            "Resumen territorial de los 9 Macrodistritos oficiales de Nuestra Señora de La Paz "
            "con superficie geodésica WGS84 corregida y agregaciones espaciales federadas."
        ),
        domain="territorio",
        accrual_periodicity="P1Y",
        tags=["dataset", "territorio", "macrodistritos", "geodesia", "lapaz", "TLP:CLEAR"],
        primary_key="macrodistrito_codigo",
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "geodatos:lapaz_sit/"},
            {"relation": "prov:wasDerivedFrom", "ref": "ine-dpa:municipios"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "dct:conformsTo", "path": "/classifications/macrodistritos-lapaz.md"},
        ],
        extra_remote_distributions=[
            {
                "ref": f"{RAW_REPO_BASE_URL}/data/geo/macrodistritos.topojson",
                "format": "topojson",
                "media_type": "application/topo+json",
            }
        ],
        summary_prose=(
            "Integra atributos oficiales de los **9 Macrodistritos** (`lapaz:macrodistritos_2020`), "
            "superficie geodésica real calculada sobre geometrías WGS84 sin simplificar (corrigiendo "
            "el atributo bruto de Sur de 2.305 ha a 4.784,77 ha) y agregados espaciales verificados "
            "por punto en polígono (SEPREC, ASFI, robos 2025, estaciones de combustible, Mi Teleférico, "
            "oficinas de justicia, ofertas inmobiliarias y monitoreo de aire). La capa vectorial "
            "estática correspondiente se referencia como distribución remota TopoJSON (`EPSG:4326`)."
        ),
        related_links_md=[
            "[Territorio Distritos Municipales](territorio-distritos.md)",
            "[Clasificación de Macrodistritos](../classifications/macrodistritos-lapaz.md)",
            "[Crosswalk Distritos a Macrodistritos](../crosswalks/distritos-a-macrodistritos.md)",
            "[Regla de Corrección de Superficie Sur](../rules/correccion-superficie-sur.md)",
            "[Computación de Auditoría Territorial](../computations/auditoria-territorial-superficie.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="territorio_distritos",
        slug="territorio-distritos",
        csv_name="territorio_distritos.csv",
        parquet_name="territorio_distritos.parquet",
        title="Indicadores y Superficie Geodésica de los 23 Distritos Municipales de La Paz",
        description=(
            "Resumen territorial de los 23 Distritos Municipales vigentes (Ley Municipal Autonómica "
            "166/2016) con superficie geodésica WGS84, pertenencia macrodistrital e indicadores federados."
        ),
        domain="territorio",
        accrual_periodicity="P1Y",
        tags=["dataset", "territorio", "distritos", "ley-166-2016", "lapaz", "TLP:CLEAR"],
        primary_key="distrito_codigo",
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "geodatos:lapaz_sit/"},
            {"relation": "prov:wasDerivedFrom", "path": "/datasets/territorio-macrodistritos.md"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "dct:conformsTo", "path": "/classifications/distritos-municipales-lapaz.md"},
            {"predicate": "skos:broader", "path": "/classifications/macrodistritos-lapaz.md"},
        ],
        extra_remote_distributions=[
            {
                "ref": f"{RAW_REPO_BASE_URL}/data/geo/distritos.topojson",
                "format": "topojson",
                "media_type": "application/topo+json",
            }
        ],
        summary_prose=(
            "Documenta los **23 Distritos Municipales** oficiales (`sit:distritos2016`, Ley 166/2016), "
            "su relación jerárquica con los 9 Macrodistritos y Subalcaldías, su superficie geodésica "
            "real en hectáreas y los conteos espaciales federados. No debe confundirse con los "
            "distritos catastrales de 42 zonas registrados en las series catastrales del GAMLP."
        ),
        related_links_md=[
            "[Territorio Macrodistritos](territorio-macrodistritos.md)",
            "[Clasificación de Distritos Municipales](../classifications/distritos-municipales-lapaz.md)",
            "[Crosswalk Distritos a Macrodistritos](../crosswalks/distritos-a-macrodistritos.md)",
            "[Regla de Distritos Catastrales](../rules/regla-distritos-catastrales.md)",
            "[Computación de Auditoría Territorial](../computations/auditoria-territorial-superficie.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="calidad_aire_estaciones",
        slug="calidad-aire-estaciones",
        csv_name="calidad_aire_estaciones.csv",
        parquet_name="calidad_aire_estaciones.parquet",
        title="Estaciones Verificadas de Monitoreo de Calidad del Aire en La Paz",
        description=(
            "Directorio georreferenciado de las 3 estaciones verificadas de monitoreo del Índice "
            "de Calidad del Aire (ICA) en el Municipio de Nuestra Señora de La Paz."
        ),
        domain="ambiente",
        accrual_periodicity="P1M",
        tags=["dataset", "ambiente", "calidad-aire", "estaciones", "lapaz", "TLP:CLEAR"],
        primary_key="estacion_id",
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "datos-bo:air-quality"},
            {"relation": "prov:used", "path": "/datasets/territorio-distritos.md"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "skos:related", "path": "/classifications/macrodistritos-lapaz.md"},
        ],
        extra_remote_distributions=[
            {
                "ref": f"{RAW_REPO_BASE_URL}/data/geo/estaciones_aire.geojson",
                "format": "geojson",
                "media_type": "application/geo+json",
            }
        ],
        summary_prose=(
            "Registra las **3 estaciones verificadas** de monitoreo ambiental en La Paz derivadas "
            "de 24.471 observaciones reales de ICA (GAMLP Garaje Municipal, GAMLP Hospital Los Pinos "
            "y SIARH Zona Sur). Documenta coordenadas WGS84, adscripción territorial a Macrodistrito "
            "y Distrito (incluyendo el ajuste documentado de 228,7 m de la estación SIARH al Distrito 19), "
            "cobertura temporal y estadísticas resumen de ICA."
        ),
        related_links_md=[
            "[Serie Mensual de Calidad del Aire](calidad-aire-mensual.md)",
            "[Regla de Residuos Territoriales](../rules/residuos-territoriales.md)",
            "[Computación de Perfil de Calidad del Aire](../computations/perfil-calidad-aire-estaciones.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="calidad_aire_mensual",
        slug="calidad-aire-mensual",
        csv_name="calidad_aire_mensual.csv",
        parquet_name="calidad_aire_mensual.parquet",
        title="Serie Mensual del Índice de Calidad del Aire (ICA) por Estación en La Paz",
        description=(
            "Agregación mensual histórica del Índice de Calidad del Aire (ICA promedio, máximo, "
            "días medidos y categoría) para las 3 estaciones verificadas de La Paz."
        ),
        domain="ambiente",
        accrual_periodicity="P1M",
        tags=["dataset", "ambiente", "calidad-aire", "ica", "lapaz", "TLP:CLEAR"],
        primary_key=["estacion_id", "anio", "mes"],
        lineage=[
            {"relation": "prov:wasDerivedFrom", "path": "/datasets/calidad-aire-estaciones.md"},
            {"relation": "prov:wasDerivedFrom", "ref": "datos-bo:air-quality"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Resume mensualmente el comportamiento del Índice de Calidad del Aire (ICA) por "
            "estación de monitoreo en el Municipio de Nuestra Señora de La Paz, preservando el "
            "número efectivo de días medidos por mes para cálculos ponderados y la clasificación "
            "cualitativa mensual."
        ),
        related_links_md=[
            "[Estaciones de Calidad del Aire](calidad-aire-estaciones.md)",
            "[Variable ICA Promedio](../variables/ica-promedio.md)",
            "[Computación de Perfil de Calidad del Aire](../computations/perfil-calidad-aire-estaciones.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="federado_indicadores",
        slug="indicadores-federados-020101",
        csv_name="federado_indicadores.csv",
        parquet_name="federado_indicadores.parquet",
        title="Indicadores Federados del Ecosistema datos-bo para Nuestra Señora de La Paz (020101)",
        description=(
            "Indicadores estadísticos integrados desde 21 fuentes públicas del ecosistema datos-bo "
            "y repositorios hermanos para el Municipio de La Paz (020101) con etiquetado explícito de contexto departamental."
        ),
        domain="federado-multisectorial",
        accrual_periodicity="P1W",
        tags=["dataset", "federado", "datos-bo", "020101", "lapaz", "TLP:CLEAR"],
        primary_key=None,
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "ine-dpa:municipios"},
            {"relation": "prov:wasDerivedFrom", "ref": "geodatos:catalogo/"},
            {"relation": "prov:wasDerivedFrom", "ref": "snis:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "obscd:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "obs-oj:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "inmo:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "seprec:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "comb:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "ine-data:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "ciencia:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "bocomex:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "sismos:index"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "skos:related", "path": "/classifications/fuentes-ecosistema.md"},
            {"predicate": "skos:related", "path": "/crosswalks/codigos-dpa-20101-a-020101.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Consolida los indicadores públicos de acceso libre del ecosistema `datos-bo` y "
            "repositorios hermanos filtrados para el Municipio de Nuestra Señora de La Paz "
            "(`020101`), incluyendo Censo 2024 (`geodatos/ine_idg`), salud (`snis`, `bo-mortalidad`), "
            "seguridad y justicia (`portales-mp`, `obs-organo-judicial`, `obscd`), economía y vivienda "
            "(`seprec-data`, `cartera-creditos`, `asfidigital`, `inmobiliaria-bo`), energía, movilidad, "
            "ciencia, meteorología, elecciones y sismología. Separa explícitamente las series de "
            "contexto departamental (`ine-data-ipc`, `bo-comex`, `obscd` departamental) mediante "
            "`nivel_territorial`."
        ),
        related_links_md=[
            "[Catálogo de Fuentes del Ecosistema](catalogo-fuentes-ecosistema.md)",
            "[Clasificación de Fuentes del Ecosistema](../classifications/fuentes-ecosistema.md)",
            "[Crosswalk de Códigos DPA 20101 a 020101](../crosswalks/codigos-dpa-20101-a-020101.md)",
            "[Regla de Padding de Código DPA](../rules/pad-codigo-dpa.md)",
            "[Computación de Separación Municipal vs Departamental](../computations/separacion-municipal-vs-departamental.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="fuentes_catalogo",
        slug="catalogo-fuentes-ecosistema",
        csv_name="fuentes_catalogo.csv",
        parquet_name="fuentes_catalogo.parquet",
        title="Catálogo Auditado de Fuentes del Ecosistema de Datos de La Paz",
        description=(
            "Registro transparente de las 32 fuentes auditadas del ecosistema datos-bo, GAMLP y "
            "repositorios hermanos, distinguiendo fuentes ingestadas, contexto departamental y solo catálogo."
        ),
        domain="gobernanza-catalogo",
        accrual_periodicity="P1W",
        tags=["dataset", "catalogo", "fuentes", "datos-bo", "lapaz", "TLP:CLEAR"],
        primary_key="fuente_id",
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "datos-bo:index"},
            {"relation": "prov:wasDerivedFrom", "ref": "gamlp-anuario:index"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "dct:conformsTo", "path": "/classifications/fuentes-ecosistema.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Documenta con transparencia el estado de disponibilidad de las **32 fuentes** "
            "relevantes para La Paz (`ingestado`, `contexto_departamental` y `solo_catalogo`), "
            "incluyendo enlaces externos y motivo técnico cuando una fuente requiere autenticación "
            "externa o presenta indisponibilidad upstream, garantizando cero datos simulados."
        ),
        related_links_md=[
            "[Indicadores Federados 020101](indicadores-federados-020101.md)",
            "[Clasificación de Fuentes del Ecosistema](../classifications/fuentes-ecosistema.md)",
            "[Variable Identificador de Fuente del Ecosistema](../variables/fuente-ecosistema-id.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="catalogo_sit_indice",
        slug="catalogo-sit-indice",
        csv_name="catalogo_sit_indice.csv",
        parquet_name="catalogo_sit_indice.parquet",
        title="Índice Normalizado del Catálogo Estadístico SIT GAMLP",
        description=(
            "Inventario canónico de los cuadros del Portal Estadístico SIT del GAMLP "
            "conciliado contra el Anuario Estadístico Municipal con banderas de calidad y deduplicación."
        ),
        domain="catalogo-estadistico",
        accrual_periodicity="P1M",
        tags=["dataset", "catalogo", "sit", "gamlp", "lapaz", "TLP:CLEAR"],
        primary_key=None,
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "catalogo-lapaz:index"},
            {
                "relation": "prov:wasDerivedFrom",
                "ref": "gamlp-anuario:datasets/catalogo-anuario-estadistico",
            },
            {"relation": "prov:wasDerivedFrom", "path": "/datasets/gamlp-anuario-catalogo.md"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "skos:related", "path": "/classifications/capitulos-sit.md"},
            {"predicate": "skos:related", "path": "/crosswalks/cuadros-sit-a-anuario.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Consolida el índice completo del Portal Estadístico SIT del GAMLP "
            "(`catalogo-lapaz`) junto con los registros exclusivos del Anuario Estadístico "
            "(`solo_anuario`), exponiendo capítulo editorial, unidad, estado de ingestión, "
            "bandera de tasa no aditiva y decisión auditable de deduplicación."
        ),
        related_links_md=[
            "[Observaciones del Catálogo SIT](catalogo-sit-observaciones.md)",
            "[Emparejamiento SIT vs Anuario](catalogo-sit-crosswalk.md)",
            "[Clasificación de Capítulos SIT](../classifications/capitulos-sit.md)",
            "[Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md)",
            "[Regla de Deduplicación SIT vs Anuario](../rules/deduplicacion-sit-anuario.md)",
            "[Variable `cdr_id`](../variables/cdr-id.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="catalogo_sit_observaciones",
        slug="catalogo-sit-observaciones",
        csv_name="catalogo_sit_observaciones.csv",
        parquet_name="catalogo_sit_observaciones.parquet",
        title="Observaciones Normalizadas del Catálogo Estadístico SIT GAMLP",
        description=(
            "Tabla larga normalizada con las observaciones numéricas del Portal Estadístico SIT "
            "del GAMLP tras deduplicación estricta frente al Anuario Estadístico Municipal."
        ),
        domain="estadisticas-municipales",
        accrual_periodicity="P1M",
        tags=["dataset", "observaciones", "sit", "gamlp", "lapaz", "TLP:CLEAR"],
        primary_key=None,
        lineage=[
            {"relation": "prov:wasDerivedFrom", "path": "/datasets/catalogo-sit-indice.md"},
            {"relation": "prov:wasDerivedFrom", "ref": "catalogo-lapaz:index"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "skos:related", "path": "/classifications/capitulos-sit.md"},
            {"predicate": "skos:related", "path": "/classifications/macrodistritos-lapaz.md"},
            {"predicate": "skos:related", "path": "/classifications/distritos-municipales-lapaz.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Contiene las series históricas y proyecciones oficiales en formato largo (`tidy`) "
            "extraídas del Portal Estadístico SIT del GAMLP (`catalogo-lapaz`), unibles al índice "
            "por `cdr_id`. Incluye únicamente los cuadros exclusivos de SIT (`solo_sit`) y las "
            "actualizaciones donde SIT supera limpiamente al Anuario (`codigo_tabla` poblado), "
            "evitando duplicación de observaciones."
        ),
        related_links_md=[
            "[Índice del Catálogo SIT](catalogo-sit-indice.md)",
            "[Emparejamiento SIT vs Anuario](catalogo-sit-crosswalk.md)",
            "[Observaciones del Anuario GAMLP](gamlp-anuario-observaciones.md)",
            "[Regla de Deduplicación SIT vs Anuario](../rules/deduplicacion-sit-anuario.md)",
            "[Variable `cdr_id`](../variables/cdr-id.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="catalogo_sit_crosswalk",
        slug="catalogo-sit-crosswalk",
        csv_name="catalogo_sit_crosswalk.csv",
        parquet_name="catalogo_sit_crosswalk.parquet",
        title="Tabla de Emparejamiento y Deduplicación SIT vs Anuario Estadístico GAMLP",
        description=(
            "Registro auditable de los pares equivalentes entre cuadros del Portal Estadístico "
            "SIT GAMLP y series del Anuario Estadístico Municipal con cobertura comparada y ganador."
        ),
        domain="gobernanza-catalogo",
        accrual_periodicity="P1M",
        tags=["dataset", "crosswalk", "deduplicacion", "sit", "gamlp", "lapaz", "TLP:CLEAR"],
        primary_key="cdr_id",
        lineage=[
            {"relation": "prov:wasDerivedFrom", "path": "/datasets/catalogo-sit-indice.md"},
            {"relation": "prov:wasDerivedFrom", "path": "/datasets/gamlp-anuario-catalogo.md"},
            {"relation": "prov:wasDerivedFrom", "ref": "catalogo-lapaz:index"},
            {
                "relation": "prov:wasDerivedFrom",
                "ref": "gamlp-anuario:datasets/catalogo-anuario-estadistico",
            },
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "skos:related", "path": "/crosswalks/cuadros-sit-a-anuario.md"},
            {"predicate": "skos:related", "path": "/rules/deduplicacion-sit-anuario.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Documenta con detalle de cobertura temporal, número de filas, método de emparejamiento "
            "(`dab_id` o `titulo_normalizado`) y motivo de resolución todos los pares equivalentes "
            "entre el Catálogo SIT y el Anuario Estadístico Municipal. La vista formal XKOS reside "
            "en [Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md)."
        ),
        related_links_md=[
            "[Crosswalk XKOS Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md)",
            "[Regla de Deduplicación SIT vs Anuario](../rules/deduplicacion-sit-anuario.md)",
            "[Índice del Catálogo SIT](catalogo-sit-indice.md)",
            "[Catálogo del Anuario GAMLP](gamlp-anuario-catalogo.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="dataton_base_digital",
        slug="dataton-base-digital",
        csv_name="dataton_base_digital.csv",
        parquet_name="dataton_base_digital.parquet",
        title="Base Digital, Conectividad y Censos 2012 del Datatón Urbano Punto Cero",
        description=(
            "Series normalizadas de telefonía fija, fibra óptica, kioscos electrónicos, ciudadanía "
            "digital y CPV 2012 del Datatón La Paz Punto Cero con separación territorial estricta."
        ),
        domain="conectividad-digital",
        accrual_periodicity="P1Y",
        tags=["dataset", "dataton", "digital", "conectividad", "cpv-2012", "lapaz", "TLP:CLEAR"],
        primary_key=None,
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "dataton-lapaz:README.md"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "skos:related", "path": "/classifications/desafios-u4ssc.md"},
            {"predicate": "skos:related", "path": "/datasets/dataton-metas-u4ssc.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Integra series de infraestructura TIC y Ciudadanía Digital (contexto `nacional` y "
            "`departamental`, explicitando la ausencia de desagregación municipal `020101` en las "
            "fuentes crudas D1) junto con indicadores municipales `020101` del Censo 2012 (D3). "
            "Corrige errores OCR y decimales con coma preservando las advertencias de comparabilidad."
        ),
        related_links_md=[
            "[Metas U4SSC del Datatón](dataton-metas-u4ssc.md)",
            "[Scorecard de Desafíos D1–D5](dataton-desafios-scorecard.md)",
            "[Clasificación de Desafíos U4SSC](../classifications/desafios-u4ssc.md)",
            "[Computación de Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="dataton_educacion_urbana",
        slug="dataton-educacion-urbana",
        csv_name="dataton_educacion_urbana.csv",
        parquet_name="dataton_educacion_urbana.parquet",
        title="Unidades Educativas de La Paz — Desafío D5 (BD EDU DAT)",
        description=(
            "Directorio normalizado de establecimientos educativos de La Paz (infraestructura 2024 "
            "y relevamiento UE) con geocodificación validada, jerarquía reconciliada y cero PII."
        ),
        domain="educacion-urbana",
        accrual_periodicity="P1Y",
        tags=["dataset", "dataton", "educacion", "d5", "geoespacial", "lapaz", "TLP:CLEAR"],
        primary_key=None,
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "dataton-lapaz:README.md"},
            {"relation": "prov:used", "path": "/datasets/territorio-distritos.md"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "skos:related", "path": "/classifications/desafios-u4ssc.md"},
            {"predicate": "skos:related", "path": "/classifications/macrodistritos-lapaz.md"},
            {"predicate": "skos:related", "path": "/classifications/distritos-municipales-lapaz.md"},
        ],
        extra_remote_distributions=[
            {
                "ref": f"{RAW_REPO_BASE_URL}/data/geo/unidades_educativas.geojson",
                "format": "geojson",
                "media_type": "application/geo+json",
            }
        ],
        summary_prose=(
            "Fusiona las tablas `infraestructuras_2024` y `relevamiento_ue` del Desafío D5 del "
            "Datatón Urbano Punto Cero con **cero datos personales (PII)**, normalización de "
            "coordenadas DMS/decimales, validación estricta punto en polígono (`geo_validado`) y "
            "reconciliación jerárquica Macrodistrito→Distrito. La capa puntual segura se publica "
            "como distribución remota GeoJSON (`EPSG:4326`, coordenadas redondeadas a 5 decimales)."
        ),
        related_links_md=[
            "[Regla de Privacidad y Reconciliación D5](../rules/privacidad-educacion-d5.md)",
            "[Variable Código SIE](../variables/codigo-sie.md)",
            "[Territorio Macrodistritos](territorio-macrodistritos.md)",
            "[Territorio Distritos Municipales](territorio-distritos.md)",
            "[Scorecard de Desafíos D1–D5](dataton-desafios-scorecard.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="dataton_metas_u4ssc",
        slug="dataton-metas-u4ssc",
        csv_name="dataton_metas_u4ssc.csv",
        parquet_name="dataton_metas_u4ssc.parquet",
        title="Matriz de Metas U4SSC y Fichas Educativas del Datatón Punto Cero",
        description=(
            "Seguimiento normalizado de las metas U4SSC (D1–D4) y fichas educativas (D5) cruzadas "
            "contra el Anuario GAMLP y el Catálogo SIT con tope automático de preparación 0..5."
        ),
        domain="metas-u4ssc",
        accrual_periodicity="P1M",
        tags=["dataset", "dataton", "u4ssc", "metas", "gobernanza", "lapaz", "TLP:CLEAR"],
        primary_key="meta_id",
        lineage=[
            {"relation": "prov:wasDerivedFrom", "ref": "dataton-lapaz:README.md"},
            {"relation": "prov:used", "path": "/datasets/gamlp-anuario-catalogo.md"},
            {"relation": "prov:used", "path": "/datasets/catalogo-sit-indice.md"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "dct:conformsTo", "path": "/classifications/desafios-u4ssc.md"},
            {"predicate": "skos:related", "path": "/rules/escala-preparacion-dataton.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Evalúa cada meta del Datatón Urbano Punto Cero (`D1-01..D5-03`) en tres estados "
            "explícitos (`con_datos`, `fuente_candidata` o `brecha`) cruzando tanto el Anuario "
            "Estadístico GAMLP como el índice completo del Catálogo SIT. Todos los niveles "
            "automáticos cumplen `nivel_actual <= 5` y mantienen `revision_humana_pendiente=True`."
        ),
        related_links_md=[
            "[Scorecard de Desafíos D1–D5](dataton-desafios-scorecard.md)",
            "[Clasificación de Desafíos U4SSC](../classifications/desafios-u4ssc.md)",
            "[Regla de Escala de Preparación Datatón](../rules/escala-preparacion-dataton.md)",
            "[Computación de Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md)",
            "[Variable Estado de Cobertura U4SSC](../variables/estado-cobertura-u4ssc.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
    DatasetConfig(
        dataset_id="dataton_desafios_scorecard",
        slug="dataton-desafios-scorecard",
        csv_name="dataton_desafios_scorecard.csv",
        parquet_name="dataton_desafios_scorecard.parquet",
        title="Scorecard de Preparación de Datos por Desafío D1–D5 (Datatón Punto Cero)",
        description=(
            "Tablero resumen de los 5 desafíos del Datatón Urbano Punto Cero con conteos de "
            "cobertura, 8 dimensiones de calidad antes/después y tope automático de nivel 0..5."
        ),
        domain="metas-u4ssc",
        accrual_periodicity="P1M",
        tags=["dataset", "dataton", "u4ssc", "scorecard", "calidad-datos", "lapaz", "TLP:CLEAR"],
        primary_key="desafio",
        lineage=[
            {"relation": "prov:wasDerivedFrom", "path": "/datasets/dataton-metas-u4ssc.md"},
            {"relation": "prov:wasDerivedFrom", "ref": "dataton-lapaz:README.md"},
        ],
        relations=[
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "dct:spatial", "ref": "ine-dpa:municipios"},
            {"predicate": "dct:conformsTo", "path": "/classifications/desafios-u4ssc.md"},
            {"predicate": "skos:related", "path": "/rules/escala-preparacion-dataton.md"},
        ],
        extra_remote_distributions=[],
        summary_prose=(
            "Resume el progreso verificable de los **5 desafíos** (`D1..D5`) en ocho dimensiones "
            "medidas (`completitud`, `validez`, `unicidad`, `consistencia`, `territorialidad`, "
            "`documentación`, `trazabilidad` y `accesibilidad`), comparando línea base vs corte "
            "actual con tope automático `0..5` y revisión humana obligatoria para `6..7`."
        ),
        related_links_md=[
            "[Metas U4SSC del Datatón](dataton-metas-u4ssc.md)",
            "[Clasificación de Desafíos U4SSC](../classifications/desafios-u4ssc.md)",
            "[Regla de Escala de Preparación Datatón](../rules/escala-preparacion-dataton.md)",
            "[Computación de Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md)",
            "[Variable Nivel de Preparación Datatón](../variables/nivel-preparacion-dataton.md)",
            "[Índice de Variables](../variables/index.md)",
        ],
    ),
]


def _resolve_dataset_texts(
    cfg: DatasetConfig,
    csv_rows_by_id: dict[str, list[dict[str, str]]],
    recon: dict[str, Any],
) -> tuple[str, str]:
    """Interpolate dynamic dataset descriptions and summary prose from live snapshot data."""
    if cfg.dataset_id == "territorio_macrodistritos":
        sur_corrs = recon.get("geo", {}).get("geodesic_area_corrections", [])
        sur0 = sur_corrs[0] if sur_corrs else {}
        raw_ha = float(sur0.get("raw_ha", 2305.0))
        geo_ha = float(sur0.get("geodesic_ha", 4784.77))
        raw_str = _fmt_es_int(int(raw_ha)) if raw_ha.is_integer() else _fmt_es_float(raw_ha, 2)
        geo_str = _fmt_es_float(geo_ha, 2)
        macro_rows = csv_rows_by_id.get("territorio_macrodistritos", [])
        n_macros = len(macro_rows) or 9
        ue_total = sum(
            int(r["unidades_educativas"]) for r in macro_rows if r.get("unidades_educativas")
        )
        est_total = sum(
            int(r["estudiantes_2024"]) for r in macro_rows if r.get("estudiantes_2024")
        )
        edu_clause = (
            f" e indicadores educativos D5 ({_fmt_es_int(ue_total)} UEs activas, "
            f"{_fmt_es_int(est_total)} estudiantes 2024, cobertura de internet y laboratorio)"
            if ue_total > 0
            else ""
        )
        summary = (
            f"Integra atributos oficiales de los **{n_macros} Macrodistritos** (`lapaz:macrodistritos_2020`), "
            "superficie geodésica real calculada sobre geometrías WGS84 sin simplificar (corrigiendo "
            f"el atributo bruto de Sur de {raw_str} ha a {geo_str} ha), agregados espaciales verificados "
            "por punto en polígono (SEPREC, ASFI, robos 2025, estaciones de combustible, Mi Teleférico, "
            f"oficinas de justicia, ofertas inmobiliarias y monitoreo de aire){edu_clause}. La capa vectorial "
            "estática correspondiente se referencia como distribución remota TopoJSON (`EPSG:4326`)."
        )
        return cfg.description, summary

    if cfg.dataset_id == "territorio_distritos":
        dist_rows = csv_rows_by_id.get("territorio_distritos", [])
        n_dist = len(dist_rows) or 23
        ue_total = sum(
            int(r["unidades_educativas"]) for r in dist_rows if r.get("unidades_educativas")
        )
        est_total = sum(
            int(r["estudiantes_2024"]) for r in dist_rows if r.get("estudiantes_2024")
        )
        edu_clause = (
            f", incluyendo agregados educativos D5 ({_fmt_es_int(ue_total)} UEs activas, "
            f"{_fmt_es_int(est_total)} estudiantes 2024, porcentaje con internet y laboratorio)"
            if ue_total > 0
            else ""
        )
        summary = (
            f"Documenta los **{n_dist} Distritos Municipales** oficiales (`sit:distritos2016`, Ley 166/2016), "
            "su relación jerárquica con los 9 Macrodistritos y Subalcaldías, su superficie geodésica "
            f"real en hectáreas y los conteos espaciales federados{edu_clause}. No debe confundirse con los "
            "distritos catastrales de 42 zonas registrados en las series catastrales del GAMLP."
        )
        return cfg.description, summary

    if cfg.dataset_id == "catalogo_sit_indice":
        idx_rows = csv_rows_by_id.get("catalogo_sit_indice", [])
        total = len(idx_rows)
        winners = Counter(r.get("dedup_fuente_ganadora", "").strip() for r in idx_rows)
        tasas = sum(1 for r in idx_rows if r.get("es_tasa_no_aditiva", "").lower() == "true")
        desc = (
            f"Inventario canónico de {total} cuadros del Portal Estadístico SIT GAMLP "
            "conciliado contra el Anuario Estadístico Municipal con banderas de calidad y deduplicación."
        )
        summary = (
            f"Consolida **{total} cuadros** (`solo_sit={winners.get('solo_sit', 0)}`, "
            f"`sit={winners.get('sit', 0)}`, `anuario={winners.get('anuario', 0)}`, "
            f"`solo_anuario={winners.get('solo_anuario', 0)}`), identificando **{tasas}** cuadros "
            "con medidas no aditivas (`es_tasa_no_aditiva=True`) y exponiendo la trazabilidad de "
            "calidad y capítulo editorial del portal SIT."
        )
        return desc, summary

    if cfg.dataset_id == "catalogo_sit_observaciones":
        obs_rows = csv_rows_by_id.get("catalogo_sit_observaciones", [])
        n_obs = len(obs_rows)
        sit_winners = len({r["codigo_tabla"] for r in obs_rows if r.get("codigo_tabla")})
        desc = (
            f"Tabla larga normalizada con {_fmt_es_int(n_obs)} observaciones numéricas del Portal "
            "Estadístico SIT del GAMLP tras deduplicación estricta frente al Anuario Estadístico Municipal."
        )
        summary = (
            f"Contiene **{_fmt_es_int(n_obs)} observaciones** normalizadas en formato largo (`tidy`) "
            "extraídas de `catalogo-lapaz`, unibles al índice por `cdr_id`. Incluye los cuadros "
            f"exclusivos de SIT (`solo_sit`) y las **{sit_winners}** actualizaciones limpias donde "
            "SIT supera al Anuario (`codigo_tabla` poblado), sin duplicar observaciones."
        )
        return desc, summary

    if cfg.dataset_id == "catalogo_sit_crosswalk":
        cw_rows = csv_rows_by_id.get("catalogo_sit_crosswalk", [])
        total = len(cw_rows)
        winners = Counter(r.get("dedup_fuente_ganadora", "").strip() for r in cw_rows)
        methods = Counter(r.get("match_method", "").strip() for r in cw_rows)
        desc = (
            f"Registro auditable de {total} pares equivalentes entre cuadros del Portal Estadístico "
            "SIT GAMLP y series del Anuario Estadístico Municipal con cobertura comparada y ganador."
        )
        summary = (
            f"Documenta los **{total} pares equivalentes** entre el Catálogo SIT y el Anuario "
            f"Estadístico (`dab_id={methods.get('dab_id', 0)}`, "
            f"`titulo_normalizado={methods.get('titulo_normalizado', 0)}`), con ganadores "
            f"`sit={winners.get('sit', 0)}` y `anuario={winners.get('anuario', 0)}`. La tabla "
            "formal XKOS reside en [Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md)."
        )
        return desc, summary

    if cfg.dataset_id == "dataton_base_digital":
        bd_rows = csv_rows_by_id.get("dataton_base_digital", [])
        total = len(bd_rows)
        levels = Counter(r.get("nivel_territorial", "").strip() for r in bd_rows)
        desc = (
            f"Series normalizadas ({total} filas) de conectividad TIC, ciudadanía digital y CPV 2012 "
            "del Datatón La Paz Punto Cero con separación territorial estricta."
        )
        summary = (
            f"Integra **{total} observaciones** separadas explícitamente por ámbito territorial "
            f"(`nacional={levels.get('nacional', 0)}`, `departamental={levels.get('departamental', 0)}`, "
            f"`municipal={levels.get('municipal', 0)}`), explicitando que los registros D1 crudos no "
            "presentan desagregación municipal `020101`."
        )
        return desc, summary

    if cfg.dataset_id == "dataton_educacion_urbana":
        ed_rows = csv_rows_by_id.get("dataton_educacion_urbana", [])
        total = len(ed_rows)
        d5_geo = recon.get("dataton", {}).get("d5_geocoding", {})
        pii_hits = int(recon.get("dataton", {}).get("pii_check", {}).get("total_hits", 0))
        geo_ok = int(d5_geo.get("geo_validado_count", sum(1 for r in ed_rows if r.get("geo_validado", "").lower() == "true")))
        reconciled = int(d5_geo.get("macro_dist_reconciled", 0))
        desc = (
            f"Directorio normalizado de {total} establecimientos educativos de La Paz (infraestructura 2024 "
            "y relevamiento UE) con geocodificación validada, jerarquía reconciliada y cero PII."
        )
        summary = (
            f"Fusiona `infraestructuras_2024` y `relevamiento_ue` en **{total} establecimientos** con "
            f"`{pii_hits}` hallazgos PII, **{geo_ok}** ubicaciones estrictamente dentro de polígonos "
            f"oficiales TopoJSON (`geo_validado=True`) y **{reconciled}** discrepancias Macrodistrito→Distrito "
            "reconciliadas. La capa puntual segura se publica como distribución remota GeoJSON (`EPSG:4326`)."
        )
        return desc, summary

    if cfg.dataset_id == "dataton_metas_u4ssc":
        m_rows = csv_rows_by_id.get("dataton_metas_u4ssc", [])
        total = len(m_rows)
        counts = Counter(r.get("estado_cobertura", "").strip() for r in m_rows)
        desc = (
            f"Seguimiento normalizado de {total} metas U4SSC (D1–D4) y fichas educativas (D5) cruzadas "
            "contra el Anuario GAMLP y el Catálogo SIT con tope automático de preparación 0..5."
        )
        summary = (
            f"Evalúa las **{total} metas** del Datatón Urbano Punto Cero (`con_datos={counts.get('con_datos', 0)}`, "
            f"`fuente_candidata={counts.get('fuente_candidata', 0)}`, `brecha={counts.get('brecha', 0)}`) "
            "cruzando tanto `gamlp_catalogo` como `catalogo_sit_indice`. Todos los niveles automáticos "
            "respetan el tope `nivel_actual <= 5` con `revision_humana_pendiente=True`."
        )
        return desc, summary

    if cfg.dataset_id == "dataton_desafios_scorecard":
        sc_rows = csv_rows_by_id.get("dataton_desafios_scorecard", [])
        total = len(sc_rows)
        max_lvl = max((int(r["nivel_actual"]) for r in sc_rows if r.get("nivel_actual")), default=0)
        desc = (
            f"Tablero resumen de los {total} desafíos del Datatón Urbano Punto Cero con conteos de "
            "cobertura, 8 dimensiones de calidad antes/después y tope automático de nivel 0..5."
        )
        summary = (
            f"Resume el avance verificable de los **{total} desafíos** (`D1..D5`) en ocho dimensiones "
            f"de calidad (nivel máximo automático actual `{max_lvl} <= 5`; los niveles `6..7` exigen "
            "revisión institucional humana)."
        )
        return desc, summary

    if cfg.dataset_id == "calidad_aire_estaciones":
        est_rows = csv_rows_by_id.get("calidad_aire_estaciones", [])
        air_recon = recon.get("air_quality", {})
        n_stations = len(est_rows) or int(air_recon.get("stations_count", 3))
        total_obs = int(
            air_recon.get("total_lapaz_observations")
            or sum(int(r["observaciones"]) for r in est_rows if r.get("observaciones"))
        )
        snaps = air_recon.get("spatial_snaps", [])
        snap_clause = ""
        if snaps:
            s0 = snaps[0]
            dist_str = _fmt_es_float(float(s0.get("distance_m", 0.0)), 1)
            snap_distrito = s0.get("snapped_to_distrito", "Distrito 19")
            snap_clause = (
                f" (incluyendo el ajuste documentado de {dist_str} m de la estación SIARH al {snap_distrito})"
            )
        desc = (
            f"Directorio georreferenciado de las {n_stations} estaciones verificadas de monitoreo del Índice "
            "de Calidad del Aire (ICA) en el Municipio de Nuestra Señora de La Paz."
        )
        summary = (
            f"Registra las **{n_stations} estaciones verificadas** de monitoreo ambiental en La Paz derivadas "
            f"de {_fmt_es_int(total_obs)} observaciones reales de ICA (GAMLP Garaje Municipal, GAMLP Hospital Los Pinos "
            f"y SIARH Zona Sur). Documenta coordenadas WGS84, adscripción territorial a Macrodistrito "
            f"y Distrito{snap_clause}, cobertura temporal y estadísticas resumen de ICA."
        )
        return desc, summary

    if cfg.dataset_id == "calidad_aire_mensual":
        est_rows = csv_rows_by_id.get("calidad_aire_estaciones", [])
        n_stations = len(est_rows) or int(recon.get("air_quality", {}).get("stations_count", 3))
        desc = (
            "Agregación mensual histórica del Índice de Calidad del Aire (ICA promedio, máximo, "
            f"días medidos y categoría) para las {n_stations} estaciones verificadas de La Paz."
        )
        return desc, cfg.summary_prose

    if cfg.dataset_id == "federado_indicadores":
        fed_recon = recon.get("federated", {})
        src_status = fed_recon.get("source_status", {})
        sources_attempted = int(fed_recon.get("sources_attempted", len(src_status)))
        sources_ok = sum(
            1 for info in src_status.values() if isinstance(info, dict) and info.get("status") == "ok"
        )
        desc = (
            f"Indicadores estadísticos integrados desde {sources_ok} de {sources_attempted} fuentes públicas "
            "evaluadas del ecosistema datos-bo y repositorios hermanos para el Municipio de La Paz (020101) "
            "con etiquetado explícito de contexto departamental."
        )
        return desc, cfg.summary_prose

    if cfg.dataset_id == "fuentes_catalogo":
        f_rows = csv_rows_by_id.get("fuentes_catalogo", [])
        total = len(f_rows)
        counts = Counter(r.get("estado", "").strip() for r in f_rows)
        n_ing = counts.get("ingestado", 0)
        n_dept = counts.get("contexto_departamental", 0)
        n_solo = counts.get("solo_catalogo", 0)
        desc = (
            f"Registro transparente de las {total} fuentes auditadas del ecosistema datos-bo, GAMLP y "
            "repositorios hermanos, distinguiendo fuentes ingestadas, contexto departamental y solo catálogo."
        )
        summary = (
            f"Documenta con transparencia el estado de disponibilidad de las **{total} fuentes** "
            f"relevantes para La Paz ({n_ing} `ingestado`, {n_dept} `contexto_departamental` y "
            f"{n_solo} `solo_catalogo`), incluyendo enlaces externos y motivo técnico cuando una "
            "fuente requiere autenticación externa o presenta indisponibilidad upstream, garantizando "
            "cero datos simulados."
        )
        return desc, summary

    return cfg.description, cfg.summary_prose


def _derive_dataset_temporal_bounds(
    dataset_id: str,
    rows: list[dict[str, str]],
    generated_at_iso: str,
) -> tuple[str, str]:
    end_year = generated_at_iso[:4]
    default_end = f"{end_year}-12-31"
    if dataset_id in {"gamlp_catalogo", "catalogo_sit_indice"}:
        mins = [int(r["anio_min"]) for r in rows if r.get("anio_min")]
        maxs = [int(r["anio_max"]) for r in rows if r.get("anio_max")]
        return f"{min(mins):04d}-01-01", f"{max(maxs):04d}-12-31"
    if dataset_id in {"gamlp_observaciones", "catalogo_sit_observaciones", "dataton_base_digital"}:
        years = [int(r["anio"]) for r in rows if r.get("anio")]
        return f"{min(years):04d}-01-01", f"{max(years):04d}-12-31"
    if dataset_id == "catalogo_sit_crosswalk":
        mins = [
            int(r[col])
            for r in rows
            for col in ("sit_anio_min", "anuario_anio_min")
            if r.get(col)
        ]
        maxs = [
            int(r[col])
            for r in rows
            for col in ("sit_anio_max", "anuario_anio_max")
            if r.get(col)
        ]
        return f"{min(mins):04d}-01-01", f"{max(maxs):04d}-12-31"
    if dataset_id == "dataton_educacion_urbana":
        return "2024-01-01", "2024-12-31"
    if dataset_id == "dataton_metas_u4ssc":
        return "2026-01-01", default_end
    if dataset_id == "dataton_desafios_scorecard":
        dates = sorted(r["fecha_linea_base"] for r in rows if r.get("fecha_linea_base"))
        return (dates[0] if dates else "2026-01-01"), default_end
    if dataset_id == "territorio_macrodistritos":
        return "2020-01-01", default_end
    if dataset_id == "territorio_distritos":
        return "2016-01-01", default_end
    if dataset_id == "calidad_aire_estaciones":
        fmins = sorted(r["fecha_min"] for r in rows if r.get("fecha_min"))
        fmaxs = sorted(r["fecha_max"] for r in rows if r.get("fecha_max"))
        return fmins[0], fmaxs[-1]
    if dataset_id == "calidad_aire_mensual":
        ym = sorted((int(r["anio"]), int(r["mes"])) for r in rows if r.get("anio") and r.get("mes"))
        y0, m0 = ym[0]
        y1, m1 = ym[-1]
        # Last day of month m1
        next_m = datetime(y1 + (1 if m1 == 12 else 0), 1 if m1 == 12 else m1 + 1, 1, tzinfo=timezone.utc)
        last_day = (next_m.toordinal() - 1)
        end_date = datetime.fromordinal(last_day).strftime("%Y-%m-%d")
        return f"{y0:04d}-{m0:02d}-01", end_date
    if dataset_id == "federado_indicadores":
        years = [int(r["anio"]) for r in rows if r.get("anio")]
        return f"{min(years):04d}-01-01", f"{max(years):04d}-12-31"
    if dataset_id == "fuentes_catalogo":
        years: list[int] = []
        for r in rows:
            cov = r.get("cobertura_temporal", "")
            for tok in cov.replace("–", "-").split("-"):
                tok = tok.strip()
                if len(tok) == 4 and tok.isdigit():
                    years.append(int(tok))
        if years:
            return f"{min(years):04d}-01-01", f"{max(years):04d}-12-31"
        return "1975-01-01", default_end
    return "2020-01-01", default_end


def _build_dataset_schema_json(
    cfg: DatasetConfig,
    rows: list[dict[str, str]],
) -> dict[str, Any]:
    arrow_schema = DATASET_SCHEMAS[cfg.dataset_id]
    col_descs = FIELD_DESCRIPTIONS[cfg.dataset_id]
    fields: list[dict[str, Any]] = []
    for pa_field in arrow_schema:
        name = pa_field.name
        ts_type = _arrow_to_tableschema_type(pa_field.type, name)
        has_empty = any((r.get(name, "") == "") for r in rows)
        constraints: dict[str, Any] = {"required": not has_empty}
        if cfg.primary_key == name:
            constraints["unique"] = True
        if name == "categoria_id":
            constraints["minimum"] = 1
            constraints["maximum"] = 9
        elif name == "mes":
            constraints["minimum"] = 1
            constraints["maximum"] = 12
        elif name == "capitulo":
            constraints["minimum"] = 1
            constraints["maximum"] = 4
        elif name in {"nivel_antes", "nivel_actual"}:
            constraints["minimum"] = 0
            constraints["maximum"] = 7
        elif name == "estado_cobertura":
            constraints["enum"] = ["con_datos", "fuente_candidata", "brecha"]
        elif name == "dedup_fuente_ganadora":
            constraints["enum"] = ["sit", "anuario", "solo_sit", "solo_anuario"]
        elif name == "match_method":
            constraints["enum"] = ["dab_id", "titulo_normalizado"]
        fields.append(
            {
                "name": name,
                "type": ts_type,
                "description": col_descs[name],
                "constraints": constraints,
            }
        )
    schema_obj: dict[str, Any] = {
        "$schema": TABLE_SCHEMA_META,
        "missingValues": [""],
        "fields": fields,
    }
    if cfg.primary_key is not None:
        schema_obj["primaryKey"] = cfg.primary_key
    return schema_obj


def _build_dataset_odcs_yaml(
    cfg: DatasetConfig,
    rows: list[dict[str, str]],
    description: str | None = None,
) -> dict[str, Any]:
    arrow_schema = DATASET_SCHEMAS[cfg.dataset_id]
    col_descs = FIELD_DESCRIPTIONS[cfg.dataset_id]
    pk_set = (
        {cfg.primary_key}
        if isinstance(cfg.primary_key, str)
        else set(cfg.primary_key or [])
    )
    properties: list[dict[str, Any]] = []
    for pa_field in arrow_schema:
        name = pa_field.name
        has_empty = any((r.get(name, "") == "") for r in rows)
        prop: dict[str, Any] = {
            "name": name,
            "logicalType": _arrow_to_odcs_type(pa_field.type, name),
            "required": not has_empty,
            "description": col_descs[name],
        }
        if name in pk_set:
            prop["primaryKey"] = True
        properties.append(prop)

    return {
        "apiVersion": "v3.2.0",
        "kind": "DataContract",
        "id": f"{cfg.slug}-v1",
        "name": cfg.title,
        "version": "1.0.0",
        "status": "active",
        "domain": cfg.domain,
        "dataProduct": "lapaz-datos-020101",
        "schema": [
            {
                "name": cfg.slug,
                "physicalType": "csv",
                "description": description if description is not None else cfg.description,
                "properties": properties,
            }
        ],
        "slaProperties": [
            {
                "property": "freshness",
                "value": "P7D",
                "unit": "ISO8601",
                "description": (
                    "Refresco automatizado semanal mediante GitHub Actions con preservación "
                    "transaccional de instantáneas normalizadas."
                ),
            }
        ],
    }


def _build_access_sidecar(
    concept_id: str,
    resource_id: str,
    distribution_ref: str,
    contract_ref: str,
    byte_size: int,
) -> dict[str, Any]:
    return {
        "schema_version": "0.4",
        "concept_id": concept_id,
        "resources": [
            {
                "id": resource_id,
                "access_kind": "tabular-descriptor",
                "distribution_ref": distribution_ref,
                "contract_ref": contract_ref,
                "connector_id": "duckdb-tabular",
                "capabilities": ["select", "filter"],
                "max_bytes_hint": _compute_max_bytes_hint(byte_size),
            }
        ],
    }


def _build_policy_sidecar(concept_id: str) -> dict[str, Any]:
    return {
        "schema_version": "0.3",
        "concept_id": concept_id,
        "authoritative": False,
        "access_tier_hint": "L0",
        "client_guardrails": {
            "allow_external_llm_context": True,
            "has_personal_data": False,
        },
    }


def _build_classification_specs(
    macro_rows: list[dict[str, str]],
    dist_rows: list[dict[str, str]],
    gamlp_cat_rows: list[dict[str, str]],
    fuentes_cat_rows: list[dict[str, str]],
    dataton_desafios_rows: list[dict[str, str]] | None = None,
    catalogo_sit_indice_rows: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    # 1. macrodistritos-lapaz (9 rows)
    cls_macro_rows: list[dict[str, Any]] = []
    for r in sorted(macro_rows, key=lambda x: int(x["macrodistrito_codigo"])):
        cod = r["macrodistrito_codigo"]
        ha = float(r["superficie_ha"])
        ha_raw = float(r["superficie_ha_raw"])
        note = (
            f"Superficie geodésica corregida ({ha:.2f} ha frente a atributo bruto {ha_raw:.1f} ha)."
            if abs(ha - ha_raw) > 50.0
            else f"Superficie geodésica WGS84: {ha:.2f} ha ({r['tipo']})."
        )
        cls_macro_rows.append(
            {
                "code": cod,
                "label": r["macrodistrito_nombre"],
                "parent_code": "020101",
                "tipo": r["tipo"],
                "superficie_ha": r["superficie_ha"],
                "num_distritos": r["num_distritos"],
                "valid_from": "2020-01-01",
                "valid_to": "",
                "notes": note,
            }
        )

    # 2. distritos-municipales-lapaz (23 rows)
    cls_dist_rows: list[dict[str, Any]] = []
    for r in sorted(dist_rows, key=lambda x: int(x["distrito_codigo"])):
        cls_dist_rows.append(
            {
                "code": r["distrito_codigo"],
                "label": r["distrito_nombre"],
                "parent_code": r["macrodistrito_codigo"],
                "subalcaldia": r["subalcaldia"],
                "tipo": r["tipo"],
                "superficie_ha": r["superficie_ha"],
                "valid_from": "2016-01-01",
                "valid_to": "",
                "notes": (
                    f"Ley Municipal Autonómica 166/2016; Macrodistrito {r['macrodistrito_nombre']} "
                    f"({r['subalcaldia']})."
                ),
            }
        )

    # 3. categorias-tematicas (9 rows)
    cat_counts = Counter(int(r["categoria_id"]) for r in gamlp_cat_rows)
    cls_cat_rows: list[dict[str, Any]] = []
    for cid in sorted(CATEGORIAS_TEMATICAS):
        cat_n = cat_counts.get(cid, 0)
        cat_series_word = "serie canónica activa" if cat_n == 1 else "series canónicas activas"
        note = f"{cat_n} {cat_series_word} en el Anuario GAMLP."
        if cid == 9:
            note += " Incluye 3.01.01.02.08.csv (dab_id=59/160) reclasificada desde categoría 4."
        cls_cat_rows.append(
            {
                "code": str(cid),
                "label": CATEGORIAS_TEMATICAS[cid],
                "parent_code": "",
                "valid_from": "2023-09-20",
                "valid_to": "",
                "notes": note,
            }
        )

    # 4. fuentes-institucionales-gamlp (canonical codes + any new institutional code in gamlp_catalogo.csv)
    inst_mentions: Counter[str] = Counter()
    extra_labels: dict[str, str] = {}
    for r in gamlp_cat_rows:
        fc = r["fuente_codigo"].strip()
        fn = r.get("fuente_nombre", "").strip()
        parts = list(dict.fromkeys(part.strip() for part in fc.split("+") if part.strip()))
        for code in parts:
            inst_mentions[code] += 1
            if code not in FUENTES_INSTITUCIONALES and code not in extra_labels:
                extra_labels[code] = fn if len(parts) == 1 and fn else code

    cls_inst_rows: list[dict[str, Any]] = []
    for code in sorted(FUENTES_INSTITUCIONALES):
        parent = "GAMLP" if code.startswith("GAMLP-") else ""
        mentions = inst_mentions.get(code, 0)
        series_word = "serie" if mentions == 1 else "series"
        note = (
            "Entidad matriz municipal (código paraguas para dependencias GAMLP)."
            if code == "GAMLP"
            else f"Mencionada en {mentions} {series_word} del catálogo GAMLP (incluyendo coautorías divididas por '+')."
        )
        cls_inst_rows.append(
            {
                "code": code,
                "label": FUENTES_INSTITUCIONALES[code],
                "parent_code": parent,
                "valid_from": "2023-09-20",
                "valid_to": "",
                "notes": note,
            }
        )

    extra_inst_codes = sorted(code for code in inst_mentions if code not in FUENTES_INSTITUCIONALES)
    for code in extra_inst_codes:
        parent = "GAMLP" if code.startswith("GAMLP-") else ""
        mentions = inst_mentions.get(code, 0)
        series_word = "serie" if mentions == 1 else "series"
        cls_inst_rows.append(
            {
                "code": code,
                "label": extra_labels.get(code, code),
                "parent_code": parent,
                "valid_from": "2024-01-01",
                "valid_to": "",
                "notes": (
                    f"Entidad detectada dinámicamente en {mentions} {series_word} del catálogo GAMLP "
                    "(incluyendo coautorías divididas por '+')."
                ),
            }
        )

    # 5. fuentes-ecosistema (dynamic count from fuentes_catalogo.csv)
    eco_states = Counter(r.get("estado", "").strip() for r in fuentes_cat_rows)
    eco_total = len(fuentes_cat_rows)
    eco_ingestado = eco_states.get("ingestado", 0)
    eco_dept = eco_states.get("contexto_departamental", 0)
    eco_solo = eco_states.get("solo_catalogo", 0)
    cls_eco_rows: list[dict[str, Any]] = []
    for r in fuentes_cat_rows:
        note = (
            f"Estado: {r['estado']}; cobertura {r['cobertura_temporal']}; "
            f"registros La Paz: {r['registros_lapaz']}."
        )
        if r.get("motivo_catalogo"):
            note += f" {r['motivo_catalogo']}"
        cls_eco_rows.append(
            {
                "code": r["fuente_id"],
                "label": r["nombre"],
                "parent_code": "",
                "repositorio": r["repositorio"],
                "tema": r["tema"],
                "estado": r["estado"],
                "nivel_territorial": r["nivel_territorial"],
                "valid_from": "2026-01-01",
                "valid_to": "",
                "notes": note,
            }
        )

    return [
        {
            "slug": "macrodistritos-lapaz",
            "title": "Clasificación Oficial de Macrodistritos de Nuestra Señora de La Paz",
            "description": (
                "Lista controlada de los 9 Macrodistritos oficiales (7 urbanos y 2 rurales) "
                "del Municipio de Nuestra Señora de La Paz alineada con lapaz:macrodistritos_2020."
            ),
            "tags": ["classification", "territorio", "macrodistritos", "lapaz", "TLP:CLEAR"],
            "fields": [
                ("code", "string", True, "Código oficial del Macrodistrito (1 a 9)."),
                ("label", "string", True, "Nombre canónico en español del Macrodistrito."),
                ("parent_code", "string", True, "Código INE DPA del municipio contenedor (020101)."),
                ("tipo", "string", True, "Condición territorial del Macrodistrito (Urbano o Rural)."),
                ("superficie_ha", "number", True, "Superficie geodésica oficial corregida en hectáreas."),
                ("num_distritos", "integer", True, "Cantidad de distritos municipales contenidos."),
                ("valid_from", "date", True, "Inicio inclusivo del intervalo de vigencia (ISO 8601)."),
                ("valid_to", "date", False, "Fin exclusivo del intervalo de vigencia (vacío si vigente)."),
                ("notes", "string", True, "Notas metodológicas sobre geometría y vigencia."),
            ],
            "rows": cls_macro_rows,
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/territorio-macrodistritos.md"},
                {"relation": "prov:used", "ref": "geodatos:lapaz_sit/"},
            ],
            "relations": [
                {"predicate": "skos:broader", "ref": "ine-dpa:municipios"},
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Define la lista controlada oficial de los **9 Macrodistritos** del Municipio de "
                "Nuestra Señora de La Paz (`020101`), diferenciando los 7 macrodistritos urbanos "
                "(Cotahuma, Max Paredes, Periférica, San Antonio, Sur, Mallasa y Centro) y los 2 "
                "rurales (Hampaturi y Zongo). Se vincula jerárquicamente con `ine-dpa:municipios` "
                "y con [Distritos Municipales](distritos-municipales-lapaz.md)."
            ),
        },
        {
            "slug": "distritos-municipales-lapaz",
            "title": "Clasificación Oficial de Distritos Municipales de La Paz (Ley 166/2016)",
            "description": (
                "Lista controlada de los 23 Distritos Municipales oficiales de Nuestra Señora de "
                "La Paz conforme a la Ley Municipal Autonómica 166/2016 y sit:distritos2016."
            ),
            "tags": ["classification", "territorio", "distritos", "ley-166-2016", "lapaz", "TLP:CLEAR"],
            "fields": [
                ("code", "string", True, "Código oficial del Distrito Municipal (1 a 23)."),
                ("label", "string", True, "Nombre oficial del Distrito Municipal."),
                ("parent_code", "string", True, "Código oficial (1 a 9) del Macrodistrito padre."),
                ("subalcaldia", "string", True, "Subalcaldía administradora del Distrito."),
                ("tipo", "string", True, "Condición territorial (Urbano o Rural)."),
                ("superficie_ha", "number", True, "Superficie geodésica en hectáreas."),
                ("valid_from", "date", True, "Inicio inclusivo del intervalo de vigencia (ISO 8601)."),
                ("valid_to", "date", False, "Fin exclusivo del intervalo de vigencia (vacío si vigente)."),
                ("notes", "string", True, "Notas jurídicas y territoriales del Distrito."),
            ],
            "rows": cls_dist_rows,
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/territorio-distritos.md"},
                {"relation": "prov:used", "ref": "geodatos:lapaz_sit/"},
            ],
            "relations": [
                {"predicate": "skos:broader", "path": "/classifications/macrodistritos-lapaz.md"},
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Codifica los **23 Distritos Municipales** oficiales vigentes bajo la Ley Municipal "
                "Autonómica 166/2016 (`1..23`). Excluye estrictamente los 42 distritos catastrales "
                "regulados en [Regla de Distritos Catastrales](../rules/regla-distritos-catastrales.md)."
            ),
        },
        {
            "slug": "categorias-tematicas",
            "title": "Clasificación de Categorías Temáticas del Anuario Estadístico GAMLP",
            "description": (
                "Lista controlada de las 9 categorías temáticas canónicas (1 a 9) que estructuran "
                "las 60 series del Anuario Estadístico Municipal del GAMLP."
            ),
            "tags": ["classification", "categorias", "gamlp", "anuario-estadistico", "lapaz", "TLP:CLEAR"],
            "fields": [
                ("code", "string", True, "Código entero (1 a 9) de la categoría temática."),
                ("label", "string", True, "Nombre oficial en español de la categoría temática."),
                ("parent_code", "string", False, "Código padre (vacío en taxonomía plana de primer nivel)."),
                ("valid_from", "date", True, "Inicio inclusivo del intervalo de vigencia (ISO 8601)."),
                ("valid_to", "date", False, "Fin exclusivo del intervalo de vigencia (vacío si vigente)."),
                ("notes", "string", True, "Cobertura de series y notas de reclasificación."),
            ],
            "rows": cls_cat_rows,
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/gamlp-anuario-catalogo.md"},
                {
                    "relation": "prov:used",
                    "ref": "gamlp-anuario:classifications/categorias-tematicas",
                },
            ],
            "relations": [
                {
                    "predicate": "skos:exactMatch",
                    "ref": "gamlp-anuario:classifications/categorias-tematicas",
                },
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Estandariza las **9 categorías temáticas** del Anuario Estadístico Municipal de La Paz "
                "en correspondencia exacta con `datos-abiertos-lapaz`, incorporando la asignación "
                "corregida de `dab_id=59`/`160` en la categoría 9 (*Gestión de Residuos Sólidos*, "
                "ver [Regla de Reclasificación](../rules/reclasificacion-dab59.md))."
            ),
        },
        {
            "slug": "fuentes-institucionales-gamlp",
            "title": "Clasificación de Fuentes Institucionales del Anuario Estadístico GAMLP",
            "description": (
                f"Lista controlada de las {len(cls_inst_rows)} entidades institucionales canónicas (dependencias GAMLP, "
                f"INE y UDAPE) productoras de las {len(gamlp_cat_rows)} series del Anuario Estadístico Municipal."
            ),
            "tags": ["classification", "fuentes", "instituciones", "gamlp", "lapaz", "TLP:CLEAR"],
            "fields": [
                ("code", "string", True, "Código institucional canónico (ej. GAMLP-SMP, INE, UDAPE)."),
                ("label", "string", True, "Nombre institucional oficial completo."),
                ("parent_code", "string", False, "Entidad matriz (GAMLP para unidades municipales; vacío para organismos autónomos)."),
                ("valid_from", "date", True, "Inicio inclusivo del intervalo de vigencia (ISO 8601)."),
                ("valid_to", "date", False, "Fin exclusivo del intervalo de vigencia (vacío si vigente)."),
                ("notes", "string", True, "Participación en series del Anuario incluyendo coautorías."),
            ],
            "rows": cls_inst_rows,
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/gamlp-anuario-catalogo.md"},
                {
                    "relation": "prov:used",
                    "ref": "gamlp-anuario:classifications/fuentes-institucionales",
                },
            ],
            "relations": [
                {
                    "predicate": "skos:exactMatch",
                    "ref": "gamlp-anuario:classifications/fuentes-institucionales",
                },
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                f"Define las **{len(cls_inst_rows)} entidades institucionales canónicas** productoras del Anuario "
                "Estadístico GAMLP. Las cadenas textuales brutas y las combinaciones de coautoría "
                "unidas con `+` en `gamlp_catalogo.csv` se descomponen formalmente mediante "
                "[Normalización de Fuentes GAMLP](../crosswalks/fuentes-gamlp-normalizacion.md)."
            ),
        },
        {
            "slug": "fuentes-ecosistema",
            "title": "Clasificación de Fuentes Auditadas del Ecosistema de Datos de La Paz",
            "description": (
                f"Lista controlada de las {eco_total} fuentes estadísticas, geoespaciales y catálogos del "
                "ecosistema datos-bo y repositorios hermanos evaluados para La Paz (020101)."
            ),
            "tags": ["classification", "fuentes", "datos-bo", "federacion", "lapaz", "TLP:CLEAR"],
            "fields": [
                ("code", "string", True, "Identificador canónico fuente_id en el ecosistema La Paz Datos."),
                ("label", "string", True, "Nombre descriptivo de la fuente o conjunto de datos."),
                ("parent_code", "string", False, "Código padre (vacío en catálogo plano de fuentes)."),
                ("repositorio", "string", True, "Repositorio GitHub o entidad mantenedora."),
                ("tema", "string", True, "Eje temático principal."),
                ("estado", "string", True, "Estado de integración (ingestado, contexto_departamental o solo_catalogo)."),
                ("nivel_territorial", "string", True, "Ámbito territorial principal de la fuente."),
                ("valid_from", "date", True, "Inicio inclusivo del intervalo de vigencia (ISO 8601)."),
                ("valid_to", "date", False, "Fin exclusivo del intervalo de vigencia (vacío si vigente)."),
                ("notes", "string", True, "Cobertura temporal, volumen procesado y estado de acceso."),
            ],
            "rows": cls_eco_rows,
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/catalogo-fuentes-ecosistema.md"},
                {"relation": "prov:used", "ref": "datos-bo:index"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "datos-bo:index"},
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                f"Cataloga las **{eco_total} fuentes del ecosistema** auditadas para el Municipio de Nuestra "
                f"Señora de La Paz (`020101`), distinguiendo {eco_ingestado} fuentes municipales ingestadas, "
                f"{eco_dept} fuentes de contexto departamental explícitamente etiquetadas y {eco_solo} "
                "fuentes registradas como `solo_catalogo` con enlace externo y cero datos inventados."
            ),
        },
        {
            "slug": "desafios-u4ssc",
            "title": "Clasificación de Desafíos U4SSC y Educación del Datatón Punto Cero (D1–D5)",
            "description": (
                "Lista controlada de los 5 desafíos (D1 a D5) del Datatón Urbano Punto Cero La Paz "
                "con metas asociadas, nivel de preparación automático (tope 0..5) y responsable municipal."
            ),
            "tags": ["classification", "dataton", "u4ssc", "desafios", "lapaz", "TLP:CLEAR"],
            "fields": [
                ("code", "string", True, "Código canónico del desafío (D1 a D5)."),
                ("label", "string", True, "Título oficial en español del desafío."),
                ("parent_code", "string", False, "Código padre (vacío en taxonomía plana D1–D5)."),
                ("slug", "string", True, "Identificador estable de URL del desafío."),
                ("tipo_indicadores", "string", True, "Tipo de marco de indicadores del desafío."),
                ("total_indicadores", "integer", True, "Cantidad total de metas o fichas del desafío."),
                ("nivel_actual", "integer", True, "Nivel actual de preparación calculado automáticamente (0 a 5)."),
                ("valid_from", "date", True, "Fecha de inicio de vigencia de la línea base (ISO 8601)."),
                ("valid_to", "date", False, "Fin exclusivo del intervalo de vigencia (vacío si vigente)."),
                ("notes", "string", True, "Resumen de cobertura, nivel nominal, responsable y revisión humana pendiente."),
            ],
            "rows": [
                {
                    "code": r["desafio"],
                    "label": r["titulo"],
                    "parent_code": "",
                    "slug": r["slug"],
                    "tipo_indicadores": r["tipo_indicadores"],
                    "total_indicadores": r["total_indicadores"],
                    "nivel_actual": r["nivel_actual"],
                    "valid_from": r.get("fecha_linea_base") or "2026-10-26",
                    "valid_to": "",
                    "notes": (
                        f"con_datos={r['con_datos']}, fuente_candidata={r['fuente_candidata']}, "
                        f"brecha={r['brecha']}; nivel {r['nivel_antes']}→{r['nivel_actual']} "
                        f"({r['nivel_actual_nombre']}); responsable: {r['responsable']}; "
                        f"revision_humana_pendiente={r['revision_humana_pendiente']}."
                    ),
                }
                for r in sorted(dataton_desafios_rows or [], key=lambda x: x["desafio"])
            ],
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/dataton-desafios-scorecard.md"},
                {"relation": "prov:used", "ref": "dataton-lapaz:README.md"},
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
                {"predicate": "skos:related", "path": "/rules/escala-preparacion-dataton.md"},
            ],
            "prose": (
                "Estandariza los **5 desafíos** (`D1..D5`) del Datatón Urbano Punto Cero La Paz: "
                "D1 (*Base digital*), D2 (*Servicios urbanos inteligentes*), D3 (*Oportunidades y bienestar*), "
                "D4 (*Sostenibilidad y resiliencia*) y D5 (*Educación urbana*). Todos los niveles "
                "automáticos respetan el tope `0..5` (ver [Regla de Escala de Preparación](../rules/escala-preparacion-dataton.md))."
            ),
        },
        {
            "slug": "capitulos-sit",
            "title": "Clasificación de Capítulos Editoriales del Portal Estadístico SIT GAMLP",
            "description": (
                "Lista controlada de los 4 capítulos (1 a 4) que organizan los cuadros del "
                "Portal Estadístico SIT del GAMLP (catalogo-lapaz)."
            ),
            "tags": ["classification", "sit", "capitulos", "gamlp", "lapaz", "TLP:CLEAR"],
            "fields": [
                ("code", "string", True, "Código entero del capítulo SIT (1 a 4)."),
                ("label", "string", True, "Nombre oficial en español del capítulo editorial SIT."),
                ("parent_code", "string", False, "Código padre (vacío en taxonomía plana de primer nivel)."),
                ("cuadros_sit", "integer", True, "Cantidad de cuadros SIT asignados al capítulo."),
                ("valid_from", "date", True, "Inicio inclusivo del intervalo de vigencia (ISO 8601)."),
                ("valid_to", "date", False, "Fin exclusivo del intervalo de vigencia (vacío si vigente)."),
                ("notes", "string", True, "Notas de cobertura y desglose de fuentes ganadoras."),
            ],
            "rows": [
                {
                    "code": cap_code,
                    "label": cap_name,
                    "parent_code": "",
                    "cuadros_sit": sum(
                        1
                        for row in (catalogo_sit_indice_rows or [])
                        if row.get("capitulo", "").strip() == cap_code
                    ),
                    "valid_from": "2023-09-20",
                    "valid_to": "",
                    "notes": (
                        f"{sum(1 for row in (catalogo_sit_indice_rows or []) if row.get('capitulo', '').strip() == cap_code)} "
                        f"cuadros en catalogo_sit_indice "
                        f"(tiene_datos=True: {sum(1 for row in (catalogo_sit_indice_rows or []) if row.get('capitulo', '').strip() == cap_code and row.get('tiene_datos', '').lower() == 'true')})."
                    ),
                }
                for cap_code, cap_name in sorted(
                    {
                        (row["capitulo"].strip(), row["capitulo_nombre"].strip())
                        for row in (catalogo_sit_indice_rows or [])
                        if row.get("capitulo", "").strip()
                    },
                    key=lambda pair: int(pair[0]),
                )
            ],
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/catalogo-sit-indice.md"},
                {"relation": "prov:used", "ref": "catalogo-lapaz:index"},
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
                {"predicate": "skos:related", "path": "/crosswalks/cuadros-sit-a-anuario.md"},
            ],
            "prose": (
                "Codifica los **4 capítulos editoriales** del Portal Estadístico SIT del GAMLP "
                "(`1` Aspectos Generales, `2` Información General, `3` Grandes Cifras y `4` Anexos), "
                "diferenciándolos de las 9 categorías temáticas del Anuario Estadístico "
                "([Categorías Temáticas](categorias-tematicas.md))."
            ),
        },
    ]


def _build_crosswalk_specs(
    macro_rows: list[dict[str, str]],
    dist_rows: list[dict[str, str]],
    gamlp_cat_rows: list[dict[str, str]],
    gamlp_obs_rows: list[dict[str, str]],
    catalogo_sit_cw_rows: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    # 1. distritos-a-macrodistritos (23 rows)
    macro_district_counts = Counter(r["macrodistrito_codigo"] for r in dist_rows)
    cw_dist_macro: list[dict[str, str]] = []
    for r in sorted(dist_rows, key=lambda x: int(x["distrito_codigo"])):
        mcod = r["macrodistrito_codigo"]
        card = "1:1" if macro_district_counts[mcod] == 1 else "N:1"
        cw_dist_macro.append(
            {
                "source_code": r["distrito_codigo"],
                "target_code": mcod,
                "valid_from": "2016-01-01",
                "valid_to": "",
                "cardinality": card,
                "weight": "",
                "rule_ref": "/rules/reparacion-dab133-gremiales.md",
            }
        )

    # 2. codigos-dpa-20101-a-020101 (9 rows)
    dpa_aliases = [
        ("20101", "2010-01-01"),
        ("BO-L:LA_PAZ", "2019-01-01"),
        ("NUESTRA SEÑORA DE LA PAZ", "2010-01-01"),
        ("Nuestra Señora de La Paz", "2010-01-01"),
        ("Municipio de La Paz", "1992-01-01"),
        ("LA PAZ", "2010-01-01"),
        ("La Paz", "2010-01-01"),
        ("la paz", "2020-01-01"),
        ("GOBIERNO AUTÓNOMO MUNICIPAL DE LA PAZ", "2020-01-01"),
    ]
    cw_dpa: list[dict[str, str]] = [
        {
            "source_code": src,
            "target_code": "020101",
            "valid_from": vfrom,
            "valid_to": "",
            "cardinality": "N:1",
            "weight": "",
            "rule_ref": "/rules/pad-codigo-dpa.md",
        }
        for src, vfrom in dpa_aliases
    ]

    # 3. fuentes-gamlp-normalizacion (all 46 raw variants + all '+' composite fuente_codigo values)
    seen_raw_sources: set[str] = set()
    raw_entries: list[tuple[str, str, str]] = []
    for raw_label, canonical_code, is_new in _RAW_FUENTE_VARIANTS:
        src = raw_label.strip()
        if src in seen_raw_sources:
            continue
        seen_raw_sources.add(src)
        vfrom = "2024-01-01" if is_new else "2023-09-20"
        raw_entries.append((src, canonical_code, vfrom))

    # Also ensure any fuente_raw in gamlp_catalogo.csv not yet covered is included dynamically
    for r in gamlp_cat_rows:
        src = r["fuente_raw"].strip()
        if src and src not in seen_raw_sources:
            seen_raw_sources.add(src)
            fc = r["fuente_codigo"].strip()
            raw_entries.append((src, fc, "2024-01-01"))

    # Collect all composite '+' fuente_codigo values (from gamlp_catalogo.csv and _RAW_FUENTE_VARIANTS)
    composite_codes: set[str] = set()
    for _, code, _ in raw_entries:
        if "+" in code:
            composite_codes.add(code)
    for r in gamlp_cat_rows:
        fc = r["fuente_codigo"].strip()
        if "+" in fc:
            composite_codes.add(fc)

    # Count total occurrences of each canonical target across single + co-authored mappings
    all_target_counts: Counter[str] = Counter()
    for _, code, _ in raw_entries:
        for p in dict.fromkeys(part.strip() for part in code.split("+") if part.strip()):
            all_target_counts[p] += 1
    for comp in composite_codes:
        if comp in seen_raw_sources:
            continue
        for p in dict.fromkeys(part.strip() for part in comp.split("+") if part.strip()):
            all_target_counts[p] += 1

    cw_fuentes: list[dict[str, str]] = []
    for src, canonical_code, vfrom in sorted(raw_entries, key=lambda x: (x[0], x[2])):
        parts = list(dict.fromkeys(p.strip() for p in canonical_code.split("+") if p.strip()))
        if not parts:
            continue
        if len(parts) == 1:
            target = parts[0]
            card = "1:1" if all_target_counts[target] == 1 else "N:1"
            cw_fuentes.append(
                {
                    "source_code": src,
                    "target_code": target,
                    "valid_from": vfrom,
                    "valid_to": "",
                    "cardinality": card,
                    "weight": "",
                    "rule_ref": "/rules/normalizacion-gamlp.md",
                }
            )
        else:
            # Equal Decimal weights summing strictly to 1.00
            n = len(parts)
            base_w = (Decimal("1.00") / Decimal(n)).quantize(Decimal("0.01"))
            weights = [base_w] * (n - 1) + [Decimal("1.00") - base_w * (n - 1)]
            for target, w in zip(parts, weights, strict=True):
                cw_fuentes.append(
                    {
                        "source_code": src,
                        "target_code": target,
                        "valid_from": vfrom,
                        "valid_to": "",
                        "cardinality": "M:N",
                        "weight": f"{w:.2f}",
                        "rule_ref": "/rules/normalizacion-gamlp.md",
                    }
                )

    for comp in sorted(composite_codes):
        if comp in seen_raw_sources:
            continue
        parts = list(dict.fromkeys(p.strip() for p in comp.split("+") if p.strip()))
        if not parts:
            continue
        if len(parts) == 1:
            target = parts[0]
            card = "1:1" if all_target_counts[target] == 1 else "N:1"
            cw_fuentes.append(
                {
                    "source_code": comp,
                    "target_code": target,
                    "valid_from": "2023-09-20",
                    "valid_to": "",
                    "cardinality": card,
                    "weight": "",
                    "rule_ref": "/rules/normalizacion-gamlp.md",
                }
            )
        else:
            n = len(parts)
            base_w = (Decimal("1.00") / Decimal(n)).quantize(Decimal("0.01"))
            weights = [base_w] * (n - 1) + [Decimal("1.00") - base_w * (n - 1)]
            for target, w in zip(parts, weights, strict=True):
                cw_fuentes.append(
                    {
                        "source_code": comp,
                        "target_code": target,
                        "valid_from": "2023-09-20",
                        "valid_to": "",
                        "cardinality": "M:N",
                        "weight": f"{w:.2f}",
                        "rule_ref": "/rules/normalizacion-gamlp.md",
                    }
                )

    inst_codes_all = set(FUENTES_INSTITUCIONALES) | {
        r["target_code"] for r in cw_fuentes if r["target_code"]
    }
    n_raw_variants = len(raw_entries)
    n_composites = len(composite_codes)
    comp_list_md = ", ".join(f"`{c}`" for c in sorted(composite_codes))
    n_mn_groups = len(
        {
            (r["source_code"], r["valid_from"])
            for r in cw_fuentes
            if r["cardinality"] == "M:N"
        }
    )

    # 4. macrodistritos-variantes-texto (Title-Case + WFS UPPERCASE + accent variants + 1:0 residuals)
    cw_macro_var: list[dict[str, str]] = []
    seen_macro_src: set[str] = set()
    for r in sorted(macro_rows, key=lambda x: int(x["macrodistrito_codigo"])):
        cod = r["macrodistrito_codigo"]
        name = r["macrodistrito_nombre"]
        variants = [name, name.upper()]
        if cod == "3":
            variants = ["Periférica", "PERIFERICA", "Periferica", "PERIFÉRICA"]
        for var in variants:
            if var not in seen_macro_src:
                seen_macro_src.add(var)
                cw_macro_var.append(
                    {
                        "source_code": var,
                        "target_code": cod,
                        "valid_from": "2020-01-01",
                        "valid_to": "",
                        "cardinality": "N:1",
                        "weight": "",
                        "rule_ref": "/rules/normalizacion-gamlp.md",
                    }
                )

    # Dynamically discover all non-polygon 1:0 residuals from gamlp_observaciones.csv
    residuals = sorted(
        {
            r["unidad_territorial_raw"].strip()
            for r in gamlp_obs_rows
            if r["nivel_territorial"] == "macrodistrito" and not r["macrodistrito_codigo"].strip()
        }
    )
    for res in residuals:
        if res and res not in seen_macro_src:
            seen_macro_src.add(res)
            cw_macro_var.append(
                {
                    "source_code": res,
                    "target_code": "",
                    "valid_from": "2010-01-01",
                    "valid_to": "",
                    "cardinality": "1:0",
                    "weight": "",
                    "rule_ref": "/rules/residuos-territoriales.md",
                }
            )

    return [
        {
            "slug": "distritos-a-macrodistritos",
            "title": "Correspondencia XKOS de Distritos Municipales a Macrodistritos de La Paz",
            "description": (
                "Tabla de correspondencia XKOS que asigna cada uno de los 23 Distritos Municipales "
                "(Ley 166/2016) a su Macrodistrito oficial (1 a 9) sin traslapes temporales."
            ),
            "tags": ["crosswalk", "xkos", "territorio", "distritos", "macrodistritos", "lapaz", "TLP:CLEAR"],
            "rows": cw_dist_macro,
            "lineage": [
                {"relation": "prov:used", "path": "/classifications/distritos-municipales-lapaz.md"},
                {"relation": "prov:used", "path": "/classifications/macrodistritos-lapaz.md"},
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
                {"predicate": "skos:related", "path": "/rules/reparacion-dab133-gremiales.md"},
            ],
            "prose": (
                "Asigna los **23 Distritos Municipales** oficiales (`1..23`) a sus **9 Macrodistritos** "
                "contenedores (`1..9`): 20 correspondencias `N:1` (macrodistritos multidistritales) y "
                "3 correspondencias `1:1` (Mallasa D20, Hampaturi D22 y Zongo D23). Sirve como autoridad "
                "canónica para la regla [Reparación dab_id=133](../rules/reparacion-dab133-gremiales.md)."
            ),
        },
        {
            "slug": "codigos-dpa-20101-a-020101",
            "title": "Correspondencia XKOS de Identificadores Municipales Legacy al Código INE DPA 020101",
            "description": (
                "Tabla de correspondencia XKOS que normaliza códigos sin cero inicial (20101), "
                "claves ISO/OBSCD (BO-L:LA_PAZ) y variantes textuales al código canónico ine-dpa 020101."
            ),
            "tags": ["crosswalk", "xkos", "ine-dpa", "020101", "federacion", "lapaz", "TLP:CLEAR"],
            "rows": cw_dpa,
            "lineage": [
                {"relation": "prov:used", "ref": "ine-dpa:municipios"},
                {"relation": "prov:used", "path": "/datasets/indicadores-federados-020101.md"},
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "ref": "ine-dpa:municipios"},
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Resuelve las 9 variantes heterogéneas encontradas en los repositorios del ecosistema "
                "`datos-bo` (como el entero truncado `20101` en `bo-mortalidad`, `cartera-creditos` y "
                "`elecciones-bolivia`, `BO-L:LA_PAZ` en `obscd` y variantes textuales institucionales) "
                "hacia el código municipal oficial `020101` (*Nuestra Señora de La Paz*). Respaldada "
                "por [Regla de Padding DPA](../rules/pad-codigo-dpa.md)."
            ),
        },
        {
            "slug": "fuentes-gamlp-normalizacion",
            "title": "Correspondencia XKOS de Variantes Textuales y Coautorías de Fuentes GAMLP",
            "description": (
                f"Tabla de correspondencia XKOS que normaliza {n_raw_variants} variantes textuales brutas "
                f"de dab_fuente y {n_composites} claves compuestas con '+' hacia {len(inst_codes_all)} "
                "códigos institucionales canónicos."
            ),
            "tags": ["crosswalk", "xkos", "fuentes", "gamlp", "coautoria", "lapaz", "TLP:CLEAR"],
            "rows": cw_fuentes,
            "lineage": [
                {"relation": "prov:used", "path": "/classifications/fuentes-institucionales-gamlp.md"},
                {"relation": "prov:used", "path": "/datasets/gamlp-anuario-catalogo.md"},
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
                {"predicate": "skos:related", "path": "/rules/normalizacion-gamlp.md"},
            ],
            "prose": (
                f"Mapea las {n_raw_variants} variantes textuales históricas (`anr=2`, `anr=3`, `anr=4`) y las "
                f"{n_composites} claves compuestas con `+` ({comp_list_md}) presentes en `gamlp_catalogo.csv` "
                f"hacia los **{len(inst_codes_all)} códigos institucionales** de "
                "[Fuentes Institucionales GAMLP](../classifications/fuentes-institucionales-gamlp.md). "
                f"Cada una de las {n_mn_groups} coautorías se modela con cardinalidad `M:N` y pesos decimales "
                "equitativos que suman `1.00` "
                "(ver [Regla de Normalización GAMLP](../rules/normalizacion-gamlp.md))."
            ),
        },
        {
            "slug": "macrodistritos-variantes-texto",
            "title": "Correspondencia XKOS de Variantes Textuales y Residuos 1:0 de Macrodistritos",
            "description": (
                "Tabla de correspondencia XKOS que armoniza grafías de Macrodistritos (GAMLP y WFS) "
                "y preserva explícitamente las categorías residuales no poligonales con cardinalidad 1:0."
            ),
            "tags": ["crosswalk", "xkos", "macrodistritos", "residuos", "lapaz", "TLP:CLEAR"],
            "rows": cw_macro_var,
            "lineage": [
                {"relation": "prov:used", "path": "/classifications/macrodistritos-lapaz.md"},
                {"relation": "prov:used", "path": "/datasets/gamlp-anuario-observaciones.md"},
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
                {"predicate": "skos:related", "path": "/rules/residuos-territoriales.md"},
            ],
            "prose": (
                "Armoniza las variantes tipográficas y de acentuación entre el Anuario Estadístico "
                "GAMLP y la capa WFS `lapaz:macrodistritos_2020` hacia los códigos `1..9`, y modela "
                "explícitamente con cardinalidad `1:0` (`target_code` vacío) los residuos territoriales "
                "no poligonales (`Otro`, `Varios`, `Varios Macrodistritos`, `Sur - Mallasa`) para "
                "garantizar cero pérdidas silenciosas (ver [Regla de Residuos Territoriales](../rules/residuos-territoriales.md))."
            ),
        },
        _build_sit_anuario_crosswalk_spec(catalogo_sit_cw_rows or []),
    ]


def _build_sit_anuario_crosswalk_spec(cw_rows: list[dict[str, str]]) -> dict[str, Any]:
    src_counts = Counter(r["cdr_id"].strip() for r in cw_rows if r.get("cdr_id", "").strip())
    tgt_counts = Counter(r["codigo_tabla"].strip() for r in cw_rows if r.get("codigo_tabla", "").strip())
    winners = Counter(r.get("dedup_fuente_ganadora", "").strip() for r in cw_rows)
    methods = Counter(r.get("match_method", "").strip() for r in cw_rows)

    rows: list[dict[str, str]] = []
    for r in sorted(cw_rows, key=lambda x: (int(x["cdr_id"]) if x.get("cdr_id", "").isdigit() else 0, x.get("codigo_tabla", ""))):
        src = r["cdr_id"].strip()
        tgt = r["codigo_tabla"].strip()
        card = "1:1" if src_counts[src] == 1 and tgt_counts[tgt] == 1 else "N:1"
        rows.append(
            {
                "source_code": src,
                "target_code": tgt,
                "valid_from": "2023-09-20",
                "valid_to": "",
                "cardinality": card,
                "weight": "",
                "rule_ref": "/rules/deduplicacion-sit-anuario.md",
            }
        )

    n_1_1 = sum(1 for r in rows if r["cardinality"] == "1:1")
    n_n_1 = sum(1 for r in rows if r["cardinality"] == "N:1")
    return {
        "slug": "cuadros-sit-a-anuario",
        "title": "Correspondencia XKOS de Cuadros del Portal SIT GAMLP al Anuario Estadístico",
        "description": (
            f"Tabla de correspondencia XKOS que empareja {len(rows)} cuadros del Portal Estadístico "
            f"SIT (cdr_id) con sus cuadros homólogos del Anuario Estadístico Municipal (codigo_tabla)."
        ),
        "tags": ["crosswalk", "xkos", "sit", "gamlp", "deduplicacion", "lapaz", "TLP:CLEAR"],
        "rows": rows,
        "lineage": [
            {"relation": "prov:used", "path": "/classifications/capitulos-sit.md"},
            {"relation": "prov:used", "path": "/datasets/gamlp-anuario-catalogo.md"},
            {"relation": "prov:used", "path": "/datasets/catalogo-sit-indice.md"},
        ],
        "relations": [
            {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            {"predicate": "skos:related", "path": "/rules/deduplicacion-sit-anuario.md"},
            {"predicate": "skos:related", "path": "/datasets/catalogo-sit-crosswalk.md"},
        ],
        "prose": (
            f"Empareja los **{len(rows)} cuadros equivalentes** entre el Portal Estadístico SIT "
            f"(`cdr_id`) y el Anuario Estadístico Municipal (`codigo_tabla`): `{n_1_1}` correspondencias "
            f"`1:1` y `{n_n_1}` `N:1` (emparejados por `dab_id={methods.get('dab_id', 0)}` y "
            f"`titulo_normalizado={methods.get('titulo_normalizado', 0)}`). Tras aplicar "
            "[Regla de Deduplicación SIT vs Anuario](../rules/deduplicacion-sit-anuario.md), "
            f"gana `sit` en **{winners.get('sit', 0)}** cuadros y `anuario` en "
            f"**{winners.get('anuario', 0)}** cuadros. El detalle completo de cobertura comparada y "
            "motivos se publica en [Emparejamiento SIT vs Anuario](../datasets/catalogo-sit-crosswalk.md)."
        ),
    }


def _build_crosswalk_schema_json() -> dict[str, Any]:
    return {
        "$schema": TABLE_SCHEMA_META,
        "missingValues": [""],
        "fields": [
            {
                "name": "source_code",
                "type": "string",
                "description": "Código o cadena textual en el esquema de origen.",
                "constraints": {"required": True},
            },
            {
                "name": "target_code",
                "type": "string",
                "description": "Código canónico en el esquema destino (vacío solo cuando cardinality=1:0).",
                "constraints": {"required": False},
            },
            {
                "name": "valid_from",
                "type": "date",
                "description": "Inicio inclusivo del intervalo semiabierto de vigencia [valid_from, valid_to).",
                "constraints": {"required": True},
            },
            {
                "name": "valid_to",
                "type": "date",
                "description": "Fin exclusivo del intervalo de vigencia (vacío si continúa vigente).",
                "constraints": {"required": False},
            },
            {
                "name": "cardinality",
                "type": "string",
                "description": "Cardinalidad XKOS de la correspondencia (1:1, 1:N, N:1, M:N, 1:0, 0:1).",
                "constraints": {
                    "required": True,
                    "enum": ["1:1", "1:N", "N:1", "M:N", "1:0", "0:1"],
                },
            },
            {
                "name": "weight",
                "type": "number",
                "description": "Peso decimal en (0, 1] obligatorio para cardinalidades 1:N y M:N (suma 1.00).",
                "constraints": {"required": False},
            },
            {
                "name": "rule_ref",
                "type": "string",
                "description": "Ruta interna del paquete hacia el concepto Rule que fundamenta la correspondencia.",
                "constraints": {"required": True},
            },
        ],
    }


def _build_classification_schema_json(fields_spec: list[tuple[str, str, bool, str]]) -> dict[str, Any]:
    return {
        "$schema": TABLE_SCHEMA_META,
        "primaryKey": "code",
        "missingValues": [""],
        "fields": [
            {
                "name": name,
                "type": ftype,
                "description": desc,
                "constraints": {
                    "required": req,
                    **({"unique": True} if name == "code" else {}),
                },
            }
            for name, ftype, req, desc in fields_spec
        ],
    }


def _build_variable_specs(
    gamlp_cat_rows: list[dict[str, str]] | None = None,
    fuentes_cat_rows: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    gamlp_rows = gamlp_cat_rows or []
    fuentes_rows = fuentes_cat_rows or []
    coauthor_series_count = sum(1 for r in gamlp_rows if "+" in r.get("fuente_codigo", ""))
    coauthor_codes = sorted(
        {r["fuente_codigo"].strip() for r in gamlp_rows if "+" in r.get("fuente_codigo", "")}
    )
    coauthor_codes_md = ", ".join(f"`{c}`" for c in coauthor_codes) if coauthor_codes else "`+`"
    coauthor_series_word = "serie" if coauthor_series_count == 1 else "series"
    eco_total = len(fuentes_rows)

    return [
        {
            "slug": "codigo-dpa-municipal",
            "title": "Código Municipal INE DPA (`020101`)",
            "description": (
                "Código geográfico oficial de 6 dígitos (con cero inicial preservado) del "
                "Municipio de Nuestra Señora de La Paz conforme a ine-dpa."
            ),
            "resource": "/crosswalks/datapackage.yaml#codigos-dpa-20101-a-020101/target_code",
            "tags": ["variable", "ine-dpa", "020101", "territorio", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "cw-dpa",
                    "resource": "/crosswalks/codigos-dpa-20101-a-020101.md",
                    "title": "Crosswalk de Códigos DPA 20101 a 020101",
                },
                {
                    "id": "dp-cw",
                    "resource": "/crosswalks/datapackage.yaml",
                    "title": "Data Package Frictionless de Crosswalks",
                },
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "ref": "ine-dpa:municipios"},
                {"predicate": "skos:exactMatch", "ref": "ine-dpa:municipios"},
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Representa el identificador municipal canónico de 6 caracteres (`020101`) para "
                "el Municipio de Nuestra Señora de La Paz (Provincia Murillo `0201`, Departamento "
                "de La Paz `02`). Debe tratarse siempre como cadena (`all_varchar=true` en DuckDB) "
                "para evitar la pérdida del cero inicial documentada en "
                "[Regla de Padding DPA](../rules/pad-codigo-dpa.md) y en "
                "[Correspondencia DPA](../crosswalks/codigos-dpa-20101-a-020101.md).[^cw-dpa][^dp-cw]\n\n"
                "[^cw-dpa]: Concepto de correspondencia (`crosswalks/codigos-dpa-20101-a-020101.md`).\n"
                "[^dp-cw]: Contrato tabular Frictionless (`crosswalks/datapackage.yaml`)."
            ),
        },
        {
            "slug": "macrodistrito-codigo",
            "title": "Código Oficial de Macrodistrito (`macrodistrito_codigo`)",
            "description": (
                "Identificador oficial (1 a 9) de los Macrodistritos de Nuestra Señora de La Paz "
                "alineado con la clasificación macrodistritos-lapaz."
            ),
            "resource": "/datasets/datapackage.yaml#territorio-macrodistritos/macrodistrito_codigo",
            "tags": ["variable", "macrodistritos", "territorio", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "cls-macro",
                    "resource": "/classifications/macrodistritos-lapaz.md",
                    "title": "Clasificación Oficial de Macrodistritos de La Paz",
                },
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/macrodistritos-lapaz.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/macrodistritos-lapaz.md"},
            ],
            "prose": (
                "Vincula las observaciones macrodistritales de [Territorio Macrodistritos](../datasets/territorio-macrodistritos.md) "
                "y [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md) con la lista "
                "controlada [Macrodistritos de La Paz](../classifications/macrodistritos-lapaz.md). "
                "Permite vacío únicamente en residuos `1:0` preservados explícitamente.[^dp-ds][^cls-macro]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#territorio-macrodistritos/macrodistrito_codigo`.\n"
                "[^cls-macro]: Clasificación controlada `classifications/macrodistritos-lapaz.md`."
            ),
        },
        {
            "slug": "distrito-codigo",
            "title": "Código Oficial de Distrito Municipal (`distrito_codigo`)",
            "description": (
                "Identificador oficial (1 a 23) del Distrito Municipal de La Paz conforme a la "
                "Ley Municipal Autonómica 166/2016, estrictamente separado de distritos catastrales."
            ),
            "resource": "/datasets/datapackage.yaml#territorio-distritos/distrito_codigo",
            "tags": ["variable", "distritos", "territorio", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "cls-dist",
                    "resource": "/classifications/distritos-municipales-lapaz.md",
                    "title": "Clasificación Oficial de Distritos Municipales",
                },
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/distritos-municipales-lapaz.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/distritos-municipales-lapaz.md"},
            ],
            "prose": (
                "Identifica los 23 Distritos Municipales oficiales de [Territorio Distritos](../datasets/territorio-distritos.md) "
                "en correspondencia exacta con [Distritos Municipales de La Paz](../classifications/distritos-municipales-lapaz.md). "
                "Nunca se asigna a las 4 series catastrales (ver [Regla de Distritos Catastrales](../rules/regla-distritos-catastrales.md)).[^dp-ds][^cls-dist]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#territorio-distritos/distrito_codigo`.\n"
                "[^cls-dist]: Clasificación controlada `classifications/distritos-municipales-lapaz.md`."
            ),
        },
        {
            "slug": "categoria-tematica-id",
            "title": "Identificador de Categoría Temática GAMLP (`categoria_id`)",
            "description": (
                "Código entero (1 a 9) de la categoría temática canónica del Anuario Estadístico "
                "Municipal de La Paz tras aplicar la reclasificación de dab_id=59."
            ),
            "resource": "/datasets/datapackage.yaml#gamlp-anuario-catalogo/categoria_id",
            "tags": ["variable", "categorias", "gamlp", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "cls-cat",
                    "resource": "/classifications/categorias-tematicas.md",
                    "title": "Clasificación de Categorías Temáticas GAMLP",
                },
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/categorias-tematicas.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/categorias-tematicas.md"},
            ],
            "prose": (
                "Asocia cada serie de [Catálogo GAMLP](../datasets/gamlp-anuario-catalogo.md) con "
                "una de las 9 categorías de [Categorías Temáticas](../classifications/categorias-tematicas.md), "
                "incluyendo la corrección documentada en [Regla dab_id=59](../rules/reclasificacion-dab59.md).[^dp-ds][^cls-cat]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#gamlp-anuario-catalogo/categoria_id`.\n"
                "[^cls-cat]: Clasificación controlada `classifications/categorias-tematicas.md`."
            ),
        },
        {
            "slug": "fuente-gamlp-codigo",
            "title": "Código Institucional Normalizado GAMLP (`fuente_codigo`)",
            "description": (
                "Código institucional normalizado de la entidad productora en el catálogo GAMLP; "
                "las series coautorales unen múltiples códigos con '+' y se desagregan mediante crosswalk."
            ),
            "resource": "/datasets/datapackage.yaml#gamlp-anuario-catalogo/fuente_codigo",
            "tags": ["variable", "fuentes", "gamlp", "coautoria", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "cw-fuentes",
                    "resource": "/crosswalks/fuentes-gamlp-normalizacion.md",
                    "title": "Crosswalk de Normalización de Fuentes GAMLP",
                },
            ],
            "relations": [
                {"predicate": "skos:closeMatch", "path": "/classifications/fuentes-institucionales-gamlp.md"},
            ],
            "prose": (
                f"Se modela como `skos:closeMatch` (y no `exactMatch` directo) porque {coauthor_series_count} "
                f"{coauthor_series_word} de [Catálogo GAMLP](../datasets/gamlp-anuario-catalogo.md) "
                f"presentan coautorías compuestas ({coauthor_codes_md}) que deben descomponerse con "
                "pesos decimales que suman `1.00` a través de "
                "[Normalización de Fuentes GAMLP](../crosswalks/fuentes-gamlp-normalizacion.md) "
                "hacia [Fuentes Institucionales](../classifications/fuentes-institucionales-gamlp.md).[^dp-ds][^cw-fuentes]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#gamlp-anuario-catalogo/fuente_codigo`.\n"
                "[^cw-fuentes]: Correspondencia M:N `crosswalks/fuentes-gamlp-normalizacion.md`."
            ),
        },
        {
            "slug": "fuente-ecosistema-id",
            "title": "Identificador de Fuente del Ecosistema (`fuente_id`)",
            "description": (
                f"Clave estable que identifica cada una de las {eco_total} fuentes auditadas del ecosistema "
                "datos-bo, GAMLP y repositorios hermanos para La Paz."
            ),
            "resource": "/datasets/datapackage.yaml#catalogo-fuentes-ecosistema/fuente_id",
            "tags": ["variable", "fuentes", "datos-bo", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "cls-eco",
                    "resource": "/classifications/fuentes-ecosistema.md",
                    "title": "Clasificación de Fuentes del Ecosistema",
                },
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/fuentes-ecosistema.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/fuentes-ecosistema.md"},
            ],
            "prose": (
                "Conecta [Indicadores Federados 020101](../datasets/indicadores-federados-020101.md) "
                "y [Catálogo de Fuentes](../datasets/catalogo-fuentes-ecosistema.md) con el registro "
                "controlado [Fuentes del Ecosistema](../classifications/fuentes-ecosistema.md).[^dp-ds][^cls-eco]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#catalogo-fuentes-ecosistema/fuente_id`.\n"
                "[^cls-eco]: Clasificación controlada `classifications/fuentes-ecosistema.md`."
            ),
        },
        {
            "slug": "nivel-territorial",
            "title": "Nivel Territorial Explícito (`nivel_territorial`)",
            "description": (
                "Etiqueta obligatoria que separa observaciones municipales (020101), macrodistritales, "
                "distritales municipales, distritales catastrales, de estación, departamentales y nacionales."
            ),
            "resource": "/datasets/datapackage.yaml#gamlp-anuario-observaciones/nivel_territorial",
            "tags": ["variable", "territorio", "granularidad", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "rule-cat",
                    "resource": "/rules/regla-distritos-catastrales.md",
                    "title": "Regla de Distritos Catastrales",
                },
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Garantiza la disciplina de granularidad en [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md) "
                "e [Indicadores Federados 020101](../datasets/indicadores-federados-020101.md), "
                "evitando mezclar silenciosamente cifras departamentales o nacionales con registros "
                "municipales `020101` y aislando los distritos catastrales (ver "
                "[Computación de Separación Municipal vs Departamental](../computations/separacion-municipal-vs-departamental.md)).[^dp-ds][^rule-cat]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#gamlp-anuario-observaciones/nivel_territorial`.\n"
                "[^rule-cat]: Salvaguarda en `rules/regla-distritos-catastrales.md`."
            ),
        },
        {
            "slug": "ica-promedio",
            "title": "Índice de Calidad del Aire Promedio Mensual (`ica_promedio`)",
            "description": (
                "Promedio mensual del Índice de Calidad del Aire (ICA) observado por estación "
                "verificada en el Municipio de Nuestra Señora de La Paz."
            ),
            "resource": "/datasets/datapackage.yaml#calidad-aire-mensual/ica_promedio",
            "tags": ["variable", "ambiente", "calidad-aire", "ica", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "ds-aire",
                    "resource": "/datasets/calidad-aire-mensual.md",
                    "title": "Serie Mensual de Calidad del Aire",
                },
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Mide la calidad atmosférica mensual promedio por estación en "
                "[Serie Mensual de Calidad del Aire](../datasets/calidad-aire-mensual.md). "
                "Al tratarse de un índice intensivo (no aditivo), toda agregación intermensual debe "
                "ponderarse por `dias_medidos` como en "
                "[Perfil de Calidad del Aire](../computations/perfil-calidad-aire-estaciones.md).[^dp-ds][^ds-aire]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#calidad-aire-mensual/ica_promedio`.\n"
                "[^ds-aire]: Concepto de dataset `datasets/calidad-aire-mensual.md`."
            ),
        },
        {
            "slug": "valor-observacion",
            "title": "Valor Numérico de Observación Estadística (`valor`)",
            "description": (
                "Medida numérica normalizada tras la conversión de formato numérico español "
                "(separador de miles '.' y decimal ',') y la nulificación auditable de tokens faltantes."
            ),
            "resource": "/datasets/datapackage.yaml#gamlp-anuario-observaciones/valor",
            "tags": ["variable", "observaciones", "estadistica", "gamlp", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "rule-norm",
                    "resource": "/rules/normalizacion-gamlp.md",
                    "title": "Regla de Normalización GAMLP",
                },
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Almacena el valor numérico limpio en [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md) "
                "acompañado siempre por `unidad` y por la cadena original `valor_raw`. Los tokens "
                "faltantes (`n.d.`, `n.a.`, `n.r.`, vacío) se representan como celda vacía y se "
                "auditan en [Regla de Normalización GAMLP](../rules/normalizacion-gamlp.md).[^dp-ds][^rule-norm]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#gamlp-anuario-observaciones/valor`.\n"
                "[^rule-norm]: Regla de auditoría `rules/normalizacion-gamlp.md`."
            ),
        },
        {
            "slug": "superficie-geodesica-ha",
            "title": "Superficie Geodésica Oficial en Hectáreas (`superficie_ha`)",
            "description": (
                "Área territorial real en hectáreas calculada mediante geodesia WGS84 (pyproj.Geod) "
                "sobre polígonos oficiales sin simplificar, corrigiendo el atributo bruto de Sur."
            ),
            "resource": "/datasets/datapackage.yaml#territorio-macrodistritos/superficie_ha",
            "tags": ["variable", "territorio", "geodesia", "superficie", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "rule-sur",
                    "resource": "/rules/correccion-superficie-sur.md",
                    "title": "Regla de Corrección de Superficie Sur",
                },
            ],
            "relations": [
                {"predicate": "dct:spatial", "ref": "wd:Q1491"},
            ],
            "prose": (
                "Cuantifica la superficie real en hectáreas en [Territorio Macrodistritos](../datasets/territorio-macrodistritos.md) "
                "y [Territorio Distritos](../datasets/territorio-distritos.md). Corrige el defecto "
                "histórico del atributo bruto `ha=2305` del Macrodistrito Sur (ver "
                "[Regla de Corrección de Superficie Sur](../rules/correccion-superficie-sur.md) y "
                "[Auditoría Territorial](../computations/auditoria-territorial-superficie.md)).[^dp-ds][^rule-sur]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#territorio-macrodistritos/superficie_ha`.\n"
                "[^rule-sur]: Regla de auditoría `rules/correccion-superficie-sur.md`."
            ),
        },
        {
            "slug": "cdr-id",
            "title": "Identificador de Cuadro del Portal Estadístico SIT (`cdr_id`)",
            "description": (
                "Clave numérica del cuadro en el Portal Estadístico SIT GAMLP (catalogo-lapaz) "
                "que vincula el índice editorial con sus observaciones largas y el crosswalk al Anuario."
            ),
            "resource": "/datasets/datapackage.yaml#catalogo-sit-indice/cdr_id",
            "tags": ["variable", "sit", "catalogo", "gamlp", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "cw-sit",
                    "resource": "/crosswalks/cuadros-sit-a-anuario.md",
                    "title": "Crosswalk Cuadros SIT a Anuario",
                },
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/classifications/capitulos-sit.md"},
                {"predicate": "skos:related", "path": "/crosswalks/cuadros-sit-a-anuario.md"},
            ],
            "prose": (
                "Identifica de forma única cada cuadro originado en el Portal Estadístico SIT GAMLP "
                "dentro de [Índice del Catálogo SIT](../datasets/catalogo-sit-indice.md) y permite unir "
                "sus series en [Observaciones SIT](../datasets/catalogo-sit-observaciones.md). "
                "Permanece vacío exclusivamente en los registros `solo_anuario` que no existen en SIT "
                "(ver [Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md)).[^dp-ds][^cw-sit]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#catalogo-sit-indice/cdr_id`.\n"
                "[^cw-sit]: Correspondencia XKOS `crosswalks/cuadros-sit-a-anuario.md`."
            ),
        },
        {
            "slug": "desafio-u4ssc",
            "title": "Código de Desafío U4SSC del Datatón Punto Cero (`desafio`)",
            "description": (
                "Identificador controlado (D1 a D5) de los desafíos temáticos del Datatón Urbano "
                "Punto Cero La Paz alineado con la clasificación desafios-u4ssc."
            ),
            "resource": "/datasets/datapackage.yaml#dataton-desafios-scorecard/desafio",
            "tags": ["variable", "dataton", "u4ssc", "desafios", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "cls-des",
                    "resource": "/classifications/desafios-u4ssc.md",
                    "title": "Clasificación de Desafíos U4SSC",
                },
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/desafios-u4ssc.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/desafios-u4ssc.md"},
            ],
            "prose": (
                "Conecta [Scorecard de Desafíos D1–D5](../datasets/dataton-desafios-scorecard.md) y "
                "[Metas U4SSC](../datasets/dataton-metas-u4ssc.md) con la taxonomía oficial "
                "[Desafíos U4SSC](../classifications/desafios-u4ssc.md).[^dp-ds][^cls-des]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#dataton-desafios-scorecard/desafio`.\n"
                "[^cls-des]: Clasificación controlada `classifications/desafios-u4ssc.md`."
            ),
        },
        {
            "slug": "estado-cobertura-u4ssc",
            "title": "Estado de Cobertura de Meta U4SSC (`estado_cobertura`)",
            "description": (
                "Clasificación controlada (con_datos, fuente_candidata o brecha) de cada meta "
                "evaluada frente al Anuario GAMLP y al Catálogo SIT."
            ),
            "resource": "/datasets/datapackage.yaml#dataton-metas-u4ssc/estado_cobertura",
            "tags": ["variable", "dataton", "u4ssc", "cobertura", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "ds-metas",
                    "resource": "/datasets/dataton-metas-u4ssc.md",
                    "title": "Matriz de Metas U4SSC",
                },
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/classifications/desafios-u4ssc.md"},
                {"predicate": "skos:related", "path": "/computations/cobertura-metas-u4ssc.md"},
            ],
            "prose": (
                "Distingue de forma auditable en [Metas U4SSC](../datasets/dataton-metas-u4ssc.md) "
                "si una meta cuenta con datos normalizados (`con_datos`), una fuente pública o cuadro "
                "SIT identificado sin extracción específica (`fuente_candidata`), o carece de fuente "
                "verificada (`brecha`). Su agregación por desafío se reproduce en "
                "[Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md).[^dp-ds][^ds-metas]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#dataton-metas-u4ssc/estado_cobertura`.\n"
                "[^ds-metas]: Concepto de dataset `datasets/dataton-metas-u4ssc.md`."
            ),
        },
        {
            "slug": "nivel-preparacion-dataton",
            "title": "Nivel de Preparación de Datos del Datatón (`nivel_actual`)",
            "description": (
                "Escala ordinal 0..7 de madurez de datos del Datatón Punto Cero con tope "
                "automático estricto en 0..5 y revisión humana obligatoria para los niveles 6 y 7."
            ),
            "resource": "/datasets/datapackage.yaml#dataton-desafios-scorecard/nivel_actual",
            "tags": ["variable", "dataton", "calidad-datos", "gobernanza", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "rule-esc",
                    "resource": "/rules/escala-preparacion-dataton.md",
                    "title": "Regla de Escala de Preparación Datatón",
                },
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/rules/escala-preparacion-dataton.md"},
            ],
            "prose": (
                "Mide la madurez operativa de cada desafío y meta en "
                "[Scorecard de Desafíos D1–D5](../datasets/dataton-desafios-scorecard.md) y "
                "[Metas U4SSC](../datasets/dataton-metas-u4ssc.md). El pipeline automatizado "
                "restringe estrictamente el valor al rango `0..5`; los niveles `6` y `7` exigen "
                "validación humana institucional (ver "
                "[Regla de Escala de Preparación](../rules/escala-preparacion-dataton.md)).[^dp-ds][^rule-esc]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#dataton-desafios-scorecard/nivel_actual`.\n"
                "[^rule-esc]: Regla de gobernanza `rules/escala-preparacion-dataton.md`."
            ),
        },
        {
            "slug": "codigo-sie",
            "title": "Código Único de Unidad Educativa SIE (`codigo_sie`)",
            "description": (
                "Identificador del Sistema de Información Educativa (SIE) tratado como texto "
                "para preservar ceros iniciales en las Unidades Educativas de La Paz."
            ),
            "resource": "/datasets/datapackage.yaml#dataton-educacion-urbana/codigo_sie",
            "tags": ["variable", "educacion", "d5", "sie", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "dp-ds",
                    "resource": "/datasets/datapackage.yaml",
                    "title": "Data Package Frictionless de Datasets",
                },
                {
                    "id": "rule-d5",
                    "resource": "/rules/privacidad-educacion-d5.md",
                    "title": "Regla de Privacidad y Reconciliación D5",
                },
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/rules/privacidad-educacion-d5.md"},
            ],
            "prose": (
                "Clave de emparejamiento entre `infraestructuras_2024` y `relevamiento_ue` en "
                "[Educación Urbana D5](../datasets/dataton-educacion-urbana.md). Debe conservarse "
                "como cadena (`all_varchar=true` en DuckDB); permanece vacío en establecimientos sin "
                "código SIE declarado y preserva la trazabilidad de anomalías auditadas en "
                "[Regla de Privacidad y Reconciliación D5](../rules/privacidad-educacion-d5.md).[^dp-ds][^rule-d5]\n\n"
                "[^dp-ds]: Definición física en `datasets/datapackage.yaml#dataton-educacion-urbana/codigo_sie`.\n"
                "[^rule-d5]: Salvaguarda en `rules/privacidad-educacion-d5.md`."
            ),
        },
    ]


def _build_rule_specs(
    recon: dict[str, Any],
    gamlp_obs_rows: list[dict[str, str]],
    catalogo_sit_indice_rows: list[dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    g = recon.get("gamlp", {})
    geo = recon.get("geo", {})
    air = recon.get("air_quality", {})
    civic = recon.get("civic_points", {})
    fed = recon.get("federated", {})

    ed_res = g.get("edition_resolution", {})
    anr4_cnt = ed_res.get("4", 0)
    anr3_cnt = ed_res.get("3", 0)
    dab5 = g.get("dab5_poverty_recovery", {})
    enc = g.get("encoding_counts", {})
    miss = g.get("missing_value_tokens_nullified", {})
    miss_total = miss.get("total", 0)
    miss_by = miss.get("by_token", {})
    raw_read = g.get("raw_rows_read", 0)
    tidy_emitted = g.get("tidy_rows_emitted", 0)
    silent_drops = g.get("silent_drops", 0)
    new_fuentes = g.get("new_fuente_variants_mapped", 0)
    overrides = g.get("header_and_unit_overrides", [])
    cell_typos = g.get("cell_typos_repaired", [])
    title_typos = g.get("title_typos_repaired", [])

    # DPA padding metrics
    dpa_total = fed.get("dpa_20101_padded_total", 0)
    src_status = fed.get("source_status", {})
    bm_pad = src_status.get("bo-mortalidad", {}).get("dpa_20101_padded_rows", 0)
    cc_pad = src_status.get("cartera-creditos", {}).get("dpa_20101_padded_rows", 0)
    el_pad = src_status.get("elecciones-bolivia", {}).get("dpa_20101_padded_rows", 0)
    obscd_mun = src_status.get("obscd", {}).get("municipal_rows", 0)

    # dab59 reclassification
    cat_reclass = g.get("category_reclassifications", [])
    reclass0 = cat_reclass[0] if cat_reclass else {}

    # Sur geodesic area
    sur_corrs = geo.get("geodesic_area_corrections", [])
    sur0 = sur_corrs[0] if sur_corrs else {}
    b_deltas = geo.get("boundary_2016_vs_2020_deltas", [])
    deltas_bullets = "\n".join(
        f"- **{d['nombre']}** (`cod_macro={d['cod_macro']}`): 2020 = `{d['macrodistritos_2020_ha']} ha`, "
        f"suma distritos 2016 = `{d['distritos_2016_sum_ha']} ha`, delta = `{d['delta_ha']} ha`."
        for d in b_deltas
    )

    # Catastral guard
    cat_series = g.get("catastral_district_series_guarded", [])
    cat_rows_count = sum(1 for r in gamlp_obs_rows if r["nivel_territorial"] == "distrito_catastral")
    cat_unique_zones = len(
        {
            r["unidad_territorial_raw"].strip()
            for r in gamlp_obs_rows
            if r["nivel_territorial"] == "distrito_catastral"
        }
    )

    # Residuals
    res_map = g.get("residual_macrodistrito_rows", {})
    res_total = sum(int(v) for v in res_map.values())
    res_bullets = "\n".join(
        f"- `{k}`: **{v}** observaciones preservadas con `macrodistrito_codigo` vacío (`1:0`)."
        for k, v in sorted(res_map.items())
    )
    robos_unmapped = src_status.get("portales-mp", {}).get("robos_sin_coordenadas_o_fuera", 0)
    obsoj_omitted = len(civic.get("obsoj_omitted_empty_coords", []))
    snaps = air.get("spatial_snaps", [])
    snap0 = snaps[0] if snaps else {}

    # dab133 gremiales
    mismatches = g.get("macrodistrito_distrito_mismatches_repaired", [])
    mis0 = mismatches[0] if mismatches else {}

    # Dynamic fallback count & missing token breakdown
    regex_fallbacks_cnt = len(g.get("fuente_regex_fallbacks", []))
    if miss_by:
        miss_breakdown = ", ".join(
            f"`{tok}`: `{cnt}`"
            for tok, cnt in sorted(miss_by.items(), key=lambda kv: (-int(kv[1]), kv[0]))
        )
    else:
        miss_breakdown = "sin tokens registrados"

    sur_raw_val = float(sur0.get("raw_ha", 2305.0))
    sur_geo_val = float(sur0.get("geodesic_ha", 4784.77))
    sur_raw_str = str(int(sur_raw_val)) if sur_raw_val.is_integer() else _fmt_es_float(sur_raw_val, 2)
    sur_geo_str = _fmt_es_float(sur_geo_val, 2)

    dab133_rows = int(mis0.get("rows_repaired", 60))
    dab133_tabla = mis0.get("codigo_tabla", "3.02.02.02.06.csv")
    dab133_word = "fila corrompida" if dab133_rows == 1 else "filas corrompidas"

    return [
        {
            "slug": "normalizacion-gamlp",
            "title": "Regla de Normalización y Reconciliación del Anuario Estadístico GAMLP",
            "description": (
                "Criterios deterministas de resolución de ediciones (anr 4→3→2), decodificación "
                "segura, conversión numérica española, mapeo de fuentes y nulificación auditable."
            ),
            "tags": ["rule", "calidad-datos", "gamlp", "normalizacion", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "cat-gamlp",
                    "resource": "/datasets/gamlp-anuario-catalogo.md",
                    "title": "Catálogo Normalizado GAMLP",
                },
                {
                    "id": "obs-gamlp",
                    "resource": "/datasets/gamlp-anuario-observaciones.md",
                    "title": "Observaciones Normalizadas GAMLP",
                },
            ],
            "prose": (
                "Establece el protocolo reproducible aplicado sobre las **60 series canónicas** "
                "del Anuario Estadístico Municipal del GAMLP en [Catálogo GAMLP](../datasets/gamlp-anuario-catalogo.md) "
                "y [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md):[^cat-gamlp][^obs-gamlp]\n\n"
                f"- **Resolución de edición más reciente**: `{anr4_cnt}` series desde `anr=4` y `{anr3_cnt}` respaldo desde `anr=3` (`2.01.05.csv`, `dab_id=108`), preservando la trazabilidad `dab_id_ref_anr2` (`2..61`).\n"
                f"- **Recuperación de serie duplicada (`dab_id=5`)**: `{dab5.get('codigo_tabla', '2.02.01.csv')}` se recupera desde `anr={dab5.get('resolved_anr', 4)}` (`dab_id={dab5.get('resolved_dab_id', 168)}`) con **{dab5.get('rows_recovered', 84)}** filas válidas.\n"
                f"- **Decodificación segura y separadores**: soporte determinista `utf-8-sig`→`cp1252` (corte actual: `{enc.get('utf-8', 0)}` UTF-8, `{enc.get('utf-8-bom', 0)}` UTF-8 BOM, `{enc.get('cp1252', 0)}` CP1252) y conversión de separador de miles `.` y decimal `,`.\n"
                f"- **Correcciones de encabezados, títulos y celdas**: `{len(overrides)}` correcciones de encabezado/unidad (`2.01.05.csv`, `3.03.02.01.06.csv`, `3.01.01.03.01.csv`), `{len(title_typos)}` corrección tipográfica de título y `{sum(c.get('rows', 0) for c in cell_typos)}` filas con corrección `Macrodsitrito`→`Macrodistrito`.\n"
                f"- **Normalización de fuentes**: `{new_fuentes}` variantes nuevas de `anr=3/4` mapeadas con `{regex_fallbacks_cnt}` fallbacks heurísticos, más descomposición `M:N` de coautorías `+` con pesos decimales que suman `1.00` en [Normalización de Fuentes](../crosswalks/fuentes-gamlp-normalizacion.md).\n"
                f"- **Tokens faltantes auditados**: **{miss_total}** celdas nulificadas explícitamente ({miss_breakdown}).\n"
                f"- **Cero pérdidas silenciosas**: `{raw_read}` filas crudas leídas → `{tidy_emitted}` observaciones normalizadas emitidas (`silent_drops = {silent_drops}`).\n\n"
                "[^cat-gamlp]: Concepto de dataset `datasets/gamlp-anuario-catalogo.md`.\n"
                "[^obs-gamlp]: Concepto de dataset `datasets/gamlp-anuario-observaciones.md`."
            ),
        },
        {
            "slug": "pad-codigo-dpa",
            "title": "Regla de Relleno con Cero Inicial para Código INE DPA (`20101` → `020101`)",
            "description": (
                "Normaliza códigos municipales truncados como enteros de 5 dígitos (20101) y "
                "alias federados al identificador oficial de 6 dígitos 020101 de ine-dpa."
            ),
            "tags": ["rule", "ine-dpa", "020101", "normalizacion", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "cw-dpa",
                    "resource": "/crosswalks/codigos-dpa-20101-a-020101.md",
                    "title": "Crosswalk de Códigos DPA 20101 a 020101",
                },
                {
                    "id": "ds-fed",
                    "resource": "/datasets/indicadores-federados-020101.md",
                    "title": "Indicadores Federados 020101",
                },
            ],
            "prose": (
                "En múltiples repositorios del ecosistema `datos-bo`, el código municipal oficial "
                "`020101` fue serializado como entero de 5 dígitos (`20101`), provocando fallos de "
                "cruce por coincidencia exacta de texto. Esta regla aplica `zfill(6)` y normalización "
                "controlada vía [Crosswalk DPA](../crosswalks/codigos-dpa-20101-a-020101.md) sobre "
                "[Indicadores Federados 020101](../datasets/indicadores-federados-020101.md):[^cw-dpa][^ds-fed]\n\n"
                f"- **Total de registros rellenados (`20101` → `020101`)**: **{dpa_total:,}** filas.\n"
                f"- **`bo-mortalidad`**: `{bm_pad:,}` filas normalizadas.\n"
                f"- **`cartera-creditos`**: `{cc_pad:,}` filas normalizadas.\n"
                f"- **`elecciones-bolivia`**: `{el_pad:,}` filas normalizadas.\n"
                f"- **`obscd`**: `{obscd_mun}` filas municipales armonizadas desde `BO-L:LA_PAZ` separadas del contexto departamental `BO-L`.\n\n"
                "[^cw-dpa]: Correspondencia oficial `crosswalks/codigos-dpa-20101-a-020101.md`.\n"
                "[^ds-fed]: Concepto de dataset `datasets/indicadores-federados-020101.md`."
            ),
        },
        {
            "slug": "reclasificacion-dab59",
            "title": "Regla de Reclasificación Temática de la Serie dab_id=59 (Categoría 4 → 9)",
            "description": (
                "Reasigna la serie 3.01.01.02.08.csv de residuos sólidos transportados por SIREMU "
                "desde la categoría errónea 4 (Catastro) a la categoría 9 (Gestión de Residuos Sólidos)."
            ),
            "tags": ["rule", "reclasificacion", "gamlp", "residuos-solidos", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "cat-gamlp",
                    "resource": "/datasets/gamlp-anuario-catalogo.md",
                    "title": "Catálogo Normalizado GAMLP",
                },
                {
                    "id": "cls-cat",
                    "resource": "/classifications/categorias-tematicas.md",
                    "title": "Clasificación de Categorías Temáticas",
                },
            ],
            "prose": (
                f"La serie `{reclass0.get('codigo_tabla', '3.01.01.02.08.csv')}` "
                f"(`dab_id={reclass0.get('dab_id', 160)}` en `anr=4`, equivalente a `dab_id=59` en `anr=2`), "
                "correspondiente a toneladas de residuos sólidos transportados a los rellenos sanitarios "
                "de Alpacoma y Sak'a Churu (fuente `GAMLP-SIREMU`), viene etiquetada en el portal de "
                f"origen con `dab_dac_id={reclass0.get('raw_dac_id', 4)}` (*Catastro y Administración Territorial*).\n\n"
                f"La regla `{reclass0.get('rule', 'clasificacion-anomala-dab59')}` reclasifica "
                f"determinísticamente dicha serie hacia `categoria_id={reclass0.get('canonical_dac_id', 9)}` "
                "(*Gestión de Residuos Sólidos*) en [Catálogo GAMLP](../datasets/gamlp-anuario-catalogo.md) "
                "y [Categorías Temáticas](../classifications/categorias-tematicas.md), manteniendo la "
                "nota de auditoría en `notas_calidad`.[^cat-gamlp][^cls-cat]\n\n"
                "[^cat-gamlp]: Concepto de dataset `datasets/gamlp-anuario-catalogo.md`.\n"
                "[^cls-cat]: Clasificación controlada `classifications/categorias-tematicas.md`."
            ),
        },
        {
            "slug": "correccion-superficie-sur",
            "title": "Regla de Corrección Geodésica de Superficie del Macrodistrito Sur",
            "description": (
                f"Sustituye el atributo bruto ha={sur_raw_str} del Macrodistrito {sur0.get('nombre', 'Sur')} "
                f"por su superficie geodésica real WGS84 ({sur_geo_str} ha) y documenta los deltas limítrofes entre 2016 y 2020."
            ),
            "tags": ["rule", "geodesia", "territorio", "macrodistritos", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "ds-macro",
                    "resource": "/datasets/territorio-macrodistritos.md",
                    "title": "Territorio Macrodistritos",
                },
                {
                    "id": "ds-dist",
                    "resource": "/datasets/territorio-distritos.md",
                    "title": "Territorio Distritos Municipales",
                },
            ],
            "prose": (
                "En la capa oficial WFS `lapaz:macrodistritos_2020`, el polígono del Macrodistrito "
                f"**{sur0.get('nombre', 'Sur')}** (`cod_macro={sur0.get('cod_macro', 5)}`) cubre "
                "íntegramente los distritos municipales 18 (Calacoto), 19 (Ovejuyo) y 21 (Obrajes), "
                f"pero su atributo `ha` bruto conserva únicamente **`{sur0.get('raw_ha', 2305.0)} ha`** "
                "(correspondiente a Calacoto en la edición 2019).\n\n"
                "El pipeline calcula la superficie geodésica real (`pyproj.Geod` sobre WGS84 antes de "
                f"simplificación TopoJSON), corrigiendo Sur a **`{sur0.get('geodesic_ha', 4784.77)} ha`** "
                f"(diferencia `+{sur0.get('delta_ha', 2479.77)} ha`, coincidiendo con `D18 + D19 + D21` "
                f"con delta `0,00 ha`) y orientando los polígonos en orden `{geo.get('winding_order', 'CW_CCW')}` "
                "para proyección D3 sin inversión esférica.[^ds-macro][^ds-dist]\n\n"
                "### Deltas limítrofes documentados (`sit:distritos2016` vs `lapaz:macrodistritos_2020`)\n\n"
                f"{deltas_bullets}\n\n"
                "Ver verificación reproducible en [Auditoría Territorial](../computations/auditoria-territorial-superficie.md).\n\n"
                "[^ds-macro]: Concepto de dataset `datasets/territorio-macrodistritos.md`.\n"
                "[^ds-dist]: Concepto de dataset `datasets/territorio-distritos.md`."
            ),
        },
        {
            "slug": "regla-distritos-catastrales",
            "title": "Regla de Salvaguarda entre Distritos Catastrales y Distritos Municipales",
            "description": (
                f"Prohíbe unir las {len(cat_series)} series catastrales del GAMLP ({cat_unique_zones} zonas catastrales) "
                "con los 23 Distritos Municipales de la Ley 166/2016."
            ),
            "tags": ["rule", "catastro", "distritos", "integridad", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "obs-gamlp",
                    "resource": "/datasets/gamlp-anuario-observaciones.md",
                    "title": "Observaciones Normalizadas GAMLP",
                },
                {
                    "id": "cls-dist",
                    "resource": "/classifications/distritos-municipales-lapaz.md",
                    "title": "Clasificación de Distritos Municipales",
                },
            ],
            "prose": (
                f"Las **{len(cat_series)} series catastrales** del Anuario Estadístico GAMLP "
                f"({', '.join(f'`{s}`' for s in cat_series)}) reportan **{cat_rows_count:,}** "
                f"observaciones distribuidas en **{cat_unique_zones} distritos catastrales** "
                "(`Distrito 1`..`Distrito 47`), cuya delimitación técnica fiscal NO coincide con los "
                "23 Distritos Municipales administrativos de la Ley 166/2016.\n\n"
                "Esta salvaguarda exige etiquetar dichas filas con `nivel_territorial = 'distrito_catastral'` "
                "y mantener `distrito_codigo` vacío en [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md), "
                "impidiendo cruces espurios con [Distritos Municipales](../classifications/distritos-municipales-lapaz.md).[^obs-gamlp][^cls-dist]\n\n"
                "[^obs-gamlp]: Concepto de dataset `datasets/gamlp-anuario-observaciones.md`.\n"
                "[^cls-dist]: Clasificación controlada `classifications/distritos-municipales-lapaz.md`."
            ),
        },
        {
            "slug": "residuos-territoriales",
            "title": "Regla de Preservación Explícita de Residuos Territoriales 1:0 y Límites Espaciales",
            "description": (
                "Preserva sin descartes silenciosos las observaciones macrodistritales no poligonales "
                "como correspondencias 1:0 y documenta registros sin coordenadas y ajustes de borde."
            ),
            "tags": ["rule", "residuos", "integridad", "territorio", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "cw-macro",
                    "resource": "/crosswalks/macrodistritos-variantes-texto.md",
                    "title": "Crosswalk de Variantes y Residuos de Macrodistritos",
                },
                {
                    "id": "ds-aire",
                    "resource": "/datasets/calidad-aire-estaciones.md",
                    "title": "Estaciones de Calidad del Aire",
                },
            ],
            "prose": (
                f"Un total de **{res_total}** observaciones macrodistritales del Anuario Estadístico "
                "GAMLP corresponden a agregados administrativos no asignables a un único polígono "
                "oficial. En lugar de descartarlas mediante `INNER JOIN`, se conservan con "
                "`macrodistrito_codigo = ''` y cardinalidad `1:0` en "
                "[Variantes de Macrodistritos](../crosswalks/macrodistritos-variantes-texto.md):[^cw-macro][^ds-aire]\n\n"
                f"{res_bullets}\n\n"
                "Adicionalmente, esta regla documenta tres salvaguardas espaciales sin invención de coordenadas:\n"
                f"- **Fiscalía (`portales-mp`)**: `{robos_unmapped:,}` robos sin coordenadas válidas o fuera del polígono permanecen en el total municipal pero no se proyectan sobre macrodistritos.\n"
                f"- **OBS-OJ (`directorio_atencion`)**: `{obsoj_omitted}` oficinas sin coordenadas declaradas se omiten de la capa de puntos sin fabricar ubicaciones.\n"
                f"- **Estación `{snap0.get('estacion_id', 'lpz-siarh-zona-sur')}`**: ajustada `{snap0.get('distance_m', 228.7)} m` al límite del Macrodistrito `{snap0.get('snapped_to_macrodistrito', 'Sur')}` (`{snap0.get('snapped_to_distrito', 'Distrito 19')}`) en [Estaciones de Calidad del Aire](../datasets/calidad-aire-estaciones.md).\n\n"
                "[^cw-macro]: Correspondencia 1:0 `crosswalks/macrodistritos-variantes-texto.md`.\n"
                "[^ds-aire]: Concepto de dataset `datasets/calidad-aire-estaciones.md`."
            ),
        },
        {
            "slug": "reparacion-dab133-gremiales",
            "title": "Regla de Derivación Canónica de Macrodistrito y Reparación de dab_id=133 (Gremiales)",
            "description": (
                "Deriva siempre el Macrodistrito a partir del Distrito Municipal oficial (Ley 166/2016), "
                f"reparando {dab133_rows} {dab133_word} en {dab133_tabla} (anr=4)."
            ),
            "tags": ["rule", "reparacion", "gamlp", "distritos", "macrodistritos", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "cw-dm",
                    "resource": "/crosswalks/distritos-a-macrodistritos.md",
                    "title": "Crosswalk Distritos a Macrodistritos",
                },
                {
                    "id": "obs-gamlp",
                    "resource": "/datasets/gamlp-anuario-observaciones.md",
                    "title": "Observaciones Normalizadas GAMLP",
                },
            ],
            "prose": (
                f"En la edición `anr=4` de la serie `{mis0.get('codigo_tabla', '3.02.02.02.06.csv')}` "
                f"(`dab_id={mis0.get('dab_id', 133)}`, *Gremiales*), **{mis0.get('rows_repaired', 60)} filas** "
                "correspondientes a `Distrito 1` (30 filas) y `Distrito 2` (30 filas) fueron "
                "sobrescritas erróneamente en el portal de origen con el Macrodistrito `Mallasa`.\n\n"
                "Con base en la autoridad jurídica de la Ley Municipal Autonómica 166/2016 codificada "
                "en [Distritos a Macrodistritos](../crosswalks/distritos-a-macrodistritos.md), toda "
                "observación con `distrito_codigo` válido deriva determinísticamente su "
                "`macrodistrito_codigo` canónico (`Distrito 1` y `Distrito 2` → `Centro (7)`), "
                "preservando la etiqueta bruta (`Distrito 1 (Mallasa)`, `Distrito 2 (Mallasa)`) en "
                "`unidad_territorial_raw` dentro de [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md).[^cw-dm][^obs-gamlp]\n\n"
                "[^cw-dm]: Correspondencia oficial `crosswalks/distritos-a-macrodistritos.md`.\n"
                "[^obs-gamlp]: Concepto de dataset `datasets/gamlp-anuario-observaciones.md`."
            ),
        },
        *_build_sit_and_dataton_rule_specs(recon, catalogo_sit_indice_rows or []),
    ]


def _build_sit_and_dataton_rule_specs(
    recon: dict[str, Any],
    catalogo_sit_indice_rows: list[dict[str, str]],
) -> list[dict[str, Any]]:
    sit = recon.get("catalogo_sit", {})
    dt = recon.get("dataton", {})

    # 1. deduplicacion-sit-anuario
    sit_index_total = int(sit.get("sit_index_total", 0))
    bundle_nodes = int(sit.get("bundle_nodes_found", 0))
    indice_total = int(sit.get("indice_rows_total", len(catalogo_sit_indice_rows)))
    obs_total = int(sit.get("observaciones_rows_total", 0))
    cw_total = int(sit.get("crosswalk_pairs_total", 0))
    winners = sit.get("dedup_winner_counts", {})
    cap_counts = sit.get("capitulo_counts", {})
    issues = sit.get("issues_counter", {})
    non_add_count = sum(
        1 for r in catalogo_sit_indice_rows if r.get("es_tasa_no_aditiva", "").lower() == "true"
    )
    cap_summary = ", ".join(
        f"Cap. {k}: `{v}`" for k, v in sorted(cap_counts.items(), key=lambda kv: int(kv[0]))
    ) or "sin desglose"
    issues_bullets = "\n".join(
        f"- `{k}`: **{v}** cuadros/incidencias auditadas."
        for k, v in sorted(issues.items())
    ) or "- Sin incidencias registradas."

    # 2. escala-preparacion-dataton
    metas_sum = dt.get("metas_summary", {})
    desafios = dt.get("desafios", {})
    max_nivel = int(dt.get("readiness_max_nivel", metas_sum.get("max_nivel_actual", 0)))
    all_le_5 = bool(dt.get("all_readiness_levels_le_5", max_nivel <= 5))
    desafios_bullets = "\n".join(
        f"- **{did}** (*{info.get('titulo', '')}*): total=`{info.get('total_indicadores', 0)}`, "
        f"`con_datos={info.get('con_datos', 0)}`, `fuente_candidata={info.get('fuente_candidata', 0)}`, "
        f"`brecha={info.get('brecha', 0)}`, nivel `{info.get('nivel_antes', 0)}`→`{info.get('nivel_actual', 0)}` "
        f"(`{info.get('nivel_actual_nombre', '')}`, `revision_humana_pendiente={str(info.get('revision_humana_pendiente', True)).lower()}`)."
        for did, info in sorted(desafios.items())
    ) or "- Sin desafíos registrados."

    # 3. privacidad-educacion-d5
    pii = dt.get("pii_check", {})
    pii_total = int(pii.get("total_hits", 0))
    pii_scrubbed = int(pii.get("scrubbed_in_d5", 0))
    pii_tables = pii.get("by_table", {})
    pii_tables_str = ", ".join(
        f"`{k}`: `{v}`" for k, v in sorted(pii_tables.items())
    ) or "sin tablas auditadas"
    d5_geo = dt.get("d5_geocoding", {})
    dt_stats = dt.get("stats", {})

    return [
        {
            "slug": "deduplicacion-sit-anuario",
            "title": "Regla de Deduplicación y Auditoría de Anomalías SIT vs Anuario GAMLP",
            "description": (
                f"Prioriza entre {cw_total} pares equivalentes del Catálogo SIT y el Anuario GAMLP "
                f"(sit={winners.get('sit', 0)}, anuario={winners.get('anuario', 0)}) sin duplicar observaciones."
            ),
            "tags": ["rule", "deduplicacion", "sit", "gamlp", "calidad-datos", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "cw-sit",
                    "resource": "/crosswalks/cuadros-sit-a-anuario.md",
                    "title": "Crosswalk Cuadros SIT a Anuario",
                },
                {
                    "id": "ds-sit-idx",
                    "resource": "/datasets/catalogo-sit-indice.md",
                    "title": "Índice del Catálogo SIT GAMLP",
                },
            ],
            "prose": (
                f"Reconcilia los **{sit_index_total}** cuadros del índice SIT (`{bundle_nodes}` bundles "
                f"descubiertos; {cap_summary}) con las 60 series del Anuario Estadístico GAMLP, emitiendo "
                f"**{indice_total}** registros en [Índice del Catálogo SIT](../datasets/catalogo-sit-indice.md), "
                f"**{_fmt_es_int(obs_total)}** observaciones en [Observaciones SIT](../datasets/catalogo-sit-observaciones.md) "
                f"y **{cw_total}** correspondencias en [Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md):[^cw-sit][^ds-sit-idx]\n\n"
                f"- **Ganadores de deduplicación**: `sit={winners.get('sit', 0)}` (actualizaciones limpias más recientes incluidas en `catalogo_sit_observaciones` con `codigo_tabla` poblado), "
                f"`anuario={winners.get('anuario', 0)}` (empates, ediciones más recientes del Anuario o cuadros SIT con etiqueta de año corrupta; excluidos de `catalogo_sit_observaciones`), "
                f"`solo_sit={winners.get('solo_sit', 0)}` y `solo_anuario={winners.get('solo_anuario', 0)}`.\n"
                f"- **Medidas no aditivas**: **{non_add_count}** cuadros marcados con `es_tasa_no_aditiva=True` para impedir sumas indebidas sobre tasas, porcentajes o índices.\n\n"
                "### Anomalías upstream auditadas en SIT\n\n"
                f"{issues_bullets}\n\n"
                "[^cw-sit]: Correspondencia XKOS `crosswalks/cuadros-sit-a-anuario.md`.\n"
                "[^ds-sit-idx]: Concepto de dataset `datasets/catalogo-sit-indice.md`."
            ),
        },
        {
            "slug": "escala-preparacion-dataton",
            "title": "Regla de Escala de Preparación 0..7 del Datatón con Tope Automático 0..5",
            "description": (
                f"Impone un tope automático estricto 0..5 (máximo actual {max_nivel}) sobre las "
                f"{metas_sum.get('total', 0)} metas U4SSC/D5 y reserva los niveles 6..7 para revisión humana."
            ),
            "tags": ["rule", "dataton", "u4ssc", "gobernanza", "revision-humana", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "ds-metas",
                    "resource": "/datasets/dataton-metas-u4ssc.md",
                    "title": "Matriz de Metas U4SSC",
                },
                {
                    "id": "ds-sc",
                    "resource": "/datasets/dataton-desafios-scorecard.md",
                    "title": "Scorecard de Desafíos D1–D5",
                },
            ],
            "prose": (
                "La escala institucional del Datatón Urbano Punto Cero abarca ocho niveles (`0..7`): "
                "`0` Sin datos, `1` Identificado, `2` Documentado, `3` Depurado, `4` Estandarizado/Georreferenciado, "
                "`5` Integrado/Publicable, `6` Validado por institución y `7` Oficializado/En producción.\n\n"
                "**Política estricta de automatización**: el pipeline `lapaz-datos` aplica un **tope automático "
                "duro en `0..5`** (`nivel_actual <= 5`). Los niveles **`6..7` están prohibidos para generación "
                "automática** porque exigen **revisión humana institucional** formal, por lo que todas las filas "
                "mantienen `revision_humana_pendiente=True`. En el corte actual: "
                f"`readiness_max_nivel={max_nivel}`, `all_readiness_levels_le_5={str(all_le_5).lower()}`, "
                f"total=**{metas_sum.get('total', 0)}** metas (`con_datos={metas_sum.get('con_datos', 0)}`, "
                f"`fuente_candidata={metas_sum.get('fuente_candidata', 0)}`, `brecha={metas_sum.get('brecha', 0)}`).[^ds-metas][^ds-sc]\n\n"
                "### Resumen actual por desafío (D1–D5)\n\n"
                f"{desafios_bullets}\n\n"
                "Ver verificación reproducible en DuckDB: [Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md).\n\n"
                "[^ds-metas]: Concepto de dataset `datasets/dataton-metas-u4ssc.md`.\n"
                "[^ds-sc]: Concepto de dataset `datasets/dataton-desafios-scorecard.md`."
            ),
        },
        {
            "slug": "privacidad-educacion-d5",
            "title": "Regla de Cero PII, Validación DMS y Reconciliación Jerárquica de Educación D5",
            "description": (
                f"Certifica {pii_total} hallazgos PII en las tablas del Datatón, {d5_geo.get('geo_validado_count', 0)} "
                f"UEs validadas dentro de polígonos y {d5_geo.get('macro_dist_reconciled', 0)} reconciliaciones jerárquicas D5."
            ),
            "tags": ["rule", "privacidad", "pii", "educacion", "d5", "geodesia", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "ds-edu",
                    "resource": "/datasets/dataton-educacion-urbana.md",
                    "title": "Unidades Educativas D5",
                },
                {
                    "id": "ds-dist",
                    "resource": "/datasets/territorio-distritos.md",
                    "title": "Territorio Distritos Municipales",
                },
            ],
            "prose": (
                "Regula la ingestión pública segura del conjunto BD EDU DAT (`infraestructuras_2024` y "
                "`relevamiento_ue`) en [Unidades Educativas D5](../datasets/dataton-educacion-urbana.md) "
                "bajo clasificación `TLP:CLEAR` (`has_personal_data: false`):[^ds-edu][^ds-dist]\n\n"
                f"- **Cero datos personales (PII)**: lista blanca estricta de columnas y saneamiento por expresiones regulares (correos, CI y teléfonos). Resultado auditado: **`pii_check.total_hits = {pii_total}`**, `scrubbed_in_d5 = {pii_scrubbed}` ({pii_tables_str}).\n"
                f"- **Consolidación por `codigo_sie`**: `{dt_stats.get('infra_raw_rows', 0)}` filas de infraestructura + `{dt_stats.get('rel_raw_nonblank_rows', 0)}` filas no vacías de relevamiento → **{d5_geo.get('educacion_total_rows', 0)}** establecimientos (`joined_both={dt_stats.get('joined_both', 0)}`, `only_infra={dt_stats.get('only_infra', 0)}`, `only_rel={dt_stats.get('only_rel', 0)}`, `infra_sie_merged_disjoint={dt_stats.get('infra_sie_merged_disjoint', 0)}`, `infra_without_sie={dt_stats.get('infra_without_sie', 0)}`, `rel_orphan_rows_skipped={dt_stats.get('rel_orphan_rows_skipped', 0)}`).\n"
                f"- **Normalización DMS/decimal y validación espacial**: `{d5_geo.get('coords_parsed', 0)}` coordenadas parseadas (incluyendo variantes `O`, comillas faltantes y pares decimales), **`{d5_geo.get('coords_rejected', 0)}`** rechazada fuera de caja delimitadora municipal, **`{d5_geo.get('geo_validado_count', 0)}`** estrictamente dentro de polígonos TopoJSON oficiales y `{d5_geo.get('schools_geojson_features', 0)}` puntos publicados en `data/geo/unidades_educativas.geojson` redondeados a 5 decimales.\n"
                f"- **Reconciliación jerárquica Macrodistrito→Distrito**: **{d5_geo.get('macro_dist_reconciled', 0)}** discrepancias corregidas según [Territorio Distritos](../datasets/territorio-distritos.md) (excluyendo `{d5_geo.get('closed_or_limit_rows', 0)}` establecimientos cerrados o limítrofes de los totales activos: `{d5_geo.get('active_ue_by_macro', 0)}` UEs / `{_fmt_es_int(int(d5_geo.get('active_estudiantes_by_macro', 0)))}` estudiantes por macrodistrito y `{d5_geo.get('active_ue_by_distrito', 0)}` UEs / `{_fmt_es_int(int(d5_geo.get('active_estudiantes_by_distrito', 0)))}` estudiantes por distrito).\n\n"
                "[^ds-edu]: Concepto de dataset `datasets/dataton-educacion-urbana.md`.\n"
                "[^ds-dist]: Concepto de dataset `datasets/territorio-distritos.md`."
            ),
        },
    ]


def _build_computation_specs() -> list[dict[str, Any]]:
    return [
        {
            "slug": "cobertura-gamlp-macrodistritos",
            "title": "Cobertura de Observaciones GAMLP por Macrodistrito con Preservación de Residuos 1:0",
            "description": (
                "Consulta DuckDB sancionada que cuantifica las observaciones del Anuario GAMLP "
                "en los 9 Macrodistritos oficiales preservando explícitamente los 4 residuos 1:0."
            ),
            "tags": ["computation", "duckdb", "gamlp", "macrodistritos", "residuos", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "obs-gamlp",
                    "resource": "/datasets/gamlp-anuario-observaciones.md",
                    "title": "Observaciones Normalizadas GAMLP",
                },
                {
                    "id": "ds-macro",
                    "resource": "/datasets/territorio-macrodistritos.md",
                    "title": "Territorio Macrodistritos",
                },
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/datasets/gamlp-anuario-observaciones.md"},
                {"relation": "prov:used", "path": "/datasets/territorio-macrodistritos.md"},
                {"relation": "prov:used", "path": "/crosswalks/macrodistritos-variantes-texto.md"},
            ],
            "intro": (
                "Ejecuta un `LEFT JOIN` estricto desde [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md) "
                "hacia [Territorio Macrodistritos](../datasets/territorio-macrodistritos.md) leyendo "
                "claves con `all_varchar=true` y exponiendo los residuos `1:0` bajo `RESIDUAL_1_0` "
                "(ver [Regla de Residuos Territoriales](../rules/residuos-territoriales.md)).[^obs-gamlp][^ds-macro]"
            ),
            "sql": """WITH obs AS (
  SELECT
    serie_id,
    categoria_id,
    TRY_CAST(anio AS INTEGER) AS anio,
    nivel_territorial,
    NULLIF(TRIM(macrodistrito_codigo), '') AS macro_cod,
    TRIM(unidad_territorial_raw) AS unidad_raw,
    TRY_CAST(NULLIF(TRIM(valor), '') AS DOUBLE) AS valor
  FROM read_csv('datasets/gamlp_observaciones.csv', header=true, all_varchar=true)
),
macros AS (
  SELECT
    TRIM(macrodistrito_codigo) AS macro_cod,
    macrodistrito_nombre,
    tipo
  FROM read_csv('datasets/territorio_macrodistritos.csv', header=true, all_varchar=true)
)
SELECT
  COALESCE(m.macro_cod, 'RESIDUAL_1_0') AS macrodistrito_codigo,
  COALESCE(m.macrodistrito_nombre, o.unidad_raw) AS macrodistrito_o_residuo,
  COALESCE(m.tipo, 'residual') AS tipo,
  COUNT(*) AS total_observaciones,
  COUNT(o.valor) AS observaciones_numericas,
  COUNT(DISTINCT o.serie_id) AS series_cubiertas,
  MIN(o.anio) AS anio_min,
  MAX(o.anio) AS anio_max
FROM obs o
LEFT JOIN macros m ON o.macro_cod = m.macro_cod
WHERE o.nivel_territorial = 'macrodistrito'
GROUP BY 1, 2, 3
ORDER BY COALESCE(TRY_CAST(COALESCE(m.macro_cod, 'RESIDUAL_1_0') AS INTEGER), 99), 2;""",
            "footnotes": (
                "[^obs-gamlp]: Concepto de dataset `datasets/gamlp-anuario-observaciones.md`.\n"
                "[^ds-macro]: Concepto de dataset `datasets/territorio-macrodistritos.md`."
            ),
        },
        {
            "slug": "auditoria-territorial-superficie",
            "title": "Auditoría Territorial de Superficie Geodésica y Agregación de 23 Distritos a 9 Macrodistritos",
            "description": (
                "Consulta DuckDB sancionada que reconcilia la superficie geodésica corregida de los "
                "9 Macrodistritos frente a la suma de sus 23 Distritos Municipales e indicadores espaciales."
            ),
            "tags": ["computation", "duckdb", "territorio", "geodesia", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "ds-macro",
                    "resource": "/datasets/territorio-macrodistritos.md",
                    "title": "Territorio Macrodistritos",
                },
                {
                    "id": "ds-dist",
                    "resource": "/datasets/territorio-distritos.md",
                    "title": "Territorio Distritos Municipales",
                },
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/datasets/territorio-macrodistritos.md"},
                {"relation": "prov:used", "path": "/datasets/territorio-distritos.md"},
                {"relation": "prov:used", "path": "/crosswalks/distritos-a-macrodistritos.md"},
            ],
            "intro": (
                "Verifica la consistencia jerárquica entre [Territorio Macrodistritos](../datasets/territorio-macrodistritos.md) "
                "y [Territorio Distritos](../datasets/territorio-distritos.md), comprobando la "
                "corrección geodésica del Macrodistrito Sur (`4.784,77 ha`) y la suma exacta de los "
                "23 distritos municipales (ver [Regla de Corrección de Superficie Sur](../rules/correccion-superficie-sur.md)).[^ds-macro][^ds-dist]"
            ),
            "sql": """WITH m AS (
  SELECT
    TRIM(macrodistrito_codigo) AS macro_cod,
    macrodistrito_nombre,
    tipo,
    TRY_CAST(superficie_ha AS DOUBLE) AS macro_ha,
    TRY_CAST(superficie_ha_raw AS DOUBLE) AS macro_ha_raw,
    TRY_CAST(num_distritos AS INTEGER) AS num_distritos_decl,
    TRY_CAST(empresas_seprec AS INTEGER) AS empresas_seprec,
    TRY_CAST(puntos_financieros_asfi AS INTEGER) AS puntos_asfi,
    TRY_CAST(robos_2025 AS INTEGER) AS robos_2025
  FROM read_csv('datasets/territorio_macrodistritos.csv', header=true, all_varchar=true)
),
d AS (
  SELECT
    TRIM(macrodistrito_codigo) AS macro_cod,
    COUNT(*) AS distritos_contados,
    ROUND(SUM(TRY_CAST(superficie_ha AS DOUBLE)), 2) AS suma_distritos_ha
  FROM read_csv('datasets/territorio_distritos.csv', header=true, all_varchar=true)
  GROUP BY 1
)
SELECT
  m.macro_cod,
  m.macrodistrito_nombre,
  m.tipo,
  m.num_distritos_decl,
  d.distritos_contados,
  m.macro_ha,
  m.macro_ha_raw,
  d.suma_distritos_ha,
  ROUND(m.macro_ha - d.suma_distritos_ha, 2) AS delta_2020_vs_2016_ha,
  m.empresas_seprec,
  m.puntos_asfi,
  m.robos_2025
FROM m
LEFT JOIN d ON m.macro_cod = d.macro_cod
ORDER BY CAST(m.macro_cod AS INTEGER);""",
            "footnotes": (
                "[^ds-macro]: Concepto de dataset `datasets/territorio-macrodistritos.md`.\n"
                "[^ds-dist]: Concepto de dataset `datasets/territorio-distritos.md`."
            ),
        },
        {
            "slug": "perfil-calidad-aire-estaciones",
            "title": "Perfil Ponderado por Días del Índice de Calidad del Aire por Estación",
            "description": (
                "Consulta DuckDB sancionada que calcula el ICA histórico ponderado por días medidos, "
                "el máximo registrado y los meses en categoría Mala para las 3 estaciones de La Paz."
            ),
            "tags": ["computation", "duckdb", "ambiente", "calidad-aire", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "ds-est",
                    "resource": "/datasets/calidad-aire-estaciones.md",
                    "title": "Estaciones de Calidad del Aire",
                },
                {
                    "id": "ds-men",
                    "resource": "/datasets/calidad-aire-mensual.md",
                    "title": "Serie Mensual de Calidad del Aire",
                },
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/datasets/calidad-aire-estaciones.md"},
                {"relation": "prov:used", "path": "/datasets/calidad-aire-mensual.md"},
            ],
            "intro": (
                "Combina [Estaciones de Calidad del Aire](../datasets/calidad-aire-estaciones.md) "
                "con [Serie Mensual de Calidad del Aire](../datasets/calidad-aire-mensual.md) "
                "ponderando el promedio intensivo `ica_promedio` por `dias_medidos` para evitar "
                "sesgos por meses con baja cobertura muestral.[^ds-est][^ds-men]"
            ),
            "sql": """WITH est AS (
  SELECT
    estacion_id,
    estacion_nombre,
    macrodistrito_codigo,
    macrodistrito_nombre,
    distrito_codigo
  FROM read_csv('datasets/calidad_aire_estaciones.csv', header=true, all_varchar=true)
),
men AS (
  SELECT
    estacion_id,
    TRY_CAST(anio AS INTEGER) AS anio,
    TRY_CAST(ica_promedio AS DOUBLE) AS ica_promedio,
    TRY_CAST(ica_max AS DOUBLE) AS ica_max,
    TRY_CAST(dias_medidos AS INTEGER) AS dias_medidos,
    categoria_ica
  FROM read_csv('datasets/calidad_aire_mensual.csv', header=true, all_varchar=true)
)
SELECT
  e.estacion_id,
  e.estacion_nombre,
  e.macrodistrito_nombre,
  e.distrito_codigo,
  COUNT(*) AS meses_registrados,
  SUM(m.dias_medidos) AS total_dias_medidos,
  MIN(m.anio) AS anio_min,
  MAX(m.anio) AS anio_max,
  ROUND(SUM(m.ica_promedio * m.dias_medidos) / NULLIF(SUM(m.dias_medidos), 0), 2) AS ica_ponderado_dias,
  MAX(m.ica_max) AS ica_max_historico,
  SUM(CASE WHEN m.categoria_ica = 'Mala' THEN 1 ELSE 0 END) AS meses_categoria_mala
FROM men m
LEFT JOIN est e ON m.estacion_id = e.estacion_id
GROUP BY 1, 2, 3, 4
ORDER BY e.estacion_id;""",
            "footnotes": (
                "[^ds-est]: Concepto de dataset `datasets/calidad-aire-estaciones.md`.\n"
                "[^ds-men]: Concepto de dataset `datasets/calidad-aire-mensual.md`."
            ),
        },
        {
            "slug": "separacion-municipal-vs-departamental",
            "title": "Auditoría de Separación entre Indicadores Municipales (020101) y Contexto Departamental",
            "description": (
                "Consulta DuckDB sancionada que audita la cobertura de fuentes e indicadores "
                "federados por nivel territorial sin mezclar cifras departamentales con el núcleo municipal 020101."
            ),
            "tags": ["computation", "duckdb", "federado", "020101", "granularidad", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "ds-fed",
                    "resource": "/datasets/indicadores-federados-020101.md",
                    "title": "Indicadores Federados 020101",
                },
                {
                    "id": "ds-cat",
                    "resource": "/datasets/catalogo-fuentes-ecosistema.md",
                    "title": "Catálogo de Fuentes del Ecosistema",
                },
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/datasets/indicadores-federados-020101.md"},
                {"relation": "prov:used", "path": "/datasets/catalogo-fuentes-ecosistema.md"},
                {"relation": "prov:used", "path": "/crosswalks/codigos-dpa-20101-a-020101.md"},
            ],
            "intro": (
                "Desglosa [Indicadores Federados 020101](../datasets/indicadores-federados-020101.md) "
                "junto a [Catálogo de Fuentes](../datasets/catalogo-fuentes-ecosistema.md) por "
                "`nivel_territorial`, verificando que el núcleo municipal y macrodistrital de "
                "La Paz (`020101`) permanezca estrictamente separado del contexto departamental y nacional.[^ds-fed][^ds-cat]"
            ),
            "sql": """WITH fed AS (
  SELECT
    fuente_id,
    fuente_nombre,
    tema,
    nivel_territorial,
    TRY_CAST(anio AS INTEGER) AS anio,
    TRY_CAST(NULLIF(TRIM(valor), '') AS DOUBLE) AS valor
  FROM read_csv('datasets/federado_indicadores.csv', header=true, all_varchar=true)
),
cat AS (
  SELECT
    fuente_id,
    estado,
    TRY_CAST(registros_lapaz AS BIGINT) AS registros_lapaz
  FROM read_csv('datasets/fuentes_catalogo.csv', header=true, all_varchar=true)
)
SELECT
  f.nivel_territorial,
  COUNT(DISTINCT f.fuente_id) AS fuentes_activas,
  COUNT(*) AS filas_indicadores,
  MIN(f.anio) AS anio_min,
  MAX(f.anio) AS anio_max,
  COUNT(DISTINCT f.tema) AS temas_cubiertos
FROM fed f
LEFT JOIN cat c ON f.fuente_id = c.fuente_id
GROUP BY 1
ORDER BY 1;""",
            "footnotes": (
                "[^ds-fed]: Concepto de dataset `datasets/indicadores-federados-020101.md`.\n"
                "[^ds-cat]: Concepto de dataset `datasets/catalogo-fuentes-ecosistema.md`."
            ),
        },
        {
            "slug": "cobertura-metas-u4ssc",
            "title": "Cobertura de Metas U4SSC y Verificación del Tope Automático 0..5 por Desafío (D1–D5)",
            "description": (
                "Consulta DuckDB sancionada que agrega con_datos, fuente_candidata y brecha para "
                "los 5 desafíos del Datatón Punto Cero y asegura que todo nivel_actual cumpla <= 5."
            ),
            "tags": ["computation", "duckdb", "dataton", "u4ssc", "metas", "lapaz", "TLP:CLEAR"],
            "sources": [
                {
                    "id": "ds-metas",
                    "resource": "/datasets/dataton-metas-u4ssc.md",
                    "title": "Matriz de Metas U4SSC",
                },
                {
                    "id": "ds-sc",
                    "resource": "/datasets/dataton-desafios-scorecard.md",
                    "title": "Scorecard de Desafíos D1–D5",
                },
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/datasets/dataton-metas-u4ssc.md"},
                {"relation": "prov:used", "path": "/datasets/dataton-desafios-scorecard.md"},
                {"relation": "prov:used", "path": "/classifications/desafios-u4ssc.md"},
            ],
            "intro": (
                "Reconcilia [Metas U4SSC](../datasets/dataton-metas-u4ssc.md) contra "
                "[Scorecard de Desafíos D1–D5](../datasets/dataton-desafios-scorecard.md) leyendo "
                "ambos CSV con `all_varchar=true`, resume `con_datos`, `fuente_candidata` y `brecha` "
                "y **aborta con `error()`** si algún `nivel_actual` supera el tope automático `5` "
                "(ver [Regla de Escala de Preparación](../rules/escala-preparacion-dataton.md)).[^ds-metas][^ds-sc]"
            ),
            "sql": """WITH metas AS (
  SELECT
    TRIM(meta_id) AS meta_id,
    TRIM(desafio) AS desafio,
    TRIM(estado_cobertura) AS estado_cobertura,
    TRY_CAST(nivel_antes AS INTEGER) AS nivel_antes,
    TRY_CAST(nivel_actual AS INTEGER) AS nivel_actual,
    LOWER(TRIM(revision_humana_pendiente)) = 'true' AS revision_humana_pendiente
  FROM read_csv('datasets/dataton_metas_u4ssc.csv', header=true, all_varchar=true)
),
scorecard AS (
  SELECT
    TRIM(desafio) AS desafio,
    titulo,
    TRY_CAST(nivel_antes AS INTEGER) AS sc_nivel_antes,
    TRY_CAST(nivel_actual AS INTEGER) AS sc_nivel_actual,
    nivel_actual_nombre
  FROM read_csv('datasets/dataton_desafios_scorecard.csv', header=true, all_varchar=true)
)
SELECT
  s.desafio,
  s.titulo,
  COUNT(m.meta_id) AS total_metas,
  SUM(CASE WHEN m.estado_cobertura = 'con_datos' THEN 1 ELSE 0 END) AS con_datos,
  SUM(CASE WHEN m.estado_cobertura = 'fuente_candidata' THEN 1 ELSE 0 END) AS fuente_candidata,
  SUM(CASE WHEN m.estado_cobertura = 'brecha' THEN 1 ELSE 0 END) AS brecha,
  s.sc_nivel_antes AS nivel_antes,
  s.sc_nivel_actual AS nivel_actual,
  s.nivel_actual_nombre,
  MAX(m.nivel_actual) AS max_nivel_meta,
  SUM(CASE WHEN m.revision_humana_pendiente THEN 1 ELSE 0 END) AS metas_revision_humana_pendiente,
  CASE
    WHEN COALESCE(s.sc_nivel_actual, -1) BETWEEN 0 AND 5
     AND COALESCE(MAX(m.nivel_actual), 0) BETWEEN 0 AND 5 THEN TRUE
    ELSE error('Tope automático 0..5 violado: nivel_actual > 5 requiere revisión humana')
  END AS cumple_tope_le_5
FROM scorecard s
LEFT JOIN metas m ON s.desafio = m.desafio
GROUP BY 1, 2, 7, 8, 9
ORDER BY s.desafio;""",
            "footnotes": (
                "[^ds-metas]: Concepto de dataset `datasets/dataton-metas-u4ssc.md`.\n"
                "[^ds-sc]: Concepto de dataset `datasets/dataton-desafios-scorecard.md`."
            ),
        },
    ]


def _sync_stage_to_target(stage_dir: Path, target_dir: Path) -> None:
    """Replace contents of target_dir with stage_dir cleanly without removing .git."""
    target_dir.mkdir(parents=True, exist_ok=True)
    # Remove any existing children (preserving .git defensively if ever present)
    for child in list(target_dir.iterdir()):
        if child.name == ".git":
            continue
        if child.is_symlink() or child.is_file():
            child.unlink()
        elif child.is_dir():
            shutil.rmtree(child)
    # Copy staged tree cleanly (never copying symlinks)
    for child in sorted(stage_dir.iterdir(), key=lambda p: p.name):
        dest = target_dir / child.name
        if child.is_dir():
            shutil.copytree(child, dest, symlinks=False)
        else:
            shutil.copy2(child, dest)


def _assert_not_symlink(path: Path, label: str) -> None:
    if path.is_symlink():
        raise ValueError(f"Symlink not permitted for {label}: {path}")


def _assert_safe_data_path(path: Path, data_root_resolved: Path, label: str) -> None:
    _assert_not_symlink(path, label)
    resolved = path.resolve()
    if not resolved.is_relative_to(data_root_resolved):
        raise ValueError(f"Path outside data_dir not permitted for {label}: {path}")


def build_odkn_package(
    data_dir: Path = Path("data"),
    odkn_dir: Path = Path("odkn"),
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build or synchronize the federated ODKN v0.4 / OKF v0.3 bundle from ``data_dir``.

    Reads ``data_dir`` strictly read-only and emits a deterministic, idempotent bundle
    into ``odkn_dir``, running ``odkn.contracts.sync_schema_indexes`` and
    ``odkn.profiler.profile_bundle_dir(..., strict=True)`` on the staging tree BEFORE
    promoting to ``odkn_dir`` (fail-closed atomicity).
    """
    data_dir = Path(data_dir)
    odkn_dir = Path(odkn_dir)

    _assert_not_symlink(data_dir, "data_dir")
    _assert_not_symlink(odkn_dir, "odkn_dir")
    data_root_resolved = data_dir.resolve()

    manifest_path = data_dir / "manifest.json"
    processed_dir = data_dir / "processed"
    recon_path = processed_dir / "reconciliation_report.json"
    normalized_dir = data_dir / "normalized"
    geo_dir = data_dir / "geo"

    for p, lbl in (
        (manifest_path, "manifest.json"),
        (processed_dir, "data/processed"),
        (recon_path, "reconciliation_report.json"),
        (normalized_dir, "data/normalized"),
        (geo_dir, "data/geo"),
    ):
        _assert_safe_data_path(p, data_root_resolved, lbl)

    if not manifest_path.is_file():
        raise FileNotFoundError(f"Missing manifest: {manifest_path}")
    if not recon_path.is_file():
        raise FileNotFoundError(f"Missing reconciliation report: {recon_path}")

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError(f"Invalid manifest JSON in {manifest_path}: expected a JSON object.")
    manifest_files = manifest.get("files")
    if not isinstance(manifest_files, list):
        raise ValueError(
            f"Invalid manifest in {manifest_path}: 'files' must be a JSON list."
        )
    manifest_by_id: dict[str, dict[str, Any]] = {}
    for item in manifest_files:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            raise ValueError(
                f"Invalid manifest file entry in {manifest_path}: expected object with string 'id'."
            )
        manifest_by_id[item["id"]] = item

    recon = json.loads(recon_path.read_text(encoding="utf-8"))
    if not isinstance(recon, dict):
        raise ValueError(
            f"Invalid reconciliation report JSON in {recon_path}: expected a JSON object."
        )

    if generated_at is not None:
        raw_ts: Any = generated_at
    else:
        raw_ts = manifest.get("generated_at")
        if raw_ts is None:
            raise ValueError(
                "Missing generated_at in data/manifest.json and no override provided."
            )
    generated_at_iso, generated_at_dt = _normalize_rfc3339_utc(raw_ts)
    log_date = generated_at_iso[:10]

    # Compute exact WGS84 spatial bounding boxes directly from data/geo/
    macro_topo_path = geo_dir / "macrodistritos.topojson"
    air_geo_path = geo_dir / "estaciones_aire.geojson"
    if macro_topo_path.exists() or macro_topo_path.is_symlink():
        _assert_safe_data_path(macro_topo_path, data_root_resolved, "macrodistritos.topojson")
    if air_geo_path.exists() or air_geo_path.is_symlink():
        _assert_safe_data_path(air_geo_path, data_root_resolved, "estaciones_aire.geojson")
    municipal_bbox = (
        _compute_topojson_bbox(macro_topo_path)
        if macro_topo_path.is_file()
        else [-68.261104, -16.608977, -67.623439, -15.496734]
    )
    air_bbox = (
        _compute_geojson_points_bbox(air_geo_path)
        if air_geo_path.is_file()
        else municipal_bbox
    )

    # Read normalized CSVs strictly read-only into memory for contract/classification generation
    csv_rows_by_id: dict[str, list[dict[str, str]]] = {}
    for cfg in DATASET_CONFIGS:
        src_csv = normalized_dir / cfg.csv_name
        _assert_safe_data_path(src_csv, data_root_resolved, f"normalized CSV {cfg.csv_name}")
        if not src_csv.is_file():
            raise FileNotFoundError(f"Missing normalized CSV: {src_csv}")
        expected = manifest_by_id.get(cfg.dataset_id)
        if expected is None:
            raise ValueError(
                f"Missing manifest entry for dataset '{cfg.dataset_id}' in {manifest_path}"
            )
        expected_rel_path = f"data/normalized/{cfg.csv_name}"
        manifest_entry_path = expected.get("path")
        if (
            not isinstance(manifest_entry_path, str)
            or manifest_entry_path != expected_rel_path
            or ".." in Path(manifest_entry_path).parts
        ):
            raise ValueError(
                f"Invalid manifest path for dataset '{cfg.dataset_id}' in {manifest_path}: "
                f"expected {expected_rel_path!r}, got {manifest_entry_path!r}"
            )
        if "sha256" not in expected or "bytes" not in expected:
            raise ValueError(
                f"Manifest entry for dataset '{cfg.dataset_id}' in {manifest_path} is missing 'sha256' or 'bytes'."
            )
        actual_sha, actual_bytes = _sha256_file(src_csv)
        if actual_sha != expected["sha256"]:
            raise ValueError(
                f"SHA-256 mismatch for {src_csv}: {actual_sha} != manifest {expected['sha256']}"
            )
        if actual_bytes != int(expected["bytes"]):
            raise ValueError(
                f"Byte size mismatch for {src_csv}: {actual_bytes} != manifest {expected['bytes']}"
            )
        csv_rows_by_id[cfg.dataset_id] = _read_csv_rows(src_csv)

    odkn_dir.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".odkn-stage-", dir=odkn_dir.parent) as tmp_name:
        stage = Path(tmp_name)

        # ------------------------------------------------------------------
        # 1. DATASETS: vendored CSVs + Plane 0 contracts + Plane 1 concepts + Plane 2 sidecars
        # ------------------------------------------------------------------
        ds_dir = stage / "datasets"
        ds_dir.mkdir(parents=True, exist_ok=True)

        ds_dp_resources: list[dict[str, Any]] = []
        ds_hashes: dict[str, dict[str, Any]] = {}
        ds_texts: dict[str, tuple[str, str]] = {}

        for cfg in DATASET_CONFIGS:
            src_csv = normalized_dir / cfg.csv_name
            dst_csv = ds_dir / cfg.csv_name
            shutil.copyfile(src_csv, dst_csv)
            csv_sha, csv_bytes = _sha256_file(dst_csv)

            rows = csv_rows_by_id[cfg.dataset_id]
            ds_desc, ds_summary = _resolve_dataset_texts(cfg, csv_rows_by_id, recon)
            ds_texts[cfg.slug] = (ds_desc, ds_summary)

            schema_path = ds_dir / f"{cfg.slug}.schema.json"
            _write_json(schema_path, _build_dataset_schema_json(cfg, rows))
            schema_sha, _ = _sha256_file(schema_path)

            odcs_path = ds_dir / f"{cfg.slug}.odcs.yaml"
            _write_yaml(odcs_path, _build_dataset_odcs_yaml(cfg, rows, description=ds_desc))
            odcs_sha, _ = _sha256_file(odcs_path)

            ds_dp_resources.append(
                {
                    "name": cfg.slug,
                    "path": cfg.csv_name,
                    "format": "csv",
                    "mediatype": "text/csv",
                    "schema": f"{cfg.slug}.schema.json",
                }
            )
            ds_hashes[cfg.slug] = {
                "csv_sha": csv_sha,
                "csv_bytes": csv_bytes,
                "schema_sha": schema_sha,
                "odcs_sha": odcs_sha,
                "rows_count": len(rows),
            }

        ds_dp_path = ds_dir / "datapackage.yaml"
        _write_yaml(
            ds_dp_path,
            {
                "name": "lapaz-datos-datasets",
                "title": "La Paz Datos — Conjuntos Tabulares Normalizados (020101)",
                "resources": ds_dp_resources,
            },
        )
        ds_dp_sha, _ = _sha256_file(ds_dp_path)

        ds_index_lines = ["# Datasets", ""]
        for cfg in DATASET_CONFIGS:
            info = ds_hashes[cfg.slug]
            ds_desc, ds_summary = ds_texts[cfg.slug]
            rows = csv_rows_by_id[cfg.dataset_id]
            t_start, t_end = _derive_dataset_temporal_bounds(
                cfg.dataset_id, rows, generated_at_iso
            )
            bbox = (
                air_bbox
                if cfg.dataset_id in {"calidad_aire_estaciones", "calidad_aire_mensual"}
                else municipal_bbox
            )

            distributions: list[dict[str, Any]] = [
                {
                    "path": f"/datasets/{cfg.csv_name}",
                    "sha256": info["csv_sha"],
                    "format": "csv",
                    "media_type": "text/csv",
                    "byte_size": info["csv_bytes"],
                },
                {
                    "ref": f"{RAW_REPO_BASE_URL}/data/normalized/{cfg.parquet_name}",
                    "format": "parquet",
                    "media_type": "application/vnd.apache.parquet",
                },
            ]
            distributions.extend(cfg.extra_remote_distributions)

            fm = {
                "type": "Dataset",
                "title": cfg.title,
                "description": ds_desc,
                "resource": f"/datasets/{cfg.csv_name}",
                "tags": cfg.tags,
                "status": "draft",
                "sources": [
                    {
                        "id": "csv-local",
                        "resource": f"/datasets/{cfg.csv_name}",
                        "title": f"Instantánea CSV normalizada ({info['rows_count']} filas, UTF-8 sin BOM, LF)",
                    },
                    {
                        "id": "dp-datasets",
                        "resource": "/datasets/datapackage.yaml",
                        "title": "Data Package Frictionless v2 de datasets de La Paz Datos",
                    },
                    {
                        "id": "contrato-odcs",
                        "resource": f"/datasets/{cfg.slug}.odcs.yaml",
                        "title": f"Contrato ODCS v3.2.0 de {cfg.slug}",
                    },
                ],
                "generated": {
                    "by": GENERATED_BY,
                    "at": generated_at_iso,
                },
                "x-odkn": {
                    "coverage": {
                        "temporal": {
                            "start": t_start,
                            "end": t_end,
                            "accrual_periodicity": cfg.accrual_periodicity,
                        },
                        "spatial_bbox": bbox,
                    },
                    "metadata": [
                        {
                            "standard": "datapackage/2.0",
                            "path": "/datasets/datapackage.yaml",
                            "sha256": ds_dp_sha,
                        }
                    ],
                    "contracts": [
                        {
                            "standard": "tableschema/2.0",
                            "path": f"/datasets/{cfg.slug}.schema.json",
                            "sha256": info["schema_sha"],
                            "format": "csv",
                        },
                        {
                            "standard": "odcs/3.2",
                            "path": f"/datasets/{cfg.slug}.odcs.yaml",
                            "sha256": info["odcs_sha"],
                        },
                    ],
                    "distributions": distributions,
                    "lineage": cfg.lineage,
                    "relations": cfg.relations,
                },
            }

            links_block = "\n".join(f"- {lnk}" for lnk in cfg.related_links_md)
            body = (
                f"# {cfg.title}\n\n"
                f"{ds_summary}[^csv-local]\n\n"
                f"El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, "
                f"`{cfg.slug}.schema.json` y `{cfg.slug}.odcs.yaml` (ver índice derivado en "
                f"[Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]\n\n"
                f"## Referencias relacionadas\n\n"
                f"{links_block}\n\n"
                f"[^csv-local]: Archivo CSV local normalizado (`datasets/{cfg.csv_name}`, `{info['rows_count']}` filas).\n"
                f"[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).\n"
                f"[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/{cfg.slug}.odcs.yaml`)."
            )
            _write_text_lf(ds_dir / f"{cfg.slug}.md", _render_markdown_with_frontmatter(fm, body))
            ds_index_lines.append(f"* [{cfg.title}]({cfg.slug}.md) - {ds_desc}")

            concept_id = f"datasets/{cfg.slug}"
            _write_json(
                stage / ".odkn" / "access" / "datasets" / f"{cfg.slug}.access.json",
                _build_access_sidecar(
                    concept_id=concept_id,
                    resource_id=f"{cfg.slug}-csv",
                    distribution_ref=f"datasets/{cfg.csv_name}",
                    contract_ref=f"datasets/{cfg.slug}.schema.json",
                    byte_size=info["csv_bytes"],
                ),
            )
            _write_json(
                stage / ".odkn" / "policy" / "datasets" / f"{cfg.slug}.policy.json",
                _build_policy_sidecar(concept_id),
            )

        _write_text_lf(ds_dir / "index.md", "\n".join(ds_index_lines))

        # ------------------------------------------------------------------
        # 2. CLASSIFICATIONS (7 CSV-backed concepts + datapackage + schemas + sidecars)
        # ------------------------------------------------------------------
        cls_dir = stage / "classifications"
        cls_dir.mkdir(parents=True, exist_ok=True)
        cls_specs = _build_classification_specs(
            macro_rows=csv_rows_by_id["territorio_macrodistritos"],
            dist_rows=csv_rows_by_id["territorio_distritos"],
            gamlp_cat_rows=csv_rows_by_id["gamlp_catalogo"],
            fuentes_cat_rows=csv_rows_by_id["fuentes_catalogo"],
            dataton_desafios_rows=csv_rows_by_id["dataton_desafios_scorecard"],
            catalogo_sit_indice_rows=csv_rows_by_id["catalogo_sit_indice"],
        )

        cls_dp_resources: list[dict[str, Any]] = []
        cls_hashes: dict[str, dict[str, Any]] = {}
        for spec in cls_specs:
            slug = spec["slug"]
            csv_path = cls_dir / f"{slug}.csv"
            fieldnames = [f[0] for f in spec["fields"]]
            _write_csv(csv_path, fieldnames, spec["rows"])
            csv_sha, csv_bytes = _sha256_file(csv_path)

            schema_path = cls_dir / f"{slug}.schema.json"
            _write_json(schema_path, _build_classification_schema_json(spec["fields"]))
            schema_sha, _ = _sha256_file(schema_path)

            cls_dp_resources.append(
                {
                    "name": slug,
                    "path": f"{slug}.csv",
                    "format": "csv",
                    "mediatype": "text/csv",
                    "schema": f"{slug}.schema.json",
                }
            )
            cls_hashes[slug] = {
                "csv_sha": csv_sha,
                "csv_bytes": csv_bytes,
                "schema_sha": schema_sha,
                "rows_count": len(spec["rows"]),
            }

        cls_dp_path = cls_dir / "datapackage.yaml"
        _write_yaml(
            cls_dp_path,
            {
                "name": "lapaz-datos-classifications",
                "title": "La Paz Datos — Clasificaciones Oficiales y Listas Controladas",
                "resources": cls_dp_resources,
            },
        )
        cls_dp_sha, _ = _sha256_file(cls_dp_path)

        cls_index_lines = ["# Clasificaciones", ""]
        for spec in cls_specs:
            slug = spec["slug"]
            info = cls_hashes[slug]
            fm = {
                "type": "Classification",
                "title": spec["title"],
                "description": spec["description"],
                "resource": f"/classifications/{slug}.csv",
                "tags": spec["tags"],
                "status": "draft",
                "sources": [
                    {
                        "id": "csv-clasificacion",
                        "resource": f"/classifications/{slug}.csv",
                        "title": f"Tabla CSV de clasificación ({info['rows_count']} códigos)",
                    },
                    {
                        "id": "dp-clasificaciones",
                        "resource": "/classifications/datapackage.yaml",
                        "title": "Data Package Frictionless v2 de clasificaciones",
                    },
                ],
                "generated": {
                    "by": GENERATED_BY,
                    "at": generated_at_iso,
                },
                "x-odkn": {
                    "metadata": [
                        {
                            "standard": "datapackage/2.0",
                            "path": "/classifications/datapackage.yaml",
                            "sha256": cls_dp_sha,
                        }
                    ],
                    "contracts": [
                        {
                            "standard": "tableschema/2.0",
                            "path": f"/classifications/{slug}.schema.json",
                            "sha256": info["schema_sha"],
                            "format": "csv",
                        }
                    ],
                    "distributions": [
                        {
                            "path": f"/classifications/{slug}.csv",
                            "sha256": info["csv_sha"],
                            "format": "csv",
                            "media_type": "text/csv",
                            "byte_size": info["csv_bytes"],
                        }
                    ],
                    "lineage": spec["lineage"],
                    "relations": spec["relations"],
                },
            }
            body = (
                f"# {spec['title']}\n\n"
                f"{spec['prose']}[^csv-clasificacion]\n\n"
                f"El esquema de columnas (`code`, `label`, `valid_from`, `valid_to`) se declara en "
                f"`classifications/datapackage.yaml` y `{slug}.schema.json` (ver "
                f"[Variables](../variables/index.md)).[^dp-clasificaciones]\n\n"
                f"[^csv-clasificacion]: Tabla CSV controlada (`classifications/{slug}.csv`, `{info['rows_count']}` códigos).\n"
                f"[^dp-clasificaciones]: Descriptor Frictionless v2 (`classifications/datapackage.yaml`)."
            )
            _write_text_lf(cls_dir / f"{slug}.md", _render_markdown_with_frontmatter(fm, body))
            cls_index_lines.append(f"* [{spec['title']}]({slug}.md) - {spec['description']}")

            concept_id = f"classifications/{slug}"
            _write_json(
                stage / ".odkn" / "access" / "classifications" / f"{slug}.access.json",
                _build_access_sidecar(
                    concept_id=concept_id,
                    resource_id=f"{slug}-csv",
                    distribution_ref=f"classifications/{slug}.csv",
                    contract_ref=f"classifications/{slug}.schema.json",
                    byte_size=info["csv_bytes"],
                ),
            )
            _write_json(
                stage / ".odkn" / "policy" / "classifications" / f"{slug}.policy.json",
                _build_policy_sidecar(concept_id),
            )

        _write_text_lf(cls_dir / "index.md", "\n".join(cls_index_lines))

        # ------------------------------------------------------------------
        # 3. CROSSWALKS (5 standalone XKOS CSV crosswalks + datapackage + schemas + sidecars)
        # ------------------------------------------------------------------
        cw_dir = stage / "crosswalks"
        cw_dir.mkdir(parents=True, exist_ok=True)
        cw_specs = _build_crosswalk_specs(
            macro_rows=csv_rows_by_id["territorio_macrodistritos"],
            dist_rows=csv_rows_by_id["territorio_distritos"],
            gamlp_cat_rows=csv_rows_by_id["gamlp_catalogo"],
            gamlp_obs_rows=csv_rows_by_id["gamlp_observaciones"],
            catalogo_sit_cw_rows=csv_rows_by_id["catalogo_sit_crosswalk"],
        )

        cw_columns = [
            "source_code",
            "target_code",
            "valid_from",
            "valid_to",
            "cardinality",
            "weight",
            "rule_ref",
        ]
        cw_schema_template = _build_crosswalk_schema_json()
        cw_dp_resources: list[dict[str, Any]] = []
        cw_hashes: dict[str, dict[str, Any]] = {}

        for spec in cw_specs:
            slug = spec["slug"]
            # Sanity-check M:N / 1:N weight sums in Python before writing
            weight_groups: dict[tuple[str, str], Decimal] = defaultdict(Decimal)
            for row in spec["rows"]:
                if row["cardinality"] in {"1:N", "M:N"}:
                    weight_groups[(row["source_code"], row["valid_from"])] += Decimal(row["weight"])
            for grp, total_w in weight_groups.items():
                if abs(total_w - Decimal("1.00")) > Decimal("0.000001"):
                    raise ValueError(f"Crosswalk {slug} group {grp} weight sum != 1.0: {total_w}")

            csv_path = cw_dir / f"{slug}.csv"
            _write_csv(csv_path, cw_columns, spec["rows"])
            csv_sha, csv_bytes = _sha256_file(csv_path)

            schema_path = cw_dir / f"{slug}.schema.json"
            _write_json(schema_path, cw_schema_template)
            schema_sha, _ = _sha256_file(schema_path)

            cw_dp_resources.append(
                {
                    "name": slug,
                    "path": f"{slug}.csv",
                    "format": "csv",
                    "mediatype": "text/csv",
                    "schema": f"{slug}.schema.json",
                }
            )
            cw_hashes[slug] = {
                "csv_sha": csv_sha,
                "csv_bytes": csv_bytes,
                "schema_sha": schema_sha,
                "rows_count": len(spec["rows"]),
            }

        cw_dp_path = cw_dir / "datapackage.yaml"
        _write_yaml(
            cw_dp_path,
            {
                "name": "lapaz-datos-crosswalks",
                "title": "La Paz Datos — Tablas de Correspondencia XKOS",
                "resources": cw_dp_resources,
            },
        )
        cw_dp_sha, _ = _sha256_file(cw_dp_path)

        cw_index_lines = ["# Correspondencias (Crosswalks)", ""]
        for spec in cw_specs:
            slug = spec["slug"]
            info = cw_hashes[slug]
            fm = {
                "type": "Crosswalk",
                "title": spec["title"],
                "description": spec["description"],
                "resource": f"/crosswalks/{slug}.csv",
                "tags": spec["tags"],
                "status": "draft",
                "sources": [
                    {
                        "id": "csv-crosswalk",
                        "resource": f"/crosswalks/{slug}.csv",
                        "title": f"Tabla CSV XKOS ({info['rows_count']} filas)",
                    },
                    {
                        "id": "dp-crosswalks",
                        "resource": "/crosswalks/datapackage.yaml",
                        "title": "Data Package Frictionless v2 de correspondencias XKOS",
                    },
                ],
                "generated": {
                    "by": GENERATED_BY,
                    "at": generated_at_iso,
                },
                "x-odkn": {
                    "metadata": [
                        {
                            "standard": "datapackage/2.0",
                            "path": "/crosswalks/datapackage.yaml",
                            "sha256": cw_dp_sha,
                        }
                    ],
                    "contracts": [
                        {
                            "standard": "tableschema/2.0",
                            "path": f"/crosswalks/{slug}.schema.json",
                            "sha256": info["schema_sha"],
                            "format": "csv",
                        }
                    ],
                    "distributions": [
                        {
                            "path": f"/crosswalks/{slug}.csv",
                            "sha256": info["csv_sha"],
                            "format": "csv",
                            "media_type": "text/csv",
                            "byte_size": info["csv_bytes"],
                        }
                    ],
                    "lineage": spec["lineage"],
                    "relations": spec["relations"],
                },
            }
            body = (
                f"# {spec['title']}\n\n"
                f"{spec['prose']}[^csv-crosswalk]\n\n"
                f"El contrato tabular XKOS (`source_code`, `target_code`, `valid_from`, `valid_to`, "
                f"`cardinality`, `weight`, `rule_ref`) se declara en `crosswalks/datapackage.yaml` y "
                f"`{slug}.schema.json`.[^dp-crosswalks]\n\n"
                f"[^csv-crosswalk]: Tabla de correspondencia XKOS (`crosswalks/{slug}.csv`, `{info['rows_count']}` filas).\n"
                f"[^dp-crosswalks]: Descriptor Frictionless v2 (`crosswalks/datapackage.yaml`)."
            )
            _write_text_lf(cw_dir / f"{slug}.md", _render_markdown_with_frontmatter(fm, body))
            cw_index_lines.append(f"* [{spec['title']}]({slug}.md) - {spec['description']}")

            concept_id = f"crosswalks/{slug}"
            _write_json(
                stage / ".odkn" / "access" / "crosswalks" / f"{slug}.access.json",
                _build_access_sidecar(
                    concept_id=concept_id,
                    resource_id=f"{slug}-csv",
                    distribution_ref=f"crosswalks/{slug}.csv",
                    contract_ref=f"crosswalks/{slug}.schema.json",
                    byte_size=info["csv_bytes"],
                ),
            )
            _write_json(
                stage / ".odkn" / "policy" / "crosswalks" / f"{slug}.policy.json",
                _build_policy_sidecar(concept_id),
            )

        _write_text_lf(cw_dir / "index.md", "\n".join(cw_index_lines))

        # ------------------------------------------------------------------
        # 4. RULES (10 concepts grounded dynamically in reconciliation_report.json)
        # ------------------------------------------------------------------
        rules_dir = stage / "rules"
        rules_dir.mkdir(parents=True, exist_ok=True)
        rule_specs = _build_rule_specs(
            recon,
            csv_rows_by_id["gamlp_observaciones"],
            catalogo_sit_indice_rows=csv_rows_by_id["catalogo_sit_indice"],
        )
        rule_index_lines = ["# Reglas de Calidad y Normalización", ""]
        for spec in rule_specs:
            slug = spec["slug"]
            fm = {
                "type": "Rule",
                "title": spec["title"],
                "description": spec["description"],
                "tags": spec["tags"],
                "status": "draft",
                "sources": spec["sources"],
                "generated": {
                    "by": GENERATED_BY,
                    "at": generated_at_iso,
                },
                "x-odkn": {
                    "relations": [
                        {"predicate": "dct:spatial", "ref": "wd:Q1491"},
                    ]
                },
            }
            body = f"# {spec['title']}\n\n{spec['prose']}"
            _write_text_lf(rules_dir / f"{slug}.md", _render_markdown_with_frontmatter(fm, body))
            rule_index_lines.append(f"* [{spec['title']}]({slug}.md) - {spec['description']}")

        _write_text_lf(rules_dir / "index.md", "\n".join(rule_index_lines))

        # ------------------------------------------------------------------
        # 5. VARIABLES (15 selective DRY concepts; variables/index.md synced by odkn schema-index)
        # ------------------------------------------------------------------
        var_dir = stage / "variables"
        var_dir.mkdir(parents=True, exist_ok=True)
        var_specs = _build_variable_specs(
            gamlp_cat_rows=csv_rows_by_id["gamlp_catalogo"],
            fuentes_cat_rows=csv_rows_by_id["fuentes_catalogo"],
        )
        var_index_lines = [
            "# Variables",
            "",
            "Variables semánticas selectivas vinculadas a contratos físicos Plane 0 bajo disciplina Contract-First DRY.",
            "",
        ]
        for spec in var_specs:
            slug = spec["slug"]
            fm = {
                "type": "Variable",
                "title": spec["title"],
                "description": spec["description"],
                "resource": spec["resource"],
                "tags": spec["tags"],
                "status": "draft",
                "sources": spec["sources"],
                "generated": {
                    "by": GENERATED_BY,
                    "at": generated_at_iso,
                },
                "x-odkn": {
                    "relations": spec["relations"],
                },
            }
            body = f"# {spec['title']}\n\n{spec['prose']}"
            _write_text_lf(var_dir / f"{slug}.md", _render_markdown_with_frontmatter(fm, body))
            var_index_lines.append(f"* [{spec['title']}]({slug}.md) - {spec['description']}")

        _write_text_lf(var_dir / "index.md", "\n".join(var_index_lines))

        # ------------------------------------------------------------------
        # 6. ATTESTED COMPUTATIONS (5 real DuckDB SQL queries)
        # ------------------------------------------------------------------
        comp_dir = stage / "computations"
        comp_dir.mkdir(parents=True, exist_ok=True)
        comp_specs = _build_computation_specs()
        comp_index_lines = ["# Computaciones Sancionadas", ""]
        for spec in comp_specs:
            slug = spec["slug"]
            fm = {
                "type": "Attested Computation",
                "title": spec["title"],
                "description": spec["description"],
                "runtime": "duckdb",
                "parameters": [
                    {
                        "name": "bundle_dir",
                        "type": "string",
                        "description": "Directorio raíz del paquete ODKN desde donde se resuelven las rutas relativas datasets/*.csv (por defecto: odkn).",
                    }
                ],
                "tags": spec["tags"],
                "status": "draft",
                "sources": spec["sources"],
                "generated": {
                    "by": GENERATED_BY,
                    "at": generated_at_iso,
                },
                "x-odkn": {
                    "lineage": spec["lineage"],
                    "relations": [
                        {"predicate": "dct:spatial", "ref": "wd:Q1491"},
                    ],
                },
            }
            body = (
                f"# {spec['title']}\n\n"
                f"{spec['intro']}\n\n"
                f"# Computation\n\n"
                f"```sql\n{spec['sql']}\n```\n\n"
                f"{spec['footnotes']}"
            )
            _write_text_lf(comp_dir / f"{slug}.md", _render_markdown_with_frontmatter(fm, body))
            comp_index_lines.append(f"* [{spec['title']}]({slug}.md) - {spec['description']}")

        _write_text_lf(comp_dir / "index.md", "\n".join(comp_index_lines))

        # ------------------------------------------------------------------
        # 7. ROOT index.md (ONLY index.md with YAML frontmatter) & log.md (NO frontmatter)
        # ------------------------------------------------------------------
        total_obs = len(csv_rows_by_id["gamlp_observaciones"])
        total_sit_obs = len(csv_rows_by_id["catalogo_sit_observaciones"])
        total_metas = len(csv_rows_by_id["dataton_metas_u4ssc"])
        total_fed = len(csv_rows_by_id["federado_indicadores"])
        root_fm = {
            "okf_version": "0.3",
            "title": "La Paz Datos — Paquete Federado ODKN del Municipio de Nuestra Señora de La Paz (020101)",
            "description": (
                "Paquete de conocimiento abierto ODKN v0.4 sobre OKF v0.3 que integra las 60 series "
                "del Anuario Estadístico Municipal del GAMLP, el Catálogo Estadístico SIT, "
                "cartografía oficial de 9 Macrodistritos y 23 Distritos, monitoreo de calidad del aire, "
                "metas U4SSC y educación urbana D5 del Datatón Punto Cero e indicadores federados del "
                "ecosistema datos-bo para el Municipio de Nuestra Señora de La Paz (020101)."
            ),
            "license": "CC-BY-4.0",
            "x-odkn": {
                "base_uri": BUNDLE_BASE_URI,
                "tlp_ceiling": "TLP:CLEAR",
                "trust_policy": "gradual",
                "prefixes": BUNDLE_PREFIXES,
                "type_map": {
                    "Classification": "data",
                    "Crosswalk": "data",
                },
            },
        }
        root_body = (
            "# La Paz Datos — Paquete Federado ODKN v0.4\n\n"
            "Paquete autocontenido e interconectado de conocimiento abierto para el "
            "**Municipio de Nuestra Señora de La Paz** (código INE DPA `020101`, Wikidata `wd:Q1491`).\n\n"
            "## Secciones\n\n"
            f"* [Datasets](datasets/index.md) - {len(DATASET_CONFIGS)} conjuntos tabulares normalizados con contratos Frictionless v2, Table Schema 2.0 y ODCS v3.2.\n"
            f"* [Clasificaciones](classifications/index.md) - {len(cls_specs)} listas controladas territoriales, temáticas, editoriales SIT, desafíos U4SSC y fuentes.\n"
            f"* [Correspondencias](crosswalks/index.md) - {len(cw_specs)} tablas XKOS con vigencias semiabiertas, pesos de coautoría, emparejamiento SIT↔Anuario y residuos 1:0 explícitos.\n"
            f"* [Variables](variables/index.md) - {len(var_specs)} variables semánticas selectivas e índice Contract-First DRY generado por `odkn schema-index`.\n"
            f"* [Reglas](rules/index.md) - {len(rule_specs)} reglas de calidad, normalización, deduplicación SIT, tope Datatón `0..5`, privacidad D5 y geodesia.\n"
            f"* [Computaciones](computations/index.md) - {len(comp_specs)} consultas DuckDB reproducibles sobre las distribuciones CSV vendoreadas.\n"
            "* [Registro de cambios](log.md) - Historial cronológico de construcción del paquete."
        )
        _write_text_lf(stage / "index.md", _render_markdown_with_frontmatter(root_fm, root_body))

        log_md = (
            "# Registro de cambios\n\n"
            f"## {log_date}\n\n"
            f"- Generación determinista del paquete federado ODKN v0.4 / OKF v0.3 para el Municipio de Nuestra Señora de La Paz (`020101`) a partir del corte `{generated_at_iso}`.\n"
            f"- Publicación de {len(DATASET_CONFIGS)} datasets normalizados (`{total_obs:,}` observaciones GAMLP, `{total_sit_obs:,}` observaciones SIT, `{total_metas}` metas U4SSC/D5 y `{total_fed:,}` indicadores federados `datos-bo`), {len(cls_specs)} clasificaciones CSV, {len(cw_specs)} correspondencias XKOS, {len(var_specs)} variables selectivas, {len(rule_specs)} reglas de auditoría y {len(comp_specs)} computaciones DuckDB.\n"
            "- Sincronización de `variables/index.md` (`odkn schema-index`) y generación de sidecars `.odkn/{access,policy,drift}/` bajo frontera de confianza de agente (`status: draft`, sin `verified[]`).\n"
        )
        _write_text_lf(stage / "log.md", log_md)

        # ------------------------------------------------------------------
        # 8. In-process Contract-First DRY schema-index sync & strict CSV profiling
        #    Executed on `stage` BEFORE promoting into `odkn_dir` (fail-closed atomicity)
        # ------------------------------------------------------------------
        schema_sync = sync_schema_indexes(stage, check=False)
        profile_summary = profile_bundle_dir(stage, now=generated_at_dt, strict=True)

        # Promote verified staged bundle into odkn_dir cleanly
        _sync_stage_to_target(stage, odkn_dir)

    run_hb = profile_summary.get("run_heartbeat", {})
    return {
        "odkn_dir": str(odkn_dir),
        "generated_at": generated_at_iso,
        "counts": {
            "datasets": len(DATASET_CONFIGS),
            "classifications": len(cls_specs),
            "crosswalks": len(cw_specs),
            "variables": len(var_specs),
            "rules": len(rule_specs),
            "computations": len(comp_specs),
        },
        "schema_index": schema_sync,
        "profile": {
            "profiled": len(profile_summary.get("profiled", [])),
            "drifted": int(run_hb.get("drifted_count", 0)),
            "skipped": len(profile_summary.get("skipped", [])),
            "errors": int(run_hb.get("error_count", 0)),
        },
    }


main = build_odkn_package
