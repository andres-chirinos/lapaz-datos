"""Unit and snapshot integrity tests for Geo, Air Quality, Federated ETL & Manifest."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import re
import shutil
from pathlib import Path

import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from shapely.geometry import box

from lapaz_datos import federated as federated_mod
from lapaz_datos.federated import (
    SourceExtractionResult,
    SpatialOverlays,
    pad_dpa_code,
)
from lapaz_datos.geo import (
    DistritoRecord,
    LaPazSpatialIndex,
    MacroRecord,
    classify_ica,
)
from lapaz_datos.pipeline import DATASET_SCHEMAS, DATASET_SPECS, _coerce_bool, run_refresh

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"


def _decode_topojson_arcs(topo: dict) -> list[list[tuple[float, float]]]:
    transform = topo.get("transform")
    scale = transform["scale"] if transform else [1.0, 1.0]
    translate = transform["translate"] if transform else [0.0, 0.0]
    decoded_arcs: list[list[tuple[float, float]]] = []
    for arc in topo["arcs"]:
        x = 0.0
        y = 0.0
        pts: list[tuple[float, float]] = []
        for dx, dy in arc:
            x += dx
            y += dy
            pts.append((x * scale[0] + translate[0], y * scale[1] + translate[1]))
        decoded_arcs.append(pts)
    return decoded_arcs


def _ring_signed_area(ring_arc_ids: list[int], arcs: list[list[tuple[float, float]]]) -> float:
    coords: list[tuple[float, float]] = []
    for idx in ring_arc_ids:
        pts = list(reversed(arcs[~idx])) if idx < 0 else arcs[idx]
        if coords:
            coords.extend(pts[1:])
        else:
            coords.extend(pts)
    area = 0.0
    for i in range(len(coords) - 1):
        x1, y1 = coords[i]
        x2, y2 = coords[i + 1]
        area += (x1 * y2) - (x2 * y1)
    return area / 2.0


def test_macrodistritos_topojson_and_sur_geodesic_area() -> None:
    macro_path = DATA_DIR / "geo" / "macrodistritos.topojson"
    assert macro_path.stat().st_size < 250_000

    topo = json.loads(macro_path.read_text(encoding="utf-8"))
    assert "macrodistritos" in topo["objects"]
    geoms = topo["objects"]["macrodistritos"]["geometries"]
    assert len(geoms) == 9

    by_code = {g["properties"]["cod_macro"]: g["properties"] for g in geoms}
    assert set(by_code.keys()) == set(range(1, 10))
    for props in by_code.values():
        assert set(props.keys()) == {"cod_macro", "nombre", "tipo", "superficie_ha"}

    # SUR geodesic area corrected from broken raw 2305 ha -> ~4,784.77 ha
    assert 4780.0 <= by_code[5]["superficie_ha"] <= 4790.0
    assert by_code[3]["nombre"] == "Periférica"
    assert by_code[8]["tipo"] == "Rural"
    assert by_code[9]["tipo"] == "Rural"
    for c in range(1, 8):
        assert by_code[c]["tipo"] == "Urbano"


def test_distritos_topojson_and_combined_size() -> None:
    macro_path = DATA_DIR / "geo" / "macrodistritos.topojson"
    dist_path = DATA_DIR / "geo" / "distritos.topojson"
    assert macro_path.stat().st_size + dist_path.stat().st_size < 500_000

    topo = json.loads(dist_path.read_text(encoding="utf-8"))
    assert "distritos" in topo["objects"]
    geoms = topo["objects"]["distritos"]["geometries"]
    assert len(geoms) == 23

    codes = set()
    for g in geoms:
        props = g["properties"]
        assert set(props.keys()) == {
            "cod_distrito",
            "nombre",
            "cod_macro",
            "macrodistrito",
            "subalcaldia",
            "tipo",
            "superficie_ha",
        }
        cd = props["cod_distrito"]
        codes.add(cd)
        assert 1 <= props["cod_macro"] <= 9
        if cd in {22, 23}:
            assert props["tipo"] == "Rural"
        else:
            assert props["tipo"] == "Urbano"
    assert codes == set(range(1, 24))

    recon = json.loads((DATA_DIR / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))
    tb = recon["geo"]["topojson_bytes"]
    assert tb["macrodistritos"] == macro_path.stat().st_size
    assert tb["distritos"] == dist_path.stat().st_size
    assert tb["combined"] == macro_path.stat().st_size + dist_path.stat().st_size


def test_topojson_cw_ccw_winding_for_d3() -> None:
    for fname, obj_name in [
        ("macrodistritos.topojson", "macrodistritos"),
        ("distritos.topojson", "distritos"),
    ]:
        topo = json.loads((DATA_DIR / "geo" / fname).read_text(encoding="utf-8"))
        arcs = _decode_topojson_arcs(topo)
        for geom in topo["objects"][obj_name]["geometries"]:
            if geom["type"] == "Polygon":
                exterior = geom["arcs"][0]
                assert _ring_signed_area(exterior, arcs) < 0, f"Non-CW exterior ring in {fname}"
            elif geom["type"] == "MultiPolygon":
                for poly in geom["arcs"]:
                    exterior = poly[0]
                    assert _ring_signed_area(exterior, arcs) < 0, f"Non-CW exterior ring in {fname}"


def test_air_quality_stations_and_monthly_snapshot() -> None:
    st_path = DATA_DIR / "normalized" / "calidad_aire_estaciones.csv"
    mo_path = DATA_DIR / "normalized" / "calidad_aire_mensual.csv"
    gj_path = DATA_DIR / "geo" / "estaciones_aire.geojson"

    with st_path.open("r", encoding="utf-8", newline="") as fh:
        stations = list(csv.DictReader(fh))
    with mo_path.open("r", encoding="utf-8", newline="") as fh:
        monthly = list(csv.DictReader(fh))
    gj = json.loads(gj_path.read_text(encoding="utf-8"))

    assert len(stations) == 3
    assert len(gj["features"]) == 3
    assert sum(int(s["observaciones"]) for s in stations) == 24471
    for s in stations:
        assert s["macrodistrito_codigo"]
        assert s["distrito_codigo"]
        assert "Ambienta " not in s["fuente"]
        assert not s["fuente"].endswith("Ambienta")

    assert len(monthly) >= 130
    valid_cats = {"Buena", "Regular", "Mala", "Muy mala", "Extremadamente mala"}
    for r in monthly:
        assert r["categoria_ica"] in valid_cats
        assert int(r["dias_medidos"]) >= 1
    assert classify_ica(45.0) == "Buena"
    assert classify_ica(75.0) == "Regular"


def test_civic_points_strict_lapaz_bounds_and_zero_fabricated_coords() -> None:
    gj = json.loads((DATA_DIR / "geo" / "infraestructura_lapaz.geojson").read_text(encoding="utf-8"))
    recon = json.loads((DATA_DIR / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))

    feats = gj["features"]
    teleferico = [f for f in feats if f["properties"]["tipo"] == "Mi Teleférico"]
    justicia = [f for f in feats if f["properties"]["tipo"] == "Atención y justicia"]

    assert len(teleferico) == 19
    assert len(justicia) == 10
    assert len(feats) == 29

    for f in feats:
        assert set(f["properties"].keys()) == {"tipo", "nombre", "linea_o_entidad", "macrodistrito"}
        assert f["properties"]["linea_o_entidad"]
        assert f["properties"]["macrodistrito"]
        lon, lat = f["geometry"]["coordinates"]
        assert math.isfinite(lon) and math.isfinite(lat)
        assert -68.30 <= lon <= -67.60
        assert -16.65 <= lat <= -15.45

    # Non-geolocated OBS-OJ rows must be omitted & logged, never fabricated
    assert len(recon["civic_points"]["obsoj_omitted_empty_coords"]) == 5


def test_pad_dpa_code_and_federated_invariants() -> None:
    assert pad_dpa_code("20101") == ("020101", True)
    assert pad_dpa_code(20101) == ("020101", True)
    assert pad_dpa_code("020101") == ("020101", False)

    fed_path = DATA_DIR / "normalized" / "federado_indicadores.csv"
    cat_path = DATA_DIR / "normalized" / "fuentes_catalogo.csv"

    with fed_path.open("r", encoding="utf-8", newline="") as fh:
        fed_rows = list(csv.DictReader(fh))
    with cat_path.open("r", encoding="utf-8", newline="") as fh:
        cat_rows = list(csv.DictReader(fh))

    assert len(fed_rows) > 300
    # obscd has both municipal and explicitly tagged departmental rows
    obscd_levels = {r["nivel_territorial"] for r in fed_rows if r["fuente_id"] == "obscd"}
    assert "municipal" in obscd_levels
    assert "departamental" in obscd_levels

    # inmobiliaria-bo price_per_m2 rows strictly denominated in USD/m² and free of raw underscores
    inmo_rows = [r for r in fed_rows if r["fuente_id"] == "inmobiliaria-bo"]
    inmo_m2 = [r for r in inmo_rows if "m²" in r["indicador"]]
    assert len(inmo_m2) > 0
    assert all(r["unidad"] == "USD/m²" for r in inmo_m2)
    assert all("_" not in r["desagregacion"] for r in inmo_rows)

    # Catalog includes all original 32 sources plus catalogo-lapaz and Datatón sources;
    # solo_catalogo has 0 records & 0 rows in federado_indicadores
    cat_ids = [row["fuente_id"] for row in cat_rows]
    assert len(cat_ids) == len(set(cat_ids)), "Duplicate fuente_id in fuentes_catalogo.csv"
    assert len(cat_rows) >= 37
    for required_id in (
        "gamlp-anuario",
        "geodatos-vectores",
        "hackathon-lapaz-aire",
        "catalogo-lapaz",
        "dataton-lapaz-2026-punto-cero",
        "dataton-d1-base-digital",
        "dataton-d3-cpv2012",
        "dataton-d5-educacion",
    ):
        assert required_id in cat_ids, f"Missing {required_id} in fuentes_catalogo.csv"
    fed_ids = {r["fuente_id"] for r in fed_rows}
    assert fed_ids.issubset(set(cat_ids)), f"federado fuente_ids absent from catalog: {fed_ids - set(cat_ids)}"
    jargon_re = re.compile(r"\b(ODKN|OKF|ODCS|XKOS|DuckDB|SQL|Parquet|SHA-256|RFC-4180|HTTP\s*404|WFS)\b", re.I)
    for row in cat_rows:
        assert not jargon_re.search(row["nombre"]), f"Jargon in nombre: {row['nombre']}"
        assert not jargon_re.search(row["motivo_catalogo"]), f"Jargon in motivo: {row['motivo_catalogo']}"
        if row["estado"] == "solo_catalogo":
            assert int(row["registros_lapaz"]) == 0
            assert row["fuente_id"] not in fed_ids


def test_federado_indicadores_total_sort_determinism() -> None:
    fed_path = DATA_DIR / "normalized" / "federado_indicadores.csv"
    with fed_path.open("r", encoding="utf-8", newline="") as fh:
        fed_rows = list(csv.DictReader(fh))

    primary_key = lambda r: (
        r["fuente_id"],
        r["tema"],
        r["indicador"],
        int(r["anio"]),
        r["periodo"],
        r["nivel_territorial"],
        r["macrodistrito_codigo"],
        r["distrito_codigo"],
        r["desagregacion"],
        r["unidad"],
    )
    full_key = lambda r: (
        *primary_key(r),
        r["repositorio"],
        r["url_fuente"],
        float(r["valor"]) if r["valor"] != "" else float("-inf"),
    )

    full_keys = [full_key(r) for r in fed_rows]
    assert full_keys == sorted(full_keys), "federado_indicadores.csv is not sorted by full deterministic key"

    primary_keys = [primary_key(r) for r in fed_rows]
    assert len(primary_keys) == len(set(primary_keys)), (
        f"Expected 0 primary sort-key ties in federado_indicadores.csv, found "
        f"{len(primary_keys) - len(set(primary_keys))}"
    )


def test_utf8_no_bom_lf_csv_parquet_parity_and_manifest() -> None:
    manifest_path = DATA_DIR / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["municipio_codigo"] == "020101"
    assert manifest["municipio_nombre"] == "Nuestra Señora de La Paz"
    expected_ids = {spec[0] for spec in DATASET_SPECS}
    assert len(manifest["files"]) == len(DATASET_SPECS)
    assert {entry["id"] for entry in manifest["files"]} == expected_ids

    for entry in manifest["files"]:
        csv_file = REPO_ROOT / entry["path"]
        pq_file = REPO_ROOT / entry["parquet_path"]
        assert csv_file.exists(), f"Missing CSV: {csv_file}"
        assert pq_file.exists(), f"Missing Parquet: {pq_file}"

        raw = csv_file.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {csv_file}"
        assert b"\r" not in raw, f"CRLF found in {csv_file}"
        assert hashlib.sha256(raw).hexdigest() == entry["sha256"]
        assert len(raw) == entry["bytes"]

        with csv_file.open("r", encoding="utf-8", newline="") as fh:
            reader = list(csv.reader(fh))
        header = reader[0]
        csv_row_count = len(reader) - 1
        assert csv_row_count == entry["rows"]

        pq_table = pq.read_table(pq_file)
        assert pq_table.num_rows == csv_row_count
        assert pq_table.column_names == header
        assert pq_table.schema.equals(DATASET_SCHEMAS[entry["id"]]), (
            f"Parquet schema mismatch for {entry['id']}: {pq_table.schema}"
        )


def _load_mock_geo_records(data_dir: Path) -> tuple[
    list[MacroRecord],
    list[DistritoRecord],
    LaPazSpatialIndex,
    str,
    str,
    dict,
]:
    with (data_dir / "normalized" / "territorio_macrodistritos.csv").open("r", encoding="utf-8") as fh:
        macro_csv = list(csv.DictReader(fh))
    with (data_dir / "normalized" / "territorio_distritos.csv").open("r", encoding="utf-8") as fh:
        dist_csv = list(csv.DictReader(fh))

    macros = [
        MacroRecord(
            cod_macro=int(r["macrodistrito_codigo"]),
            nombre=r["macrodistrito_nombre"],
            tipo=r["tipo"],
            superficie_ha=float(r["superficie_ha"]),
            superficie_ha_raw=float(r["superficie_ha_raw"]),
            num_distritos=int(r["num_distritos"]),
            geometry=box(-68.2 + idx * 0.01, -16.6, -68.19 + idx * 0.01, -16.59),
        )
        for idx, r in enumerate(macro_csv)
    ]
    distritos = [
        DistritoRecord(
            cod_distrito=int(r["distrito_codigo"]),
            nombre=r["distrito_nombre"],
            cod_macro=int(r["macrodistrito_codigo"]),
            macrodistrito=r["macrodistrito_nombre"],
            subalcaldia=r["subalcaldia"],
            tipo=r["tipo"],
            superficie_ha=float(r["superficie_ha"]),
            geometry=box(-68.2 + idx * 0.005, -16.6, -68.195 + idx * 0.005, -16.595),
        )
        for idx, r in enumerate(dist_csv)
    ]
    spatial_index = LaPazSpatialIndex(macros, distritos)
    macro_topo = (data_dir / "geo" / "macrodistritos.topojson").read_text(encoding="utf-8")
    dist_topo = (data_dir / "geo" / "distritos.topojson").read_text(encoding="utf-8")
    prior_recon = json.loads((data_dir / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))
    return macros, distritos, spatial_index, macro_topo, dist_topo, prior_recon["geo"]


def test_keep_snapshot_on_error_preserves_prior_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tmp_data = tmp_path / "data"
    shutil.copytree(DATA_DIR, tmp_data)

    before_manifest = json.loads((tmp_data / "manifest.json").read_text(encoding="utf-8"))
    before_hashes = {f["id"]: f["sha256"] for f in before_manifest["files"]}
    before_recon = json.loads((tmp_data / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))

    def _boom(*args, **kwargs):
        raise httpx.ConnectError("Simulated upstream outage")

    monkeypatch.setattr("lapaz_datos.pipeline.extract_gamlp", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_territorial_geometries", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_all_federated", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_catalogo_sit", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_dataton", _boom)

    result = run_refresh(
        data_dir=tmp_data,
        polite_delay=0.0,
        keep_snapshot_on_error=True,
        only="all",
    )

    after_hashes = {f["id"]: f["sha256"] for f in result["manifest"]["files"]}
    for ds_id in (
        "gamlp_catalogo",
        "gamlp_observaciones",
        "territorio_macrodistritos",
        "territorio_distritos",
        "federado_indicadores",
        "catalogo_sit_indice",
        "catalogo_sit_observaciones",
        "catalogo_sit_crosswalk",
        "dataton_base_digital",
        "dataton_educacion_urbana",
        "dataton_metas_u4ssc",
        "dataton_desafios_scorecard",
    ):
        assert after_hashes[ds_id] == before_hashes[ds_id]

    # Parquet Arrow schemas must never degrade to string on carry-forward
    for ds_id, expected_schema in DATASET_SCHEMAS.items():
        pq_tbl = pq.read_table(tmp_data / "normalized" / f"{ds_id}.parquet")
        assert pq_tbl.schema.equals(expected_schema), f"Schema mutated for {ds_id}: {pq_tbl.schema}"
    fuentes_pq = pq.read_table(tmp_data / "normalized" / "fuentes_catalogo.parquet")
    assert fuentes_pq.schema.field("registros_lapaz").type == pa.int64()

    # Reconciliation audit sections must be preserved (never wiped to {})
    disk_recon = json.loads((tmp_data / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))
    for section in ("gamlp", "geo", "air_quality", "civic_points", "federated", "catalogo_sit", "dataton"):
        assert disk_recon[section] == before_recon[section]
        assert len(disk_recon[section]) > 0

    preserved = result["reconciliation"]["preserved_from_snapshot"]
    preserved_components = {item["component"] for item in preserved}
    assert "gamlp" in preserved_components
    assert "geo_vectors" in preserved_components
    assert "catalogo_sit" in preserved_components
    assert "dataton" in preserved_components


def test_partial_failure_preserves_territorio_overlays_and_parquet_schemas(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tmp_data = tmp_path / "data"
    shutil.copytree(DATA_DIR, tmp_data)

    with (tmp_data / "normalized" / "territorio_macrodistritos.csv").open("r", encoding="utf-8") as fh:
        before_macro = {r["macrodistrito_codigo"]: r for r in csv.DictReader(fh)}
    with (tmp_data / "normalized" / "territorio_distritos.csv").open("r", encoding="utf-8") as fh:
        before_dist = {r["distrito_codigo"]: r for r in csv.DictReader(fh)}
    before_recon = json.loads((tmp_data / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))

    geo_bundle = _load_mock_geo_records(tmp_data)

    def _ok_geo(*args, **kwargs):
        return geo_bundle

    def _boom(*args, **kwargs):
        raise httpx.ConnectError("Simulated partial upstream outage")

    # Simulate partial federated outage: seprec-data succeeds freshly, all others (including portales-mp,
    # inmobiliaria-bo, asfidigital, bo-combustible, gtfs-teleferico) fail under keep_snapshot_on_error.
    def _fake_seprec(spatial_index, polite_delay):
        sp = SpatialOverlays()
        for cm, r in before_macro.items():
            sp.macro[cm]["empresas_seprec"] = int(r["empresas_seprec"])
        for cd, r in before_dist.items():
            sp.distrito[cd]["empresas_seprec"] = int(r["empresas_seprec"])
        return SourceExtractionResult(
            fuente_id="seprec-data",
            rows=[
                {
                    "fuente_id": "seprec-data",
                    "fuente_nombre": "Registro de Comercio (SEPREC)",
                    "tema": "Economía",
                    "indicador": "Empresas registradas en el municipio de La Paz",
                    "anio": 2026,
                    "periodo": "corte_2026",
                    "nivel_territorial": "municipal",
                    "macrodistrito_codigo": "",
                    "distrito_codigo": "",
                    "desagregacion": "Total",
                    "valor": 2549,
                    "unidad": "empresas",
                    "repositorio": "andres-chirinos/seprec-data",
                    "url_fuente": "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/seprec_empresas_resumen.csv",
                }
            ],
            registros_lapaz=2549,
            cobertura_temporal="2026",
            spatial=sp,
            recon={"pip_empresas": 2549},
        )

    patched_extractors = [
        federated_mod.FederatedSourceMeta(
            fuente_id=m.fuente_id,
            nombre=m.nombre,
            repositorio=m.repositorio,
            tema=m.tema,
            estado_default=m.estado_default,
            nivel_territorial=m.nivel_territorial,
            cobertura_default=m.cobertura_default,
            url_externa=m.url_externa,
            extractor=_fake_seprec if m.fuente_id == "seprec-data" else _boom,
        )
        for m in federated_mod.FEDERATED_EXTRACTORS
    ]

    monkeypatch.setattr("lapaz_datos.pipeline.extract_gamlp", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_territorial_geometries", _ok_geo)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_air_quality", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_civic_points", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_catalogo_sit", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_dataton", _boom)
    monkeypatch.setattr(federated_mod, "FEDERATED_EXTRACTORS", patched_extractors)

    result = run_refresh(
        data_dir=tmp_data,
        polite_delay=0.0,
        keep_snapshot_on_error=True,
        only="all",
    )

    with (tmp_data / "normalized" / "territorio_macrodistritos.csv").open("r", encoding="utf-8") as fh:
        after_macro = {r["macrodistrito_codigo"]: r for r in csv.DictReader(fh)}
    with (tmp_data / "normalized" / "territorio_distritos.csv").open("r", encoding="utf-8") as fh:
        after_dist = {r["distrito_codigo"]: r for r in csv.DictReader(fh)}

    # Zero silent zeroing across ALL territorial columns in both macrodistritos and distritos
    for cm, prev in before_macro.items():
        for col in (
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
        ):
            assert after_macro[cm][col] == prev[col], f"Macro {cm} col {col}: {after_macro[cm][col]} != {prev[col]}"

    for cd, prev in before_dist.items():
        for col in (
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
        ):
            assert after_dist[cd][col] == prev[col], f"Distrito {cd} col {col}: {after_dist[cd][col]} != {prev[col]}"

    assert sum(int(r["robos_2025"]) for r in after_macro.values()) == 3395
    assert sum(int(r["oficinas_justicia"]) for r in after_macro.values()) == 10
    assert sum(int(r["estaciones_teleferico"]) for r in after_macro.values()) == 19
    assert sum(int(r["unidades_educativas"]) for r in after_macro.values()) == 430

    # Canonical Parquet Arrow types preserved across mixed fresh + carried-forward rows
    for ds_id, expected_schema in DATASET_SCHEMAS.items():
        pq_tbl = pq.read_table(tmp_data / "normalized" / f"{ds_id}.parquet")
        assert pq_tbl.schema.equals(expected_schema), f"Schema mutated for {ds_id}: {pq_tbl.schema}"

    # Reconciliation retains non-empty audit sections for all components
    disk_recon = json.loads((tmp_data / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))
    for section in ("gamlp", "geo", "air_quality", "civic_points", "federated", "catalogo_sit", "dataton"):
        assert len(disk_recon[section]) > 0
    assert disk_recon["gamlp"] == before_recon["gamlp"]
    assert disk_recon["civic_points"] == before_recon["civic_points"]
    assert disk_recon["catalogo_sit"] == before_recon["catalogo_sit"]
    assert disk_recon["dataton"] == before_recon["dataton"]
    assert any(item["component"] == "federated:portales-mp" for item in result["reconciliation"]["preserved_from_snapshot"])


def test_only_geo_preserves_overlays_without_false_error_count(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tmp_data = tmp_path / "data"
    shutil.copytree(DATA_DIR, tmp_data)

    with (tmp_data / "normalized" / "territorio_macrodistritos.csv").open("r", encoding="utf-8") as fh:
        before_macro = {r["macrodistrito_codigo"]: r for r in csv.DictReader(fh)}
    with (tmp_data / "normalized" / "calidad_aire_estaciones.csv").open("r", encoding="utf-8") as fh:
        air_stations = list(csv.DictReader(fh))
    with (tmp_data / "normalized" / "calidad_aire_mensual.csv").open("r", encoding="utf-8") as fh:
        air_monthly = list(csv.DictReader(fh))
    air_geojson = json.loads((tmp_data / "geo" / "estaciones_aire.geojson").read_text(encoding="utf-8"))
    infra_geojson = json.loads((tmp_data / "geo" / "infraestructura_lapaz.geojson").read_text(encoding="utf-8"))
    before_recon = json.loads((tmp_data / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))

    geo_bundle = _load_mock_geo_records(tmp_data)
    with (tmp_data / "normalized" / "territorio_distritos.csv").open("r", encoding="utf-8") as fh:
        before_dist = {r["distrito_codigo"]: r for r in csv.DictReader(fh)}

    tele_m = {cm: int(r["estaciones_teleferico"]) for cm, r in before_macro.items()}
    tele_d = {cd: int(r["estaciones_teleferico"]) for cd, r in before_dist.items()}
    just_m = {cm: int(r["oficinas_justicia"]) for cm, r in before_macro.items()}
    just_d = {cd: int(r["oficinas_justicia"]) for cd, r in before_dist.items()}

    monkeypatch.setattr("lapaz_datos.pipeline.extract_territorial_geometries", lambda *a, **kw: geo_bundle)
    monkeypatch.setattr(
        "lapaz_datos.pipeline.extract_air_quality",
        lambda *a, **kw: (air_stations, air_monthly, air_geojson, before_recon["air_quality"]),
    )
    monkeypatch.setattr(
        "lapaz_datos.pipeline.extract_civic_points",
        lambda *a, **kw: (infra_geojson, tele_m, tele_d, just_m, just_d, before_recon["civic_points"]),
    )

    result = run_refresh(
        data_dir=tmp_data,
        polite_delay=0.0,
        keep_snapshot_on_error=True,
        only="geo",
    )

    # Intentional --only geo skip MUST NOT report error count in preserved_from_snapshot
    assert result["reconciliation"]["preserved_from_snapshot"] == []

    with (tmp_data / "normalized" / "territorio_macrodistritos.csv").open("r", encoding="utf-8") as fh:
        after_macro = {r["macrodistrito_codigo"]: r for r in csv.DictReader(fh)}
    for cm, prev in before_macro.items():
        assert after_macro[cm] == prev

    # Prior audit sections for skipped components (gamlp, federated) remain intact
    disk_recon = json.loads((tmp_data / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))
    assert disk_recon["gamlp"] == before_recon["gamlp"]
    assert disk_recon["federated"] == before_recon["federated"]

    # All Parquet schemas remain strictly canonical
    for ds_id, expected_schema in DATASET_SCHEMAS.items():
        pq_tbl = pq.read_table(tmp_data / "normalized" / f"{ds_id}.parquet")
        assert pq_tbl.schema.equals(expected_schema)


def test_spatial_index_cross_macro_sliver_guard_el_alto_nan_and_large_snap() -> None:
    # Construct two adjacent macrodistritos (1 and 7) with a 2016 district from macro 7
    # overlapping a sliver inside macro 1, reproducing the 2016-vs-2020 boundary sliver bug.
    m1 = MacroRecord(1, "Cotahuma", "Urbano", 100.0, 100.0, 1, box(-68.16, -16.52, -68.14, -16.50))
    m7 = MacroRecord(7, "Centro", "Urbano", 100.0, 100.0, 1, box(-68.14, -16.52, -68.12, -16.50))

    # d3 belongs to macro 1 but leaves a 0.002-deg sliver on its eastern edge
    d3 = DistritoRecord(3, "Distrito 3", 1, "Cotahuma", "Cotahuma", "Urbano", 90.0, box(-68.16, -16.52, -68.142, -16.50))
    # d1 belongs to macro 7 and encroaches 0.002 deg into macro 1's eastern sliver
    d1 = DistritoRecord(1, "Distrito 1", 7, "Centro", "Centro", "Urbano", 110.0, box(-68.142, -16.52, -68.12, -16.50))

    idx = LaPazSpatialIndex([m1, m7], [d3, d1])

    # Point inside macro 1's eastern sliver (covered by d1 from macro 7, NOT d3 from macro 1)
    sliver_match = idx.locate(-68.141, -16.51)
    assert sliver_match is not None
    assert sliver_match.macrodistrito_codigo == "1"
    assert sliver_match.distrito_codigo == "3", "Must never return a cross-macro district"

    # Boundary covers() check
    edge_match = idx.locate(-68.16, -16.52)
    assert edge_match is not None
    assert edge_match.macrodistrito_codigo == "1"
    assert edge_match.distrito_codigo == "3"

    # Non-finite coordinates and El Alto outside bbox cleanly return None
    assert idx.locate(float("nan"), -16.51) is None
    assert idx.locate(-68.15, float("inf")) is None
    assert idx.locate(-68.192, -16.513) is None

    # Large snap radius beyond legacy 0.02 deg (~2.1 km) must succeed via dynamic bbox pad
    far_lon, far_lat = -68.25, -16.51  # ~9.6 km west of m1
    assert idx.locate(far_lon, far_lat, max_snap_meters=0.0) is None
    snapped = idx.locate(far_lon, far_lat, max_snap_meters=15_000.0)
    assert snapped is not None
    assert snapped.snapped is True
    assert snapped.macrodistrito_codigo == "1"
    assert snapped.distrito_codigo == "3"
    assert 5_000.0 < snapped.snap_distance_m <= 15_000.0


def test_geodesic_area_and_build_topojson_and_wfs_geoparquet_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    import io

    from shapely import wkb
    from shapely.geometry import MultiPolygon, Polygon, mapping

    from lapaz_datos import geo as geo_mod
    from lapaz_datos.geo import build_topojson, compute_geodesic_area_ha

    outer = Polygon([(-68.15, -16.52), (-68.13, -16.52), (-68.13, -16.50), (-68.15, -16.50), (-68.15, -16.52)])
    hole = Polygon([(-68.145, -16.515), (-68.135, -16.515), (-68.135, -16.505), (-68.145, -16.505), (-68.145, -16.515)])
    donut = Polygon(outer.exterior.coords, [hole.exterior.coords])

    area_outer = compute_geodesic_area_ha(outer)
    area_hole = compute_geodesic_area_ha(hole)
    area_donut = compute_geodesic_area_ha(donut)
    assert area_donut == pytest.approx(area_outer - area_hole, abs=0.05)

    shifted = Polygon([(-68.12, -16.52), (-68.10, -16.52), (-68.10, -16.50), (-68.12, -16.50), (-68.12, -16.52)])
    mp = MultiPolygon([outer, shifted])
    assert compute_geodesic_area_ha(mp) == pytest.approx(2.0 * area_outer, abs=0.1)

    # build_topojson produces valid D3 CW_CCW TopoJSON with exact object_name
    topo_str = build_topojson(
        [{"type": "Feature", "properties": {"cod_macro": 1, "nombre": "Test"}, "geometry": mapping(outer)}],
        object_name="macrodistritos",
    )
    topo = json.loads(topo_str)
    assert "macrodistritos" in topo["objects"]
    assert len(topo["objects"]["macrodistritos"]["geometries"]) == 1
    arcs = _decode_topojson_arcs(topo)
    ext_ring = topo["objects"]["macrodistritos"]["geometries"][0]["arcs"][0]
    assert _ring_signed_area(ext_ring, arcs) < 0

    # WFS failure (HTTP 500 / HTML / wrong count) falls back cleanly to Archive.org GeoParquet
    pq_table = pa.table(
        {
            "cod_macro": [1, 2],
            "geometry": [wkb.dumps(outer), wkb.dumps(shifted)],
        }
    )
    buf = io.BytesIO()
    pq.write_table(pq_table, buf)
    pq_bytes = buf.getvalue()

    for bad_wfs_behavior in ("http_500", "html_body", "wrong_count"):
        def _fake_get(url: str, **kwargs) -> bytes:
            if "wfs" in url:
                if bad_wfs_behavior == "http_500":
                    raise httpx.ConnectError("WFS down")
                if bad_wfs_behavior == "html_body":
                    return b"<html><body>502 Bad Gateway</body></html>"
                return json.dumps({"type": "FeatureCollection", "features": []}).encode("utf-8")
            return pq_bytes

        monkeypatch.setattr(geo_mod, "_get_bytes_with_retries", _fake_get)
        parsed, src = geo_mod._load_layer_wfs_or_geoparquet(
            "https://example.test/wfs", "https://example.test/archive.parquet", expected_count=2
        )
        assert src == "archive_geoparquet"
        assert len(parsed) == 2
        assert parsed[0][0]["cod_macro"] == 1


def test_federated_parsing_edge_cases_dpa_safe_float_and_zero_qty(monkeypatch: pytest.MonkeyPatch) -> None:
    from lapaz_datos.federated import _safe_float, extract_obs_organo_judicial

    assert pad_dpa_code("20101.0") == ("020101", True)
    assert pad_dpa_code("20101.00") == ("020101", True)
    assert pad_dpa_code("20101.000") == ("020101", True)
    assert pad_dpa_code("020101.00") == ("020101", False)

    assert _safe_float("1,234.56") == 1234.56
    assert _safe_float("1,234,567.89") == 1234567.89
    assert _safe_float("1,234") == 1234.0
    assert _safe_float("1.234,56") == 1234.56
    assert _safe_float("42,5") == 42.5
    assert _safe_float("0") == 0.0
    assert _safe_float("NaN") is None
    assert _safe_float(True) is None

    # extract_obs_organo_judicial must preserve explicit 0 / 0.0 instead of defaulting to 1.0
    fem_csv = "codigo_ine_municipio,anio,cantidad\n20101,2024,0\n20101,2025,0.0\n20101,2026,\n"
    dir_csv = "codigo_ine_municipio,institucion\n"
    ley_csv = "departamento,anio,delito,cantidad\n"

    def _fake_fetch(url: str, **kwargs) -> bytes:
        if "feminicidios" in url:
            return fem_csv.encode("utf-8")
        if "directorio" in url:
            return dir_csv.encode("utf-8")
        return ley_csv.encode("utf-8")

    monkeypatch.setattr(federated_mod, "_fetch_bytes", _fake_fetch)
    m = MacroRecord(1, "Centro", "Urbano", 100.0, 100.0, 1, box(-68.15, -16.52, -68.12, -16.50))
    d = DistritoRecord(1, "Distrito 1", 1, "Centro", "Centro", "Urbano", 100.0, box(-68.15, -16.52, -68.12, -16.50))
    res = extract_obs_organo_judicial(LaPazSpatialIndex([m], [d]), polite_delay=0.0)
    by_yr = {r["anio"]: r["valor"] for r in res.rows if "feminicidio" in r["indicador"].lower()}
    assert by_yr[2024] == 0
    assert by_yr[2025] == 0
    assert by_yr[2026] == 1


def test_write_csv_and_parquet_owasp_formula_neutralization(tmp_path: Path) -> None:
    from lapaz_datos.pipeline import _sanitize_csv_text, write_csv_and_parquet

    assert _sanitize_csv_text("=CMD|' /C calc'!A0").startswith("'")
    assert _sanitize_csv_text("+1+1").startswith("'")
    assert _sanitize_csv_text("@SUM(1+1)").startswith("'")
    assert _sanitize_csv_text("-2+3+cmd|' /C calc'!A0").startswith("'")
    assert _sanitize_csv_text("\t=1+1").startswith("'")
    assert _sanitize_csv_text("\r=1+1").startswith("'")
    assert "\r" not in _sanitize_csv_text("\r=1+1")
    # Valid negative numbers and missing dashes are preserved untouched
    assert _sanitize_csv_text("-16.5") == "-16.5"
    assert _sanitize_csv_text("-355.128") == "-355.128"
    assert _sanitize_csv_text("-42,5") == "-42,5"
    assert _sanitize_csv_text("-") == "-"
    assert _sanitize_csv_text("--") == "--"

    csv_p = tmp_path / "fuentes_catalogo.csv"
    pq_p = tmp_path / "fuentes_catalogo.parquet"
    cols = [f.name for f in DATASET_SCHEMAS["fuentes_catalogo"]]
    rows = [
        {
            "fuente_id": "test-src",
            "nombre": "=CMD|' /C calc'!A0",
            "repositorio": "+1+1",
            "tema": "@SUM(1+1)",
            "estado": "ingestado",
            "nivel_territorial": "municipal",
            "registros_lapaz": 5,
            "cobertura_temporal": "-42,5",
            "motivo_catalogo": "-2+3+cmd|' /C calc'!A0",
            "url_externa": "\t=1+1",
        }
    ]
    write_csv_and_parquet(rows, cols, csv_p, pq_p)
    raw = csv_p.read_bytes()
    assert b"\r" not in raw
    with csv_p.open("r", encoding="utf-8", newline="") as fh:
        written = list(csv.DictReader(fh))
    assert written[0]["nombre"] == "'=CMD|' /C calc'!A0"
    assert written[0]["repositorio"] == "'+1+1"
    assert written[0]["tema"] == "'@SUM(1+1)"
    assert written[0]["motivo_catalogo"] == "'-2+3+cmd|' /C calc'!A0"
    assert written[0]["url_externa"] == "'\t=1+1"
    assert written[0]["cobertura_temporal"] == "-42,5"


def test_pipeline_preserves_degraded_catalog_validates_geojson_and_stable_generated_at(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from lapaz_datos.pipeline import _validate_staged_outputs

    tmp_data = tmp_path / "data"
    shutil.copytree(DATA_DIR, tmp_data)

    # 1. Previously degraded federated source (`sismos` set to `solo_catalogo`) must survive `--only gamlp`
    cat_path = tmp_data / "normalized" / "fuentes_catalogo.csv"
    with cat_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fnames = list(reader.fieldnames or [])
        cat_rows = list(reader)
    for r in cat_rows:
        if r["fuente_id"] == "sismos":
            r["estado"] = "solo_catalogo"
    with cat_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(cat_rows)

    def _boom(*args, **kwargs):
        raise httpx.ConnectError("Simulated outage")

    monkeypatch.setattr("lapaz_datos.pipeline.extract_gamlp", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_territorial_geometries", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_all_federated", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_catalogo_sit", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_dataton", _boom)

    run_refresh(data_dir=tmp_data, polite_delay=0.0, keep_snapshot_on_error=True, only="gamlp")
    with cat_path.open("r", encoding="utf-8", newline="") as fh:
        after_cat = list(csv.DictReader(fh))
    assert len(after_cat) == len(cat_rows)
    assert any(r["fuente_id"] == "sismos" for r in after_cat)

    # 2. Full outage under only="all" records air_quality + civic_points + federated + catalogo_sit + dataton AND keeps generated_at stable
    before_manifest = json.loads((tmp_data / "manifest.json").read_text(encoding="utf-8"))
    res_outage = run_refresh(data_dir=tmp_data, polite_delay=0.0, keep_snapshot_on_error=True, only="all")
    preserved_comps = {item["component"] for item in res_outage["reconciliation"]["preserved_from_snapshot"]}
    assert {
        "gamlp",
        "geo_vectors",
        "air_quality",
        "civic_points",
        "federated",
        "catalogo_sit",
        "dataton",
    }.issubset(preserved_comps)
    assert res_outage["manifest"]["generated_at"] == before_manifest["generated_at"]
    assert res_outage["reconciliation"]["generated_at"] == before_manifest["generated_at"]

    # 3. _validate_staged_outputs rejects invalid/empty GeoJSON files (including unidades_educativas.geojson)
    bad_stage = tmp_path / "bad_stage"
    shutil.copytree(DATA_DIR / "normalized", bad_stage / "normalized")
    shutil.copytree(DATA_DIR / "geo", bad_stage / "geo")
    (bad_stage / "geo" / "unidades_educativas.geojson").write_text(
        '{"type":"FeatureCollection","features":[]}\n', encoding="utf-8"
    )
    with pytest.raises(ValueError, match="unidades_educativas.geojson"):
        _validate_staged_outputs(bad_stage)
    (bad_stage / "geo" / "estaciones_aire.geojson").write_text('{"type":"FeatureCollection","features":[]}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="estaciones_aire.geojson"):
        _validate_staged_outputs(bad_stage)
    (bad_stage / "geo" / "estaciones_aire.geojson").unlink()
    with pytest.raises(ValueError, match="Missing staged GeoJSON"):
        _validate_staged_outputs(bad_stage)


def test_cli_refresh_cmd_fail_closed_recovery_and_empty_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from click.testing import CliRunner

    from lapaz_datos.cli import main as cli_main

    runner = CliRunner()
    tmp_data = tmp_path / "data"
    shutil.copytree(DATA_DIR, tmp_data)
    before_manifest_bytes = (tmp_data / "manifest.json").read_bytes()

    def _boom(*args, **kwargs):
        raise httpx.ConnectError("Simulated upstream outage")

    monkeypatch.setattr("lapaz_datos.pipeline.extract_gamlp", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_territorial_geometries", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_all_federated", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_catalogo_sit", _boom)
    monkeypatch.setattr("lapaz_datos.pipeline.extract_dataton", _boom)

    # 1. Default fail-closed: exits 1 cleanly without traceback, preserves manifest, no leftover .staging-*
    res_fail = runner.invoke(cli_main, ["refresh", "--data-dir", str(tmp_data), "--polite-delay", "0"])
    assert res_fail.exit_code == 1
    assert "Error durante la actualización:" in res_fail.output
    assert "Traceback" not in res_fail.output
    assert (tmp_data / "manifest.json").read_bytes() == before_manifest_bytes
    assert list(tmp_data.glob(".staging-*")) == []

    # 2. --keep-snapshot-on-error recovers cleanly and preserves generated_at
    res_keep = runner.invoke(
        cli_main,
        ["refresh", "--data-dir", str(tmp_data), "--polite-delay", "0", "--keep-snapshot-on-error"],
    )
    assert res_keep.exit_code == 0, res_keep.output
    assert (tmp_data / "manifest.json").read_bytes() == before_manifest_bytes
    assert list(tmp_data.glob(".staging-*")) == []

    # 3. Empty data_dir fails cleanly without leftover .staging-*
    empty_dir = tmp_path / "empty_data"
    empty_dir.mkdir()
    res_empty = runner.invoke(
        cli_main,
        ["refresh", "--data-dir", str(empty_dir), "--polite-delay", "0", "--keep-snapshot-on-error"],
    )
    assert res_empty.exit_code == 1
    assert "Error durante la actualización:" in res_empty.output
    assert "Traceback" not in res_empty.output
    assert list(empty_dir.glob(".staging-*")) == []


def test_safe_float_preserves_three_decimal_floats_and_zero_comma_decimals() -> None:
    from lapaz_datos.federated import _safe_float

    # Single-dot 3-decimal coordinates & metrics must NEVER be multiplied by 1,000x
    assert _safe_float("-68.133") == pytest.approx(-68.133)
    assert _safe_float("-16.495") == pytest.approx(-16.495)
    assert _safe_float("-16.500") == pytest.approx(-16.5)
    assert _safe_float("0.125") == pytest.approx(0.125)
    assert _safe_float("0,125") == pytest.approx(0.125)
    assert _safe_float("-0,125") == pytest.approx(-0.125)
    assert _safe_float("4.200") == pytest.approx(4.2)
    assert _safe_float("12.345") == pytest.approx(12.345)
    assert _safe_float("1.234") == pytest.approx(1.234)
    assert _safe_float("100.000") == pytest.approx(100.0)

    # Unambiguous Spanish & US thousands separators continue parsing accurately
    assert _safe_float("1.234,56") == pytest.approx(1234.56)
    assert _safe_float("1.234.567,89") == pytest.approx(1234567.89)
    assert _safe_float("1.234.567") == pytest.approx(1234567.0)
    assert _safe_float("1,234.56") == pytest.approx(1234.56)
    assert _safe_float("1,234,567.89") == pytest.approx(1234567.89)
    assert _safe_float("1,234") == pytest.approx(1234.0)
    assert _safe_float("12,5") == pytest.approx(12.5)

    # Non-finite floats & strings cleanly return None
    assert _safe_float("NaN") is None
    assert _safe_float("inf") is None
    assert _safe_float("-inf") is None
    assert _safe_float(float("nan")) is None
    assert _safe_float(float("inf")) is None
    assert _safe_float(float("-inf")) is None


def test_pipeline_sanitization_control_chars_non_finite_floats_and_schemaless_parity(tmp_path: Path) -> None:
    from lapaz_datos.build_odkn import _write_csv as odkn_write_csv
    from lapaz_datos.pipeline import _coerce_float, _sanitize_csv_text, write_csv_and_parquet

    # 1. Leading control chars (\n, \x0b, \x0c) and leading '+' are neutralized
    assert _sanitize_csv_text("\n=1+1") == "'\n=1+1"
    assert _sanitize_csv_text("\x0b=1+1") == "'\x0b=1+1"
    assert _sanitize_csv_text("\x0c=1+1") == "'\x0c=1+1"
    assert _sanitize_csv_text("+123.4") == "'+123.4"
    assert _sanitize_csv_text("+1+1") == "'+1+1"
    assert _sanitize_csv_text("-16.5\n=1+1").startswith("'")
    assert _sanitize_csv_text("-16.5\n").startswith("'")
    # Plain negative numbers & missing dashes remain untouched
    assert _sanitize_csv_text("-355.128") == "-355.128"
    assert _sanitize_csv_text("-42,5") == "-42,5"
    assert _sanitize_csv_text("-") == "-"
    assert _sanitize_csv_text("--") == "--"

    # 2. _coerce_float rejects non-finite floats (NaN, Inf, -Inf)
    assert _coerce_float(float("nan")) is None
    assert _coerce_float(float("inf")) is None
    assert _coerce_float(float("-inf")) is None
    assert _coerce_float("NaN") is None
    assert _coerce_float("inf") is None
    assert _coerce_float("-inf") is None
    assert _coerce_float("+123.4") == pytest.approx(123.4)

    # 3. Typed float64 schema: NaN/Inf emit empty string in CSV & null in Parquet; '+123.4' strips leading '+'
    typed_schema = pa.schema([("label", pa.string()), ("val", pa.float64())])
    typed_csv = tmp_path / "typed_test.csv"
    typed_pq = tmp_path / "typed_test.parquet"
    write_csv_and_parquet(
        [
            {"label": "\n=1+1", "val": float("nan")},
            {"label": "\x0b=1+1", "val": float("inf")},
            {"label": "\x0c=1+1", "val": "-inf"},
            {"label": "+123.4", "val": "+123.4"},
            {"label": "-355.128", "val": -355.128},
        ],
        ["label", "val"],
        typed_csv,
        typed_pq,
        schema=typed_schema,
    )
    with typed_csv.open("r", encoding="utf-8", newline="") as fh:
        typed_csv_rows = list(csv.DictReader(fh))
    typed_pq_rows = pq.read_table(typed_pq).to_pylist()
    assert [r["val"] for r in typed_csv_rows] == ["", "", "", "123.4", "-355.128"]
    assert typed_pq_rows[0]["val"] is None
    assert typed_pq_rows[1]["val"] is None
    assert typed_pq_rows[2]["val"] is None
    assert typed_pq_rows[3]["val"] == pytest.approx(123.4)
    assert typed_pq_rows[4]["val"] == pytest.approx(-355.128)
    assert [r["label"] for r in typed_csv_rows] == [r["label"] for r in typed_pq_rows]
    assert typed_csv_rows[0]["label"] == "'\n=1+1"
    assert typed_csv_rows[1]["label"] == "'\x0b=1+1"
    assert typed_csv_rows[2]["label"] == "'\x0c=1+1"
    assert typed_csv_rows[3]["label"] == "'+123.4"
    assert typed_csv_rows[4]["label"] == "-355.128"

    # 4. Schemaless (schema=None) CSV and Parquet stay 100% consistent for formulas & non-finite floats
    raw_csv = tmp_path / "schemaless_custom.csv"
    raw_pq = tmp_path / "schemaless_custom.parquet"
    write_csv_and_parquet(
        [
            {"txt": "=CMD|' /C calc'!A0", "num": float("nan")},
            {"txt": "\n=1+1", "num": float("inf")},
            {"txt": "+123.4", "num": 42.5},
            {"txt": "-42,5", "num": -16.5},
        ],
        ["txt", "num"],
        raw_csv,
        raw_pq,
        schema=None,
    )
    with raw_csv.open("r", encoding="utf-8", newline="") as fh:
        raw_csv_rows = list(csv.DictReader(fh))
    raw_pq_rows = pq.read_table(raw_pq).to_pylist()
    assert [r["txt"] for r in raw_csv_rows] == ["'=CMD|' /C calc'!A0", "'\n=1+1", "'+123.4", "-42,5"]
    assert [r["txt"] for r in raw_pq_rows] == [r["txt"] for r in raw_csv_rows]
    assert [r["num"] for r in raw_csv_rows] == ["", "", "42.5", "-16.5"]
    assert raw_pq_rows[0]["num"] is None
    assert raw_pq_rows[1]["num"] is None
    assert raw_pq_rows[2]["num"] == pytest.approx(42.5)
    assert raw_pq_rows[3]["num"] == pytest.approx(-16.5)

    # 5. build_odkn._write_csv mirrors identical sanitization & non-finite float behavior
    odkn_csv = tmp_path / "odkn_mirror.csv"
    odkn_write_csv(
        odkn_csv,
        ["txt", "num"],
        [
            {"txt": "\n=1+1", "num": float("nan")},
            {"txt": "\x0b=1+1", "num": float("inf")},
            {"txt": "\x0c=1+1", "num": -16.5},
            {"txt": "+123.4", "num": 12.5},
        ],
    )
    with odkn_csv.open("r", encoding="utf-8", newline="") as fh:
        odkn_rows = list(csv.DictReader(fh))
    assert odkn_rows == [
        {"txt": "'\n=1+1", "num": ""},
        {"txt": "'\x0b=1+1", "num": ""},
        {"txt": "'\x0c=1+1", "num": "-16.5"},
        {"txt": "'+123.4", "num": "12.5"},
    ]


def test_unidades_educativas_geojson_and_territorio_education_parity() -> None:
    gj_path = DATA_DIR / "geo" / "unidades_educativas.geojson"
    raw = gj_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw
    gj = json.loads(raw.decode("utf-8"))
    assert gj["type"] == "FeatureCollection"
    feats = gj["features"]
    assert len(feats) > 0

    pii_col_re = re.compile(
        r"correo|e-?mail|tel[eé]f|celular|whatsapp|apellido|c[eé]dula|\bci\b|"
        r"docente|director|nacimiento|proponente|contacto|encargado",
        re.I,
    )
    for f in feats:
        assert f["geometry"]["type"] == "Point"
        lon, lat = f["geometry"]["coordinates"]
        assert -68.35 <= lon <= -67.80
        assert -16.75 <= lat <= -15.90
        assert round(lon, 5) == lon
        assert round(lat, 5) == lat
        for key in f["properties"]:
            assert not pii_col_re.search(key), f"PII key leaked in GeoJSON: {key}"

    with (DATA_DIR / "normalized" / "territorio_macrodistritos.csv").open("r", encoding="utf-8", newline="") as fh:
        macro_rows = list(csv.DictReader(fh))
    with (DATA_DIR / "normalized" / "territorio_distritos.csv").open("r", encoding="utf-8", newline="") as fh:
        dist_rows = list(csv.DictReader(fh))
    with (DATA_DIR / "normalized" / "dataton_educacion_urbana.csv").open("r", encoding="utf-8", newline="") as fh:
        edu_rows = list(csv.DictReader(fh))

    active_edu = [
        r
        for r in edu_rows
        if "CERRADO" not in (r["tipo_centro"] or "").upper()
        and "LIMITE" not in (r["tipo_centro"] or "").upper()
    ]
    assert sum(int(r["unidades_educativas"]) for r in macro_rows) == sum(
        1 for r in active_edu if r["macrodistrito_codigo"]
    )
    assert sum(int(r["estudiantes_2024"]) for r in macro_rows) == sum(
        int(r["total_estudiantes"]) for r in active_edu if r["macrodistrito_codigo"] and r["total_estudiantes"]
    )
    assert sum(int(r["unidades_educativas"]) for r in dist_rows) == sum(
        1 for r in active_edu if r["distrito_codigo"]
    )
    assert sum(int(r["estudiantes_2024"]) for r in dist_rows) == sum(
        int(r["total_estudiantes"]) for r in active_edu if r["distrito_codigo"] and r["total_estudiantes"]
    )


def test_coerce_bool_and_reconciliation_extended_sections() -> None:
    assert _coerce_bool(True) is True
    assert _coerce_bool(False) is False
    assert _coerce_bool("True") is True
    assert _coerce_bool("False") is False
    assert _coerce_bool("true") is True
    assert _coerce_bool("false") is False
    assert _coerce_bool("1") is True
    assert _coerce_bool("0") is False
    assert _coerce_bool("") is None
    assert _coerce_bool(None) is None
    with pytest.raises(ValueError):
        _coerce_bool("maybe")

    recon = json.loads((DATA_DIR / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))
    cat_recon = recon["catalogo_sit"]
    assert cat_recon["indice_rows_total"] == 618
    assert cat_recon["observaciones_rows_total"] == 66671
    assert cat_recon["crosswalk_pairs_total"] == 57
    assert cat_recon["dedup_winner_counts"]["sit"] == 40
    assert cat_recon["dedup_winner_counts"]["anuario"] == 17

    dt_recon = recon["dataton"]
    assert set(dt_recon["desafios"].keys()) == {"D1", "D2", "D3", "D4", "D5"}
    assert dt_recon["all_readiness_levels_le_5"] is True
    assert dt_recon["readiness_max_nivel"] <= 5
    assert dt_recon["pii_check"]["total_hits"] == 0
    assert dt_recon["metas_summary"]["total"] == 94
    assert dt_recon["d5_geocoding"]["schools_geojson_features"] > 0


def test_cli_only_dataton_idempotent_and_uses_catalogo_sit(tmp_path: Path) -> None:
    local_dataton = Path(
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
        "d479d72f-01c8-4dce-8cc4-077e135bf7b0/scratch/dataton-lapaz"
    )
    if not local_dataton.is_dir():
        pytest.skip("Local scratch dataton-lapaz clone unavailable")

    from click.testing import CliRunner

    from lapaz_datos.cli import main as cli_main

    tmp_data = tmp_path / "data"
    shutil.copytree(DATA_DIR, tmp_data)
    before_fed = (tmp_data / "normalized" / "federado_indicadores.csv").read_bytes()
    before_cat = (tmp_data / "normalized" / "fuentes_catalogo.csv").read_bytes()
    before_manifest = (tmp_data / "manifest.json").read_bytes()

    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "refresh",
            "--data-dir",
            str(tmp_data),
            "--only",
            "dataton",
            "--dataton-repo",
            str(local_dataton),
            "--keep-snapshot-on-error",
        ],
    )
    assert res.exit_code == 0, res.output
    assert (tmp_data / "normalized" / "federado_indicadores.csv").read_bytes() == before_fed
    assert (tmp_data / "normalized" / "fuentes_catalogo.csv").read_bytes() == before_cat
    assert (tmp_data / "manifest.json").read_bytes() == before_manifest

    with (tmp_data / "normalized" / "dataton_metas_u4ssc.csv").open("r", encoding="utf-8", newline="") as fh:
        metas = list(csv.DictReader(fh))
    assert any("paquete=sit" in m["enlace_parametro"] for m in metas)
