"""Extractor and normalizer for `andres-chirinos/catalogo-lapaz` (SIT Portal Estadístico).

Reads `knowledge/classifications/cuadros-sit-indice.csv` (615 cuadros),
`knowledge/datasets/*.md`, and all 3 sibling ODKN bundles
(`sit-general-y-anexos`, `sit-grandes-cifras-parte-1`, `sit-grandes-cifras-parte-2`),
deduplicates overlaps against existing `gamlp_catalogo.csv` / `gamlp_observaciones.csv`,
emits compact tidy observations (`catalogo_sit_observaciones`) plus a rich index
(`catalogo_sit_indice`) and SIT↔Anuario crosswalk pairs for XKOS publishing.
"""

from __future__ import annotations

import ast
import csv
import io
import math
import re
import tarfile
import tempfile
import time
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import httpx
import pyarrow as pa
import yaml

from lapaz_datos.gamlp import (
    DISTRITO_TO_MACRO,
    MACRODISTRITOS,
    MACRO_RESIDUALS,
    _strip_accents_lower,
)

CATALOGO_SIT_DEFAULT_URL = (
    "https://github.com/andres-chirinos/catalogo-lapaz/archive/refs/heads/main.tar.gz"
)

BUNDLE_NAMES: tuple[str, ...] = (
    "sit-general-y-anexos",
    "sit-grandes-cifras-parte-1",
    "sit-grandes-cifras-parte-2",
)

CAPITULOS_SIT: dict[int, str] = {
    1: "Aspectos Generales",
    2: "Información General",
    3: "Grandes Cifras",
    4: "Anexos",
}

CATALOGO_SIT_INDICE_COLUMNS: list[str] = [
    "cdr_id",
    "codigo_tabla",
    "dab_id",
    "capitulo",
    "capitulo_nombre",
    "cdr_orden",
    "titulo",
    "unidad",
    "fuente",
    "portal_url",
    "bundle",
    "tiene_datos",
    "anio_min",
    "anio_max",
    "anios_distintos",
    "nivel_territorial",
    "filas",
    "chart_kind",
    "es_tasa_no_aditiva",
    "dedup_fuente_ganadora",
    "dedup_motivo",
    "notas_calidad",
]

# Compact observation schema: join `titulo`, `unidad`, `capitulo`, etc. via `cdr_id`.
CATALOGO_SIT_OBS_COLUMNS: list[str] = [
    "cdr_id",
    "codigo_tabla",
    "anio",
    "periodo",
    "nivel_territorial",
    "macrodistrito_codigo",
    "distrito_codigo",
    "unidad_territorial_raw",
    "dimension",
    "categoria",
    "valor",
]

CATALOGO_SIT_CROSSWALK_COLUMNS: list[str] = [
    "cdr_id",
    "codigo_tabla",
    "serie_id",
    "dab_id",
    "match_method",
    "dedup_fuente_ganadora",
    "sit_anio_min",
    "sit_anio_max",
    "sit_anios_distintos",
    "sit_filas",
    "anuario_anio_min",
    "anuario_anio_max",
    "anuario_anios_distintos",
    "anuario_filas",
    "motivo",
]

CATALOGO_SIT_INDICE_SCHEMA: pa.Schema = pa.schema(
    [
        ("cdr_id", pa.string()),
        ("codigo_tabla", pa.string()),
        ("dab_id", pa.string()),
        ("capitulo", pa.int64()),
        ("capitulo_nombre", pa.string()),
        ("cdr_orden", pa.int64()),
        ("titulo", pa.string()),
        ("unidad", pa.string()),
        ("fuente", pa.string()),
        ("portal_url", pa.string()),
        ("bundle", pa.string()),
        ("tiene_datos", pa.bool_()),
        ("anio_min", pa.int64()),
        ("anio_max", pa.int64()),
        ("anios_distintos", pa.int64()),
        ("nivel_territorial", pa.string()),
        ("filas", pa.int64()),
        ("chart_kind", pa.string()),
        ("es_tasa_no_aditiva", pa.bool_()),
        ("dedup_fuente_ganadora", pa.string()),
        ("dedup_motivo", pa.string()),
        ("notas_calidad", pa.string()),
    ]
)

CATALOGO_SIT_OBS_SCHEMA: pa.Schema = pa.schema(
    [
        ("cdr_id", pa.string()),
        ("codigo_tabla", pa.string()),
        ("anio", pa.int64()),
        ("periodo", pa.string()),
        ("nivel_territorial", pa.string()),
        ("macrodistrito_codigo", pa.string()),
        ("distrito_codigo", pa.string()),
        ("unidad_territorial_raw", pa.string()),
        ("dimension", pa.string()),
        ("categoria", pa.string()),
        ("valor", pa.float64()),
    ]
)

CATALOGO_SIT_CROSSWALK_SCHEMA: pa.Schema = pa.schema(
    [
        ("cdr_id", pa.string()),
        ("codigo_tabla", pa.string()),
        ("serie_id", pa.string()),
        ("dab_id", pa.string()),
        ("match_method", pa.string()),
        ("dedup_fuente_ganadora", pa.string()),
        ("sit_anio_min", pa.int64()),
        ("sit_anio_max", pa.int64()),
        ("sit_anios_distintos", pa.int64()),
        ("sit_filas", pa.int64()),
        ("anuario_anio_min", pa.int64()),
        ("anuario_anio_max", pa.int64()),
        ("anuario_anios_distintos", pa.int64()),
        ("anuario_filas", pa.int64()),
        ("motivo", pa.string()),
    ]
)

_MISSING_TOKENS: set[str] = {
    "",
    "-",
    "--",
    "---",
    "—",
    "–",
    "−",
    "n.d.",
    "n.d",
    "n/d",
    "nd",
    "n.a.",
    "n.a",
    "n/a",
    "na",
    "n.r.",
    "n.r",
    "n/r",
    "nr",
    "s.d.",
    "s.d",
    "s/d",
    "sd",
    "s.f.",
    "s.f",
    "s/f",
    "sf",
    "s.i.",
    "s.i",
    "s/i",
    "si",
    "n.c.",
    "n.c",
    "*",
    "**",
    "...",
    ",",
    "º",
    "sin o.e.",
    "(c.g.)",
}

_SAFE_NEGATIVE_NUM_RE = re.compile(
    r"^-(?:\d+(?:[.,]\d+)?|\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?:\.\d+)?)%?\Z"
)
_SAFE_DASH_MISSING_RE = re.compile(r"^-{1,3}\Z")
_FORMULA_TRIGGER_CHARS = ("=", "+", "-", "@", "\t", "\r", "\n", "\x0b", "\x0c")

_ES_MULTI_THOUSANDS_RE = re.compile(r"^-?[1-9]\d{0,2}(?:\.\d{3}){2,}(?:,\d+)?$")
_ES_DOT_COMMA_RE = re.compile(r"^-?[1-9]\d{0,2}\.\d{3},\d+$")
_EN_THOUSANDS_RE = re.compile(r"^-?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?$")
_SPACE_THOUSANDS_RE = re.compile(r"^-?[1-9]\d{0,2}(?: \d{3})+(?:,\d+)?$")
_COMMA_DECIMAL_RE = re.compile(r"^-?\d+,\d+$")
_INT_OR_DOT_DECIMAL_RE = re.compile(
    r"^-?(?:(?:\d+(?:\.\d+)?)|(?:\.\d+))(?:[eE][+-]?\d+)?$"
)
_TRAILING_FOOTNOTE_RE = re.compile(r"^(.+?)\s*\(\d{1,2}\)\s*$")

_YEAR_SIMPLE_RE = re.compile(r"^((?:19|20)\d{2})(?:\s*(\([^)]+\)))?$")
_YEAR_REPEATED_ANNOT_RE = re.compile(
    r"^((?:19|20)\d{2})\s*\(([^)]+)\)\s*\(\2\)$", re.IGNORECASE
)
_YEAR_FIVE_DIGIT_FOOTNOTE_RE = re.compile(r"^((?:19|20)\d{2})(\d)$")
_YEAR_RANGE_RE = re.compile(r"^((?:19|20)\d{2})\s*[-–/]\s*((?:19|20)\d{2})$")
_YEAR_PERIOD_PREFIX_RE = re.compile(r"^(.+?)\s*[-–]\s*((?:19|20)\d{2})$")
_SINGLE_YEAR_ANY_RE = re.compile(r"\b((?:19|20)\d{2})\b")

_SUBTOTAL_EXACT_TOKENS: set[str] = {
    "total",
    "total general",
    "total acumulado",
    "subtotal",
    "sub total",
}

_NON_ADDITIVE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"%"),
    re.compile(r"\bporcentaj"),
    re.compile(r"\bporcentual"),
    re.compile(r"\btasas?\b"),
    re.compile(r"\bindices?\b"),
    re.compile(r"\bpromedios?\b"),
    re.compile(r"\bmedia\b"),
    re.compile(r"\bmedianas?\b"),
    re.compile(r"°\s*c\b"),
    re.compile(r"\bgrados?\b"),
    re.compile(r"\bbs\.?\s*/\s*persona"),
    re.compile(r"\busd\s*/\s*m"),
    re.compile(r"\bbs\.?\s*/\s*m"),
    re.compile(r"(?:µ|u)g[a-z0-9]*\s*/\s*m"),
    re.compile(r"\brazon\b"),
    re.compile(r"\bdensidad\b"),
    re.compile(r"\bparticipacion\b"),
    re.compile(r"\brelacion\b"),
    re.compile(r"\besperanza\s+de\s+vida\b"),
    re.compile(r"\bper\s+capita\b"),
    re.compile(r"\bproporcion\b"),
    re.compile(r"\bcobertura\b"),
    re.compile(r"\bvariacion\b"),
    re.compile(r"\btipo\s+de\s+cambio\b"),
    re.compile(r"\btemperatura\b"),
    re.compile(r"\bhumedad\b"),
    re.compile(r"\bvelocidad\s+del\s+viento\b"),
    re.compile(r"\bnota\s+promedio\b"),
    re.compile(r"\bcalificacion\s+promedio\b"),
    re.compile(r"\bconcentracion\b"),
    re.compile(r"\binflacion\b"),
    re.compile(r"\bgini\b"),
)

_MONTH_HEADERS: set[str] = {
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "setiembre",
    "octubre",
    "noviembre",
    "diciembre",
}

_TERRITORIAL_GRANULARITY: dict[str, int] = {
    "nacional": 0,
    "departamental": 1,
    "municipal": 2,
    "estacion": 3,
    "macrodistrito": 4,
    "distrito_catastral": 5,
    "distrito_municipal": 6,
}

_ID_HEADERS: set[str] = {"id", "nro", "n°", "nº", "n", "no", "item"}
_WIDE_YEAR_COL_RE = re.compile(r"^((?:19|20)\d{2})(?:\s*\([^)]+\))?$")
_IGNORED_COL_RE = re.compile(r"^col_\d+$")


@dataclass
class CatalogoSitResult:
    """Normalized output of the `catalogo-lapaz` SIT extractor."""

    indice_rows: list[dict[str, Any]]
    observaciones_rows: list[dict[str, Any]]
    crosswalk_rows: list[dict[str, Any]]
    stats: dict[str, Any]


def sanitize_csv_text(val: str) -> str:
    """Neutralize OWASP CSV formula injection prefixes in text cells.

    Mirrors `lapaz_datos.pipeline._sanitize_csv_text` locally to avoid circular imports.
    """
    if not val:
        return val
    cleaned = val.replace("\r\n", " ").replace("\r", " ").replace("\n", " ")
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


def _norm_header(header: str) -> str:
    clean = _strip_accents_lower(re.sub(r"\s+", " ", header.strip()))
    return re.sub(r"[^a-z0-9]+", "_", clean).strip("_")


def _normalize_title_for_match(title: str) -> str:
    """Normalize table title for strict, unambiguous SIT↔Anuario matching."""
    text = unicodedata.normalize("NFKD", title or "")
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = re.sub(r"\(\s*(?:\d+|p|pry)\s*\)", " ", text)
    text = re.sub(
        r"\b(?:19|20)\d{2}(?:\s*[-–/y,]\s*(?:19|20)\d{2})+\b", " ", text
    )
    text = re.sub(r"\b(?:19|20)\d{2}\b", " ", text)
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    return text


def _clean_text(val: str) -> str:
    return re.sub(r"\s+", " ", (val or "").replace("\r", " ").replace("\n", " ")).strip()


def _unwrap_list_text(raw: str, *, is_station: bool = False) -> str:
    """Clean stringified Python list cells like `['Cota Cota ', ' CC ', '19']`."""
    s = _clean_text(raw)
    if not (s.startswith("[") and s.endswith("]")):
        return s
    try:
        parsed = ast.literal_eval(s)
    except (ValueError, SyntaxError):
        return s
    if not isinstance(parsed, list):
        return s
    items = [_clean_text(str(x)) for x in parsed if str(x).strip()]
    if not items:
        return ""
    if is_station and len(items) >= 2:
        # Station lists in SIT are typically `[name, code]` or `[name, code, distrito]`
        return f"{items[0]} ({items[1]})"
    return " | ".join(items)


def _extract_station_district(raw: str) -> str:
    """Extract optional municipal district (1..23) from station list `['Cota Cota', 'CC', '19']`."""
    s = _clean_text(raw)
    if not (s.startswith("[") and s.endswith("]")):
        return ""
    try:
        parsed = ast.literal_eval(s)
    except (ValueError, SyntaxError):
        return ""
    if isinstance(parsed, list) and len(parsed) >= 3:
        cand = str(parsed[2]).strip()
        if cand.isdigit():
            d_num = int(cand)
            if d_num in DISTRITO_TO_MACRO:
                return str(d_num)
    return ""


def parse_sit_number(raw: str) -> tuple[float | None, str]:
    """Parse a numeric token from SIT CSVs.

    Returns `(value, status)` where `status` is one of:
    `"ok"`, `"missing"`, `"multi_list"`, `"non_numeric"`.

    Preserves real `0.0` and negatives. Standard JSON dot-decimals (e.g. `99.375`,
    `541.875`) are parsed as decimals, while multi-dot (`1.234.567`), dot+comma
    (`1.234,56`), and comma+dot (`1,234.56`) are handled as thousands/decimal pairs.
    """
    s = (
        (raw or "")
        .replace("\xa0", " ")
        .replace("\u202f", " ")
        .replace("\u2009", " ")
        .strip()
    )
    if s.startswith("[") and s.endswith("]"):
        try:
            parsed = ast.literal_eval(s)
        except (ValueError, SyntaxError):
            return None, "non_numeric"
        if isinstance(parsed, list):
            if len(parsed) == 1:
                s = str(parsed[0]).strip()
            else:
                return None, "multi_list"

    if s.lower() in _MISSING_TOKENS:
        return None, "missing"

    # Strip trailing numeric footnote markers like `58 (1)` when prefix starts numeric
    m_fn = _TRAILING_FOOTNOTE_RE.match(s)
    if m_fn and re.match(r"^[+-−–—\(]?\s*\.?\d", m_fn.group(1)):
        s = m_fn.group(1).strip()

    s = s.rstrip("%").strip()
    if s.lower() in _MISSING_TOKENS:
        return None, "missing"

    # Accounting negative notation: `(123,4)` -> `-123,4`
    if s.startswith("(") and s.endswith(")") and len(s) > 2:
        inner = s[1:-1].strip().rstrip("%").strip()
        if inner and re.match(r"^\d", inner):
            s = "-" + inner

    if s.startswith(("−", "–", "—")):
        s = "-" + s[1:].lstrip()
    elif s.startswith("+"):
        s = s[1:].lstrip()

    val: float | None = None
    if _ES_MULTI_THOUSANDS_RE.match(s) or _ES_DOT_COMMA_RE.match(s):
        val = float(s.replace(".", "").replace(",", "."))
    elif _EN_THOUSANDS_RE.match(s):
        val = float(s.replace(",", ""))
    elif _SPACE_THOUSANDS_RE.match(s):
        val = float(s.replace(" ", "").replace(",", "."))
    elif _COMMA_DECIMAL_RE.match(s):
        val = float(s.replace(",", "."))
    elif _INT_OR_DOT_DECIMAL_RE.match(s):
        val = float(s)
    else:
        return None, "non_numeric"

    if not math.isfinite(val):
        return None, "non_numeric"
    return val, "ok"


def parse_sit_year(raw: str) -> tuple[int | None, str]:
    """Parse SIT `gestion` values into `(anio, periodo)`."""
    s = _clean_text(raw)
    if not s:
        return None, ""

    m_rep = _YEAR_REPEATED_ANNOT_RE.match(s)
    if m_rep:
        yr = int(m_rep.group(1))
        annot = m_rep.group(2).strip()
        return yr, f"{yr} ({annot})"

    m_simple = _YEAR_SIMPLE_RE.match(s)
    if m_simple:
        yr = int(m_simple.group(1))
        annot = (m_simple.group(2) or "").strip()
        periodo = f"{yr} {annot}" if annot else str(yr)
        return yr, periodo

    m_fn5 = _YEAR_FIVE_DIGIT_FOOTNOTE_RE.match(s)
    if m_fn5:
        yr = int(m_fn5.group(1))
        fn = m_fn5.group(2)
        return yr, f"{yr} ({fn})"

    m_rng = _YEAR_RANGE_RE.match(s)
    if m_rng:
        return int(m_rng.group(1)), s

    m_pre = _YEAR_PERIOD_PREFIX_RE.match(s)
    if m_pre:
        return int(m_pre.group(2)), s

    m_any = _SINGLE_YEAR_ANY_RE.search(s)
    if m_any:
        return int(m_any.group(1)), s

    return None, s


def _extract_single_year_from_text(text: str) -> int | None:
    """Extract a single unambiguous year from title/description when table lacks a year column."""
    years = sorted({int(m.group(1)) for m in _SINGLE_YEAR_ANY_RE.finditer(text or "")})
    if len(years) == 1:
        return years[0]
    return None


def extract_unit_and_fuente(
    description: str, titulo: str = "", value_header: str = ""
) -> tuple[str, str]:
    """Parse `(unidad, fuente)` from Frictionless `datapackage.yaml` description."""
    desc = _clean_text(description)
    unidad = ""
    fuente = ""

    m_unit = re.search(
        r"Unidad:\s*(.+?)(?:\.\s*Fuente:|\s*Fuente:|$)", desc, flags=re.IGNORECASE
    )
    if m_unit:
        u = m_unit.group(1).strip().rstrip(".").strip()
        if u.startswith("(") and u.endswith(")"):
            u = u[1:-1].strip()
        u = re.sub(r"^en\s+", "", u, flags=re.IGNORECASE).strip()
        unidad = u

    m_fuente = re.search(r"Fuente:\s*(.+)$", desc, flags=re.IGNORECASE)
    if m_fuente:
        fuente = m_fuente.group(1).strip().rstrip(".").strip()

    if not unidad or unidad.upper() in {"N/D", "S/D", "N.D."}:
        combined = f"{value_header} {titulo}".lower()
        if "%" in combined or "porcentaje" in combined:
            unidad = "%"
        elif "(m2)" in combined or "m²" in combined:
            unidad = "m²"
        elif "bs" in combined or "boliviano" in combined:
            unidad = "Bs"
        elif "usd" in combined or "dólar" in combined or "dolar" in combined:
            unidad = "USD"
        elif not unidad:
            unidad = "número"

    return unidad, fuente


def is_non_additive_rate(titulo: str, unidad: str, value_header: str = "") -> bool:
    """Return True when observations represent rates, shares, indices, averages, or physical intensities."""
    text = _strip_accents_lower(f"{unidad} | {value_header} | {titulo}")
    return any(pat.search(text) for pat in _NON_ADDITIVE_PATTERNS)


def classify_chart_kind(
    obs_rows: list[dict[str, Any]],
    nivel_territorial: str,
    es_tasa_no_aditiva: bool,  # noqa: ARG001 - reserved for future chart heuristics
) -> str:
    """Classify the best visual representation for a cuadro based on its shape."""
    years = {r["anio"] for r in obs_rows if r.get("anio") is not None}
    macros = {r["macrodistrito_codigo"] for r in obs_rows if r.get("macrodistrito_codigo")}
    cats = {r["categoria"] for r in obs_rows if r.get("categoria")}

    if len(years) >= 2:
        if (1 < len(macros) <= 12) or (1 < len(cats) <= 8):
            return "multiserie"
        return "serie_temporal"
    if nivel_territorial == "macrodistrito" and len(macros) >= 2:
        return "barras_macrodistrito"
    if 2 <= len(cats) <= 20:
        return "barras_categoria"
    return "comparativa"


def safe_extract_tarball(raw_bytes: bytes, dest_dir: Path) -> Path:
    """Extract a `.tar.gz`/`.tar` archive safely, rejecting symlinks, links, abs paths, and `..`."""
    dest_resolved = dest_dir.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)

    with tarfile.open(fileobj=io.BytesIO(raw_bytes), mode="r:*") as tf:
        members = tf.getmembers()
        for member in members:
            name = member.name
            if member.issym() or member.islnk():
                raise ValueError(f"Tarball contains forbidden link entry: {name!r}")
            if not (member.isdir() or member.isreg()):
                raise ValueError(f"Tarball contains unsupported entry type: {name!r}")
            posix_path = PurePosixPath(name)
            if name.startswith("/") or posix_path.is_absolute():
                raise ValueError(f"Tarball contains absolute path: {name!r}")
            if ".." in posix_path.parts:
                raise ValueError(f"Tarball contains path traversal: {name!r}")
            target = (dest_resolved / name).resolve()
            if not target.is_relative_to(dest_resolved):
                raise ValueError(f"Tarball entry escapes destination: {name!r}")

        for member in members:
            target = (dest_resolved / member.name).resolve()
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                extracted = tf.extractfile(member)
                if extracted is None:
                    raise ValueError(f"Failed to read regular file from tarball: {member.name!r}")
                with extracted, target.open("wb") as out_fh:
                    out_fh.write(extracted.read())

    # Unwrap GitHub's single top-level directory (`catalogo-lapaz-main/`)
    children = [p for p in dest_resolved.iterdir() if p.name != "__MACOSX"]
    if len(children) == 1 and children[0].is_dir():
        return children[0]
    return dest_resolved


def _download_tarball(url: str, timeout: int = 60, retries: int = 3) -> bytes:
    last_exc: Exception | None = None
    with httpx.Client(timeout=timeout, follow_redirects=True) as client:
        for attempt in range(retries):
            try:
                resp = client.get(url)
                resp.raise_for_status()
                if not resp.content:
                    raise ValueError(f"Empty tarball downloaded from {url}")
                return resp.content
            except (httpx.HTTPError, TimeoutError, ValueError) as exc:
                last_exc = exc
                if attempt + 1 < retries:
                    time.sleep(1.0 * (2**attempt))
    assert last_exc is not None
    raise last_exc


def _read_datapackage_description(node_dir: Path) -> str:
    dp_path = node_dir / "datapackage.yaml"
    if not dp_path.is_file():
        return ""
    try:
        loaded = yaml.safe_load(dp_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            return str(loaded.get("description") or "")
    except (yaml.YAMLError, OSError):
        return ""
    return ""


def _load_bundle_node_index(repo_root: Path) -> dict[str, tuple[str, Path]]:
    """Map `cdr_id` string -> `(bundle_name, node_dir)` across all 3 sibling bundles."""
    index: dict[str, tuple[str, Path]] = {}
    bundles_dir = repo_root / "bundles"
    for bundle_name in BUNDLE_NAMES:
        nodes_dir = bundles_dir / bundle_name / "nodes"
        if not nodes_dir.is_dir():
            continue
        for node_dir in sorted(nodes_dir.iterdir()):
            if not node_dir.is_dir():
                continue
            m = re.match(r"^c(\d+)(?:-|$)", node_dir.name)
            if m and (node_dir / "data.csv").is_file():
                index[m.group(1)] = (bundle_name, node_dir)
    return index


def _load_dataset_dab_ids(repo_root: Path) -> dict[str, str]:
    """Read `knowledge/datasets/*.md` to build `dab_id -> slug` reference metadata."""
    out: dict[str, str] = {}
    ds_dir = repo_root / "knowledge" / "datasets"
    if not ds_dir.is_dir():
        return out
    for md_path in sorted(ds_dir.glob("*.md")):
        if md_path.name == "index.md":
            continue
        text = md_path.read_text(encoding="utf-8")
        m = re.search(r"dab_id=(\d+)", text)
        if m:
            out[m.group(1)] = md_path.stem
    return out


def _detect_nivel_territorial(headers_norm: list[str], titulo: str) -> str:
    title_norm = _strip_accents_lower(titulo)
    joined_h = " ".join(headers_norm)

    if "distrito_catastral" in joined_h or "distrito catastral" in title_norm:
        return "distrito_catastral"
    if "estacion" in joined_h and (
        "monitoreo" in joined_h or "monitoreo" in title_norm or "estacion" in title_norm
    ):
        return "estacion"
    if "macrodistrito_y_distrito" in joined_h or (
        "macrodistrito" in joined_h
        and any("distrito" in h and "macrodistr" not in h for h in headers_norm)
    ):
        return "distrito_municipal"
    if any(h == "distrito" or h == "distritos" or h == "distrito_municipal" for h in headers_norm):
        return "distrito_municipal"
    if any(
        "macrodistrito" in h or "subalcaldia" in h
        for h in headers_norm
    ):
        return "macrodistrito"
    if any("departamento" in h for h in headers_norm) or (
        "por departamento" in title_norm or "segun departamento" in title_norm
    ):
        return "departamental"
    if "nivel nacional" in title_norm or re.search(r"\bbolivia\b", title_norm):
        return "nacional"
    return "municipal"


def _parse_territory_fields(
    nivel_base: str,
    raw_macro: str,
    raw_dist: str,
    raw_combined: str,
    raw_estacion: str,
    raw_depto: str,
) -> tuple[str, str, str, str]:
    """Return `(nivel_territorial, macro_cod, dist_cod, ut_raw)` for one observation row."""
    if nivel_base == "distrito_catastral":
        # HARD GUARD: never place catastral IDs (1..47) into municipal `distrito_codigo`.
        c_raw = _clean_text(raw_dist or raw_combined)
        if c_raw and not c_raw.lower().startswith("distrito"):
            ut_raw = f"Distrito Catastral {c_raw}"
        else:
            ut_raw = c_raw.replace("Distrito ", "Distrito Catastral ", 1) if c_raw.startswith("Distrito ") and "Catastral" not in c_raw else (c_raw or "Distrito Catastral")
        return "distrito_catastral", "", "", ut_raw

    if nivel_base == "estacion":
        st_clean = _unwrap_list_text(raw_estacion, is_station=True)
        dist_cod = _extract_station_district(raw_estacion)
        macro_cod = DISTRITO_TO_MACRO[int(dist_cod)][0] if dist_cod else ""
        return "estacion", macro_cod, dist_cod, st_clean

    if nivel_base == "distrito_municipal":
        token = _clean_text(raw_dist or raw_combined)
        m_num = re.search(r"\bdistrito\s*(\d{1,2})\b", token, flags=re.IGNORECASE)
        if not m_num and token.isdigit():
            m_num = re.match(r"^(\d{1,2})$", token)
        if m_num:
            d_num = int(m_num.group(1))
            if d_num in DISTRITO_TO_MACRO:
                m_cod, m_nom = DISTRITO_TO_MACRO[d_num]
                return "distrito_municipal", m_cod, str(d_num), f"Distrito {d_num} ({m_nom})"
        # Check whether the row is actually a macrodistrito subtotal or municipality label
        tk_norm = _strip_accents_lower(token)
        if tk_norm in MACRODISTRITOS:
            return "macrodistrito", MACRODISTRITOS[tk_norm][0], "", MACRODISTRITOS[tk_norm][1]
        if tk_norm in {"municipio de la paz", "total", "la paz"}:
            return "municipal", "", "", ""
        if raw_macro:
            m_key = _strip_accents_lower(re.sub(r"^subalcaldia\s+", "", _clean_text(raw_macro), flags=re.IGNORECASE))
            if m_key in MACRODISTRITOS:
                return "macrodistrito", MACRODISTRITOS[m_key][0], "", MACRODISTRITOS[m_key][1]
        return "distrito_municipal", "", "", token

    if nivel_base == "macrodistrito":
        cleaned = _unwrap_list_text(raw_macro or raw_combined)
        # Handle list cells like `['Cotahuma', '243504', '24.3504']` -> take first piece
        if " | " in cleaned:
            cleaned = cleaned.split(" | ", 1)[0].strip()
        stripped = re.sub(r"^subalcaldia\s+", "", cleaned, flags=re.IGNORECASE).strip()
        m_key = _strip_accents_lower(stripped)
        if m_key in MACRODISTRITOS:
            return "macrodistrito", MACRODISTRITOS[m_key][0], "", MACRODISTRITOS[m_key][1]
        if m_key in MACRO_RESIDUALS:
            return "macrodistrito", "", "", cleaned
        if m_key in {"municipio de la paz", "total", "total municipio"}:
            return "municipal", "", "", ""
        return "macrodistrito", "", "", cleaned

    if nivel_base == "departamental":
        dep = _unwrap_list_text(raw_depto)
        if " | " in dep:
            dep = dep.split(" | ", 1)[0].strip()
        return "departamental", "", "", dep or "Departamento de La Paz"

    if nivel_base == "nacional":
        return "nacional", "", "", "Bolivia"

    # Compact: leave `unidad_territorial_raw` empty when `nivel_territorial == "municipal"`
    return "municipal", "", "", ""


def _parse_sit_table(
    cdr_id: str,
    titulo: str,
    node_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Parse one SIT bundle `data.csv` into compact tidy observation rows + quality metadata."""
    csv_path = node_dir / "data.csv"
    description = _read_datapackage_description(node_dir)

    raw_bytes = csv_path.read_bytes()
    text = raw_bytes.decode("utf-8-sig")
    reader = csv.reader(io.StringIO(text))
    rows_raw = [r for r in reader if any(cell.strip() for cell in r)]
    if len(rows_raw) < 2:
        unidad, fuente = extract_unit_and_fuente(description, titulo)
        return [], {
            "unidad": unidad,
            "fuente": fuente,
            "nivel_territorial": "municipal",
            "anio_min": None,
            "anio_max": None,
            "anios_distintos": 0,
            "distinct_dims": 0,
            "distinct_cats": 0,
            "distinct_territories": 0,
            "has_structural_issue": True,
            "issues": ["csv_vacio"],
            "value_header": "",
        }

    headers = [_clean_text(h) for h in rows_raw[0]]
    headers_norm = [_norm_header(h) for h in headers]
    data_rows = rows_raw[1:]
    issues: list[str] = []
    has_structural_issue = False

    has_gestion = "gestion" in headers_norm
    has_valor = "valor" in headers_norm
    value_header = "valor" if has_valor else ""

    # Identify table layout:
    # A) Standard SIT tidy `(gestion, ..., valor)` (517 / 573 cuadros)
    # B) Single-metric table with `GESTIÓN` / `AÑO` column (no `valor` header)
    # C) Wide monthly table (`ENERO`..`DICIEMBRE`) or wide year columns
    # D) Pure directory / text inventory -> indexed only (`tiene_datos=False`)
    year_col_idx: int | None = None
    val_col_indices: list[int] = []
    wide_mode: str = ""  # "", "gestion_valor", "year_metric", "wide_months", "wide_years"

    if has_gestion and has_valor:
        wide_mode = "gestion_valor"
        year_col_idx = headers_norm.index("gestion")
        val_col_indices = [headers_norm.index("valor")]
    else:
        yr_candidates = [
            i for i, h in enumerate(headers_norm) if h in {"gestion", "ano", "anio"}
        ]
        month_cols = [i for i, h in enumerate(headers_norm) if h in _MONTH_HEADERS]
        year_hdr_cols = [
            i for i, h in enumerate(headers) if _WIDE_YEAR_COL_RE.match(h)
        ]

        if len(month_cols) >= 3:
            wide_mode = "wide_months"
            val_col_indices = month_cols
        elif len(year_hdr_cols) >= 2:
            wide_mode = "wide_years"
            val_col_indices = year_hdr_cols
        elif yr_candidates:
            # Look for genuinely numeric metric columns (excluding IDs and `col_N`)
            y_idx = yr_candidates[0]
            cand_metric_cols: list[int] = []
            for ci, hn in enumerate(headers_norm):
                if ci == y_idx or hn in _ID_HEADERS or _IGNORED_COL_RE.match(hn):
                    continue
                if any(tok in hn for tok in ("macrodistrito", "distrito", "nombre", "proyecto", "barrio", "detalle", "direccion", "ubicacion", "zona", "telefono")):
                    continue
                sample_vals = [
                    r[ci] for r in data_rows[:40] if ci < len(r) and r[ci].strip()
                ]
                if not sample_vals:
                    continue
                num_hits = sum(
                    1 for sv in sample_vals if parse_sit_number(sv)[1] == "ok"
                )
                if num_hits / len(sample_vals) >= 0.7:
                    cand_metric_cols.append(ci)
            if cand_metric_cols:
                wide_mode = "year_metric"
                year_col_idx = y_idx
                val_col_indices = cand_metric_cols

    unidad, fuente = extract_unit_and_fuente(description, titulo, value_header)
    nivel_base = _detect_nivel_territorial(headers_norm, titulo)

    if not wide_mode:
        return [], {
            "unidad": unidad,
            "fuente": fuente,
            "nivel_territorial": nivel_base,
            "anio_min": None,
            "anio_max": None,
            "anios_distintos": 0,
            "distinct_dims": 0,
            "distinct_cats": 0,
            "distinct_territories": 0,
            "has_structural_issue": True,
            "issues": ["tabla_directorio_sin_serie_numerica"],
            "value_header": "",
        }

    # Check if a dimension column in `(gestion, ..., valor)` actually holds year tokens
    # (known upstream transposition artifact in 77+ cuadros, e.g. cdr_id=225, 320, 84)
    val_idx_set = set(val_col_indices)

    def _is_list_encoded_col(col_idx: int) -> bool:
        return any(
            col_idx < len(r)
            and r[col_idx].strip().startswith("[")
            and r[col_idx].strip().endswith("]")
            for r in data_rows[:20]
        )

    non_val_cols = [
        i
        for i in range(len(headers))
        if i != year_col_idx
        and i not in val_idx_set
        and (headers_norm[i] not in _ID_HEADERS or _is_list_encoded_col(i))
        and not _IGNORED_COL_RE.match(headers_norm[i])
        and "telefono" not in headers_norm[i]
    ]

    # Reject wide_months tables that stack multiple years without preserving a year column
    if wide_mode == "wide_months":
        fb_yr = _extract_single_year_from_text(titulo) or _extract_single_year_from_text(description)
        if fb_yr is None and non_val_cols:
            key_counts = Counter(
                tuple(_clean_text(r[ci]) if ci < len(r) else "" for ci in non_val_cols)
                for r in data_rows
            )
            if any(cnt > 1 for cnt in key_counts.values()):
                return [], {
                    "unidad": unidad,
                    "fuente": fuente,
                    "nivel_territorial": nivel_base,
                    "anio_min": None,
                    "anio_max": None,
                    "anios_distintos": 0,
                    "distinct_dims": 0,
                    "distinct_cats": 0,
                    "distinct_territories": 0,
                    "has_structural_issue": True,
                    "issues": ["meses_apilados_sin_anio"],
                    "value_header": "",
                }

    if wide_mode == "gestion_valor":
        for ci in non_val_cols:
            if headers_norm[ci] in {"gestion", "gestion_2", "ano", "anos", "anio", "anios"}:
                sample_vals = [
                    _clean_text(r[ci])
                    for r in data_rows[:25]
                    if ci < len(r) and r[ci].strip()
                ]
                yr_like = sum(
                    1
                    for v in sample_vals
                    if re.match(r"^(?:19|20)\d{2}(?:\s*\(|$)", v)
                    or _YEAR_PERIOD_PREFIX_RE.match(v)
                )
                if sample_vals and yr_like / len(sample_vals) >= 0.6:
                    has_structural_issue = True
                    issues.append("etiqueta_anio_en_dimension")
                    break

    # Identify territorial columns (outside value columns & year column)
    macro_idx = next(
        (
            i
            for i in non_val_cols
            if ("macrodistrito" in headers_norm[i] or "subalcaldia" in headers_norm[i])
            and "macrodistrito_y_distrito" not in headers_norm[i]
        ),
        None,
    )
    dist_idx = next(
        (
            i
            for i in non_val_cols
            if "distrito" in headers_norm[i]
            and "macrodistrito" not in headers_norm[i]
        ),
        None,
    )
    combined_idx = next(
        (
            i
            for i in non_val_cols
            if "macrodistrito_y_distrito" in headers_norm[i]
        ),
        None,
    )
    estacion_idx = next(
        (i for i in non_val_cols if "estacion" in headers_norm[i]),
        None,
    )
    depto_idx = next(
        (i for i in non_val_cols if "departamento" in headers_norm[i]),
        None,
    )

    territorial_indices: set[int] = set()
    if nivel_base == "distrito_catastral" and (dist_idx is not None or combined_idx is not None):
        territorial_indices.update(i for i in (dist_idx, combined_idx) if i is not None)
    elif nivel_base == "distrito_municipal":
        territorial_indices.update(i for i in (macro_idx, dist_idx, combined_idx) if i is not None)
    elif nivel_base == "macrodistrito":
        territorial_indices.update(i for i in (macro_idx, combined_idx) if i is not None)
    elif nivel_base == "estacion" and estacion_idx is not None:
        territorial_indices.add(estacion_idx)
    elif nivel_base == "departamental" and depto_idx is not None:
        territorial_indices.add(depto_idx)

    dim_indices = [i for i in non_val_cols if i not in territorial_indices]

    # Single fallback year from title/description if table lacks a year column
    fallback_year = (
        None
        if year_col_idx is not None or wide_mode == "wide_years"
        else (
            _extract_single_year_from_text(titulo)
            or _extract_single_year_from_text(description)
        )
    )

    multi_list_dropped = 0
    non_numeric_dropped = 0
    list_dim_unwrapped = 0
    parsed_rows: list[dict[str, Any]] = []

    for row in data_rows:
        if len(row) < len(headers):
            row = row + [""] * (len(headers) - len(row))

        raw_macro = row[macro_idx] if macro_idx is not None else ""
        raw_dist = row[dist_idx] if dist_idx is not None else ""
        raw_combined = row[combined_idx] if combined_idx is not None else ""
        raw_estacion = row[estacion_idx] if estacion_idx is not None else ""
        raw_depto = row[depto_idx] if depto_idx is not None else ""

        row_nivel, macro_cod, dist_cod, ut_raw = _parse_territory_fields(
            nivel_base, raw_macro, raw_dist, raw_combined, raw_estacion, raw_depto
        )

        # Build clean dimension / category pairs
        dim_names: list[str] = []
        cat_vals: list[str] = []
        for ci in dim_indices:
            cell_raw = row[ci]
            if cell_raw.strip().startswith("[") and cell_raw.strip().endswith("]"):
                cleaned_cell = _unwrap_list_text(cell_raw)
                list_dim_unwrapped += 1
            else:
                cleaned_cell = _clean_text(cell_raw)
            if not cleaned_cell:
                continue
            dim_names.append(headers_norm[ci])
            cat_vals.append(cleaned_cell)

        if wide_mode in {"gestion_valor", "year_metric"}:
            anio, periodo = (
                parse_sit_year(row[year_col_idx]) if year_col_idx is not None else (fallback_year, str(fallback_year or ""))
            )
            for vi in val_col_indices:
                v_num, status = parse_sit_number(row[vi])
                if status == "multi_list":
                    multi_list_dropped += 1
                    continue
                if status == "non_numeric":
                    non_numeric_dropped += 1
                    continue
                if v_num is None:
                    continue

                if wide_mode == "year_metric" and len(val_col_indices) > 1:
                    r_dims = dim_names + ["metrica"]
                    r_cats = cat_vals + [headers[vi]]
                else:
                    r_dims = dim_names
                    r_cats = cat_vals

                parsed_rows.append(
                    {
                        "cdr_id": cdr_id,
                        "codigo_tabla": "",
                        "anio": anio,
                        "periodo": periodo,
                        "nivel_territorial": row_nivel,
                        "macrodistrito_codigo": macro_cod,
                        "distrito_codigo": dist_cod,
                        "unidad_territorial_raw": ut_raw,
                        "dimension": "|".join(r_dims),
                        "categoria": "|".join(r_cats),
                        "valor": v_num,
                    }
                )
        elif wide_mode == "wide_months":
            for vi in val_col_indices:
                v_num, status = parse_sit_number(row[vi])
                if status == "multi_list":
                    multi_list_dropped += 1
                    continue
                if status != "ok" or v_num is None:
                    continue
                mes = headers[vi].capitalize()
                periodo = f"{fallback_year}-{mes}" if fallback_year else mes
                parsed_rows.append(
                    {
                        "cdr_id": cdr_id,
                        "codigo_tabla": "",
                        "anio": fallback_year,
                        "periodo": periodo,
                        "nivel_territorial": row_nivel,
                        "macrodistrito_codigo": macro_cod,
                        "distrito_codigo": dist_cod,
                        "unidad_territorial_raw": ut_raw,
                        "dimension": "|".join(dim_names + ["mes"]),
                        "categoria": "|".join(cat_vals + [mes]),
                        "valor": v_num,
                    }
                )
        elif wide_mode == "wide_years":
            for vi in val_col_indices:
                v_num, status = parse_sit_number(row[vi])
                if status == "multi_list":
                    multi_list_dropped += 1
                    continue
                if status != "ok" or v_num is None:
                    continue
                anio, periodo = parse_sit_year(headers[vi])
                parsed_rows.append(
                    {
                        "cdr_id": cdr_id,
                        "codigo_tabla": "",
                        "anio": anio,
                        "periodo": periodo,
                        "nivel_territorial": row_nivel,
                        "macrodistrito_codigo": macro_cod,
                        "distrito_codigo": dist_cod,
                        "unidad_territorial_raw": ut_raw,
                        "dimension": "|".join(dim_names),
                        "categoria": "|".join(cat_vals),
                        "valor": v_num,
                    }
                )

    if multi_list_dropped > 0:
        has_structural_issue = True
        issues.append(f"multilista_omitida:{multi_list_dropped}")
    if non_numeric_dropped > 0:
        issues.append(f"no_numerico_omitido:{non_numeric_dropped}")
    if list_dim_unwrapped > 0:
        issues.append(f"dimension_lista_normalizada:{list_dim_unwrapped}")

    # Filter explicit subtotal rows (`TOTAL`, `TOTAL ACUMULADO`, `SUBTOTAL`) when sibling granular categories exist
    if parsed_rows:
        has_granular = any(
            all(
                _strip_accents_lower(part) not in _SUBTOTAL_EXACT_TOKENS
                for part in (r["categoria"].split("|") if r["categoria"] else [])
            )
            for r in parsed_rows
        )
        if has_granular:
            filtered = [
                r
                for r in parsed_rows
                if not any(
                    _strip_accents_lower(part) in _SUBTOTAL_EXACT_TOKENS
                    for part in (r["categoria"].split("|") if r["categoria"] else [])
                )
            ]
            removed_subtotals = len(parsed_rows) - len(filtered)
            if removed_subtotals > 0:
                parsed_rows = filtered
                issues.append(f"subtotales_filtrados:{removed_subtotals}")

    years = sorted({r["anio"] for r in parsed_rows if r["anio"] is not None})
    dims = {r["dimension"] for r in parsed_rows if r["dimension"]}
    cats = {r["categoria"] for r in parsed_rows if r["categoria"]}
    territories = {
        (r["macrodistrito_codigo"], r["distrito_codigo"], r["unidad_territorial_raw"])
        for r in parsed_rows
        if r["macrodistrito_codigo"] or r["distrito_codigo"] or r["unidad_territorial_raw"]
    }

    return parsed_rows, {
        "unidad": unidad,
        "fuente": fuente,
        "nivel_territorial": nivel_base,
        "anio_min": years[0] if years else None,
        "anio_max": years[-1] if years else None,
        "anios_distintos": len(years),
        "distinct_dims": len(dims),
        "distinct_cats": len(cats),
        "distinct_territories": len(territories),
        "has_structural_issue": has_structural_issue,
        "issues": issues,
        "value_header": value_header,
    }


def decide_dedup_winner(
    sit_meta: dict[str, Any],
    anu_meta: dict[str, Any],
) -> tuple[str, str]:
    """Choose `"anuario"` or `"sit"` for an overlapping cuadro pair.

    Prioritizes structural cleanliness first (never letting a transposed or multi-list
    SIT CSV override a clean reconciled `anuario` series), then temporal coverage
    (`anio_max`, year span, distinct years), then disaggregation richness (territorial
    granularity, distinct categories/dimensions, row count). On ties, favors `"anuario"`.
    """
    sit_rows = int(sit_meta.get("filas") or 0)
    anu_rows = int(anu_meta.get("filas") or 0)
    if sit_rows == 0:
        return "anuario", "sit_sin_observaciones_numericas"
    if anu_rows == 0:
        return "sit", "anuario_sin_observaciones_numericas"

    if sit_meta.get("has_structural_issue"):
        issue_tag = ",".join(sit_meta.get("issues") or ["calidad_sit"])
        return "anuario", f"anuario_reconciliado (sit con incidencia: {issue_tag})"

    s_min = sit_meta.get("anio_min")
    s_max = sit_meta.get("anio_max")
    a_min = anu_meta.get("anio_min")
    a_max = anu_meta.get("anio_max")
    s_span = (s_max - s_min) if (s_min is not None and s_max is not None) else -1
    a_span = (a_max - a_min) if (a_min is not None and a_max is not None) else -1
    s_yrs = int(sit_meta.get("anios_distintos") or 0)
    a_yrs = int(anu_meta.get("anios_distintos") or 0)

    # 1. Temporal coverage: strictly newer `anio_max` with at least as much history
    if s_max is not None and a_max is not None and s_max > a_max and s_yrs >= a_yrs:
        return "sit", f"sit_mas_reciente ({s_min}-{s_max} vs {a_min}-{a_max})"
    if s_max is not None and a_max is not None and a_max > s_max and a_yrs >= s_yrs:
        return "anuario", f"anuario_mas_reciente ({a_min}-{a_max} vs {s_min}-{s_max})"

    # 2. Temporal span & distinct years
    if s_yrs > a_yrs and s_span >= a_span:
        return "sit", f"sit_mayor_cobertura_anual ({s_yrs} vs {a_yrs} años)"
    if a_yrs > s_yrs and a_span >= s_span:
        return "anuario", f"anuario_mayor_cobertura_anual ({a_yrs} vs {s_yrs} años)"

    # 3. Disaggregation richness (territorial granularity -> categories -> rows)
    s_gran = _TERRITORIAL_GRANULARITY.get(str(sit_meta.get("nivel_territorial") or ""), 2)
    a_gran = _TERRITORIAL_GRANULARITY.get(str(anu_meta.get("nivel_territorial") or ""), 2)
    if s_gran > a_gran:
        return "sit", f"sit_mayor_granularidad_territorial ({sit_meta['nivel_territorial']} vs {anu_meta['nivel_territorial']})"
    if a_gran > s_gran:
        return "anuario", f"anuario_mayor_granularidad_territorial ({anu_meta['nivel_territorial']} vs {sit_meta['nivel_territorial']})"

    s_cats = int(sit_meta.get("distinct_cats") or 0)
    a_cats = int(anu_meta.get("distinct_cats") or 0)
    if s_cats > a_cats and sit_rows > anu_rows:
        return "sit", f"sit_mayor_desagregacion ({s_cats} cats / {sit_rows} filas vs {a_cats} / {anu_rows})"
    if a_cats > s_cats and anu_rows >= sit_rows:
        return "anuario", f"anuario_mayor_desagregacion ({a_cats} cats / {anu_rows} filas vs {s_cats} / {sit_rows})"

    # Default tie-break favors reconciled `anuario` (`anr=4`)
    return "anuario", f"empate_prioriza_anuario ({a_min}-{a_max}, {anu_rows} filas)"


def _load_gamlp_baseline(data_dir: Path) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Read existing `gamlp_catalogo.csv` and summarize `gamlp_observaciones.csv` (read-only)."""
    cat_path = data_dir / "normalized" / "gamlp_catalogo.csv"
    obs_path = data_dir / "normalized" / "gamlp_observaciones.csv"
    if not cat_path.is_file():
        return [], {}

    with cat_path.open("r", encoding="utf-8", newline="") as fh:
        cat_rows = list(csv.DictReader(fh))

    obs_stats: dict[str, dict[str, Any]] = {}
    if obs_path.is_file():
        years_by_code: dict[str, set[int]] = defaultdict(set)
        dims_by_code: dict[str, set[str]] = defaultdict(set)
        cats_by_code: dict[str, set[str]] = defaultdict(set)
        rows_by_code: Counter[str] = Counter()
        macros_by_code: dict[str, set[str]] = defaultdict(set)
        with obs_path.open("r", encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                code = str(r.get("codigo_tabla") or "").strip()
                if not code:
                    continue
                rows_by_code[code] += 1
                yr_raw = str(r.get("anio") or "").strip()
                if yr_raw.isdigit():
                    years_by_code[code].add(int(yr_raw))
                dim = str(r.get("dimension") or "").strip()
                if dim:
                    dims_by_code[code].add(dim)
                cat = str(r.get("categoria_valor") or "").strip()
                if cat:
                    cats_by_code[code].add(cat)
                mc = str(r.get("macrodistrito_codigo") or "").strip()
                if mc:
                    macros_by_code[code].add(mc)
        for code, count in rows_by_code.items():
            yrs = sorted(years_by_code[code])
            obs_stats[code] = {
                "filas": count,
                "anio_min": yrs[0] if yrs else None,
                "anio_max": yrs[-1] if yrs else None,
                "anios_distintos": len(yrs),
                "distinct_dims": len(dims_by_code[code]),
                "distinct_cats": len(cats_by_code[code]),
                "distinct_macros": len(macros_by_code[code]),
            }

    return cat_rows, obs_stats


def _extract_from_root(repo_root: Path, data_dir: Path) -> CatalogoSitResult:
    idx_path = repo_root / "knowledge" / "classifications" / "cuadros-sit-indice.csv"
    if not idx_path.is_file():
        raise FileNotFoundError(f"Missing SIT index CSV: {idx_path}")

    with idx_path.open("r", encoding="utf-8", newline="") as fh:
        sit_index_raw = list(csv.DictReader(fh))

    bundle_nodes = _load_bundle_node_index(repo_root)
    ds_dabs = _load_dataset_dab_ids(repo_root)
    gamlp_cat, gamlp_obs_stats = _load_gamlp_baseline(data_dir)

    gamlp_by_dab_actual: dict[str, dict[str, Any]] = {}
    gamlp_by_dab_anr2: dict[str, dict[str, Any]] = {}
    gamlp_by_norm_title: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in gamlp_cat:
        d_act = str(row.get("dab_id_actual") or "").strip()
        d_ref = str(row.get("dab_id_ref_anr2") or "").strip()
        if d_act:
            gamlp_by_dab_actual[d_act] = row
        if d_ref and d_ref != "0":
            gamlp_by_dab_anr2[d_ref] = row
        nt = _normalize_title_for_match(str(row.get("titulo") or ""))
        if nt:
            gamlp_by_norm_title[nt].append(row)

    indice_rows: list[dict[str, Any]] = []
    observaciones_rows: list[dict[str, Any]] = []
    crosswalk_rows: list[dict[str, Any]] = []
    matched_gamlp_codes: set[str] = set()
    winner_counts: Counter[str] = Counter()
    chapter_counts: Counter[int] = Counter()
    issues_counter: Counter[str] = Counter()
    multi_list_tables = 0
    year_in_dim_tables = 0
    directory_tables = 0

    for rec in sit_index_raw:
        cdr_id = str(rec.get("cdr_id") or "").strip()
        cap_raw = str(rec.get("cdr_capitulo") or "").strip()
        capitulo = int(cap_raw) if cap_raw.isdigit() else None
        capitulo_nombre = CAPITULOS_SIT.get(capitulo, "") if capitulo is not None else ""
        if capitulo is not None:
            chapter_counts[capitulo] += 1

        orden_raw = str(rec.get("cdr_orden") or "").strip()
        cdr_orden = int(orden_raw) if orden_raw.isdigit() else None
        titulo = _clean_text(str(rec.get("cdr_titulo") or ""))
        dab_id = str(rec.get("dab_id") or "").strip()
        portal_url = _clean_text(str(rec.get("portal_url") or ""))

        # Match against existing GAMLP Anuario (`dab_id` first, then unambiguous normalized title)
        anu_row: dict[str, Any] | None = None
        match_method = ""
        if dab_id:
            if dab_id in gamlp_by_dab_actual:
                anu_row = gamlp_by_dab_actual[dab_id]
                match_method = "dab_id"
            elif dab_id in gamlp_by_dab_anr2:
                anu_row = gamlp_by_dab_anr2[dab_id]
                match_method = "dab_id"
        if anu_row is None:
            nt = _normalize_title_for_match(titulo)
            cands = gamlp_by_norm_title.get(nt, [])
            # Avoid false merges if multiple Anuario series share title or already matched cleanly
            if len(cands) == 1 and str(cands[0]["codigo_tabla"]) not in matched_gamlp_codes:
                anu_row = cands[0]
                match_method = "titulo_normalizado"
                if not dab_id:
                    dab_id = str(anu_row.get("dab_id_actual") or "").strip()

        # Parse SIT bundle CSV if present
        bundle_name = ""
        sit_rows: list[dict[str, Any]] = []
        sit_meta: dict[str, Any] = {
            "unidad": "",
            "fuente": "",
            "nivel_territorial": "municipal",
            "anio_min": None,
            "anio_max": None,
            "anios_distintos": 0,
            "distinct_dims": 0,
            "distinct_cats": 0,
            "distinct_territories": 0,
            "has_structural_issue": True,
            "issues": ["sin_bundle_en_catalogo"],
            "value_header": "",
        }
        if cdr_id in bundle_nodes:
            bundle_name, node_dir = bundle_nodes[cdr_id]
            sit_rows, sit_meta = _parse_sit_table(cdr_id, titulo, node_dir)
            sit_meta["filas"] = len(sit_rows)
        else:
            sit_meta["filas"] = 0

        for iss in sit_meta["issues"]:
            iss_key = iss.split(":", 1)[0]
            issues_counter[iss_key] += 1
        if any(i.startswith("multilista_omitida") for i in sit_meta["issues"]):
            multi_list_tables += 1
        if "etiqueta_anio_en_dimension" in sit_meta["issues"]:
            year_in_dim_tables += 1
        if "tabla_directorio_sin_serie_numerica" in sit_meta["issues"]:
            directory_tables += 1

        codigo_tabla = ""
        if anu_row is not None:
            codigo_tabla = str(anu_row["codigo_tabla"]).strip()
            matched_gamlp_codes.add(codigo_tabla)
            a_stats = gamlp_obs_stats.get(codigo_tabla, {})
            a_min = a_stats.get("anio_min")
            if a_min is None and str(anu_row.get("anio_min") or "").isdigit():
                a_min = int(anu_row["anio_min"])
            a_max = a_stats.get("anio_max")
            if a_max is None and str(anu_row.get("anio_max") or "").isdigit():
                a_max = int(anu_row["anio_max"])
            a_filas = a_stats.get("filas")
            if a_filas is None and str(anu_row.get("filas") or "").isdigit():
                a_filas = int(anu_row["filas"])
            anu_meta = {
                "anio_min": a_min,
                "anio_max": a_max,
                "anios_distintos": a_stats.get(
                    "anios_distintos",
                    (a_max - a_min + 1) if (a_min is not None and a_max is not None) else 0,
                ),
                "filas": int(a_filas or 0),
                "nivel_territorial": str(anu_row.get("nivel_territorial") or "municipal"),
                "distinct_dims": a_stats.get("distinct_dims", 0),
                "distinct_cats": a_stats.get("distinct_cats", 0),
            }
            winner, motivo = decide_dedup_winner(sit_meta, anu_meta)
            crosswalk_rows.append(
                {
                    "cdr_id": cdr_id,
                    "codigo_tabla": codigo_tabla,
                    "serie_id": str(anu_row.get("serie_id") or ""),
                    "dab_id": dab_id,
                    "match_method": match_method,
                    "dedup_fuente_ganadora": winner,
                    "sit_anio_min": sit_meta["anio_min"],
                    "sit_anio_max": sit_meta["anio_max"],
                    "sit_anios_distintos": sit_meta["anios_distintos"],
                    "sit_filas": len(sit_rows),
                    "anuario_anio_min": anu_meta["anio_min"],
                    "anuario_anio_max": anu_meta["anio_max"],
                    "anuario_anios_distintos": anu_meta["anios_distintos"],
                    "anuario_filas": anu_meta["filas"],
                    "motivo": motivo,
                }
            )
            if winner == "sit":
                for obs in sit_rows:
                    obs["codigo_tabla"] = codigo_tabla
                observaciones_rows.extend(sit_rows)
                win_unidad = sit_meta["unidad"] or str(anu_row.get("unidad") or "")
                win_fuente = sit_meta["fuente"] or str(anu_row.get("fuente_nombre") or "")
                win_min = sit_meta["anio_min"]
                win_max = sit_meta["anio_max"]
                win_yrs = sit_meta["anios_distintos"]
                win_nivel = sit_meta["nivel_territorial"]
                win_filas = len(sit_rows)
                win_tiene_datos = len(sit_rows) > 0
                es_tasa = is_non_additive_rate(titulo, win_unidad, sit_meta["value_header"])
                chart_kind = classify_chart_kind(sit_rows, win_nivel, es_tasa)
            else:
                # Anuario wins: do NOT duplicate observations in `catalogo_sit_observaciones`
                win_unidad = str(anu_row.get("unidad") or sit_meta["unidad"] or "")
                win_fuente = str(anu_row.get("fuente_nombre") or sit_meta["fuente"] or "")
                win_min = anu_meta["anio_min"]
                win_max = anu_meta["anio_max"]
                win_yrs = anu_meta["anios_distintos"]
                win_nivel = anu_meta["nivel_territorial"]
                win_filas = anu_meta["filas"]
                win_tiene_datos = win_filas > 0
                es_tasa = is_non_additive_rate(titulo, win_unidad)
                chart_kind = (
                    "multiserie"
                    if win_yrs >= 2 and anu_meta["distinct_cats"] > 1
                    else (
                        "serie_temporal"
                        if win_yrs >= 2
                        else (
                            "barras_macrodistrito"
                            if win_nivel == "macrodistrito"
                            else "barras_categoria"
                        )
                    )
                )
        else:
            winner = "solo_sit"
            motivo = "solo_en_sit_portal_estadistico"
            if sit_rows:
                observaciones_rows.extend(sit_rows)
            win_unidad = sit_meta["unidad"]
            win_fuente = sit_meta["fuente"]
            win_min = sit_meta["anio_min"]
            win_max = sit_meta["anio_max"]
            win_yrs = sit_meta["anios_distintos"]
            win_nivel = sit_meta["nivel_territorial"]
            win_filas = len(sit_rows)
            win_tiene_datos = win_filas > 0
            es_tasa = is_non_additive_rate(titulo, win_unidad, sit_meta["value_header"])
            chart_kind = (
                classify_chart_kind(sit_rows, win_nivel, es_tasa)
                if sit_rows
                else "comparativa"
            )

        winner_counts[winner] += 1
        notas = " | ".join(sit_meta["issues"]) if sit_meta["issues"] else ""

        indice_rows.append(
            {
                "cdr_id": cdr_id,
                "codigo_tabla": codigo_tabla,
                "dab_id": dab_id,
                "capitulo": capitulo,
                "capitulo_nombre": capitulo_nombre,
                "cdr_orden": cdr_orden,
                "titulo": sanitize_csv_text(titulo),
                "unidad": sanitize_csv_text(win_unidad),
                "fuente": sanitize_csv_text(win_fuente),
                "portal_url": portal_url,
                "bundle": bundle_name,
                "tiene_datos": win_tiene_datos,
                "anio_min": win_min,
                "anio_max": win_max,
                "anios_distintos": win_yrs,
                "nivel_territorial": win_nivel,
                "filas": win_filas,
                "chart_kind": chart_kind,
                "es_tasa_no_aditiva": es_tasa,
                "dedup_fuente_ganadora": winner,
                "dedup_motivo": motivo,
                "notas_calidad": notas,
            }
        )

    # Include `solo_anuario` GAMLP series so unified index covers 100% of Anuario + SIT
    for anu_row in gamlp_cat:
        code = str(anu_row["codigo_tabla"]).strip()
        if code in matched_gamlp_codes:
            continue
        a_stats = gamlp_obs_stats.get(code, {})
        a_min = a_stats.get("anio_min") or (
            int(anu_row["anio_min"]) if str(anu_row.get("anio_min") or "").isdigit() else None
        )
        a_max = a_stats.get("anio_max") or (
            int(anu_row["anio_max"]) if str(anu_row.get("anio_max") or "").isdigit() else None
        )
        a_yrs = a_stats.get(
            "anios_distintos",
            (a_max - a_min + 1) if (a_min is not None and a_max is not None) else 0,
        )
        a_filas = a_stats.get("filas") or (
            int(anu_row["filas"]) if str(anu_row.get("filas") or "").isdigit() else 0
        )
        titulo = _clean_text(str(anu_row.get("titulo") or ""))
        unidad = _clean_text(str(anu_row.get("unidad") or ""))
        fuente = _clean_text(str(anu_row.get("fuente_nombre") or ""))
        nivel = str(anu_row.get("nivel_territorial") or "municipal")
        es_tasa = is_non_additive_rate(titulo, unidad)
        winner_counts["solo_anuario"] += 1

        indice_rows.append(
            {
                "cdr_id": "",
                "codigo_tabla": code,
                "dab_id": str(anu_row.get("dab_id_actual") or "").strip(),
                "capitulo": None,
                "capitulo_nombre": "",
                "cdr_orden": None,
                "titulo": sanitize_csv_text(titulo),
                "unidad": sanitize_csv_text(unidad),
                "fuente": sanitize_csv_text(fuente),
                "portal_url": str(anu_row.get("url_descarga") or ""),
                "bundle": "",
                "tiene_datos": a_filas > 0,
                "anio_min": a_min,
                "anio_max": a_max,
                "anios_distintos": a_yrs,
                "nivel_territorial": nivel,
                "filas": a_filas,
                "chart_kind": "multiserie" if a_yrs >= 2 else "barras_categoria",
                "es_tasa_no_aditiva": es_tasa,
                "dedup_fuente_ganadora": "solo_anuario",
                "dedup_motivo": "sin_equivalente_en_indice_sit",
                "notas_calidad": str(anu_row.get("notas_calidad") or ""),
            }
        )

    # Sanitize text columns in observation rows once deterministically
    for obs in observaciones_rows:
        obs["unidad_territorial_raw"] = sanitize_csv_text(obs["unidad_territorial_raw"])
        obs["categoria"] = sanitize_csv_text(obs["categoria"])
        obs["periodo"] = sanitize_csv_text(obs["periodo"])

    # Deterministic ordering
    indice_rows.sort(
        key=lambda r: (
            r["capitulo"] if r["capitulo"] is not None else 99,
            r["cdr_orden"] if r["cdr_orden"] is not None else 99999,
            int(r["cdr_id"]) if str(r["cdr_id"]).isdigit() else 999999,
            r["codigo_tabla"],
        )
    )
    observaciones_rows.sort(
        key=lambda r: (
            int(r["cdr_id"]) if str(r["cdr_id"]).isdigit() else 999999,
            r["anio"] if r["anio"] is not None else -1,
            r["periodo"],
            r["nivel_territorial"],
            r["macrodistrito_codigo"],
            r["distrito_codigo"],
            r["unidad_territorial_raw"],
            r["dimension"],
            r["categoria"],
        )
    )
    crosswalk_rows.sort(
        key=lambda r: (
            r["codigo_tabla"],
            int(r["cdr_id"]) if str(r["cdr_id"]).isdigit() else 999999,
        )
    )

    stats: dict[str, Any] = {
        "sit_index_total": len(sit_index_raw),
        "bundle_nodes_found": len(bundle_nodes),
        "knowledge_datasets_with_dab_id": len(ds_dabs),
        "indice_rows_total": len(indice_rows),
        "observaciones_rows_total": len(observaciones_rows),
        "crosswalk_pairs_total": len(crosswalk_rows),
        "dedup_winner_counts": dict(sorted(winner_counts.items())),
        "capitulo_counts": {str(k): v for k, v in sorted(chapter_counts.items())},
        "multi_list_tables": multi_list_tables,
        "year_in_dim_tables": year_in_dim_tables,
        "directory_tables": directory_tables,
        "issues_counter": dict(sorted(issues_counter.items())),
    }
    return CatalogoSitResult(
        indice_rows=indice_rows,
        observaciones_rows=observaciones_rows,
        crosswalk_rows=crosswalk_rows,
        stats=stats,
    )


def extract_catalogo_sit(
    catalogo_repo: Path | None = None,
    data_dir: Path = Path("data"),
    *,
    download_url: str | None = None,
    timeout: int = 60,
) -> CatalogoSitResult:
    """Extract and deduplicate `catalogo-lapaz` cuadros from a local clone or GitHub tarball."""
    if catalogo_repo is not None:
        return _extract_from_root(Path(catalogo_repo), Path(data_dir))

    url = download_url or CATALOGO_SIT_DEFAULT_URL
    raw_tarball = _download_tarball(url, timeout=timeout)
    with tempfile.TemporaryDirectory(prefix="catalogo_sit_") as tmp_dir:
        repo_root = safe_extract_tarball(raw_tarball, Path(tmp_dir))
        return _extract_from_root(repo_root, Path(data_dir))
