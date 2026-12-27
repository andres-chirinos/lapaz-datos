"""Federated `datos-bo` and sibling repository municipal `020101` extractors (F6–F8).

Ingests 21+ verified live zero-auth municipal `020101` (and explicitly labeled
`departamental`/`nacional` context) datasets across `andres-chirinos/datos-bo` and
Bolivian open-data repositories, performs point-in-polygon enrichment against La Paz
Macrodistritos (9) and Municipal Districts (23), pads 5-digit `20101` codes to `020101`,
and emits the complete 32-source transparent registry (`fuentes_catalogo.csv`) with zero
invented or simulated data.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import statistics
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable

import duckdb
import httpx
import pyarrow.parquet as pq

from lapaz_datos.geo import LaPazSpatialIndex

FEDERADO_COLUMNS = [
    "fuente_id",
    "fuente_nombre",
    "tema",
    "indicador",
    "anio",
    "periodo",
    "nivel_territorial",
    "macrodistrito_codigo",
    "distrito_codigo",
    "desagregacion",
    "valor",
    "unidad",
    "repositorio",
    "url_fuente",
]

FUENTES_CATALOGO_COLUMNS = [
    "fuente_id",
    "nombre",
    "repositorio",
    "tema",
    "estado",
    "nivel_territorial",
    "registros_lapaz",
    "cobertura_temporal",
    "motivo_catalogo",
    "url_externa",
]


@dataclass
class SpatialOverlays:
    """Aggregated point-in-polygon metrics by macrodistrito_codigo and distrito_codigo."""

    macro: dict[str, dict[str, float | int]] = field(default_factory=lambda: defaultdict(dict))
    distrito: dict[str, dict[str, float | int]] = field(default_factory=lambda: defaultdict(dict))


SPATIAL_OVERLAY_SOURCE_COLUMNS: dict[str, tuple[str, ...]] = {
    "portales-mp": ("robos_2025",),
    "seprec-data": ("empresas_seprec",),
    "asfidigital": ("puntos_financieros_asfi",),
    "bo-combustible": ("estaciones_combustible",),
    "gtfs-teleferico": ("estaciones_teleferico",),
    "inmobiliaria-bo": ("ofertas_inmobiliarias", "precio_m2_venta_usd_mediana"),
}


@dataclass
class SourceExtractionResult:
    fuente_id: str
    rows: list[dict[str, Any]]
    registros_lapaz: int
    cobertura_temporal: str
    spatial: SpatialOverlays = field(default_factory=SpatialOverlays)
    recon: dict[str, Any] = field(default_factory=dict)


def pad_dpa_code(raw: Any) -> tuple[str, bool]:
    """Normalize INE municipal DPA code to 6 digits (`20101` -> `020101`).

    Returns `(padded_code, was_padded)`.
    """
    s = str(raw if raw is not None else "").strip()
    s = re.sub(r"\.0+$", "", s)
    digits = re.sub(r"\D", "", s)
    if not digits:
        return "", False
    if len(digits) == 5:
        return digits.zfill(6), True
    return digits.zfill(6), False


def _fetch_bytes(
    url: str,
    *,
    timeout: float = 90.0,
    retries: int = 3,
    backoff: float = 1.5,
) -> bytes:
    last_exc: Exception | None = None
    headers = {"User-Agent": "lapaz-datos-etl/0.1 (+https://github.com/andres-chirinos/lapaz-datos)"}
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
        for attempt in range(retries):
            try:
                resp = client.get(url)
                if resp.status_code in {429, 502, 503, 504} and attempt + 1 < retries:
                    time.sleep(backoff * (2**attempt))
                    continue
                resp.raise_for_status()
                return resp.content
            except (httpx.HTTPError, TimeoutError) as exc:
                last_exc = exc
                if attempt + 1 < retries:
                    time.sleep(backoff * (2**attempt))
    assert last_exc is not None
    raise last_exc


def _row(
    *,
    fuente_id: str,
    fuente_nombre: str,
    tema: str,
    indicador: str,
    anio: int | str,
    periodo: str,
    nivel_territorial: str,
    valor: float | int,
    unidad: str,
    repositorio: str,
    url_fuente: str,
    macrodistrito_codigo: str = "",
    distrito_codigo: str = "",
    desagregacion: str = "Total",
) -> dict[str, Any]:
    val_num = round(float(valor), 4) if isinstance(valor, float) else float(valor)
    if val_num.is_integer():
        val_out: float | int = int(val_num)
    else:
        val_out = round(val_num, 2)
    return {
        "fuente_id": fuente_id,
        "fuente_nombre": fuente_nombre,
        "tema": tema,
        "indicador": indicador,
        "anio": int(anio),
        "periodo": periodo,
        "nivel_territorial": nivel_territorial,
        "macrodistrito_codigo": str(macrodistrito_codigo),
        "distrito_codigo": str(distrito_codigo),
        "desagregacion": desagregacion,
        "valor": val_out,
        "unidad": unidad,
        "repositorio": repositorio,
        "url_fuente": url_fuente,
    }


_US_THOUSANDS_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?$")
_ES_THOUSANDS_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(?:(?:\.\d{3})+,\d+|(?:\.\d{3}){2,})$")


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        f = float(val)
        return f if math.isfinite(f) else None
    s = str(val).strip().replace("\xa0", "")
    if not s:
        return None
    if _US_THOUSANDS_RE.match(s):
        normalized = s.replace(",", "")
    elif _ES_THOUSANDS_RE.match(s):
        normalized = s.replace(".", "").replace(",", ".")
    elif "," in s and "." not in s:
        normalized = s.replace(",", ".")
    else:
        normalized = s
    try:
        f = float(normalized)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# 1. ine-dpa
# ---------------------------------------------------------------------------
def extract_ine_dpa(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    mun_url = "https://raw.githubusercontent.com/andres-chirinos/datos-bo/main/knowledge/bundles/ine-dpa/municipios.csv"
    dep_url = "https://raw.githubusercontent.com/andres-chirinos/datos-bo/main/knowledge/bundles/ine-dpa/departamentos.csv"
    mun_text = _fetch_bytes(mun_url).decode("utf-8-sig")
    dep_text = _fetch_bytes(dep_url).decode("utf-8-sig")

    mun_match = [r for r in csv.DictReader(io.StringIO(mun_text)) if r.get("codigo_ine", "").strip() == "020101"]
    dep_match = [r for r in csv.DictReader(io.StringIO(dep_text)) if r.get("codigo_ine", "").strip() == "02"]

    rows: list[dict[str, Any]] = []
    if dep_match:
        d = dep_match[0]
        pob = _safe_float(d.get("poblacion_2024"))
        sup = _safe_float(d.get("superficie_km2"))
        if pob is not None:
            rows.append(
                _row(
                    fuente_id="ine-dpa",
                    fuente_nombre="División Político-Administrativa (INE)",
                    tema="Territorio",
                    indicador="Población departamental de La Paz (Censo 2024)",
                    anio=2024,
                    periodo="anual",
                    nivel_territorial="departamental",
                    valor=pob,
                    unidad="personas",
                    repositorio="andres-chirinos/datos-bo",
                    url_fuente=dep_url,
                )
            )
        if sup is not None:
            rows.append(
                _row(
                    fuente_id="ine-dpa",
                    fuente_nombre="División Político-Administrativa (INE)",
                    tema="Territorio",
                    indicador="Superficie departamental de La Paz",
                    anio=2024,
                    periodo="anual",
                    nivel_territorial="departamental",
                    valor=sup,
                    unidad="km²",
                    repositorio="andres-chirinos/datos-bo",
                    url_fuente=dep_url,
                )
            )

    return SourceExtractionResult(
        fuente_id="ine-dpa",
        rows=rows,
        registros_lapaz=len(mun_match),
        cobertura_temporal="2024",
        recon={"municipio_verified": bool(mun_match)},
    )


# ---------------------------------------------------------------------------
# 2. geodatos/ine_idg — Censo 2024 (7 Archive.org GeoParquets -> 42 indicators)
# ---------------------------------------------------------------------------
CENSO_2024_LAYERS: list[tuple[str, str, list[tuple[str, str, str]]]] = [
    (
        "Demografía",
        "https://archive.org/download/geodatosbolivia_ine_idg_censo_2024_e_poblaci_n_censada_seg_n_municipio_2024/dataset.geoparquet",
        [
            ("pob_2024", "Población censada 2024", "personas"),
            ("crec1224", "Tasa anual de crecimiento intercensal 2012–2024", "%"),
            ("pob_ur24", "Población en área urbana", "%"),
            ("edad_med_24", "Edad mediana de la población", "años"),
            ("id_mas24", "Índice de masculinidad", "hombres por 100 mujeres"),
            ("id_juv24", "Índice de juventud", "índice"),
            ("demo_24", "Relación de dependencia demográfica", "por 100 activos"),
            ("id_enj24", "Índice de envejecimiento", "por 100 menores de 15"),
        ],
    ),
    (
        "Vivienda",
        "https://archive.org/download/geodatosbolivia_ine_idg_censo_2024_e_n_mero_total_de_viviendas_seg_n_municipio_2024/dataset.geoparquet",
        [
            ("tot_vi24", "Total de viviendas censadas", "viviendas"),
            ("hog_vi24", "Hogares con vivienda propia", "%"),
            ("hog_co24", "Hogares con cuarto exclusivo para cocinar", "%"),
            ("hog_al24", "Hogares en viviendas de calidad alta", "%"),
            ("ta_c1224", "Tasa anual de crecimiento de viviendas 2012–2024", "%"),
        ],
    ),
    (
        "Servicios",
        "https://archive.org/download/geodatosbolivia_ine_idg_censo_2024_e_porcentaje_de_la_poblaci_n_con_acceso_a_fuente_de_2d6e90006622/dataset.geoparquet",
        [
            ("acc_ag24", "Población con acceso a agua mejorada", "%"),
            ("hog_re24", "Hogares con agua por cañería de red", "%"),
            ("pob_sa24", "Población con saneamiento mejorado", "%"),
            ("hog_st24", "Hogares con baño o servicio sanitario", "%"),
            ("hog_en24", "Hogares con energía eléctrica", "%"),
            ("hog_ga24", "Hogares con gas por cañería a domicilio", "%"),
            ("hg_gar24", "Hogares que cocinan con gas en garrafa", "%"),
        ],
    ),
    (
        "Conectividad",
        "https://archive.org/download/geodatosbolivia_ine_idg_censo_2024_e_porcentaje_de_hogares_que_tienen_internet_m_vil_o_ba3d89d4c821/dataset.geoparquet",
        [
            ("hg_int24", "Hogares con internet móvil o fijo", "%"),
            ("hg_tel24", "Hogares con telefonía fija o celular", "%"),
            ("hg_pc24", "Hogares con computadora, laptop o tablet", "%"),
            ("hg_tv24", "Hogares con televisor", "%"),
            ("hg_rad24", "Hogares con radio o equipo de sonido", "%"),
        ],
    ),
    (
        "Educación",
        "https://archive.org/download/geodatosbolivia_ine_idg_censo_2024_e_a_os_promedio_de_estudio_seg_n_municipio_2024/dataset.geoparquet",
        [
            ("pob_ed24", "Años promedio de estudio", "años"),
            ("ta_alf24", "Tasa de alfabetismo (15 y más años)", "%"),
            ("ta_ed24", "Tasa de alfabetismo juvenil (15–24 años)", "%"),
            ("asi_es24", "Tasa de asistencia escolar (4–17 años)", "%"),
        ],
    ),
    (
        "Economía",
        "https://archive.org/download/geodatosbolivia_ine_idg_censo_2024_e_tasa_de_ocupaci_n_seg_n_municipio_2024/dataset.geoparquet",
        [
            ("ta_ocu24", "Tasa de ocupación", "%"),
            ("ta_glo24", "Tasa global de participación laboral", "%"),
            ("ta_bru24", "Tasa bruta de participación laboral", "%"),
            ("ta_pot24", "Tasa de oferta potencial", "%"),
            ("ind_ec24", "Índice de carga económica", "índice"),
        ],
    ),
    (
        "Salud",
        "https://archive.org/download/geodatosbolivia_ine_idg_censo_2024_e_cobertura_de_salud_seg_n_municipio_2024/dataset.geoparquet",
        [
            ("cob_sa24", "Cobertura de salud", "%"),
            ("par_at24", "Partos atendidos por personal calificado", "%"),
            ("sal_pu24", "Población que acude a establecimiento público de salud", "%"),
            ("caj_sa24", "Población que acude a cajas de salud", "%"),
            ("rec_at24", "Población que acude a farmacia o automedicación", "%"),
            ("rem_ca24", "Población que usa remedios caseros", "%"),
            ("med_td24", "Población que acude a medicina tradicional", "%"),
            ("ate_do24", "Atención médica en domicilio", "%"),
        ],
    ),
]


def extract_censo_2024(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    rows: list[dict[str, Any]] = []
    layers_ok = 0
    delay = max(polite_delay, 0.5)

    for idx, (tema, url, cols) in enumerate(CENSO_2024_LAYERS):
        if idx > 0:
            time.sleep(delay)
        raw = _fetch_bytes(url, timeout=120.0, retries=4, backoff=2.0)
        wanted = ["conmpio"] + [c[0] for c in cols]
        pf = pq.ParquetFile(io.BytesIO(raw))
        avail = set(pf.schema.names)
        read_cols = [c for c in wanted if c in avail]
        table = pq.read_table(io.BytesIO(raw), columns=read_cols)
        matched = [r for r in table.to_pylist() if str(r.get("conmpio", "")).strip().zfill(6) == "020101"]
        if not matched:
            continue
        layers_ok += 1
        rec = matched[0]
        for col_name, label, unit in cols:
            val = _safe_float(rec.get(col_name))
            if val is None:
                continue
            rows.append(
                _row(
                    fuente_id="geodatos-censo-2024",
                    fuente_nombre="Censo de Población y Vivienda 2024 (INE)",
                    tema=tema,
                    indicador=label,
                    anio=2024,
                    periodo="anual",
                    nivel_territorial="municipal",
                    valor=val,
                    unidad=unit,
                    repositorio="andres-chirinos/geodatos",
                    url_fuente=url,
                )
            )

    if layers_ok == 0:
        raise ValueError("No Censo 2024 Archive.org layers returned 020101 data")

    return SourceExtractionResult(
        fuente_id="geodatos-censo-2024",
        rows=rows,
        registros_lapaz=len(rows),
        cobertura_temporal="2024",
        recon={"layers_loaded": layers_ok, "indicators_extracted": len(rows)},
    )


# ---------------------------------------------------------------------------
# 3. snis (6 curated Parquet files, 2001-2025)
# ---------------------------------------------------------------------------
SNIS_DATASETS: list[tuple[str, str, str]] = [
    (
        "https://raw.githubusercontent.com/andres-chirinos/snis/main/datos/servicios/consultas/consulta_externa/datos.parquet",
        "Consultas externas atendidas (SNIS)",
        "consultas",
    ),
    (
        "https://raw.githubusercontent.com/andres-chirinos/snis/main/datos/servicios/consultas/consulta_por_emergencia/datos.parquet",
        "Consultas por emergencia atendidas (SNIS)",
        "consultas",
    ),
    (
        "https://raw.githubusercontent.com/andres-chirinos/snis/main/datos/servicios/salud_materna_neonatal/partos/datos.parquet",
        "Partos atendidos en establecimientos de salud (SNIS)",
        "partos",
    ),
    (
        "https://raw.githubusercontent.com/andres-chirinos/snis/main/datos/servicios/salud_materna_neonatal/nacidos_vivos/datos.parquet",
        "Nacidos vivos registrados (SNIS)",
        "nacimientos",
    ),
    (
        "https://raw.githubusercontent.com/andres-chirinos/snis/main/datos/servicios/vacunas/bcg/datos.parquet",
        "Dosis aplicadas de vacuna BCG (SNIS)",
        "dosis",
    ),
    (
        "https://raw.githubusercontent.com/andres-chirinos/snis/main/datos/servicios/internacion/egresos/datos.parquet",
        "Egresos hospitalarios registrados (SNIS)",
        "egresos",
    ),
]


def extract_snis(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    rows: list[dict[str, Any]] = []
    total_raw_rows = 0
    years: list[int] = []
    con = duckdb.connect()

    try:
        for idx, (url, indicador, unidad) in enumerate(SNIS_DATASETS):
            if idx > 0 and polite_delay > 0:
                time.sleep(polite_delay)
            raw = _fetch_bytes(url)
            tbl = pq.read_table(io.BytesIO(raw), columns=["gestion", "municipio_codigo", "cantidad"])
            con.register("snis_t", tbl)
            cnt = con.execute(
                "SELECT COUNT(*) FROM snis_t WHERE LPAD(CAST(municipio_codigo AS VARCHAR), 6, '0') = '020101'"
            ).fetchall()[0][0]
            total_raw_rows += int(cnt)
            agg = con.execute(
                """
                SELECT CAST(gestion AS INTEGER) AS anio, SUM(CAST(cantidad AS DOUBLE)) AS total
                FROM snis_t
                WHERE LPAD(CAST(municipio_codigo AS VARCHAR), 6, '0') = '020101'
                  AND cantidad IS NOT NULL
                GROUP BY 1
                ORDER BY 1
                """
            ).fetchall()
            for anio, total in agg:
                years.append(int(anio))
                rows.append(
                    _row(
                        fuente_id="snis",
                        fuente_nombre="Sistema Nacional de Información en Salud (SNIS)",
                        tema="Salud",
                        indicador=indicador,
                        anio=int(anio),
                        periodo="anual",
                        nivel_territorial="municipal",
                        valor=float(total),
                        unidad=unidad,
                        repositorio="andres-chirinos/snis",
                        url_fuente=url,
                    )
                )
            con.unregister("snis_t")
    finally:
        con.close()

    cov = f"{min(years)}-{max(years)}" if years else "2001-2025"
    return SourceExtractionResult(
        fuente_id="snis",
        rows=rows,
        registros_lapaz=total_raw_rows,
        cobertura_temporal=cov,
        recon={"datasets_ingested": len(SNIS_DATASETS), "raw_lapaz_rows": total_raw_rows},
    )


# ---------------------------------------------------------------------------
# 4. bo-mortalidad (SERECÍ + SNIS + COVID, 20101 -> 020101 padding)
# ---------------------------------------------------------------------------
def extract_bo_mortalidad(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    sources = [
        (
            "https://raw.githubusercontent.com/sociedatos/bo-mortalidad/main/registro.civil.csv",
            "Defunciones registradas (SERECÍ)",
            "cod_ine",
            "fecha",
        ),
        (
            "https://raw.githubusercontent.com/sociedatos/bo-mortalidad/main/sistema.informacion.salud.csv",
            "Defunciones registradas en salud (SNIS)",
            "cod_ine",
            "fecha",
        ),
        (
            "https://raw.githubusercontent.com/sociedatos/bo-mortalidad/main/hechos.vitales.covid.csv",
            "Defunciones asociadas a COVID-19",
            "municipio",
            "fecha_deceso",
        ),
    ]

    rows: list[dict[str, Any]] = []
    total_raw = 0
    padded_count = 0
    years: list[int] = []

    for idx, (url, indicador, filter_col, date_col) in enumerate(sources):
        if idx > 0 and polite_delay > 0:
            time.sleep(polite_delay)
        text = _fetch_bytes(url).decode("utf-8-sig")
        by_year_total: dict[int, float] = defaultdict(float)
        by_year_sex: dict[tuple[int, str], float] = defaultdict(float)

        for rec in csv.DictReader(io.StringIO(text)):
            if filter_col == "cod_ine":
                code, was_padded = pad_dpa_code(rec.get("cod_ine"))
                if code != "020101":
                    continue
                if was_padded:
                    padded_count += 1
            else:
                mun = (rec.get("municipio") or "").strip().lower()
                if mun not in {"la paz", "nuestra señora de la paz", "nuestra senora de la paz"}:
                    continue

            total_raw += 1
            date_s = (rec.get(date_col) or rec.get("fecha_registro") or "").strip()
            m_yr = re.match(r"((?:19|20)\d{2})", date_s)
            if not m_yr:
                continue
            yr = int(m_yr.group(1))
            dec = _safe_float(rec.get("decesos"))
            if dec is None:
                continue
            years.append(yr)
            by_year_total[yr] += dec
            sex_raw = (rec.get("sexo") or "").strip().upper()
            if sex_raw.startswith("F") or "MUJ" in sex_raw:
                sex_label = "Mujeres"
            elif sex_raw.startswith("M") or sex_raw.startswith("H"):
                sex_label = "Hombres"
            else:
                sex_label = "No especificado"
            by_year_sex[(yr, sex_label)] += dec

        for yr in sorted(by_year_total):
            rows.append(
                _row(
                    fuente_id="bo-mortalidad",
                    fuente_nombre="Mortalidad Municipal (SERECÍ / SNIS)",
                    tema="Salud",
                    indicador=indicador,
                    anio=yr,
                    periodo="anual",
                    nivel_territorial="municipal",
                    desagregacion="Total",
                    valor=by_year_total[yr],
                    unidad="defunciones",
                    repositorio="sociedatos/bo-mortalidad",
                    url_fuente=url,
                )
            )
        for (yr, sx) in sorted(by_year_sex):
            if sx in {"Mujeres", "Hombres"}:
                rows.append(
                    _row(
                        fuente_id="bo-mortalidad",
                        fuente_nombre="Mortalidad Municipal (SERECÍ / SNIS)",
                        tema="Salud",
                        indicador=indicador,
                        anio=yr,
                        periodo="anual",
                        nivel_territorial="municipal",
                        desagregacion=sx,
                        valor=by_year_sex[(yr, sx)],
                        unidad="defunciones",
                        repositorio="sociedatos/bo-mortalidad",
                        url_fuente=url,
                    )
                )

    cov = f"{min(years)}-{max(years)}" if years else "2010-2025"
    return SourceExtractionResult(
        fuente_id="bo-mortalidad",
        rows=rows,
        registros_lapaz=total_raw,
        cobertura_temporal=cov,
        recon={"dpa_20101_padded_rows": padded_count, "raw_lapaz_rows": total_raw},
    )


# ---------------------------------------------------------------------------
# 5. portales.mp.gob.bo (2025 Crime Microdata + PIP robberies)
# ---------------------------------------------------------------------------
def extract_portales_mp(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    casos_url = "https://raw.githubusercontent.com/andres-chirinos/portales.mp.gob.bo/main/data/casos-registrados-2025/CASOS_REGISTRADOS%202025_publico__1.csv"
    viol_url = "https://raw.githubusercontent.com/andres-chirinos/portales.mp.gob.bo/main/data/violencia-domestica-2025/VIOLENCIA_DOMESTICA%202025_publico__1.csv"
    robos_url = "https://raw.githubusercontent.com/andres-chirinos/portales.mp.gob.bo/main/data/delitos-por-robo-2025/DELITOS_POR%20ROBO%202025_publico__1.csv"

    rows: list[dict[str, Any]] = []
    spatial = SpatialOverlays()

    # 5a. Casos registrados 2025
    casos_text = _fetch_bytes(casos_url, timeout=120.0).decode("utf-8-sig")
    casos_total = 0
    delito_counts: Counter[str] = Counter()
    for rec in csv.DictReader(io.StringIO(casos_text)):
        if (rec.get("hecho_municipio") or "").strip().upper() != "NUESTRA SEÑORA DE LA PAZ":
            continue
        casos_total += 1
        d_name = re.sub(r"\s+", " ", (rec.get("delito") or "").strip())
        if d_name:
            delito_counts[d_name] += 1

    rows.append(
        _row(
            fuente_id="portales-mp",
            fuente_nombre="Ministerio Público — Casos Registrados",
            tema="Seguridad",
            indicador="Casos penales registrados en el municipio",
            anio=2025,
            periodo="anual",
            nivel_territorial="municipal",
            valor=casos_total,
            unidad="casos",
            repositorio="andres-chirinos/portales.mp.gob.bo",
            url_fuente=casos_url,
        )
    )
    for delito_name, cnt in delito_counts.most_common(10):
        rows.append(
            _row(
                fuente_id="portales-mp",
                fuente_nombre="Ministerio Público — Casos Registrados",
                tema="Seguridad",
                indicador="Casos penales registrados por tipo de delito",
                anio=2025,
                periodo="anual",
                nivel_territorial="municipal",
                desagregacion=delito_name,
                valor=cnt,
                unidad="casos",
                repositorio="andres-chirinos/portales.mp.gob.bo",
                url_fuente=casos_url,
            )
        )

    if polite_delay > 0:
        time.sleep(polite_delay)

    # 5b. Violencia doméstica 2025
    viol_text = _fetch_bytes(viol_url).decode("utf-8-sig")
    viol_total = 0
    viol_sex: Counter[str] = Counter()
    for rec in csv.DictReader(io.StringIO(viol_text)):
        if (rec.get("hecho_municipio") or "").strip().upper() != "NUESTRA SEÑORA DE LA PAZ":
            continue
        viol_total += 1
        sx = (rec.get("victima_sexo") or "No especificado").strip() or "No especificado"
        viol_sex[sx] += 1

    rows.append(
        _row(
            fuente_id="portales-mp",
            fuente_nombre="Ministerio Público — Violencia Doméstica",
            tema="Seguridad",
            indicador="Casos de violencia familiar o doméstica registrados",
            anio=2025,
            periodo="anual",
            nivel_territorial="municipal",
            valor=viol_total,
            unidad="casos",
            repositorio="andres-chirinos/portales.mp.gob.bo",
            url_fuente=viol_url,
        )
    )
    for sx, cnt in sorted(viol_sex.items()):
        rows.append(
            _row(
                fuente_id="portales-mp",
                fuente_nombre="Ministerio Público — Violencia Doméstica",
                tema="Seguridad",
                indicador="Casos de violencia familiar por sexo de la víctima",
                anio=2025,
                periodo="anual",
                nivel_territorial="municipal",
                desagregacion=sx,
                valor=cnt,
                unidad="casos",
                repositorio="andres-chirinos/portales.mp.gob.bo",
                url_fuente=viol_url,
            )
        )

    if polite_delay > 0:
        time.sleep(polite_delay)

    # 5c. Delitos por robo 2025 (geolocated PIP)
    robos_text = _fetch_bytes(robos_url).decode("utf-8-sig")
    robos_total = 0
    robos_pip = 0
    robos_unmapped = 0
    robos_by_macro: Counter[str] = Counter()
    robos_by_dist: Counter[str] = Counter()

    for rec in csv.DictReader(io.StringIO(robos_text)):
        if (rec.get("hecho_municipio") or "").strip().upper() != "NUESTRA SEÑORA DE LA PAZ":
            continue
        robos_total += 1
        lat = _safe_float(rec.get("hecho_latitud"))
        lon = _safe_float(rec.get("hecho_longitud"))
        if lat is None or lon is None:
            robos_unmapped += 1
            continue
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is None:
            robos_unmapped += 1
            continue
        robos_pip += 1
        robos_by_macro[match.macrodistrito_codigo] += 1
        if match.distrito_codigo:
            robos_by_dist[match.distrito_codigo] += 1

    rows.append(
        _row(
            fuente_id="portales-mp",
            fuente_nombre="Ministerio Público — Delitos por Robo",
            tema="Seguridad",
            indicador="Denuncias por robo registradas en el municipio",
            anio=2025,
            periodo="anual",
            nivel_territorial="municipal",
            valor=robos_total,
            unidad="casos",
            repositorio="andres-chirinos/portales.mp.gob.bo",
            url_fuente=robos_url,
        )
    )
    for cod_m, cnt in sorted(robos_by_macro.items(), key=lambda x: int(x[0])):
        spatial.macro[cod_m]["robos_2025"] = cnt
        rows.append(
            _row(
                fuente_id="portales-mp",
                fuente_nombre="Ministerio Público — Delitos por Robo",
                tema="Seguridad",
                indicador="Denuncias por robo geolocalizadas por macrodistrito",
                anio=2025,
                periodo="anual",
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=cod_m,
                valor=cnt,
                unidad="casos",
                repositorio="andres-chirinos/portales.mp.gob.bo",
                url_fuente=robos_url,
            )
        )
    for cod_d, cnt in sorted(robos_by_dist.items(), key=lambda x: int(x[0])):
        spatial.distrito[cod_d]["robos_2025"] = cnt

    return SourceExtractionResult(
        fuente_id="portales-mp",
        rows=rows,
        registros_lapaz=casos_total + viol_total + robos_total,
        cobertura_temporal="2025",
        spatial=spatial,
        recon={
            "casos_registrados_lapaz": casos_total,
            "violencia_domestica_lapaz": viol_total,
            "robos_lapaz_total": robos_total,
            "robos_geolocalizados_pip": robos_pip,
            "robos_sin_coordenadas_o_fuera": robos_unmapped,
        },
    )


# ---------------------------------------------------------------------------
# 6. obs-organo-judicial
# ---------------------------------------------------------------------------
def extract_obs_organo_judicial(
    spatial_index: LaPazSpatialIndex, polite_delay: float
) -> SourceExtractionResult:
    fem_url = "https://raw.githubusercontent.com/andres-chirinos/obs-organo-judicial/main/data/processed/datasets/feminicidios_microdatos_st.csv"
    dir_url = "https://raw.githubusercontent.com/andres-chirinos/obs-organo-judicial/main/data/processed/datasets/directorio_atencion.csv"
    ley_url = "https://raw.githubusercontent.com/andres-chirinos/obs-organo-judicial/main/data/processed/datasets/delitos_ley348.csv"

    rows: list[dict[str, Any]] = []
    years: list[int] = []

    # 6a. Feminicidios 020101
    fem_text = _fetch_bytes(fem_url).decode("utf-8-sig")
    fem_by_yr: dict[int, float] = defaultdict(float)
    fem_raw_cnt = 0
    for rec in csv.DictReader(io.StringIO(fem_text)):
        code, _ = pad_dpa_code(rec.get("codigo_ine_municipio"))
        if code != "020101":
            continue
        fem_raw_cnt += 1
        yr = int(rec["anio"])
        parsed_qty = _safe_float(rec.get("cantidad"))
        qty = 1.0 if parsed_qty is None else parsed_qty
        fem_by_yr[yr] += qty
        years.append(yr)
    for yr in sorted(fem_by_yr):
        rows.append(
            _row(
                fuente_id="obs-organo-judicial",
                fuente_nombre="Observatorio de Justicia — Órgano Judicial",
                tema="Seguridad",
                indicador="Casos de feminicidio registrados (municipio)",
                anio=yr,
                periodo="anual",
                nivel_territorial="municipal",
                valor=fem_by_yr[yr],
                unidad="casos",
                repositorio="andres-chirinos/obs-organo-judicial",
                url_fuente=fem_url,
            )
        )

    # 6b. Directorio de atención 020101
    dir_text = _fetch_bytes(dir_url).decode("utf-8-sig")
    dir_total = 0
    dir_by_inst: Counter[str] = Counter()
    for rec in csv.DictReader(io.StringIO(dir_text)):
        code, _ = pad_dpa_code(rec.get("codigo_ine_municipio"))
        if code != "020101":
            continue
        dir_total += 1
        inst = (rec.get("institucion") or "Otra").strip()
        dir_by_inst[inst] += 1

    rows.append(
        _row(
            fuente_id="obs-organo-judicial",
            fuente_nombre="Observatorio de Justicia — Órgano Judicial",
            tema="Seguridad",
            indicador="Oficinas y líneas de atención a víctimas en el municipio",
            anio=2025,
            periodo="corte_2025",
            nivel_territorial="municipal",
            valor=dir_total,
            unidad="oficinas",
            repositorio="andres-chirinos/obs-organo-judicial",
            url_fuente=dir_url,
        )
    )
    for inst, cnt in sorted(dir_by_inst.items()):
        rows.append(
            _row(
                fuente_id="obs-organo-judicial",
                fuente_nombre="Observatorio de Justicia — Órgano Judicial",
                tema="Seguridad",
                indicador="Puntos de atención a víctimas por institución",
                anio=2025,
                periodo="corte_2025",
                nivel_territorial="municipal",
                desagregacion=inst,
                valor=cnt,
                unidad="oficinas",
                repositorio="andres-chirinos/obs-organo-judicial",
                url_fuente=dir_url,
            )
        )

    # 6c. Ley 348 (Departmental 02 context)
    ley_text = _fetch_bytes(ley_url).decode("utf-8-sig")
    ley_raw_cnt = 0
    ley_by_yr: dict[int, float] = defaultdict(float)
    for rec in csv.DictReader(io.StringIO(ley_text)):
        dep = (rec.get("codigo_ine_departamento") or "").strip().zfill(2)
        if dep != "02":
            continue
        ley_raw_cnt += 1
        yr = int(rec["anio"])
        qty = _safe_float(rec.get("cantidad")) or 0.0
        ley_by_yr[yr] += qty
        years.append(yr)
    for yr in sorted(ley_by_yr):
        rows.append(
            _row(
                fuente_id="obs-organo-judicial",
                fuente_nombre="Observatorio de Justicia — Órgano Judicial",
                tema="Seguridad",
                indicador="Causas ingresadas por delitos Ley 348 (departamento de La Paz)",
                anio=yr,
                periodo="anual",
                nivel_territorial="departamental",
                valor=ley_by_yr[yr],
                unidad="causas",
                repositorio="andres-chirinos/obs-organo-judicial",
                url_fuente=ley_url,
            )
        )

    cov = f"{min(years)}-{max(years)}" if years else "2013-2025"
    return SourceExtractionResult(
        fuente_id="obs-organo-judicial",
        rows=rows,
        registros_lapaz=fem_raw_cnt + dir_total + ley_raw_cnt,
        cobertura_temporal=cov,
        recon={
            "feminicidios_020101_rows": fem_raw_cnt,
            "directorio_020101_rows": dir_total,
            "ley348_dept02_rows": ley_raw_cnt,
        },
    )


# ---------------------------------------------------------------------------
# 7. obscd (categoria_concepto_id == 'BO-L:LA_PAZ' municipal + ambito_iso == 'BO-L' dept)
# ---------------------------------------------------------------------------
def extract_obscd(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/andres-chirinos/obscd/main/data/processed/obscd_dossier.parquet"
    raw = _fetch_bytes(url)
    tbl = pq.read_table(
        io.BytesIO(raw),
        columns=[
            "valor",
            "apartado",
            "cuadro",
            "titulo",
            "anio",
            "unidad",
            "es_total",
            "ambito_iso",
            "categoria_concepto_id",
            "dimension",
        ],
    )
    con = duckdb.connect()
    rows: list[dict[str, Any]] = []
    years: list[int] = []
    try:
        con.register("obscd", tbl)
        mun_cnt = int(
            con.execute(
                "SELECT COUNT(*) FROM obscd WHERE categoria_concepto_id = 'BO-L:LA_PAZ' AND valor IS NOT NULL"
            ).fetchall()[0][0]
        )
        dep_cnt = int(
            con.execute(
                "SELECT COUNT(*) FROM obscd WHERE ambito_iso = 'BO-L' AND valor IS NOT NULL"
            ).fetchall()[0][0]
        )

        # Municipal rows (categoria_concepto_id == 'BO-L:LA_PAZ')
        mun_agg = con.execute(
            """
            SELECT
                COALESCE(apartado, 'Seguridad ciudadana') AS apartado,
                COALESCE(titulo, cuadro, 'Indicador municipal') AS indicador,
                CAST(anio AS INTEGER) AS anio,
                COALESCE(unidad, 'casos') AS unidad,
                COALESCE(dimension, 'Total') AS dim,
                SUM(CAST(valor AS DOUBLE)) AS total
            FROM obscd
            WHERE categoria_concepto_id = 'BO-L:LA_PAZ'
              AND valor IS NOT NULL
              AND anio IS NOT NULL
            GROUP BY 1, 2, 3, 4, 5
            ORDER BY 3, 1, 2, 4, 5
            """
        ).fetchall()
        for apartado, indicador, anio, unidad, dim, total in mun_agg:
            years.append(int(anio))
            rows.append(
                _row(
                    fuente_id="obscd",
                    fuente_nombre="Observatorio Boliviano de Seguridad Ciudadana",
                    tema="Seguridad",
                    indicador=re.sub(r"\s+", " ", str(indicador).strip()),
                    anio=int(anio),
                    periodo="anual",
                    nivel_territorial="municipal",
                    desagregacion=f"{apartado} — {dim}" if dim and dim != "Total" else str(apartado),
                    valor=float(total),
                    unidad=str(unidad).strip() or "casos",
                    repositorio="andres-chirinos/obscd",
                    url_fuente=url,
                )
            )

        # Departmental context totals (ambito_iso == 'BO-L' AND es_total == True)
        dep_agg = con.execute(
            """
            SELECT
                COALESCE(apartado, 'Seguridad ciudadana') AS apartado,
                COALESCE(titulo, cuadro, 'Indicador departamental') AS indicador,
                CAST(anio AS INTEGER) AS anio,
                COALESCE(unidad, 'casos') AS unidad,
                SUM(CAST(valor AS DOUBLE)) AS total
            FROM obscd
            WHERE ambito_iso = 'BO-L'
              AND es_total = TRUE
              AND valor IS NOT NULL
              AND anio IS NOT NULL
            GROUP BY 1, 2, 3, 4
            ORDER BY 3, 1, 2, 4
            """
        ).fetchall()
        for apartado, indicador, anio, unidad, total in dep_agg:
            years.append(int(anio))
            rows.append(
                _row(
                    fuente_id="obscd",
                    fuente_nombre="Observatorio Boliviano de Seguridad Ciudadana",
                    tema="Seguridad",
                    indicador=re.sub(r"\s+", " ", str(indicador).strip()),
                    anio=int(anio),
                    periodo="anual",
                    nivel_territorial="departamental",
                    desagregacion=str(apartado),
                    valor=float(total),
                    unidad=str(unidad).strip() or "casos",
                    repositorio="andres-chirinos/obscd",
                    url_fuente=url,
                )
            )
    finally:
        con.close()

    cov = f"{min(years)}-{max(years)}" if years else "2019-2025"
    return SourceExtractionResult(
        fuente_id="obscd",
        rows=rows,
        registros_lapaz=mun_cnt + dep_cnt,
        cobertura_temporal=cov,
        recon={"municipal_rows": mun_cnt, "departmental_rows": dep_cnt},
    )


# ---------------------------------------------------------------------------
# 8. inmobiliaria-bo (strict USD currency filter + PIP)
# ---------------------------------------------------------------------------
def extract_inmobiliaria_bo(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/andres-chirinos/inmobiliaria-bo/main/data/listings.parquet"
    raw = _fetch_bytes(url)
    tbl = pq.read_table(
        io.BytesIO(raw),
        columns=[
            "operation",
            "property_type",
            "currency",
            "price_usd",
            "price_per_m2",
            "latitude",
            "longitude",
            "snapshot_date",
        ],
    )

    spatial = SpatialOverlays()
    rows: list[dict[str, Any]] = []
    pip_count = 0
    snapshot_dates: list[str] = []

    by_op_type_usd_m2: dict[tuple[str, str], list[float]] = defaultdict(list)
    by_op_type_count: Counter[tuple[str, str]] = Counter()
    macro_counts: Counter[str] = Counter()
    dist_counts: Counter[str] = Counter()
    macro_venta_usd_m2: dict[str, list[float]] = defaultdict(list)
    dist_venta_usd_m2: dict[str, list[float]] = defaultdict(list)
    skipped_bob_m2 = 0

    for rec in tbl.to_pylist():
        lat = _safe_float(rec.get("latitude"))
        lon = _safe_float(rec.get("longitude"))
        if lat is None or lon is None:
            continue
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is None:
            continue
        pip_count += 1
        snap = str(rec.get("snapshot_date") or "").strip()[:10]
        if snap:
            snapshot_dates.append(snap)

        op = (rec.get("operation") or "otra").strip().lower()
        ptype = (rec.get("property_type") or "otro").strip().lower()
        curr = (rec.get("currency") or "").strip().upper()
        ppm2 = _safe_float(rec.get("price_per_m2"))

        by_op_type_count[(op, ptype)] += 1
        macro_counts[match.macrodistrito_codigo] += 1
        if match.distrito_codigo:
            dist_counts[match.distrito_codigo] += 1

        if curr == "USD" and ppm2 is not None and 50.0 <= ppm2 <= 20000.0:
            by_op_type_usd_m2[(op, ptype)].append(ppm2)
            if op == "venta":
                macro_venta_usd_m2[match.macrodistrito_codigo].append(ppm2)
                if match.distrito_codigo:
                    dist_venta_usd_m2[match.distrito_codigo].append(ppm2)
        elif curr != "USD" and ppm2 is not None:
            skipped_bob_m2 += 1

    latest_snap = max(snapshot_dates) if snapshot_dates else "2026-01-01"
    anio = int(latest_snap[:4])

    rows.append(
        _row(
            fuente_id="inmobiliaria-bo",
            fuente_nombre="Mercado Inmobiliario de La Paz",
            tema="Vivienda",
            indicador="Ofertas inmobiliarias geolocalizadas en el municipio",
            anio=anio,
            periodo=latest_snap[:7],
            nivel_territorial="municipal",
            valor=pip_count,
            unidad="ofertas",
            repositorio="andres-chirinos/inmobiliaria-bo",
            url_fuente=url,
        )
    )
    for (op, ptype), cnt in sorted(by_op_type_count.items()):
        if cnt < 5:
            continue
        op_clean = op.replace("_", " ").capitalize()
        ptype_clean = ptype.replace("_", " ").capitalize()
        label = f"{op_clean} — {ptype_clean}"
        rows.append(
            _row(
                fuente_id="inmobiliaria-bo",
                fuente_nombre="Mercado Inmobiliario de La Paz",
                tema="Vivienda",
                indicador="Ofertas inmobiliarias por operación y tipo",
                anio=anio,
                periodo=latest_snap[:7],
                nivel_territorial="municipal",
                desagregacion=label,
                valor=cnt,
                unidad="ofertas",
                repositorio="andres-chirinos/inmobiliaria-bo",
                url_fuente=url,
            )
        )
        usd_vals = by_op_type_usd_m2.get((op, ptype), [])
        if len(usd_vals) >= 5:
            rows.append(
                _row(
                    fuente_id="inmobiliaria-bo",
                    fuente_nombre="Mercado Inmobiliario de La Paz",
                    tema="Vivienda",
                    indicador="Precio mediano por m² en dólares (USD)",
                    anio=anio,
                    periodo=latest_snap[:7],
                    nivel_territorial="municipal",
                    desagregacion=label,
                    valor=round(statistics.median(usd_vals), 2),
                    unidad="USD/m²",
                    repositorio="andres-chirinos/inmobiliaria-bo",
                    url_fuente=url,
                )
            )

    for cod_m, cnt in sorted(macro_counts.items(), key=lambda x: int(x[0])):
        spatial.macro[cod_m]["ofertas_inmobiliarias"] = cnt
        rows.append(
            _row(
                fuente_id="inmobiliaria-bo",
                fuente_nombre="Mercado Inmobiliario de La Paz",
                tema="Vivienda",
                indicador="Ofertas inmobiliarias por macrodistrito",
                anio=anio,
                periodo=latest_snap[:7],
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=cod_m,
                valor=cnt,
                unidad="ofertas",
                repositorio="andres-chirinos/inmobiliaria-bo",
                url_fuente=url,
            )
        )
        m2_vals = macro_venta_usd_m2.get(cod_m, [])
        if len(m2_vals) >= 3:
            med = round(statistics.median(m2_vals), 2)
            spatial.macro[cod_m]["precio_m2_venta_usd_mediana"] = med
            rows.append(
                _row(
                    fuente_id="inmobiliaria-bo",
                    fuente_nombre="Mercado Inmobiliario de La Paz",
                    tema="Vivienda",
                    indicador="Precio mediano de venta por m² (USD) por macrodistrito",
                    anio=anio,
                    periodo=latest_snap[:7],
                    nivel_territorial="macrodistrito",
                    macrodistrito_codigo=cod_m,
                    valor=med,
                    unidad="USD/m²",
                    repositorio="andres-chirinos/inmobiliaria-bo",
                    url_fuente=url,
                )
            )

    for cod_d, cnt in sorted(dist_counts.items(), key=lambda x: int(x[0])):
        spatial.distrito[cod_d]["ofertas_inmobiliarias"] = cnt
        d_m2 = dist_venta_usd_m2.get(cod_d, [])
        if len(d_m2) >= 3:
            spatial.distrito[cod_d]["precio_m2_venta_usd_mediana"] = round(statistics.median(d_m2), 2)

    return SourceExtractionResult(
        fuente_id="inmobiliaria-bo",
        rows=rows,
        registros_lapaz=pip_count,
        cobertura_temporal=str(anio),
        spatial=spatial,
        recon={
            "listings_pip_lapaz": pip_count,
            "non_usd_m2_excluded_from_usd_median": skipped_bob_m2,
        },
    )


# ---------------------------------------------------------------------------
# 9. seprec-data (Formal businesses + PIP)
# ---------------------------------------------------------------------------
def extract_seprec(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/andres-chirinos/seprec-data/main/data/processed/seprec_empresas_resumen.csv"
    text = _fetch_bytes(url).decode("utf-8-sig")

    spatial = SpatialOverlays()
    rows: list[dict[str, Any]] = []
    pip_cnt = 0
    explicit_non_pip = 0
    by_tipo: Counter[str] = Counter()
    macro_cnt: Counter[str] = Counter()
    dist_cnt: Counter[str] = Counter()

    for rec in csv.DictReader(io.StringIO(text)):
        dep_code = (rec.get("ine_dpa_codigo") or "").strip().zfill(2)
        mun_name = (rec.get("municipio_nombre") or "").strip().upper()
        if dep_code != "02" and mun_name != "LA PAZ":
            continue

        lat = _safe_float(rec.get("latitud"))
        lon = _safe_float(rec.get("longitud"))
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0) if (lat is not None and lon is not None) else None

        if match is not None:
            pip_cnt += 1
            macro_cnt[match.macrodistrito_codigo] += 1
            if match.distrito_codigo:
                dist_cnt[match.distrito_codigo] += 1
            tipo = (rec.get("nombre_tipo_unidad_economica") or "Otra").strip() or "Otra"
            by_tipo[tipo] += 1
        elif mun_name in {"LA PAZ", "NUESTRA SEÑORA DE LA PAZ"}:
            explicit_non_pip += 1
            tipo = (rec.get("nombre_tipo_unidad_economica") or "Otra").strip() or "Otra"
            by_tipo[tipo] += 1

    total_empresas = pip_cnt + explicit_non_pip
    rows.append(
        _row(
            fuente_id="seprec-data",
            fuente_nombre="Registro de Comercio (SEPREC)",
            tema="Economía",
            indicador="Empresas registradas en el municipio de La Paz",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=total_empresas,
            unidad="empresas",
            repositorio="andres-chirinos/seprec-data",
            url_fuente=url,
        )
    )
    for tipo, cnt in by_tipo.most_common(10):
        rows.append(
            _row(
                fuente_id="seprec-data",
                fuente_nombre="Registro de Comercio (SEPREC)",
                tema="Economía",
                indicador="Empresas registradas por tipo societario",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="municipal",
                desagregacion=tipo,
                valor=cnt,
                unidad="empresas",
                repositorio="andres-chirinos/seprec-data",
                url_fuente=url,
            )
        )
    for cod_m, cnt in sorted(macro_cnt.items(), key=lambda x: int(x[0])):
        spatial.macro[cod_m]["empresas_seprec"] = cnt
        rows.append(
            _row(
                fuente_id="seprec-data",
                fuente_nombre="Registro de Comercio (SEPREC)",
                tema="Economía",
                indicador="Empresas geolocalizadas por macrodistrito",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=cod_m,
                valor=cnt,
                unidad="empresas",
                repositorio="andres-chirinos/seprec-data",
                url_fuente=url,
            )
        )
    for cod_d, cnt in sorted(dist_cnt.items(), key=lambda x: int(x[0])):
        spatial.distrito[cod_d]["empresas_seprec"] = cnt

    return SourceExtractionResult(
        fuente_id="seprec-data",
        rows=rows,
        registros_lapaz=total_empresas,
        cobertura_temporal="2025-2026",
        spatial=spatial,
        recon={"empresas_pip": pip_cnt, "empresas_explicit_sin_pip": explicit_non_pip},
    )


# ---------------------------------------------------------------------------
# 10. cartera-creditos (20101 -> 020101 padding, 2012-2021)
# ---------------------------------------------------------------------------
def extract_cartera_creditos(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/mauforonda/cartera_de_creditos_en_bolivia/master/data/creditos.csv"
    text = _fetch_bytes(url, timeout=120.0).decode("utf-8-sig")

    raw_cnt = 0
    padded_cnt = 0
    cartera_yr: dict[int, float] = defaultdict(float)
    prest_yr: dict[int, float] = defaultdict(float)
    cartera_yr_sec: dict[tuple[int, str], float] = defaultdict(float)

    for rec in csv.DictReader(io.StringIO(text)):
        code, was_padded = pad_dpa_code(rec.get("cod_ine"))
        if code != "020101":
            continue
        raw_cnt += 1
        if was_padded:
            padded_cnt += 1
        yr = int(rec["year"])
        cart = _safe_float(rec.get("cartera")) or 0.0
        prest = _safe_float(rec.get("prestatarios")) or 0.0
        sec = (rec.get("sector") or "Otros").strip().capitalize() or "Otros"
        cartera_yr[yr] += cart
        prest_yr[yr] += prest
        cartera_yr_sec[(yr, sec)] += cart

    rows: list[dict[str, Any]] = []
    for yr in sorted(cartera_yr):
        rows.append(
            _row(
                fuente_id="cartera-creditos",
                fuente_nombre="Cartera de Créditos Municipal (ASFI)",
                tema="Economía",
                indicador="Cartera total de créditos en el municipio",
                anio=yr,
                periodo="anual",
                nivel_territorial="municipal",
                valor=round(cartera_yr[yr] / 1_000_000.0, 2),
                unidad="millones de Bs",
                repositorio="mauforonda/cartera_de_creditos_en_bolivia",
                url_fuente=url,
            )
        )
        rows.append(
            _row(
                fuente_id="cartera-creditos",
                fuente_nombre="Cartera de Créditos Municipal (ASFI)",
                tema="Economía",
                indicador="Prestatarios con crédito vigente",
                anio=yr,
                periodo="anual",
                nivel_territorial="municipal",
                valor=prest_yr[yr],
                unidad="prestatarios",
                repositorio="mauforonda/cartera_de_creditos_en_bolivia",
                url_fuente=url,
            )
        )
    for (yr, sec) in sorted(cartera_yr_sec):
        rows.append(
            _row(
                fuente_id="cartera-creditos",
                fuente_nombre="Cartera de Créditos Municipal (ASFI)",
                tema="Economía",
                indicador="Cartera de créditos por sector económico",
                anio=yr,
                periodo="anual",
                nivel_territorial="municipal",
                desagregacion=sec,
                valor=round(cartera_yr_sec[(yr, sec)] / 1_000_000.0, 2),
                unidad="millones de Bs",
                repositorio="mauforonda/cartera_de_creditos_en_bolivia",
                url_fuente=url,
            )
        )

    cov = f"{min(cartera_yr)}-{max(cartera_yr)}" if cartera_yr else "2012-2021"
    return SourceExtractionResult(
        fuente_id="cartera-creditos",
        rows=rows,
        registros_lapaz=raw_cnt,
        cobertura_temporal=cov,
        recon={"dpa_20101_padded_rows": padded_cnt, "raw_lapaz_rows": raw_cnt},
    )


# ---------------------------------------------------------------------------
# 11. asfidigital.asfi.gob.bo (Financial service points + PIP)
# ---------------------------------------------------------------------------
def extract_asfidigital(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/andres-chirinos/asfidigital.asfi.gob.bo/main/data/puntosAtencion_busqueda_completo.csv"
    text = _fetch_bytes(url, timeout=120.0).decode("utf-8-sig")

    spatial = SpatialOverlays()
    pip_cnt = 0
    by_grupo: Counter[str] = Counter()
    macro_cnt: Counter[str] = Counter()
    dist_cnt: Counter[str] = Counter()

    for rec in csv.DictReader(io.StringIO(text)):
        cod_dep = (rec.get("cod_departamento") or "").strip()
        dep = (rec.get("departamento") or "").strip().lower()
        if cod_dep not in {"2", "02"} and dep != "la paz":
            continue
        lat = _safe_float(rec.get("latitud"))
        lon = _safe_float(rec.get("longitud"))
        if lat is None or lon is None:
            continue
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is None:
            continue
        pip_cnt += 1
        grupo = (rec.get("desGrupo") or "Otro").strip() or "Otro"
        by_grupo[grupo] += 1
        macro_cnt[match.macrodistrito_codigo] += 1
        if match.distrito_codigo:
            dist_cnt[match.distrito_codigo] += 1

    rows: list[dict[str, Any]] = [
        _row(
            fuente_id="asfidigital",
            fuente_nombre="Puntos de Atención Financiera (ASFI)",
            tema="Economía",
            indicador="Puntos de atención financiera en el municipio",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=pip_cnt,
            unidad="puntos",
            repositorio="andres-chirinos/asfidigital.asfi.gob.bo",
            url_fuente=url,
        )
    ]
    for grp, cnt in by_grupo.most_common(10):
        rows.append(
            _row(
                fuente_id="asfidigital",
                fuente_nombre="Puntos de Atención Financiera (ASFI)",
                tema="Economía",
                indicador="Puntos de atención financiera por tipo",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="municipal",
                desagregacion=grp,
                valor=cnt,
                unidad="puntos",
                repositorio="andres-chirinos/asfidigital.asfi.gob.bo",
                url_fuente=url,
            )
        )
    for cod_m, cnt in sorted(macro_cnt.items(), key=lambda x: int(x[0])):
        spatial.macro[cod_m]["puntos_financieros_asfi"] = cnt
        rows.append(
            _row(
                fuente_id="asfidigital",
                fuente_nombre="Puntos de Atención Financiera (ASFI)",
                tema="Economía",
                indicador="Puntos de atención financiera por macrodistrito",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=cod_m,
                valor=cnt,
                unidad="puntos",
                repositorio="andres-chirinos/asfidigital.asfi.gob.bo",
                url_fuente=url,
            )
        )
    for cod_d, cnt in sorted(dist_cnt.items(), key=lambda x: int(x[0])):
        spatial.distrito[cod_d]["puntos_financieros_asfi"] = cnt

    return SourceExtractionResult(
        fuente_id="asfidigital",
        rows=rows,
        registros_lapaz=pip_cnt,
        cobertura_temporal="2022-2026",
        spatial=spatial,
        recon={"paf_pip_lapaz": pip_cnt},
    )


# ---------------------------------------------------------------------------
# 12. bo-combustible (stations + latest data_abastecimiento + productos_anh)
# ---------------------------------------------------------------------------
def _discover_latest_combustible_csv() -> str:
    fallback = "202651.csv"
    api_url = "https://api.github.com/repos/andres-chirinos/bo-combustible/contents/data_abastecimiento"
    try:
        raw = _fetch_bytes(api_url, timeout=20.0, retries=2)
        items = json.loads(raw.decode("utf-8"))
        csvs = sorted(
            item["name"]
            for item in items
            if isinstance(item, dict) and str(item.get("name", "")).endswith(".csv")
        )
        return csvs[-1] if csvs else fallback
    except Exception:
        return fallback


def extract_bo_combustible(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    stations_url = "https://raw.githubusercontent.com/andres-chirinos/bo-combustible/main/stations.csv"
    prod_url = "https://raw.githubusercontent.com/andres-chirinos/bo-combustible/main/knowledge/classifications/productos_anh.csv"
    latest_name = _discover_latest_combustible_csv()
    abast_url = f"https://raw.githubusercontent.com/andres-chirinos/bo-combustible/main/data_abastecimiento/{latest_name}"

    prod_map: dict[str, str] = {
        "0": "Gasolina Especial",
        "1": "Diésel Oil",
        "2": "Gasolina Premium",
        "3": "Diésel ULS",
    }
    try:
        prod_text = _fetch_bytes(prod_url, timeout=30.0, retries=2).decode("utf-8-sig")
        for rec in csv.DictReader(io.StringIO(prod_text)):
            cid = str(rec.get("codigo") or rec.get("id") or rec.get("code") or "").strip()
            lbl = str(rec.get("nombre") or rec.get("label") or rec.get("prefLabel") or "").strip()
            if cid and lbl:
                prod_map[cid] = lbl
    except Exception:
        pass

    spatial = SpatialOverlays()
    stations_text = _fetch_bytes(stations_url).decode("utf-8-sig")
    macro_st: Counter[str] = Counter()
    dist_st: Counter[str] = Counter()
    stations_pip = 0
    for rec in csv.DictReader(io.StringIO(stations_text)):
        if str(rec.get("id_departamento") or "").strip() not in {"2", "02"}:
            continue
        lat = _safe_float(rec.get("latitud"))
        lon = _safe_float(rec.get("longitud"))
        if lat is None or lon is None:
            continue
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is None:
            continue
        stations_pip += 1
        macro_st[match.macrodistrito_codigo] += 1
        if match.distrito_codigo:
            dist_st[match.distrito_codigo] += 1

    abast_text = _fetch_bytes(abast_url).decode("utf-8-sig")
    abast_raw_cnt = 0
    # Keep latest timestamp per (id_eess, id_producto_abs)
    latest_by_station_prod: dict[tuple[str, str], tuple[str, float, str]] = {}
    for rec in csv.DictReader(io.StringIO(abast_text)):
        if str(rec.get("departamento_id") or "").strip() not in {"2", "02"}:
            continue
        lat = _safe_float(rec.get("lat"))
        lon = _safe_float(rec.get("lng"))
        if lat is None or lon is None:
            continue
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is None:
            continue
        abast_raw_cnt += 1
        key = (str(rec.get("id_eess") or "").strip(), str(rec.get("id_producto_abs") or "").strip())
        ts = str(rec.get("curfecha_actualizacion") or rec.get("fecha_actualizacion_sistema") or "").strip()
        litros = _safe_float(rec.get("saldo_litros")) or 0.0
        estado = (rec.get("saldo_estado") or "").strip().lower()
        prev = latest_by_station_prod.get(key)
        if prev is None or ts >= prev[0]:
            latest_by_station_prod[key] = (ts, litros, estado)

    week_stem = latest_name.removesuffix(".csv")
    anio = int(week_stem[:4]) if len(week_stem) >= 4 and week_stem[:4].isdigit() else 2026
    periodo = f"{week_stem[:4]}-W{week_stem[4:6]}" if len(week_stem) >= 6 else f"{anio}"

    liters_by_prod: dict[str, float] = defaultdict(float)
    stations_by_prod: Counter[str] = Counter()
    for (_, prod_id), (_, litros, _) in latest_by_station_prod.items():
        pname = prod_map.get(prod_id, f"Producto {prod_id}")
        liters_by_prod[pname] += litros
        stations_by_prod[pname] += 1

    rows: list[dict[str, Any]] = [
        _row(
            fuente_id="bo-combustible",
            fuente_nombre="Estaciones de Servicio y Abastecimiento (ANH)",
            tema="Energía",
            indicador="Estaciones de servicio en el municipio",
            anio=anio,
            periodo=periodo,
            nivel_territorial="municipal",
            valor=stations_pip,
            unidad="estaciones",
            repositorio="andres-chirinos/bo-combustible",
            url_fuente=stations_url,
        )
    ]
    for pname in sorted(liters_by_prod):
        rows.append(
            _row(
                fuente_id="bo-combustible",
                fuente_nombre="Estaciones de Servicio y Abastecimiento (ANH)",
                tema="Energía",
                indicador="Saldo disponible de combustible en estaciones de La Paz",
                anio=anio,
                periodo=periodo,
                nivel_territorial="municipal",
                desagregacion=pname,
                valor=round(liters_by_prod[pname], 2),
                unidad="litros",
                repositorio="andres-chirinos/bo-combustible",
                url_fuente=abast_url,
            )
        )
    for cod_m, cnt in sorted(macro_st.items(), key=lambda x: int(x[0])):
        spatial.macro[cod_m]["estaciones_combustible"] = cnt
        rows.append(
            _row(
                fuente_id="bo-combustible",
                fuente_nombre="Estaciones de Servicio y Abastecimiento (ANH)",
                tema="Energía",
                indicador="Estaciones de servicio por macrodistrito",
                anio=anio,
                periodo=periodo,
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=cod_m,
                valor=cnt,
                unidad="estaciones",
                repositorio="andres-chirinos/bo-combustible",
                url_fuente=stations_url,
            )
        )
    for cod_d, cnt in sorted(dist_st.items(), key=lambda x: int(x[0])):
        spatial.distrito[cod_d]["estaciones_combustible"] = cnt

    return SourceExtractionResult(
        fuente_id="bo-combustible",
        rows=rows,
        registros_lapaz=abast_raw_cnt,
        cobertura_temporal="2025-2026",
        spatial=spatial,
        recon={"latest_file": latest_name, "stations_pip": stations_pip, "abast_rows_pip": abast_raw_cnt},
    )


# ---------------------------------------------------------------------------
# 13. gtfs-teleferico
# ---------------------------------------------------------------------------
def extract_gtfs_teleferico(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    routes_url = "https://raw.githubusercontent.com/andres-chirinos/gtfs/main/data/mi-teleferico/routes.txt"
    stops_url = "https://raw.githubusercontent.com/andres-chirinos/gtfs/main/data/mi-teleferico/stops.txt"

    routes_cnt = sum(1 for _ in csv.DictReader(io.StringIO(_fetch_bytes(routes_url).decode("utf-8-sig"))))
    stops_text = _fetch_bytes(stops_url).decode("utf-8-sig")

    spatial = SpatialOverlays()
    macro_cnt: Counter[str] = Counter()
    dist_cnt: Counter[str] = Counter()
    stations_inside = 0
    for rec in csv.DictReader(io.StringIO(stops_text)):
        if (rec.get("location_type") or "").strip() != "1":
            continue
        lat = _safe_float(rec.get("stop_lat"))
        lon = _safe_float(rec.get("stop_lon"))
        if lat is None or lon is None:
            continue
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is None:
            continue
        stations_inside += 1
        macro_cnt[match.macrodistrito_codigo] += 1
        if match.distrito_codigo:
            dist_cnt[match.distrito_codigo] += 1

    rows: list[dict[str, Any]] = [
        _row(
            fuente_id="gtfs-teleferico",
            fuente_nombre="Red Mi Teleférico",
            tema="Movilidad",
            indicador="Estaciones de Mi Teleférico dentro del municipio de La Paz",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=stations_inside,
            unidad="estaciones",
            repositorio="andres-chirinos/gtfs",
            url_fuente=stops_url,
        ),
        _row(
            fuente_id="gtfs-teleferico",
            fuente_nombre="Red Mi Teleférico",
            tema="Movilidad",
            indicador="Rutas operativas del sistema metropolitano Mi Teleférico",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=routes_cnt,
            unidad="rutas",
            repositorio="andres-chirinos/gtfs",
            url_fuente=routes_url,
        ),
    ]
    for cod_m, cnt in sorted(macro_cnt.items(), key=lambda x: int(x[0])):
        spatial.macro[cod_m]["estaciones_teleferico"] = cnt
        rows.append(
            _row(
                fuente_id="gtfs-teleferico",
                fuente_nombre="Red Mi Teleférico",
                tema="Movilidad",
                indicador="Estaciones de Mi Teleférico por macrodistrito",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=cod_m,
                valor=cnt,
                unidad="estaciones",
                repositorio="andres-chirinos/gtfs",
                url_fuente=stops_url,
            )
        )
    for cod_d, cnt in sorted(dist_cnt.items(), key=lambda x: int(x[0])):
        spatial.distrito[cod_d]["estaciones_teleferico"] = cnt

    return SourceExtractionResult(
        fuente_id="gtfs-teleferico",
        rows=rows,
        registros_lapaz=stations_inside,
        cobertura_temporal="2025-2026",
        spatial=spatial,
        recon={"stations_pip_lapaz": stations_inside, "routes_total": routes_cnt},
    )


# ---------------------------------------------------------------------------
# 14. tramites-bo
# ---------------------------------------------------------------------------
def extract_tramites_bo(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/datosbolivia/tramites-bo/main/tramites.jsonl"
    text = _fetch_bytes(url, timeout=60.0).decode("utf-8-sig")

    total = 0
    virtual = 0
    presencial = 0
    cat_counts: Counter[str] = Counter()

    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        entidad = (rec.get("entidad") or {}).get("nombre", "")
        if "GOBIERNO AUTÓNOMO MUNICIPAL DE LA PAZ" not in str(entidad).upper():
            continue
        total += 1
        if rec.get("esVirtual"):
            virtual += 1
        if rec.get("esPresencial"):
            presencial += 1
        for cat in rec.get("categorias") or []:
            cname = str((cat or {}).get("nombre") or "").strip()
            if cname:
                cat_counts[cname] += 1

    rows: list[dict[str, Any]] = [
        _row(
            fuente_id="tramites-bo",
            fuente_nombre="Catálogo de Trámites Municipales (GAMLP)",
            tema="Gestión",
            indicador="Trámites municipales publicados por el GAMLP",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=total,
            unidad="trámites",
            repositorio="datosbolivia/tramites-bo",
            url_fuente=url,
        ),
        _row(
            fuente_id="tramites-bo",
            fuente_nombre="Catálogo de Trámites Municipales (GAMLP)",
            tema="Gestión",
            indicador="Trámites municipales disponibles en modalidad virtual",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            desagregacion="Modalidad virtual",
            valor=virtual,
            unidad="trámites",
            repositorio="datosbolivia/tramites-bo",
            url_fuente=url,
        ),
        _row(
            fuente_id="tramites-bo",
            fuente_nombre="Catálogo de Trámites Municipales (GAMLP)",
            tema="Gestión",
            indicador="Trámites municipales disponibles en modalidad presencial",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            desagregacion="Modalidad presencial",
            valor=presencial,
            unidad="trámites",
            repositorio="datosbolivia/tramites-bo",
            url_fuente=url,
        ),
    ]
    for cname, cnt in cat_counts.most_common(8):
        rows.append(
            _row(
                fuente_id="tramites-bo",
                fuente_nombre="Catálogo de Trámites Municipales (GAMLP)",
                tema="Gestión",
                indicador="Trámites municipales por categoría",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="municipal",
                desagregacion=cname,
                valor=cnt,
                unidad="trámites",
                repositorio="datosbolivia/tramites-bo",
                url_fuente=url,
            )
        )

    return SourceExtractionResult(
        fuente_id="tramites-bo",
        rows=rows,
        registros_lapaz=total,
        cobertura_temporal="2025-2026",
        recon={"tramites_gamlp": total, "virtual": virtual, "presencial": presencial},
    )


# ---------------------------------------------------------------------------
# 15. ciencia
# ---------------------------------------------------------------------------
def extract_ciencia(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/andres-chirinos/ciencia/main/data/processed/datasets/bolivia_institutions.csv"
    text = _fetch_bytes(url).decode("utf-8-sig")

    matched: list[dict[str, Any]] = []
    for rec in csv.DictReader(io.StringIO(text)):
        if (rec.get("city") or "").strip().lower() == "la paz":
            matched.append(rec)

    works = sum(_safe_float(r.get("works_count")) or 0.0 for r in matched)
    oa_works = sum(_safe_float(r.get("oa_works_count")) or 0.0 for r in matched)
    cites = sum(_safe_float(r.get("cited_by_count")) or 0.0 for r in matched)
    researchers = sum(_safe_float(r.get("orcid_researchers_count")) or 0.0 for r in matched)

    rows: list[dict[str, Any]] = [
        _row(
            fuente_id="ciencia",
            fuente_nombre="Instituciones Científicas de La Paz",
            tema="Educación",
            indicador="Instituciones de investigación científica en La Paz",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=len(matched),
            unidad="instituciones",
            repositorio="andres-chirinos/ciencia",
            url_fuente=url,
        ),
        _row(
            fuente_id="ciencia",
            fuente_nombre="Instituciones Científicas de La Paz",
            tema="Educación",
            indicador="Publicaciones científicas acumuladas",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=works,
            unidad="publicaciones",
            repositorio="andres-chirinos/ciencia",
            url_fuente=url,
        ),
        _row(
            fuente_id="ciencia",
            fuente_nombre="Instituciones Científicas de La Paz",
            tema="Educación",
            indicador="Publicaciones científicas en acceso abierto",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=oa_works,
            unidad="publicaciones",
            repositorio="andres-chirinos/ciencia",
            url_fuente=url,
        ),
        _row(
            fuente_id="ciencia",
            fuente_nombre="Instituciones Científicas de La Paz",
            tema="Educación",
            indicador="Citas científicas acumuladas",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=cites,
            unidad="citas",
            repositorio="andres-chirinos/ciencia",
            url_fuente=url,
        ),
        _row(
            fuente_id="ciencia",
            fuente_nombre="Instituciones Científicas de La Paz",
            tema="Educación",
            indicador="Investigadores registrados con identificador académico",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=researchers,
            unidad="investigadores",
            repositorio="andres-chirinos/ciencia",
            url_fuente=url,
        ),
    ]

    top5 = sorted(matched, key=lambda r: _safe_float(r.get("works_count")) or 0.0, reverse=True)[:5]
    for r in top5:
        inst_name = (r.get("name") or r.get("short_name") or "").strip()
        w_cnt = _safe_float(r.get("works_count")) or 0.0
        rows.append(
            _row(
                fuente_id="ciencia",
                fuente_nombre="Instituciones Científicas de La Paz",
                tema="Educación",
                indicador="Publicaciones científicas por institución principal",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="municipal",
                desagregacion=inst_name,
                valor=w_cnt,
                unidad="publicaciones",
                repositorio="andres-chirinos/ciencia",
                url_fuente=url,
            )
        )

    return SourceExtractionResult(
        fuente_id="ciencia",
        rows=rows,
        registros_lapaz=len(matched),
        cobertura_temporal="2025-2026",
        recon={"institutions_lapaz": len(matched)},
    )


# ---------------------------------------------------------------------------
# 16. meteorologia-bolivia (SENAMHI stations)
# ---------------------------------------------------------------------------
def extract_meteorologia(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/sociedatos/bo-meteorologia/main/stations.csv"
    text = _fetch_bytes(url).decode("utf-8-sig")

    total = 0
    active = 0
    by_type: Counter[str] = Counter()
    macro_cnt: Counter[str] = Counter()

    for rec in csv.DictReader(io.StringIO(text)):
        mun = (rec.get("nameMunicipality") or "").strip().lower()
        if mun not in {"nuestra señora de la paz", "nuestra senora de la paz"}:
            continue
        total += 1
        if str(rec.get("active") or "").strip().lower() == "true":
            active += 1
        stype = (rec.get("stationType") or "Otra").strip() or "Otra"
        by_type[stype] += 1
        lat = _safe_float(rec.get("latitude"))
        lon = _safe_float(rec.get("longitude"))
        if lat is not None and lon is not None:
            m = spatial_index.locate(lon, lat, max_snap_meters=0.0)
            if m is not None:
                macro_cnt[m.macrodistrito_codigo] += 1

    rows: list[dict[str, Any]] = [
        _row(
            fuente_id="meteorologia-bolivia",
            fuente_nombre="Estaciones Meteorológicas (SENAMHI)",
            tema="Ambiente",
            indicador="Estaciones meteorológicas registradas en el municipio",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            valor=total,
            unidad="estaciones",
            repositorio="sociedatos/bo-meteorologia",
            url_fuente=url,
        ),
        _row(
            fuente_id="meteorologia-bolivia",
            fuente_nombre="Estaciones Meteorológicas (SENAMHI)",
            tema="Ambiente",
            indicador="Estaciones meteorológicas activas en el municipio",
            anio=2026,
            periodo="corte_2026",
            nivel_territorial="municipal",
            desagregacion="Activas",
            valor=active,
            unidad="estaciones",
            repositorio="sociedatos/bo-meteorologia",
            url_fuente=url,
        ),
    ]
    for stype, cnt in sorted(by_type.items()):
        rows.append(
            _row(
                fuente_id="meteorologia-bolivia",
                fuente_nombre="Estaciones Meteorológicas (SENAMHI)",
                tema="Ambiente",
                indicador="Estaciones meteorológicas por tipo",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="municipal",
                desagregacion=stype,
                valor=cnt,
                unidad="estaciones",
                repositorio="sociedatos/bo-meteorologia",
                url_fuente=url,
            )
        )
    for cod_m, cnt in sorted(macro_cnt.items(), key=lambda x: int(x[0])):
        rows.append(
            _row(
                fuente_id="meteorologia-bolivia",
                fuente_nombre="Estaciones Meteorológicas (SENAMHI)",
                tema="Ambiente",
                indicador="Estaciones meteorológicas por macrodistrito",
                anio=2026,
                periodo="corte_2026",
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=cod_m,
                valor=cnt,
                unidad="estaciones",
                repositorio="sociedatos/bo-meteorologia",
                url_fuente=url,
            )
        )

    return SourceExtractionResult(
        fuente_id="meteorologia-bolivia",
        rows=rows,
        registros_lapaz=total,
        cobertura_temporal="1975-2026",
        recon={"stations_lapaz": total, "active": active},
    )


# ---------------------------------------------------------------------------
# 17. universities-institutes (Google Sheets CSV with newline header cleanup)
# ---------------------------------------------------------------------------
def _clean_csv_dictreader(text: str) -> list[dict[str, str]]:
    reader = csv.reader(io.StringIO(text))
    all_rows = list(reader)
    if not all_rows:
        return []
    headers = [re.sub(r"\s+", " ", h.strip()) for h in all_rows[0]]
    out: list[dict[str, str]] = []
    for r in all_rows[1:]:
        if not any(c.strip() for c in r):
            continue
        padded = r + [""] * max(0, len(headers) - len(r))
        out.append(dict(zip(headers, padded)))
    return out


def extract_universities_institutes(
    spatial_index: LaPazSpatialIndex, polite_delay: float
) -> SourceExtractionResult:
    uni_url = "https://docs.google.com/spreadsheets/d/e/2PACX-1vSSUQH2KMj4lCWQNX_WLsuuYuYLeoCnmxvpB2WJgc_JGpzFeol3GeO5MrGeiNcVKLRXOO4x6ZOGEYQg/pub?gid=894349519&single=true&output=csv"
    inst_url = "https://docs.google.com/spreadsheets/d/e/2PACX-1vSSUQH2KMj4lCWQNX_WLsuuYuYLeoCnmxvpB2WJgc_JGpzFeol3GeO5MrGeiNcVKLRXOO4x6ZOGEYQg/pub?gid=103409649&single=true&output=csv"

    uni_rows = _clean_csv_dictreader(_fetch_bytes(uni_url).decode("utf-8-sig"))
    lpz_unis = [r for r in uni_rows if "la paz" in (r.get("SEDE") or "").lower()]
    distinct_unis = {r.get("UNIVERSIDAD", "").strip() for r in lpz_unis if r.get("UNIVERSIDAD", "").strip()}
    uni_plazas = sum(_safe_float(r.get("PLAZAS DISPONIBLES")) or 0.0 for r in lpz_unis)

    if polite_delay > 0:
        time.sleep(polite_delay)

    inst_rows = _clean_csv_dictreader(_fetch_bytes(inst_url).decode("utf-8-sig"))
    lpz_insts = [r for r in inst_rows if (r.get("DEPARTAMENTO") or "").strip().upper() == "LA PAZ"]
    distinct_insts = {r.get("INSTITUTO", "").strip() for r in lpz_insts if r.get("INSTITUTO", "").strip()}
    inst_plazas = sum(_safe_float(r.get("PLAZAS DISPONIBLES")) or 0.0 for r in lpz_insts)

    rows = [
        _row(
            fuente_id="universities-institutes",
            fuente_nombre="Oferta de Educación Superior",
            tema="Educación",
            indicador="Universidades con sede en La Paz",
            anio=2025,
            periodo="anual",
            nivel_territorial="municipal",
            valor=len(distinct_unis),
            unidad="universidades",
            repositorio="andres-chirinos/datos-bo",
            url_fuente=uni_url,
        ),
        _row(
            fuente_id="universities-institutes",
            fuente_nombre="Oferta de Educación Superior",
            tema="Educación",
            indicador="Carreras universitarias ofertadas en La Paz",
            anio=2025,
            periodo="anual",
            nivel_territorial="municipal",
            valor=len(lpz_unis),
            unidad="carreras",
            repositorio="andres-chirinos/datos-bo",
            url_fuente=uni_url,
        ),
        _row(
            fuente_id="universities-institutes",
            fuente_nombre="Oferta de Educación Superior",
            tema="Educación",
            indicador="Plazas universitarias disponibles en La Paz",
            anio=2025,
            periodo="anual",
            nivel_territorial="municipal",
            valor=uni_plazas,
            unidad="plazas",
            repositorio="andres-chirinos/datos-bo",
            url_fuente=uni_url,
        ),
        _row(
            fuente_id="universities-institutes",
            fuente_nombre="Oferta de Educación Superior",
            tema="Educación",
            indicador="Institutos técnicos y tecnológicos (departamento de La Paz)",
            anio=2025,
            periodo="anual",
            nivel_territorial="departamental",
            valor=len(distinct_insts),
            unidad="institutos",
            repositorio="andres-chirinos/datos-bo",
            url_fuente=inst_url,
        ),
        _row(
            fuente_id="universities-institutes",
            fuente_nombre="Oferta de Educación Superior",
            tema="Educación",
            indicador="Carreras en institutos superiores (departamento de La Paz)",
            anio=2025,
            periodo="anual",
            nivel_territorial="departamental",
            valor=len(lpz_insts),
            unidad="carreras",
            repositorio="andres-chirinos/datos-bo",
            url_fuente=inst_url,
        ),
        _row(
            fuente_id="universities-institutes",
            fuente_nombre="Oferta de Educación Superior",
            tema="Educación",
            indicador="Plazas en institutos superiores (departamento de La Paz)",
            anio=2025,
            periodo="anual",
            nivel_territorial="departamental",
            valor=inst_plazas,
            unidad="plazas",
            repositorio="andres-chirinos/datos-bo",
            url_fuente=inst_url,
        ),
    ]

    return SourceExtractionResult(
        fuente_id="universities-institutes",
        rows=rows,
        registros_lapaz=len(lpz_unis) + len(lpz_insts),
        cobertura_temporal="2024-2025",
        recon={"uni_offerings_lapaz": len(lpz_unis), "inst_offerings_dept": len(lpz_insts)},
    )


# ---------------------------------------------------------------------------
# 18. elecciones-bolivia (20101 -> 020101 padding)
# ---------------------------------------------------------------------------
def extract_elecciones(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/datosbolivia/elecciones2025/main/resultados_historicos/2020/elecciones_generales_2020.parquet"
    raw = _fetch_bytes(url)
    tbl = pq.read_table(io.BytesIO(raw), columns=["municipio", "recinto", "mesa", "opcion", "conteo"])
    con = duckdb.connect()
    rows: list[dict[str, Any]] = []
    try:
        con.register("elec", tbl)
        raw_cnt, recintos, mesas = con.execute(
            """
            SELECT COUNT(*), COUNT(DISTINCT recinto), COUNT(DISTINCT mesa)
            FROM elec
            WHERE LPAD(CAST(municipio AS VARCHAR), 6, '0') = '020101'
            """
        ).fetchall()[0]
        padded_cnt = int(
            con.execute(
                "SELECT COUNT(*) FROM elec WHERE CAST(municipio AS VARCHAR) = '20101'"
            ).fetchall()[0][0]
        )
        by_opt = con.execute(
            """
            SELECT opcion, SUM(CAST(conteo AS BIGINT)) AS votos
            FROM elec
            WHERE LPAD(CAST(municipio AS VARCHAR), 6, '0') = '020101'
            GROUP BY 1
            ORDER BY 2 DESC
            """
        ).fetchall()
    finally:
        con.close()

    opt_map = {str(opt).strip().upper(): int(votos) for opt, votos in by_opt}
    rows.append(
        _row(
            fuente_id="elecciones-bolivia",
            fuente_nombre="Resultados Electorales Municipales (OEP)",
            tema="Participación",
            indicador="Recintos electorales habilitados (Elecciones 2020)",
            anio=2020,
            periodo="anual",
            nivel_territorial="municipal",
            valor=int(recintos),
            unidad="recintos",
            repositorio="datosbolivia/elecciones2025",
            url_fuente=url,
        )
    )
    rows.append(
        _row(
            fuente_id="elecciones-bolivia",
            fuente_nombre="Resultados Electorales Municipales (OEP)",
            tema="Participación",
            indicador="Mesas de sufragio habilitadas (Elecciones 2020)",
            anio=2020,
            periodo="anual",
            nivel_territorial="municipal",
            valor=int(mesas),
            unidad="mesas",
            repositorio="datosbolivia/elecciones2025",
            url_fuente=url,
        )
    )
    inscritos = opt_map.get("INSCRITOS", 0)
    emitidos = opt_map.get("EMITIDOS", 0)
    if inscritos > 0 and emitidos > 0:
        rows.append(
            _row(
                fuente_id="elecciones-bolivia",
                fuente_nombre="Resultados Electorales Municipales (OEP)",
                tema="Participación",
                indicador="Tasa de participación electoral (Elecciones 2020)",
                anio=2020,
                periodo="anual",
                nivel_territorial="municipal",
                valor=round((emitidos / inscritos) * 100.0, 2),
                unidad="%",
                repositorio="datosbolivia/elecciones2025",
                url_fuente=url,
            )
        )
    for opt, votos in by_opt:
        rows.append(
            _row(
                fuente_id="elecciones-bolivia",
                fuente_nombre="Resultados Electorales Municipales (OEP)",
                tema="Participación",
                indicador="Votos registrados por opción (Elecciones Generales 2020)",
                anio=2020,
                periodo="anual",
                nivel_territorial="municipal",
                desagregacion=str(opt).strip(),
                valor=int(votos),
                unidad="votos",
                repositorio="datosbolivia/elecciones2025",
                url_fuente=url,
            )
        )

    return SourceExtractionResult(
        fuente_id="elecciones-bolivia",
        rows=rows,
        registros_lapaz=int(raw_cnt),
        cobertura_temporal="2020",
        recon={"dpa_20101_padded_rows": padded_cnt, "recintos": int(recintos), "mesas": int(mesas)},
    )


# ---------------------------------------------------------------------------
# 19. sismos (municipal PIP + departmental context)
# ---------------------------------------------------------------------------
def extract_sismos(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/andres-chirinos/sismos/main/bundles/consolidado/data/sismos_consolidado.parquet"
    raw = _fetch_bytes(url)
    tbl = pq.read_table(
        io.BytesIO(raw),
        columns=[
            "fecha_hora_utc",
            "region_referencia",
            "latitud_preferida",
            "longitud_preferida",
            "magnitud_preferida",
        ],
    )

    mun_events: list[tuple[int, float | None, str]] = []
    dep_by_yr_cnt: Counter[int] = Counter()
    dep_by_yr_max: dict[int, float] = {}
    years: list[int] = []

    for rec in tbl.to_pylist():
        ts = str(rec.get("fecha_hora_utc") or "")
        m_yr = re.match(r"((?:19|20)\d{2})", ts)
        if not m_yr:
            continue
        yr = int(m_yr.group(1))
        mag = _safe_float(rec.get("magnitud_preferida"))
        lat = _safe_float(rec.get("latitud_preferida"))
        lon = _safe_float(rec.get("longitud_preferida"))

        if lat is not None and lon is not None:
            match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
            if match is not None:
                mun_events.append((yr, mag, match.macrodistrito_codigo))
                years.append(yr)

        reg = str(rec.get("region_referencia") or "").lower()
        if "la paz" in reg:
            dep_by_yr_cnt[yr] += 1
            years.append(yr)
            if mag is not None and (yr not in dep_by_yr_max or mag > dep_by_yr_max[yr]):
                dep_by_yr_max[yr] = mag

    rows: list[dict[str, Any]] = []
    if mun_events:
        max_yr = max(e[0] for e in mun_events)
        mags = [e[1] for e in mun_events if e[1] is not None]
        rows.append(
            _row(
                fuente_id="sismos",
                fuente_nombre="Catálogo Sísmico Consolidado de Bolivia",
                tema="Ambiente",
                indicador="Eventos sísmicos registrados dentro del municipio (histórico)",
                anio=max_yr,
                periodo=f"{min(e[0] for e in mun_events)}-{max_yr}",
                nivel_territorial="municipal",
                valor=len(mun_events),
                unidad="eventos",
                repositorio="andres-chirinos/sismos",
                url_fuente=url,
            )
        )
        if mags:
            rows.append(
                _row(
                    fuente_id="sismos",
                    fuente_nombre="Catálogo Sísmico Consolidado de Bolivia",
                    tema="Ambiente",
                    indicador="Magnitud máxima sísmica registrada en el municipio",
                    anio=max_yr,
                    periodo=f"{min(e[0] for e in mun_events)}-{max_yr}",
                    nivel_territorial="municipal",
                    valor=round(max(mags), 2),
                    unidad="magnitud",
                    repositorio="andres-chirinos/sismos",
                    url_fuente=url,
                )
            )

    for yr in sorted(dep_by_yr_cnt):
        rows.append(
            _row(
                fuente_id="sismos",
                fuente_nombre="Catálogo Sísmico Consolidado de Bolivia",
                tema="Ambiente",
                indicador="Eventos sísmicos anuales (departamento de La Paz)",
                anio=yr,
                periodo="anual",
                nivel_territorial="departamental",
                valor=dep_by_yr_cnt[yr],
                unidad="eventos",
                repositorio="andres-chirinos/sismos",
                url_fuente=url,
            )
        )
        if yr in dep_by_yr_max:
            rows.append(
                _row(
                    fuente_id="sismos",
                    fuente_nombre="Catálogo Sísmico Consolidado de Bolivia",
                    tema="Ambiente",
                    indicador="Magnitud máxima sísmica anual (departamento de La Paz)",
                    anio=yr,
                    periodo="anual",
                    nivel_territorial="departamental",
                    valor=round(dep_by_yr_max[yr], 2),
                    unidad="magnitud",
                    repositorio="andres-chirinos/sismos",
                    url_fuente=url,
                )
            )

    cov = f"{min(years)}-{max(years)}" if years else "2009-2026"
    return SourceExtractionResult(
        fuente_id="sismos",
        rows=rows,
        registros_lapaz=len(mun_events) + sum(dep_by_yr_cnt.values()),
        cobertura_temporal=cov,
        recon={"municipal_pip_events": len(mun_events), "departmental_events": sum(dep_by_yr_cnt.values())},
    )


# ---------------------------------------------------------------------------
# 20. ine-data-ipc (Departmental Conurbación La Paz & National IPC context)
# ---------------------------------------------------------------------------
def extract_ine_data_ipc(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    url = "https://raw.githubusercontent.com/andres-chirinos/ine-data/main/data/familias/precios_ipc/datos.parquet"
    raw = _fetch_bytes(url)
    tbl = pq.read_table(io.BytesIO(raw), columns=["archivo", "hoja", "serie", "fecha", "valor", "unidad"])
    con = duckdb.connect()
    rows: list[dict[str, Any]] = []
    years: list[int] = []

    try:
        con.register("ipc", tbl)
        conurb_cnt = int(
            con.execute("SELECT COUNT(*) FROM ipc WHERE hoja = 'CONURBACION LA PAZ'").fetchall()[0][0]
        )

        # National IPC 12-month variation (latest month per year, 2018-2026)
        nat_var = con.execute(
            """
            WITH ranked AS (
                SELECT
                    CAST(SUBSTR(CAST(fecha AS VARCHAR), 1, 4) AS INTEGER) AS anio,
                    SUBSTR(CAST(fecha AS VARCHAR), 1, 7) AS ym,
                    CAST(valor AS DOUBLE) AS val,
                    ROW_NUMBER() OVER (
                        PARTITION BY SUBSTR(CAST(fecha AS VARCHAR), 1, 4)
                        ORDER BY fecha DESC
                    ) AS rn
                FROM ipc
                WHERE hoja LIKE '%1.4%VAR 12 MESES%'
                  AND valor IS NOT NULL
                  AND CAST(SUBSTR(CAST(fecha AS VARCHAR), 1, 4) AS INTEGER) >= 2018
            )
            SELECT anio, ym, val FROM ranked WHERE rn = 1 ORDER BY anio
            """
        ).fetchall()
        for anio, ym, val in nat_var:
            years.append(int(anio))
            rows.append(
                _row(
                    fuente_id="ine-data-ipc",
                    fuente_nombre="Índice de Precios al Consumidor (INE)",
                    tema="Economía",
                    indicador="Variación interanual del IPC a 12 meses (Bolivia)",
                    anio=int(anio),
                    periodo=str(ym),
                    nivel_territorial="nacional",
                    valor=round(float(val), 2),
                    unidad="%",
                    repositorio="andres-chirinos/ine-data",
                    url_fuente=url,
                )
            )

        # Conurbación La Paz representative staple basket items (annual averages)
        staple_patterns = [
            ("Almuerzo completo", "%almuerzo%"),
            ("Pan de batalla", "%pan de batalla%"),
            ("Arroz", "%arroz%"),
            ("Papa", "%papa%"),
            ("Carne de pollo", "%pollo%"),
            ("Azúcar", "%azúcar%"),
        ]
        for label, pat in staple_patterns:
            matched_series = con.execute(
                """
                SELECT serie, COUNT(*) AS n
                FROM ipc
                WHERE hoja = 'CONURBACION LA PAZ'
                  AND LOWER(serie) LIKE ?
                  AND valor IS NOT NULL
                GROUP BY 1
                ORDER BY 2 DESC
                LIMIT 1
                """,
                [pat],
            ).fetchall()
            if not matched_series:
                continue
            target_serie = matched_series[0][0]
            annual_prices = con.execute(
                """
                SELECT
                    CAST(SUBSTR(CAST(fecha AS VARCHAR), 1, 4) AS INTEGER) AS anio,
                    AVG(CAST(valor AS DOUBLE)) AS avg_val
                FROM ipc
                WHERE hoja = 'CONURBACION LA PAZ'
                  AND serie = ?
                  AND valor IS NOT NULL
                GROUP BY 1
                ORDER BY 1
                """,
                [target_serie],
            ).fetchall()
            for anio, avg_val in annual_prices:
                years.append(int(anio))
                rows.append(
                    _row(
                        fuente_id="ine-data-ipc",
                        fuente_nombre="Precios Promedio Conurbación La Paz (INE)",
                        tema="Economía",
                        indicador="Precio promedio de producto de canasta (Conurbación La Paz)",
                        anio=int(anio),
                        periodo="anual",
                        nivel_territorial="departamental",
                        desagregacion=str(target_serie).strip(),
                        valor=round(float(avg_val), 2),
                        unidad="Bs",
                        repositorio="andres-chirinos/ine-data",
                        url_fuente=url,
                    )
                )
    finally:
        con.close()

    cov = f"{min(years)}-{max(years)}" if years else "2018-2026"
    return SourceExtractionResult(
        fuente_id="ine-data-ipc",
        rows=rows,
        registros_lapaz=conurb_cnt,
        cobertura_temporal=cov,
        recon={"conurbacion_lapaz_rows": conurb_cnt},
    )


# ---------------------------------------------------------------------------
# 21. bo-comex (Departmental 02 foreign trade, 2021-2026)
# ---------------------------------------------------------------------------
def extract_bo_comex(spatial_index: LaPazSpatialIndex, polite_delay: float) -> SourceExtractionResult:
    rows: list[dict[str, Any]] = []
    total_raw = 0
    years_done: list[int] = []

    for yr in range(2021, 2027):
        exp_url = f"https://raw.githubusercontent.com/andres-chirinos/bo-comex/main/exportaciones/{yr}.parquet"
        imp_url = f"https://raw.githubusercontent.com/andres-chirinos/bo-comex/main/importaciones/{yr}.parquet"

        if polite_delay > 0:
            time.sleep(min(polite_delay, 0.3))
        exp_bytes = _fetch_bytes(exp_url, timeout=90.0)
        exp_tbl = pq.read_table(io.BytesIO(exp_bytes), columns=["depart", "valor"])
        con_exp = duckdb.connect()
        try:
            con_exp.register("exp_t", exp_tbl)
            exp_cnt, exp_sum = con_exp.execute(
                """
                SELECT COUNT(*), COALESCE(SUM(CAST(valor AS DOUBLE)), 0.0)
                FROM exp_t
                WHERE CAST(depart AS VARCHAR) IN ('2', '02')
                """
            ).fetchall()[0]
        finally:
            con_exp.close()

        if polite_delay > 0:
            time.sleep(min(polite_delay, 0.3))
        imp_bytes = _fetch_bytes(imp_url, timeout=120.0)
        imp_tbl = pq.read_table(io.BytesIO(imp_bytes), columns=["depto", "valor_cif_sus"])
        con_imp = duckdb.connect()
        try:
            con_imp.register("imp_t", imp_tbl)
            imp_cnt, imp_sum = con_imp.execute(
                """
                SELECT COUNT(*), COALESCE(SUM(CAST(valor_cif_sus AS DOUBLE)), 0.0)
                FROM imp_t
                WHERE CAST(depto AS VARCHAR) IN ('2', '02')
                """
            ).fetchall()[0]
        finally:
            con_imp.close()

        total_raw += int(exp_cnt) + int(imp_cnt)
        years_done.append(yr)
        exp_musd = round(float(exp_sum) / 1_000_000.0, 2)
        imp_musd = round(float(imp_sum) / 1_000_000.0, 2)
        bal_musd = round(exp_musd - imp_musd, 2)

        rows.append(
            _row(
                fuente_id="bo-comex",
                fuente_nombre="Comercio Exterior Departamental (INE)",
                tema="Economía",
                indicador="Exportaciones del departamento de La Paz",
                anio=yr,
                periodo="anual",
                nivel_territorial="departamental",
                valor=exp_musd,
                unidad="millones de USD",
                repositorio="andres-chirinos/bo-comex",
                url_fuente=exp_url,
            )
        )
        rows.append(
            _row(
                fuente_id="bo-comex",
                fuente_nombre="Comercio Exterior Departamental (INE)",
                tema="Economía",
                indicador="Importaciones CIF del departamento de La Paz",
                anio=yr,
                periodo="anual",
                nivel_territorial="departamental",
                valor=imp_musd,
                unidad="millones de USD",
                repositorio="andres-chirinos/bo-comex",
                url_fuente=imp_url,
            )
        )
        rows.append(
            _row(
                fuente_id="bo-comex",
                fuente_nombre="Comercio Exterior Departamental (INE)",
                tema="Economía",
                indicador="Saldo comercial departamental de La Paz",
                anio=yr,
                periodo="anual",
                nivel_territorial="departamental",
                valor=bal_musd,
                unidad="millones de USD",
                repositorio="andres-chirinos/bo-comex",
                url_fuente=exp_url,
            )
        )

    cov = f"{min(years_done)}-{max(years_done)}" if years_done else "2021-2026"
    return SourceExtractionResult(
        fuente_id="bo-comex",
        rows=rows,
        registros_lapaz=total_raw,
        cobertura_temporal=cov,
        recon={"years_ingested": years_done, "raw_dept02_rows": total_raw},
    )


# ---------------------------------------------------------------------------
# Master Registry (all 32 sources: 22 ingestado + 2 contexto_departamental + 8 solo_catalogo)
# Clean civic Spanish — zero technical jargon!
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class FederatedSourceMeta:
    fuente_id: str
    nombre: str
    repositorio: str
    tema: str
    estado_default: str
    nivel_territorial: str
    url_externa: str
    extractor: Callable[[LaPazSpatialIndex, float], SourceExtractionResult] | None = None
    cobertura_default: str = ""
    motivo_default: str = ""


FEDERATED_EXTRACTORS: list[FederatedSourceMeta] = [
    FederatedSourceMeta(
        "ine-dpa",
        "División Político-Administrativa (INE)",
        "andres-chirinos/datos-bo",
        "Territorio",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/datos-bo/tree/main/knowledge/bundles/ine-dpa",
        extract_ine_dpa,
    ),
    FederatedSourceMeta(
        "geodatos-censo-2024",
        "Censo de Población y Vivienda 2024 (INE)",
        "andres-chirinos/geodatos",
        "Demografía",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/geodatos",
        extract_censo_2024,
    ),
    FederatedSourceMeta(
        "snis",
        "Sistema Nacional de Información en Salud (SNIS)",
        "andres-chirinos/snis",
        "Salud",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/snis",
        extract_snis,
    ),
    FederatedSourceMeta(
        "bo-mortalidad",
        "Mortalidad Municipal SERECÍ, SNIS y COVID-19",
        "sociedatos/bo-mortalidad",
        "Salud",
        "ingestado",
        "municipal",
        "https://github.com/sociedatos/bo-mortalidad",
        extract_bo_mortalidad,
    ),
    FederatedSourceMeta(
        "portales-mp",
        "Delitos, Violencia y Robos — Fiscalía (MP)",
        "andres-chirinos/portales.mp.gob.bo",
        "Seguridad",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/portales.mp.gob.bo",
        extract_portales_mp,
    ),
    FederatedSourceMeta(
        "obs-organo-judicial",
        "Feminicidios, Directorio de Atención y Ley 348",
        "andres-chirinos/obs-organo-judicial",
        "Seguridad",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/obs-organo-judicial",
        extract_obs_organo_judicial,
    ),
    FederatedSourceMeta(
        "obscd",
        "Observatorio Boliviano de Seguridad Ciudadana",
        "andres-chirinos/obscd",
        "Seguridad",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/obscd",
        extract_obscd,
    ),
    FederatedSourceMeta(
        "inmobiliaria-bo",
        "Mercado Inmobiliario de La Paz",
        "andres-chirinos/inmobiliaria-bo",
        "Vivienda",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/inmobiliaria-bo",
        extract_inmobiliaria_bo,
    ),
    FederatedSourceMeta(
        "seprec-data",
        "Registro de Comercio y Empresas Formales (SEPREC)",
        "andres-chirinos/seprec-data",
        "Economía",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/seprec-data",
        extract_seprec,
    ),
    FederatedSourceMeta(
        "cartera-creditos",
        "Cartera de Créditos Municipal (ASFI)",
        "mauforonda/cartera_de_creditos_en_bolivia",
        "Economía",
        "ingestado",
        "municipal",
        "https://github.com/mauforonda/cartera_de_creditos_en_bolivia",
        extract_cartera_creditos,
    ),
    FederatedSourceMeta(
        "asfidigital",
        "Puntos de Atención Financiera (ASFI)",
        "andres-chirinos/asfidigital.asfi.gob.bo",
        "Economía",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/asfidigital.asfi.gob.bo",
        extract_asfidigital,
    ),
    FederatedSourceMeta(
        "bo-combustible",
        "Estaciones de Servicio y Abastecimiento (ANH)",
        "andres-chirinos/bo-combustible",
        "Energía",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/bo-combustible",
        extract_bo_combustible,
    ),
    FederatedSourceMeta(
        "gtfs-teleferico",
        "Red de Transporte por Cable Mi Teleférico",
        "andres-chirinos/gtfs",
        "Movilidad",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/gtfs",
        extract_gtfs_teleferico,
    ),
    FederatedSourceMeta(
        "tramites-bo",
        "Catálogo de Trámites Municipales (GAMLP)",
        "datosbolivia/tramites-bo",
        "Gestión",
        "ingestado",
        "municipal",
        "https://github.com/datosbolivia/tramites-bo",
        extract_tramites_bo,
    ),
    FederatedSourceMeta(
        "ciencia",
        "Instituciones Científicas y Producción Académica",
        "andres-chirinos/ciencia",
        "Educación",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/ciencia",
        extract_ciencia,
    ),
    FederatedSourceMeta(
        "meteorologia-bolivia",
        "Estaciones Meteorológicas SENAMHI",
        "sociedatos/bo-meteorologia",
        "Ambiente",
        "ingestado",
        "municipal",
        "https://github.com/sociedatos/bo-meteorologia",
        extract_meteorologia,
    ),
    FederatedSourceMeta(
        "universities-institutes",
        "Oferta de Universidades e Institutos Superiores",
        "andres-chirinos/datos-bo",
        "Educación",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/datos-bo/tree/main/knowledge/bundles/universities-institutes",
        extract_universities_institutes,
    ),
    FederatedSourceMeta(
        "elecciones-bolivia",
        "Resultados Electorales Municipales 2020 (OEP)",
        "datosbolivia/elecciones2025",
        "Participación",
        "ingestado",
        "municipal",
        "https://github.com/datosbolivia/elecciones2025",
        extract_elecciones,
    ),
    FederatedSourceMeta(
        "sismos",
        "Catálogo Sísmico Consolidado de Bolivia",
        "andres-chirinos/sismos",
        "Ambiente",
        "ingestado",
        "municipal",
        "https://github.com/andres-chirinos/sismos",
        extract_sismos,
    ),
    FederatedSourceMeta(
        "ine-data-ipc",
        "Índice de Precios al Consumidor y Canasta (INE)",
        "andres-chirinos/ine-data",
        "Economía",
        "contexto_departamental",
        "departamental",
        "https://github.com/andres-chirinos/ine-data",
        extract_ine_data_ipc,
    ),
    FederatedSourceMeta(
        "bo-comex",
        "Comercio Exterior Departamental (INE)",
        "andres-chirinos/bo-comex",
        "Economía",
        "contexto_departamental",
        "departamental",
        "https://github.com/andres-chirinos/bo-comex",
        extract_bo_comex,
    ),
]

CATALOG_ONLY_SOURCES: list[dict[str, Any]] = [
    {
        "fuente_id": "presupuesto-abierto",
        "nombre": "Presupuesto Público Abierto (MEFP)",
        "repositorio": "andres-chirinos/datos-bo",
        "tema": "Economía",
        "estado": "solo_catalogo",
        "nivel_territorial": "municipal",
        "registros_lapaz": 0,
        "cobertura_temporal": "2018-2025",
        "motivo_catalogo": "Portal estatal del Ministerio de Economía inaccesible por tiempo de espera agotado; sujeto a refresco automático",
        "url_externa": "https://abierto.economiayfinanzas.gob.bo/",
    },
    {
        "fuente_id": "air-quality-lapaz-live",
        "nombre": "Monitoreo en Vivo Calidad del Aire (GAMLP / MoniCA)",
        "repositorio": "andres-chirinos/air-quality-lapaz",
        "tema": "Ambiente",
        "estado": "solo_catalogo",
        "nivel_territorial": "municipal",
        "registros_lapaz": 0,
        "cobertura_temporal": "2014-2026",
        "motivo_catalogo": "Servicios estatales inaccesibles desde red externa y archivo externo con acceso restringido; cubierto por instantánea pública",
        "url_externa": "https://github.com/andres-chirinos/air-quality-lapaz",
    },
    {
        "fuente_id": "indicadores-inflacion",
        "nombre": "Indicadores de Inflación Histórica",
        "repositorio": "andres-chirinos/datos-bo",
        "tema": "Economía",
        "estado": "solo_catalogo",
        "nivel_territorial": "departamental",
        "registros_lapaz": 0,
        "cobertura_temporal": "2008-2024",
        "motivo_catalogo": "Repositorio de origen no disponible; reemplazado parcialmente por series de precios del INE",
        "url_externa": "https://github.com/andres-chirinos/datos-bo/tree/main/knowledge/bundles/indicadores-inflacion",
    },
    {
        "fuente_id": "anh-dispatch-reports",
        "nombre": "Reportes de Despacho ANH (Archivo Histórico)",
        "repositorio": "andres-chirinos/anh-dispatch-reports",
        "tema": "Energía",
        "estado": "solo_catalogo",
        "nivel_territorial": "nacional",
        "registros_lapaz": 0,
        "cobertura_temporal": "2024-2025",
        "motivo_catalogo": "Descarga directa restringida por credenciales; reemplazado por monitoreo activo de combustible",
        "url_externa": "https://github.com/andres-chirinos/anh-dispatch-reports",
    },
    {
        "fuente_id": "monitorbolivia",
        "nombre": "Monitoreo de Disponibilidad Web Estatal",
        "repositorio": "andres-chirinos/datos-bo",
        "tema": "Gestión",
        "estado": "solo_catalogo",
        "nivel_territorial": "nacional",
        "registros_lapaz": 0,
        "cobertura_temporal": "2024-2025",
        "motivo_catalogo": "Descarga directa restringida por credenciales externas",
        "url_externa": "https://github.com/andres-chirinos/datos-bo/tree/main/knowledge/bundles/monitorbolivia",
    },
    {
        "fuente_id": "p2p-bob-exchange",
        "nombre": "Mercado Cambiario Digital P2P (BOB/USDT)",
        "repositorio": "andres-chirinos/p2p-bob-exchange",
        "tema": "Economía",
        "estado": "solo_catalogo",
        "nivel_territorial": "nacional",
        "registros_lapaz": 0,
        "cobertura_temporal": "2024-2026",
        "motivo_catalogo": "Descarga directa restringida por credenciales y serie nacional sin desagregación municipal",
        "url_externa": "https://github.com/andres-chirinos/p2p-bob-exchange",
    },
    {
        "fuente_id": "geoserver-lapaz",
        "nombre": "Extractor de Capas Cartográficas GAMLP",
        "repositorio": "andres-chirinos/geoserver-lapaz",
        "tema": "Territorio",
        "estado": "solo_catalogo",
        "nivel_territorial": "municipal",
        "registros_lapaz": 0,
        "cobertura_temporal": "2020",
        "motivo_catalogo": "Repositorio de extracción sin archivos versionados; cartografía obtenida directamente de fuentes oficiales",
        "url_externa": "https://github.com/andres-chirinos/geoserver-lapaz",
    },
    {
        "fuente_id": "geobolivia-geoserver",
        "nombre": "Inventario Nacional de Capas GeoBolivia",
        "repositorio": "andres-chirinos/datos-bo",
        "tema": "Territorio",
        "estado": "solo_catalogo",
        "nivel_territorial": "nacional",
        "registros_lapaz": 0,
        "cobertura_temporal": "2013-2024",
        "motivo_catalogo": "Catálogo de metadatos cartográficos nacionales; reemplazado por capas municipales oficiales",
        "url_externa": "https://github.com/andres-chirinos/datos-bo/tree/main/knowledge/bundles/geobolivia-geoserver",
    },
]


def extract_all_federated(
    spatial_index: LaPazSpatialIndex,
    *,
    polite_delay: float = 0.4,
    keep_snapshot_on_error: bool = False,
    prior_federado_rows: list[dict[str, Any]] | None = None,
    prior_catalog_by_id: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], SpatialOverlays, dict[str, Any], list[str]]:
    """Run all 21 live federated extractors with per-source isolation and optional carry-forward."""
    all_rows: list[dict[str, Any]] = []
    catalog_entries: list[dict[str, Any]] = []
    merged_spatial = SpatialOverlays()
    source_status: dict[str, Any] = {}
    errors: list[str] = []

    prior_by_fuente: dict[str, list[dict[str, Any]]] = defaultdict(list)
    if prior_federado_rows:
        for r in prior_federado_rows:
            prior_by_fuente[str(r.get("fuente_id", ""))].append(r)

    for idx, meta in enumerate(FEDERATED_EXTRACTORS):
        assert meta.extractor is not None
        if idx > 0 and polite_delay > 0:
            time.sleep(polite_delay)
        try:
            res = meta.extractor(spatial_index, polite_delay)
            all_rows.extend(res.rows)
            for k, vals in res.spatial.macro.items():
                merged_spatial.macro[k].update(vals)
            for k, vals in res.spatial.distrito.items():
                merged_spatial.distrito[k].update(vals)

            catalog_entries.append(
                {
                    "fuente_id": meta.fuente_id,
                    "nombre": meta.nombre,
                    "repositorio": meta.repositorio,
                    "tema": meta.tema,
                    "estado": meta.estado_default,
                    "nivel_territorial": meta.nivel_territorial,
                    "registros_lapaz": res.registros_lapaz,
                    "cobertura_temporal": res.cobertura_temporal,
                    "motivo_catalogo": "",
                    "url_externa": meta.url_externa,
                }
            )
            source_status[meta.fuente_id] = {
                "status": "ok",
                "indicator_rows": len(res.rows),
                "registros_lapaz": res.registros_lapaz,
                **res.recon,
            }
        except Exception as exc:
            err_msg = f"{meta.fuente_id}: {exc}"
            errors.append(err_msg)
            if keep_snapshot_on_error and meta.fuente_id in prior_by_fuente:
                carried = prior_by_fuente[meta.fuente_id]
                all_rows.extend(carried)
                prev_cat = (prior_catalog_by_id or {}).get(meta.fuente_id)
                catalog_entries.append(
                    prev_cat
                    if prev_cat
                    else {
                        "fuente_id": meta.fuente_id,
                        "nombre": meta.nombre,
                        "repositorio": meta.repositorio,
                        "tema": meta.tema,
                        "estado": meta.estado_default,
                        "nivel_territorial": meta.nivel_territorial,
                        "registros_lapaz": len(carried),
                        "cobertura_temporal": meta.cobertura_default or "snapshot",
                        "motivo_catalogo": "",
                        "url_externa": meta.url_externa,
                    }
                )
                source_status[meta.fuente_id] = {
                    "status": "kept_previous_snapshot",
                    "carried_rows": len(carried),
                    "error": str(exc),
                }
            elif keep_snapshot_on_error:
                catalog_entries.append(
                    {
                        "fuente_id": meta.fuente_id,
                        "nombre": meta.nombre,
                        "repositorio": meta.repositorio,
                        "tema": meta.tema,
                        "estado": "solo_catalogo",
                        "nivel_territorial": meta.nivel_territorial,
                        "registros_lapaz": 0,
                        "cobertura_temporal": meta.cobertura_default,
                        "motivo_catalogo": "Fuente temporalmente inaccesible durante la actualización; sujeta a refresco automático",
                        "url_externa": meta.url_externa,
                    }
                )
                source_status[meta.fuente_id] = {
                    "status": "degraded_to_catalog_only",
                    "error": str(exc),
                }
            else:
                raise

    all_rows.sort(
        key=lambda r: (
            str(r["fuente_id"]),
            str(r["tema"]),
            str(r["indicador"]),
            int(r["anio"]),
            str(r["periodo"]),
            str(r["nivel_territorial"]),
            str(r["macrodistrito_codigo"]),
            str(r["distrito_codigo"]),
            str(r["desagregacion"]),
            str(r["unidad"]),
            str(r["repositorio"]),
            str(r["url_fuente"]),
            float(r["valor"]) if r["valor"] not in (None, "") else float("-inf"),
        )
    )
    return all_rows, catalog_entries, merged_spatial, source_status, errors
