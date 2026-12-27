"""End-to-end atomic ETL orchestrator for `lapaz-datos` (F8–F9).

Coordinates GAMLP 60-series extraction, La Paz vector geometries & air quality/civic
point layers, and 21+ federated `datos-bo` extractors with transactional staging,
`--keep-snapshot-on-error` resilience, UTF-8 (no BOM, LF) CSV + Parquet parity,
`data/manifest.json`, and `data/processed/reconciliation_report.json`.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from lapaz_datos import MUNICIPIO_CODIGO, MUNICIPIO_NOMBRE
from lapaz_datos.federated import (
    CATALOG_ONLY_SOURCES,
    FEDERADO_COLUMNS,
    FUENTES_CATALOGO_COLUMNS,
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
]

DATASET_SPECS: list[tuple[str, list[str], str, str]] = [
    ("calidad_aire_estaciones", ESTACIONES_AIRE_COLUMNS, "estacion", "ambiente"),
    ("calidad_aire_mensual", AIRE_MENSUAL_COLUMNS, "estacion", "ambiente"),
    ("federado_indicadores", FEDERADO_COLUMNS, "municipal", "federado"),
    ("fuentes_catalogo", FUENTES_CATALOGO_COLUMNS, "catalogo", "catalogo"),
    ("gamlp_catalogo", CATALOGO_COLUMNS, "municipal", "catalogo"),
    ("gamlp_observaciones", OBSERVACIONES_COLUMNS, "municipal", "multisectorial"),
    ("territorio_distritos", TERRITORIO_DISTRITO_COLUMNS, "distrito_municipal", "territorio"),
    ("territorio_macrodistritos", TERRITORIO_MACRO_COLUMNS, "macrodistrito", "territorio"),
]


def write_csv_and_parquet(
    rows: list[dict[str, Any]],
    columns: list[str],
    csv_path: Path,
    parquet_path: Path,
) -> tuple[str, int, int]:
    """Write deterministic UTF-8 (no BOM, LF) RFC-4180 CSV and matching Parquet mirror."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    parquet_path.parent.mkdir(parents=True, exist_ok=True)

    # 1. Write CSV with explicit LF line terminator and no BOM
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, delimiter=",", quotechar='"', quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            out_row: list[str] = []
            for col in columns:
                val = row.get(col)
                if val is None:
                    out_row.append("")
                else:
                    out_row.append(str(val))
            writer.writerow(out_row)

    # 2. Write matching Parquet table with clean column-oriented schema
    col_arrays: dict[str, list[Any]] = {col: [] for col in columns}
    for row in rows:
        for col in columns:
            val = row.get(col)
            col_arrays[col].append(None if val == "" and col in {"valor", "precio_m2_venta_usd_mediana"} else val)

    pa_cols: dict[str, pa.Array] = {}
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
            pa_cols[col] = pa.array([float(v) if v is not None else None for v in vals], type=pa.float64())
        else:
            pa_cols[col] = pa.array([str(v) if v is not None else None for v in vals], type=pa.string())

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
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pop_macro, pop_dist = _compute_latest_population(gamlp_obs)

    aire_by_macro: dict[str, int] = defaultdict(int)
    aire_by_dist: dict[str, int] = defaultdict(int)
    for st in estaciones_aire:
        cm = str(st.get("macrodistrito_codigo") or "").strip()
        cd = str(st.get("distrito_codigo") or "").strip()
        if cm:
            aire_by_macro[cm] += 1
        if cd:
            aire_by_dist[cd] += 1

    macro_rows: list[dict[str, Any]] = []
    for m in macros:
        cm = str(m.cod_macro)
        ov = spatial_overlays.macro.get(cm, {})
        macro_rows.append(
            {
                "macrodistrito_codigo": cm,
                "macrodistrito_nombre": m.nombre,
                "tipo": m.tipo,
                "superficie_ha": m.superficie_ha,
                "superficie_ha_raw": m.superficie_ha_raw,
                "num_distritos": m.num_distritos,
                "poblacion_reciente": pop_macro.get(cm, 0),
                "robos_2025": int(ov.get("robos_2025", 0)),
                "empresas_seprec": int(ov.get("empresas_seprec", 0)),
                "puntos_financieros_asfi": int(ov.get("puntos_financieros_asfi", 0)),
                "estaciones_combustible": int(ov.get("estaciones_combustible", 0)),
                "estaciones_teleferico": int(teleferico_by_macro.get(cm, ov.get("estaciones_teleferico", 0))),
                "oficinas_justicia": int(justicia_by_macro.get(cm, 0)),
                "ofertas_inmobiliarias": int(ov.get("ofertas_inmobiliarias", 0)),
                "precio_m2_venta_usd_mediana": ov.get("precio_m2_venta_usd_mediana"),
                "estaciones_aire": aire_by_macro.get(cm, 0),
            }
        )

    dist_rows: list[dict[str, Any]] = []
    for d in distritos:
        cd = str(d.cod_distrito)
        ov = spatial_overlays.distrito.get(cd, {})
        dist_rows.append(
            {
                "distrito_codigo": cd,
                "distrito_nombre": d.nombre,
                "macrodistrito_codigo": str(d.cod_macro),
                "macrodistrito_nombre": d.macrodistrito,
                "subalcaldia": d.subalcaldia,
                "tipo": d.tipo,
                "superficie_ha": d.superficie_ha,
                "poblacion_reciente": pop_dist.get(cd, 0),
                "robos_2025": int(ov.get("robos_2025", 0)),
                "empresas_seprec": int(ov.get("empresas_seprec", 0)),
                "puntos_financieros_asfi": int(ov.get("puntos_financieros_asfi", 0)),
                "estaciones_combustible": int(ov.get("estaciones_combustible", 0)),
                "estaciones_teleferico": int(teleferico_by_dist.get(cd, ov.get("estaciones_teleferico", 0))),
                "oficinas_justicia": int(justicia_by_dist.get(cd, 0)),
                "ofertas_inmobiliarias": int(ov.get("ofertas_inmobiliarias", 0)),
                "precio_m2_venta_usd_mediana": ov.get("precio_m2_venta_usd_mediana"),
                "estaciones_aire": aire_by_dist.get(cd, 0),
            }
        )

    return macro_rows, dist_rows


def _validate_staged_outputs(staging_dir: Path) -> None:
    """Enforce strict quality gates before promoting staged files into `data/`."""
    norm_dir = staging_dir / "normalized"
    geo_dir = staging_dir / "geo"

    for ds_id, expected_cols, _, _ in DATASET_SPECS:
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
        if header != expected_cols:
            raise ValueError(f"Column mismatch in {ds_id}: expected {expected_cols}, got {header}")
        csv_rows = sum(1 for _ in reader)
        if csv_rows == 0:
            raise ValueError(f"Zero rows in staged dataset {ds_id}")
        pq_rows = pq.read_table(pq_file).num_rows
        if csv_rows != pq_rows:
            raise ValueError(f"CSV/Parquet row mismatch in {ds_id}: csv={csv_rows}, parquet={pq_rows}")

    macro_topo = json.loads((geo_dir / "macrodistritos.topojson").read_text(encoding="utf-8"))
    if len(macro_topo["objects"]["macrodistritos"]["geometries"]) != 9:
        raise ValueError("macrodistritos.topojson must contain exactly 9 geometries")
    dist_topo = json.loads((geo_dir / "distritos.topojson").read_text(encoding="utf-8"))
    if len(dist_topo["objects"]["distritos"]["geometries"]) != 23:
        raise ValueError("distritos.topojson must contain exactly 23 geometries")


def _rebuild_manifest(data_dir: Path, generated_at: str) -> dict[str, Any]:
    """Compute exact SHA-256, bytes, and row counts from promoted files on disk."""
    norm_dir = data_dir / "normalized"
    files_meta: list[dict[str, Any]] = []

    for ds_id, _, scope, theme in sorted(DATASET_SPECS, key=lambda x: x[0]):
        csv_file = norm_dir / f"{ds_id}.csv"
        pq_file = norm_dir / f"{ds_id}.parquet"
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


def _load_spatial_index_from_existing_topojson(data_dir: Path) -> LaPazSpatialIndex | None:
    """Reconstruct a fallback spatial index from committed TopoJSON if WFS+Archive both fail."""
    macro_path = data_dir / "geo" / "macrodistritos.topojson"
    dist_path = data_dir / "geo" / "distritos.topojson"
    if not (macro_path.exists() and dist_path.exists()):
        return None
    # Lightweight decode using topojson + shapely isn't needed unless both WFS and Archive fail;
    # return None to signal geo preserve mode if needed.
    return None


def run_refresh(
    *,
    data_dir: Path,
    polite_delay: float = 0.4,
    keep_snapshot_on_error: bool = False,
    only: str = "all",
) -> dict[str, Any]:
    """Execute the end-to-end ETL refresh with atomic staging and optional snapshot carry-forward."""
    data_dir = Path(data_dir)
    staging_dir = data_dir / f".staging-{os.getpid()}"
    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    reconciliation: dict[str, Any] = {
        "generated_at": generated_at,
        "municipio_codigo": MUNICIPIO_CODIGO,
        "municipio_nombre": MUNICIPIO_NOMBRE,
        "preserved_from_snapshot": [],
        "gamlp": {},
        "geo": {},
        "air_quality": {},
        "civic_points": {},
        "federated": {},
    }

    run_gamlp = only in {"all", "gamlp"}
    run_geo = only in {"all", "geo"}
    run_federated = only in {"all", "federated"}

    try:
        # 1. GAMLP 60-series
        gamlp_catalogo: list[dict[str, Any]] = []
        gamlp_obs: list[dict[str, Any]] = []
        if run_gamlp:
            try:
                gamlp_catalogo, gamlp_obs, gamlp_recon = extract_gamlp(polite_delay=polite_delay)
                reconciliation["gamlp"] = gamlp_recon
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
            _copy_existing_pair(data_dir, staging_dir, "calidad_aire_estaciones")
            _copy_existing_pair(data_dir, staging_dir, "calidad_aire_mensual")
            _copy_existing_geo(data_dir, staging_dir, "estaciones_aire.geojson")
            _copy_existing_geo(data_dir, staging_dir, "infraestructura_lapaz.geojson")
            estaciones_aire = _read_csv_rows(data_dir / "normalized" / "calidad_aire_estaciones.csv")

        # 3. Federated datos-bo extractors
        spatial_overlays = SpatialOverlays()
        prior_federado = _read_csv_rows(data_dir / "normalized" / "federado_indicadores.csv")
        prior_catalogo = {
            r["fuente_id"]: r for r in _read_csv_rows(data_dir / "normalized" / "fuentes_catalogo.csv")
        }

        if run_federated and spatial_index is not None:
            fed_rows, fed_cat_entries, spatial_overlays, source_status, fed_errors = extract_all_federated(
                spatial_index,
                polite_delay=polite_delay,
                keep_snapshot_on_error=keep_snapshot_on_error,
                prior_federado_rows=prior_federado,
                prior_catalog_by_id=prior_catalogo,
            )
            dpa_padded_total = sum(
                int(v.get("dpa_20101_padded_rows", 0))
                for v in source_status.values()
                if isinstance(v, dict)
            )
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
        else:
            if not _copy_existing_pair(data_dir, staging_dir, "federado_indicadores"):
                raise RuntimeError("Cannot preserve federado_indicadores without existing snapshot")
            fed_cat_entries = [
                r
                for fid, r in prior_catalogo.items()
                if fid not in {"gamlp-anuario", "geodatos-vectores", "hackathon-lapaz-aire"}
                and r.get("estado") != "solo_catalogo"
            ]
            reconciliation["preserved_from_snapshot"].append({"component": "federated", "reason": "skipped_or_geo_unavailable"})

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

        # 5. Master 32-source catalog (`fuentes_catalogo.csv`)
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

        fuentes_all = core_sources + fed_cat_entries + list(CATALOG_ONLY_SOURCES)
        write_csv_and_parquet(
            fuentes_all,
            FUENTES_CATALOGO_COLUMNS,
            staging_dir / "normalized" / "fuentes_catalogo.csv",
            staging_dir / "normalized" / "fuentes_catalogo.parquet",
        )

        # 6. Pre-promotion validation gate
        _validate_staged_outputs(staging_dir)

        # 7. Atomic promotion from staging into data/
        for sub in ("normalized", "geo"):
            src_sub = staging_dir / sub
            dst_sub = data_dir / sub
            dst_sub.mkdir(parents=True, exist_ok=True)
            for staged_file in sorted(src_sub.iterdir()):
                os.replace(staged_file, dst_sub / staged_file.name)

        # 8. Write manifest.json and reconciliation_report.json
        manifest = _rebuild_manifest(data_dir, generated_at)
        _write_text_lf(
            data_dir / "manifest.json",
            json.dumps(manifest, indent=2, ensure_ascii=False),
        )
        _write_text_lf(
            data_dir / "processed" / "reconciliation_report.json",
            json.dumps(reconciliation, indent=2, ensure_ascii=False),
        )
        return {"manifest": manifest, "reconciliation": reconciliation}
    finally:
        if staging_dir.exists():
            shutil.rmtree(staging_dir, ignore_errors=True)
