# La Paz Datos (`lapaz-datos`)

Repositorio abierto de datos municipales, paquete de conocimiento federado **ODKN v0.4 / OKF v0.3** y explorador editorial cívico para el **Municipio de Nuestra Señora de La Paz** (código INE DPA `020101`, Wikidata [`Q1491`](https://www.wikidata.org/wiki/Q1491)).

Integra el **catálogo estadístico municipal unificado** del Gobierno Autónomo Municipal de La Paz (GAMLP) —**618 cuadros** que deduplican las **60 series canónicas** del Anuario Estadístico Municipal ([`andres-chirinos/datos-abiertos-lapaz`](https://github.com/andres-chirinos/datos-abiertos-lapaz)) junto con el catálogo SIT ([`andres-chirinos/catalogo-lapaz`](https://github.com/andres-chirinos/catalogo-lapaz))—, el seguimiento verificable de **94 metas urbanas y fichas de educación** (`D1–D5`, **435** unidades educativas con **204** puntos georreferenciados), cartografía vectorial oficial offline, monitoreo de calidad del aire e indicadores federados del ecosistema [`andres-chirinos/datos-bo`](https://github.com/andres-chirinos/datos-bo).

- **Explorador editorial (GitHub Pages)**: <https://andres-chirinos.github.io/lapaz-datos/>
- **Paquete federado ODKN (`base_uri` canónico)**: <https://andres-chirinos.github.io/lapaz-datos/odkn/>
- **Repositorio fuente GAMLP (Anuario)**: <https://github.com/andres-chirinos/datos-abiertos-lapaz>
- **Catálogo SIT municipal**: <https://github.com/andres-chirinos/catalogo-lapaz>
- **Evaluación Datatón Punto Cero (U4SSC / D5)**: <https://github.com/andres-chirinos/dataton-lapaz-2026-punto-cero>
- **Catálogo federado nacional**: <https://github.com/andres-chirinos/datos-bo>

---

## Arquitectura en cuatro capas

El proyecto mantiene una separación estricta entre la ingesta de datos, la capa semántica técnica ODKN y la interfaz pública editorial:

1. **Capa 1 — Ingesta, normalización y reconciliación (`src/lapaz_datos/`, `data/`)**:
   - Pipeline secuencial en Python 3.12+ (`uv`) con pausas corteses (`--polite-delay 0.4`), selección modular (`--only [all|gamlp|geo|federated|catalogo|dataton]`) y tolerancia a fallos (`--keep-snapshot-on-error`).
   - Resuelve las 60 series del Anuario Estadístico Municipal del GAMLP en su edición más reciente (`dab_anr_id` `4 → 3 → 2`), deduplica el catálogo SIT (`catalogo-lapaz`, 618 cuadros unificados y 57 pares `1:1` en crosswalk), integra metas U4SSC / Base Digital / Educación Urbana (`dataton-lapaz-2026-punto-cero`, tope automático de preparación `0–5`, cero PII), ingesta fuentes municipales `020101` del ecosistema `datos-bo` y descarga geometrías vectoriales oficiales en `EPSG:4326`.
   - Versiona instantáneas compactas en CSV UTF-8 sin BOM (LF, RFC-4180) con espejo Parquet en `data/normalized/`, 5 capas vectoriales en `data/geo/`, manifiesto SHA-256 en `data/manifest.json` y bitácora determinista de auditoría en `data/processed/reconciliation_report.json`.
2. **Capa 2 — Paquete federado ODKN v0.4 / OKF v0.3 (`odkn/`)**:
   - Paquete autodescriptivo (**`219` archivos**, **`9.05 MiB`**) generado de forma determinista por `lapaz-datos build-odkn` (`src/lapaz_datos/build_odkn.py`).
   - Incluye contratos de Plano 0 (`3` `datapackage.yaml`, `15` `*.odcs.yaml` v3.2 en `datasets/`, `27` `*.schema.json` Table Schema 2.0 —`15` en `datasets/`, `7` en `classifications/` y `5` en `crosswalks/`— y `15` CSV vendoreados idénticos por SHA-256), grafo semántico de Plano 1 (**`15`** conjuntos de datos, **`7`** clasificaciones, **`5`** crosswalks XKOS, **`15`** variables selectivas DRY con `odkn schema-index`, **`10`** reglas dinámicas y **`5`** consultas reproducibles DuckDB), **`26`** prefijos CURIE federados y sidecars de Planos 2 y 3 (`.odkn/{access,policy,drift}/`, `82` archivos: `27` access, `27` policy, `27` drift y `_run.json`).
   - Se publica íntegramente en `dashboard/dist/odkn/` durante el despliegue para que `x-odkn.base_uri` resuelva en vivo junto al explorador.
3. **Capa 3 — Explorador editorial cívico (`dashboard/`)**:
   - Aplicación estática **100% offline-first** construida con **Astro 5** (`5.18.2`, `output: 'static'`, `trailingSlash: 'always'`) y **Observable JS** (`@observablehq/{runtime,inspector,stdlib,plot,inputs}`, `d3`, `topojson-client`), con tipografía local (`@fontsource/source-serif-4` e `@fontsource/inter`), sin CDNs externos, sin servidores de mapas externos ni rastreadores.
   - Lee `data/` y la licencia de `odkn/index.md` en modo estrictamente de solo lectura mediante `dashboard/scripts/sync-data.mjs` hacia `dashboard/public/data/` (excluido de git), generando `998` entradas de búsqueda global y `14` descargas CSV offline.
   - Interfaz pública sobria en español (**5 vistas**: `Resumen` `/`, `Metas` `/metas/`, `Indicadores` `/indicadores/`, `Territorio` `/territorio/` y `Datos` `/datos/`), con títulos de una sola palabra y cero jerga técnica ODKN visible.
4. **Capa 4 — CI/CD, despliegue y refresco programado (`.github/workflows/`)**:
   - `ci.yml`: 5 gates duales estrictos ODKN/OKF, **185** pruebas Python (`pytest`), compilación Astro 5, verificación read-only de `odkn/` y `data/`, paridad de `dashboard/dist/odkn/` y pruebas Playwright en Chromium headless sobre las 5 rutas.
   - `deploy-pages.yml`: publicación estática en GitHub Pages (`actions/configure-pages@v5`, `upload-pages-artifact@v3`, `deploy-pages@v4`) con `SITE_URL` y `BASE_PATH` dinámicos y disparo automático tras `refresh-data.yml` mediante `workflow_run`.
   - `refresh-data.yml` (`Refrescar Datos Abiertos de La Paz`): actualización semanal (lunes 07:00 UTC / 03:00 hora de Bolivia) y manual (`timeout-minutes: 40`, ejecutando los 5 extractores incl. `catalogo` y `dataton` desde tarballs públicos de GitHub) con validación estricta ODKN previa al commit atómico sobre `data/` y `odkn/`.

---

## Inventario verificado de datos

Los conteos siguientes corresponden a la instantánea versionada **`2026-12-29T12:49:24Z`** registrada en `data/manifest.json` (`municipio_codigo: "020101"`, `Nuestra Señora de La Paz`, **`37` archivos / `9,946,246 B` (`9.49 MiB`)** bajo `data/`) y se actualizan automáticamente en cada ejecución exitosa de `refresh-data.yml`.

### Conjuntos normalizados (`data/normalized/`)

| ID | Archivo CSV | Filas | CSV (bytes) | Parquet (bytes) | Alcance | Tema |
|---|---|---:|---:|---:|---|---|
| `calidad_aire_estaciones` | `data/normalized/calidad_aire_estaciones.csv` | 3 | 545 | 4,308 | `estacion` | `ambiente` |
| `calidad_aire_mensual` | `data/normalized/calidad_aire_mensual.csv` | 133 | 8,542 | 4,213 | `estacion` | `ambiente` |
| `catalogo_sit_crosswalk` | `data/normalized/catalogo_sit_crosswalk.csv` | 57 | 7,677 | 6,619 | `catalogo` | `catalogo` |
| `catalogo_sit_indice` | `data/normalized/catalogo_sit_indice.csv` | 618 | 241,640 | 37,441 | `municipal` | `catalogo` |
| `catalogo_sit_observaciones` | `data/normalized/catalogo_sit_observaciones.csv` | 66,671 | 4,982,352 | 358,424 | `municipal` | `multisectorial` |
| `dataton_base_digital` | `data/normalized/dataton_base_digital.csv` | 374 | 108,459 | 11,074 | `municipal` | `digital` |
| `dataton_desafios_scorecard` | `data/normalized/dataton_desafios_scorecard.csv` | 5 | 1,920 | 10,709 | `municipal` | `metas` |
| `dataton_educacion_urbana` | `data/normalized/dataton_educacion_urbana.csv` | 435 | 52,794 | 23,512 | `municipal` | `educacion` |
| `dataton_metas_u4ssc` | `data/normalized/dataton_metas_u4ssc.csv` | 94 | 34,288 | 13,090 | `municipal` | `metas` |
| `federado_indicadores` | `data/normalized/federado_indicadores.csv` | 1,293 | 442,158 | 20,107 | `municipal` | `federado` |
| `fuentes_catalogo` | `data/normalized/fuentes_catalogo.csv` | 37 | 8,268 | 7,170 | `catalogo` | `catalogo` |
| `gamlp_catalogo` | `data/normalized/gamlp_catalogo.csv` | 60 | 29,260 | 12,971 | `municipal` | `catalogo` |
| `gamlp_observaciones` | `data/normalized/gamlp_observaciones.csv` | 16,999 | 3,171,949 | 88,406 | `municipal` | `multisectorial` |
| `territorio_distritos` | `data/normalized/territorio_distritos.csv` | 23 | 2,698 | 8,540 | `distrito_municipal` | `territorio` |
| `territorio_macrodistritos` | `data/normalized/territorio_macrodistritos.csv` | 9 | 1,157 | 7,546 | `macrodistrito` | `territorio` |
| **Total** | **15 conjuntos** | **86,811** | **9,093,707** | **614,130** | — | — |

### Catálogo unificado SIT + Anuario GAMLP (`618` cuadros, `83,670` observaciones consolidadas)

- **Deduplicación transparente (`catalogo_sit_crosswalk.csv`, `57` pares `1:1`)**:
  - `615` cuadros del índice SIT (`573` bundles encontrados) + `3` series exclusivas del Anuario = **`618` cuadros unificados** (**`510`** con datos locales, **`108`** solo índice con enlace externo al portal GAMLP).
  - Ganadores por cuadro: `solo_sit` (**558**), `sit` (**40**), `anuario` (**17**) y `solo_anuario` (**3**).
  - Capítulos del índice SIT: Capítulo 1 (`4`), Capítulo 2 (`61`), Capítulo 3 (`526`) y Capítulo 4 (`24`).
- **Observaciones normalizadas**: **`66,671`** filas SIT (`catalogo_sit_observaciones.csv`) + **`16,999`** filas del Anuario (`gamlp_observaciones.csv`, `1992–2025`, `59` series de `anr=4` y `1` serie de `anr=3`: `2.01.05.csv`). En el Anuario: `15,298` con valor numérico y `1,701` con valor nulo explícito (`n.d.`, `n.a.`, `n.r.` o vacías), distribuidas por territorio en `macrodistrito` (`8,701`), `distrito_catastral` (`2,520`), `distrito_municipal` (`2,144`), `municipal` (`2,056`), `departamental` (`952`), `estacion` (`570`) y `nacional` (`56`).

### Metas urbanas U4SSC (`D1–D4`) y educación urbana (`D5`)

- **`dataton_metas_u4ssc.csv` (`94` registros)**: **`91`** indicadores del estándar U4SSC (`D1–D4`) + **`3`** fichas municipales de educación (`D5`), evaluados también contra `gamlp_catalogo` y `catalogo_sit_indice` (3 coincidencias SIT promovidas de `brecha` a `fuente_candidata`: `D3-20` → cuadro `267`, `D4-34` → cuadro `161`, `D4-35` → cuadro `136`). Totales: **`25` `con_datos`**, **`14` `fuente_candidata`** y **`55` `brecha`**.
- **Escala de preparación verificable (`dataton_desafios_scorecard.csv`, `5` desafíos)**: el cálculo automático evalúa únicamente los niveles **`0–5`** (máximo actual **`4`**); los niveles **`6` y `7`** se reservan estrictamente a **revisión humana institucional**:

| Desafío | Tema | Total | Con datos | Candidata | Brecha | Nivel base → actual |
|---|---|---:|---:|---:|---:|---|
| `D1` | Digital | 8 | 3 | 3 | 2 | `1 → 3` (Depurado) |
| `D2` | Servicios | 12 | 1 | 1 | 10 | `1 → 1` (Identificado) |
| `D3` | Bienestar | 32 | 11 | 5 | 16 | `1 → 1` (Identificado) |
| `D4` | Sostenibilidad | 39 | 7 | 5 | 27 | `1 → 1` (Identificado) |
| `D5` | Educación | 3 | 3 | 0 | 0 | `1 → 2` (Documentado) |

- **`dataton_educacion_urbana.csv` (`435` registros, `0` PII)**: `430` unidades educativas activas (**`147,658`** estudiantes) reconciliadas por macrodistrito y `429` (**`147,430`** estudiantes) por distrito municipal (`5` cerradas o en límite), **`204`** coordenadas extraídas (`203` validadas geométricamente dentro de polígonos; `1` rechazada). Sus agregados alimentan 4 columnas D5 en `territorio_macrodistritos.csv` y `territorio_distritos.csv`.
- **`dataton_base_digital.csv` (`374` registros)**: telefonía fija (`210`), ciudadanía digital nacional (`342` operadores de origen), fibra óptica y kioscos (`0` directos `020101`, documentados como contexto) y `32` indicadores CPV 2012 de La Paz.

### Cartografía offline y monitoreo ambiental (`data/geo/`, `216,526 B` en WGS84 `EPSG:4326`)

- **`data/geo/macrodistritos.topojson` (`39,157 B`)**: **9** Macrodistritos (`7` urbanos: Cotahuma, Max Paredes, Periférica, San Antonio, Sur, Mallasa y Centro; `2` rurales: Hampaturi y Zongo). Superficie geodésica total **`303,119.95 ha`** (corrigiendo **Sur** `cod_macro=5` de `2,305.0 ha` a **`4,784.77 ha`**). Población proyectada GAMLP: `1,004,626` habitantes (frente al INE Censo 2024: **`757,431`** personas).
- **`data/geo/distritos.topojson` (`47,380 B`)**: **23** Distritos Municipales (`21` urbanos, `2` rurales; `302,839.13 ha` bajo límites 2016).
- **`data/geo/estaciones_aire.geojson` (`827 B`)**: **3** estaciones con **`24,471`** lecturas crudas de ICA (`2016-01-01` a `2026-06-26`), agregadas en **`133`** filas mensuales (`57` Buena, `72` Regular, `4` Mala): `Garaje Municipal` (Centro D1), `Hospital Los Pinos` (Sur D18) y `La Paz (SIARH)` (Sur D19).
- **`data/geo/infraestructura_lapaz.geojson` (`6,535 B`)**: **29** puntos cívicos verificados dentro de `020101` (**19** estaciones de Mi Teleférico y **10** oficinas de Atención y justicia — FELCV / Ministerio Público).
- **`data/geo/unidades_educativas.geojson` (`122,627 B`)**: **204** puntos de unidades educativas georreferenciadas (coordenadas redondeadas a 5 decimales, `0` PII), conmutables sobre `/territorio/`.

### Indicadores federados (`federado_indicadores.csv`) y fuentes auditadas (`fuentes_catalogo.csv`)

- **`federado_indicadores.csv`**: **`1,293`** filas (`1996–2026`; `1,191` previas + `102` Datatón) provenientes de **`24`** fuentes federadas en **`14`** temas (`Seguridad` 613, `Salud` 228, `Economía` 158, `Educación` 65, `Conectividad` 62, `Ambiente` 52, `Vivienda` 51, `Participación` 16, `Energía` 13, `Gestión` 10, `Demografía` 8, `Movilidad` 8, `Servicios` 7, `Territorio` 2).
- **Separación explícita de alcance territorial (`nivel_territorial`)**:
  - Municipal / sub-municipal (`020101`): **`787`** filas (`688` `municipal` + `99` `macrodistrito`, `60.9%`).
  - Contexto departamental explícito: **`463`** filas (`departamental`, `35.8%`).
  - Contexto nacional explícito: **`43`** filas (`nacional`, `3.3%`).
- **`fuentes_catalogo.csv`**: **`37`** fuentes auditadas (`32` previas + `catalogo-lapaz` + `4` `dataton-*`) bajo una política estricta de **cero datos inventados ni simulados**:
  - **`26`** fuentes con estado `ingestado`.
  - **`3`** fuentes con estado `contexto_departamental` (`ine-data-ipc`, `bo-comex`, `dataton-d1-base-digital`).
  - **`8`** fuentes con estado `solo_catalogo` (enlazadas externamente con motivo auditable).

---

## Calidad y reconciliación de datos (`data/processed/reconciliation_report.json`)

Toda anomalía upstream se corrige de forma determinista y auditable con **`0` descartes silenciosos**:

- **Deduplicación SIT ↔ Anuario**: `57` pares reconciliados en `cuadros-sit-a-anuario` (`17` ganadores `anuario`, `40` `sit`, `3` `solo_anuario`, `558` `solo_sit`), con trazabilidad de `82` etiquetas de año en dimensión, `50` tablas de directorio sin serie numérica, `22` subtotales filtrados, `17` multilistas omitidas y `42` cuadros sin bundle en el catálogo.
- **Recuperación `dab_id=5 → dab_id=168`** (`2.02.01.csv`, edición `4`): `84` filas reales de pobreza recuperadas, reemplazando el archivo duplicado defectuoso de `anr=2`.
- **Corrección geodésica de Macrodistrito Sur**: `2,305.0 ha → 4,784.77 ha` (`+2,479.77 ha`).
- **Reclasificación temática `dab_id=59`** (`3.01.01.02.08.csv`): reubicada de categoría `4` a categoría `9` (`Gestión de Residuos Sólidos`).
- **Consistencia macrodistrito–distrito en `dab_id=133`** (`3.02.02.02.06.csv`): `60` filas reparadas derivando el macrodistrito desde el distrito municipal.
- **Residuos territoriales `1:0` (`168` filas)**: `Otro` (`130`), `Varios` (`15`), `Varios Macrodistritos` (`13`) y `Sur - Mallasa` (`10`) preservados explícitamente.
- **Salvaguarda catastral**: `4` series (`2,520` filas, `42` zonas catastrales) aisladas como `distrito_catastral`, nunca cruzadas contra los `23` distritos municipales.
- **Escala Datatón y privacidad D5**: tope automático `<= 5` (`readiness_max_nivel=4`, `all_readiness_levels_le_5=true`), `0` hallazgos de PII en las 4 tablas Datatón (`pii_check.total_hits=0`), `18` reconciliaciones macro/distrito por geometría y validación estricta de `boolean` en Table Schema 2.0.
- **Normalización de código INE DPA (`20101 → 020101`)**: `58,089` registros federados completados con cero a la izquierda.

---

## Estructura del repositorio

```text
lapaz-datos/
├── .github/workflows/
│   ├── ci.yml                     # Validación dual ODKN, pytest, Astro build y Playwright
│   ├── deploy-pages.yml           # Publicación en GitHub Pages + copia de odkn/
│   └── refresh-data.yml           # Refresco semanal (5 extractores) + validación ODKN
├── pyproject.toml                 # Python >=3.12, odkn==0.5.0, duckdb, pyarrow, shapely
├── uv.lock
├── src/lapaz_datos/
│   ├── cli.py                     # Comandos `lapaz-datos refresh` y `lapaz-datos build-odkn`
│   ├── gamlp.py                   # Extractor secuencial y normalizador GAMLP (60 series)
│   ├── catalogo_sit.py            # Extractor y deduplicador SIT (618 cuadros, 57 crosswalk)
│   ├── dataton.py                 # Extractor U4SSC, Base Digital y Educación D5 (0 PII)
│   ├── geo.py                     # Cartografía oficial, TopoJSON, PIP y estaciones de aire
│   ├── federated.py               # Ingesta municipal 020101 y catálogo del ecosistema datos-bo
│   ├── pipeline.py                # Orquestador atómico, manifest.json y reconciliation_report.json
│   └── build_odkn.py              # Generador determinista del paquete ODKN v0.4 / OKF v0.3
├── data/
│   ├── manifest.json              # Índice SHA-256, tamaños y conteos de filas (15 conjuntos)
│   ├── geo/                       # 5 capas vectoriales offline (TopoJSON y GeoJSON)
│   ├── normalized/                # 15 conjuntos en CSV UTF-8 sin BOM (LF) + Parquet
│   └── processed/
│       └── reconciliation_report.json
├── odkn/                          # Paquete federado ODKN v0.4 / OKF v0.3 (219 archivos, 9.05 MiB)
│   ├── index.md
│   ├── log.md
│   ├── datasets/                  # 15 conjuntos (datapackage.yaml, ODCS, Table Schema, CSV)
│   ├── classifications/           # 7 clasificaciones canónicas (incl. desafios-u4ssc, capitulos-sit)
│   ├── crosswalks/                # 5 crosswalks XKOS (incl. cuadros-sit-a-anuario)
│   ├── variables/                 # 15 variables selectivas + índice `odkn schema-index`
│   ├── rules/                     # 10 reglas de calidad y reconciliación
│   ├── computations/              # 5 consultas reproducibles DuckDB
│   └── .odkn/{access,policy,drift}/
├── dashboard/                     # Explorador editorial Astro 5 + Observable JS (5 vistas offline)
│   ├── astro.config.mjs
│   ├── package.json
│   ├── playwright.config.mjs
│   ├── scripts/sync-data.mjs      # Sincronización read-only (20 slices catálogo, 14 CSV, 998 búsqueda)
│   ├── src/
│   │   ├── pages/                 # /, /metas/, /indicadores/, /territorio/, /datos/
│   │   └── ojs/                   # Módulos Observable JS reactivos
│   └── tests/editorial-explorer.spec.mjs
└── tests/
    ├── test_gamlp_etl.py
    ├── test_geo_and_federated.py
    ├── test_catalogo_sit.py
    ├── test_dataton.py
    └── test_odkn_bundle.py
```

---

## Desarrollo local, validación y pruebas

### Requisitos

- **Python `>=3.12`** y [`uv`](https://docs.astral.sh/uv/)
- **Node.js `22`** y `npm`

### Instalación

```bash
uv sync --frozen
npm --prefix dashboard ci
```

### Refresco de datos y reconstrucción del paquete ODKN

```bash
# Refrescar los 5 extractores upstream (gamlp, geo, federated, catalogo, dataton)
# manteniendo la instantánea vigente si algún portal falla
uv run lapaz-datos refresh --polite-delay 0.4 --keep-snapshot-on-error

# Refrescar únicamente el catálogo SIT o el bloque Datatón (acepta clon local opcional)
uv run lapaz-datos refresh --only catalogo --polite-delay 0.4 --keep-snapshot-on-error
uv run lapaz-datos refresh --only dataton --polite-delay 0.4 --keep-snapshot-on-error

# Regenerar odkn/ de forma determinista desde data/
uv run lapaz-datos build-odkn
```

También es posible pasar `--catalogo-repo <ruta>` o `--dataton-repo <ruta>` para ejecutar en modo local sin descargar los tarballs desde GitHub.

### Validación dual estricta ODKN v0.4 / OKF v0.3 (5 gates)

> **Nota sobre `odkn profile`**: ejecutar `odkn profile` directamente sobre un checkout git sobrescribe `odkn/.odkn/drift/_run.json`. Ejecútelo siempre sobre una copia temporal para mantener intacto el árbol de trabajo.

```bash
# Descargar y verificar por SHA-256 el validador OKF v0.3 fijado
curl -fsSL https://raw.githubusercontent.com/andres-chirinos/odkn/a63cb2eff6d21aaf8b63097cb68f103c9e1c7167/skills/okf-generate/scripts/validate.py -o /tmp/okf_validate.py
echo "7f92df7d6a2118a5b7e5c388aa97de48f6ad31b942abc9e2fc7d344830661f49  /tmp/okf_validate.py" | sha256sum -c -

# Gate 1 — Validador estricto OKF v0.3
uv run python /tmp/okf_validate.py --strict odkn

# Gate 2 — Validador estricto ODKN v0.4 + crosswalks (debe retornar [])
uv run odkn validate --strict --check-crosswalk --json odkn

# Gate 3 — Índice Contract-First de variables
uv run odkn schema-index --check odkn

# Gate 4 — Perfilado estricto offline sobre copia temporal
rm -rf /tmp/odkn_copy && cp -R odkn /tmp/odkn_copy
uv run odkn profile /tmp/odkn_copy --strict --json

# Gate 5 — Empaquetado y verificación offline del paquete ODKN
rm -f /tmp/lapaz-datos-odkn.tar.gz
uv run odkn pack odkn -o /tmp/lapaz-datos-odkn.tar.gz
uv run odkn verify --all --min-trust discovery /tmp/lapaz-datos-odkn.tar.gz
```

### Pruebas Python (`185` pruebas unitarias y de integración)

```bash
uv run pytest tests/ --ignore=tests/e2e -v
```

### Desarrollo, compilación estática y pruebas Playwright del explorador

```bash
# Servidor local de desarrollo (http://127.0.0.1:4321/lapaz-datos/)
npm --prefix dashboard run dev

# Compilación estática 100% offline con BASE_PATH de GitHub Pages
BASE_PATH=/lapaz-datos/ ASTRO_TELEMETRY_DISABLED=1 SITE_URL=https://andres-chirinos.github.io npm --prefix dashboard run build

# En entornos sin Chromium instalado, ejecutar una vez:
# npm --prefix dashboard exec -- playwright install --with-deps chromium

# Verificación Playwright en las 5 rutas (HTTP 200, 0 red externa, 0 jerga, 0 overflow en 1440x900 y 390x844)
BASE_PATH=/lapaz-datos/ PLAYWRIGHT_SKIP_BUILD=1 npm --prefix dashboard run test:e2e
```

---

## Automatización GitHub Actions y activación de GitHub Pages

| Workflow | Disparadores | Responsabilidad |
|---|---|---|
| `.github/workflows/ci.yml` | `pull_request`, `push` (`main`), `workflow_dispatch` | Ejecuta los 5 gates estrictos ODKN/OKF, 185 pruebas `pytest`, compilación Astro 5, verificación read-only de `odkn/` y `data/`, paridad de `dashboard/dist/odkn/` y pruebas Playwright sobre las 5 vistas. |
| `.github/workflows/deploy-pages.yml` | `push` (`main`), `workflow_run` (`Refrescar Datos Abiertos de La Paz`), `workflow_dispatch` | Compila el explorador offline usando `SITE_URL: ${{ steps.pages.outputs.origin }}` y `BASE_PATH: /${{ github.event.repository.name }}/`, copia `odkn/` íntegro en `dashboard/dist/odkn/` con `.nojekyll` y despliega en GitHub Pages (`actions/deploy-pages@v4`). |
| `.github/workflows/refresh-data.yml` | `schedule` (`0 7 * * 1`), `workflow_dispatch` | Refresca los 5 extractores upstream incl. `catalogo` y `dataton` (`--keep-snapshot-on-error`, `timeout-minutes: 40`), regenera `odkn/`, valida los 5 gates estrictos ODKN/OKF y publica cambios únicamente en `data/` y `odkn/` (disparando automáticamente `deploy-pages.yml` vía `workflow_run`). |

### Activación única de GitHub Pages

Tras fusionar el primer Pull Request en `main`, habilite GitHub Pages una sola vez en el repositorio:

1. Abra **Settings → Pages** en `andres-chirinos/lapaz-datos`.
2. En **Build and deployment → Source**, seleccione **GitHub Actions**.
3. Ejecute manualmente el workflow **Desplegar Explorador Editorial (GitHub Pages)** (o realice un nuevo push a `main`) para publicar tanto el explorador (`/lapaz-datos/`) como el paquete ODKN (`/lapaz-datos/odkn/`).

---

## Registro en `andres-chirinos/datos-bo/bundles.yaml`

Para federar este paquete dentro del catálogo nacional [`andres-chirinos/datos-bo`](https://github.com/andres-chirinos/datos-bo), incorpore la siguiente entrada bajo la clave `external:` de `bundles.yaml`:

```yaml
- id: lapaz-datos
  title: Datos Abiertos — Municipio de Nuestra Señora de La Paz (020101)
  repo: https://github.com/andres-chirinos/lapaz-datos.git
  sha: "<SHA-40-HEX-DEL-MERGE-EN-MAIN>"
  subpath: odkn
  status: active
  max_size_mb: 50
  attributions:
    - name: Gobierno Autónomo Municipal de La Paz (GAMLP)
      role: publisher
      uri: https://datos.lapaz.bo/
    - name: Andres Chirinos
      role: curator
      uri: https://github.com/andres-chirinos/lapaz-datos
  notes: Paquete federado ODKN v0.4 / OKF v0.3 del Municipio de Nuestra Señora de La Paz (020101) con 15 conjuntos normalizados (618 cuadros unificados SIT+Anuario, 94 metas U4SSC y educación urbana D5, cartografía de 9 Macrodistritos y 23 Distritos, 204 escuelas georreferenciadas, calidad del aire e indicadores federados de datos-bo).
  base_uri: https://andres-chirinos.github.io/lapaz-datos/odkn/
```

**Notas de integración con `datos-bo`**:

1. Antes de abrir o fusionar el PR en `andres-chirinos/datos-bo` con `status: active`, reemplace `"<SHA-40-HEX-DEL-MERGE-EN-MAIN>"` por el hash hexadecimal de 40 caracteres del commit en `main` (`git rev-parse origin/main`), requerido por `datos-bo/scripts/build_catalog.py`.
2. `base_uri` refleja exactamente `x-odkn.base_uri` en `odkn/index.md` (`https://andres-chirinos.github.io/lapaz-datos/odkn/`), el cual se publica en vivo junto al explorador en GitHub Pages.
3. De forma opcional, añada el topic de GitHub **`datos-bolivia`** en la configuración de `andres-chirinos/lapaz-datos` para habilitar el descubrimiento automático por el indexador mensual de `datos-bo`.

---

## Licencia, frontera de confianza y atribución institucional

- **Licencia y difusión**: paquete de conocimiento y documentación publicados bajo **CC-BY-4.0**, con nivel de difusión **`TLP:CLEAR`** (conforme a `odkn/index.md`).
- **Frontera de confianza**: todos los conceptos del paquete `odkn/` se publican bajo política gradual (`trust_policy: gradual`), `status: draft`, trazabilidad `generated:` sin verificaciones humanas fabricadas (`verified: []`), y sidecars `.odkn/policy/*.policy.json` con `authoritative: false` —los datos normalizados no sustituyen resoluciones oficiales ni fuentes primarias del Estado.
- **Atribución institucional**:
  - **Gobierno Autónomo Municipal de La Paz (GAMLP)** — Portal de Datos Abiertos, Catálogo SIT, Anuario Estadístico Municipal, Red MoniCA, DEDH (educación urbana) y capas cartográficas oficiales (`datos.lapaz.bo`, `sitservicios.lapaz.bo`).
  - **Instituto Nacional de Estadística (INE)** — División Político-Administrativa (`020101`), Censos 2012 y 2024, estadísticas de precios y comercio exterior.
  - **Ministerio de Salud y Deportes (SNIS)**, **Ministerio de Medio Ambiente y Agua (MMAyA / SIARH)**, **Ministerio Público**, **Órgano Judicial**, **Observatorio Boliviano de Seguridad Ciudadana y Lucha Contra las Drogas (OBSCD)**, **Autoridad de Supervisión del Sistema Financiero (ASFI)**, **Servicio Plurinacional de Registro de Comercio (SEPREC)**, **Agencia Nacional de Hidrocarburos (ANH)**, **AGETIC** (Ciudadanía Digital), **Mi Teleférico**, **SENAMHI**, **Órgano Electoral Plurinacional (OEP)** y contribuidores de [`andres-chirinos/datos-abiertos-lapaz`](https://github.com/andres-chirinos/datos-abiertos-lapaz), [`andres-chirinos/catalogo-lapaz`](https://github.com/andres-chirinos/catalogo-lapaz), [`andres-chirinos/dataton-lapaz-2026-punto-cero`](https://github.com/andres-chirinos/dataton-lapaz-2026-punto-cero) y [`andres-chirinos/datos-bo`](https://github.com/andres-chirinos/datos-bo).
