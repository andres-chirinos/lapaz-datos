"""Unit and smoke tests for `lapaz_datos.dataton` (Datatón Urbano Punto Cero ETL)."""

from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import pyarrow as pa
import pytest
import yaml

from lapaz_datos.dataton import (
    DATATON_BASE_DIGITAL_COLUMNS,
    DATATON_BASE_DIGITAL_SCHEMA,
    DATATON_DESAFIOS_COLUMNS,
    DATATON_DESAFIOS_SCHEMA,
    DATATON_EDUCACION_COLUMNS,
    DATATON_EDUCACION_SCHEMA,
    DATATON_METAS_COLUMNS,
    DATATON_METAS_SCHEMA,
    LA_PAZ_BBOX,
    _compute_nivel_escala,
    _scan_pii_hits,
    _strip_pii_from_rows,
    build_federated_rows_from_dataton,
    build_school_geojson,
    compute_education_territorial_aggregates,
    extract_dataton,
    parse_dms_or_decimal,
    safe_extract_tarball,
)
from lapaz_datos.federated import FEDERADO_COLUMNS
from lapaz_datos.gamlp import DISTRITO_TO_MACRO

REF_DATATON = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "d479d72f-01c8-4dce-8cc4-077e135bf7b0/scratch/dataton-lapaz"
)
REPO_DATA = Path(__file__).resolve().parent.parent / "data"


# ---------------------------------------------------------------------------
# Coordinate parser
# ---------------------------------------------------------------------------

class TestParseDmsOrDecimal:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ('16°30\'10.85"S 68°07\'20.94"W', (-16.503014, -68.122483)),
            ('16° 29\' 32.21" S  68° 8\' 21.89" W', (-16.492281, -68.139414)),
            ('16°29\'39.10"S68° 8\'5.92"W', (-16.494194, -68.134978)),
            ("16°31'35.78S 68°07'24.82\"W", (-16.526606, -68.123561)),
            ('16°29\'13.87"S 68° 9\'20.35"O', (-16.487186, -68.155653)),
            ("16°30’10.85”S 68°07′20.94″W", (-16.503014, -68.122483)),
            ("16º30'10.85''S 68º07'20.94''W", (-16.503014, -68.122483)),
            ("-16.331662, -67.957466", (-16.331662, -67.957466)),
            ("-16.5001 -68.1234", (-16.5001, -68.1234)),
            ("-16,5001; -68,1234", (-16.5001, -68.1234)),
        ],
    )
    def test_valid_formats(self, raw: str, expected: tuple[float, float]) -> None:
        got = parse_dms_or_decimal(raw)
        assert got is not None
        assert got[0] == pytest.approx(expected[0], abs=1e-5)
        assert got[1] == pytest.approx(expected[1], abs=1e-5)
        lon_min, lat_min, lon_max, lat_max = LA_PAZ_BBOX
        assert lat_min <= got[0] <= lat_max
        assert lon_min <= got[1] <= lon_max

    @pytest.mark.parametrize(
        "raw",
        [
            "",
            "   ",
            "000014 GUILLERMO MONJE ORTIZ",
            "-17.7833, -63.1821",  # Santa Cruz (outside bbox)
            "-16.5000, -68.5000",  # west of La Paz bbox
            "-16.5000, -67.5000",  # east of La Paz bbox
            "-15.5000, -68.1000",  # north of La Paz bbox
            "-17.0000, -68.1000",  # south of La Paz bbox
            "16.5000, 68.1000",    # wrong hemisphere (N/E)
            '16°30\'10.85"N 68°07\'20.94"E',
            '16°65\'10.85"S 68°07\'20.94"W',  # minutes >= 60
            '16°30\'60.00"S 68°07\'20.94"W',  # seconds >= 60
            "-68.12, -16.50",      # swapped lon/lat
        ],
    )
    def test_rejects_invalid_and_out_of_bbox(self, raw: str) -> None:
        assert parse_dms_or_decimal(raw) is None


# ---------------------------------------------------------------------------
# Safe tarball extraction
# ---------------------------------------------------------------------------

def _make_tar_bytes(entries: list[tuple[str, bytes, int]]) -> bytes:
    """Create a `.tar.gz` bytes buffer with `(name, content, tarfile_type)` entries."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data, ftype in entries:
            ti = tarfile.TarInfo(name=name)
            if ftype == tarfile.SYMTYPE:
                ti.type = tarfile.SYMTYPE
                ti.linkname = "/etc/passwd"
                tf.addfile(ti)
            elif ftype == tarfile.LNKTYPE:
                ti.type = tarfile.LNKTYPE
                ti.linkname = "repo/file.txt"
                tf.addfile(ti)
            else:
                ti.size = len(data)
                tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


class TestSafeExtractTarball:
    def test_extracts_valid_single_root(self, tmp_path: Path) -> None:
        raw = _make_tar_bytes([("dataton-main/hello.txt", b"ok", tarfile.REGTYPE)])
        root = safe_extract_tarball(raw, tmp_path / "out")
        assert root.name == "dataton-main"
        assert (root / "hello.txt").read_bytes() == b"ok"

    def test_rejects_path_traversal(self, tmp_path: Path) -> None:
        raw = _make_tar_bytes([("dataton-main/../../evil.txt", b"bad", tarfile.REGTYPE)])
        with pytest.raises(ValueError, match="traversal|escapes"):
            safe_extract_tarball(raw, tmp_path / "out")

    def test_rejects_absolute_path(self, tmp_path: Path) -> None:
        raw = _make_tar_bytes([("/tmp/evil.txt", b"bad", tarfile.REGTYPE)])
        with pytest.raises(ValueError, match="Absolute"):
            safe_extract_tarball(raw, tmp_path / "out")

    def test_rejects_symlink(self, tmp_path: Path) -> None:
        raw = _make_tar_bytes([("dataton-main/link", b"", tarfile.SYMTYPE)])
        with pytest.raises(ValueError, match="Unsafe tar entry"):
            safe_extract_tarball(raw, tmp_path / "out")

    def test_rejects_hardlink(self, tmp_path: Path) -> None:
        raw = _make_tar_bytes([("dataton-main/hlink", b"", tarfile.LNKTYPE)])
        with pytest.raises(ValueError, match="Unsafe tar entry"):
            safe_extract_tarball(raw, tmp_path / "out")


# ---------------------------------------------------------------------------
# PII scrubbing, reconciliation, aggregates, GeoJSON, and level cap
# ---------------------------------------------------------------------------

def _build_synthetic_dataton(tmp_path: Path, *, include_pii_in_d5: bool = False) -> Path:
    root = tmp_path / "dataton"
    (root / "edicion").mkdir(parents=True)
    (root / "catalogo").mkdir(parents=True)
    (root / "evaluacion").mkdir(parents=True)

    desafios = [
        {"id": "D1", "slug": "base-digital", "titulo": "Base Digital", "tipo_indicadores": "SMART",
         "responsable_dato": {"unidad": "SMCI", "sigla": "SMCI"}},
        {"id": "D2", "slug": "servicios-urbanos", "titulo": "Servicios Urbanos", "tipo_indicadores": "SMART",
         "responsable_dato": {"unidad": "Pendiente 2027", "sigla": None}},
        {"id": "D3", "slug": "oportunidades-bienestar", "titulo": "Oportunidades", "tipo_indicadores": "ESTRUCTURAL",
         "responsable_dato": {"unidad": "Pendiente 2027", "sigla": None}},
        {"id": "D4", "slug": "sostenibilidad-resiliencia", "titulo": "Sostenibilidad", "tipo_indicadores": "SOSTENIBLE",
         "responsable_dato": {"unidad": "Pendiente 2027", "sigla": None}},
        {"id": "D5", "slug": "educacion-urbana", "titulo": "Educación", "tipo_indicadores": None,
         "responsable_dato": {"unidad": "DEDH", "sigla": "DEDH"}},
    ]
    (root / "edicion" / "edicion.yml").write_text(
        yaml.safe_dump({"desafios": desafios}, allow_unicode=True), encoding="utf-8"
    )
    (root / "evaluacion" / "escala-preparacion-0-7.yml").write_text(
        yaml.safe_dump(
            {
                "umbrales": {
                    "documentacion": 0.80,
                    "completitud": 0.90,
                    "validez": 0.95,
                    "consistencia": 0.95,
                    "territorialidad": 0.80,
                }
            }
        ),
        encoding="utf-8",
    )

    # Full 91 U4SSC indicator IDs matching D1(8)+D2(12)+D3(32)+D4(39)
    lines = ["id,desafio,categoria,tipo,nombre,disponibilidad_bolivia,disponibilidad_la_paz,fuentes_candidatas,fuentes_catalogo,productor_fuente,responsable_desafio,brecha,paginas_convocatoria,nota"]
    counts = [("D1", 8, "SMART"), ("D2", 12, "SMART"), ("D3", 32, "ESTRUCTURAL"), ("D4", 39, "SOSTENIBLE")]
    for d_id, n, tipo in counts:
        for i in range(1, n + 1):
            mid = f"{d_id}-{i:02d}"
            fcat = "F005" if mid == "D1-02" else ("F012" if mid in {"D3-11", "D3-13"} else "")
            name = "Fatalidades por accidentes de tránsito" if mid == "D3-20" else f"Indicador {mid}"
            lines.append(f"{mid},{d_id},Cat,{tipo},{name},Alta,Media,,{fcat},INE,Resp,Brecha,1,")
    (root / "catalogo" / "indicadores_u4ssc.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Baseline JSONs & datapackages for D1..D5
    slug_dirs = {
        "D1": "D1-base-digital",
        "D2": "D2-servicios-urbanos",
        "D3": "D3-oportunidades-bienestar",
        "D4": "D4-sostenibilidad-resiliencia",
        "D5": "D5-educacion-urbana",
    }
    for d_id, ddir in slug_dirs.items():
        lb = root / "paquetes" / ddir / "linea-base"
        lb.mkdir(parents=True)
        (lb / "nivel_antes.json").write_text(
            json.dumps({"paquete": ddir, "fecha": "2026-10-26", "nivel_propuesto": 1}), encoding="utf-8"
        )
        (lb / "scorecard_antes.json").write_text(
            json.dumps(
                {
                    "paquete": ddir,
                    "fecha": "2026-10-26",
                    "recursos": {
                        "data/raw/sample.csv": {
                            "completitud": {"valor": 0.9, "numerador": 9, "denominador": 10},
                            "unicidad": {"valor": 1.0, "numerador": 5, "denominador": 5},
                            "validez": {"valor": None, "medible": False},
                            "consistencia": {"valor": None, "medible": False},
                            "territorialidad": {"valor": None, "medible": False},
                        }
                    } if d_id in {"D1", "D3", "D5"} else {},
                    "paquete_dimensiones": {
                        "documentacion": {"valor": 0.0 if d_id in {"D1", "D3", "D5"} else None},
                        "trazabilidad": {"valor": 0.6667},
                        "accesibilidad": {"valor": 1.0},
                    },
                }
            ),
            encoding="utf-8",
        )
        (root / "paquetes" / ddir / "datapackage.json").write_text(
            json.dumps({"licenses": [{"name": "CC-BY-4.0"}]}), encoding="utf-8"
        )
        (root / "paquetes" / ddir / "reglas-de-uso.md").write_text("# Reglas\n", encoding="utf-8")

    # D1 raw CSVs
    d1_raw = root / "paquetes" / "D1-base-digital" / "data" / "raw"
    cd_dir = d1_raw / "ciudadania-digital"
    cd_dir.mkdir(parents=True)
    (d1_raw / "distribucion-de-lineas-telefonicas-fijas-en-servicio.csv").write_text(
        "DESCRIPCION\t2015\t2016\n\t\t\nTOTAL\t 792,978\t 789,382\nLA PAZ\t 212,390\t 210,648\n",
        encoding="utf-8",
    )
    (d1_raw / "localidades_fo_2020.csv").write_text(
        "N,Departamento,Provincia,Municipio,Localidad,Observaciones\n"
        "1,La Paz,Murillo,Mecapaca,MECAPACA,Fibra\n"
        "2,POtOSl,Frías,Potosí,POTOSI,\n",
        encoding="utf-8",
    )
    (d1_raw / "localidades_kioscos_electronicos_2020.csv").write_text(
        "N,Departamento,Provincia,Municipio,Localidad\n"
        "1,La Paz,Murillo,Achocalla,ACHOCALLA\n"
        "2,LaPaz,Aroma,Sica Sica,SICA SICA\n",
        encoding="utf-8",
    )
    (cd_dir / "aprobaciones_por_dia_exitosas.csv").write_text(
        "fecha|sistema|cantidad aprobados\n2021-12-29 00:00:00-04|SYS|10\n", encoding="utf-8"
    )
    (cd_dir / "autenticaciones_realizadas_exito_v2.csv").write_text(
        "sistema,fecha,cantidad\nSYS,2021-10-01,25\n", encoding="utf-8"
    )
    (cd_dir / "autenticaciones_realizadas_exito_v2_x_sistema_year.csv").write_text(
        "sistema,anio,cantidad\nSYS,2021,25\n", encoding="utf-8"
    )
    (cd_dir / "ciudadanos_por_dia_que_aprueban.csv").write_text(
        "nombre|fecha|numero\nSYS|2021-12-29 00:00:00-04|5\n", encoding="utf-8"
    )
    (cd_dir / "cuentas_activadas_entidad.csv").write_text(
        'nombre|fecha|count\n""|2021-11-22|8\nAGETIC|2021-11-23|12\n', encoding="utf-8"
    )
    (cd_dir / "operadores_registro_entidad-1.csv").write_text(
        "nombre|cantidad_operadores\nAGETIC|10\nSEGIP|5\n", encoding="utf-8"
    )
    (cd_dir / "preregistros_portal_aplicacion_v1.csv").write_text(
        "fecha_creacion|total|cantidad_movil|cantidad_web\n2020-10-27|10|2|8\n2021-01-01|20|5|15\n",
        encoding="utf-8",
    )
    (cd_dir / "preregistros_portal_aplicacion_v2.csv").write_text(
        "fecha_creacion|total|cantidad_movil|cantidad_web\n2020-10-27|10|2|8\n2021-01-01|20|5|15\n",
        encoding="utf-8",
    )
    (cd_dir / "registros_firmados.csv").write_text(
        "fecha|count\n2021-05-01|7\n", encoding="utf-8"
    )

    # D3 CPV 2012 with comma decimals
    d3_raw = root / "paquetes" / "D3-oportunidades-bienestar" / "data" / "raw"
    d3_raw.mkdir(parents=True)
    cpv_cols = [
        "cod.mun", "departamento_y_municipio", "t_2001", "t_2012",
        "urbana", "t_taf>15", "t_ae(6_19)", "t_aest", "m_aest", "est_sal_ultpar",
    ]
    cpv_vals = ["020101", "La Paz", "793293", "766468", "99.01", "98.19", "92.02", "12.05", '"11,5"', '"83,8"']
    (d3_raw / "indicadores_municipios_cpv-2012_cod.csv").write_text(
        ",".join(cpv_cols) + "\n" + ",".join(cpv_vals) + "\n", encoding="utf-8"
    )

    # D5 liberado with disjoint split, exact duplicate, overlapping duplicate, wrong macro, and optional PII
    d5_lib = root / "paquetes" / "D5-educacion-urbana" / "liberado"
    d5_lib.mkdir(parents=True)
    extra_hdr = ",DIRECTOR,TELEFONO,CORREO" if include_pii_in_d5 else ""
    extra_val = ",Juan Perez,71234567,director@escuela.bo" if include_pii_in_d5 else ""
    ue_name = "ESCUELA test@example.com 76543210 1234567 LP" if include_pii_in_d5 else "ESCUELA CENTRO UNO"
    (d5_lib / "bd_edu_dat_infraestructuras_2024.csv").write_text(
        "MACRODISTRITO,DISTRITO,N° DE INFRAESTRUCTURAS POR MACRODISTRITO,NRO INFRA,NOMBRE INFRAESTRUCTURA,"
        "INFRAESTRUCTURAS EDUCATIVAS -2024,NOMBRE UNIDAD EDUCATIVA,TIPO CENTRO EDUCATIVO UNACE,CÓDIGO SIE,"
        "PROPIEDAD INFRAESTRUCTURA II 2024,INFRA SIE,INICIAL,PRIMARIA,SECUNDARIA,CEE,CEA,TOTAL ESTUDIANTES"
        + extra_hdr + "\n"
        # Disjoint split (should merge 100 + 200 = 300)
        f'PERIFERICA,13,1,1,LM,P-1,LA MERCED,U.E.,80730165,GAMLP,,100,0,0,0,0,100{extra_val}\n'
        f'PERIFERICA,13,2,2,LM,P-2,LA MERCED,,80730165,GAMLP,,0,200,0,0,0,200{extra_val}\n'
        # Exact duplicate (should deduplicate to 150, NOT 300!)
        f'CENTRO,1,3,3,C1,C-1,{ue_name},U.E.,80730001,GAMLP,,50,100,0,0,0,150{extra_val}\n'
        f'CENTRO,1,3,3,C1,C-1,{ue_name},U.E.,80730001,GAMLP,,50,100,0,0,0,150{extra_val}\n'
        # Overlapping duplicate (should NOT sum 100 + 120!)
        f'SUR,18,4,4,S1,S-1,ESCUELA SUR,U.E.,80730002,GAMLP,,40,60,0,0,0,100{extra_val}\n'
        f'SUR,18,4,4,S1,S-1,ESCUELA SUR,U.E.,80730002,GAMLP,,40,80,0,0,0,120{extra_val}\n'
        # Macro mismatch: CENTRO / 11 -> must reconcile to Periférica (3) / 11
        f'CENTRO,11,5,5,B1,C-2,BRASIL,U.E.,80730169,GAMLP,,0,0,300,0,0,300{extra_val}\n'
        # Closed school (excluded from active territorial aggregates)
        f'ZONGO -CERRADO,23,6,6,Z1,Z-1,CERRADA,U.E. (CERRADO),#N/A,GAMLP  (CERRADO),,0,0,0,0,0,0{extra_val}\n',
        encoding="utf-8",
    )
    (d5_lib / "bd_edu_dat_relevamiento_ue.csv").write_text(
        "Macrodistrito,Distrito,Unidad Educativa,CODIGO SIE (Sistema de Información Educativa),"
        "Zona,Turno(s):  ,Nivel(es) con los cuales cuenta la Unidad Educativa: ,"
        "Numero de estudiantes:,Numero de estudiantes- Inicial,Numero de estudiantes- primaria,"
        "Numero de estudiantes- secundaria,¿Cuenta con laboratorio de computación?,"
        "Número total de computadoras en el laboratorio de computación?,"
        "Número de computadoras en funcionamiento?,Quien paga el servicio de internet?,"
        "¿Las puertas y pasillos permiten el ingreso de sillas de ruedas?,"
        "Introduzca las coordenadas de la Unidad Educativa,Con cuantas aulas cuenta la Unidad Educativa?,"
        "¿Cuenta con energía eléctrica?  ,Cuenta con agua potable?,¿Realiza reciclaje diferenciado?  "
        + extra_hdr + "\n"
        f'PERIFERICA,DISTRITO 13,LA MERCED,80730165,La Merced,Mañana,"Inicial, Primaria",300,100,200,0,SI,10,8,LA ALCALDIIA,SI,16°28\'00.00"S 68°07\'00.00"W,12,SI,SI,Si{extra_val}\n'
        f'CENTRO,DISTRITO 1,{ue_name},80730001,Centro,Mañana,Primaria,150,50,100,0,NO,,,NO APLICA,NO,"-16.5000, -68.1300",8,SI,SI,No{extra_val}\n'
        # Orphan continuation row (no SIE, no Unidad Educativa) -> MUST be skipped
        f',,,,,,,,,,,,,,,,,,SI,SI,No{extra_val}\n',
        encoding="utf-8",
    )
    return root


class TestSyntheticExtractDataton:
    def test_pii_stripping_and_reconciliation(self, tmp_path: Path) -> None:
        root = _build_synthetic_dataton(tmp_path, include_pii_in_d5=True)
        empty_data = tmp_path / "empty_data"
        empty_data.mkdir()

        res = extract_dataton(
            dataton_repo=root,
            data_dir=empty_data,
            catalogo_sit_indice_rows=[
                {"cdr_id": "CDR-999", "titulo": "Accidentes de tránsito y fatalidades en La Paz"}
            ],
        )

        # Schema & PyArrow checks
        for rows, cols, schema in [
            (res.base_digital_rows, DATATON_BASE_DIGITAL_COLUMNS, DATATON_BASE_DIGITAL_SCHEMA),
            (res.educacion_rows, DATATON_EDUCACION_COLUMNS, DATATON_EDUCACION_SCHEMA),
            (res.metas_rows, DATATON_METAS_COLUMNS, DATATON_METAS_SCHEMA),
            (res.desafios_rows, DATATON_DESAFIOS_COLUMNS, DATATON_DESAFIOS_SCHEMA),
        ]:
            assert schema.names == cols
            pa.Table.from_pylist(rows, schema=schema)

        # Zero PII leaked into output columns or text values
        assert _scan_pii_hits(res.educacion_rows, columns=DATATON_EDUCACION_COLUMNS) == 0
        assert res.stats["pii_scrubbed"] >= 1
        assert res.stats["pii_hallazgos"] == 0
        for col in ("DIRECTOR", "TELEFONO", "CORREO"):
            assert col not in DATATON_EDUCACION_COLUMNS

        # Duplicate & split handling
        by_sie = {r["codigo_sie"]: r for r in res.educacion_rows if r["codigo_sie"]}
        assert by_sie["80730165"]["total_estudiantes"] == 300  # disjoint merged
        assert by_sie["80730001"]["total_estudiantes"] == 150  # exact dup deduplicated
        assert by_sie["80730002"]["total_estudiantes"] == 120  # overlap kept max, NOT 220
        assert res.stats["infra_sie_merged_disjoint"] == 1
        assert res.stats["infra_sie_dedup_exact"] == 1
        assert res.stats["infra_sie_overlap_skipped"] == 1
        assert res.stats["rel_orphan_rows_skipped"] == 1

        # Hierarchy consistency: CENTRO/11 reconciled to Periférica (3) / 11
        assert by_sie["80730169"]["macrodistrito_codigo"] == "3"
        assert by_sie["80730169"]["macrodistrito_nombre"] == "Periférica"
        assert by_sie["80730169"]["distrito_codigo"] == "11"

        # Base digital truthfulness: phone lines NOT labeled municipal, OCR LaPaz fixed, CPV comma decimals
        tel_lpz = [r for r in res.base_digital_rows if r["serie_id"] == "d1-tel-fija-lpz"]
        assert tel_lpz and all(r["nivel_territorial"] == "departamental" for r in tel_lpz)
        tel_bol = [r for r in res.base_digital_rows if r["serie_id"] == "d1-tel-fija-bol"]
        assert tel_bol and all(r["nivel_territorial"] == "nacional" for r in tel_bol)
        kio_lpz = [r for r in res.base_digital_rows if r["serie_id"] == "d1-kioscos-2020" and r["desagregacion"] == "La Paz (depto.)"]
        assert len(kio_lpz) == 1 and kio_lpz[0]["valor"] == 2.0
        cpv_m_aest = [r for r in res.base_digital_rows if r["serie_id"] == "d3-cpv2012-020101" and "mujeres" in r["indicador"] and "Años" in r["indicador"]]
        assert cpv_m_aest[0]["valor"] == pytest.approx(11.5)
        assert cpv_m_aest[0]["nivel_territorial"] == "municipal"

        # 94 metas = 91 U4SSC + 3 D5; missing data/normalized honestly degrades D1-01/D3-01 etc.
        assert len(res.metas_rows) == 94
        assert len(res.desafios_rows) == 5
        assert all(0 <= m["nivel_actual"] <= 5 for m in res.metas_rows)
        assert all(m["revision_humana_pendiente"] is True for m in res.metas_rows)
        assert all(0 <= d["nivel_actual"] <= 5 for d in res.desafios_rows)
        assert all(d["revision_humana_pendiente"] is True for d in res.desafios_rows)

        metas_by_id = {m["meta_id"]: m for m in res.metas_rows}
        assert metas_by_id["D3-20"]["estado_cobertura"] == "fuente_candidata"
        assert "CDR-999" in metas_by_id["D3-20"]["fuente_resumen"]
        assert metas_by_id["D1-01"]["estado_cobertura"] == "brecha"  # empty_data lacks geodatos-censo-2024

        # D3 uniqueness bug regression: MUST be 1.0, D1 territorialidad MUST be 0.0
        sc_by_d = {d["desafio"]: d for d in res.desafios_rows}
        assert sc_by_d["D3"]["unicidad_actual"] == 1.0
        assert sc_by_d["D1"]["territorialidad_actual"] == 0.0

        # Aggregates exclude closed school in Zongo
        assert "9" not in res.macro_aggregates
        assert res.macro_aggregates["3"]["unidades_educativas"] == 2  # LM + Brasil
        assert res.macro_aggregates["3"]["estudiantes_2024"] == 600
        assert res.macro_aggregates["3"]["ue_con_internet_pct"] == 100.0
        assert res.macro_aggregates["3"]["ue_con_laboratorio_pct"] == 100.0
        assert res.macro_aggregates["5"]["ue_con_internet_pct"] is None

        # GeoJSON RFC 7946 compliant, rounded to 5 decimals, no PII
        gj = res.schools_geojson
        assert gj["type"] == "FeatureCollection"
        assert len(gj["features"]) == 2
        coords = gj["features"][0]["geometry"]["coordinates"]
        assert coords[0] < -67.8 and coords[1] < -15.9  # [lon, lat]
        assert round(coords[0], 5) == coords[0] and round(coords[1], 5) == coords[1]

        # Federated rows match exact FEDERADO_COLUMNS
        assert all(list(r.keys()) == FEDERADO_COLUMNS for r in res.federated_rows)
        assert any(r["nivel_territorial"] == "macrodistrito" for r in res.federated_rows)
        assert any(r["nivel_territorial"] == "municipal" for r in res.federated_rows)

    def test_level_cap_never_exceeds_5(self) -> None:
        perfect = {
            "completitud": 1.0,
            "validez": 1.0,
            "unicidad": 1.0,
            "consistencia": 1.0,
            "territorialidad": 1.0,
            "documentacion": 1.0,
            "trazabilidad": 1.0,
            "accesibilidad": 1.0,
        }
        thresholds = {
            "documentacion": 0.8,
            "completitud": 0.9,
            "validez": 0.95,
            "consistencia": 0.95,
            "territorialidad": 0.8,
        }
        lvl = _compute_nivel_escala(
            perfect,
            has_source=True,
            has_confirmed_owner=True,
            has_known_periodicity=True,
            has_reglas_uso=True,
            thresholds=thresholds,
        )
        assert lvl == 5


# ---------------------------------------------------------------------------
# Real smoke test (skipped cleanly on CI if scratch clone is absent)
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not REF_DATATON.exists(), reason="dataton-lapaz reference clone not present")
def test_real_dataton_smoke() -> None:
    res = extract_dataton(dataton_repo=REF_DATATON, data_dir=REPO_DATA)

    for rows, cols, schema in [
        (res.base_digital_rows, DATATON_BASE_DIGITAL_COLUMNS, DATATON_BASE_DIGITAL_SCHEMA),
        (res.educacion_rows, DATATON_EDUCACION_COLUMNS, DATATON_EDUCACION_SCHEMA),
        (res.metas_rows, DATATON_METAS_COLUMNS, DATATON_METAS_SCHEMA),
        (res.desafios_rows, DATATON_DESAFIOS_COLUMNS, DATATON_DESAFIOS_SCHEMA),
    ]:
        assert schema.names == cols
        tbl = pa.Table.from_pylist(rows, schema=schema)
        assert tbl.num_rows == len(rows)

    # Exact row counts & caps
    assert len(res.metas_rows) == 94
    assert len(res.desafios_rows) == 5
    assert all(0 <= m["nivel_actual"] <= 5 for m in res.metas_rows)
    assert all(m["revision_humana_pendiente"] is True for m in res.metas_rows)
    assert all(0 <= d["nivel_actual"] <= 5 for d in res.desafios_rows)
    assert all(d["revision_humana_pendiente"] is True for d in res.desafios_rows)

    # PII zero-hit confirmation
    assert res.stats["pii_hallazgos"] == 0
    assert _scan_pii_hits(res.educacion_rows, columns=DATATON_EDUCACION_COLUMNS) == 0

    # D1 / D3 truthfulness
    assert res.stats["fo_la_paz_depto"] == 71
    assert res.stats["fo_municipio_020101"] == 0
    assert res.stats["kioscos_la_paz_depto"] == 35
    assert res.stats["kioscos_municipio_020101"] == 0

    sc = {d["desafio"]: d for d in res.desafios_rows}
    assert sc["D1"]["territorialidad_actual"] == 0.0
    assert sc["D3"]["unicidad_actual"] == 1.0
    assert sc["D5"]["nivel_actual"] == 2

    # D5 reconciliation & spatial consistency
    assert res.stats["educacion_total_rows"] == 435
    assert res.stats["rel_orphan_rows_skipped"] == 6
    assert res.stats["geo_validado_count"] == 203
    assert res.stats["coords_rejected"] == 1
    assert res.stats["schools_geojson_features"] == 204
    lm = [r for r in res.educacion_rows if r["codigo_sie"] == "80730165"]
    assert len(lm) == 1 and lm[0]["total_estudiantes"] == 829
    for r in res.educacion_rows:
        dc = r["distrito_codigo"]
        if dc.isdigit():
            assert DISTRITO_TO_MACRO[int(dc)][0] == r["macrodistrito_codigo"]

    # Federated rows exact columns
    assert all(list(r.keys()) == FEDERADO_COLUMNS for r in res.federated_rows)
    assert res.stats["federated_rows_total"] == len(res.federated_rows)
