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
import pyarrow.parquet as pq
import pytest

from lapaz_datos.federated import pad_dpa_code
from lapaz_datos.geo import classify_ica
from lapaz_datos.pipeline import run_refresh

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

    # inmobiliaria-bo price_per_m2 rows strictly denominated in USD/m²
    inmo_m2 = [r for r in fed_rows if r["fuente_id"] == "inmobiliaria-bo" and "m²" in r["indicador"]]
    assert len(inmo_m2) > 0
    assert all(r["unidad"] == "USD/m²" for r in inmo_m2)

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


def test_keep_snapshot_on_error_preserves_prior_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tmp_data = tmp_path / "data"
    shutil.copytree(DATA_DIR, tmp_data)

    before_manifest = json.loads((tmp_data / "manifest.json").read_text(encoding="utf-8"))
    before_hashes = {f["id"]: f["sha256"] for f in before_manifest["files"]}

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

    preserved = result["reconciliation"]["preserved_from_snapshot"]
    preserved_components = {item["component"] for item in preserved}
    assert "gamlp" in preserved_components
    assert "geo_vectors" in preserved_components
