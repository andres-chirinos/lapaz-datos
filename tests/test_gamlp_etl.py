"""Unit and snapshot integrity tests for GAMLP 60-series ETL (`src/lapaz_datos/gamlp.py`)."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from lapaz_datos.gamlp import (
    FUENTES_INSTITUCIONALES,
    _RAW_FUENTE_VARIANTS,
    decode_gamlp_bytes,
    normalize_fuente,
    parse_series_csv,
    parse_spanish_number,
    parse_year,
    resolve_catalog_editions,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"


def _empty_recon() -> dict:
    return {
        "encoding_counts": {"utf-8": 0, "utf-8-bom": 0, "cp1252": 0},
        "cp1252_files": [],
        "macrodistrito_distrito_mismatches_repaired": [],
        "header_and_unit_overrides": [],
        "cell_typos_repaired": [],
        "year_typos_repaired": [],
        "subtotal_rows_deduplicated": [],
        "missing_year_gaps": [],
        "residual_macrodistrito_rows": {},
        "missing_value_tokens_nullified": {"total": 0, "by_token": {}},
        "raw_rows_read": 0,
        "tidy_rows_emitted": 0,
    }


def test_decode_bytes_utf8_bom_and_cp1252() -> None:
    utf8_bom = "\ufeffAÑO;POBLACIÓN\n2024;100\n".encode("utf-8")
    text_bom, enc_bom = decode_gamlp_bytes(utf8_bom)
    assert enc_bom == "utf-8-bom"
    assert text_bom.startswith("AÑO;")

    utf8_plain = "AÑO;POBLACIÓN\n2024;100\n".encode("utf-8")
    text_plain, enc_plain = decode_gamlp_bytes(utf8_plain)
    assert enc_plain == "utf-8"
    assert "POBLACIÓN" in text_plain

    cp1252_bytes = "AÑO;ESTACIÓN;µg/m3\n2022;Cota Cota;45,2\n".encode("cp1252")
    text_cp, enc_cp = decode_gamlp_bytes(cp1252_bytes)
    assert enc_cp == "cp1252"
    assert "ESTACIÓN" in text_cp
    assert "µg/m3" in text_cp


@pytest.mark.parametrize(
    ("raw", "expected_val", "expected_status"),
    [
        ("1.398.236", 1398236.0, "ok"),
        ("1.234", 1234.0, "ok"),
        ("1.234.567,89%", 1234567.89, "ok"),
        ("1234.567", 1234567.0, "ok"),
        ("532,9", 532.9, "ok"),
        ("-42,5", -42.5, "ok"),
        ("76,90%", 76.9, "ok"),
        ("-355.128", -355128.0, "ok"),
        ("-12.345,67", -12345.67, "ok"),
        ("0", 0.0, "ok"),
        ("0.123", 0.123, "dot_decimal_fallback"),
        ("-0.500", -0.5, "dot_decimal_fallback"),
        ("0.1234", 0.1234, "dot_decimal_fallback"),
        ("12.34", 12.34, "dot_decimal_fallback"),
        ("", None, "missing"),
        ("n.d.", None, "missing"),
        ("n.d", None, "missing"),
        ("n.a.", None, "missing"),
        ("n.a", None, "missing"),
        ("n.r.", None, "missing"),
        ("n.r", None, "missing"),
        ("-", None, "missing"),
    ],
)
def test_parse_spanish_number(raw: str, expected_val: float | None, expected_status: str) -> None:
    val, status = parse_spanish_number(raw)
    assert status == expected_status
    assert val == expected_val


@pytest.mark.parametrize("bad_raw", ["12.34.56", "abc", "12,34,56", "NaN", "inf"])
def test_parse_spanish_number_rejects_malformed(bad_raw: str) -> None:
    with pytest.raises(ValueError):
        parse_spanish_number(bad_raw)


def test_parse_year_annotations_and_20101_typo() -> None:
    assert parse_year("2025 (pry)") == (2025, "proyectado", False)
    assert parse_year("2024 (pry)") == (2024, "proyectado", False)
    assert parse_year("2022 (p)") == (2022, "provisional", False)
    assert parse_year("2023 (1)") == (2023, "nota_1", False)
    assert parse_year("2018") == (2018, "observado", False)
    assert parse_year("20101") == (2010, "observado", True)


def test_fuente_normalization_all_46_variants_and_fallback() -> None:
    assert len(_RAW_FUENTE_VARIANTS) == 46
    for raw_variant, expected_code, _ in _RAW_FUENTE_VARIANTS:
        code, nombre, mode = normalize_fuente(raw_variant)
        assert code == expected_code
        assert mode in {"exact_anr2", "exact_anr34"}
        for part in code.split("+"):
            assert part in FUENTES_INSTITUCIONALES
        assert nombre

    # Regex fallback for unseen future organigram variant
    fb_code, fb_nombre, fb_mode = normalize_fuente(
        "Secretaría Municipal de Resiliencia y Gestión de Vulnerabilidades - Nueva Unidad 2027"
    )
    assert fb_code == "GAMLP-SMGIR"
    assert fb_mode == "regex_fallback"
    assert "Gestión Integral de Riesgos" in fb_nombre


def test_edition_resolution_4_to_3_to_2() -> None:
    sample_records = [
        {"dab_id": 4, "dab_anr_id": 2, "dab_estado": "A", "dab_nombre_archivo": "1744834843899_2.01.05.csv"},
        {"dab_id": 108, "dab_anr_id": 3, "dab_estado": "A", "dab_nombre_archivo": "1744834843899_2.01.05.csv"},
        {"dab_id": 5, "dab_anr_id": 2, "dab_estado": "A", "dab_nombre_archivo": "2.02.01.csv"},
        {"dab_id": 65, "dab_anr_id": 3, "dab_estado": "A", "dab_nombre_archivo": "2.02.01.csv"},
        {"dab_id": 168, "dab_anr_id": 4, "dab_estado": "A", "dab_nombre_archivo": "1750000000_2.02.01.csv"},
    ]
    resolved, meta = resolve_catalog_editions(sample_records)
    by_code = {r["codigo_tabla"]: r for r in resolved}

    assert by_code["2.01.05.csv"]["dab_id"] == 108
    assert by_code["2.01.05.csv"]["dab_anr_id"] == 3
    assert by_code["2.01.05.csv"]["dab_id_ref_anr2"] == 4

    assert by_code["2.02.01.csv"]["dab_id"] == 168
    assert by_code["2.02.01.csv"]["dab_anr_id"] == 4
    assert by_code["2.02.01.csv"]["dab_id_ref_anr2"] == 5

    assert len(meta["fallback_series"]) == 1
    assert meta["fallback_series"][0]["codigo_tabla"] == "2.01.05.csv"


def test_dab59_reclassification_and_dab53_subtotal_dedup() -> None:
    recon = _empty_recon()
    csv_dab59 = "AÑO;MES;TONELADAS\n2024;Enero;19.500,5\n".encode("utf-8")
    obs59, _ = parse_series_csv("3.01.01.02.08.csv", 160, 4, 4, csv_dab59, recon)
    assert len(obs59) == 1
    assert obs59[0]["categoria_id"] == 9
    assert obs59[0]["valor"] == 19500.5

    csv_dab53 = (
        "AÑO;BIBLIOTECA;PERSONAS\n"
        "2022;Biblioteca Municipal;1.200\n"
        "2022;Total Telecentros Municipales;9.999\n"
    ).encode("utf-8")
    obs53, _ = parse_series_csv("3.04.03.02.14.csv", 53, 2, 7, csv_dab53, recon)
    assert len(obs53) == 1
    assert obs53[0]["categoria_valor"] == "Biblioteca Municipal"
    assert recon["subtotal_rows_deduplicated"][0]["rows_removed"] == 1


def test_dab133_distrito_to_macrodistrito_repair() -> None:
    recon = _empty_recon()
    csv_133 = (
        "AÑO;MACRODISTRITO;DISTRITO;GÉNERO;GREMIALES\n"
        "2024;Mallasa;Distrito 1;Mujer;450\n"
        "2024;Mallasa;Distrito 2;Hombre;120\n"
    ).encode("utf-8")
    obs, _ = parse_series_csv("3.02.02.02.06.csv", 133, 4, 1, csv_133, recon)
    assert len(obs) == 2
    assert all(r["macrodistrito_codigo"] == "7" and r["macrodistrito_nombre"] == "Centro" for r in obs)
    assert obs[0]["distrito_codigo"] == "1"
    assert obs[1]["distrito_codigo"] == "2"
    assert recon["macrodistrito_distrito_mismatches_repaired"][0]["rows_repaired"] == 2


def test_wide_table_melt_2_02_02() -> None:
    recon = _empty_recon()
    csv_wide = (
        'id;ÁREA;DEPARTAMENTO;AÑO;Nº DE PERSONAS (en miles);% DE PERSONAS;'
        '"INGRESO PERCÁPITA DEL HOGAR\n(Bs.)";INCIDENCIA DE POBREZA MODERADA;'
        'INCIDENCIA DE POBREZA EXTREMA;BRECHA DE POBREZA;SEVERIDAD DE POBREZA\n'
        "1;ÁREA URBANA;La Paz;2023;2.100,5;24,6;1.520,3;28,4;8,2;10,1;5,3\n"
    ).encode("utf-8")
    obs, _ = parse_series_csv("2.02.02.csv", 139, 4, 1, csv_wide, recon)
    assert len(obs) == 7
    assert all(r["nivel_territorial"] == "departamental" for r in obs)
    assert all(r["unidad"] != "valor" for r in obs)
    ing = [r for r in obs if "Ingreso per cápita" in r["indicador"]]
    assert len(ing) == 1
    assert ing[0]["valor"] == 1520.3
    assert ing[0]["unidad"] == "Bs"


def test_catastral_guard_and_macro_residuals() -> None:
    recon = _empty_recon()
    csv_cat = "AÑO;DISTRITO CATASTRAL;CERTIFICACIONES\n2024;44;125\n".encode("utf-8")
    obs_cat, _ = parse_series_csv("3.03.01.01.01.csv", 182, 4, 4, csv_cat, recon)
    assert obs_cat[0]["nivel_territorial"] == "distrito_catastral"
    assert obs_cat[0]["distrito_codigo"] == ""
    assert obs_cat[0]["macrodistrito_codigo"] == ""
    assert "44" in obs_cat[0]["unidad_territorial_raw"]

    csv_res = (
        "AÑO;MACRODISTRITO;VALOR\n"
        "2024;Periferica;10\n"
        "2024;Otro;5\n"
        "2024;Varios Macrodistritos;3\n"
        "2024;Sur - Mallasa;2\n"
    ).encode("utf-8")
    obs_res, _ = parse_series_csv("3.01.01.02.10.csv", 149, 4, 9, csv_res, recon)
    assert len(obs_res) == 4
    assert obs_res[0]["macrodistrito_codigo"] == "3"
    assert obs_res[0]["macrodistrito_nombre"] == "Periférica"
    for r in obs_res[1:]:
        assert r["macrodistrito_codigo"] == ""
        assert r["macrodistrito_nombre"] == ""
    assert recon["residual_macrodistrito_rows"]["Otro"] == 1
    assert recon["residual_macrodistrito_rows"]["Sur - Mallasa"] == 1


def test_committed_gamlp_snapshot_invariants() -> None:
    cat_path = DATA_DIR / "normalized" / "gamlp_catalogo.csv"
    obs_path = DATA_DIR / "normalized" / "gamlp_observaciones.csv"
    recon_path = DATA_DIR / "processed" / "reconciliation_report.json"

    with cat_path.open("r", encoding="utf-8", newline="") as fh:
        cat_rows = list(csv.DictReader(fh))
    with obs_path.open("r", encoding="utf-8", newline="") as fh:
        obs_rows = list(csv.DictReader(fh))
    recon = json.loads(recon_path.read_text(encoding="utf-8"))

    assert len(cat_rows) == 60
    assert len({r["serie_id"] for r in cat_rows}) == 60
    assert sum(int(r["filas"]) for r in cat_rows) == len(obs_rows)

    by_code = {r["codigo_tabla"]: r for r in cat_rows}
    assert by_code["3.01.01.02.08.csv"]["categoria_id"] == "9"
    assert by_code["2.02.01.csv"]["dab_anr_id"] == "4"
    assert int(by_code["2.02.01.csv"]["filas"]) == 84
    assert by_code["2.01.05.csv"]["dab_anr_id"] == "3"
    assert by_code["2.01.05.csv"]["unidad"] == "%"

    # Catastral guard on real snapshot
    catastral_obs = [r for r in obs_rows if r["nivel_territorial"] == "distrito_catastral"]
    assert len(catastral_obs) > 0
    assert all(r["distrito_codigo"] == "" and r["macrodistrito_codigo"] == "" for r in catastral_obs)

    # dab_id=133 Centro repair verified on real snapshot
    obs_133 = [r for r in obs_rows if r["codigo_tabla"] == "3.02.02.02.06.csv"]
    assert any(r["macrodistrito_codigo"] == "7" and r["macrodistrito_nombre"] == "Centro" for r in obs_133)

    # Residuals preserved and zero silent drops
    assert recon["gamlp"]["silent_drops"] == 0
    assert recon["gamlp"]["residual_macrodistrito_rows"]


def test_gamlp_observaciones_deterministic_sort_order() -> None:
    obs_path = DATA_DIR / "normalized" / "gamlp_observaciones.csv"
    with obs_path.open("r", encoding="utf-8", newline="") as fh:
        obs_rows = list(csv.DictReader(fh))

    def _sort_key(r: dict[str, str]) -> tuple:
        return (
            r["serie_id"],
            int(r["anio"]),
            r["estado_anio"],
            r["nivel_territorial"],
            r["macrodistrito_codigo"],
            r["distrito_codigo"],
            r["unidad_territorial_raw"],
            r["dimension"],
            r["categoria_valor"],
            r["indicador"],
            r["unidad"],
            r["valor_raw"],
        )

    keys = [_sort_key(r) for r in obs_rows]
    assert keys == sorted(keys), "gamlp_observaciones.csv is not sorted by total deterministic key"
    # Verify any duplicate keys correspond only to strictly identical rows (0 ambiguous order ties)
    by_key: dict[tuple, set[tuple[tuple[str, str], ...]]] = {}
    for row, key in zip(obs_rows, keys):
        by_key.setdefault(key, set()).add(tuple(sorted(row.items())))
    ambiguous = [k for k, distinct_rows in by_key.items() if len(distinct_rows) > 1]
    assert ambiguous == [], f"Ambiguous sort-key tie groups in gamlp_observaciones.csv: {len(ambiguous)}"


def test_decode_mixed_bom_cp1252_and_latin1_fallback() -> None:
    # UTF-8 BOM followed by CP1252 byte 0xD1 (Ñ) must strip BOM cleanly without mojibake
    mixed = b"\xef\xbb\xbfA\xd1O;MACRODISTRITO;VALOR\n2024;Centro;100\n"
    text_cp, enc_cp = decode_gamlp_bytes(mixed)
    assert enc_cp == "cp1252"
    assert text_cp.startswith("AÑO;MACRODISTRITO;VALOR")
    assert "ï»¿" not in text_cp

    # Undefined CP1252 byte 0x81 falls back cleanly to latin-1 without raising
    latin_bytes = b"A\xd1O;VALOR\n2024;\x81\n"
    text_l1, enc_l1 = decode_gamlp_bytes(latin_bytes)
    assert enc_l1 == "latin-1"
    assert text_l1.startswith("AÑO;VALOR")


@pytest.mark.parametrize(
    ("raw", "expected_val", "expected_status"),
    [
        ("(123,4)", -123.4, "ok"),
        ("(1.234,5)", -1234.5, "ok"),
        ("−42,5", -42.5, "ok"),
        ("–42,5", -42.5, "ok"),
        ("—42,5", -42.5, "ok"),
        ("+12,5", 12.5, "ok"),
        ("+12,5%", 12.5, "ok"),
        ("1\xa0234,5", 1234.5, "ok"),
        ("1\xa0234", 1234.0, "ok"),
        ("n/d", None, "missing"),
        ("N/D", None, "missing"),
        ("—", None, "missing"),
        ("–", None, "missing"),
    ],
)
def test_parse_spanish_number_extended_edge_cases(
    raw: str, expected_val: float | None, expected_status: str
) -> None:
    val, status = parse_spanish_number(raw)
    assert status == expected_status
    assert val == expected_val


def test_parse_series_csv_rejects_html_xml_and_malformed_404() -> None:
    html_payload = (
        b"<!DOCTYPE html><html><head><title>502 Proxy Error</title></head>\n"
        b"<body><h1>Bad Gateway</h1>\n<p>Upstream down</p></body></html>\n"
    )
    with pytest.raises(ValueError, match="HTML/XML"):
        parse_series_csv("4.04.csv", 190, 4, 8, html_payload, _empty_recon())
    with pytest.raises(ValueError, match="HTML/XML"):
        parse_series_csv("3.01.01.02.08.csv", 160, 4, 4, html_payload, _empty_recon())

    xml_payload = b'<?xml version="1.0"?><error>Forbidden</error>\n'
    with pytest.raises(ValueError, match="HTML/XML"):
        parse_series_csv("4.04.csv", 190, 4, 8, xml_payload, _empty_recon())

    # 4.04.csv without macrodistrito header or single column must fail closed
    with pytest.raises(ValueError, match="Malformed CSV header"):
        parse_series_csv("4.04.csv", 190, 4, 8, b"SOLO_UNA_COLUMNA\nvalor\n", _empty_recon())
    with pytest.raises(ValueError, match="Malformed CSV header"):
        parse_series_csv("4.04.csv", 190, 4, 8, b"NOMBRE;UBICACION\nMirador;Centro\n", _empty_recon())
    with pytest.raises(ValueError, match="Empty data rows"):
        parse_series_csv("4.04.csv", 190, 4, 8, b"MACRODISTRITO;MIRADOR\n", _empty_recon())


def test_extract_gamlp_http_failure_and_empty_body_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from lapaz_datos import gamlp as gamlp_mod
    from lapaz_datos.gamlp import SERIES_SPECS, extract_gamlp

    # 1. HTTP 500 on catalog POST fails closed
    def _http_500(client, method, url, *, json_body=None, retries=3, backoff=1.0):
        req = httpx.Request(method, url)
        resp = httpx.Response(500, request=req, text="Internal Server Error")
        resp.raise_for_status()
        return resp

    monkeypatch.setattr(gamlp_mod, "_http_with_retries", _http_500)
    with pytest.raises(httpx.HTTPStatusError):
        extract_gamlp(polite_delay=0.0)

    # 2. Catalog with fewer than 60 items fails closed
    def _short_catalog(client, method, url, *, json_body=None, retries=3, backoff=1.0):
        req = httpx.Request(method, url)
        return httpx.Response(200, request=req, json=[{"dab_id": 1}])

    monkeypatch.setattr(gamlp_mod, "_http_with_retries", _short_catalog)
    with pytest.raises(ValueError, match="Unexpected GAMLP catalog payload size"):
        extract_gamlp(polite_delay=0.0)

    # 3. Empty body on series download fails closed
    fake_catalog = [
        {
            "dab_id": idx + 100,
            "dab_anr_id": 4,
            "dab_dac_id": 1,
            "dab_estado": "A",
            "dab_nombre_archivo": code,
            "dab_titulo": f"Serie {code}",
            "dab_fuente": "INE",
        }
        for idx, code in enumerate(sorted(SERIES_SPECS.keys()))
    ]

    def _empty_download(client, method, url, *, json_body=None, retries=3, backoff=1.0):
        req = httpx.Request(method, url)
        if method == "POST":
            return httpx.Response(200, request=req, json=fake_catalog)
        return httpx.Response(200, request=req, content=b"")

    monkeypatch.setattr(gamlp_mod, "_http_with_retries", _empty_download)
    with pytest.raises(ValueError, match="Empty download"):
        extract_gamlp(polite_delay=0.0)

    # 4. HTML error response on series download fails closed
    def _html_download(client, method, url, *, json_body=None, retries=3, backoff=1.0):
        req = httpx.Request(method, url)
        if method == "POST":
            return httpx.Response(200, request=req, json=fake_catalog)
        return httpx.Response(200, request=req, content=b"<html><body>502 Bad Gateway</body></html>")

    monkeypatch.setattr(gamlp_mod, "_http_with_retries", _html_download)
    with pytest.raises(ValueError, match="HTML/XML"):
        extract_gamlp(polite_delay=0.0)

