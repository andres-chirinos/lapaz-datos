"""End-to-end atomic ETL orchestrator for `lapaz-datos` (F8–F9).

Coordinates GAMLP 60-series extraction, La Paz vector geometries & air quality/civic
point layers, and 21+ federated `datos-bo` extractors with transactional staging,
`--keep-snapshot-on-error` resilience, UTF-8 (no BOM, LF) CSV + Parquet parity,
`data/manifest.json`, and `data/processed/reconciliation_report.json`.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import math
import os
import re
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from lapaz_datos import MUNICIPIO_CODIGO, MUNICIPIO_NOMBRE
from lapaz_datos.catalogo_sit import (
    CATALOGO_SIT_CROSSWALK_COLUMNS,
    CATALOGO_SIT_CROSSWALK_SCHEMA,
    CATALOGO_SIT_INDICE_COLUMNS,
    CATALOGO_SIT_INDICE_SCHEMA,
    CATALOGO_SIT_OBS_COLUMNS,
    CATALOGO_SIT_OBS_SCHEMA,
    extract_catalogo_sit,
)
from lapaz_datos.dataton import (
    DATATON_BASE_DIGITAL_COLUMNS,
    DATATON_BASE_DIGITAL_SCHEMA,
    DATATON_DESAFIOS_COLUMNS,
    DATATON_DESAFIOS_SCHEMA,
    DATATON_EDUCACION_COLUMNS,
    DATATON_EDUCACION_SCHEMA,
    DATATON_METAS_COLUMNS,
    DATATON_METAS_SCHEMA,
    DATATON_REPO_URL,
    _scan_pii_hits,
    extract_dataton,
)
from lapaz_datos.federated import (
    CATALOG_ONLY_SOURCES,
    FEDERADO_COLUMNS,
    FUENTES_CATALOGO_COLUMNS,
    SPATIAL_OVERLAY_SOURCE_COLUMNS,
    SpatialOverlays,
    extract_all_federated,
)
from lapaz_datos.gamlp import (
    CATALOGO_COLUMNS,
    OBSERVACIONES_COLUMNS,
    extract_gamlp,
)
from lapaz_datos.geo import (
    AIRE_MENSUAL_COLUMNS,
    ESTACIONES_AIRE_COLUMNS,
    DistritoRecord,
    LaPazSpatialIndex,
    MacroRecord,
    extract_air_quality,
    extract_civic_points,
    extract_territorial_geometries,
)

EDUCATION_TERRITORIAL_COLUMNS: tuple[str, ...] = (
    "unidades_educativas",
    "estudiantes_2024",
    "ue_con_internet_pct",
    "ue_con_laboratorio_pct",
)

TERRITORIO_MACRO_COLUMNS = [
    "macrodistrito_codigo",
    "macrodistrito_nombre",
    "tipo",
    "superficie_ha",
    "superficie_ha_raw",
    "num_distritos",
    "poblacion_reciente",
    "robos_2025",
    "empresas_seprec",
    "puntos_financieros_asfi",
    "estaciones_combustible",
    "estaciones_teleferico",
    "oficinas_justicia",
    "ofertas_inmobiliarias",
    "precio_m2_venta_usd_mediana",
    "estaciones_aire",
    "unidades_educativas",
    "estudiantes_2024",
    "ue_con_internet_pct",
    "ue_con_laboratorio_pct",
]

TERRITORIO_DISTRITO_COLUMNS = [
    "distrito_codigo",
    "distrito_nombre",
    "macrodistrito_codigo",
    "macrodistrito_nombre",
    "subalcaldia",
    "tipo",
    "superficie_ha",
    "poblacion_reciente",
    "robos_2025",
    "empresas_seprec",
    "puntos_financieros_asfi",
    "estaciones_combustible",
    "estaciones_teleferico",
    "oficinas_justicia",
    "ofertas_inmobiliarias",
    "precio_m2_venta_usd_mediana",
    "estaciones_aire",
    "unidades_educativas",
    "estudiantes_2024",
    "ue_con_internet_pct",
    "ue_con_laboratorio_pct",
]

_LEGACY_TERRITORIO_MACRO_COLUMNS = TERRITORIO_MACRO_COLUMNS[:-4]
_LEGACY_TERRITORIO_DISTRITO_COLUMNS = TERRITORIO_DISTRITO_COLUMNS[:-4]

CORE_DATASET_IDS: frozenset[str] = frozenset(
    {
        "calidad_aire_estaciones",
        "calidad_aire_mensual",
        "federado_indicadores",
        "fuentes_catalogo",
        "gamlp_catalogo",
        "gamlp_observaciones",
        "territorio_distritos",
        "territorio_macrodistritos",
    }
)
CATALOGO_DATASET_IDS: tuple[str, ...] = (
    "catalogo_sit_crosswalk",
    "catalogo_sit_indice",
    "catalogo_sit_observaciones",
)
DATATON_DATASET_IDS: tuple[str, ...] = (
    "dataton_base_digital",
    "dataton_desafios_scorecard",
    "dataton_educacion_urbana",
    "dataton_metas_u4ssc",
)
CORE_SOURCE_IDS: frozenset[str] = frozenset(
    {"gamlp-anuario", "geodatos-vectores", "hackathon-lapaz-aire"}
)
CATALOGO_SOURCE_IDS: frozenset[str] = frozenset({"catalogo-lapaz"})
DATATON_SOURCE_IDS: tuple[str, ...] = (
    "dataton-lapaz-2026-punto-cero",
    "dataton-d1-base-digital",
    "dataton-d3-cpv2012",
    "dataton-d5-educacion",
)
DATATON_FEDERATED_SOURCE_IDS: frozenset[str] = frozenset(
    {"dataton-d1-base-digital", "dataton-d3-cpv2012", "dataton-d5-educacion"}
)

DATASET_SPECS: list[tuple[str, list[str], str, str]] = [
    ("calidad_aire_estaciones", ESTACIONES_AIRE_COLUMNS, "estacion", "ambiente"),
    ("calidad_aire_mensual", AIRE_MENSUAL_COLUMNS, "estacion", "ambiente"),
    ("catalogo_sit_crosswalk", CATALOGO_SIT_CROSSWALK_COLUMNS, "catalogo", "catalogo"),
    ("catalogo_sit_indice", CATALOGO_SIT_INDICE_COLUMNS, "municipal", "catalogo"),
    ("catalogo_sit_observaciones", CATALOGO_SIT_OBS_COLUMNS, "municipal", "multisectorial"),
    ("dataton_base_digital", DATATON_BASE_DIGITAL_COLUMNS, "municipal", "digital"),
    ("dataton_desafios_scorecard", DATATON_DESAFIOS_COLUMNS, "municipal", "metas"),
    ("dataton_educacion_urbana", DATATON_EDUCACION_COLUMNS, "municipal", "educacion"),
    ("dataton_metas_u4ssc", DATATON_METAS_COLUMNS, "municipal", "metas"),
    ("federado_indicadores", FEDERADO_COLUMNS, "municipal", "federado"),
    ("fuentes_catalogo", FUENTES_CATALOGO_COLUMNS, "catalogo", "catalogo"),
    ("gamlp_catalogo", CATALOGO_COLUMNS, "municipal", "catalogo"),
    ("gamlp_observaciones", OBSERVACIONES_COLUMNS, "municipal", "multisectorial"),
    ("territorio_distritos", TERRITORIO_DISTRITO_COLUMNS, "distrito_municipal", "territorio"),
    ("territorio_macrodistritos", TERRITORIO_MACRO_COLUMNS, "macrodistrito", "territorio"),
]


DATASET_SCHEMAS: dict[str, pa.Schema] = {
    "calidad_aire_estaciones": pa.schema(
        [
            ("estacion_id", pa.string()),
            ("estacion_nombre", pa.string()),
            ("fuente", pa.string()),
            ("lat", pa.float64()),
            ("lon", pa.float64()),
            ("macrodistrito_codigo", pa.string()),
            ("macrodistrito_nombre", pa.string()),
            ("distrito_codigo", pa.string()),
            ("fecha_min", pa.string()),
            ("fecha_max", pa.string()),
            ("observaciones", pa.int64()),
            ("ica_promedio", pa.float64()),
            ("ica_ultimo", pa.float64()),
        ]
    ),
    "calidad_aire_mensual": pa.schema(
        [
            ("estacion_id", pa.string()),
            ("estacion_nombre", pa.string()),
            ("anio", pa.int64()),
            ("mes", pa.int64()),
            ("ica_promedio", pa.float64()),
            ("ica_max", pa.float64()),
            ("dias_medidos", pa.int64()),
            ("categoria_ica", pa.string()),
        ]
    ),
    "catalogo_sit_crosswalk": CATALOGO_SIT_CROSSWALK_SCHEMA,
    "catalogo_sit_indice": CATALOGO_SIT_INDICE_SCHEMA,
    "catalogo_sit_observaciones": CATALOGO_SIT_OBS_SCHEMA,
    "dataton_base_digital": DATATON_BASE_DIGITAL_SCHEMA,
    "dataton_desafios_scorecard": DATATON_DESAFIOS_SCHEMA,
    "dataton_educacion_urbana": DATATON_EDUCACION_SCHEMA,
    "dataton_metas_u4ssc": DATATON_METAS_SCHEMA,
    "federado_indicadores": pa.schema(
        [
            ("fuente_id", pa.string()),
            ("fuente_nombre", pa.string()),
            ("tema", pa.string()),
            ("indicador", pa.string()),
            ("anio", pa.int64()),
            ("periodo", pa.string()),
            ("nivel_territorial", pa.string()),
            ("macrodistrito_codigo", pa.string()),
            ("distrito_codigo", pa.string()),
            ("desagregacion", pa.string()),
            ("valor", pa.float64()),
            ("unidad", pa.string()),
            ("repositorio", pa.string()),
            ("url_fuente", pa.string()),
        ]
    ),
    "fuentes_catalogo": pa.schema(
        [
            ("fuente_id", pa.string()),
            ("nombre", pa.string()),
            ("repositorio", pa.string()),
            ("tema", pa.string()),
            ("estado", pa.string()),
            ("nivel_territorial", pa.string()),
            ("registros_lapaz", pa.int64()),
            ("cobertura_temporal", pa.string()),
            ("motivo_catalogo", pa.string()),
            ("url_externa", pa.string()),
        ]
    ),
    "gamlp_catalogo": pa.schema(
        [
            ("serie_id", pa.string()),
            ("codigo_tabla", pa.string()),
            ("dab_id_actual", pa.int64()),
            ("dab_anr_id", pa.int64()),
            ("dab_id_ref_anr2", pa.int64()),
            ("titulo", pa.string()),
            ("categoria_id", pa.int64()),
            ("categoria_nombre", pa.string()),
            ("fuente_raw", pa.string()),
            ("fuente_codigo", pa.string()),
            ("fuente_nombre", pa.string()),
            ("anio_min", pa.int64()),
            ("anio_max", pa.int64()),
            ("nivel_territorial", pa.string()),
            ("unidad", pa.string()),
            ("filas", pa.int64()),
            ("url_descarga", pa.string()),
            ("notas_calidad", pa.string()),
        ]
    ),
    "gamlp_observaciones": pa.schema(
        [
            ("serie_id", pa.string()),
            ("codigo_tabla", pa.string()),
            ("categoria_id", pa.int64()),
            ("anio", pa.int64()),
            ("estado_anio", pa.string()),
            ("nivel_territorial", pa.string()),
            ("macrodistrito_codigo", pa.string()),
            ("macrodistrito_nombre", pa.string()),
            ("distrito_codigo", pa.string()),
            ("unidad_territorial_raw", pa.string()),
            ("dimension", pa.string()),
            ("categoria_valor", pa.string()),
            ("indicador", pa.string()),
            ("valor", pa.float64()),
            ("valor_raw", pa.string()),
            ("unidad", pa.string()),
        ]
    ),
    "territorio_distritos": pa.schema(
        [
            ("distrito_codigo", pa.string()),
            ("distrito_nombre", pa.string()),
            ("macrodistrito_codigo", pa.string()),
            ("macrodistrito_nombre", pa.string()),
            ("subalcaldia", pa.string()),
            ("tipo", pa.string()),
            ("superficie_ha", pa.float64()),
            ("poblacion_reciente", pa.int64()),
            ("robos_2025", pa.int64()),
            ("empresas_seprec", pa.int64()),
            ("puntos_financieros_asfi", pa.int64()),
            ("estaciones_combustible", pa.int64()),
            ("estaciones_teleferico", pa.int64()),
            ("oficinas_justicia", pa.int64()),
            ("ofertas_inmobiliarias", pa.int64()),
            ("precio_m2_venta_usd_mediana", pa.float64()),
            ("estaciones_aire", pa.int64()),
            ("unidades_educativas", pa.int64()),
            ("estudiantes_2024", pa.int64()),
            ("ue_con_internet_pct", pa.float64()),
            ("ue_con_laboratorio_pct", pa.float64()),
        ]
    ),
    "territorio_macrodistritos": pa.schema(
        [
            ("macrodistrito_codigo", pa.string()),
            ("macrodistrito_nombre", pa.string()),
            ("tipo", pa.string()),
            ("superficie_ha", pa.float64()),
            ("superficie_ha_raw", pa.float64()),
            ("num_distritos", pa.int64()),
            ("poblacion_reciente", pa.int64()),
            ("robos_2025", pa.int64()),
            ("empresas_seprec", pa.int64()),
            ("puntos_financieros_asfi", pa.int64()),
            ("estaciones_combustible", pa.int64()),
            ("estaciones_teleferico", pa.int64()),
            ("oficinas_justicia", pa.int64()),
            ("ofertas_inmobiliarias", pa.int64()),
            ("precio_m2_venta_usd_mediana", pa.float64()),
            ("estaciones_aire", pa.int64()),
            ("unidades_educativas", pa.int64()),
            ("estudiantes_2024", pa.int64()),
            ("ue_con_internet_pct", pa.float64()),
            ("ue_con_laboratorio_pct", pa.float64()),
        ]
    ),
}


def _coerce_int(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, bool):
        raise ValueError(f"Expected integer, got bool: {val!r}")
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        if not val.is_integer():
            raise ValueError(f"Expected integral float for int64 column, got {val!r}")
        return int(val)
    s = str(val).strip()
    if not s:
        return None
    try:
        return int(s)
    except ValueError:
        f = float(s)
        if not f.is_integer():
            raise ValueError(f"Expected integer string for int64 column, got {val!r}")
        return int(f)


def _coerce_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, bool):
        raise ValueError(f"Expected float, got bool: {val!r}")
    if isinstance(val, (int, float)):
        parsed = float(val)
        return parsed if math.isfinite(parsed) else None
    s = str(val).strip()
    if not s:
        return None
    parsed = float(s)
    return parsed if math.isfinite(parsed) else None


def _coerce_bool(val: Any) -> bool | None:
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        if val in (0, 1):
            return bool(val)
        raise ValueError(f"Expected boolean, got numeric {val!r}")
    s = str(val).strip().lower()
    if not s:
        return None
    if s in {"true", "1", "yes", "si", "sí"}:
        return True
    if s in {"false", "0", "no"}:
        return False
    raise ValueError(f"Expected boolean string, got {val!r}")


_SAFE_NEGATIVE_NUM_RE = re.compile(
    r"^-(?:\d+(?:[.,]\d+)?|\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?)%?\Z"
)
_SAFE_DASH_MISSING_RE = re.compile(r"^-{1,3}\Z")
_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r", "\n", "\x0b", "\x0c")


def _sanitize_csv_text(val: str) -> str:
    """Neutralize OWASP CSV formula injection prefixes in text cells.

    Preserves plain negative numbers (e.g. `-16.5`, `-355.128`, `-42,5`) and
    standard missing-value dashes (`-`, `--`) so statistical values remain intact.
    """
    if not val:
        return val
    cleaned = val.replace("\r\n", " ").replace("\r", " ")
    lstripped = cleaned.lstrip(" \t\r\n\x0b\x0c")
    if cleaned.startswith(_FORMULA_TRIGGER_CHARS) or (
        lstripped and lstripped[0] in ("=", "+", "-", "@")
    ):
        if cleaned.startswith("-") and (
            _SAFE_DASH_MISSING_RE.match(cleaned)
            or _SAFE_NEGATIVE_NUM_RE.match(cleaned)
        ):
            return cleaned
        return "'" + cleaned
    return cleaned


def write_csv_and_parquet(
    rows: list[dict[str, Any]],
    columns: list[str],
    csv_path: Path,
    parquet_path: Path,
    schema: pa.Schema | None = None,
) -> tuple[str, int, int]:
    """Write deterministic UTF-8 (no BOM, LF) RFC-4180 CSV and matching typed Parquet mirror."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    parquet_path.parent.mkdir(parents=True, exist_ok=True)

    resolved_schema = schema if schema is not None else DATASET_SCHEMAS.get(csv_path.stem)
    if resolved_schema is not None and list(resolved_schema.names) != list(columns):
        raise ValueError(
            f"Schema column mismatch for {csv_path.name}: "
            f"schema={list(resolved_schema.names)} vs columns={columns}"
        )

    # 1. Write CSV with explicit LF line terminator and no BOM
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter=",", quotechar='"', quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            out_row: list[str] = []
            for col in columns:
                val = row.get(col)
                if resolved_schema is not None:
                    ft = resolved_schema.field(col).type
                    if pa.types.is_int64(ft):
                        coerced_i = _coerce_int(val)
                        out_row.append("" if coerced_i is None else str(coerced_i))
                    elif pa.types.is_float64(ft):
                        if val is None or (isinstance(val, str) and not val.strip()):
                            out_row.append("")
                        else:
                            # Validate parseable finite float while preserving clean int-formatted CSV tokens
                            coerced_f = _coerce_float(val)
                            if coerced_f is None:
                                out_row.append("")
                            elif isinstance(val, str):
                                token = val.strip()
                                out_row.append(token[1:] if token.startswith("+") else token)
                            else:
                                out_row.append(str(val))
                    elif pa.types.is_boolean(ft):
                        coerced_b = _coerce_bool(val)
                        out_row.append("" if coerced_b is None else str(coerced_b))
                    else:
                        out_row.append("" if val is None else _sanitize_csv_text(str(val)))
                else:
                    if val is None:
                        out_row.append("")
                    elif isinstance(val, (int, float)) and not isinstance(val, bool):
                        if isinstance(val, float) and not math.isfinite(val):
                            out_row.append("")
                        else:
                            out_row.append(str(val))
                    else:
                        out_row.append(_sanitize_csv_text(str(val)))
            writer.writerow(out_row)

    # 2. Write matching Parquet table with explicit canonical Arrow schema
    if resolved_schema is not None:
        pa_cols: dict[str, pa.Array] = {}
        for field in resolved_schema:
            col = field.name
            ft = field.type
            if pa.types.is_int64(ft):
                pa_cols[col] = pa.array([_coerce_int(row.get(col)) for row in rows], type=pa.int64())
            elif pa.types.is_float64(ft):
                pa_cols[col] = pa.array([_coerce_float(row.get(col)) for row in rows], type=pa.float64())
            elif pa.types.is_boolean(ft):
                pa_cols[col] = pa.array(
                    [_coerce_bool(row.get(col)) for row in rows],
                    type=pa.bool_(),
                )
            else:
                pa_cols[col] = pa.array(
                    [_sanitize_csv_text(str(row.get(col))) if row.get(col) is not None else None for row in rows],
                    type=pa.string(),
                )
        table = pa.table(pa_cols, schema=resolved_schema)
    else:
        col_arrays: dict[str, list[Any]] = {col: [] for col in columns}
        for row in rows:
            for col in columns:
                val = row.get(col)
                col_arrays[col].append(None if val == "" and col in {"valor", "precio_m2_venta_usd_mediana"} else val)

        pa_cols = {}
        for col in columns:
            vals = col_arrays[col]
            non_null = [v for v in vals if v is not None]
            if not non_null:
                pa_cols[col] = pa.array([None] * len(vals), type=pa.string())
            elif all(isinstance(v, bool) for v in non_null):
                pa_cols[col] = pa.array(vals, type=pa.bool_())
            elif all(isinstance(v, int) and not isinstance(v, bool) for v in non_null):
                pa_cols[col] = pa.array(vals, type=pa.int64())
            elif all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in non_null):
                pa_cols[col] = pa.array(
                    [float(v) if (v is not None and math.isfinite(float(v))) else None for v in vals],
                    type=pa.float64(),
                )
            else:
                pa_cols[col] = pa.array(
                    [
                        _sanitize_csv_text(str(v))
                        if v is not None and not (isinstance(v, float) and not math.isfinite(v))
                        else None
                        for v in vals
                    ],
                    type=pa.string(),
                )
        table = pa.table(pa_cols)

    pq.write_table(table, parquet_path, compression="zstd")

    raw_bytes = csv_path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    return sha256, len(raw_bytes), len(rows)


def _read_csv_rows(csv_path: Path) -> list[dict[str, Any]]:
    if not csv_path.exists():
        return []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _write_text_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized.endswith("\n"):
        normalized += "\n"
    path.write_bytes(normalized.encode("utf-8"))


def _compute_latest_population(
    gamlp_obs: list[dict[str, Any]],
) -> tuple[dict[str, int], dict[str, int]]:
    """Extract latest-year population by macrodistrito & municipal district from GAMLP 2.01.03.csv."""
    pop_rows = [r for r in gamlp_obs if str(r.get("codigo_tabla")) == "2.01.03.csv"]
    if not pop_rows:
        return {}, {}
    max_yr = max(int(r["anio"]) for r in pop_rows)
    by_macro: dict[str, float] = defaultdict(float)
    by_dist: dict[str, float] = defaultdict(float)
    for r in pop_rows:
        if int(r["anio"]) != max_yr:
            continue
        val = r.get("valor")
        if val is None or val == "":
            continue
        fval = float(val)
        cm = str(r.get("macrodistrito_codigo") or "").strip()
        cd = str(r.get("distrito_codigo") or "").strip()
        if cm:
            by_macro[cm] += fval
        if cd:
            by_dist[cd] += fval
    return (
        {k: int(round(v)) for k, v in by_macro.items()},
        {k: int(round(v)) for k, v in by_dist.items()},
    )


def _prior_int(prior_row: dict[str, Any] | None, col: str, default: int = 0) -> int:
    if prior_row is None:
        return default
    parsed = _coerce_int(prior_row.get(col))
    return default if parsed is None else parsed


def _prior_float(prior_row: dict[str, Any] | None, col: str) -> float | None:
    if prior_row is None:
        return None
    return _coerce_float(prior_row.get(col))


def _build_territorio_tables(
    macros: list[MacroRecord],
    distritos: list[DistritoRecord],
    gamlp_obs: list[dict[str, Any]],
    estaciones_aire: list[dict[str, Any]],
    teleferico_by_macro: dict[str, int],
    teleferico_by_dist: dict[str, int],
    justicia_by_macro: dict[str, int],
    justicia_by_dist: dict[str, int],
    spatial_overlays: SpatialOverlays,
    *,
    gamlp_fresh: bool = True,
    air_quality_fresh: bool = True,
    civic_points_fresh: bool = True,
    fresh_federated_sources: set[str] | None = None,
    edu_fresh: bool = False,
    edu_macro_agg: dict[str, dict[str, Any]] | None = None,
    edu_dist_agg: dict[str, dict[str, Any]] | None = None,
    prior_macro_by_code: dict[str, dict[str, Any]] | None = None,
    prior_dist_by_code: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pop_macro, pop_dist = _compute_latest_population(gamlp_obs)
    fresh_fed = (
        set(SPATIAL_OVERLAY_SOURCE_COLUMNS.keys())
        if fresh_federated_sources is None
        else fresh_federated_sources
    )
    prior_macros = prior_macro_by_code or {}
    prior_dists = prior_dist_by_code or {}
    edu_macros = edu_macro_agg or {}
    edu_dists = edu_dist_agg or {}

    aire_by_macro: dict[str, int] = defaultdict(int)
    aire_by_dist: dict[str, int] = defaultdict(int)
    for st in estaciones_aire:
        cm = str(st.get("macrodistrito_codigo") or "").strip()
        cd = str(st.get("distrito_codigo") or "").strip()
        if cm:
            aire_by_macro[cm] += 1
        if cd:
            aire_by_dist[cd] += 1

    def _overlay_int(
        fuente_id: str,
        col: str,
        ov: dict[str, float | int],
        prior_row: dict[str, Any] | None,
    ) -> int:
        if fuente_id in fresh_fed:
            return int(ov.get(col, 0))
        return _prior_int(prior_row, col, 0)

    def _overlay_float(
        fuente_id: str,
        col: str,
        ov: dict[str, float | int],
        prior_row: dict[str, Any] | None,
    ) -> float | None:
        if fuente_id in fresh_fed:
            return _coerce_float(ov.get(col))
        return _prior_float(prior_row, col)

    def _edu_int(col: str, ev: dict[str, Any], prior_row: dict[str, Any] | None) -> int:
        if edu_fresh:
            return int(ev.get(col, 0))
        return _prior_int(prior_row, col, 0)

    def _edu_float(col: str, ev: dict[str, Any], prior_row: dict[str, Any] | None) -> float | None:
        if edu_fresh:
            return _coerce_float(ev.get(col))
        return _prior_float(prior_row, col)

    macro_rows: list[dict[str, Any]] = []
    for m in macros:
        cm = str(m.cod_macro)
        ov = spatial_overlays.macro.get(cm, {})
        ev = edu_macros.get(cm, {})
        prior_row = prior_macros.get(cm)

        if gamlp_fresh:
            poblacion = pop_macro.get(cm, 0)
        else:
            poblacion = _prior_int(prior_row, "poblacion_reciente", pop_macro.get(cm, 0))

        if civic_points_fresh:
            teleferico = int(teleferico_by_macro.get(cm, 0))
            justicia = int(justicia_by_macro.get(cm, 0))
        else:
            teleferico = (
                int(ov.get("estaciones_teleferico", 0))
                if "gtfs-teleferico" in fresh_fed
                else _prior_int(prior_row, "estaciones_teleferico", 0)
            )
            justicia = _prior_int(prior_row, "oficinas_justicia", 0)

        if air_quality_fresh:
            est_aire = aire_by_macro.get(cm, 0)
        else:
            est_aire = _prior_int(prior_row, "estaciones_aire", aire_by_macro.get(cm, 0))

        macro_rows.append(
            {
                "macrodistrito_codigo": cm,
                "macrodistrito_nombre": m.nombre,
                "tipo": m.tipo,
                "superficie_ha": m.superficie_ha,
                "superficie_ha_raw": m.superficie_ha_raw,
                "num_distritos": m.num_distritos,
                "poblacion_reciente": poblacion,
                "robos_2025": _overlay_int("portales-mp", "robos_2025", ov, prior_row),
                "empresas_seprec": _overlay_int("seprec-data", "empresas_seprec", ov, prior_row),
                "puntos_financieros_asfi": _overlay_int(
                    "asfidigital", "puntos_financieros_asfi", ov, prior_row
                ),
                "estaciones_combustible": _overlay_int(
                    "bo-combustible", "estaciones_combustible", ov, prior_row
                ),
                "estaciones_teleferico": teleferico,
                "oficinas_justicia": justicia,
                "ofertas_inmobiliarias": _overlay_int(
                    "inmobiliaria-bo", "ofertas_inmobiliarias", ov, prior_row
                ),
                "precio_m2_venta_usd_mediana": _overlay_float(
                    "inmobiliaria-bo", "precio_m2_venta_usd_mediana", ov, prior_row
                ),
                "estaciones_aire": est_aire,
                "unidades_educativas": _edu_int("unidades_educativas", ev, prior_row),
                "estudiantes_2024": _edu_int("estudiantes_2024", ev, prior_row),
                "ue_con_internet_pct": _edu_float("ue_con_internet_pct", ev, prior_row),
                "ue_con_laboratorio_pct": _edu_float("ue_con_laboratorio_pct", ev, prior_row),
            }
        )

    dist_rows: list[dict[str, Any]] = []
    for d in distritos:
        cd = str(d.cod_distrito)
        ov = spatial_overlays.distrito.get(cd, {})
        ev = edu_dists.get(cd, {})
        prior_row = prior_dists.get(cd)

        if gamlp_fresh:
            poblacion = pop_dist.get(cd, 0)
        else:
            poblacion = _prior_int(prior_row, "poblacion_reciente", pop_dist.get(cd, 0))

        if civic_points_fresh:
            teleferico = int(teleferico_by_dist.get(cd, 0))
            justicia = int(justicia_by_dist.get(cd, 0))
        else:
            teleferico = (
                int(ov.get("estaciones_teleferico", 0))
                if "gtfs-teleferico" in fresh_fed
                else _prior_int(prior_row, "estaciones_teleferico", 0)
            )
            justicia = _prior_int(prior_row, "oficinas_justicia", 0)

        if air_quality_fresh:
            est_aire = aire_by_dist.get(cd, 0)
        else:
            est_aire = _prior_int(prior_row, "estaciones_aire", aire_by_dist.get(cd, 0))

        dist_rows.append(
            {
                "distrito_codigo": cd,
                "distrito_nombre": d.nombre,
                "macrodistrito_codigo": str(d.cod_macro),
                "macrodistrito_nombre": d.macrodistrito,
                "subalcaldia": d.subalcaldia,
                "tipo": d.tipo,
                "superficie_ha": d.superficie_ha,
                "poblacion_reciente": poblacion,
                "robos_2025": _overlay_int("portales-mp", "robos_2025", ov, prior_row),
                "empresas_seprec": _overlay_int("seprec-data", "empresas_seprec", ov, prior_row),
                "puntos_financieros_asfi": _overlay_int(
                    "asfidigital", "puntos_financieros_asfi", ov, prior_row
                ),
                "estaciones_combustible": _overlay_int(
                    "bo-combustible", "estaciones_combustible", ov, prior_row
                ),
                "estaciones_teleferico": teleferico,
                "oficinas_justicia": justicia,
                "ofertas_inmobiliarias": _overlay_int(
                    "inmobiliaria-bo", "ofertas_inmobiliarias", ov, prior_row
                ),
                "precio_m2_venta_usd_mediana": _overlay_float(
                    "inmobiliaria-bo", "precio_m2_venta_usd_mediana", ov, prior_row
                ),
                "estaciones_aire": est_aire,
                "unidades_educativas": _edu_int("unidades_educativas", ev, prior_row),
                "estudiantes_2024": _edu_int("estudiantes_2024", ev, prior_row),
                "ue_con_internet_pct": _edu_float("ue_con_internet_pct", ev, prior_row),
                "ue_con_laboratorio_pct": _edu_float("ue_con_laboratorio_pct", ev, prior_row),
            }
        )

    return macro_rows, dist_rows


def _enrich_territorio_with_education(
    prior_rows: list[dict[str, Any]],
    code_col: str,
    edu_agg: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    for row in prior_rows:
        out = dict(row)
        code = str(row.get(code_col) or "").strip()
        ev = edu_agg.get(code, {})
        out["unidades_educativas"] = int(ev.get("unidades_educativas", 0))
        out["estudiantes_2024"] = int(ev.get("estudiantes_2024", 0))
        out["ue_con_internet_pct"] = _coerce_float(ev.get("ue_con_internet_pct"))
        out["ue_con_laboratorio_pct"] = _coerce_float(ev.get("ue_con_laboratorio_pct"))
        enriched.append(out)
    return enriched


def _is_dataton_fed_row(row: dict[str, Any]) -> bool:
    fid = str(row.get("fuente_id") or "").strip()
    return fid in DATATON_FEDERATED_SOURCE_IDS or fid.startswith("dataton-")


def _federado_sort_key(row: dict[str, Any]) -> tuple[Any, ...]:
    val = row.get("valor")
    return (
        str(row["fuente_id"]),
        str(row["tema"]),
        str(row["indicador"]),
        int(row["anio"]),
        str(row["periodo"]),
        str(row["nivel_territorial"]),
        str(row["macrodistrito_codigo"]),
        str(row["distrito_codigo"]),
        str(row["desagregacion"]),
        str(row["unidad"]),
        str(row["repositorio"]),
        str(row["url_fuente"]),
        float(val) if val not in (None, "") else float("-inf"),
    )


def _year_range_label(rows: list[dict[str, Any]], default: str) -> str:
    years = [int(r["anio"]) for r in rows if r.get("anio") not in (None, "") and str(r["anio"]).isdigit()]
    if not years:
        return default
    mn, mx = min(years), max(years)
    return str(mn) if mn == mx else f"{mn}-{mx}"


def _build_catalogo_source_entry(sit_obs_rows: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "fuente_id": "catalogo-lapaz",
        "nombre": "Catálogo SIT — Portal Estadístico Municipal GAMLP",
        "repositorio": "andres-chirinos/catalogo-lapaz",
        "tema": "Multisectorial",
        "estado": "ingestado",
        "nivel_territorial": "municipal",
        "registros_lapaz": len(sit_obs_rows),
        "cobertura_temporal": _year_range_label(sit_obs_rows, "2000-2025"),
        "motivo_catalogo": "",
        "url_externa": "https://github.com/andres-chirinos/catalogo-lapaz",
    }


def _build_dataton_source_entries(
    base_digital_rows: list[dict[str, Any]],
    educacion_rows: list[dict[str, Any]],
    metas_rows: list[dict[str, Any]],
    desafios_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    d1_rows = [r for r in base_digital_rows if str(r.get("fuente_catalogo_id") or "") != "F012"]
    d3_rows = [r for r in base_digital_rows if str(r.get("fuente_catalogo_id") or "") == "F012"]
    return [
        {
            "fuente_id": "dataton-lapaz-2026-punto-cero",
            "nombre": "Datatón Urbano Punto Cero — Seguimiento de Metas U4SSC",
            "repositorio": "Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero",
            "tema": "Multisectorial",
            "estado": "ingestado",
            "nivel_territorial": "municipal",
            "registros_lapaz": len(metas_rows) + len(desafios_rows),
            "cobertura_temporal": "2024-2026",
            "motivo_catalogo": "",
            "url_externa": DATATON_REPO_URL,
        },
        {
            "fuente_id": "dataton-d1-base-digital",
            "nombre": "Datatón Punto Cero — Conectividad y Base Digital",
            "repositorio": "Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero",
            "tema": "Conectividad",
            "estado": "contexto_departamental",
            "nivel_territorial": "nacional",
            "registros_lapaz": len(d1_rows),
            "cobertura_temporal": _year_range_label(d1_rows, "1996-2021"),
            "motivo_catalogo": "Series nacionales y departamentales de contexto sin desagregación municipal 020101",
            "url_externa": DATATON_REPO_URL,
        },
        {
            "fuente_id": "dataton-d3-cpv2012",
            "nombre": "Datatón Punto Cero — Indicadores Censales 2012 La Paz",
            "repositorio": "Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero",
            "tema": "Educación",
            "estado": "ingestado",
            "nivel_territorial": "municipal",
            "registros_lapaz": len(d3_rows),
            "cobertura_temporal": _year_range_label(d3_rows, "2001-2012"),
            "motivo_catalogo": "",
            "url_externa": DATATON_REPO_URL,
        },
        {
            "fuente_id": "dataton-d5-educacion",
            "nombre": "Datatón Punto Cero — Educación Urbana (BD EDU DAT)",
            "repositorio": "Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero",
            "tema": "Educación",
            "estado": "ingestado",
            "nivel_territorial": "municipal",
            "registros_lapaz": len(educacion_rows),
            "cobertura_temporal": "2024",
            "motivo_catalogo": "",
            "url_externa": DATATON_REPO_URL,
        },
    ]


def _build_dataton_reconciliation(dataton_res: Any) -> dict[str, Any]:
    desafios_summary: dict[str, Any] = {}
    max_desafio_nivel = 0
    for d in dataton_res.desafios_rows:
        nivel_act = int(d["nivel_actual"])
        max_desafio_nivel = max(max_desafio_nivel, nivel_act)
        desafios_summary[str(d["desafio"])] = {
            "titulo": d["titulo"],
            "total_indicadores": int(d["total_indicadores"]),
            "con_datos": int(d["con_datos"]),
            "fuente_candidata": int(d["fuente_candidata"]),
            "brecha": int(d["brecha"]),
            "nivel_antes": int(d["nivel_antes"]),
            "nivel_actual": nivel_act,
            "nivel_actual_nombre": d["nivel_actual_nombre"],
            "revision_humana_pendiente": bool(d["revision_humana_pendiente"]),
        }
    metas_max_nivel = max((int(m["nivel_actual"]) for m in dataton_res.metas_rows), default=0)
    max_nivel_all = max(max_desafio_nivel, metas_max_nivel)
    if max_nivel_all > 5:
        raise ValueError(f"Automated Datatón readiness exceeded cap 5: {max_nivel_all}")

    pii_by_table = {
        "dataton_base_digital": _scan_pii_hits(
            dataton_res.base_digital_rows, columns=DATATON_BASE_DIGITAL_COLUMNS
        ),
        "dataton_educacion_urbana": _scan_pii_hits(
            dataton_res.educacion_rows, columns=DATATON_EDUCACION_COLUMNS
        ),
        "dataton_metas_u4ssc": _scan_pii_hits(
            dataton_res.metas_rows, columns=DATATON_METAS_COLUMNS
        ),
        "dataton_desafios_scorecard": _scan_pii_hits(
            dataton_res.desafios_rows, columns=DATATON_DESAFIOS_COLUMNS
        ),
    }
    pii_total = sum(pii_by_table.values())
    if pii_total != 0:
        raise ValueError(f"PII leak detected in Datatón output tables: {pii_by_table}")

    active_macro_ue = sum(int(v["unidades_educativas"]) for v in dataton_res.macro_aggregates.values())
    active_macro_est = sum(int(v["estudiantes_2024"]) for v in dataton_res.macro_aggregates.values())
    active_dist_ue = sum(int(v["unidades_educativas"]) for v in dataton_res.distrito_aggregates.values())
    active_dist_est = sum(int(v["estudiantes_2024"]) for v in dataton_res.distrito_aggregates.values())
    return {
        "desafios": desafios_summary,
        "metas_summary": {
            "total": len(dataton_res.metas_rows),
            "con_datos": dataton_res.stats.get("metas_con_datos", 0),
            "fuente_candidata": dataton_res.stats.get("metas_fuente_candidata", 0),
            "brecha": dataton_res.stats.get("metas_brecha", 0),
            "max_nivel_actual": metas_max_nivel,
        },
        "readiness_max_nivel": max_nivel_all,
        "all_readiness_levels_le_5": max_nivel_all <= 5,
        "d5_geocoding": {
            "educacion_total_rows": dataton_res.stats.get(
                "educacion_total_rows", len(dataton_res.educacion_rows)
            ),
            "coords_parsed": dataton_res.stats.get("coords_parsed", 0),
            "coords_rejected": dataton_res.stats.get("coords_rejected", 0),
            "geo_validado_count": dataton_res.stats.get("geo_validado_count", 0),
            "macro_dist_reconciled": dataton_res.stats.get("macro_dist_reconciled", 0),
            "closed_or_limit_rows": dataton_res.stats.get("closed_or_limit_rows", 0),
            "schools_geojson_features": len(dataton_res.schools_geojson.get("features", [])),
            "active_ue_by_macro": active_macro_ue,
            "active_estudiantes_by_macro": active_macro_est,
            "active_ue_by_distrito": active_dist_ue,
            "active_estudiantes_by_distrito": active_dist_est,
        },
        "pii_check": {
            "total_hits": pii_total,
            "by_table": pii_by_table,
            "scrubbed_in_d5": dataton_res.stats.get("pii_scrubbed", 0),
        },
        "stats": dataton_res.stats,
    }


def _validate_staged_outputs(
    staging_dir: Path,
    *,
    required_datasets: list[tuple[str, list[str], str, str]] | None = None,
    required_geo_files: tuple[str, ...] | None = None,
    allow_legacy_territorio_cols: bool = False,
) -> None:
    """Enforce strict quality gates before promoting staged files into `data/`."""
    norm_dir = staging_dir / "normalized"
    geo_dir = staging_dir / "geo"
    specs = DATASET_SPECS if required_datasets is None else required_datasets
    geo_required = GEO_FILES if required_geo_files is None else required_geo_files

    legacy_cols_by_id = {
        "territorio_macrodistritos": _LEGACY_TERRITORIO_MACRO_COLUMNS,
        "territorio_distritos": _LEGACY_TERRITORIO_DISTRITO_COLUMNS,
    }

    for ds_id, expected_cols, _, _ in specs:
        csv_file = norm_dir / f"{ds_id}.csv"
        pq_file = norm_dir / f"{ds_id}.parquet"
        if not csv_file.exists() or not pq_file.exists():
            raise ValueError(f"Missing staged dataset pair for {ds_id}")
        raw = csv_file.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            raise ValueError(f"BOM detected in staged CSV {ds_id}")
        if b"\r" in raw:
            raise ValueError(f"CR line endings detected in staged CSV {ds_id}")
        text = raw.decode("utf-8")
        reader = csv.reader(text.splitlines())
        header = next(reader, None)
        is_legacy_ok = (
            allow_legacy_territorio_cols
            and ds_id in legacy_cols_by_id
            and header == legacy_cols_by_id[ds_id]
        )
        if header != expected_cols and not is_legacy_ok:
            raise ValueError(f"Column mismatch in {ds_id}: expected {expected_cols}, got {header}")
        csv_rows = sum(1 for _ in reader)
        if csv_rows == 0:
            raise ValueError(f"Zero rows in staged dataset {ds_id}")
        pq_table = pq.read_table(pq_file)
        if csv_rows != pq_table.num_rows:
            raise ValueError(f"CSV/Parquet row mismatch in {ds_id}: csv={csv_rows}, parquet={pq_table.num_rows}")
        if is_legacy_ok:
            if pq_table.column_names != header:
                raise ValueError(f"Parquet column mismatch in legacy {ds_id}: {pq_table.column_names}")
        else:
            expected_schema = DATASET_SCHEMAS.get(ds_id)
            if expected_schema is not None and not pq_table.schema.equals(expected_schema):
                raise ValueError(
                    f"Parquet schema mismatch in {ds_id}: expected {expected_schema}, got {pq_table.schema}"
                )

    macro_topo = json.loads((geo_dir / "macrodistritos.topojson").read_text(encoding="utf-8"))
    if len(macro_topo["objects"]["macrodistritos"]["geometries"]) != 9:
        raise ValueError("macrodistritos.topojson must contain exactly 9 geometries")
    dist_topo = json.loads((geo_dir / "distritos.topojson").read_text(encoding="utf-8"))
    if len(dist_topo["objects"]["distritos"]["geometries"]) != 23:
        raise ValueError("distritos.topojson must contain exactly 23 geometries")

    for geojson_name in ("estaciones_aire.geojson", "infraestructura_lapaz.geojson", "unidades_educativas.geojson"):
        if geojson_name not in geo_required:
            continue
        gj_path = geo_dir / geojson_name
        if not gj_path.is_file():
            raise ValueError(f"Missing staged GeoJSON {geojson_name}")
        raw_gj = gj_path.read_bytes()
        if raw_gj.startswith(b"\xef\xbb\xbf"):
            raise ValueError(f"BOM detected in staged GeoJSON {geojson_name}")
        if b"\r" in raw_gj:
            raise ValueError(f"CR line endings detected in staged GeoJSON {geojson_name}")
        gj = json.loads(raw_gj.decode("utf-8"))
        if not isinstance(gj, dict) or gj.get("type") != "FeatureCollection":
            raise ValueError(f"{geojson_name} must be a GeoJSON FeatureCollection")
        features = gj.get("features")
        if not isinstance(features, list) or len(features) == 0:
            raise ValueError(f"{geojson_name} must contain a non-empty 'features' list")


def _rebuild_manifest(data_dir: Path, generated_at: str) -> dict[str, Any]:
    """Compute exact SHA-256, bytes, and row counts from promoted files on disk."""
    norm_dir = data_dir / "normalized"
    files_meta: list[dict[str, Any]] = []

    for ds_id, _, scope, theme in sorted(DATASET_SPECS, key=lambda x: x[0]):
        csv_file = norm_dir / f"{ds_id}.csv"
        pq_file = norm_dir / f"{ds_id}.parquet"
        if not (csv_file.is_file() and pq_file.is_file()):
            continue
        raw = csv_file.read_bytes()
        sha256 = hashlib.sha256(raw).hexdigest()
        with csv_file.open("r", encoding="utf-8", newline="") as fh:
            row_count = sum(1 for _ in csv.reader(fh)) - 1
        files_meta.append(
            {
                "id": ds_id,
                "path": f"data/normalized/{ds_id}.csv",
                "parquet_path": f"data/normalized/{ds_id}.parquet",
                "sha256": sha256,
                "bytes": len(raw),
                "rows": row_count,
                "scope": scope,
                "theme": theme,
            }
        )

    return {
        "generated_at": generated_at,
        "municipio_codigo": MUNICIPIO_CODIGO,
        "municipio_nombre": MUNICIPIO_NOMBRE,
        "files": files_meta,
    }


def _copy_existing_pair(data_dir: Path, staging_dir: Path, ds_id: str) -> bool:
    src_csv = data_dir / "normalized" / f"{ds_id}.csv"
    src_pq = data_dir / "normalized" / f"{ds_id}.parquet"
    if not (src_csv.exists() and src_pq.exists()):
        return False
    dst_norm = staging_dir / "normalized"
    dst_norm.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_csv, dst_norm / f"{ds_id}.csv")
    shutil.copy2(src_pq, dst_norm / f"{ds_id}.parquet")
    return True


def _copy_existing_geo(data_dir: Path, staging_dir: Path, filename: str) -> bool:
    src = data_dir / "geo" / filename
    if not src.exists():
        return False
    dst_geo = staging_dir / "geo"
    dst_geo.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst_geo / filename)
    return True


CORE_GEO_FILES: tuple[str, ...] = (
    "macrodistritos.topojson",
    "distritos.topojson",
    "estaciones_aire.geojson",
    "infraestructura_lapaz.geojson",
)

GEO_FILES: tuple[str, ...] = (
    "macrodistritos.topojson",
    "distritos.topojson",
    "estaciones_aire.geojson",
    "infraestructura_lapaz.geojson",
    "unidades_educativas.geojson",
)


def _load_prior_reconciliation(data_dir: Path) -> dict[str, Any]:
    path = data_dir / "processed" / "reconciliation_report.json"
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _load_prior_manifest(data_dir: Path) -> dict[str, Any]:
    path = data_dir / "manifest.json"
    if not path.exists():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else {}
    except Exception:
        return {}


def _snapshot_hashes(
    base_dir: Path,
    *,
    dataset_ids: list[str] | None = None,
    geo_files: tuple[str, ...] | None = None,
) -> tuple[dict[str, str], dict[str, str]] | None:
    ds_list = [ds_id for ds_id, _, _, _ in DATASET_SPECS] if dataset_ids is None else dataset_ids
    g_list = GEO_FILES if geo_files is None else geo_files
    csv_hashes: dict[str, str] = {}
    for ds_id in ds_list:
        p = base_dir / "normalized" / f"{ds_id}.csv"
        if not p.is_file():
            return None
        csv_hashes[ds_id] = hashlib.sha256(p.read_bytes()).hexdigest()
    geo_hashes: dict[str, str] = {}
    for geo_name in g_list:
        p = base_dir / "geo" / geo_name
        if not p.is_file():
            return None
        geo_hashes[geo_name] = hashlib.sha256(p.read_bytes()).hexdigest()
    return csv_hashes, geo_hashes


def _existing_dataset_ids(data_dir: Path) -> set[str]:
    norm_dir = data_dir / "normalized"
    return {
        ds_id
        for ds_id, _, _, _ in DATASET_SPECS
        if (norm_dir / f"{ds_id}.csv").is_file() and (norm_dir / f"{ds_id}.parquet").is_file()
    }


def _existing_geo_files(data_dir: Path) -> set[str]:
    geo_dir = data_dir / "geo"
    return {name for name in GEO_FILES if (geo_dir / name).is_file()}


def run_refresh(
    *,
    data_dir: Path,
    polite_delay: float = 0.4,
    keep_snapshot_on_error: bool = False,
    only: str = "all",
    catalogo_repo: Path | None = None,
    dataton_repo: Path | None = None,
) -> dict[str, Any]:
    """Execute the end-to-end ETL refresh with atomic staging and optional snapshot carry-forward."""
    data_dir = Path(data_dir)
    staging_dir = data_dir / f".staging-{os.getpid()}"
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    prior_manifest = _load_prior_manifest(data_dir)
    prior_existing_ds = _existing_dataset_ids(data_dir)
    prior_existing_geo = _existing_geo_files(data_dir)
    prior_hashes = _snapshot_hashes(data_dir)
    prior_reconciliation = _load_prior_reconciliation(data_dir)
    prior_macro_rows = _read_csv_rows(data_dir / "normalized" / "territorio_macrodistritos.csv")
    prior_dist_rows = _read_csv_rows(data_dir / "normalized" / "territorio_distritos.csv")
    prior_macro_by_code = {
        str(r["macrodistrito_codigo"]): r
        for r in prior_macro_rows
        if r.get("macrodistrito_codigo")
    }
    prior_dist_by_code = {
        str(r["distrito_codigo"]): r
        for r in prior_dist_rows
        if r.get("distrito_codigo")
    }

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    reconciliation: dict[str, Any] = {
        "generated_at": generated_at,
        "municipio_codigo": MUNICIPIO_CODIGO,
        "municipio_nombre": MUNICIPIO_NOMBRE,
        "preserved_from_snapshot": [],
        "gamlp": copy.deepcopy(prior_reconciliation.get("gamlp", {})),
        "geo": copy.deepcopy(prior_reconciliation.get("geo", {})),
        "air_quality": copy.deepcopy(prior_reconciliation.get("air_quality", {})),
        "civic_points": copy.deepcopy(prior_reconciliation.get("civic_points", {})),
        "federated": copy.deepcopy(prior_reconciliation.get("federated", {})),
        "catalogo_sit": copy.deepcopy(prior_reconciliation.get("catalogo_sit", {})),
        "dataton": copy.deepcopy(prior_reconciliation.get("dataton", {})),
    }

    run_gamlp = only in {"all", "gamlp"}
    run_geo = only in {"all", "geo"}
    run_federated = only in {"all", "federated"}
    run_catalogo = only in {"all", "catalogo"}
    run_dataton = only in {"all", "dataton"}

    try:
        # 1. GAMLP 60-series
        gamlp_catalogo: list[dict[str, Any]] = []
        gamlp_obs: list[dict[str, Any]] = []
        gamlp_fresh = False
        if run_gamlp:
            try:
                gamlp_catalogo, gamlp_obs, gamlp_recon = extract_gamlp(polite_delay=polite_delay)
                reconciliation["gamlp"] = gamlp_recon
                gamlp_fresh = True
                write_csv_and_parquet(
                    gamlp_catalogo,
                    CATALOGO_COLUMNS,
                    staging_dir / "normalized" / "gamlp_catalogo.csv",
                    staging_dir / "normalized" / "gamlp_catalogo.parquet",
                )
                write_csv_and_parquet(
                    gamlp_obs,
                    OBSERVACIONES_COLUMNS,
                    staging_dir / "normalized" / "gamlp_observaciones.csv",
                    staging_dir / "normalized" / "gamlp_observaciones.parquet",
                )
            except Exception as exc:
                if (
                    keep_snapshot_on_error
                    and _copy_existing_pair(data_dir, staging_dir, "gamlp_catalogo")
                    and _copy_existing_pair(data_dir, staging_dir, "gamlp_observaciones")
                ):
                    gamlp_catalogo = _read_csv_rows(data_dir / "normalized" / "gamlp_catalogo.csv")
                    gamlp_obs = _read_csv_rows(data_dir / "normalized" / "gamlp_observaciones.csv")
                    reconciliation["preserved_from_snapshot"].append({"component": "gamlp", "error": str(exc)})
                else:
                    raise
        else:
            _copy_existing_pair(data_dir, staging_dir, "gamlp_catalogo")
            _copy_existing_pair(data_dir, staging_dir, "gamlp_observaciones")
            gamlp_catalogo = _read_csv_rows(data_dir / "normalized" / "gamlp_catalogo.csv")
            gamlp_obs = _read_csv_rows(data_dir / "normalized" / "gamlp_observaciones.csv")

        # 2. Vector Geometries, Air Quality, and Civic Points
        macros: list[MacroRecord] = []
        distritos: list[DistritoRecord] = []
        spatial_index: LaPazSpatialIndex | None = None
        estaciones_aire: list[dict[str, Any]] = []
        aire_mensual: list[dict[str, Any]] = []
        teleferico_by_macro: dict[str, int] = {}
        teleferico_by_dist: dict[str, int] = {}
        justicia_by_macro: dict[str, int] = {}
        justicia_by_dist: dict[str, int] = {}
        geo_preserved = False
        air_quality_fresh = False
        civic_points_fresh = False

        if run_geo or run_federated:
            try:
                (
                    macros,
                    distritos,
                    spatial_index,
                    macro_topo,
                    dist_topo,
                    geo_recon,
                ) = extract_territorial_geometries(polite_delay=polite_delay)
                reconciliation["geo"] = geo_recon
                _write_text_lf(staging_dir / "geo" / "macrodistritos.topojson", macro_topo)
                _write_text_lf(staging_dir / "geo" / "distritos.topojson", dist_topo)
            except Exception as exc:
                if (
                    keep_snapshot_on_error
                    and _copy_existing_geo(data_dir, staging_dir, "macrodistritos.topojson")
                    and _copy_existing_geo(data_dir, staging_dir, "distritos.topojson")
                    and _copy_existing_pair(data_dir, staging_dir, "territorio_macrodistritos")
                    and _copy_existing_pair(data_dir, staging_dir, "territorio_distritos")
                ):
                    geo_preserved = True
                    reconciliation["preserved_from_snapshot"].append({"component": "geo_vectors", "error": str(exc)})
                else:
                    raise
        else:
            geo_preserved = True
            _copy_existing_geo(data_dir, staging_dir, "macrodistritos.topojson")
            _copy_existing_geo(data_dir, staging_dir, "distritos.topojson")
            _copy_existing_pair(data_dir, staging_dir, "territorio_macrodistritos")
            _copy_existing_pair(data_dir, staging_dir, "territorio_distritos")

        if run_geo and spatial_index is not None:
            try:
                estaciones_aire, aire_mensual, estaciones_geojson, air_recon = extract_air_quality(spatial_index)
                reconciliation["air_quality"] = air_recon
                air_quality_fresh = True
                write_csv_and_parquet(
                    estaciones_aire,
                    ESTACIONES_AIRE_COLUMNS,
                    staging_dir / "normalized" / "calidad_aire_estaciones.csv",
                    staging_dir / "normalized" / "calidad_aire_estaciones.parquet",
                )
                write_csv_and_parquet(
                    aire_mensual,
                    AIRE_MENSUAL_COLUMNS,
                    staging_dir / "normalized" / "calidad_aire_mensual.csv",
                    staging_dir / "normalized" / "calidad_aire_mensual.parquet",
                )
                _write_text_lf(
                    staging_dir / "geo" / "estaciones_aire.geojson",
                    json.dumps(estaciones_geojson, separators=(",", ":"), ensure_ascii=False),
                )
            except Exception as exc:
                if (
                    keep_snapshot_on_error
                    and _copy_existing_pair(data_dir, staging_dir, "calidad_aire_estaciones")
                    and _copy_existing_pair(data_dir, staging_dir, "calidad_aire_mensual")
                    and _copy_existing_geo(data_dir, staging_dir, "estaciones_aire.geojson")
                ):
                    estaciones_aire = _read_csv_rows(data_dir / "normalized" / "calidad_aire_estaciones.csv")
                    reconciliation["preserved_from_snapshot"].append({"component": "air_quality", "error": str(exc)})
                else:
                    raise

            try:
                (
                    infra_geojson,
                    teleferico_by_macro,
                    teleferico_by_dist,
                    justicia_by_macro,
                    justicia_by_dist,
                    civic_recon,
                ) = extract_civic_points(spatial_index, polite_delay=polite_delay)
                reconciliation["civic_points"] = civic_recon
                civic_points_fresh = True
                _write_text_lf(
                    staging_dir / "geo" / "infraestructura_lapaz.geojson",
                    json.dumps(infra_geojson, separators=(",", ":"), ensure_ascii=False),
                )
            except Exception as exc:
                if keep_snapshot_on_error and _copy_existing_geo(
                    data_dir, staging_dir, "infraestructura_lapaz.geojson"
                ):
                    reconciliation["preserved_from_snapshot"].append({"component": "civic_points", "error": str(exc)})
                else:
                    raise
        else:
            copied_air_st = _copy_existing_pair(data_dir, staging_dir, "calidad_aire_estaciones")
            copied_air_m = _copy_existing_pair(data_dir, staging_dir, "calidad_aire_mensual")
            copied_air_gj = _copy_existing_geo(data_dir, staging_dir, "estaciones_aire.geojson")
            copied_infra_gj = _copy_existing_geo(data_dir, staging_dir, "infraestructura_lapaz.geojson")
            if not (copied_air_st and copied_air_m and copied_air_gj and copied_infra_gj):
                raise RuntimeError("Cannot preserve air_quality/civic_points without existing snapshot")
            estaciones_aire = _read_csv_rows(data_dir / "normalized" / "calidad_aire_estaciones.csv")
            if run_geo:
                reconciliation["preserved_from_snapshot"].append(
                    {"component": "air_quality", "reason": "geo_vectors_unavailable"}
                )
                reconciliation["preserved_from_snapshot"].append(
                    {"component": "civic_points", "reason": "geo_vectors_unavailable"}
                )

        # 3. Federated datos-bo extractors
        spatial_overlays = SpatialOverlays()
        fresh_federated_sources: set[str] = set()
        prior_federado = _read_csv_rows(data_dir / "normalized" / "federado_indicadores.csv")
        prior_catalogo = {
            r["fuente_id"]: r for r in _read_csv_rows(data_dir / "normalized" / "fuentes_catalogo.csv")
        }
        catalog_only_ids = {s["fuente_id"] for s in CATALOG_ONLY_SOURCES}
        managed_non_fed_ids = CORE_SOURCE_IDS | CATALOGO_SOURCE_IDS | set(DATATON_SOURCE_IDS) | catalog_only_ids

        def _prior_fed_catalog_entries() -> list[dict[str, Any]]:
            return [r for fid, r in prior_catalogo.items() if fid not in managed_non_fed_ids]

        fed_rows_staged: list[dict[str, Any]] = list(prior_federado)
        federated_fresh = False
        if run_federated and spatial_index is not None:
            try:
                fed_rows, fed_cat_entries, spatial_overlays, source_status, fed_errors = extract_all_federated(
                    spatial_index,
                    polite_delay=polite_delay,
                    keep_snapshot_on_error=keep_snapshot_on_error,
                    prior_federado_rows=[r for r in prior_federado if not _is_dataton_fed_row(r)],
                    prior_catalog_by_id=prior_catalogo,
                )
                fresh_federated_sources = {
                    fid
                    for fid, info in source_status.items()
                    if isinstance(info, dict) and info.get("status") == "ok"
                }
                for fid, info in source_status.items():
                    if isinstance(info, dict) and info.get("status") in {
                        "kept_previous_snapshot",
                        "degraded_to_catalog_only",
                    }:
                        reconciliation["preserved_from_snapshot"].append(
                            {"component": f"federated:{fid}", "error": str(info.get("error", ""))}
                        )

                dpa_padded_total = sum(
                    int(v.get("dpa_20101_padded_rows", 0))
                    for v in source_status.values()
                    if isinstance(v, dict)
                )
                # Preserve prior Datatón federated rows when Datatón is not refreshed in this run
                if not run_dataton:
                    prior_dataton_fed = [r for r in prior_federado if _is_dataton_fed_row(r)]
                    if prior_dataton_fed:
                        fed_rows = sorted(
                            [r for r in fed_rows if not _is_dataton_fed_row(r)] + prior_dataton_fed,
                            key=_federado_sort_key,
                        )
                fed_rows_staged = fed_rows
                federated_fresh = True
                reconciliation["federated"] = {
                    "sources_attempted": len(source_status),
                    "indicator_rows_emitted": len(fed_rows),
                    "dpa_20101_padded_total": dpa_padded_total,
                    "errors": fed_errors,
                    "source_status": source_status,
                }
                write_csv_and_parquet(
                    fed_rows,
                    FEDERADO_COLUMNS,
                    staging_dir / "normalized" / "federado_indicadores.csv",
                    staging_dir / "normalized" / "federado_indicadores.parquet",
                )
            except Exception as exc:
                if keep_snapshot_on_error and _copy_existing_pair(data_dir, staging_dir, "federado_indicadores"):
                    fed_cat_entries = _prior_fed_catalog_entries()
                    reconciliation["preserved_from_snapshot"].append({"component": "federated", "error": str(exc)})
                else:
                    raise
        else:
            if not _copy_existing_pair(data_dir, staging_dir, "federado_indicadores"):
                raise RuntimeError("Cannot preserve federado_indicadores without existing snapshot")
            fed_cat_entries = _prior_fed_catalog_entries()
            if run_federated:
                reconciliation["preserved_from_snapshot"].append(
                    {"component": "federated", "reason": "geo_vectors_unavailable"}
                )

        # 3b. Catálogo SIT (`andres-chirinos/catalogo-lapaz`, 615 cuadros)
        catalogo_fresh = False
        catalogo_present = False
        catalogo_sit_indice_rows: list[dict[str, Any]] = []
        catalogo_source_entries: list[dict[str, Any]] = []

        if run_catalogo:
            try:
                sit_ctx_dir = staging_dir if run_gamlp else data_dir
                cat_res = extract_catalogo_sit(catalogo_repo=catalogo_repo, data_dir=sit_ctx_dir)
                catalogo_sit_indice_rows = cat_res.indice_rows
                reconciliation["catalogo_sit"] = cat_res.stats
                write_csv_and_parquet(
                    cat_res.indice_rows,
                    CATALOGO_SIT_INDICE_COLUMNS,
                    staging_dir / "normalized" / "catalogo_sit_indice.csv",
                    staging_dir / "normalized" / "catalogo_sit_indice.parquet",
                )
                write_csv_and_parquet(
                    cat_res.observaciones_rows,
                    CATALOGO_SIT_OBS_COLUMNS,
                    staging_dir / "normalized" / "catalogo_sit_observaciones.csv",
                    staging_dir / "normalized" / "catalogo_sit_observaciones.parquet",
                )
                write_csv_and_parquet(
                    cat_res.crosswalk_rows,
                    CATALOGO_SIT_CROSSWALK_COLUMNS,
                    staging_dir / "normalized" / "catalogo_sit_crosswalk.csv",
                    staging_dir / "normalized" / "catalogo_sit_crosswalk.parquet",
                )
                catalogo_source_entries = [_build_catalogo_source_entry(cat_res.observaciones_rows)]
                catalogo_fresh = True
                catalogo_present = True
            except Exception as exc:
                if keep_snapshot_on_error and all(
                    _copy_existing_pair(data_dir, staging_dir, ds_id) for ds_id in CATALOGO_DATASET_IDS
                ):
                    catalogo_sit_indice_rows = _read_csv_rows(
                        data_dir / "normalized" / "catalogo_sit_indice.csv"
                    )
                    if "catalogo-lapaz" in prior_catalogo:
                        catalogo_source_entries = [prior_catalogo["catalogo-lapaz"]]
                    else:
                        catalogo_source_entries = [
                            _build_catalogo_source_entry(
                                _read_csv_rows(data_dir / "normalized" / "catalogo_sit_observaciones.csv")
                            )
                        ]
                    catalogo_present = True
                    reconciliation["preserved_from_snapshot"].append(
                        {"component": "catalogo_sit", "error": str(exc)}
                    )
                else:
                    raise
        elif all(ds_id in prior_existing_ds for ds_id in CATALOGO_DATASET_IDS):
            for ds_id in CATALOGO_DATASET_IDS:
                _copy_existing_pair(data_dir, staging_dir, ds_id)
            catalogo_sit_indice_rows = _read_csv_rows(
                data_dir / "normalized" / "catalogo_sit_indice.csv"
            )
            if "catalogo-lapaz" in prior_catalogo:
                catalogo_source_entries = [prior_catalogo["catalogo-lapaz"]]
            catalogo_present = True

        # 3c. Datatón Urbano Punto Cero 2026 (D1-D5, 94 metas U4SSC, escuela GeoJSON)
        dataton_fresh = False
        dataton_present = False
        edu_macro_agg: dict[str, dict[str, Any]] = {}
        edu_dist_agg: dict[str, dict[str, Any]] = {}
        dataton_source_entries: list[dict[str, Any]] = []

        if run_dataton:
            try:
                if run_gamlp or run_geo or run_federated or run_catalogo:
                    if (data_dir / "manifest.json").is_file():
                        shutil.copy2(data_dir / "manifest.json", staging_dir / "manifest.json")
                    dataton_ctx_dir = staging_dir
                else:
                    dataton_ctx_dir = data_dir

                dataton_res = extract_dataton(
                    dataton_repo=dataton_repo,
                    data_dir=dataton_ctx_dir,
                    catalogo_sit_indice_rows=catalogo_sit_indice_rows or None,
                    spatial_index=spatial_index,
                )
                reconciliation["dataton"] = _build_dataton_reconciliation(dataton_res)

                write_csv_and_parquet(
                    dataton_res.base_digital_rows,
                    DATATON_BASE_DIGITAL_COLUMNS,
                    staging_dir / "normalized" / "dataton_base_digital.csv",
                    staging_dir / "normalized" / "dataton_base_digital.parquet",
                )
                write_csv_and_parquet(
                    dataton_res.educacion_rows,
                    DATATON_EDUCACION_COLUMNS,
                    staging_dir / "normalized" / "dataton_educacion_urbana.csv",
                    staging_dir / "normalized" / "dataton_educacion_urbana.parquet",
                )
                write_csv_and_parquet(
                    dataton_res.metas_rows,
                    DATATON_METAS_COLUMNS,
                    staging_dir / "normalized" / "dataton_metas_u4ssc.csv",
                    staging_dir / "normalized" / "dataton_metas_u4ssc.parquet",
                )
                write_csv_and_parquet(
                    dataton_res.desafios_rows,
                    DATATON_DESAFIOS_COLUMNS,
                    staging_dir / "normalized" / "dataton_desafios_scorecard.csv",
                    staging_dir / "normalized" / "dataton_desafios_scorecard.parquet",
                )
                _write_text_lf(
                    staging_dir / "geo" / "unidades_educativas.geojson",
                    json.dumps(dataton_res.schools_geojson, separators=(",", ":"), ensure_ascii=False),
                )

                # Idempotently merge Datatón rows into federado_indicadores (strip prior dataton-* first)
                merged_fed = [r for r in fed_rows_staged if not _is_dataton_fed_row(r)]
                merged_fed.extend(dataton_res.federated_rows)
                merged_fed.sort(key=_federado_sort_key)
                write_csv_and_parquet(
                    merged_fed,
                    FEDERADO_COLUMNS,
                    staging_dir / "normalized" / "federado_indicadores.csv",
                    staging_dir / "normalized" / "federado_indicadores.parquet",
                )
                if federated_fresh and isinstance(reconciliation.get("federated"), dict):
                    reconciliation["federated"]["indicator_rows_emitted"] = len(merged_fed)

                edu_macro_agg = dataton_res.macro_aggregates
                edu_dist_agg = dataton_res.distrito_aggregates
                dataton_source_entries = _build_dataton_source_entries(
                    dataton_res.base_digital_rows,
                    dataton_res.educacion_rows,
                    dataton_res.metas_rows,
                    dataton_res.desafios_rows,
                )
                dataton_fresh = True
                dataton_present = True
            except Exception as exc:
                if (
                    keep_snapshot_on_error
                    and all(_copy_existing_pair(data_dir, staging_dir, ds_id) for ds_id in DATATON_DATASET_IDS)
                    and _copy_existing_geo(data_dir, staging_dir, "unidades_educativas.geojson")
                ):
                    if federated_fresh:
                        prior_dataton_fed = [r for r in prior_federado if _is_dataton_fed_row(r)]
                        if prior_dataton_fed:
                            restored_fed = sorted(
                                [r for r in fed_rows_staged if not _is_dataton_fed_row(r)] + prior_dataton_fed,
                                key=_federado_sort_key,
                            )
                            write_csv_and_parquet(
                                restored_fed,
                                FEDERADO_COLUMNS,
                                staging_dir / "normalized" / "federado_indicadores.csv",
                                staging_dir / "normalized" / "federado_indicadores.parquet",
                            )
                            if isinstance(reconciliation.get("federated"), dict):
                                reconciliation["federated"]["indicator_rows_emitted"] = len(restored_fed)
                    dataton_source_entries = [
                        prior_catalogo[fid]
                        for fid in DATATON_SOURCE_IDS
                        if fid in prior_catalogo
                    ]
                    dataton_present = True
                    reconciliation["preserved_from_snapshot"].append({"component": "dataton", "error": str(exc)})
                else:
                    raise
        elif (
            all(ds_id in prior_existing_ds for ds_id in DATATON_DATASET_IDS)
            and "unidades_educativas.geojson" in prior_existing_geo
        ):
            for ds_id in DATATON_DATASET_IDS:
                _copy_existing_pair(data_dir, staging_dir, ds_id)
            _copy_existing_geo(data_dir, staging_dir, "unidades_educativas.geojson")
            dataton_source_entries = [
                prior_catalogo[fid]
                for fid in DATATON_SOURCE_IDS
                if fid in prior_catalogo
            ]
            dataton_present = True

        # 4. Territorial summary tables (Macrodistritos & Distritos)
        if not geo_preserved and macros and distritos:
            macro_rows, dist_rows = _build_territorio_tables(
                macros=macros,
                distritos=distritos,
                gamlp_obs=gamlp_obs,
                estaciones_aire=estaciones_aire,
                teleferico_by_macro=teleferico_by_macro,
                teleferico_by_dist=teleferico_by_dist,
                justicia_by_macro=justicia_by_macro,
                justicia_by_dist=justicia_by_dist,
                spatial_overlays=spatial_overlays,
                gamlp_fresh=gamlp_fresh,
                air_quality_fresh=air_quality_fresh,
                civic_points_fresh=civic_points_fresh,
                fresh_federated_sources=fresh_federated_sources,
                edu_fresh=dataton_fresh,
                edu_macro_agg=edu_macro_agg,
                edu_dist_agg=edu_dist_agg,
                prior_macro_by_code=prior_macro_by_code,
                prior_dist_by_code=prior_dist_by_code,
            )
            write_csv_and_parquet(
                macro_rows,
                TERRITORIO_MACRO_COLUMNS,
                staging_dir / "normalized" / "territorio_macrodistritos.csv",
                staging_dir / "normalized" / "territorio_macrodistritos.parquet",
            )
            write_csv_and_parquet(
                dist_rows,
                TERRITORIO_DISTRITO_COLUMNS,
                staging_dir / "normalized" / "territorio_distritos.csv",
                staging_dir / "normalized" / "territorio_distritos.parquet",
            )
        elif dataton_fresh and prior_macro_rows and prior_dist_rows:
            macro_rows = _enrich_territorio_with_education(
                prior_macro_rows, "macrodistrito_codigo", edu_macro_agg
            )
            dist_rows = _enrich_territorio_with_education(
                prior_dist_rows, "distrito_codigo", edu_dist_agg
            )
            write_csv_and_parquet(
                macro_rows,
                TERRITORIO_MACRO_COLUMNS,
                staging_dir / "normalized" / "territorio_macrodistritos.csv",
                staging_dir / "normalized" / "territorio_macrodistritos.parquet",
            )
            write_csv_and_parquet(
                dist_rows,
                TERRITORIO_DISTRITO_COLUMNS,
                staging_dir / "normalized" / "territorio_distritos.csv",
                staging_dir / "normalized" / "territorio_distritos.parquet",
            )

        # 5. Master transparent source catalog (`fuentes_catalogo.csv`)
        gamlp_years = [int(r["anio"]) for r in gamlp_obs if str(r.get("anio", "")).isdigit()]
        gamlp_cov = f"{min(gamlp_years)}-{max(gamlp_years)}" if gamlp_years else "1992-2025"
        air_obs_total = sum(int(float(st.get("observaciones", 0))) for st in estaciones_aire)
        air_dates_min = [str(st.get("fecha_min", ""))[:4] for st in estaciones_aire if st.get("fecha_min")]
        air_dates_max = [str(st.get("fecha_max", ""))[:4] for st in estaciones_aire if st.get("fecha_max")]
        air_cov = f"{min(air_dates_min)}-{max(air_dates_max)}" if (air_dates_min and air_dates_max) else "2016-2026"

        core_sources = [
            {
                "fuente_id": "gamlp-anuario",
                "nombre": "Anuario Estadístico Municipal GAMLP (60 series)",
                "repositorio": "andres-chirinos/datos-abiertos-lapaz",
                "tema": "Multisectorial",
                "estado": "ingestado",
                "nivel_territorial": "municipal",
                "registros_lapaz": len(gamlp_obs),
                "cobertura_temporal": gamlp_cov,
                "motivo_catalogo": "",
                "url_externa": "https://github.com/andres-chirinos/datos-abiertos-lapaz",
            },
            {
                "fuente_id": "geodatos-vectores",
                "nombre": "Cartografía Oficial Macrodistritos y Distritos GAMLP",
                "repositorio": "andres-chirinos/geodatos",
                "tema": "Territorio",
                "estado": "ingestado",
                "nivel_territorial": "municipal",
                "registros_lapaz": 32,
                "cobertura_temporal": "2016-2020",
                "motivo_catalogo": "",
                "url_externa": "https://github.com/andres-chirinos/geodatos",
            },
            {
                "fuente_id": "hackathon-lapaz-aire",
                "nombre": "Calidad del Aire ICA — Estaciones de La Paz",
                "repositorio": "andres-chirinos/hackathon-lapaz",
                "tema": "Ambiente",
                "estado": "ingestado",
                "nivel_territorial": "municipal",
                "registros_lapaz": air_obs_total,
                "cobertura_temporal": air_cov,
                "motivo_catalogo": "",
                "url_externa": "https://github.com/andres-chirinos/hackathon-lapaz",
            },
        ]

        fuentes_all = (
            core_sources
            + fed_cat_entries
            + catalogo_source_entries
            + dataton_source_entries
            + list(CATALOG_ONLY_SOURCES)
        )
        write_csv_and_parquet(
            fuentes_all,
            FUENTES_CATALOGO_COLUMNS,
            staging_dir / "normalized" / "fuentes_catalogo.csv",
            staging_dir / "normalized" / "fuentes_catalogo.parquet",
        )

        # 6. Pre-promotion validation gate
        required_ds_ids = set(CORE_DATASET_IDS)
        if catalogo_present:
            required_ds_ids.update(CATALOGO_DATASET_IDS)
        if dataton_present:
            required_ds_ids.update(DATATON_DATASET_IDS)
        required_specs = [spec for spec in DATASET_SPECS if spec[0] in required_ds_ids]
        required_geo = GEO_FILES if dataton_present else CORE_GEO_FILES
        allow_legacy_terr = geo_preserved and not dataton_present

        _validate_staged_outputs(
            staging_dir,
            required_datasets=required_specs,
            required_geo_files=required_geo,
            allow_legacy_territorio_cols=allow_legacy_terr,
        )

        # Preserve prior generated_at if all active normalized CSVs + geo files are byte-identical
        staged_hashes = _snapshot_hashes(
            staging_dir,
            dataset_ids=[spec[0] for spec in required_specs],
            geo_files=required_geo,
        )
        prior_ts = prior_manifest.get("generated_at")
        if (
            prior_hashes is not None
            and staged_hashes is not None
            and prior_hashes == staged_hashes
            and isinstance(prior_ts, str)
            and prior_ts.strip()
        ):
            generated_at = prior_ts
            reconciliation["generated_at"] = generated_at

        # 7. Atomic promotion from staging into data/
        for sub in ("normalized", "geo"):
            src_sub = staging_dir / sub
            dst_sub = data_dir / sub
            if not src_sub.exists():
                continue
            dst_sub.mkdir(parents=True, exist_ok=True)
            for staged_file in sorted(src_sub.iterdir()):
                os.replace(staged_file, dst_sub / staged_file.name)

        # 8. Atomically write manifest.json and reconciliation_report.json via staging + os.replace
        manifest = _rebuild_manifest(data_dir, generated_at)
        staged_manifest = staging_dir / "manifest.json"
        _write_text_lf(staged_manifest, json.dumps(manifest, indent=2, ensure_ascii=False))
        os.replace(staged_manifest, data_dir / "manifest.json")

        (data_dir / "processed").mkdir(parents=True, exist_ok=True)
        staged_recon = staging_dir / "reconciliation_report.json"
        _write_text_lf(staged_recon, json.dumps(reconciliation, indent=2, ensure_ascii=False))
        os.replace(staged_recon, data_dir / "processed" / "reconciliation_report.json")

        return {"manifest": manifest, "reconciliation": reconciliation}
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
