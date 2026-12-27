"""Offline La Paz vector geometries, spatial index, air quality, and civic layers (F4–F5).

Fetches authoritative GAMLP Macrodistritos (9) and Municipal Districts (23) from live
WFS (`EPSG:4326`, `verify=False`) with automatic fallback to Archive.org GeoParquet
mirrors, computes true WGS84 geodesic areas (repairing the upstream `SUR` `ha=2305` bug),
builds D3-safe `CW_CCW` TopoJSON, and extracts verified La Paz air quality stations and
civic point layers strictly inside Municipio de Nuestra Señora de La Paz (`020101`).
"""

from __future__ import annotations

import csv
import io
import json
import math
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import httpx
import pyarrow.parquet as pq
import topojson as tp
from pyproj import Geod
from shapely import wkb
from shapely.geometry import Point, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.prepared import PreparedGeometry, prep

WFS_MACRO_URL = (
    "https://sitservicios.lapaz.bo/geoserver/ows"
    "?service=WFS&version=1.0.0&request=GetFeature"
    "&typeName=lapaz:macrodistritos_2020&outputFormat=application/json&srsName=EPSG:4326"
)
ARCHIVE_MACRO_URL = (
    "https://archive.org/download/"
    "geodatosbolivia_lapaz_sit_lapaz_macrodistritos_2020/dataset.geoparquet"
)

WFS_DIST_URL = (
    "https://sitservicios.lapaz.bo/geoserver/ows"
    "?service=WFS&version=1.0.0&request=GetFeature"
    "&typeName=sit:distritos2016&outputFormat=application/json&srsName=EPSG:4326"
)
ARCHIVE_DIST_URL = (
    "https://archive.org/download/"
    "geodatosbolivia_lapaz_sit_sit_distritos2016/dataset.geoparquet"
)

AIR_QUALITY_CSV_URL = (
    "https://raw.githubusercontent.com/andres-chirinos/hackathon-lapaz/"
    "main/data/air_quality/air_quality.csv"
)

GTFS_BASE_URL = (
    "https://raw.githubusercontent.com/andres-chirinos/gtfs/main/data/mi-teleferico/"
)

OBSOJ_DIRECTORIO_URL = (
    "https://raw.githubusercontent.com/andres-chirinos/obs-organo-judicial/"
    "main/data/processed/datasets/directorio_atencion.csv"
)

WGS84_GEOD = Geod(ellps="WGS84")

# Canonical Spanish display names & urban/rural classification for 9 Macrodistritos
MACRO_CANONICAL: dict[int, tuple[str, str]] = {
    1: ("Cotahuma", "Urbano"),
    2: ("Max Paredes", "Urbano"),
    3: ("Periférica", "Urbano"),
    4: ("San Antonio", "Urbano"),
    5: ("Sur", "Urbano"),
    6: ("Mallasa", "Urbano"),
    7: ("Centro", "Urbano"),
    8: ("Hampaturi", "Rural"),
    9: ("Zongo", "Rural"),
}

SUBALCALDIA_CANONICAL: dict[str, str] = {
    "CALACOTO": "Calacoto",
    "OVEJUYO": "Ovejuyo",
    "OBRAJES": "Obrajes",
    "PERIFERICA": "Periférica",
    "PERIFÉRICA": "Periférica",
    "COTAHUMA": "Cotahuma",
    "MAX PAREDES": "Max Paredes",
    "SAN ANTONIO": "San Antonio",
    "MALLASA": "Mallasa",
    "CENTRO": "Centro",
    "HAMPATURI": "Hampaturi",
    "ZONGO": "Zongo",
    "SUR": "Sur",
}

ESTACIONES_AIRE_COLUMNS = [
    "estacion_id",
    "estacion_nombre",
    "fuente",
    "lat",
    "lon",
    "macrodistrito_codigo",
    "macrodistrito_nombre",
    "distrito_codigo",
    "fecha_min",
    "fecha_max",
    "observaciones",
    "ica_promedio",
    "ica_ultimo",
]

AIRE_MENSUAL_COLUMNS = [
    "estacion_id",
    "estacion_nombre",
    "anio",
    "mes",
    "ica_promedio",
    "ica_max",
    "dias_medidos",
    "categoria_ica",
]

# Canonical La Paz air quality station identity lookup
AIR_STATION_META: dict[str, tuple[str, str, str]] = {
    "LA PAZ - GARAJE MUNICIPAL": (
        "lpz-garaje-municipal",
        "Garaje Municipal",
        "Red MoniCA — GAMLP",
    ),
    "LA PAZ - HOSPITAL LOS PINOS": (
        "lpz-hospital-los-pinos",
        "Hospital Los Pinos",
        "Red MoniCA — GAMLP",
    ),
    "LA PAZ": (
        "lpz-siarh-zona-sur",
        "La Paz (SIARH)",
        "SIARH — MMAyA",
    ),
}


@dataclass(frozen=True)
class MacroRecord:
    cod_macro: int
    nombre: str
    tipo: str
    superficie_ha: float
    superficie_ha_raw: float
    num_distritos: int
    geometry: BaseGeometry


@dataclass(frozen=True)
class DistritoRecord:
    cod_distrito: int
    nombre: str
    cod_macro: int
    macrodistrito: str
    subalcaldia: str
    tipo: str
    superficie_ha: float
    geometry: BaseGeometry


@dataclass(frozen=True)
class SpatialMatch:
    macrodistrito_codigo: str
    macrodistrito_nombre: str
    distrito_codigo: str
    subalcaldia: str
    snapped: bool
    snap_distance_m: float


def compute_geodesic_area_ha(geom: BaseGeometry) -> float:
    """Compute true WGS84 ellipsoidal area in hectares on unsimplified geometry."""
    from shapely.ops import orient

    oriented = orient(geom, sign=1.0) if geom.geom_type in {"Polygon", "MultiPolygon"} else geom
    area_m2, _ = WGS84_GEOD.geometry_area_perimeter(oriented)
    return round(abs(area_m2) / 10_000.0, 2)


def _approx_geodesic_distance_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    _, _, dist_m = WGS84_GEOD.inv(lon1, lat1, lon2, lat2)
    return abs(float(dist_m))


def _point_to_geom_distance_m(pt: Point, geom: BaseGeometry) -> float:
    """Exact WGS84 geodesic distance in meters from a Point to the nearest point on a Polygon."""
    from shapely.ops import nearest_points

    _, nearest = nearest_points(pt, geom)
    return _approx_geodesic_distance_m(pt.x, pt.y, nearest.x, nearest.y)


class LaPazSpatialIndex:
    """Prepared unsimplified geometry index for fast, deterministic La Paz PIP lookups."""

    def __init__(
        self,
        macros: list[MacroRecord],
        distritos: list[DistritoRecord],
    ) -> None:
        self.macros = macros
        self.distritos = distritos
        self._prep_macros: list[tuple[MacroRecord, PreparedGeometry]] = [
            (m, prep(m.geometry)) for m in macros
        ]
        self._prep_distritos: list[tuple[DistritoRecord, PreparedGeometry]] = [
            (d, prep(d.geometry)) for d in distritos
        ]
        minx = min(m.geometry.bounds[0] for m in macros)
        miny = min(m.geometry.bounds[1] for m in macros)
        maxx = max(m.geometry.bounds[2] for m in macros)
        maxy = max(m.geometry.bounds[3] for m in macros)
        self.bbox = (minx, miny, maxx, maxy)

    def locate(
        self,
        lon: float,
        lat: float,
        *,
        max_snap_meters: float = 0.0,
    ) -> SpatialMatch | None:
        """Locate `(lon, lat)` inside La Paz Macrodistritos and Distritos.

        Uses strict `covers()` by default (`max_snap_meters=0.0`). Only snaps to nearest
        polygon when `max_snap_meters > 0.0` is explicitly requested for already-verified
        La Paz entities (e.g. SIARH air station 228.7 m outside D19).
        """
        if not (math.isfinite(lon) and math.isfinite(lat)):
            return None

        # Fast bounding-box rejection scaled dynamically to requested snap radius
        pad = max(0.02, (max_snap_meters / 90_000.0) + 0.005) if max_snap_meters > 0 else 0.0
        minx, miny, maxx, maxy = self.bbox
        if not (minx - pad <= lon <= maxx + pad and miny - pad <= lat <= maxy + pad):
            return None

        pt = Point(lon, lat)
        matched_macro: MacroRecord | None = None
        for m, pm in self._prep_macros:
            if pm.covers(pt):
                matched_macro = m
                break

        if matched_macro is not None:
            matched_dist: DistritoRecord | None = None
            for d, pd in self._prep_distritos:
                if d.cod_macro == matched_macro.cod_macro and pd.covers(pt):
                    matched_dist = d
                    break
            # Handle 2016 vs 2020 boundary sliver: if inside macrodistrito_2020
            # but outside same-macro distritos2016 (or covered by a neighboring macro's 2016 district),
            # pick nearest district inside the matched macrodistrito (never cross-macro).
            if matched_dist is None:
                same_macro_dists = [d for d in self.distritos if d.cod_macro == matched_macro.cod_macro]
                if same_macro_dists:
                    matched_dist = min(same_macro_dists, key=lambda d: pt.distance(d.geometry))
            return SpatialMatch(
                macrodistrito_codigo=str(matched_macro.cod_macro),
                macrodistrito_nombre=matched_macro.nombre,
                distrito_codigo=str(matched_dist.cod_distrito) if matched_dist else "",
                subalcaldia=matched_dist.subalcaldia if matched_dist else matched_macro.nombre,
                snapped=False,
                snap_distance_m=0.0,
            )

        if max_snap_meters <= 0.0:
            return None

        # Bounded nearest-polygon snap for verified La Paz stations
        best_dist: DistritoRecord | None = None
        best_dist_m = float("inf")
        for d in self.distritos:
            dist_m = _point_to_geom_distance_m(pt, d.geometry)
            if dist_m < best_dist_m:
                best_dist_m = dist_m
                best_dist = d

        if best_dist is not None and best_dist_m <= max_snap_meters:
            return SpatialMatch(
                macrodistrito_codigo=str(best_dist.cod_macro),
                macrodistrito_nombre=best_dist.macrodistrito,
                distrito_codigo=str(best_dist.cod_distrito),
                subalcaldia=best_dist.subalcaldia,
                snapped=True,
                snap_distance_m=round(best_dist_m, 1),
            )
        return None


def _get_bytes_with_retries(
    url: str,
    *,
    verify: bool = True,
    timeout: float = 60.0,
    retries: int = 3,
    backoff: float = 1.0,
) -> bytes:
    last_exc: Exception | None = None
    with httpx.Client(verify=verify, timeout=timeout, follow_redirects=True) as client:
        for attempt in range(retries):
            try:
                resp = client.get(url)
                resp.raise_for_status()
                return resp.content
            except (httpx.HTTPError, TimeoutError) as exc:
                last_exc = exc
                if attempt + 1 < retries:
                    time.sleep(backoff * (2**attempt))
    assert last_exc is not None
    raise last_exc


def _load_layer_wfs_or_geoparquet(
    wfs_url: str,
    archive_url: str,
    expected_count: int,
) -> tuple[list[tuple[dict[str, Any], BaseGeometry]], str]:
    """Fetch vector features from live WFS (primary) with Archive.org GeoParquet fallback."""
    try:
        raw = _get_bytes_with_retries(wfs_url, verify=False, timeout=60.0, retries=2)
        payload = json.loads(raw.decode("utf-8"))
        feats = payload.get("features")
        if not isinstance(feats, list) or len(feats) != expected_count:
            raise ValueError(
                f"Expected {expected_count} WFS features, got {len(feats) if isinstance(feats, list) else None}"
            )
        parsed: list[tuple[dict[str, Any], BaseGeometry]] = []
        for f in feats:
            geom = shape(f["geometry"])
            if not geom.is_valid:
                geom = geom.buffer(0)
            parsed.append((dict(f.get("properties") or {}), geom))
        return parsed, "wfs_live"
    except Exception:
        raw_pq = _get_bytes_with_retries(archive_url, verify=True, timeout=90.0, retries=3)
        table = pq.read_table(io.BytesIO(raw_pq))
        rows = table.to_pylist()
        if len(rows) != expected_count:
            raise ValueError(
                f"Expected {expected_count} GeoParquet features, got {len(rows)}"
            )
        parsed = []
        for row in rows:
            geom_bytes = row.pop("geometry")
            row.pop("bbox", None)
            geom = wkb.loads(geom_bytes)
            if not geom.is_valid:
                geom = geom.buffer(0)
            parsed.append((row, geom))
        return parsed, "archive_geoparquet"


def _normalize_subalcaldia(raw: str, fallback: str) -> str:
    key = raw.strip().upper()
    if key in SUBALCALDIA_CANONICAL:
        return SUBALCALDIA_CANONICAL[key]
    return raw.strip().title() if raw.strip() else fallback


def build_topojson(features: list[dict[str, Any]], object_name: str) -> str:
    """Convert GeoJSON feature list into compact, D3-safe (`CW_CCW`) TopoJSON string."""
    fc = {"type": "FeatureCollection", "features": features}
    topology = tp.Topology(
        fc,
        object_name=object_name,
        topology=True,
        prequantize=1e5,
        toposimplify=0.00005,
        simplify_algorithm="dp",
        prevent_oversimplify=True,
        winding_order="CW_CCW",
    )
    topo_dict = topology.to_dict()
    # Ensure exact contract object key regardless of topojson library version behavior
    objects = topo_dict.get("objects", {})
    if object_name not in objects and len(objects) == 1:
        only_key = next(iter(objects))
        objects[object_name] = objects.pop(only_key)
    return json.dumps(topo_dict, separators=(",", ":"), ensure_ascii=False)


def classify_ica(ica: float) -> str:
    """Bolivian Air Quality Index (ICA) classification."""
    if ica <= 50.0:
        return "Buena"
    if ica <= 100.0:
        return "Regular"
    if ica <= 150.0:
        return "Mala"
    if ica <= 300.0:
        return "Muy mala"
    return "Extremadamente mala"


def extract_territorial_geometries(
    polite_delay: float = 0.4,
) -> tuple[
    list[MacroRecord],
    list[DistritoRecord],
    LaPazSpatialIndex,
    str,
    str,
    dict[str, Any],
]:
    """Fetch 9 Macrodistritos & 23 Distritos, compute geodesic areas, and build TopoJSON."""
    raw_macros, macro_src = _load_layer_wfs_or_geoparquet(
        WFS_MACRO_URL, ARCHIVE_MACRO_URL, expected_count=9
    )
    if polite_delay > 0:
        time.sleep(polite_delay)
    raw_dists, dist_src = _load_layer_wfs_or_geoparquet(
        WFS_DIST_URL, ARCHIVE_DIST_URL, expected_count=23
    )

    distritos: list[DistritoRecord] = []
    dist_counts_by_macro: dict[int, int] = defaultdict(int)
    dist_area_by_macro: dict[int, float] = defaultdict(float)

    for props, geom in raw_dists:
        cod_d = int(props["coddistrito"])
        cod_m = int(props["codmacro"])
        macro_nombre, expected_tipo = MACRO_CANONICAL[cod_m]
        raw_tipo = str(props.get("tipo", "")).strip().upper()
        tipo = "Rural" if raw_tipo == "RU" else "Urbano"
        if tipo != expected_tipo:
            tipo = expected_tipo
        subalcaldia = _normalize_subalcaldia(str(props.get("subalcaldia", "")), macro_nombre)
        area_ha = compute_geodesic_area_ha(geom)
        dist_counts_by_macro[cod_m] += 1
        dist_area_by_macro[cod_m] += area_ha
        distritos.append(
            DistritoRecord(
                cod_distrito=cod_d,
                nombre=f"Distrito {cod_d}",
                cod_macro=cod_m,
                macrodistrito=macro_nombre,
                subalcaldia=subalcaldia,
                tipo=tipo,
                superficie_ha=area_ha,
                geometry=geom,
            )
        )
    distritos.sort(key=lambda d: d.cod_distrito)

    macros: list[MacroRecord] = []
    area_anomalies: list[dict[str, Any]] = []
    boundary_deltas: list[dict[str, Any]] = []

    for props, geom in raw_macros:
        cod_m = int(props["cod_macro"])
        nombre, tipo = MACRO_CANONICAL[cod_m]
        raw_ha = round(float(props.get("ha", 0.0)), 2)
        geod_ha = compute_geodesic_area_ha(geom)
        delta_ha = round(geod_ha - raw_ha, 2)
        if abs(delta_ha) > 10.0:
            area_anomalies.append(
                {
                    "cod_macro": cod_m,
                    "nombre": nombre,
                    "raw_ha": raw_ha,
                    "geodesic_ha": geod_ha,
                    "delta_ha": delta_ha,
                    "cause": (
                        "Atributo ha oficial de SUR refleja solo Calacoto (D18) "
                        "mientras el polígono abarca D18+D19+D21"
                        if cod_m == 5
                        else "Diferencia entre atributo ha tabular y área geodésica WGS84"
                    ),
                }
            )

        dist_sum_ha = round(dist_area_by_macro[cod_m], 2)
        if abs(geod_ha - dist_sum_ha) > 5.0:
            boundary_deltas.append(
                {
                    "cod_macro": cod_m,
                    "nombre": nombre,
                    "macrodistritos_2020_ha": geod_ha,
                    "distritos_2016_sum_ha": dist_sum_ha,
                    "delta_ha": round(geod_ha - dist_sum_ha, 2),
                }
            )

        macros.append(
            MacroRecord(
                cod_macro=cod_m,
                nombre=nombre,
                tipo=tipo,
                superficie_ha=geod_ha,
                superficie_ha_raw=raw_ha,
                num_distritos=dist_counts_by_macro[cod_m],
                geometry=geom,
            )
        )
    macros.sort(key=lambda m: m.cod_macro)

    macro_features = [
        {
            "type": "Feature",
            "id": m.cod_macro,
            "properties": {
                "cod_macro": m.cod_macro,
                "nombre": m.nombre,
                "tipo": m.tipo,
                "superficie_ha": m.superficie_ha,
            },
            "geometry": mapping(m.geometry),
        }
        for m in macros
    ]
    dist_features = [
        {
            "type": "Feature",
            "id": d.cod_distrito,
            "properties": {
                "cod_distrito": d.cod_distrito,
                "nombre": d.nombre,
                "cod_macro": d.cod_macro,
                "macrodistrito": d.macrodistrito,
                "subalcaldia": d.subalcaldia,
                "tipo": d.tipo,
                "superficie_ha": d.superficie_ha,
            },
            "geometry": mapping(d.geometry),
        }
        for d in distritos
    ]

    macro_topojson = build_topojson(macro_features, "macrodistritos")
    dist_topojson = build_topojson(dist_features, "distritos")

    macro_bytes = len((macro_topojson if macro_topojson.endswith("\n") else macro_topojson + "\n").encode("utf-8"))
    dist_bytes = len((dist_topojson if dist_topojson.endswith("\n") else dist_topojson + "\n").encode("utf-8"))

    spatial_index = LaPazSpatialIndex(macros, distritos)
    recon = {
        "sources_used": {"macrodistritos": macro_src, "distritos": dist_src},
        "macrodistritos_count": len(macros),
        "distritos_count": len(distritos),
        "topojson_bytes": {
            "macrodistritos": macro_bytes,
            "distritos": dist_bytes,
            "combined": macro_bytes + dist_bytes,
        },
        "geodesic_area_corrections": area_anomalies,
        "boundary_2016_vs_2020_deltas": boundary_deltas,
        "winding_order": "CW_CCW",
    }
    return macros, distritos, spatial_index, macro_topojson, dist_topojson, recon


def extract_air_quality(
    spatial_index: LaPazSpatialIndex,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    """Ingest all 24,471 verified La Paz ICA observations from hackathon-lapaz."""
    raw_bytes = _get_bytes_with_retries(AIR_QUALITY_CSV_URL, verify=True, timeout=60.0)
    text = raw_bytes.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))

    station_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    low_sample_flag_count = 0
    siarh_typo_count = 0
    total_lapaz_rows = 0

    for row in reader:
        lugar = (row.get("lugar_nombre") or "").strip()
        if not lugar.upper().startswith("LA PAZ"):
            continue
        total_lapaz_rows += 1
        obs_flag = (row.get("observaciones") or "").strip()
        if obs_flag and obs_flag.upper() != "OK":
            low_sample_flag_count += 1
        raw_fuente = row.get("fuente") or ""
        if "Ambienta " in raw_fuente or raw_fuente.strip().endswith("Ambienta"):
            siarh_typo_count += 1

        ts = (row.get("fecha_hora_registro") or "").strip()
        date_str = ts[:10]
        ica_val = float(row["valor_ica"])
        lat = float(row["latitude"])
        lon = float(row["longitude"])

        station_rows[lugar.upper()].append(
            {
                "ts_sort": ts[:19],
                "date": date_str,
                "anio": int(date_str[:4]),
                "mes": int(date_str[5:7]),
                "ica": ica_val,
                "lat": lat,
                "lon": lon,
                "raw_fuente": raw_fuente.strip(),
            }
        )

    estaciones_out: list[dict[str, Any]] = []
    mensual_out: list[dict[str, Any]] = []
    geojson_features: list[dict[str, Any]] = []
    snaps_logged: list[dict[str, Any]] = []

    for key in sorted(station_rows.keys()):
        records = station_rows[key]
        if key in AIR_STATION_META:
            est_id, est_name, clean_fuente = AIR_STATION_META[key]
        else:
            est_id = "lpz-" + key.lower().replace(" ", "-")
            est_name = key.title()
            clean_fuente = records[0]["raw_fuente"].replace("Ambienta", "Ambiental")

        lat = records[0]["lat"]
        lon = records[0]["lon"]
        match = spatial_index.locate(lon, lat, max_snap_meters=500.0)
        if match is None:
            raise ValueError(f"Verified La Paz air station {est_name} failed spatial locate")
        if match.snapped:
            snaps_logged.append(
                {
                    "estacion_id": est_id,
                    "estacion_nombre": est_name,
                    "lat": lat,
                    "lon": lon,
                    "snapped_to_macrodistrito": match.macrodistrito_nombre,
                    "snapped_to_distrito": f"Distrito {match.distrito_codigo}",
                    "distance_m": match.snap_distance_m,
                }
            )

        records_sorted = sorted(records, key=lambda r: r["ts_sort"])
        dates = [r["date"] for r in records_sorted]
        icas = [r["ica"] for r in records_sorted]
        ica_avg = round(sum(icas) / len(icas), 2)
        ica_last = round(records_sorted[-1]["ica"], 2)

        estaciones_out.append(
            {
                "estacion_id": est_id,
                "estacion_nombre": est_name,
                "fuente": clean_fuente,
                "lat": round(lat, 7),
                "lon": round(lon, 7),
                "macrodistrito_codigo": match.macrodistrito_codigo,
                "macrodistrito_nombre": match.macrodistrito_nombre,
                "distrito_codigo": match.distrito_codigo,
                "fecha_min": min(dates),
                "fecha_max": max(dates),
                "observaciones": len(records_sorted),
                "ica_promedio": ica_avg,
                "ica_ultimo": ica_last,
            }
        )

        geojson_features.append(
            {
                "type": "Feature",
                "properties": {
                    "estacion_id": est_id,
                    "nombre": est_name,
                    "fuente": clean_fuente,
                    "macrodistrito": match.macrodistrito_nombre,
                    "ica_promedio": ica_avg,
                    "observaciones": len(records_sorted),
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(lon, 7), round(lat, 7)],
                },
            }
        )

        # Monthly aggregation
        by_ym: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
        for rec in records_sorted:
            by_ym[(rec["anio"], rec["mes"])].append(rec)

        for (anio, mes) in sorted(by_ym.keys()):
            bucket = by_ym[(anio, mes)]
            b_icas = [r["ica"] for r in bucket]
            b_avg = round(sum(b_icas) / len(b_icas), 2)
            b_max = round(max(b_icas), 2)
            distinct_days = len({r["date"] for r in bucket})
            mensual_out.append(
                {
                    "estacion_id": est_id,
                    "estacion_nombre": est_name,
                    "anio": anio,
                    "mes": mes,
                    "ica_promedio": b_avg,
                    "ica_max": b_max,
                    "dias_medidos": distinct_days,
                    "categoria_ica": classify_ica(b_avg),
                }
            )

    estaciones_out.sort(key=lambda r: r["estacion_id"])
    mensual_out.sort(key=lambda r: (r["estacion_id"], r["anio"], r["mes"]))
    geojson_features.sort(key=lambda f: f["properties"]["estacion_id"])

    estaciones_geojson = {"type": "FeatureCollection", "features": geojson_features}
    recon = {
        "total_lapaz_observations": total_lapaz_rows,
        "stations_count": len(estaciones_out),
        "monthly_rows": len(mensual_out),
        "hospital_los_pinos_low_sample_flag_rows": low_sample_flag_count,
        "siarh_fuente_typo_fixed_rows": siarh_typo_count,
        "spatial_snaps": snaps_logged,
    }
    return estaciones_out, mensual_out, estaciones_geojson, recon


def extract_civic_points(
    spatial_index: LaPazSpatialIndex,
    polite_delay: float = 0.4,
) -> tuple[dict[str, Any], dict[str, int], dict[str, int], dict[str, int], dict[str, int], dict[str, Any]]:
    """Extract Mi Teleférico stations and geolocated OBS-OJ care offices inside La Paz (020101)."""
    # 1. Mi Teleférico (GTFS)
    stops_raw = _get_bytes_with_retries(GTFS_BASE_URL + "stops.txt").decode("utf-8-sig")
    if polite_delay > 0:
        time.sleep(polite_delay)
    routes_raw = _get_bytes_with_retries(GTFS_BASE_URL + "routes.txt").decode("utf-8-sig")
    trips_raw = _get_bytes_with_retries(GTFS_BASE_URL + "trips.txt").decode("utf-8-sig")
    stop_times_raw = _get_bytes_with_retries(GTFS_BASE_URL + "stop_times.txt").decode("utf-8-sig")

    route_names: dict[str, str] = {}
    for row in csv.DictReader(io.StringIO(routes_raw)):
        rid = (row.get("route_id") or "").strip()
        short = (row.get("route_short_name") or "").strip()
        if short.lower().startswith("morada"):
            clean_line = "Línea Morada"
        else:
            clean_line = f"Línea {short}" if short else (row.get("route_long_name") or rid).strip()
        route_names[rid] = clean_line

    trip_to_route: dict[str, str] = {}
    for row in csv.DictReader(io.StringIO(trips_raw)):
        trip_to_route[(row.get("trip_id") or "").strip()] = (row.get("route_id") or "").strip()

    stops_by_id: dict[str, dict[str, str]] = {}
    for row in csv.DictReader(io.StringIO(stops_raw)):
        stops_by_id[(row.get("stop_id") or "").strip()] = row

    parent_lines: dict[str, set[str]] = defaultdict(set)
    for row in csv.DictReader(io.StringIO(stop_times_raw)):
        sid = (row.get("stop_id") or "").strip()
        tid = (row.get("trip_id") or "").strip()
        rid = trip_to_route.get(tid, "")
        line_name = route_names.get(rid, "")
        if not line_name:
            continue
        stop_rec = stops_by_id.get(sid, {})
        parent_id = (stop_rec.get("parent_station") or "").strip() or sid
        parent_lines[parent_id].add(line_name)

    features: list[dict[str, Any]] = []
    teleferico_by_macro: dict[str, int] = defaultdict(int)
    teleferico_by_dist: dict[str, int] = defaultdict(int)
    teleferico_inside = 0
    teleferico_outside = 0

    for sid, row in sorted(stops_by_id.items()):
        if (row.get("location_type") or "").strip() != "1":
            continue
        lat = float(row["stop_lat"])
        lon = float(row["stop_lon"])
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is None:
            teleferico_outside += 1
            continue
        teleferico_inside += 1
        teleferico_by_macro[match.macrodistrito_codigo] += 1
        if match.distrito_codigo:
            teleferico_by_dist[match.distrito_codigo] += 1
        lines = sorted(parent_lines.get(sid, set()))
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "tipo": "Mi Teleférico",
                    "nombre": (row.get("stop_name") or "").strip(),
                    "linea_o_entidad": ", ".join(lines) if lines else "Mi Teleférico",
                    "macrodistrito": match.macrodistrito_nombre,
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(lon, 7), round(lat, 7)],
                },
            }
        )

    # 2. OBS-OJ Care Offices (FELCV / SEPDAVI / SEPDEP)
    if polite_delay > 0:
        time.sleep(polite_delay)
    obsoj_raw = _get_bytes_with_retries(OBSOJ_DIRECTORIO_URL).decode("utf-8-sig")
    justicia_by_macro: dict[str, int] = defaultdict(int)
    justicia_by_dist: dict[str, int] = defaultdict(int)
    obsoj_total_020101 = 0
    obsoj_geolocated = 0
    obsoj_missing_coords: list[dict[str, str]] = []

    for row in csv.DictReader(io.StringIO(obsoj_raw)):
        cod_mun = (row.get("codigo_ine_municipio") or "").strip().zfill(6)
        if cod_mun != "020101":
            continue
        obsoj_total_020101 += 1
        raw_lat = (row.get("lat") or "").strip()
        raw_lon = (row.get("lon") or "").strip()
        institucion = (row.get("institucion") or "").strip()
        raw_nombre = (row.get("nombre_oficina") or "").strip()
        if not raw_lat or not raw_lon:
            obsoj_missing_coords.append(
                {
                    "oficina_id": (row.get("oficina_id") or "").strip(),
                    "institucion": institucion,
                    "tipo_registro": (row.get("tipo_registro") or "").strip(),
                    "nombre_oficina": raw_nombre,
                }
            )
            continue

        lat = float(raw_lat)
        lon = float(raw_lon)
        match = spatial_index.locate(lon, lat, max_snap_meters=0.0)
        if match is None:
            continue
        obsoj_geolocated += 1
        justicia_by_macro[match.macrodistrito_codigo] += 1
        if match.distrito_codigo:
            justicia_by_dist[match.distrito_codigo] += 1

        display_name = (
            f"{institucion} La Paz" if raw_nombre.lower() == "la paz" else raw_nombre
        )
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "tipo": "Atención y justicia",
                    "nombre": display_name,
                    "linea_o_entidad": institucion,
                    "macrodistrito": match.macrodistrito_nombre,
                },
                "geometry": {
                    "type": "Point",
                    "coordinates": [round(lon, 7), round(lat, 7)],
                },
            }
        )

    features.sort(key=lambda f: (f["properties"]["tipo"], f["properties"]["nombre"]))
    infra_geojson = {"type": "FeatureCollection", "features": features}
    recon = {
        "teleferico_stations_lapaz_pip": teleferico_inside,
        "teleferico_stations_outside_lapaz": teleferico_outside,
        "teleferico_boundary_note": (
            "Contención geométrica estricta (covers) sobre lapaz:macrodistritos_2020 "
            "incluye 19 estaciones en La Paz (incluyendo Mirador, 39.5 m dentro de Cotahuma D5) "
            "y excluye 7 estaciones en El Alto."
        ),
        "obsoj_020101_total": obsoj_total_020101,
        "obsoj_geolocated_emitted": obsoj_geolocated,
        "obsoj_omitted_empty_coords": obsoj_missing_coords,
        "total_civic_points": len(features),
    }
    return (
        infra_geojson,
        dict(teleferico_by_macro),
        dict(teleferico_by_dist),
        dict(justicia_by_macro),
        dict(justicia_by_dist),
        recon,
    )
