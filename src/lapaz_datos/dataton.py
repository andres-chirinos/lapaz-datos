"""Datatón Urbano Punto Cero (La Paz, 2026) ETL, reconciliation, and U4SSC tracker.

Extracts verified open datasets from `Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero`:
- `dataton_base_digital`: D1 Base Digital raw series (Ciudadanía Digital nacional, telefonía fija
  departamental/nacional 1996–2016, fibra óptica y kioscos 2020) plus D3 CPV 2012 `020101` (municipal).
- `dataton_educacion_urbana`: D5 BD EDU DAT reconciled institutional dataset (zero PII), joining
  `bd_edu_dat_infraestructuras_2024.csv` and `bd_edu_dat_relevamiento_ue.csv` by normalized
  `codigo_sie`, validating coordinates with `LaPazSpatialIndex` and enforcing consistent
  Macrodistrito -> Distrito hierarchy.
- `dataton_metas_u4ssc`: 94 rows (91 U4SSC indicators D1-01..D4-39 + 3 D5 fichas D5-01..D5-03)
  honestly mapped to real available series across GAMLP, federated repositories, air quality,
  SIT catalog (optional), and Datatón packages, strictly capping `nivel_actual` at 0..5.
- `dataton_desafios_scorecard`: 5 rows (D1..D5) comparing `linea-base` (antes) vs deterministic
  current measurements across the 8 verifiable dimensions from `docs/metricas.md`.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import tarfile
import tempfile
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pyarrow as pa
import topojson as tp
import yaml
from shapely.geometry import shape

from lapaz_datos.federated import FEDERADO_COLUMNS
from lapaz_datos.gamlp import DISTRITO_TO_MACRO, MACRODISTRITOS
from lapaz_datos.geo import DistritoRecord, LaPazSpatialIndex, MacroRecord

DATATON_TARBALL_URL = (
    "https://github.com/Primero-Los-Datos-de-La-Paz/"
    "dataton-lapaz-2026-punto-cero/archive/refs/heads/main.tar.gz"
)
DATATON_REPO_URL = (
    "https://github.com/Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero"
)

# Strictly enforced La Paz bounding box: (lon_min, lat_min, lon_max, lat_max)
LA_PAZ_BBOX: tuple[float, float, float, float] = (-68.35, -16.75, -67.80, -15.90)

ESCALA_NOMBRES: dict[int, str] = {
    0: "Desconocido",
    1: "Identificado",
    2: "Documentado",
    3: "Depurado",
    4: "Conectable",
    5: "Reutilizable",
    6: "Accionable",
    7: "Listo para Ciudad Inteligente",
}

DESAFIO_DIRS: dict[str, str] = {
    "D1": "D1-base-digital",
    "D2": "D2-servicios-urbanos",
    "D3": "D3-oportunidades-bienestar",
    "D4": "D4-sostenibilidad-resiliencia",
    "D5": "D5-educacion-urbana",
}

# ---------------------------------------------------------------------------
# Column lists and PyArrow schemas
# ---------------------------------------------------------------------------

DATATON_BASE_DIGITAL_COLUMNS: list[str] = [
    "serie_id",
    "fuente_catalogo_id",
    "indicador_u4ssc",
    "tema",
    "indicador",
    "anio",
    "periodo",
    "nivel_territorial",
    "desagregacion",
    "valor",
    "unidad",
    "fuente_archivo",
    "notas",
]

DATATON_BASE_DIGITAL_SCHEMA: pa.Schema = pa.schema(
    [
        ("serie_id", pa.string()),
        ("fuente_catalogo_id", pa.string()),
        ("indicador_u4ssc", pa.string()),
        ("tema", pa.string()),
        ("indicador", pa.string()),
        ("anio", pa.int64()),
        ("periodo", pa.string()),
        ("nivel_territorial", pa.string()),
        ("desagregacion", pa.string()),
        ("valor", pa.float64()),
        ("unidad", pa.string()),
        ("fuente_archivo", pa.string()),
        ("notas", pa.string()),
    ]
)

DATATON_EDUCACION_COLUMNS: list[str] = [
    "codigo_sie",
    "unidad_educativa",
    "tipo_centro",
    "propiedad",
    "macrodistrito_codigo",
    "macrodistrito_nombre",
    "distrito_codigo",
    "zona",
    "turno",
    "niveles",
    "total_estudiantes",
    "inicial",
    "primaria",
    "secundaria",
    "aulas",
    "tiene_internet",
    "tiene_laboratorio",
    "computadoras_total",
    "computadoras_funcionando",
    "acceso_silla_ruedas",
    "tiene_agua",
    "tiene_electricidad",
    "reciclaje",
    "lat",
    "lon",
    "geo_validado",
]

DATATON_EDUCACION_SCHEMA: pa.Schema = pa.schema(
    [
        ("codigo_sie", pa.string()),
        ("unidad_educativa", pa.string()),
        ("tipo_centro", pa.string()),
        ("propiedad", pa.string()),
        ("macrodistrito_codigo", pa.string()),
        ("macrodistrito_nombre", pa.string()),
        ("distrito_codigo", pa.string()),
        ("zona", pa.string()),
        ("turno", pa.string()),
        ("niveles", pa.string()),
        ("total_estudiantes", pa.int64()),
        ("inicial", pa.int64()),
        ("primaria", pa.int64()),
        ("secundaria", pa.int64()),
        ("aulas", pa.int64()),
        ("tiene_internet", pa.bool_()),
        ("tiene_laboratorio", pa.bool_()),
        ("computadoras_total", pa.int64()),
        ("computadoras_funcionando", pa.int64()),
        ("acceso_silla_ruedas", pa.bool_()),
        ("tiene_agua", pa.bool_()),
        ("tiene_electricidad", pa.bool_()),
        ("reciclaje", pa.bool_()),
        ("lat", pa.float64()),
        ("lon", pa.float64()),
        ("geo_validado", pa.bool_()),
    ]
)

DATATON_METAS_COLUMNS: list[str] = [
    "meta_id",
    "desafio",
    "categoria",
    "tipo",
    "nombre",
    "disponibilidad_bolivia",
    "disponibilidad_la_paz",
    "fuentes_candidatas",
    "fuentes_catalogo",
    "productor_fuente",
    "responsable_desafio",
    "brecha_convocatoria",
    "estado_cobertura",
    "nivel_antes",
    "nivel_actual",
    "revision_humana_pendiente",
    "enlace_vista",
    "enlace_parametro",
    "fuente_resumen",
]

DATATON_METAS_SCHEMA: pa.Schema = pa.schema(
    [
        ("meta_id", pa.string()),
        ("desafio", pa.string()),
        ("categoria", pa.string()),
        ("tipo", pa.string()),
        ("nombre", pa.string()),
        ("disponibilidad_bolivia", pa.string()),
        ("disponibilidad_la_paz", pa.string()),
        ("fuentes_candidatas", pa.string()),
        ("fuentes_catalogo", pa.string()),
        ("productor_fuente", pa.string()),
        ("responsable_desafio", pa.string()),
        ("brecha_convocatoria", pa.string()),
        ("estado_cobertura", pa.string()),
        ("nivel_antes", pa.int64()),
        ("nivel_actual", pa.int64()),
        ("revision_humana_pendiente", pa.bool_()),
        ("enlace_vista", pa.string()),
        ("enlace_parametro", pa.string()),
        ("fuente_resumen", pa.string()),
    ]
)

DATATON_DESAFIOS_COLUMNS: list[str] = [
    "desafio",
    "slug",
    "titulo",
    "tipo_indicadores",
    "total_indicadores",
    "con_datos",
    "fuente_candidata",
    "brecha",
    "nivel_antes",
    "nivel_antes_nombre",
    "nivel_actual",
    "nivel_actual_nombre",
    "revision_humana_pendiente",
    "responsable",
    "fecha_linea_base",
    "completitud_antes",
    "completitud_actual",
    "validez_antes",
    "validez_actual",
    "unicidad_antes",
    "unicidad_actual",
    "consistencia_antes",
    "consistencia_actual",
    "territorialidad_antes",
    "territorialidad_actual",
    "documentacion_antes",
    "documentacion_actual",
    "trazabilidad_antes",
    "trazabilidad_actual",
    "accesibilidad_antes",
    "accesibilidad_actual",
]

DATATON_DESAFIOS_SCHEMA: pa.Schema = pa.schema(
    [
        ("desafio", pa.string()),
        ("slug", pa.string()),
        ("titulo", pa.string()),
        ("tipo_indicadores", pa.string()),
        ("total_indicadores", pa.int64()),
        ("con_datos", pa.int64()),
        ("fuente_candidata", pa.int64()),
        ("brecha", pa.int64()),
        ("nivel_antes", pa.int64()),
        ("nivel_antes_nombre", pa.string()),
        ("nivel_actual", pa.int64()),
        ("nivel_actual_nombre", pa.string()),
        ("revision_humana_pendiente", pa.bool_()),
        ("responsable", pa.string()),
        ("fecha_linea_base", pa.string()),
        ("completitud_antes", pa.float64()),
        ("completitud_actual", pa.float64()),
        ("validez_antes", pa.float64()),
        ("validez_actual", pa.float64()),
        ("unicidad_antes", pa.float64()),
        ("unicidad_actual", pa.float64()),
        ("consistencia_antes", pa.float64()),
        ("consistencia_actual", pa.float64()),
        ("territorialidad_antes", pa.float64()),
        ("territorialidad_actual", pa.float64()),
        ("documentacion_antes", pa.float64()),
        ("documentacion_actual", pa.float64()),
        ("trazabilidad_antes", pa.float64()),
        ("trazabilidad_actual", pa.float64()),
        ("accesibilidad_antes", pa.float64()),
        ("accesibilidad_actual", pa.float64()),
    ]
)


# ---------------------------------------------------------------------------
# Internal sanitization & normalization helpers
# ---------------------------------------------------------------------------

_SAFE_NEGATIVE_NUM_RE = re.compile(
    r"^-(?:\d+(?:[.,]\d+)?|\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?)%?\Z"
)
_SAFE_DASH_MISSING_RE = re.compile(r"^-{1,3}\Z")
_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r", "\n", "\x0b", "\x0c")

_PII_COL_RE = re.compile(
    r"correo|e-?mail|tel[eé]f|celular|whatsapp|apellido|c[eé]dula|\bci\b|"
    r"docente|director|nacimiento|proponente|contacto|encargado",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CI_RE = re.compile(r"\b\d{5,9}\s?(?:LP|SC|CB|OR|PT|TJ|CH|BE|PD)\b", re.IGNORECASE)
_PHONE_CONTEXT_RE = re.compile(
    r"(?:cel|tel[eé]f?|whatsapp|fono|contacto)\D{0,10}[67]\d{7}\b", re.IGNORECASE
)
_PHONE_BARE_RE = re.compile(r"\b[67]\d{7}\b")

_US_THOUSANDS_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?$")
_ES_THOUSANDS_RE = re.compile(r"^[+-]?[1-9]\d{0,2}(?:(?:\.\d{3})+,\d+|(?:\.\d{3}){2,})$")


def _sanitize_csv_text(val: str) -> str:
    """Neutralize OWASP CSV formula injection prefixes while preserving plain negatives."""
    if not val:
        return val
    cleaned = val.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
    lstripped = cleaned.lstrip(" \t\r\n\x0b\x0c")
    if cleaned.startswith(_FORMULA_TRIGGER_CHARS) or (
        lstripped and lstripped[0] in ("=", "+", "-", "@")
    ):
        if cleaned.startswith("-") and (
            _SAFE_DASH_MISSING_RE.match(cleaned) or _SAFE_NEGATIVE_NUM_RE.match(cleaned)
        ):
            return cleaned
        return "'" + cleaned
    return cleaned


def _clean_text(raw: Any) -> str:
    if raw is None:
        return ""
    s = re.sub(r"\s+", " ", str(raw).replace("\xa0", " ").replace("\r", " ").replace("\n", " ")).strip()
    return _sanitize_csv_text(s)


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _norm_key(text: str) -> str:
    return re.sub(r"\s+", " ", _strip_accents(str(text or "")).lower()).strip()


def _parse_number(raw: Any) -> float | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        f = float(raw)
        return f if math.isfinite(f) else None
    s = str(raw).strip().replace("\xa0", "")
    if not s or s.upper() in {"#N/A", "N/A", "S.D.", "S/D", "SD", "-", "--", "CERRADO"}:
        return None
    s_no_spaces = re.sub(r"\s+", "", s)
    if _US_THOUSANDS_RE.match(s_no_spaces):
        normalized = s_no_spaces.replace(",", "")
    elif _ES_THOUSANDS_RE.match(s_no_spaces):
        normalized = s_no_spaces.replace(".", "").replace(",", ".")
    elif "," in s_no_spaces and "." not in s_no_spaces:
        normalized = s_no_spaces.replace(",", ".")
    else:
        normalized = s_no_spaces
    try:
        f = float(normalized)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


def _parse_int(raw: Any) -> int | None:
    n = _parse_number(raw)
    if n is None:
        return None
    return int(round(n)) if abs(n - round(n)) < 1e-6 else None


def _parse_bool(raw: Any) -> bool | None:
    if raw is None or isinstance(raw, bool):
        return raw if isinstance(raw, bool) else None
    key = _norm_key(str(raw))
    if key in {"si", "s", "true", "1", "yes"}:
        return True
    if key in {"no", "n", "false", "0"}:
        return False
    return None


def _normalize_sie(raw: Any) -> str:
    s = str(raw if raw is not None else "").strip()
    if not s:
        return ""
    s = re.sub(r"\.0+$", "", s)
    upper = s.upper()
    if upper in {"#N/A", "N/A", "CERRADO", "SIN SIE", "S/N"}:
        return ""
    digits = re.sub(r"\D", "", s)
    return digits if len(digits) >= 6 else ""


def _scan_pii_hits(rows: list[dict[str, Any]], *, columns: list[str] | None = None) -> int:
    """Count potential PII column names or cell values across normalized institutional rows."""
    hits = 0
    cols = columns or (list(rows[0].keys()) if rows else [])
    for col in cols:
        if _PII_COL_RE.search(col):
            hits += 1
    for row in rows:
        for col, val in row.items():
            if not isinstance(val, str) or not val:
                continue
            if _EMAIL_RE.search(val) or _CI_RE.search(val) or _PHONE_CONTEXT_RE.search(val):
                hits += 1
            elif "sie" not in col.lower() and "codigo" not in col.lower() and _PHONE_BARE_RE.search(val):
                hits += 1
    return hits


def _strip_pii_from_rows(rows: list[dict[str, Any]], allowed_columns: list[str]) -> tuple[list[dict[str, Any]], int]:
    """Keep strictly `allowed_columns` and scrub any accidental email/CI/phone strings."""
    cleaned_rows: list[dict[str, Any]] = []
    scrubbed = 0
    safe_cols = [c for c in allowed_columns if not _PII_COL_RE.search(c)]
    for row in rows:
        out: dict[str, Any] = {}
        for col in safe_cols:
            val = row.get(col)
            if isinstance(val, str) and val:
                new_val = _EMAIL_RE.sub("", val)
                new_val = _CI_RE.sub("", new_val)
                new_val = _PHONE_CONTEXT_RE.sub("", new_val)
                if "sie" not in col.lower() and "codigo" not in col.lower():
                    new_val = _PHONE_BARE_RE.sub("", new_val)
                if new_val != val:
                    scrubbed += 1
                    val = re.sub(r"\s+", " ", new_val).strip()
            out[col] = val
        cleaned_rows.append(out)
    return cleaned_rows, scrubbed


# ---------------------------------------------------------------------------
# Coordinate parser
# ---------------------------------------------------------------------------

_DMS_PAIR_RE = re.compile(
    r"""
    ^\s*
    (?P<lat_sign>[-+])?
    (?P<lat_d>\d{1,2})\s*[°º˚]\s*
    (?P<lat_m>\d{1,2})\s*['’′]\s*
    (?P<lat_s>\d{1,2}(?:[.,]\d+)?)\s*(?:["”″]|'')?\s*
    (?P<lat_h>[NnSs])
    [\s,;]*
    (?P<lon_sign>[-+])?
    (?P<lon_d>\d{1,3})\s*[°º˚]\s*
    (?P<lon_m>\d{1,2})\s*['’′]\s*
    (?P<lon_s>\d{1,2}(?:[.,]\d+)?)\s*(?:["”″]|'')?\s*
    (?P<lon_h>[WwOoEe])
    \s*$
    """,
    re.VERBOSE,
)

_DEC_PAIR_SEMI_OR_SPACE_RE = re.compile(
    r"^\s*([+-]?\d{1,2}(?:[.,]\d+)?)\s*[;\s]\s*([+-]?\d{1,3}(?:[.,]\d+)?)\s*$"
)
_DEC_PAIR_COMMA_RE = re.compile(
    r"^\s*([+-]?\d{1,2}(?:\.\d+)?)\s*,\s*([+-]?\d{1,3}(?:\.\d+)?)\s*$"
)


def _in_la_paz_bbox(lat: float, lon: float) -> bool:
    lon_min, lat_min, lon_max, lat_max = LA_PAZ_BBOX
    return (
        math.isfinite(lat)
        and math.isfinite(lon)
        and lat_min <= lat <= lat_max
        and lon_min <= lon <= lon_max
    )


def parse_dms_or_decimal(raw: str) -> tuple[float, float] | None:
    """Parse DMS or decimal `(lat, lon)` coordinate strictly inside La Paz bbox.

    Handles spaces inside DMS, missing space between hemisphere and longitude, missing
    second quotes, curly quotes, Spanish `O` (Oeste), and decimal pairs (e.g.
    `-16.331662, -67.957466`). Rejects out-of-range minutes/seconds and anything outside
    `[-68.35, -16.75, -67.80, -15.90]`.
    """
    if not raw or not isinstance(raw, str):
        return None
    s = raw.replace("\xa0", " ").strip()
    if not s:
        return None

    m = _DMS_PAIR_RE.match(s)
    if m:
        lat_d = int(m.group("lat_d"))
        lat_m = int(m.group("lat_m"))
        lat_s = float(m.group("lat_s").replace(",", "."))
        lon_d = int(m.group("lon_d"))
        lon_m = int(m.group("lon_m"))
        lon_s = float(m.group("lon_s").replace(",", "."))
        if not (0 <= lat_m < 60 and 0 <= lat_s < 60 and 0 <= lon_m < 60 and 0 <= lon_s < 60):
            return None
        lat = lat_d + lat_m / 60.0 + lat_s / 3600.0
        lon = lon_d + lon_m / 60.0 + lon_s / 3600.0
        lat_h = m.group("lat_h").upper()
        lon_h = m.group("lon_h").upper()
        if lat_h == "S":
            lat = -lat
        if lon_h in {"W", "O"}:
            lon = -lon
        if not _in_la_paz_bbox(lat, lon):
            return None
        return (round(lat, 6), round(lon, 6))

    mc = _DEC_PAIR_COMMA_RE.match(s)
    if mc:
        try:
            lat = float(mc.group(1))
            lon = float(mc.group(2))
        except ValueError:
            return None
        return (round(lat, 6), round(lon, 6)) if _in_la_paz_bbox(lat, lon) else None

    ms = _DEC_PAIR_SEMI_OR_SPACE_RE.match(s)
    if ms:
        try:
            lat = float(ms.group(1).replace(",", "."))
            lon = float(ms.group(2).replace(",", "."))
        except ValueError:
            return None
        return (round(lat, 6), round(lon, 6)) if _in_la_paz_bbox(lat, lon) else None

    return None


# ---------------------------------------------------------------------------
# Safe tarball download & extraction
# ---------------------------------------------------------------------------

def safe_extract_tarball(archive_bytes: bytes, dest_dir: Path) -> Path:
    """Safely extract a `.tar.gz` repository archive, rejecting traversal and links.

    Returns the extracted root directory (unwrapping a single top-level directory).
    """
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
        members = tf.getmembers()
        for member in members:
            if (
                member.issym()
                or member.islnk()
                or member.isdev()
                or member.isfifo()
                or member.ischr()
                or member.isblk()
            ):
                raise ValueError(f"Unsafe tar entry type rejected: {member.name!r}")
            raw_name = member.name.replace("\\", "/")
            if raw_name.startswith("/") or re.match(r"^[A-Za-z]:", raw_name):
                raise ValueError(f"Absolute tar path rejected: {member.name!r}")
            parts = Path(raw_name).parts
            if ".." in parts:
                raise ValueError(f"Path traversal tar entry rejected: {member.name!r}")
            target = (dest_resolved / raw_name).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f"Tar entry escapes extraction root: {member.name!r}")
        tf.extractall(path=dest_resolved, members=members, filter="data")

    children = [p for p in dest_resolved.iterdir() if p.is_dir()]
    files = [p for p in dest_resolved.iterdir() if p.is_file()]
    if len(children) == 1 and not files:
        return children[0]
    return dest_resolved


def _download_tarball(url: str, timeout: int) -> bytes:
    headers = {"User-Agent": "lapaz-datos-etl/0.1 (+https://github.com/andres-chirinos/lapaz-datos)"}
    with httpx.Client(timeout=timeout, follow_redirects=True, headers=headers) as client:
        resp = client.get(url)
        resp.raise_for_status()
        return resp.content


def _load_spatial_index_from_topojson(geo_dir: Path) -> LaPazSpatialIndex | None:
    macro_path = geo_dir / "macrodistritos.topojson"
    dist_path = geo_dir / "distritos.topojson"
    if not (macro_path.exists() and dist_path.exists()):
        return None
    m_raw = json.loads(macro_path.read_text(encoding="utf-8"))
    d_raw = json.loads(dist_path.read_text(encoding="utf-8"))
    m_obj = next(iter(m_raw["objects"].keys()))
    d_obj = next(iter(d_raw["objects"].keys()))
    m_gj = json.loads(tp.Topology(m_raw, object_name=m_obj).to_geojson())
    d_gj = json.loads(tp.Topology(d_raw, object_name=d_obj).to_geojson())
    macros: list[MacroRecord] = []
    for feat in m_gj["features"]:
        props = feat["properties"]
        geom = shape(feat["geometry"])
        if not geom.is_valid:
            geom = geom.buffer(0)
        macros.append(
            MacroRecord(
                cod_macro=int(props["cod_macro"]),
                nombre=str(props["nombre"]),
                tipo=str(props["tipo"]),
                superficie_ha=float(props["superficie_ha"]),
                superficie_ha_raw=float(props["superficie_ha"]),
                num_distritos=0,
                geometry=geom,
            )
        )
    distritos: list[DistritoRecord] = []
    for feat in d_gj["features"]:
        props = feat["properties"]
        geom = shape(feat["geometry"])
        if not geom.is_valid:
            geom = geom.buffer(0)
        distritos.append(
            DistritoRecord(
                cod_distrito=int(props["cod_distrito"]),
                nombre=str(props["nombre"]),
                cod_macro=int(props["cod_macro"]),
                macrodistrito=str(props["macrodistrito"]),
                subalcaldia=str(props["subalcaldia"]),
                tipo=str(props["tipo"]),
                superficie_ha=float(props["superficie_ha"]),
                geometry=geom,
            )
        )
    return LaPazSpatialIndex(macros, distritos)


# ---------------------------------------------------------------------------
# D1 Base Digital + D3 CPV 2012 (020101)
# ---------------------------------------------------------------------------

_DEPT_CANONICAL_MAP: dict[str, str] = {
    "lapaz": "La Paz",
    "la paz": "La Paz",
    "santacruz": "Santa Cruz",
    "santa cruz": "Santa Cruz",
    "cochabamba": "Cochabamba",
    "chuquisaca": "Chuquisaca",
    "tarija": "Tarija",
    "beni": "Beni",
    "pando": "Pando",
    "oruro": "Oruro",
    "potosi": "Potosí",
    "potosí": "Potosí",
    "potosf": "Potosí",
    "potosl": "Potosí",
}


def _normalize_dept_ocr(raw: str) -> tuple[str, bool]:
    """Normalize department names including OCR artifacts (`LaPaz`, `POtOSl`, `OrufO`)."""
    cleaned = re.sub(r"\s+", " ", str(raw or "")).strip()
    key = _norm_key(cleaned)
    compact = key.replace(" ", "")
    if compact in _DEPT_CANONICAL_MAP:
        return _DEPT_CANONICAL_MAP[compact], (cleaned != _DEPT_CANONICAL_MAP[compact])
    if "potos" in compact or "otos" in compact:
        return "Potosí", True
    if "oruf" in compact or "ofuf" in compact or "orur" in compact:
        return "Oruro", True
    return _clean_text(cleaned), False


def _read_delimited(path: Path, delimiter: str = ",") -> list[dict[str, str]]:
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    rows = list(csv.DictReader(text.splitlines(), delimiter=delimiter))
    return [r for r in rows if any(str(v or "").strip() for v in r.values())]


def _bd_row(
    *,
    serie_id: str,
    fuente_catalogo_id: str,
    indicador_u4ssc: str,
    tema: str,
    indicador: str,
    anio: int,
    periodo: str,
    nivel_territorial: str,
    desagregacion: str,
    valor: float | int,
    unidad: str,
    fuente_archivo: str,
    notas: str = "",
) -> dict[str, Any]:
    val_f = round(float(valor), 4)
    if abs(val_f - round(val_f)) < 1e-6:
        val_f = float(int(round(val_f)))
    return {
        "serie_id": serie_id,
        "fuente_catalogo_id": fuente_catalogo_id,
        "indicador_u4ssc": indicador_u4ssc,
        "tema": tema,
        "indicador": _clean_text(indicador),
        "anio": int(anio),
        "periodo": _clean_text(periodo),
        "nivel_territorial": nivel_territorial,
        "desagregacion": _clean_text(desagregacion),
        "valor": val_f,
        "unidad": _clean_text(unidad),
        "fuente_archivo": fuente_archivo,
        "notas": _clean_text(notas),
    }


_CPV2012_SPECS: list[tuple[str, str, str, int, str, str]] = [
    # (col, indicador_u4ssc, label, anio, periodo, unidad)
    ("t_2001", "D3-11", "Población total empadronada (Censo 2001)", 2001, "2001", "personas"),
    ("h_01", "D3-11", "Población masculina empadronada (Censo 2001)", 2001, "2001", "personas"),
    ("m_01", "D3-11", "Población femenina empadronada (Censo 2001)", 2001, "2001", "personas"),
    ("t_2012", "D3-11", "Población total empadronada (Censo 2012)", 2012, "2012", "personas"),
    ("h_12", "D3-11", "Población masculina empadronada (Censo 2012)", 2012, "2012", "personas"),
    ("m_12", "D3-11", "Población femenina empadronada (Censo 2012)", 2012, "2012", "personas"),
    ("tmn_2001_2012(%)", "", "Tasa neta de migración 2001–2012 (CPV 2012)", 2012, "2001-2012", "%"),
    ("tac_ 2001_2012(%)", "", "Tasa anual de crecimiento intercensal 2001–2012", 2012, "2001-2012", "%"),
    ("ind_mas", "", "Índice de masculinidad (CPV 2012)", 2012, "2012", "hombres por 100 mujeres"),
    ("urbana", "", "Población en área urbana (CPV 2012)", 2012, "2012", "%"),
    ("rural", "", "Población en área rural (CPV 2012)", 2012, "2012", "%"),
    ("pob_insrc_%", "", "Población inscrita en Registro Civil (CPV 2012)", 2012, "2012", "%"),
    ("pob_ci_%", "", "Población con cédula de identidad (CPV 2012)", 2012, "2012", "%"),
    ("t_taf>15", "D3-13", "Tasa de alfabetismo de 15 y más años — total (CPV 2012)", 2012, "2012", "%"),
    ("h_>15", "D3-13", "Tasa de alfabetismo de 15 y más años — hombres (CPV 2012)", 2012, "2012", "%"),
    ("m_>15", "D3-13", "Tasa de alfabetismo de 15 y más años — mujeres (CPV 2012)", 2012, "2012", "%"),
    ("t_ae(6_19)", "D3-11", "Tasa de asistencia escolar 6–19 años — total (CPV 2012)", 2012, "2012", "%"),
    ("h_ae(6_19)", "D3-11", "Tasa de asistencia escolar 6–19 años — hombres (CPV 2012)", 2012, "2012", "%"),
    ("m_ae(6_19)", "D3-11", "Tasa de asistencia escolar 6–19 años — mujeres (CPV 2012)", 2012, "2012", "%"),
    ("nin_(ni>19)", "D3-12", "Nivel de instrucción (>19 años): ninguno (CPV 2012)", 2012, "2012", "%"),
    ("prim_(ni>19)", "D3-12", "Nivel de instrucción (>19 años): primaria (CPV 2012)", 2012, "2012", "%"),
    ("se_(ni>19)", "D3-12", "Nivel de instrucción (>19 años): secundaria (CPV 2012)", 2012, "2012", "%"),
    ("sup_(ni>19)", "D3-12", "Nivel de instrucción (>19 años): superior (CPV 2012)", 2012, "2012", "%"),
    ("ins_(ni>19)", "D3-12", "Nivel de instrucción (>19 años): instituto técnico (CPV 2012)", 2012, "2012", "%"),
    ("otro_(ni>19)", "D3-12", "Nivel de instrucción (>19 años): otro (CPV 2012)", 2012, "2012", "%"),
    ("t_aest", "D3-11", "Años promedio de estudio — total (CPV 2012)", 2012, "2012", "años"),
    ("h_aest", "D3-11", "Años promedio de estudio — hombres (CPV 2012)", 2012, "2012", "años"),
    ("m_aest", "D3-11", "Años promedio de estudio — mujeres (CPV 2012)", 2012, "2012", "años"),
    ("est_sal_ultpar", "D3-15", "Último parto atendido en establecimiento de salud (CPV 2012)", 2012, "2012", "%"),
    ("dom_ultpar", "D3-15", "Último parto atendido en domicilio (CPV 2012)", 2012, "2012", "%"),
    ("otro_ultpar", "D3-15", "Último parto atendido en otro lugar (CPV 2012)", 2012, "2012", "%"),
    ("sinesp_ultpar", "D3-15", "Último parto sin especificar lugar (CPV 2012)", 2012, "2012", "%"),
]


def _extract_base_digital_and_cpv(repo_root: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    stats: dict[str, Any] = {}
    d1_raw = repo_root / "paquetes" / "D1-base-digital" / "data" / "raw"
    cd_dir = d1_raw / "ciudadania-digital"

    # 1. Telefonía fija en servicio (F005, TSV, 1996-2016, nacional/departamental)
    tel_path = d1_raw / "distribucion-de-lineas-telefonicas-fijas-en-servicio.csv"
    tel_rows = _read_delimited(tel_path, delimiter="\t")
    tel_count = 0
    for tr in tel_rows:
        desc_raw = (tr.get("DESCRIPCION") or "").strip()
        if not desc_raw:
            continue
        desc_up = desc_raw.upper()
        if desc_up == "TOTAL":
            nivel = "nacional"
            desag = "Bolivia (Total)"
            serie_id = "d1-tel-fija-bol"
        else:
            dept_norm, _ = _normalize_dept_ocr(desc_raw.title())
            nivel = "departamental"
            desag = f"{dept_norm} (depto.)"
            serie_id = "d1-tel-fija-lpz" if dept_norm == "La Paz" else "d1-tel-fija-depto"
        for col, raw_val in tr.items():
            yr_s = (col or "").strip()
            if not yr_s.isdigit():
                continue
            val = _parse_number(raw_val)
            if val is None:
                continue
            rows.append(
                _bd_row(
                    serie_id=serie_id,
                    fuente_catalogo_id="F005",
                    indicador_u4ssc="D1-02",
                    tema="Infraestructura TIC",
                    indicador="Líneas telefónicas fijas en servicio",
                    anio=int(yr_s),
                    periodo=yr_s,
                    nivel_territorial=nivel,
                    desagregacion=desag,
                    valor=val,
                    unidad="líneas",
                    fuente_archivo="distribucion-de-lineas-telefonicas-fijas-en-servicio.csv",
                    notas="Telefonía fija (no banda ancha); serie departamental/nacional INE.",
                )
            )
            tel_count += 1
    stats["telefonia_fija_rows"] = tel_count

    # 2. Localidades con fibra óptica 2020 (F004, CSV)
    fo_path = d1_raw / "localidades_fo_2020.csv"
    fo_rows = _read_delimited(fo_path, delimiter=",")
    fo_depts: Counter[str] = Counter()
    fo_ocr_fixes = 0
    fo_obs_explicit = 0
    fo_murillo_020101 = 0
    fo_murillo_total = 0
    for fr in fo_rows:
        dept_norm, fixed = _normalize_dept_ocr(fr.get("Departamento", ""))
        if fixed:
            fo_ocr_fixes += 1
        fo_depts[dept_norm] += 1
        if (fr.get("Observaciones") or "").strip():
            fo_obs_explicit += 1
        prov = _norm_key(fr.get("Provincia", ""))
        mun = _norm_key(fr.get("Municipio", ""))
        if "murillo" in prov:
            fo_murillo_total += 1
            if mun in {"la paz", "nuestra senora de la paz"}:
                fo_murillo_020101 += 1
    rows.append(
        _bd_row(
            serie_id="d1-fo-localidades-2020",
            fuente_catalogo_id="F004",
            indicador_u4ssc="D1-02;D1-04",
            tema="Infraestructura TIC",
            indicador="Localidades con fibra óptica (contexto 2020)",
            anio=2020,
            periodo="2020",
            nivel_territorial="nacional",
            desagregacion="Bolivia (Total)",
            valor=sum(fo_depts.values()),
            unidad="localidades",
            fuente_archivo="localidades_fo_2020.csv",
            notas=f"{fo_obs_explicit} con observación explícita; {fo_ocr_fixes} variantes OCR de departamento normalizadas; {fo_murillo_020101} en municipio La Paz (020101).",
        )
    )
    for dept, count in sorted(fo_depts.items()):
        extra = (
            f"Incluye {fo_murillo_total} en Prov. Murillo (Mecapaca/Palca); {fo_murillo_020101} en municipio La Paz (020101)."
            if dept == "La Paz"
            else "Ámbito departamental; no corresponde al municipio 020101."
        )
        rows.append(
            _bd_row(
                serie_id="d1-fo-localidades-2020",
                fuente_catalogo_id="F004",
                indicador_u4ssc="D1-02;D1-04",
                tema="Infraestructura TIC",
                indicador="Localidades con fibra óptica (contexto 2020)",
                anio=2020,
                periodo="2020",
                nivel_territorial="departamental",
                desagregacion=f"{dept} (depto.)",
                valor=count,
                unidad="localidades",
                fuente_archivo="localidades_fo_2020.csv",
                notas=extra,
            )
        )
    stats["fo_localidades_total"] = sum(fo_depts.values())
    stats["fo_la_paz_depto"] = fo_depts.get("La Paz", 0)
    stats["fo_municipio_020101"] = fo_murillo_020101
    stats["fo_ocr_fixes"] = fo_ocr_fixes

    # 3. Localidades con kioscos electrónicos 2020 (F003, CSV)
    kio_path = d1_raw / "localidades_kioscos_electronicos_2020.csv"
    kio_rows = _read_delimited(kio_path, delimiter=",")
    kio_depts: Counter[str] = Counter()
    kio_ocr_fixes = 0
    kio_murillo_total = 0
    kio_murillo_020101 = 0
    for kr in kio_rows:
        dept_norm, fixed = _normalize_dept_ocr(kr.get("Departamento", ""))
        if fixed:
            kio_ocr_fixes += 1
        kio_depts[dept_norm] += 1
        prov = _norm_key(kr.get("Provincia", ""))
        mun = _norm_key(kr.get("Municipio", ""))
        if "murillo" in prov:
            kio_murillo_total += 1
            if mun in {"la paz", "nuestra senora de la paz"}:
                kio_murillo_020101 += 1
    rows.append(
        _bd_row(
            serie_id="d1-kioscos-2020",
            fuente_catalogo_id="F003",
            indicador_u4ssc="D1-05;D1-07",
            tema="Infraestructura TIC",
            indicador="Localidades con kioscos electrónicos (contexto 2020)",
            anio=2020,
            periodo="2020",
            nivel_territorial="nacional",
            desagregacion="Bolivia (Total)",
            valor=sum(kio_depts.values()),
            unidad="localidades",
            fuente_archivo="localidades_kioscos_electronicos_2020.csv",
            notas=f"{kio_ocr_fixes} variantes OCR de departamento normalizadas (incluye LaPaz->La Paz); fuente no define kiosco electrónico.",
        )
    )
    for dept, count in sorted(kio_depts.items()):
        extra = (
            f"Incluye {kio_murillo_total} en Prov. Murillo (Achocalla); {kio_murillo_020101} en municipio La Paz (020101)."
            if dept == "La Paz"
            else "Ámbito departamental; no corresponde al municipio 020101."
        )
        rows.append(
            _bd_row(
                serie_id="d1-kioscos-2020",
                fuente_catalogo_id="F003",
                indicador_u4ssc="D1-05;D1-07",
                tema="Infraestructura TIC",
                indicador="Localidades con kioscos electrónicos (contexto 2020)",
                anio=2020,
                periodo="2020",
                nivel_territorial="departamental",
                desagregacion=f"{dept} (depto.)",
                valor=count,
                unidad="localidades",
                fuente_archivo="localidades_kioscos_electronicos_2020.csv",
                notas=extra,
            )
        )
    stats["kioscos_total"] = sum(kio_depts.values())
    stats["kioscos_la_paz_depto"] = kio_depts.get("La Paz", 0)
    stats["kioscos_municipio_020101"] = kio_murillo_020101
    stats["kioscos_ocr_fixes"] = kio_ocr_fixes

    # 4. Ciudadanía Digital (F006, 9 CSVs, TODOS nacional — sin desagregación municipal)
    annual_specs = [
        (
            "aprobaciones_por_dia_exitosas.csv",
            "|",
            "fecha",
            "cantidad aprobados",
            "d1-cd-aprobaciones",
            "Aprobaciones exitosas en Ciudadanía Digital (nacional)",
            "aprobaciones",
            "Sin desagregación municipal; archivo diario agregado por año.",
        ),
        (
            "autenticaciones_realizadas_exito_v2.csv",
            ",",
            "fecha",
            "cantidad",
            "d1-cd-autenticaciones",
            "Autenticaciones exitosas v2 en Ciudadanía Digital (nacional)",
            "autenticaciones",
            "Sin desagregación municipal; difiere en 435 registros en 2021 vs archivo por sistema.",
        ),
        (
            "ciudadanos_por_dia_que_aprueban.csv",
            "|",
            "fecha",
            "numero",
            "d1-cd-ciudadanos-aprueban",
            "Ciudadanos que aprueban por día — muestra parcial (nacional)",
            "ciudadanos",
            "Archivo de 100 filas (extracto parcial); sin desagregación municipal.",
        ),
        (
            "cuentas_activadas_entidad.csv",
            "|",
            "fecha",
            "count",
            "d1-cd-cuentas-activadas",
            "Cuentas activadas en Ciudadanía Digital (nacional)",
            "cuentas",
            "Sin desagregación municipal; 9 filas tienen columna nombre vacía en origen.",
        ),
        (
            "registros_firmados.csv",
            "|",
            "fecha",
            "count",
            "d1-cd-registros-firmados",
            "Registros firmados en Ciudadanía Digital (nacional)",
            "registros",
            "Sin desagregación municipal; archivo diario agregado por año.",
        ),
    ]
    for fname, delim, dcol, vcol, sid, label, unit, note in annual_specs:
        fpath = cd_dir / fname
        by_yr: defaultdict[int, float] = defaultdict(float)
        empty_entity = 0
        for rec in _read_delimited(fpath, delimiter=delim):
            yr_s = (rec.get(dcol) or "").strip()[:4]
            val = _parse_number(rec.get(vcol))
            if yr_s.isdigit() and val is not None:
                by_yr[int(yr_s)] += val
            if "nombre" in rec and not (rec.get("nombre") or "").strip():
                empty_entity += 1
        final_note = note
        if fname == "cuentas_activadas_entidad.csv":
            final_note = f"Sin desagregación municipal; {empty_entity} filas tienen sigla de entidad vacía."
        for yr, total in sorted(by_yr.items()):
            rows.append(
                _bd_row(
                    serie_id=sid,
                    fuente_catalogo_id="F006",
                    indicador_u4ssc="D1-07",
                    tema="Gobierno Digital",
                    indicador=label,
                    anio=yr,
                    periodo=str(yr),
                    nivel_territorial="nacional",
                    desagregacion="Bolivia (Total)",
                    valor=total,
                    unidad=unit,
                    fuente_archivo=f"ciudadania-digital/{fname}",
                    notas=final_note,
                )
            )

    # Preregistros v1 and v2 kept SEPARATE (v2 overlaps v1 from 2020-10-27 onward)
    for fname, sid, note in [
        (
            "preregistros_portal_aplicacion_v1.csv",
            "d1-cd-preregistros-v1",
            "Serie v1 (2017–2021). NO sumar con v2: se solapa desde 2020-10-27.",
        ),
        (
            "preregistros_portal_aplicacion_v2.csv",
            "d1-cd-preregistros-v2",
            "Serie v2 (2020-10-27 a 2021-12-29). NO sumar con v1: mismo total 2021 (104 592).",
        ),
    ]:
        fpath = cd_dir / fname
        agg: defaultdict[tuple[int, str], float] = defaultdict(float)
        for rec in _read_delimited(fpath, delimiter="|"):
            yr_s = (rec.get("fecha_creacion") or "").strip()[:4]
            if not yr_s.isdigit():
                continue
            yr = int(yr_s)
            for col_name, d_label in (
                ("total", "Total"),
                ("cantidad_web", "Web"),
                ("cantidad_movil", "Móvil"),
            ):
                val = _parse_number(rec.get(col_name))
                if val is not None:
                    agg[(yr, d_label)] += val
        for (yr, d_label), total in sorted(agg.items()):
            rows.append(
                _bd_row(
                    serie_id=sid,
                    fuente_catalogo_id="F006",
                    indicador_u4ssc="D1-07",
                    tema="Gobierno Digital",
                    indicador=f"Preregistros en portal/aplicación Ciudadanía Digital ({sid[-2:]})",
                    anio=yr,
                    periodo=str(yr),
                    nivel_territorial="nacional",
                    desagregacion=d_label,
                    valor=total,
                    unidad="preregistros",
                    fuente_archivo=f"ciudadania-digital/{fname}",
                    notas=note,
                )
            )

    # Autenticaciones por sistema y año (64 rows + 2 annual totals)
    auth_sys_path = cd_dir / "autenticaciones_realizadas_exito_v2_x_sistema_year.csv"
    auth_sys_totals: defaultdict[int, float] = defaultdict(float)
    auth_sys_rows = _read_delimited(auth_sys_path, delimiter=",")
    for rec in auth_sys_rows:
        yr = _parse_int(rec.get("anio"))
        val = _parse_number(rec.get("cantidad"))
        sistema = _clean_text(rec.get("sistema", ""))
        if yr is None or val is None or not sistema:
            continue
        auth_sys_totals[yr] += val
        rows.append(
            _bd_row(
                serie_id="d1-cd-autenticaciones-sistema",
                fuente_catalogo_id="F006",
                indicador_u4ssc="D1-07",
                tema="Gobierno Digital",
                indicador="Autenticaciones exitosas por sistema (Ciudadanía Digital, nacional)",
                anio=yr,
                periodo=str(yr),
                nivel_territorial="nacional",
                desagregacion=sistema,
                valor=val,
                unidad="autenticaciones",
                fuente_archivo="ciudadania-digital/autenticaciones_realizadas_exito_v2_x_sistema_year.csv",
                notas="Ámbito nacional por sistema público; sin desagregación municipal.",
            )
        )
    for yr, total in sorted(auth_sys_totals.items()):
        rows.append(
            _bd_row(
                serie_id="d1-cd-autenticaciones-sistema",
                fuente_catalogo_id="F006",
                indicador_u4ssc="D1-07",
                tema="Gobierno Digital",
                indicador="Autenticaciones exitosas por sistema (Ciudadanía Digital, nacional)",
                anio=yr,
                periodo=str(yr),
                nivel_territorial="nacional",
                desagregacion="Bolivia (Total sistemas)",
                valor=total,
                unidad="autenticaciones",
                fuente_archivo="ciudadania-digital/autenticaciones_realizadas_exito_v2_x_sistema_year.csv",
                notas="Suma de los sistemas publicados; ámbito nacional.",
            )
        )

    # Operadores de registro por entidad (14 entidades + total; sin columna fecha, recurso 2021-12-30)
    ops_path = cd_dir / "operadores_registro_entidad-1.csv"
    ops_rows = _read_delimited(ops_path, delimiter="|")
    ops_total = 0.0
    for rec in ops_rows:
        entidad = _clean_text(rec.get("nombre", ""))
        val = _parse_number(rec.get("cantidad_operadores"))
        if not entidad or val is None:
            continue
        ops_total += val
        rows.append(
            _bd_row(
                serie_id="d1-cd-operadores-entidad",
                fuente_catalogo_id="F006",
                indicador_u4ssc="D1-07",
                tema="Gobierno Digital",
                indicador="Operadores de registro habilitados por entidad (nacional)",
                anio=2021,
                periodo="2021 (corte recurso)",
                nivel_territorial="nacional",
                desagregacion=entidad,
                valor=val,
                unidad="operadores",
                fuente_archivo="ciudadania-digital/operadores_registro_entidad-1.csv",
                notas="Archivo sin columna de fecha; última modificación del recurso en datos.gob.bo: 2021-12-30.",
            )
        )
    rows.append(
        _bd_row(
            serie_id="d1-cd-operadores-entidad",
            fuente_catalogo_id="F006",
            indicador_u4ssc="D1-07",
            tema="Gobierno Digital",
            indicador="Operadores de registro habilitados por entidad (nacional)",
            anio=2021,
            periodo="2021 (corte recurso)",
            nivel_territorial="nacional",
            desagregacion="Bolivia (Total 14 entidades)",
            valor=ops_total,
            unidad="operadores",
            fuente_archivo="ciudadania-digital/operadores_registro_entidad-1.csv",
            notas="Suma de 14 entidades nacionales; corte recurso 2021-12-30.",
        )
    )
    stats["ciudadania_digital_operadores_total"] = int(ops_total)

    # 5. D3 CPV 2012 municipal row 020101 (F012)
    cpv_path = (
        repo_root
        / "paquetes"
        / "D3-oportunidades-bienestar"
        / "data"
        / "raw"
        / "indicadores_municipios_cpv-2012_cod.csv"
    )
    cpv_rows = _read_delimited(cpv_path, delimiter=",")
    lpz_matches = [r for r in cpv_rows if re.sub(r"\D", "", r.get("cod.mun", "")).zfill(6) == "020101"]
    if len(lpz_matches) != 1:
        raise ValueError(f"Expected exactly 1 row for 020101 in {cpv_path}, found {len(lpz_matches)}")
    lpz = lpz_matches[0]
    cpv_count = 0
    for col, u4_id, label, anio, periodo, unit in _CPV2012_SPECS:
        val = _parse_number(lpz.get(col))
        if val is None:
            continue
        rows.append(
            _bd_row(
                serie_id="d3-cpv2012-020101",
                fuente_catalogo_id="F012",
                indicador_u4ssc=u4_id,
                tema="Demografía y Educación (CPV 2012)",
                indicador=label,
                anio=anio,
                periodo=periodo,
                nivel_territorial="municipal",
                desagregacion="Municipio de La Paz (020101)",
                valor=val,
                unidad=unit,
                fuente_archivo="indicadores_municipios_cpv-2012_cod.csv",
                notas=f"Columna origen: {col}; definiciones censales 2012 no verificadas contra diccionario INE.",
            )
        )
        cpv_count += 1
    stats["cpv2012_020101_rows"] = cpv_count
    stats["base_digital_total_rows"] = len(rows)
    return rows, stats


# ---------------------------------------------------------------------------
# D5 Educación Urbana (reconciled, geocoded, PII-free)
# ---------------------------------------------------------------------------

def _parse_distrito_num(raw: str) -> int | None:
    m = re.search(r"\b(\d{1,2})\b", str(raw or ""))
    if not m:
        return None
    d = int(m.group(1))
    return d if 1 <= d <= 23 else None


def _reconcile_territory(
    declared_macro: str,
    declared_dist: str,
    lat: float | None,
    lon: float | None,
    spatial_index: LaPazSpatialIndex | None,
) -> tuple[str, str, str, bool, bool]:
    """Return `(macro_cod, macro_nom, dist_cod, geo_validado, was_reconciled)`."""
    d_num = _parse_distrito_num(declared_dist)
    m_clean = _norm_key(re.sub(r"-?\s*cerrado", "", declared_macro, flags=re.IGNORECASE))
    declared_m_pair = MACRODISTRITOS.get(m_clean)

    if lat is not None and lon is not None and spatial_index is not None:
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is not None:
            reconciled = bool(
                (declared_m_pair and declared_m_pair[0] != match.macrodistrito_codigo)
                or (d_num is not None and str(d_num) != match.distrito_codigo)
            )
            return (
                match.macrodistrito_codigo,
                match.macrodistrito_nombre,
                match.distrito_codigo,
                True,
                reconciled,
            )

    # Fallback: enforce canonical DISTRITO_TO_MACRO hierarchy (never cross-macro mismatch)
    if d_num is not None and d_num in DISTRITO_TO_MACRO:
        cod_m, nom_m = DISTRITO_TO_MACRO[d_num]
        reconciled = bool(declared_m_pair and declared_m_pair[0] != cod_m)
        return cod_m, nom_m, str(d_num), False, reconciled

    if declared_m_pair is not None:
        return declared_m_pair[0], declared_m_pair[1], "", False, False

    return "", "", "", False, False


def _derive_internet_bool(payer_raw: str) -> bool | None:
    """Derive honest internet flag strictly from `Quien paga el servicio de internet?`."""
    s = _norm_key(payer_raw)
    if not s:
        return None
    if s in {"no aplica", "ninguno", "no"}:
        return False
    return True


def _extract_educacion_urbana(
    repo_root: Path,
    spatial_index: LaPazSpatialIndex | None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    lib_dir = repo_root / "paquetes" / "D5-educacion-urbana" / "liberado"
    inf_path = lib_dir / "bd_edu_dat_infraestructuras_2024.csv"
    rel_path = lib_dir / "bd_edu_dat_relevamiento_ue.csv"

    inf_raw = _read_delimited(inf_path, delimiter=",")
    rel_raw = _read_delimited(rel_path, delimiter=",")

    stats: dict[str, Any] = {
        "infra_raw_rows": len(inf_raw),
        "rel_raw_nonblank_rows": len(rel_raw),
        "infra_sie_merged_disjoint": 0,
        "infra_sie_dedup_exact": 0,
        "infra_sie_overlap_skipped": 0,
        "infra_without_sie": 0,
        "rel_sie_dedup": 0,
        "rel_without_sie": 0,
        "rel_orphan_rows_skipped": 0,
        "joined_both": 0,
        "only_infra": 0,
        "only_rel": 0,
        "coords_parsed": 0,
        "coords_rejected": 0,
        "geo_validado_count": 0,
        "macro_dist_reconciled": 0,
        "closed_or_limit_rows": 0,
        "pii_scrubbed": 0,
    }

    # Index infraestructuras_2024 by normalized codigo_sie; preserve rows without valid SIE
    infra_by_sie: dict[str, dict[str, Any]] = {}
    infra_no_sie: list[dict[str, Any]] = []

    for r in inf_raw:
        sie = _normalize_sie(r.get("CÓDIGO SIE", ""))
        entry: dict[str, Any] = {
            "codigo_sie": sie,
            "unidad_educativa": _clean_text(r.get("NOMBRE UNIDAD EDUCATIVA", "")),
            "tipo_centro": _clean_text(r.get("TIPO CENTRO EDUCATIVO UNACE", "")),
            "propiedad": _clean_text(r.get("PROPIEDAD INFRAESTRUCTURA II 2024", "")),
            "macro_raw": (r.get("MACRODISTRITO") or "").strip(),
            "dist_raw": (r.get("DISTRITO") or "").strip(),
            "inicial": _parse_int(r.get("INICIAL")),
            "primaria": _parse_int(r.get("PRIMARIA")),
            "secundaria": _parse_int(r.get("SECUNDARIA")),
            "cee": _parse_int(r.get("CEE")),
            "cea": _parse_int(r.get("CEA")),
            "total_estudiantes": _parse_int(r.get("TOTAL ESTUDIANTES")),
        }
        if not sie:
            infra_no_sie.append(entry)
            stats["infra_without_sie"] += 1
            continue

        if sie not in infra_by_sie:
            infra_by_sie[sie] = entry
            continue

        prev = infra_by_sie[sie]
        level_keys = ("inicial", "primaria", "secundaria", "cee", "cea")
        prev_levels = tuple(prev[k] or 0 for k in level_keys)
        new_levels = tuple(entry[k] or 0 for k in level_keys)
        if prev_levels == new_levels and (prev["total_estudiantes"] or 0) == (entry["total_estudiantes"] or 0):
            stats["infra_sie_dedup_exact"] += 1
            continue

        # Merge disjoint level splits (e.g., 80730165 LA MERCED "A": Inicial=162 + Primaria=667)
        if all((a == 0 or b == 0) for a, b in zip(prev_levels, new_levels)):
            merged_sum = 0
            for k in level_keys:
                val = (prev[k] or 0) + (entry[k] or 0)
                prev[k] = val
                merged_sum += val
            prev["total_estudiantes"] = merged_sum
            for text_k in ("tipo_centro", "propiedad", "unidad_educativa"):
                if not prev[text_k] and entry[text_k]:
                    prev[text_k] = entry[text_k]
            stats["infra_sie_merged_disjoint"] += 1
        else:
            # Never silently double-count overlapping level splits
            if (entry["total_estudiantes"] or 0) > (prev["total_estudiantes"] or 0):
                infra_by_sie[sie] = entry
            stats["infra_sie_overlap_skipped"] += 1

    # Index relevamiento_ue by normalized codigo_sie
    rel_sie_col = "CODIGO SIE (Sistema de Información Educativa)"
    rel_by_sie: dict[str, dict[str, Any]] = {}
    rel_no_sie: list[dict[str, Any]] = []
    for r in rel_raw:
        # Pick matching keys defensively against trailing spaces
        def _g(prefix: str) -> str:
            for k, v in r.items():
                if k.strip().lower().startswith(prefix.lower()):
                    return str(v or "")
            return ""

        sie = _normalize_sie(r.get(rel_sie_col) or _g("CODIGO SIE"))
        coord_raw = _g("Introduzca las coordenadas").strip()
        lat_lon = parse_dms_or_decimal(coord_raw) if coord_raw else None
        if coord_raw:
            if lat_lon is not None:
                stats["coords_parsed"] += 1
            else:
                stats["coords_rejected"] += 1

        entry = {
            "codigo_sie": sie,
            "unidad_educativa": _clean_text(_g("Unidad Educativa")),
            "macro_raw": _g("Macrodistrito").strip(),
            "dist_raw": _g("Distrito").strip(),
            "zona": _clean_text(_g("Zona")),
            "turno": _clean_text(_g("Turno")),
            "niveles": _clean_text(_g("Nivel(es)")),
            "total_estudiantes": _parse_int(_g("Numero de estudiantes:")),
            "inicial": _parse_int(_g("Numero de estudiantes- Inicial")),
            "primaria": _parse_int(_g("Numero de estudiantes- primaria")),
            "secundaria": _parse_int(_g("Numero de estudiantes- secundaria")),
            "aulas": _parse_int(_g("Con cuantas aulas")),
            "tiene_internet": _derive_internet_bool(_g("Quien paga el servicio de internet")),
            "tiene_laboratorio": _parse_bool(_g("¿Cuenta con laboratorio de computación")),
            "computadoras_total": _parse_int(_g("Número total de computadoras")),
            "computadoras_funcionando": _parse_int(_g("Número de computadoras en funcionamiento")),
            "acceso_silla_ruedas": _parse_bool(_g("¿Las puertas y pasillos permiten el ingreso de sillas de ruedas")),
            "tiene_agua": _parse_bool(_g("Cuenta con agua potable")),
            "tiene_electricidad": _parse_bool(_g("¿Cuenta con energía eléctrica")),
            "reciclaje": _parse_bool(_g("¿Realiza reciclaje diferenciado")),
            "lat": lat_lon[0] if lat_lon else None,
            "lon": lat_lon[1] if lat_lon else None,
        }
        if not sie:
            if not entry["unidad_educativa"]:
                stats["rel_orphan_rows_skipped"] += 1
                continue
            rel_no_sie.append(entry)
            stats["rel_without_sie"] += 1
            continue
        if sie in rel_by_sie:
            stats["rel_sie_dedup"] += 1
            continue
        rel_by_sie[sie] = entry

    combined: list[dict[str, Any]] = []

    def _build_record(inf: dict[str, Any] | None, rel: dict[str, Any] | None) -> dict[str, Any]:
        sie = (inf or rel or {}).get("codigo_sie", "")
        lat = rel["lat"] if rel else None
        lon = rel["lon"] if rel else None
        declared_macro = (rel["macro_raw"] if (rel and rel["macro_raw"]) else (inf["macro_raw"] if inf else ""))
        declared_dist = (rel["dist_raw"] if (rel and rel["dist_raw"]) else (inf["dist_raw"] if inf else ""))
        macro_cod, macro_nom, dist_cod, geo_ok, was_rec = _reconcile_territory(
            declared_macro, declared_dist, lat, lon, spatial_index
        )
        if geo_ok:
            stats["geo_validado_count"] += 1
        if was_rec:
            stats["macro_dist_reconciled"] += 1

        tipo_centro = inf["tipo_centro"] if inf else ""
        if "CERRADO" in tipo_centro.upper() or "LIMITE" in tipo_centro.upper() or "CERRADO" in declared_macro.upper():
            stats["closed_or_limit_rows"] += 1

        # Prefer official 2024 infra enrollment when present; fallback to relevamiento
        tot_est = inf["total_estudiantes"] if (inf and inf["total_estudiantes"] is not None) else (rel["total_estudiantes"] if rel else None)
        inicial = inf["inicial"] if (inf and inf["inicial"] is not None) else (rel["inicial"] if rel else None)
        primaria = inf["primaria"] if (inf and inf["primaria"] is not None) else (rel["primaria"] if rel else None)
        secundaria = inf["secundaria"] if (inf and inf["secundaria"] is not None) else (rel["secundaria"] if rel else None)

        return {
            "codigo_sie": sie,
            "unidad_educativa": (inf["unidad_educativa"] if (inf and inf["unidad_educativa"]) else (rel["unidad_educativa"] if rel else "")),
            "tipo_centro": tipo_centro,
            "propiedad": inf["propiedad"] if inf else "",
            "macrodistrito_codigo": macro_cod,
            "macrodistrito_nombre": macro_nom,
            "distrito_codigo": dist_cod,
            "zona": rel["zona"] if rel else "",
            "turno": rel["turno"] if rel else "",
            "niveles": rel["niveles"] if rel else "",
            "total_estudiantes": tot_est,
            "inicial": inicial,
            "primaria": primaria,
            "secundaria": secundaria,
            "aulas": rel["aulas"] if rel else None,
            "tiene_internet": rel["tiene_internet"] if rel else None,
            "tiene_laboratorio": rel["tiene_laboratorio"] if rel else None,
            "computadoras_total": rel["computadoras_total"] if rel else None,
            "computadoras_funcionando": rel["computadoras_funcionando"] if rel else None,
            "acceso_silla_ruedas": rel["acceso_silla_ruedas"] if rel else None,
            "tiene_agua": rel["tiene_agua"] if rel else None,
            "tiene_electricidad": rel["tiene_electricidad"] if rel else None,
            "reciclaje": rel["reciclaje"] if rel else None,
            "lat": lat,
            "lon": lon,
            "geo_validado": geo_ok,
        }

    all_sies = sorted(set(infra_by_sie) | set(rel_by_sie))
    for sie in all_sies:
        inf = infra_by_sie.get(sie)
        rel = rel_by_sie.get(sie)
        if inf and rel:
            stats["joined_both"] += 1
        elif inf:
            stats["only_infra"] += 1
        else:
            stats["only_rel"] += 1
        combined.append(_build_record(inf, rel))

    for inf in infra_no_sie:
        stats["only_infra"] += 1
        combined.append(_build_record(inf, None))
    for rel in rel_no_sie:
        stats["only_rel"] += 1
        combined.append(_build_record(None, rel))

    # Strict allowlist & PII scrubber
    combined, scrubbed = _strip_pii_from_rows(combined, DATATON_EDUCACION_COLUMNS)
    stats["pii_scrubbed"] = scrubbed
    stats["pii_hallazgos"] = _scan_pii_hits(combined, columns=DATATON_EDUCACION_COLUMNS)
    stats["educacion_total_rows"] = len(combined)

    combined.sort(
        key=lambda r: (
            int(r["macrodistrito_codigo"]) if r["macrodistrito_codigo"].isdigit() else 99,
            int(r["distrito_codigo"]) if r["distrito_codigo"].isdigit() else 99,
            r["codigo_sie"] or "ZZZZZZZZ",
            r["unidad_educativa"],
        )
    )
    return combined, stats


def _is_closed_or_limit_row(row: dict[str, Any]) -> bool:
    tipo = str(row.get("tipo_centro") or "").upper()
    return "CERRADO" in tipo or "LIMITE" in tipo


def compute_education_territorial_aggregates(
    educacion_rows: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Aggregate education KPIs by `macrodistrito_codigo` and `distrito_codigo`."""

    def _agg(key_field: str) -> dict[str, dict[str, Any]]:
        buckets: dict[str, dict[str, Any]] = {}
        for row in educacion_rows:
            code = str(row.get(key_field) or "").strip()
            if not code or _is_closed_or_limit_row(row):
                continue
            b = buckets.setdefault(
                code,
                {
                    "unidades_educativas": 0,
                    "estudiantes_2024": 0,
                    "_net_true": 0,
                    "_net_den": 0,
                    "_lab_true": 0,
                    "_lab_den": 0,
                },
            )
            b["unidades_educativas"] += 1
            est = row.get("total_estudiantes")
            if isinstance(est, (int, float)) and not isinstance(est, bool):
                b["estudiantes_2024"] += int(est)
            net = row.get("tiene_internet")
            if isinstance(net, bool):
                b["_net_den"] += 1
                if net:
                    b["_net_true"] += 1
            lab = row.get("tiene_laboratorio")
            if isinstance(lab, bool):
                b["_lab_den"] += 1
                if lab:
                    b["_lab_true"] += 1

        out: dict[str, dict[str, Any]] = {}
        for code in sorted(buckets, key=lambda c: int(c) if c.isdigit() else 999):
            b = buckets[code]
            out[code] = {
                "unidades_educativas": b["unidades_educativas"],
                "estudiantes_2024": b["estudiantes_2024"],
                "ue_con_internet_pct": (
                    round((b["_net_true"] / b["_net_den"]) * 100.0, 1) if b["_net_den"] > 0 else None
                ),
                "ue_con_laboratorio_pct": (
                    round((b["_lab_true"] / b["_lab_den"]) * 100.0, 1) if b["_lab_den"] > 0 else None
                ),
            }
        return out

    return _agg("macrodistrito_codigo"), _agg("distrito_codigo")


_GEOJSON_SAFE_PROPS: tuple[str, ...] = (
    "codigo_sie",
    "unidad_educativa",
    "tipo_centro",
    "propiedad",
    "macrodistrito_codigo",
    "macrodistrito_nombre",
    "distrito_codigo",
    "zona",
    "turno",
    "niveles",
    "total_estudiantes",
    "aulas",
    "tiene_internet",
    "tiene_laboratorio",
    "computadoras_total",
    "computadoras_funcionando",
    "acceso_silla_ruedas",
    "tiene_agua",
    "tiene_electricidad",
    "reciclaje",
    "geo_validado",
)


def build_school_geojson(educacion_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a compact RFC 7946 FeatureCollection of geocoded schools (zero PII)."""
    features: list[dict[str, Any]] = []
    for row in educacion_rows:
        lat = row.get("lat")
        lon = row.get("lon")
        if lat is None or lon is None:
            continue
        if not _in_la_paz_bbox(float(lat), float(lon)):
            continue
        props = {k: row.get(k) for k in _GEOJSON_SAFE_PROPS if not _PII_COL_RE.search(k)}
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(float(lon), 5), round(float(lat), 5)],
                },
                "properties": props,
            }
        )
    return {"type": "FeatureCollection", "features": features}


# ---------------------------------------------------------------------------
# U4SSC 94-meta crosswalk (91 U4SSC + 3 D5 fichas)
# ---------------------------------------------------------------------------

# Verified deterministic mapping rules:
# meta_id -> (estado_deseado, requiere_tipo, requiere_id, nivel_sugerido, enlace_vista, enlace_parametro, fuente_resumen)
# Every rule with requiere_tipo is verified against ACTUALLY loaded datasets before granting "con_datos"!
_META_RULES: dict[str, tuple[str, str, str, int, str, str, str]] = {
    # D1 — La base digital (8)
    "D1-01": (
        "con_datos",
        "federado",
        "geodatos-censo-2024",
        4,
        "indicadores",
        "vista=federados&tema=Conectividad",
        "Censo 2024 (geodatos-censo-2024): Hogares con internet móvil o fijo (%, municipal 020101).",
    ),
    "D1-02": (
        "fuente_candidata",
        "base_digital",
        "F005",
        2,
        "datos",
        "paquete=dataton&tabla=base_digital",
        "Solo telefonía fija departamental/nacional 1996–2016 (F005) y localidades con fibra óptica 2020 (F004); sin suscripciones municipales de banda ancha.",
    ),
    "D1-04": (
        "fuente_candidata",
        "base_digital",
        "F004",
        2,
        "datos",
        "paquete=dataton&tabla=base_digital",
        "Localidades con fibra óptica 2020 (F004): 71 en depto. La Paz, 0 en municipio 020101; sin cobertura 3G/4G municipal.",
    ),
    "D1-05": (
        "fuente_candidata",
        "base_digital",
        "F003",
        2,
        "datos",
        "paquete=dataton&tabla=base_digital",
        "Localidades con kioscos electrónicos 2020 (F003): 35 en depto. La Paz, 0 en municipio 020101; falta inventario Chukuta Online.",
    ),
    "D1-06": (
        "con_datos",
        "gamlp_any",
        "",
        4,
        "datos",
        "",
        "Catálogo abierto integrado GAMLP (Anuario Estadístico), fuentes federadas y paquetes Datatón.",
    ),
    "D1-07": (
        "con_datos",
        "federado",
        "tramites-bo",
        4,
        "indicadores",
        "vista=federados&tema=Gesti%C3%B3n",
        "Trámites municipales publicados (tramites-bo, 2026) + Ciudadanía Digital nacional (F006, 2017–2021).",
    ),
    # D2 — Servicios urbanos inteligentes (12)
    "D2-07": (
        "fuente_candidata",
        "federado",
        "gtfs-teleferico",
        2,
        "territorio",
        "metrica=estacionesTeleferico",
        "GTFS estático de Mi Teleférico (estaciones y rutas); sin datos dinámicos en tiempo real.",
    ),
    "D2-11": (
        "con_datos",
        "educacion",
        "",
        3,
        "territorio",
        "metrica=estudiantes2024",
        "BD EDU DAT (DEDH): internet, laboratorio y computadoras por unidad educativa relevada (cobertura parcial del padrón).",
    ),
    # D3 — Oportunidades y bienestar (32)
    "D3-01": (
        "con_datos",
        "federado",
        "geodatos-censo-2024",
        4,
        "indicadores",
        "vista=federados&tema=Servicios",
        "Censo 2024 (geodatos-censo-2024): Hogares con energía eléctrica (%, municipal 020101).",
    ),
    "D3-06": (
        "fuente_candidata",
        "federado",
        "geodatos-censo-2024",
        2,
        "indicadores",
        "vista=federados&tema=Econom%C3%ADa",
        "Censo 2024 reporta tasa de ocupación y participación laboral; no desempleo directo U4SSC.",
    ),
    "D3-08": (
        "con_datos",
        "federado",
        "seprec-data",
        4,
        "territorio",
        "metrica=empresasSeprec",
        "SEPREC (seprec-data, 2026): empresas registradas en el municipio y por macrodistrito (proxy sin corte por tamaño PyME).",
    ),
    "D3-10": (
        "fuente_candidata",
        "gamlp",
        "2.03.01.csv",
        2,
        "indicadores",
        "categoria=1&serie=2.03.01.csv",
        "GAMLP 2.03.01.csv reporta ocupación por actividad económica y macrodistrito (proxy parcial para turismo).",
    ),
    "D3-11": (
        "con_datos",
        "federado",
        "geodatos-censo-2024",
        4,
        "indicadores",
        "vista=federados&tema=Educaci%C3%B3n",
        "Censo 2024: asistencia escolar 4–17 años (municipal) + CPV 2012 (020101) + matrícula BD EDU DAT 2024.",
    ),
    "D3-12": (
        "fuente_candidata",
        "federado",
        "universities-institutes",
        2,
        "indicadores",
        "vista=federados&tema=Educaci%C3%B3n",
        "Oferta de universidades/carreras/plazas (2025) y nivel superior CPV 2012 (020101); sin graduados anuales.",
    ),
    "D3-13": (
        "con_datos",
        "federado",
        "geodatos-censo-2024",
        4,
        "indicadores",
        "vista=federados&tema=Educaci%C3%B3n",
        "Censo 2024: tasa de alfabetismo 15+ años (municipal) + CPV 2012 t_taf>15 (020101).",
    ),
    "D3-17": (
        "con_datos",
        "gamlp",
        "3.02.03.01.07.csv",
        4,
        "indicadores",
        "categoria=6&serie=3.02.03.01.07.csv",
        "GAMLP 3.02.03.01.07.csv: personal en estaciones y módulos policiales por macrodistrito y distrito (2010–2023).",
    ),
    "D3-19": (
        "con_datos",
        "federado",
        "portales-mp",
        4,
        "territorio",
        "metrica=robos2025",
        "Ministerio Público (portales-mp, 2025), OBSCD (violencia familiar 2019–2025) y OJO (feminicidios municipal).",
    ),
    "D3-23": (
        "con_datos",
        "gamlp",
        "3.04.03.01.02.csv",
        4,
        "indicadores",
        "categoria=7&serie=3.04.03.01.02.csv",
        "GAMLP 3.04.03.01.02.csv: inversión programada y ejecutada en museos municipales (Bs, 2010–2024).",
    ),
    "D3-25": (
        "con_datos",
        "gamlp",
        "2.02.03.csv",
        4,
        "indicadores",
        "categoria=1&serie=2.02.03.csv",
        "GAMLP 2.02.03.csv (NBI por macrodistrito y distrito, 2018 y 2024) + 2.02.01.csv (líneas de pobreza).",
    ),
    "D3-26": (
        "con_datos",
        "federado",
        "elecciones-bolivia",
        4,
        "indicadores",
        "vista=federados&tema=Participaci%C3%B3n",
        "OEP / elecciones-bolivia: tasa de participación electoral municipal (Elecciones Generales 2020).",
    ),
    "D3-29": (
        "con_datos",
        "gamlp",
        "3.04.03.02.07.csv",
        4,
        "indicadores",
        "categoria=7&serie=3.04.03.02.07.csv",
        "GAMLP museos (3.04.03.02.07.csv), bibliotecas (3.04.03.02.13.csv) y miradores (4.04.csv).",
    ),
    "D3-28": (
        "con_datos",
        "federado",
        "geodatos-censo-2024",
        4,
        "indicadores",
        "vista=federados&tema=Salud",
        "Censo 2024 (geodatos-censo-2024): cobertura de salud municipal (%) + serie SNIS (2001–2025).",
    ),
    "D3-30": (
        "fuente_candidata",
        "federado",
        "inmobiliaria-bo",
        2,
        "territorio",
        "metrica=precioM2Venta",
        "Precios medianos de oferta inmobiliaria USD/m² por macrodistrito (2026); no mide gasto de hogares en vivienda.",
    ),
    # D4 — Sostenibilidad y resiliencia (39)
    "D4-01": (
        "con_datos",
        "federado",
        "geodatos-censo-2024",
        4,
        "indicadores",
        "vista=federados&tema=Servicios",
        "Censo 2024 (geodatos-censo-2024): población con acceso a agua mejorada (%, municipal 020101).",
    ),
    "D4-02": (
        "con_datos",
        "federado",
        "geodatos-censo-2024",
        4,
        "indicadores",
        "vista=federados&tema=Servicios",
        "Censo 2024 (geodatos-censo-2024): hogares con agua por cañería de red (%, municipal 020101).",
    ),
    "D4-05": (
        "con_datos",
        "federado",
        "geodatos-censo-2024",
        4,
        "indicadores",
        "vista=federados&tema=Servicios",
        "Censo 2024 (geodatos-censo-2024): población con saneamiento mejorado y hogares con baño (%).",
    ),
    "D4-06": (
        "con_datos",
        "gamlp",
        "3.01.01.02.08.csv",
        4,
        "indicadores",
        "categoria=9&serie=3.01.01.02.08.csv",
        "GAMLP 3.01.01.02.08.csv: residuos sólidos transportados a rellenos sanitarios (toneladas, 2010–2024).",
    ),
    "D4-07": (
        "con_datos",
        "federado",
        "gtfs-teleferico",
        3,
        "territorio",
        "metrica=estacionesTeleferico",
        "Mi Teleférico GTFS (estaciones y rutas por macrodistrito); red por cable metropolitana (no incluye transporte municipal).",
    ),
    "D4-16": (
        "fuente_candidata",
        "gamlp",
        "3.03.01.01.03.csv",
        2,
        "indicadores",
        "categoria=4&serie=3.03.01.01.03.csv",
        "GAMLP catastro y trazos viales (3.03.01.01.03/.09/.14); no mide zonificación U4SSC completa.",
    ),
    "D4-26": (
        "con_datos",
        "aire_or_gamlp",
        "3.01.01.03.03.csv",
        4,
        "territorio",
        "metrica=estacionesAire",
        "GAMLP PM10/NO2/O3 (3.01.01.03.01–.04) + estaciones Red MoniCA / SIARH (ICA mensual 2016–2026).",
    ),
    "D4-28": (
        "con_datos",
        "gamlp",
        "3.01.01.02.10.csv",
        3,
        "indicadores",
        "categoria=9&serie=3.01.01.02.10.csv",
        "GAMLP 3.01.01.02.10.csv (residuos reciclables recuperados en UE, kg) + disposición en rellenos sanitarios (.08.csv).",
    ),
    "D4-29": (
        "fuente_candidata",
        "gamlp",
        "3.03.01.03.01.csv",
        2,
        "indicadores",
        "categoria=5&serie=3.03.01.03.01.csv",
        "GAMLP EMAVERDE (nuevos equipamientos recreativos y ornamentales); falta superficie de área verde por habitante.",
    ),
    "D4-33": (
        "fuente_candidata",
        "gamlp",
        "3.03.01.03.01.csv",
        2,
        "indicadores",
        "categoria=5&serie=3.03.01.03.01.csv",
        "GAMLP EMAVERDE (3.03.01.03.01.csv) y deporte recreativo (3.04.01.02.01.csv); cobertura parcial.",
    ),
    # D5 — Fichas de educación urbana (3)
    "D5-01": (
        "con_datos",
        "educacion",
        "",
        3,
        "territorio",
        "metrica=estudiantes2024",
        "BD EDU DAT (DEDH 2024): infraestructura física, digital y matrícula por unidad educativa (geocodificación parcial).",
    ),
    "D5-02": (
        "con_datos",
        "gamlp",
        "3.02.02.04.03.csv",
        3,
        "indicadores",
        "categoria=3&serie=3.02.02.04.03.csv",
        "Parcial: matrícula BD EDU DAT + desayuno escolar (3.02.02.04.03.csv) + Censo 2024/2012; falta promoción/reprobación/abandono.",
    ),
    "D5-03": (
        "con_datos",
        "gamlp",
        "3.04.03.02.13.csv",
        3,
        "indicadores",
        "categoria=7&serie=3.04.03.02.13.csv",
        "GAMLP bibliotecas (3.04.03.02.13.csv), museos (.07.csv) y deporte recreativo (3.04.01.02.01.csv); falta inventario juvenil/digital.",
    ),
}

# Strict SIT keyword fallback (promotes ONLY "brecha" -> "fuente_candidata", never to "con_datos")
_SIT_CANDIDATE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "D3-15": ("mortalidad materna", "razon de mortalidad materna"),
    "D3-16": ("medicos", "personal medico"),
    "D3-18": ("bomberos",),
    "D3-20": ("hechos de transito", "accidentes de transito", "fatalidades"),
    "D3-27": ("camas hospitalarias", "camas de internacion"),
    "D4-08": ("ciclovia", "bicicleta"),
    "D4-27": ("gases de efecto invernadero", "emisiones de gei", "huella de carbono"),
    "D4-32": ("areas protegidas", "area protegida"),
    "D4-34": ("ruido", "contaminacion acustica"),
    "D4-35": ("desastres naturales", "emergencias atendidas", "eventos adversos"),
    "D4-39": ("zonas de riesgo", "riesgo muy alto", "mapa de riesgos"),
}

_D5_FICHAS: list[dict[str, str]] = [
    {
        "id": "D5-01",
        "desafio": "D5",
        "categoria": "Infraestructura escolar",
        "tipo": "FICHA_D5",
        "nombre": "Ficha 5.1 — Infraestructura física y digital educativa",
        "disponibilidad_bolivia": "Media",
        "disponibilidad_la_paz": "Alta (BD EDU DAT)",
        "fuentes_candidatas": "BD EDU DAT (DEDH); Establecimientos educativos 2016 (F010)",
        "fuentes_catalogo": "F033;F010;F021;F023",
        "productor_fuente": "DEDH (GAMLP); Ministerio de Educación",
        "responsable_desafio": "Dirección de Educación y Desarrollo Humano (DEDH), punto focal",
        "brecha": "Unificar códigos SIE, completar coordenadas y conectividad escolar del 100 % de las unidades educativas.",
    },
    {
        "id": "D5-02",
        "desafio": "D5",
        "categoria": "Educación escolar",
        "tipo": "FICHA_D5",
        "nombre": "Ficha 5.2 — Radiografía de la educación paceña",
        "disponibilidad_bolivia": "Alta",
        "disponibilidad_la_paz": "Media",
        "fuentes_candidatas": "BD EDU DAT; Censo 2012/2024; SIE Ministerio de Educación",
        "fuentes_catalogo": "F033;F010;F023;F021;F012;F014",
        "productor_fuente": "DEDH (GAMLP); Ministerio de Educación; INE",
        "responsable_desafio": "Dirección de Educación y Desarrollo Humano (DEDH), punto focal",
        "brecha": "Faltan series agregadas de promoción, reprobación, abandono y capacidad por unidad educativa × año × nivel.",
    },
    {
        "id": "D5-03",
        "desafio": "D5",
        "categoria": "Aprendizaje urbano",
        "tipo": "FICHA_D5",
        "nombre": "Ficha 5.3 — Oportunidades urbanas de aprendizaje",
        "disponibilidad_bolivia": "Media",
        "disponibilidad_la_paz": "Media",
        "fuentes_candidatas": "Anuario GAMLP (bibliotecas/museos/deportes); OpenStreetMap (F026)",
        "fuentes_catalogo": "F026",
        "productor_fuente": "GAMLP (SMCT/SMEDS); OpenStreetMap",
        "responsable_desafio": "Dirección de Educación y Desarrollo Humano (DEDH), punto focal",
        "brecha": "Consolidar inventario georreferenciado de centros culturales, espacios deportivos, programas juveniles y formación digital.",
    },
]


def _load_csv_rows_if_exists(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    return _read_delimited(path, delimiter=",")


def _build_metas_u4ssc(
    repo_root: Path,
    *,
    nivel_antes_map: dict[str, int],
    gamlp_codigos: set[str],
    federado_fuentes: set[str],
    has_air_stations: bool,
    base_digital_fuentes: set[str],
    has_educacion: bool,
    catalogo_sit_indice_rows: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    csv_path = repo_root / "catalogo" / "indicadores_u4ssc.csv"
    raw_items = _read_delimited(csv_path, delimiter=",")
    all_items: list[dict[str, str]] = list(raw_items) + list(_D5_FICHAS)

    sit_norm: list[tuple[str, str, str]] = []
    if catalogo_sit_indice_rows:
        for sr in catalogo_sit_indice_rows:
            cid = str(sr.get("cdr_id") or sr.get("codigo_tabla") or "").strip()
            tit = str(sr.get("titulo") or "").strip()
            if cid and tit:
                sit_norm.append((cid, tit, _norm_key(tit)))

    out: list[dict[str, Any]] = []
    for item in all_items:
        meta_id = (item.get("id") or "").strip()
        desafio = (item.get("desafio") or "").strip()
        nivel_antes = max(0, min(5, int(nivel_antes_map.get(desafio, 0))))
        fuentes_cat = (item.get("fuentes_catalogo") or "").strip()

        estado = "brecha"
        nivel_actual = 1 if fuentes_cat else 0
        enlace_vista = ""
        enlace_param = ""
        fuente_resumen = (
            "Fuente externa referenciada en catálogo, sin datos municipales verificados."
            if fuentes_cat
            else "Sin fuente municipal verificada en el catálogo."
        )

        rule = _META_RULES.get(meta_id)
        if rule is not None:
            desired, req_type, req_id, suggested_lvl, vista, param, resumen = rule
            available = False
            if req_type == "federado":
                available = req_id in federado_fuentes
            elif req_type == "gamlp":
                available = req_id in gamlp_codigos
            elif req_type == "gamlp_any":
                available = bool(gamlp_codigos) or bool(federado_fuentes) or bool(base_digital_fuentes)
            elif req_type == "base_digital":
                available = req_id in base_digital_fuentes
            elif req_type == "educacion":
                available = has_educacion
            elif req_type == "aire_or_gamlp":
                available = has_air_stations or (req_id in gamlp_codigos)

            if available:
                estado = desired
                nivel_actual = max(0, min(5, suggested_lvl))
                enlace_vista = vista
                enlace_param = param
                fuente_resumen = resumen
            elif desired == "con_datos" and fuentes_cat:
                estado = "fuente_candidata"
                nivel_actual = 2
                fuente_resumen = f"Fuente candidata registrada ({fuentes_cat}); datos aún no cargados en data/normalized."

        # Optional unambiguous SIT keyword match promotes only brecha -> fuente_candidata
        if estado == "brecha" and sit_norm and meta_id in _SIT_CANDIDATE_KEYWORDS:
            kws = _SIT_CANDIDATE_KEYWORDS[meta_id]
            for cid, tit, tnorm in sit_norm:
                if any(kw in tnorm for kw in kws):
                    estado = "fuente_candidata"
                    nivel_actual = max(nivel_actual, 2)
                    enlace_vista = "datos"
                    enlace_param = f"paquete=sit&cuadro={cid}"
                    fuente_resumen = f"Candidato SIT {cid}: {tit[:140]}"
                    break

        # Hard invariant: automated pipeline NEVER assigns levels 6 or 7
        nivel_actual = max(0, min(5, int(nivel_actual)))

        out.append(
            {
                "meta_id": meta_id,
                "desafio": desafio,
                "categoria": _clean_text(item.get("categoria", "")),
                "tipo": _clean_text(item.get("tipo", "")),
                "nombre": _clean_text(item.get("nombre", "")),
                "disponibilidad_bolivia": _clean_text(item.get("disponibilidad_bolivia", "")),
                "disponibilidad_la_paz": _clean_text(item.get("disponibilidad_la_paz", "")),
                "fuentes_candidatas": _clean_text(item.get("fuentes_candidatas", "")),
                "fuentes_catalogo": _clean_text(fuentes_cat),
                "productor_fuente": _clean_text(item.get("productor_fuente", "")),
                "responsable_desafio": _clean_text(item.get("responsable_desafio", "")),
                "brecha_convocatoria": _clean_text(item.get("brecha", "")),
                "estado_cobertura": estado,
                "nivel_antes": nivel_antes,
                "nivel_actual": nivel_actual,
                "revision_humana_pendiente": True,
                "enlace_vista": enlace_vista,
                "enlace_parametro": enlace_param,
                "fuente_resumen": _clean_text(fuente_resumen),
            }
        )
    return out


# ---------------------------------------------------------------------------
# D1–D5 Scorecard (8 verifiable dimensions per docs/metricas.md)
# ---------------------------------------------------------------------------

def _round4(val: float | None) -> float | None:
    if val is None or not math.isfinite(val):
        return None
    return round(float(val), 4)


def _agg_baseline_dim(scorecard_json: dict[str, Any], dim: str) -> float | None:
    """Extract baseline dimension from `scorecard_antes.json` using exact num/den sums."""
    paq_dims = scorecard_json.get("paquete_dimensiones") or {}
    if dim in paq_dims:
        v = paq_dims[dim].get("valor")
        return _round4(float(v)) if v is not None else None

    recursos = scorecard_json.get("recursos") or {}
    num_sum = 0
    den_sum = 0
    for rec in recursos.values():
        m = rec.get(dim)
        if not isinstance(m, dict):
            continue
        if m.get("medible") is False or m.get("valor") is None:
            continue
        num = m.get("numerador")
        den = m.get("denominador")
        if num is not None and den is not None and den > 0:
            num_sum += int(num)
            den_sum += int(den)
    return _round4(num_sum / den_sum) if den_sum > 0 else None


def _is_empty_cell(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return not val.strip()
    return False


def _measure_base_digital_dims(
    rows: list[dict[str, Any]],
    *,
    is_municipal_expected: bool,
    has_reglas_uso: bool,
    has_manifest: bool,
    has_license: bool,
) -> dict[str, float | None]:
    if not rows:
        return {
            "completitud": None,
            "validez": None,
            "unicidad": None,
            "consistencia": None,
            "territorialidad": None,
            "documentacion": None,
            "trazabilidad": 2 / 3 if has_license else 1 / 3,
            "accesibilidad": 0.5,
        }

    cols = DATATON_BASE_DIGITAL_COLUMNS
    # Completitud: non-empty cells / (rows * cols)
    non_empty = sum(1 for r in rows for c in cols if not _is_empty_cell(r.get(c)))
    completitud = non_empty / (len(rows) * len(cols))

    # Validez: anio in 1990..2030, valor finite (allow negative rates like migration/growth),
    # nivel_territorial closed domain, fuente_catalogo_id ^F\d{3}$
    valid_ok = 0
    valid_den = 0
    for r in rows:
        if not _is_empty_cell(r.get("anio")):
            valid_den += 1
            if isinstance(r["anio"], int) and 1990 <= r["anio"] <= 2030:
                valid_ok += 1
        if not _is_empty_cell(r.get("valor")):
            valid_den += 1
            if isinstance(r["valor"], (int, float)) and math.isfinite(float(r["valor"])):
                valid_ok += 1
        if not _is_empty_cell(r.get("nivel_territorial")):
            valid_den += 1
            if r["nivel_territorial"] in {"municipal", "departamental", "nacional"}:
                valid_ok += 1
        if not _is_empty_cell(r.get("fuente_catalogo_id")):
            valid_den += 1
            if re.match(r"^F\d{3}$", str(r["fuente_catalogo_id"])):
                valid_ok += 1
    validez = valid_ok / valid_den if valid_den else None

    # Unicidad: unique composite key (serie_id, indicador, anio, desagregacion, fuente_archivo)
    keys = [
        (
            r.get("serie_id"),
            r.get("indicador"),
            r.get("anio"),
            r.get("desagregacion"),
            r.get("fuente_archivo"),
        )
        for r in rows
    ]
    key_counts = Counter(keys)
    unique_rows = sum(1 for k in keys if key_counts[k] == 1)
    unicidad = unique_rows / len(rows)

    # Consistencia: periodo references anio (or corte) and non-rate counts are >= 0
    cons_ok = 0
    cons_den = 0
    for r in rows:
        cons_den += 1
        period_ok = str(r.get("anio")) in str(r.get("periodo", ""))
        unit = str(r.get("unidad", "")).lower()
        val_ok = True if unit in {"%", "años"} else (float(r.get("valor", 0)) >= 0)
        if period_ok and val_ok:
            cons_ok += 1
    consistencia = cons_ok / cons_den if cons_den else None

    # Territorialidad: strictly measures municipal 020101 linkage (honest 0.0 for D1!)
    mun_rows = sum(1 for r in rows if r.get("nivel_territorial") == "municipal")
    territorialidad = mun_rows / len(rows)

    # Documentacion: all schema columns have explicit descriptions in this module's contract
    documentacion = 1.0

    # Trazabilidad: 3 components per docs/metricas.md (procedencia, catalog/checksum, manifest/changelog)
    traz_parts = [
        all(bool(r.get("fuente_archivo")) for r in rows),
        all(bool(r.get("fuente_catalogo_id")) for r in rows),
        has_manifest,
    ]
    trazabilidad = sum(1 for p in traz_parts if p) / 3.0

    # Accesibilidad: (open format ratio + license flag) / 2
    accesibilidad = (1.0 + (1.0 if has_license else 0.0)) / 2.0

    return {
        "completitud": _round4(completitud),
        "validez": _round4(validez),
        "unicidad": _round4(unicidad),
        "consistencia": _round4(consistencia),
        "territorialidad": _round4(territorialidad),
        "documentacion": _round4(documentacion),
        "trazabilidad": _round4(trazabilidad),
        "accesibilidad": _round4(accesibilidad),
    }


def _measure_educacion_dims(
    rows: list[dict[str, Any]],
    *,
    has_reglas_uso: bool,
    has_manifest: bool,
    has_license: bool,
) -> dict[str, float | None]:
    if not rows:
        return {k: None for k in (
            "completitud", "validez", "unicidad", "consistencia",
            "territorialidad", "documentacion", "trazabilidad", "accesibilidad",
        )}

    cols = DATATON_EDUCACION_COLUMNS
    non_empty = sum(1 for r in rows for c in cols if not _is_empty_cell(r.get(c)))
    completitud = non_empty / (len(rows) * len(cols))

    valid_ok = 0
    valid_den = 0
    for r in rows:
        sie = r.get("codigo_sie")
        if not _is_empty_cell(sie):
            valid_den += 1
            if re.match(r"^\d{6,9}$", str(sie)):
                valid_ok += 1
        est = r.get("total_estudiantes")
        if not _is_empty_cell(est):
            valid_den += 1
            if isinstance(est, int) and est >= 0:
                valid_ok += 1
        mc = r.get("macrodistrito_codigo")
        if not _is_empty_cell(mc):
            valid_den += 1
            if str(mc).isdigit() and 1 <= int(mc) <= 9:
                valid_ok += 1
        dc = r.get("distrito_codigo")
        if not _is_empty_cell(dc):
            valid_den += 1
            if str(dc).isdigit() and 1 <= int(dc) <= 23:
                valid_ok += 1
        lat = r.get("lat")
        lon = r.get("lon")
        if lat is not None and lon is not None:
            valid_den += 1
            if _in_la_paz_bbox(float(lat), float(lon)):
                valid_ok += 1
        for bcol in ("tiene_internet", "tiene_laboratorio", "acceso_silla_ruedas", "tiene_agua", "tiene_electricidad", "reciclaje"):
            bv = r.get(bcol)
            if bv is not None:
                valid_den += 1
                if isinstance(bv, bool):
                    valid_ok += 1
    validez = valid_ok / valid_den if valid_den else None

    # Unicidad per docs/metricas.md: unique complete keys / rows with complete key
    sies = [str(r.get("codigo_sie") or "").strip() for r in rows if str(r.get("codigo_sie") or "").strip()]
    sie_counts = Counter(sies)
    unique_sies = sum(1 for s in sies if sie_counts[s] == 1)
    unicidad = unique_sies / len(sies) if sies else None

    # Consistencia: pc_func <= pc_tot; inicial+primaria+secundaria <= total_estudiantes; distrito->macro matches DISTRITO_TO_MACRO
    cons_ok = 0
    cons_den = 0
    for r in rows:
        pc_t = r.get("computadoras_total")
        pc_f = r.get("computadoras_funcionando")
        if isinstance(pc_t, int) and isinstance(pc_f, int):
            cons_den += 1
            if pc_f <= pc_t:
                cons_ok += 1
        tot = r.get("total_estudiantes")
        if isinstance(tot, int):
            parts_sum = sum(int(r[k]) for k in ("inicial", "primaria", "secundaria") if isinstance(r.get(k), int))
            cons_den += 1
            if parts_sum <= tot:
                cons_ok += 1
        dc = str(r.get("distrito_codigo") or "")
        mc = str(r.get("macrodistrito_codigo") or "")
        if dc.isdigit() and int(dc) in DISTRITO_TO_MACRO and mc:
            cons_den += 1
            if DISTRITO_TO_MACRO[int(dc)][0] == mc:
                cons_ok += 1
    consistencia = cons_ok / cons_den if cons_den else None

    # Territorialidad: rows with valid geocoded coords inside La Paz bbox / total rows
    geo_rows = sum(
        1 for r in rows
        if r.get("lat") is not None and r.get("lon") is not None and _in_la_paz_bbox(float(r["lat"]), float(r["lon"]))
    )
    territorialidad = geo_rows / len(rows)

    documentacion = 1.0
    trazabilidad = sum(1 for flag in (True, True, has_manifest) if flag) / 3.0
    accesibilidad = (1.0 + (1.0 if has_license else 0.0)) / 2.0

    return {
        "completitud": _round4(completitud),
        "validez": _round4(validez),
        "unicidad": _round4(unicidad),
        "consistencia": _round4(consistencia),
        "territorialidad": _round4(territorialidad),
        "documentacion": _round4(documentacion),
        "trazabilidad": _round4(trazabilidad),
        "accesibilidad": _round4(accesibilidad),
    }


def _measure_air_quality_dims(
    est_rows: list[dict[str, str]],
    men_rows: list[dict[str, str]],
    *,
    has_reglas_uso: bool,
    has_manifest: bool,
) -> dict[str, float | None]:
    if not men_rows:
        return {
            "completitud": None,
            "validez": None,
            "unicidad": None,
            "consistencia": None,
            "territorialidad": None,
            "documentacion": None,
            "trazabilidad": 2 / 3 if has_reglas_uso else 1 / 3,
            "accesibilidad": 0.5,
        }
    cols = list(men_rows[0].keys())
    non_empty = sum(1 for r in men_rows for c in cols if not _is_empty_cell(r.get(c)))
    completitud = non_empty / (len(men_rows) * len(cols))

    valid_ok = 0
    valid_den = 0
    for r in men_rows:
        mes = _parse_int(r.get("mes"))
        if mes is not None:
            valid_den += 1
            if 1 <= mes <= 12:
                valid_ok += 1
        ica = _parse_number(r.get("ica_promedio"))
        if ica is not None:
            valid_den += 1
            if 0 <= ica <= 500:
                valid_ok += 1
        dias = _parse_int(r.get("dias_medidos"))
        if dias is not None:
            valid_den += 1
            if 1 <= dias <= 31:
                valid_ok += 1
    validez = valid_ok / valid_den if valid_den else None

    keys = [(r.get("estacion_id"), r.get("anio"), r.get("mes")) for r in men_rows]
    kc = Counter(keys)
    unicidad = sum(1 for k in keys if kc[k] == 1) / len(keys)

    cons_ok = 0
    cons_den = 0
    for r in men_rows:
        p = _parse_number(r.get("ica_promedio"))
        mx = _parse_number(r.get("ica_max"))
        if p is not None and mx is not None:
            cons_den += 1
            if p <= mx:
                cons_ok += 1
    consistencia = cons_ok / cons_den if cons_den else None

    if est_rows:
        est_geo = sum(
            1
            for r in est_rows
            if _parse_number(r.get("lat")) is not None
            and _parse_number(r.get("lon")) is not None
            and _in_la_paz_bbox(float(_parse_number(r["lat"])), float(_parse_number(r["lon"])))
        )
        territorialidad = est_geo / len(est_rows)
    else:
        territorialidad = None

    return {
        "completitud": _round4(completitud),
        "validez": _round4(validez),
        "unicidad": _round4(unicidad),
        "consistencia": _round4(consistencia),
        "territorialidad": _round4(territorialidad),
        "documentacion": 1.0,
        "trazabilidad": _round4(sum(1 for x in (True, True, has_manifest) if x) / 3.0),
        "accesibilidad": 1.0,
    }


def _compute_nivel_escala(
    dims: dict[str, float | None],
    *,
    has_source: bool,
    has_confirmed_owner: bool,
    has_known_periodicity: bool,
    has_reglas_uso: bool,
    thresholds: dict[str, float],
) -> int:
    """Strictly cumulative 0..5 automated proposal per `evaluacion/escala-preparacion-0-7.yml`."""
    if not has_source:
        return 0
    level = 1

    doc = dims.get("documentacion")
    if doc is not None and doc >= thresholds["documentacion"] and has_confirmed_owner and has_known_periodicity:
        level = 2
    else:
        return level

    comp = dims.get("completitud")
    val = dims.get("validez")
    uni = dims.get("unicidad")
    cons = dims.get("consistencia")
    if (
        comp is not None and comp >= thresholds["completitud"]
        and val is not None and val >= thresholds["validez"]
        and uni is not None and uni >= 1.0
        and cons is not None and cons >= thresholds["consistencia"]
    ):
        level = 3
    else:
        return level

    terr = dims.get("territorialidad")
    if terr is not None and terr >= thresholds["territorialidad"]:
        level = 4
    else:
        return level

    acc = dims.get("accesibilidad")
    if acc is not None and acc >= 1.0 and has_reglas_uso:
        level = 5

    # Levels 6 and 7 ALWAYS require human review
    return min(level, 5)


def _build_desafios_scorecard(
    repo_root: Path,
    data_dir: Path,
    *,
    metas_rows: list[dict[str, Any]],
    base_digital_rows: list[dict[str, Any]],
    educacion_rows: list[dict[str, Any]],
    air_est_rows: list[dict[str, str]],
    air_men_rows: list[dict[str, str]],
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    edicion = yaml.safe_load((repo_root / "edicion" / "edicion.yml").read_text(encoding="utf-8"))
    escala = yaml.safe_load(
        (repo_root / "evaluacion" / "escala-preparacion-0-7.yml").read_text(encoding="utf-8")
    )
    thresholds = {
        "documentacion": float(escala["umbrales"]["documentacion"]),
        "completitud": float(escala["umbrales"]["completitud"]),
        "validez": float(escala["umbrales"]["validez"]),
        "consistencia": float(escala["umbrales"]["consistencia"]),
        "territorialidad": float(escala["umbrales"]["territorialidad"]),
    }

    has_manifest = (data_dir / "manifest.json").exists()
    nivel_antes_map: dict[str, int] = {}
    out: list[dict[str, Any]] = []

    d1_rows = [r for r in base_digital_rows if r.get("fuente_catalogo_id") in {"F003", "F004", "F005", "F006"}]
    d3_rows = [r for r in base_digital_rows if r.get("fuente_catalogo_id") == "F012"]

    for d_meta in edicion["desafios"]:
        d_id = str(d_meta["id"])
        slug = str(d_meta["slug"])
        titulo = str(d_meta["titulo"])
        tipo = str(d_meta.get("tipo_indicadores") or "FICHA_D5")
        resp_obj = d_meta.get("responsable_dato") or {}
        responsable = str(resp_obj.get("unidad") or "")
        has_confirmed_owner = bool(resp_obj.get("sigla"))

        pkg_dir = repo_root / "paquetes" / DESAFIO_DIRS[d_id]
        nivel_json = json.loads((pkg_dir / "linea-base" / "nivel_antes.json").read_text(encoding="utf-8"))
        scorecard_json = json.loads((pkg_dir / "linea-base" / "scorecard_antes.json").read_text(encoding="utf-8"))
        nivel_antes = max(0, min(5, int(nivel_json["nivel_propuesto"])))
        nivel_antes_map[d_id] = nivel_antes
        fecha_lb = str(nivel_json.get("fecha") or scorecard_json.get("fecha") or "")

        dp_path = pkg_dir / "datapackage.json"
        has_license = False
        if dp_path.exists():
            dp_obj = json.loads(dp_path.read_text(encoding="utf-8"))
            has_license = bool(dp_obj.get("licenses") or (pkg_dir / "liberado" / "liberacion.yml").exists())
        has_reglas_uso = (pkg_dir / "reglas-de-uso.md").exists()

        # Indicator coverage breakdown from metas_rows
        d_metas = [m for m in metas_rows if m["desafio"] == d_id]
        n_total = len(d_metas)
        n_con = sum(1 for m in d_metas if m["estado_cobertura"] == "con_datos")
        n_cand = sum(1 for m in d_metas if m["estado_cobertura"] == "fuente_candidata")
        n_brecha = sum(1 for m in d_metas if m["estado_cobertura"] == "brecha")

        # Baseline 8 dimensions from scorecard_antes.json
        antes = {
            dim: _agg_baseline_dim(scorecard_json, dim)
            for dim in (
                "completitud", "validez", "unicidad", "consistencia",
                "territorialidad", "documentacion", "trazabilidad", "accesibilidad",
            )
        }

        # Actual 8 dimensions measured deterministically on real normalized outputs
        if d_id == "D1":
            actual = _measure_base_digital_dims(
                d1_rows,
                is_municipal_expected=True,
                has_reglas_uso=has_reglas_uso,
                has_manifest=has_manifest,
                has_license=has_license,
            )
            has_known_periodicity = True  # annual series / 2020 snapshots documented
        elif d_id == "D2":
            # D2 has no standalone normalized table for its 12 indicators
            actual = {
                "completitud": None,
                "validez": None,
                "unicidad": None,
                "consistencia": None,
                "territorialidad": None,
                "documentacion": None,
                "trazabilidad": _round4(2 / 3 if has_reglas_uso else 1 / 3),
                "accesibilidad": _round4((1.0 + (1.0 if has_license else 0.0)) / 2.0),
            }
            has_known_periodicity = False
        elif d_id == "D3":
            actual = _measure_base_digital_dims(
                d3_rows,
                is_municipal_expected=True,
                has_reglas_uso=has_reglas_uso,
                has_manifest=has_manifest,
                has_license=has_license,
            )
            has_known_periodicity = True  # censal
        elif d_id == "D4":
            actual = _measure_air_quality_dims(
                air_est_rows,
                air_men_rows,
                has_reglas_uso=has_reglas_uso,
                has_manifest=has_manifest,
            )
            has_known_periodicity = False  # 39-indicator package still lacks municipal periodicity for most series
        else:  # D5
            actual = _measure_educacion_dims(
                educacion_rows,
                has_reglas_uso=has_reglas_uso,
                has_manifest=has_manifest,
                has_license=has_license,
            )
            has_known_periodicity = True  # 2024 infraestructuras + relevamiento documented

        nivel_actual = _compute_nivel_escala(
            actual,
            has_source=(n_total > 0),
            has_confirmed_owner=has_confirmed_owner,
            has_known_periodicity=has_known_periodicity,
            has_reglas_uso=has_reglas_uso,
            thresholds=thresholds,
        )

        out.append(
            {
                "desafio": d_id,
                "slug": slug,
                "titulo": titulo,
                "tipo_indicadores": tipo,
                "total_indicadores": n_total,
                "con_datos": n_con,
                "fuente_candidata": n_cand,
                "brecha": n_brecha,
                "nivel_antes": nivel_antes,
                "nivel_antes_nombre": ESCALA_NOMBRES[nivel_antes],
                "nivel_actual": nivel_actual,
                "nivel_actual_nombre": ESCALA_NOMBRES[nivel_actual],
                "revision_humana_pendiente": True,
                "responsable": _clean_text(responsable),
                "fecha_linea_base": fecha_lb,
                "completitud_antes": antes["completitud"],
                "completitud_actual": actual["completitud"],
                "validez_antes": antes["validez"],
                "validez_actual": actual["validez"],
                "unicidad_antes": antes["unicidad"],
                "unicidad_actual": actual["unicidad"],
                "consistencia_antes": antes["consistencia"],
                "consistencia_actual": actual["consistencia"],
                "territorialidad_antes": antes["territorialidad"],
                "territorialidad_actual": actual["territorialidad"],
                "documentacion_antes": antes["documentacion"],
                "documentacion_actual": actual["documentacion"],
                "trazabilidad_antes": antes["trazabilidad"],
                "trazabilidad_actual": actual["trazabilidad"],
                "accesibilidad_antes": antes["accesibilidad"],
                "accesibilidad_actual": actual["accesibilidad"],
            }
        )
    return out, nivel_antes_map


# ---------------------------------------------------------------------------
# Federated rows export (strictly aligned with FEDERADO_COLUMNS)
# ---------------------------------------------------------------------------

def _fed_row(
    *,
    fuente_id: str,
    fuente_nombre: str,
    tema: str,
    indicador: str,
    anio: int,
    periodo: str,
    nivel_territorial: str,
    valor: float | int,
    unidad: str,
    url_fuente: str,
    macrodistrito_codigo: str = "",
    distrito_codigo: str = "",
    desagregacion: str = "Total",
) -> dict[str, Any]:
    val_f = round(float(valor), 4)
    val_out: float | int = int(round(val_f)) if abs(val_f - round(val_f)) < 1e-6 else round(val_f, 2)
    row = {
        "fuente_id": fuente_id,
        "fuente_nombre": fuente_nombre,
        "tema": tema,
        "indicador": indicador,
        "anio": int(anio),
        "periodo": periodo,
        "nivel_territorial": nivel_territorial,
        "macrodistrito_codigo": macrodistrito_codigo,
        "distrito_codigo": distrito_codigo,
        "desagregacion": desagregacion,
        "valor": val_out,
        "unidad": unidad,
        "repositorio": "Primero-Los-Datos-de-La-Paz/dataton-lapaz-2026-punto-cero",
        "url_fuente": url_fuente,
    }
    return {k: row[k] for k in FEDERADO_COLUMNS}


def build_federated_rows_from_dataton(
    base_digital_rows: list[dict[str, Any]],
    educacion_rows: list[dict[str, Any]],
    macro_aggregates: dict[str, dict[str, Any]] | None = None,
    *,
    dataton_repo_url: str = DATATON_REPO_URL,
) -> list[dict[str, Any]]:
    """Build federated indicator rows (`FEDERADO_COLUMNS`) from Datatón D1, D3, and D5."""
    out: list[dict[str, Any]] = []

    # D1 Base Digital key annual aggregates + D3 CPV 2012 municipal (020101)
    selected_series = {
        "d1-tel-fija-lpz",
        "d1-tel-fija-bol",
        "d1-fo-localidades-2020",
        "d1-kioscos-2020",
        "d1-cd-aprobaciones",
        "d1-cd-autenticaciones",
        "d1-cd-cuentas-activadas",
        "d1-cd-registros-firmados",
        "d3-cpv2012-020101",
    }
    for r in base_digital_rows:
        sid = str(r.get("serie_id") or "")
        if sid not in selected_series:
            continue
        desag = str(r.get("desagregacion") or "Total")
        # For FO / kioscos keep Bolivia Total + La Paz depto. (avoid cluttering with all 9 depts)
        if sid in {"d1-fo-localidades-2020", "d1-kioscos-2020"} and desag not in {"Bolivia (Total)", "La Paz (depto.)"}:
            continue
        # For CPV 2012 keep key core indicators (population, urban %, literacy, attendance, schooling, health)
        if sid == "d3-cpv2012-020101":
            keep_prefixes = (
                "Población total empadronada",
                "Población en área urbana",
                "Tasa de alfabetismo de 15 y más años — total",
                "Tasa de asistencia escolar 6–19 años — total",
                "Años promedio de estudio — total",
                "Último parto atendido en establecimiento de salud",
            )
            if not any(str(r.get("indicador", "")).startswith(p) for p in keep_prefixes):
                continue

        is_cpv = sid == "d3-cpv2012-020101"
        out.append(
            _fed_row(
                fuente_id="dataton-d3-cpv2012" if is_cpv else "dataton-d1-base-digital",
                fuente_nombre=(
                    "Datatón Punto Cero — INE Censo 2012 (F012)"
                    if is_cpv
                    else f"Datatón Punto Cero — Base Digital ({r.get('fuente_catalogo_id')})"
                ),
                tema="Educación" if is_cpv else "Conectividad",
                indicador=str(r["indicador"]),
                anio=int(r["anio"]),
                periodo=str(r["periodo"]),
                nivel_territorial=str(r["nivel_territorial"]),
                valor=float(r["valor"]),
                unidad=str(r["unidad"]),
                url_fuente=dataton_repo_url,
                desagregacion=desag,
            )
        )

    # D5 Educación Urbana municipal totals + macrodistrito breakdowns (strictly separated)
    active_ue = [r for r in educacion_rows if not _is_closed_or_limit_row(r)]
    if active_ue:
        total_ue = len(active_ue)
        total_est = sum(int(r["total_estudiantes"]) for r in active_ue if isinstance(r.get("total_estudiantes"), int))
        net_vals = [r["tiene_internet"] for r in active_ue if isinstance(r.get("tiene_internet"), bool)]
        lab_vals = [r["tiene_laboratorio"] for r in active_ue if isinstance(r.get("tiene_laboratorio"), bool)]

        out.append(
            _fed_row(
                fuente_id="dataton-d5-educacion",
                fuente_nombre="Datatón Punto Cero — DEDH BD EDU DAT",
                tema="Educación",
                indicador="Unidades educativas activas registradas (BD EDU DAT)",
                anio=2024,
                periodo="2024",
                nivel_territorial="municipal",
                valor=total_ue,
                unidad="unidades educativas",
                url_fuente=dataton_repo_url,
            )
        )
        out.append(
            _fed_row(
                fuente_id="dataton-d5-educacion",
                fuente_nombre="Datatón Punto Cero — DEDH BD EDU DAT",
                tema="Educación",
                indicador="Estudiantes matriculados en unidades educativas (BD EDU DAT 2024)",
                anio=2024,
                periodo="2024",
                nivel_territorial="municipal",
                valor=total_est,
                unidad="estudiantes",
                url_fuente=dataton_repo_url,
            )
        )
        if net_vals:
            out.append(
                _fed_row(
                    fuente_id="dataton-d5-educacion",
                    fuente_nombre="Datatón Punto Cero — DEDH BD EDU DAT",
                    tema="Educación",
                    indicador="Unidades educativas con internet (entre relevadas con respuesta)",
                    anio=2024,
                    periodo="2024",
                    nivel_territorial="municipal",
                    valor=round((sum(1 for x in net_vals if x) / len(net_vals)) * 100.0, 1),
                    unidad="%",
                    url_fuente=dataton_repo_url,
                    desagregacion=f"Subconjunto relevado (n={len(net_vals)})",
                )
            )
        if lab_vals:
            out.append(
                _fed_row(
                    fuente_id="dataton-d5-educacion",
                    fuente_nombre="Datatón Punto Cero — DEDH BD EDU DAT",
                    tema="Educación",
                    indicador="Unidades educativas con laboratorio de computación (entre relevadas)",
                    anio=2024,
                    periodo="2024",
                    nivel_territorial="municipal",
                    valor=round((sum(1 for x in lab_vals if x) / len(lab_vals)) * 100.0, 1),
                    unidad="%",
                    url_fuente=dataton_repo_url,
                    desagregacion=f"Subconjunto relevado (n={len(lab_vals)})",
                )
            )

    if macro_aggregates is None:
        macro_aggregates, _ = compute_education_territorial_aggregates(educacion_rows)
    macro_names = {code: name for code, name in MACRODISTRITOS.values()}
    for m_cod, agg in sorted(macro_aggregates.items(), key=lambda kv: int(kv[0]) if kv[0].isdigit() else 99):
        m_nom = macro_names.get(m_cod, m_cod)
        out.append(
            _fed_row(
                fuente_id="dataton-d5-educacion",
                fuente_nombre="Datatón Punto Cero — DEDH BD EDU DAT",
                tema="Educación",
                indicador="Unidades educativas activas por macrodistrito (BD EDU DAT)",
                anio=2024,
                periodo="2024",
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=m_cod,
                valor=int(agg["unidades_educativas"]),
                unidad="unidades educativas",
                url_fuente=dataton_repo_url,
                desagregacion=m_nom,
            )
        )
        out.append(
            _fed_row(
                fuente_id="dataton-d5-educacion",
                fuente_nombre="Datatón Punto Cero — DEDH BD EDU DAT",
                tema="Educación",
                indicador="Estudiantes matriculados por macrodistrito (BD EDU DAT 2024)",
                anio=2024,
                periodo="2024",
                nivel_territorial="macrodistrito",
                macrodistrito_codigo=m_cod,
                valor=int(agg["estudiantes_2024"]),
                unidad="estudiantes",
                url_fuente=dataton_repo_url,
                desagregacion=m_nom,
            )
        )
        if agg.get("ue_con_internet_pct") is not None:
            out.append(
                _fed_row(
                    fuente_id="dataton-d5-educacion",
                    fuente_nombre="Datatón Punto Cero — DEDH BD EDU DAT",
                    tema="Educación",
                    indicador="Unidades educativas con internet por macrodistrito (% relevadas)",
                    anio=2024,
                    periodo="2024",
                    nivel_territorial="macrodistrito",
                    macrodistrito_codigo=m_cod,
                    valor=float(agg["ue_con_internet_pct"]),
                    unidad="%",
                    url_fuente=dataton_repo_url,
                    desagregacion=m_nom,
                )
            )
        if agg.get("ue_con_laboratorio_pct") is not None:
            out.append(
                _fed_row(
                    fuente_id="dataton-d5-educacion",
                    fuente_nombre="Datatón Punto Cero — DEDH BD EDU DAT",
                    tema="Educación",
                    indicador="Unidades educativas con laboratorio por macrodistrito (% relevadas)",
                    anio=2024,
                    periodo="2024",
                    nivel_territorial="macrodistrito",
                    macrodistrito_codigo=m_cod,
                    valor=float(agg["ue_con_laboratorio_pct"]),
                    unidad="%",
                    url_fuente=dataton_repo_url,
                    desagregacion=m_nom,
                )
            )
    return out


# ---------------------------------------------------------------------------
# Public entrypoint
# ---------------------------------------------------------------------------

@dataclass
class DatatonResult:
    metas_rows: list[dict[str, Any]]
    desafios_rows: list[dict[str, Any]]
    base_digital_rows: list[dict[str, Any]]
    educacion_rows: list[dict[str, Any]]
    macro_aggregates: dict[str, dict[str, Any]]
    distrito_aggregates: dict[str, dict[str, Any]]
    schools_geojson: dict[str, Any]
    federated_rows: list[dict[str, Any]]
    stats: dict[str, Any] = field(default_factory=dict)


def _extract_from_local_root(
    repo_root: Path,
    data_dir: Path,
    *,
    catalogo_sit_indice_rows: list[dict[str, Any]] | None,
    spatial_index: LaPazSpatialIndex | None,
) -> DatatonResult:
    # Auto-load spatial index from TopoJSON if not explicitly supplied
    idx = spatial_index
    if idx is None:
        idx = _load_spatial_index_from_topojson(data_dir / "geo")

    base_digital_rows, bd_stats = _extract_base_digital_and_cpv(repo_root)
    educacion_rows, edu_stats = _extract_educacion_urbana(repo_root, idx)
    macro_agg, dist_agg = compute_education_territorial_aggregates(educacion_rows)
    schools_geojson = build_school_geojson(educacion_rows)

    norm_dir = data_dir / "normalized"
    gamlp_cat_rows = _load_csv_rows_if_exists(norm_dir / "gamlp_catalogo.csv")
    fed_rows_existing = _load_csv_rows_if_exists(norm_dir / "federado_indicadores.csv")
    air_est_rows = _load_csv_rows_if_exists(norm_dir / "calidad_aire_estaciones.csv")
    air_men_rows = _load_csv_rows_if_exists(norm_dir / "calidad_aire_mensual.csv")

    gamlp_codigos = {r["codigo_tabla"].strip() for r in gamlp_cat_rows if r.get("codigo_tabla")}
    federado_fuentes = {r["fuente_id"].strip() for r in fed_rows_existing if r.get("fuente_id")}
    base_digital_fuentes = {str(r["fuente_catalogo_id"]) for r in base_digital_rows if r.get("fuente_catalogo_id")}

    # Read baseline nivel_antes for metas first
    nivel_antes_map: dict[str, int] = {}
    for d_id, d_dir in DESAFIO_DIRS.items():
        n_path = repo_root / "paquetes" / d_dir / "linea-base" / "nivel_antes.json"
        n_obj = json.loads(n_path.read_text(encoding="utf-8"))
        nivel_antes_map[d_id] = max(0, min(5, int(n_obj["nivel_propuesto"])))

    metas_rows = _build_metas_u4ssc(
        repo_root,
        nivel_antes_map=nivel_antes_map,
        gamlp_codigos=gamlp_codigos,
        federado_fuentes=federado_fuentes,
        has_air_stations=bool(air_est_rows),
        base_digital_fuentes=base_digital_fuentes,
        has_educacion=bool(educacion_rows),
        catalogo_sit_indice_rows=catalogo_sit_indice_rows,
    )

    desafios_rows, _ = _build_desafios_scorecard(
        repo_root,
        data_dir,
        metas_rows=metas_rows,
        base_digital_rows=base_digital_rows,
        educacion_rows=educacion_rows,
        air_est_rows=air_est_rows,
        air_men_rows=air_men_rows,
    )

    federated_rows = build_federated_rows_from_dataton(
        base_digital_rows,
        educacion_rows,
        macro_agg,
    )

    stats = {
        **bd_stats,
        **edu_stats,
        "metas_total": len(metas_rows),
        "metas_con_datos": sum(1 for m in metas_rows if m["estado_cobertura"] == "con_datos"),
        "metas_fuente_candidata": sum(1 for m in metas_rows if m["estado_cobertura"] == "fuente_candidata"),
        "metas_brecha": sum(1 for m in metas_rows if m["estado_cobertura"] == "brecha"),
        "desafios_total": len(desafios_rows),
        "schools_geojson_features": len(schools_geojson["features"]),
        "federated_rows_total": len(federated_rows),
        "spatial_index_loaded": idx is not None,
    }
    return DatatonResult(
        metas_rows=metas_rows,
        desafios_rows=desafios_rows,
        base_digital_rows=base_digital_rows,
        educacion_rows=educacion_rows,
        macro_aggregates=macro_agg,
        distrito_aggregates=dist_agg,
        schools_geojson=schools_geojson,
        federated_rows=federated_rows,
        stats=stats,
    )


def extract_dataton(
    dataton_repo: Path | None = None,
    data_dir: Path = Path("data"),
    *,
    catalogo_sit_indice_rows: list[dict[str, Any]] | None = None,
    spatial_index: LaPazSpatialIndex | None = None,
    download_url: str | None = None,
    timeout: int = 60,
) -> DatatonResult:
    """Extract all 4 normalized Datatón tables, territorial aggregates, GeoJSON, and federated rows.

    Reads from `dataton_repo` if provided; otherwise safely downloads and extracts the
    GitHub tarball archive into a temporary directory (rejecting symlinks and traversal).
    """
    if dataton_repo is not None:
        return _extract_from_local_root(
            Path(dataton_repo),
            Path(data_dir),
            catalogo_sit_indice_rows=catalogo_sit_indice_rows,
            spatial_index=spatial_index,
        )

    url = download_url or DATATON_TARBALL_URL
    archive_bytes = _download_tarball(url, timeout=timeout)
    with tempfile.TemporaryDirectory(prefix="dataton-lapaz-") as tmp:
        extracted_root = safe_extract_tarball(archive_bytes, Path(tmp))
        return _extract_from_local_root(
            extracted_root,
            Path(data_dir),
            catalogo_sit_indice_rows=catalogo_sit_indice_rows,
            spatial_index=spatial_index,
        )
