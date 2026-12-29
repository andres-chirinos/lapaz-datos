"""Unit and smoke tests for `lapaz_datos.catalogo_sit`."""

from __future__ import annotations

import csv
import io
import math
import tarfile
from pathlib import Path

import pytest

from lapaz_datos.catalogo_sit import (
    CATALOGO_SIT_CROSSWALK_COLUMNS,
    CATALOGO_SIT_CROSSWALK_SCHEMA,
    CATALOGO_SIT_INDICE_COLUMNS,
    CATALOGO_SIT_INDICE_SCHEMA,
    CATALOGO_SIT_OBS_COLUMNS,
    CATALOGO_SIT_OBS_SCHEMA,
    decide_dedup_winner,
    extract_catalogo_sit,
    extract_unit_and_fuente,
    is_non_additive_rate,
    parse_sit_number,
    parse_sit_year,
    safe_extract_tarball,
    sanitize_csv_text,
)

SCRATCH_CATALOGO_REPO = Path(
    "/home/antigravity/.gemini/jetski/brain/"
    "v1/default/jetski_remote_agents_3p_devbox/"
    "d479d72f-01c8-4dce-8cc4-077e135bf7b0/scratch/catalogo-lapaz"
)


def _make_tar_bytes(entries: list[tuple[str, bytes | None, int, str]]) -> bytes:
    """Build an in-memory `.tar.gz`. Each entry is `(name, data, typeflag, linkname)`."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data, tflag, linkname in entries:
            info = tarfile.TarInfo(name=name)
            info.type = tflag
            if linkname:
                info.linkname = linkname
            if data is not None:
                info.size = len(data)
                tf.addfile(info, io.BytesIO(data))
            else:
                tf.addfile(info)
    return buf.getvalue()


def _write_csv(path: Path, rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        csv.writer(fh, lineterminator="\n").writerows(rows)


def _build_synthetic_repos(tmp_path: Path) -> tuple[Path, Path]:
    """Create a tiny synthetic `catalogo-lapaz` + `data/normalized/gamlp_*.csv` pair."""
    cat_repo = tmp_path / "catalogo-lapaz"
    data_dir = tmp_path / "data"

    # Existing GAMLP baseline (`gamlp_catalogo.csv` + `gamlp_observaciones.csv`)
    _write_csv(
        data_dir / "normalized" / "gamlp_catalogo.csv",
        [
            [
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
            ],
            [
                "gamlp_3_01_01_02_08",
                "3.01.01.02.08.csv",
                "160",
                "4",
                "59",
                "RESIDUOS SÓLIDOS TRANSPORTADOS, 2010-2024 (p)",
                "9",
                "Residuos",
                "SIREMU",
                "GAMLP-SIREMU",
                "SIREMU",
                "2010",
                "2024",
                "municipal",
                "toneladas",
                "2",
                "https://example.invalid/160",
                "",
            ],
            [
                "gamlp_2_02_01",
                "2.02.01.csv",
                "168",
                "4",
                "5",
                "LÍNEAS DE POBREZA, 2010-2023",
                "1",
                "Población",
                "INE",
                "INE",
                "INE",
                "2010",
                "2023",
                "municipal",
                "Bs/persona/mes",
                "2",
                "https://example.invalid/168",
                "",
            ],
            [
                "gamlp_3_02_02_04_03",
                "3.02.02.04.03.csv",
                "132",
                "4",
                "13",
                "ESTUDIANTES EFECTIVOS CON DESAYUNO ESCOLAR, 2010-2024 (p)",
                "3",
                "Educación",
                "SMP",
                "GAMLP-SMP",
                "SMP",
                "2010",
                "2024",
                "macrodistrito",
                "estudiantes",
                "2",
                "https://example.invalid/132",
                "",
            ],
            [
                "gamlp_3_03_01_01_01",
                "3.03.01.01.01.csv",
                "182",
                "4",
                "25",
                "CERTIFICACIONES CATASTRALES, 2020-2024",
                "4",
                "Catastro",
                "SMP",
                "GAMLP-SMP",
                "SMP",
                "2020",
                "2024",
                "distrito_catastral",
                "certificaciones",
                "2",
                "https://example.invalid/182",
                "",
            ],
        ],
    )
    _write_csv(
        data_dir / "normalized" / "gamlp_observaciones.csv",
        [
            [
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
            ],
            ["gamlp_3_01_01_02_08", "3.01.01.02.08.csv", "9", "2023", "observado", "municipal", "", "", "", "Municipio de La Paz", "mes", "Enero", "Residuos", "100.0", "100", "toneladas"],
            ["gamlp_3_01_01_02_08", "3.01.01.02.08.csv", "9", "2024", "provisional", "municipal", "", "", "", "Municipio de La Paz", "mes", "Enero", "Residuos", "110.0", "110", "toneladas"],
            ["gamlp_2_02_01", "2.02.01.csv", "1", "2022", "observado", "municipal", "", "", "", "Municipio de La Paz", "area", "Urbana", "Pobreza", "900.0", "900", "Bs/persona/mes"],
            ["gamlp_2_02_01", "2.02.01.csv", "1", "2023", "observado", "municipal", "", "", "", "Municipio de La Paz", "area", "Urbana", "Pobreza", "950.0", "950", "Bs/persona/mes"],
            ["gamlp_3_02_02_04_03", "3.02.02.04.03.csv", "3", "2024", "observado", "macrodistrito", "1", "Cotahuma", "", "Cotahuma", "", "", "Estudiantes", "500.0", "500", "estudiantes"],
            ["gamlp_3_03_01_01_01", "3.03.01.01.01.csv", "4", "2024", "observado", "distrito_catastral", "", "", "", "Distrito Catastral 42", "", "", "Cert", "12.0", "12", "certificaciones"],
        ],
    )

    # Synthetic SIT index (6 cuadros)
    _write_csv(
        cat_repo / "knowledge" / "classifications" / "cuadros-sit-indice.csv",
        [
            ["cdr_id", "cdr_capitulo", "cdr_orden", "cdr_titulo", "cdr_estado", "en_datos_abiertos", "dab_id", "portal_url"],
            # 1) Clean newer SIT (2023-2025 vs 2023-2024) -> SIT WINS
            ["512", "3", "1", "RESIDUOS SÓLIDOS TRANSPORTADOS", "A", "true", "160", "https://sit.invalid/512"],
            # 2) Corrupted transposed SIT (year in dim) -> ANUARIO WINS (no dup obs!)
            ["225", "2", "1", "LÍNEAS DE POBREZA", "A", "true", "168", "https://sit.invalid/225"],
            # 3) Distinct table with similar keyword ("PROMEDIO" vs "EFECTIVOS") -> SOLO_SIT (no false merge!)
            ["280", "3", "2", "CANTIDAD PROMEDIO DE ESTUDIANTES CON DESAYUNO ESCOLAR", "A", "false", "", "https://sit.invalid/280"],
            # 4) Catastral district table with newer 2025 -> SIT WINS, distrito_codigo MUST stay empty!
            ["348", "3", "3", "CERTIFICACIONES CATASTRALES SEGÚN DISTRITO CATASTRAL", "A", "true", "182", "https://sit.invalid/348"],
            # 5) Solo SIT with list-encoded Nº col & multi-line unit
            ["181", "3", "4", "COBERTURA DE CENTROS DE SALUD", "A", "false", "", "https://sit.invalid/181"],
            # 6) Stacked wide_months without year -> rejected cleanly (no ambiguous duplicates)
            ["41", "3", "5", "RECAUDACIONES POR MES", "A", "false", "", "https://sit.invalid/41"],
        ],
    )

    def add_node(bundle: str, slug: str, desc: str, csv_rows: list[list[str]]) -> None:
        node = cat_repo / "bundles" / bundle / "nodes" / slug
        node.mkdir(parents=True, exist_ok=True)
        (node / "datapackage.yaml").write_text(
            f"name: {slug}\ntitle: Test\ndescription: '{desc}'\n",
            encoding="utf-8",
        )
        _write_csv(node / "data.csv", csv_rows)

    add_node(
        "sit-grandes-cifras-parte-2",
        "c512-residuos",
        "Unidad: (En toneladas). Fuente: SIREMU.",
        [
            ["gestion", "MES", "valor"],
            ["2023", "Enero", "100"],
            ["2024", "Enero", "110"],
            ["2025", "Enero", "125.5"],
            ["2025", "TOTAL", "125.5"],  # subtotal should be filtered
        ],
    )
    add_node(
        "sit-general-y-anexos",
        "c225-pobreza",
        "Unidad: (En bolivianos/persona/mes). Fuente: INE.",
        [
            ["gestion", "Gestión(2)", "valor"],
            ["2023", "2010", "950"],
            ["2024", "2011", "980"],
            ["2025(p) (p)", "2012", "999"],
        ],
    )
    add_node(
        "sit-grandes-cifras-parte-1",
        "c280-promedio-desayuno",
        "Unidad: (En número de estudiantes). Fuente: GAMLP.",
        [
            ["gestion", "MACRODISTRITO", "valor"],
            ["2024", "Cotahuma", "1234.5"],
            ["2024", "Sur", "0"],
            ["2024", "Centro", "-"],
        ],
    )
    add_node(
        "sit-grandes-cifras-parte-2",
        "c348-catastro",
        "Unidad: (En número). Fuente: SMP.",
        [
            ["gestion", "DISTRITO CATASTRAL", "valor"],
            ["2024", "Distrito 42", "12"],
            ["2025", "Distrito 42", "15"],
        ],
    )
    add_node(
        "sit-grandes-cifras-parte-1",
        "c181-salud",
        "Unidad: (En porcentaje). Fuente: SMSD.",
        [
            ["gestion", "Nº", "valor"],
            ["2024", "['1', 'Cotahuma', 'Red 1']", "85.5"],
        ],
    )
    add_node(
        "sit-grandes-cifras-parte-1",
        "c41-faeneo",
        "Unidad: (En bolivianos). Fuente: GAMLP.",
        [
            ["DETALLE", "ENERO", "FEBRERO", "MARZO"],
            ["Bovino", "100", "200", "300"],
            ["Bovino", "150", "250", "350"],
        ],
    )

    return cat_repo, data_dir


def test_schema_columns_match_exactly() -> None:
    assert list(CATALOGO_SIT_INDICE_SCHEMA.names) == CATALOGO_SIT_INDICE_COLUMNS
    assert list(CATALOGO_SIT_OBS_SCHEMA.names) == CATALOGO_SIT_OBS_COLUMNS
    assert list(CATALOGO_SIT_CROSSWALK_SCHEMA.names) == CATALOGO_SIT_CROSSWALK_COLUMNS


@pytest.mark.parametrize(
    ("raw", "expected_val", "expected_status"),
    [
        ("1.234.567,89", 1234567.89, "ok"),
        ("1.234,56", 1234.56, "ok"),
        ("1,234.56", 1234.56, "ok"),
        ("1 234,5", 1234.5, "ok"),
        ("99.375", 99.375, "ok"),
        ("541.875", 541.875, "ok"),
        (".1", 0.1, "ok"),
        ("42,5%", 42.5, "ok"),
        ("0", 0.0, "ok"),
        ("0.0", 0.0, "ok"),
        ("-15.4", -15.4, "ok"),
        ("−12,5", -12.5, "ok"),
        ("(123,4)", -123.4, "ok"),
        ("58 (1)", 58.0, "ok"),
        ("['42.5']", 42.5, "ok"),
        ("['8', '10018592.88']", None, "multi_list"),
        ("-", None, "missing"),
        ("s.d.", None, "missing"),
        ("n.d.", None, "missing"),
        ("n.a.", None, "missing"),
        ("n.r.", None, "missing"),
        ("s.f.", None, "missing"),
        ("", None, "missing"),
        ("Cotahuma", None, "non_numeric"),
    ],
)
def test_parse_sit_number(raw: str, expected_val: float | None, expected_status: str) -> None:
    val, status = parse_sit_number(raw)
    assert status == expected_status
    if expected_val is None:
        assert val is None
    else:
        assert val is not None and math.isclose(val, expected_val, rel_tol=1e-9, abs_tol=1e-9)


@pytest.mark.parametrize(
    ("raw", "expected_year", "expected_period"),
    [
        ("2024", 2024, "2024"),
        ("2025 (p)", 2025, "2025 (p)"),
        ("2025(p) (p)", 2025, "2025 (p)"),
        ("20113", 2011, "2011 (3)"),
        ("2020-2021", 2020, "2020-2021"),
        ("1ra - 2010", 2010, "1ra - 2010"),
        ("", None, ""),
    ],
)
def test_parse_sit_year(raw: str, expected_year: int | None, expected_period: str) -> None:
    assert parse_sit_year(raw) == (expected_year, expected_period)


def test_extract_unit_and_fuente() -> None:
    u, f = extract_unit_and_fuente(
        "GOBIERNO AUTÓNOMO: TEMPERATURA, 2010 - 2024. Unidad: (En °C). Fuente: SENAMHI."
    )
    assert u == "°C"
    assert f == "SENAMHI"

    u2, _ = extract_unit_and_fuente("Unidad: N/D. Fuente: X.", "Variación porcentual (%)")
    assert u2 == "%"


@pytest.mark.parametrize(
    ("titulo", "unidad", "expected"),
    [
        ("Tasa de desempleo", "porcentaje", True),
        ("Temperatura ambiente", "°C", True),
        ("Índice de precios", "número", True),
        ("Línea de pobreza", "Bs/persona/mes", True),
        ("Precio promedio de materiales", "bolivianos", True),
        ("Concentración de PM10", "µg/m³", True),
        ("Precio de venta", "USD/m²", True),
        ("Densidad poblacional", "hab/km²", True),
        ("Participación electoral", "%", True),
        ("Esperanza de vida al nacer", "años", True),
        ("Relación de dependencia", "número", True),
        ("Residuos sólidos recolectados", "toneladas", False),
        ("Estudiantes efectivos", "estudiantes", False),
        ("Superficie recapeada", "m²", False),
    ],
)
def test_is_non_additive_rate(titulo: str, unidad: str, expected: bool) -> None:
    assert is_non_additive_rate(titulo, unidad) is expected


def test_sanitize_csv_text() -> None:
    assert sanitize_csv_text("=SUM(A1)") == "'=SUM(A1)"
    assert sanitize_csv_text("+1+1") == "'+1+1"
    assert sanitize_csv_text("@cmd") == "'@cmd"
    assert sanitize_csv_text("-16.5") == "-16.5"
    assert sanitize_csv_text("-42,5") == "-42,5"
    assert sanitize_csv_text("-") == "-"
    assert sanitize_csv_text("texto\nmultilinea") == "texto multilinea"


def test_decide_dedup_winner_cases() -> None:
    # SIT wins when clean and strictly newer with full history
    w, _ = decide_dedup_winner(
        {"filas": 100, "anio_min": 2010, "anio_max": 2025, "anios_distintos": 16, "nivel_territorial": "macrodistrito", "distinct_cats": 9, "has_structural_issue": False},
        {"filas": 90, "anio_min": 2010, "anio_max": 2024, "anios_distintos": 15, "nivel_territorial": "macrodistrito", "distinct_cats": 9},
    )
    assert w == "sit"

    # Anuario wins on tie
    w, _ = decide_dedup_winner(
        {"filas": 90, "anio_min": 2010, "anio_max": 2024, "anios_distintos": 15, "nivel_territorial": "macrodistrito", "distinct_cats": 9, "has_structural_issue": False},
        {"filas": 90, "anio_min": 2010, "anio_max": 2024, "anios_distintos": 15, "nivel_territorial": "macrodistrito", "distinct_cats": 9},
    )
    assert w == "anuario"

    # Anuario wins when SIT has structural issue despite newer year
    w, motivo = decide_dedup_winner(
        {"filas": 94, "anio_min": 2010, "anio_max": 2025, "anios_distintos": 16, "nivel_territorial": "municipal", "distinct_cats": 6, "has_structural_issue": True, "issues": ["etiqueta_anio_en_dimension"]},
        {"filas": 84, "anio_min": 2010, "anio_max": 2023, "anios_distintos": 14, "nivel_territorial": "municipal", "distinct_cats": 6},
    )
    assert w == "anuario"
    assert "etiqueta_anio_en_dimension" in motivo

    # SIT wins on richer disaggregation when temporal coverage ties
    w, _ = decide_dedup_winner(
        {"filas": 200, "anio_min": 2020, "anio_max": 2024, "anios_distintos": 5, "nivel_territorial": "distrito_municipal", "distinct_cats": 20, "has_structural_issue": False},
        {"filas": 45, "anio_min": 2020, "anio_max": 2024, "anios_distintos": 5, "nivel_territorial": "macrodistrito", "distinct_cats": 9},
    )
    assert w == "sit"


def test_extract_catalogo_sit_synthetic_end_to_end(tmp_path: Path) -> None:
    cat_repo, data_dir = _build_synthetic_repos(tmp_path)
    res = extract_catalogo_sit(catalogo_repo=cat_repo, data_dir=data_dir)

    by_cdr = {r["cdr_id"]: r for r in res.indice_rows if r["cdr_id"]}
    assert set(by_cdr.keys()) == {"512", "225", "280", "348", "181", "41"}
    solo_anu = [r for r in res.indice_rows if not r["cdr_id"]]
    assert len(solo_anu) == 1
    assert solo_anu[0]["codigo_tabla"] == "3.02.02.04.03.csv"
    assert solo_anu[0]["dedup_fuente_ganadora"] == "solo_anuario"

    # SIT won 512 (2025 newer) and filtered TOTAL subtotal
    assert by_cdr["512"]["dedup_fuente_ganadora"] == "sit"
    obs_512 = [r for r in res.observaciones_rows if r["cdr_id"] == "512"]
    assert len(obs_512) == 3
    assert all(r["codigo_tabla"] == "3.01.01.02.08.csv" for r in obs_512)
    assert all(r["categoria"] != "TOTAL" for r in obs_512)

    # Anuario won 225 (corrupted year-in-dim in SIT) -> NOT duplicated in obs
    assert by_cdr["225"]["dedup_fuente_ganadora"] == "anuario"
    assert not any(r["cdr_id"] == "225" for r in res.observaciones_rows)

    # Distinct table 280 NOT falsely merged with 3.02.02.04.03.csv
    assert by_cdr["280"]["dedup_fuente_ganadora"] == "solo_sit"
    assert by_cdr["280"]["codigo_tabla"] == ""
    obs_280 = [r for r in res.observaciones_rows if r["cdr_id"] == "280"]
    assert len(obs_280) == 2  # '-' dropped, real 0 preserved!
    assert {r["valor"] for r in obs_280} == {1234.5, 0.0}

    # Catastral guard: distrito_codigo stays empty even though label says "Distrito 42"
    obs_348 = [r for r in res.observaciones_rows if r["cdr_id"] == "348"]
    assert obs_348 and all(r["distrito_codigo"] == "" for r in obs_348)
    assert all("Catastral" in r["unidad_territorial_raw"] for r in obs_348)

    # List-encoded `Nº` column unwrapped (not dropped)
    obs_181 = [r for r in res.observaciones_rows if r["cdr_id"] == "181"]
    assert len(obs_181) == 1
    assert obs_181[0]["categoria"] == "1 | Cotahuma | Red 1"

    # Stacked wide_months without year rejected cleanly
    assert by_cdr["41"]["tiene_datos"] is False
    assert "meses_apilados_sin_anio" in by_cdr["41"]["notas_calidad"]
    assert not any(r["cdr_id"] == "41" for r in res.observaciones_rows)

    # Crosswalk contains exact overlapping pairs
    cw_codes = {r["cdr_id"]: r["codigo_tabla"] for r in res.crosswalk_rows}
    assert cw_codes == {
        "512": "3.01.01.02.08.csv",
        "225": "2.02.01.csv",
        "348": "3.03.01.01.01.csv",
    }


def test_safe_extract_tarball_accepts_valid_archive(tmp_path: Path) -> None:
    raw = _make_tar_bytes(
        [
            ("catalogo-lapaz-main/", None, tarfile.DIRTYPE, ""),
            ("catalogo-lapaz-main/README.md", b"hello\n", tarfile.REGTYPE, ""),
        ]
    )
    root = safe_extract_tarball(raw, tmp_path / "out")
    assert root.name == "catalogo-lapaz-main"
    assert (root / "README.md").read_text(encoding="utf-8") == "hello\n"


@pytest.mark.parametrize(
    "bad_entry",
    [
        ("catalogo-lapaz-main/evil_sym", None, tarfile.SYMTYPE, "/etc/passwd"),
        ("catalogo-lapaz-main/evil_hard", None, tarfile.LNKTYPE, "catalogo-lapaz-main/README.md"),
        ("catalogo-lapaz-main/../../escape.txt", b"x", tarfile.REGTYPE, ""),
        ("/abs/path.txt", b"x", tarfile.REGTYPE, ""),
        ("catalogo-lapaz-main/pipe", None, tarfile.FIFOTYPE, ""),
    ],
)
def test_safe_extract_tarball_rejects_unsafe_entries(
    tmp_path: Path,
    bad_entry: tuple[str, bytes | None, int, str],
) -> None:
    raw = _make_tar_bytes([bad_entry])
    with pytest.raises(ValueError):
        safe_extract_tarball(raw, tmp_path / "out")


@pytest.mark.skipif(
    not SCRATCH_CATALOGO_REPO.is_dir(),
    reason="Local scratch clone of catalogo-lapaz not available in this environment",
)
def test_smoke_real_catalogo_lapaz() -> None:
    res = extract_catalogo_sit(catalogo_repo=SCRATCH_CATALOGO_REPO, data_dir=Path("data"))

    assert res.stats["sit_index_total"] == 615
    assert res.stats["bundle_nodes_found"] == 573
    assert res.stats["crosswalk_pairs_total"] >= 51
    assert res.stats["dedup_winner_counts"]["solo_anuario"] == 3
    assert res.observaciones_rows

    # Hard territorial integrity guards
    valid_macros = {str(i) for i in range(1, 10)}
    valid_dists = {str(i) for i in range(1, 24)}
    for obs in res.observaciones_rows:
        if obs["macrodistrito_codigo"]:
            assert obs["macrodistrito_codigo"] in valid_macros
        if obs["distrito_codigo"]:
            assert obs["distrito_codigo"] in valid_dists
        if obs["nivel_territorial"] == "distrito_catastral":
            assert obs["distrito_codigo"] == ""
        assert obs["valor"] is not None and math.isfinite(obs["valor"])

    # No Anuario-winner observations leaked into catalogo_sit_observaciones
    anuario_winner_cdrs = {
        r["cdr_id"] for r in res.crosswalk_rows if r["dedup_fuente_ganadora"] == "anuario"
    }
    assert not any(r["cdr_id"] in anuario_winner_cdrs for r in res.observaciones_rows)
