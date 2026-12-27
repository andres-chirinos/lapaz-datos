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
from lapaz_datos.pipeline import DATASET_SCHEMAS, run_refresh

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

    # Catalog has all 32 sources; solo_catalogo has 0 records & 0 rows in federado_indicadores
    assert len(cat_rows) == 32
    fed_ids = {r["fuente_id"] for r in fed_rows}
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
    assert len(manifest["files"]) == 8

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

    result = run_refresh(
        data_dir=tmp_data,
        polite_delay=0.0,
        keep_snapshot_on_error=True,
        only="all",
    )

    after_hashes = {f["id"]: f["sha256"] for f in result["manifest"]["files"]}
    for ds_id in ("gamlp_catalogo", "gamlp_observaciones", "territorio_macrodistritos", "territorio_distritos", "federado_indicadores"):
        assert after_hashes[ds_id] == before_hashes[ds_id]

    # Parquet Arrow schemas must never degrade to string on carry-forward
    for ds_id, expected_schema in DATASET_SCHEMAS.items():
        pq_tbl = pq.read_table(tmp_data / "normalized" / f"{ds_id}.parquet")
        assert pq_tbl.schema.equals(expected_schema), f"Schema mutated for {ds_id}: {pq_tbl.schema}"
    fuentes_pq = pq.read_table(tmp_data / "normalized" / "fuentes_catalogo.parquet")
    assert fuentes_pq.schema.field("registros_lapaz").type == pa.int64()

    # Reconciliation audit sections must be preserved (never wiped to {})
    disk_recon = json.loads((tmp_data / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))
    for section in ("gamlp", "geo", "air_quality", "civic_points", "federated"):
        assert disk_recon[section] == before_recon[section]
        assert len(disk_recon[section]) > 0

    preserved = result["reconciliation"]["preserved_from_snapshot"]
    preserved_components = {item["component"] for item in preserved}
    assert "gamlp" in preserved_components
    assert "geo_vectors" in preserved_components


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
        ):
            assert after_dist[cd][col] == prev[col], f"Distrito {cd} col {col}: {after_dist[cd][col]} != {prev[col]}"

    assert sum(int(r["robos_2025"]) for r in after_macro.values()) == 3395
    assert sum(int(r["oficinas_justicia"]) for r in after_macro.values()) == 10
    assert sum(int(r["estaciones_teleferico"]) for r in after_macro.values()) == 19

    # Canonical Parquet Arrow types preserved across mixed fresh + carried-forward rows
    for ds_id, expected_schema in DATASET_SCHEMAS.items():
        pq_tbl = pq.read_table(tmp_data / "normalized" / f"{ds_id}.parquet")
        assert pq_tbl.schema.equals(expected_schema), f"Schema mutated for {ds_id}: {pq_tbl.schema}"

    # Reconciliation retains non-empty audit sections for all components
    disk_recon = json.loads((tmp_data / "processed" / "reconciliation_report.json").read_text(encoding="utf-8"))
    for section in ("gamlp", "geo", "air_quality", "civic_points", "federated"):
        assert len(disk_recon[section]) > 0
    assert disk_recon["gamlp"] == before_recon["gamlp"]
    assert disk_recon["civic_points"] == before_recon["civic_points"]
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
