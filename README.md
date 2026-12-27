# La Paz Datos (`lapaz-datos`)

Repositorio abierto de datos municipales, paquete de conocimiento federado **ODKN v0.4 / OKF v0.3** y explorador editorial cívico para el **Municipio de Nuestra Señora de La Paz** (código INE DPA `020101`, Wikidata [`Q1491`](https://www.wikidata.org/wiki/Q1491)).

Integra las **60 series canónicas** del Anuario Estadístico Municipal del Gobierno Autónomo Municipal de La Paz (GAMLP) —en continuidad con [`andres-chirinos/datos-abiertos-lapaz`](https://github.com/andres-chirinos/datos-abiertos-lapaz)— junto con cartografía vectorial oficial offline, monitoreo de calidad del aire e indicadores municipales federados del ecosistema [`andres-chirinos/datos-bo`](https://github.com/andres-chirinos/datos-bo).

- **Explorador editorial (GitHub Pages)**: <https://andres-chirinos.github.io/lapaz-datos/>
- **Paquete federado ODKN (`base_uri` canónico)**: <https://andres-chirinos.github.io/lapaz-datos/odkn/>
- **Repositorio fuente GAMLP**: <https://github.com/andres-chirinos/datos-abiertos-lapaz>
- **Catálogo federado nacional**: <https://github.com/andres-chirinos/datos-bo>

---

## Arquitectura en cuatro capas

El proyecto mantiene una separación estricta entre la ingesta de datos, la capa semántica técnica ODKN y la interfaz pública editorial:

1. **Capa 1 — Ingesta, normalización y reconciliación (`src/lapaz_datos/`, `data/`)**:
   - Pipeline secuencial en Python 3.12+ (`uv`) con pausas corteses (`--polite-delay 0.4`) y tolerancia a fallos (`--keep-snapshot-on-error`).
   - Resuelve las 60 series del Anuario Estadístico Municipal del GAMLP en su edición más reciente (`dab_anr_id` `4 → 3 → 2`), ingesta fuentes municipales `020101` del ecosistema `datos-bo` y descarga geometrías vectoriales oficiales en `EPSG:4326`.
   - Versiona instantáneas compactas en CSV UTF-8 sin BOM (LF, RFC-4180) con espejo Parquet en `data/normalized/`, capas vectoriales simplificadas en `data/geo/`, manifiesto SHA-256 en `data/manifest.json` y bitácora determinista de auditoría en `data/processed/reconciliation_report.json`.
2. **Capa 2 — Paquete federado ODKN v0.4 / OKF v0.3 (`odkn/`)**:
   - Paquete autodescriptivo (`143` archivos, `3.69 MiB`) generado de forma determinista por `lapaz-datos build-odkn` (`src/lapaz_datos/build_odkn.py`).
   - Incluye contratos de Plano 0 (`3` `datapackage.yaml`, `8` `*.odcs.yaml` v3.2 en `datasets/`, `17` `*.schema.json` Table Schema 2.0 —`8` en `datasets/`, `5` en `classifications/` y `4` en `crosswalks/`— y CSV vendoreados idénticos por SHA-256), grafo semántico de Plano 1 (`38` conceptos: `8` conjuntos de datos, `5` clasificaciones, `4` crosswalks XKOS, `10` variables selectivas con `odkn schema-index`, `7` reglas y `4` consultas reproducibles DuckDB), `24` prefijos CURIE federados y sidecars de Planos 2 y 3 (`.odkn/{access,policy,drift}/`, `52` archivos).
   - Se publica íntegramente en `dashboard/dist/odkn/` durante el despliegue para que `x-odkn.base_uri` resuelva en vivo junto al explorador.
3. **Capa 3 — Explorador editorial cívico (`dashboard/`)**:
   - Aplicación estática **100% offline-first** construida con **Astro 5** (`5.18.2`, `output: 'static'`, `trailingSlash: 'always'`) y **Observable JS** (`@observablehq/{runtime,inspector,stdlib,plot,inputs}`, `d3`, `topojson-client`), con tipografía local (`@fontsource/source-serif-4` e `@fontsource/inter`), sin CDNs externos, sin servidores de mapas externos ni rastreadores.
   - Lee `data/` y la licencia de `odkn/index.md` en modo estrictamente de solo lectura mediante `dashboard/scripts/sync-data.mjs` hacia `dashboard/public/data/` (excluido de git).
   - Interfaz pública sobria en español (4 vistas: `Resumen` `/`, `Indicadores` `/indicadores/`, `Territorio` `/territorio/` y `Datos` `/datos/`), con títulos de una sola palabra y cero jerga técnica ODKN visible.
4. **Capa 4 — CI/CD, despliegue y refresco programado (`.github/workflows/`)**:
   - `ci.yml`: 5 gates duales estrictos ODKN/OKF, 66 pruebas Python (`pytest`), compilación Astro 5, verificación read-only de `odkn/` y `data/`, paridad de `dashboard/dist/odkn/` y pruebas Playwright en Chromium headless.
   - `deploy-pages.yml`: publicación estática en GitHub Pages (`actions/configure-pages@v5`, `upload-pages-artifact@v3`, `deploy-pages@v4`) con `SITE_URL` y `BASE_PATH` dinámicos y disparo automático tras `refresh-data.yml` mediante `workflow_run`.
   - `refresh-data.yml` (`Refrescar Datos Abiertos de La Paz`): actualización semanal (lunes 07:00 UTC / 03:00 hora de Bolivia) y manual con validación estricta ODKN previa al commit atómico sobre `data/` y `odkn/`.

---

## Inventario verificado de datos

Los conteos siguientes corresponden a la instantánea versionada **`2026-12-27T03:49:49Z`** registrada en `data/manifest.json` (`municipio_codigo: "020101"`, `Nuestra Señora de La Paz`) y se actualizan automáticamente en cada ejecución exitosa de `refresh-data.yml`.

### Conjuntos normalizados (`data/normalized/`)

| ID | Archivo CSV | Filas | CSV (bytes) | Parquet (bytes) | Alcance | Tema |
|---|---|---:|---:|---:|---|---|
| `gamlp_catalogo` | `data/normalized/gamlp_catalogo.csv` | 60 | 29,260 | 12,971 | `municipal` | `catalogo` |
| `gamlp_observaciones` | `data/normalized/gamlp_observaciones.csv` | 16,999 | 3,171,949 | 88,406 | `municipal` | `multisectorial` |
| `territorio_macrodistritos` | `data/normalized/territorio_macrodistritos.csv` | 9 | 919 | 6,024 | `macrodistrito` | `territorio` |
| `territorio_distritos` | `data/normalized/territorio_distritos.csv` | 23 | 2,214 | 6,858 | `distrito_municipal` | `territorio` |
| `calidad_aire_estaciones` | `data/normalized/calidad_aire_estaciones.csv` | 3 | 545 | 4,308 | `estacion` | `ambiente` |
| `calidad_aire_mensual` | `data/normalized/calidad_aire_mensual.csv` | 133 | 8,542 | 4,213 | `estacion` | `ambiente` |
| `federado_indicadores` | `data/normalized/federado_indicadores.csv` | 1,192 | 409,685 | 18,622 | `municipal` | `federado` |
| `fuentes_catalogo` | `data/normalized/fuentes_catalogo.csv` | 32 | 6,934 | 6,708 | `catalogo` | `catalogo` |
| **Total** | **8 conjuntos** | **18,451** | **3,630,048** | **148,110** | — | — |

### Anuario Estadístico Municipal del GAMLP (`60` series, `1992–2025`)

- **Resolución de edición (`dab_anr_id`)**: **59** series resueltas desde la edición `4` (más reciente) y **1** serie desde la edición `3` (`2.01.05.csv`, `dab_id=108`, ausente en `anr=4`), preservando en todos los casos la procedencia `dab_id_ref_anr2` de `andres-chirinos/datos-abiertos-lapaz`.
- **Observaciones normalizadas**: **16,999** filas tidy (a partir de `16,783` filas crudas, `0` descartes silenciosos): `15,298` con valor numérico y `1,701` con valor nulo explícito (`n.d.`, `n.a.`, `n.r.` o celdas vacías). Por estado anual: `16,898` observadas, `82` proyectadas y `19` provisionales.
- **Desglose territorial en observaciones**: `macrodistrito` (`8,701`), `distrito_catastral` (`2,520`), `distrito_municipal` (`2,144`), `municipal` (`2,056`), `departamental` (`952`), `estacion` (`570`) y `nacional` (`56`).
- **Distribución por categoría temática (9 categorías)**:

| # | Categoría temática | Series |
|---:|---|---:|
| 1 | Población, Pobreza y Economía | 11 |
| 2 | Salud, Nutrición y Deportes | 3 |
| 3 | Educación y Alimentación Escolar | 4 |
| 4 | Catastro y Administración Territorial | 8 |
| 5 | Infraestructura, Vialidad y Espacio Público | 8 |
| 6 | Seguridad Ciudadana y Alumbrado Público | 9 |
| 7 | Culturas y Turismo | 6 |
| 8 | Calidad del Aire y Monitoreo Ambiental | 4 |
| 9 | Gestión de Residuos Sólidos | 7 |

### Cartografía offline y monitoreo ambiental (`data/geo/`, `93,899 B` en WGS84 `EPSG:4326`)

- **`data/geo/macrodistritos.topojson` (`39,157 B`)**: **9** Macrodistritos (`7` urbanos: Cotahuma, Max Paredes, Periférica, San Antonio, Sur, Mallasa y Centro; `2` rurales: Hampaturi y Zongo). Superficie geodésica total de **`303,119.95 ha`**, corrigiendo el atributo de **Sur** (`cod_macro=5`) de `2,305.0 ha` a **`4,784.77 ha`** (`+2,479.77 ha`). Población proyectada GAMLP agregada por macrodistrito: `1,004,626` habitantes (frente a la población censada oficial INE Censo 2024: **`757,431`** personas).
- **`data/geo/distritos.topojson` (`47,380 B`)**: **23** Distritos Municipales (`21` urbanos, `2` rurales; superficie geodésica total `302,839.13 ha` bajo límites 2016).
- **`data/geo/estaciones_aire.geojson` (`827 B`)**: **3** estaciones de monitoreo de calidad del aire con **`24,471`** lecturas crudas de ICA (`2016-01-01` a `2026-06-26`), agregadas en **`133`** filas mensuales (`57` Buena, `72` Regular, `4` Mala):
  - `Garaje Municipal` (Red MoniCA — GAMLP, Centro D1): `12,747` lecturas (`2025-07-29` a `2026-06-26`, ICA promedio `41.97`, último `97.37`).
  - `Hospital Los Pinos` (Red MoniCA — GAMLP, Sur D18): `8,901` lecturas (`2025-06-13` a `2026-06-26`, ICA promedio `57.96`, último `80.00`).
  - `La Paz (SIARH)` (SIARH — MMAyA, Sur D19): `2,823` lecturas (`2016-01-01` a `2025-12-29`, ICA promedio `60.40`, último `22.00`).
- **`data/geo/infraestructura_lapaz.geojson` (`6,535 B`)**: **29** puntos cívicos verificados dentro de `020101` — **19** estaciones de Mi Teleférico (contención geométrica estricta `covers`, excluyendo estaciones de El Alto) y **10** oficinas geolocalizadas de Atención y justicia (FELCV / Ministerio Público).

### Indicadores federados (`federado_indicadores.csv`) y transparencia de fuentes (`fuentes_catalogo.csv`)

- **`federado_indicadores.csv`**: **`1,192`** filas (`2001–2026`) provenientes de **`21`** fuentes federadas ingestadas en **`14`** temas (`Seguridad` 613, `Salud` 228, `Economía` 158, `Ambiente` 52, `Vivienda` 52, `Educación` 20, `Participación` 16, `Energía` 13, `Gestión` 10, `Demografía` 8, `Movilidad` 8, `Servicios` 7, `Conectividad` 5, `Territorio` 2).
- **Separación explícita de alcance territorial (`nivel_territorial`)**:
  - Municipal / sub-municipal (`020101`): **`743`** filas (`678` `municipal` + `65` `macrodistrito`, `62.3%`).
  - Contexto departamental explícito: **`440`** filas (`departamental`, `36.9%`).
  - Contexto nacional explícito: **`9`** filas (`nacional`, `0.8%`).
- **`fuentes_catalogo.csv`**: **`32`** fuentes auditadas del ecosistema `datos-bo`, GAMLP y repositorios hermanos bajo una política estricta de **cero datos inventados ni simulados**:
  - **`22`** fuentes con estado `ingestado` (GAMLP, cartografía oficial, calidad del aire y 19 fuentes federadas municipales).
  - **`2`** fuentes con estado `contexto_departamental` (`ine-data-ipc`, `bo-comex`).
  - **`8`** fuentes con estado `solo_catalogo` (enlazadas externamente con motivo auditable y soporte de refresco en CI): `presupuesto-abierto` (timeout del portal estatal), `air-quality-lapaz-live` (servicios restringidos externamente; cubierto vía instantánea pública `hackathon-lapaz`), `indicadores-inflacion` (origen 404; cubierto parcialmente por `ine-data-ipc`), `anh-dispatch-reports`, `monitorbolivia` y `p2p-bob-exchange` (descarga restringida por credenciales), `geoserver-lapaz` (sin archivos versionados; geometrías ingeridas vía WFS/`geodatos`) y `geobolivia-geoserver` (catálogo nacional de metadatos).

---

## Calidad y reconciliación de datos (`data/processed/reconciliation_report.json`)

Toda anomalía upstream se corrige de forma determinista y auditable con **`0` descartes silenciosos**:

### Reparaciones aplicadas en la instantánea vigente (`2026-12-27T03:49:49Z`)

- **Recuperación `dab_id=5 → dab_id=168`** (`2.02.01.csv`, edición `4`): `84` filas reales de pobreza recuperadas, reemplazando el archivo duplicado defectuoso de `anr=2`.
- **Corrección geodésica de Macrodistrito Sur**: `2,305.0 ha → 4,784.77 ha` (`+2,479.77 ha`; el atributo original solo reflejaba Calacoto D18 mientras el polígono cubre D18+D19+D21).
- **Reclasificación temática `dab_id=59`** (`3.01.01.02.08.csv`, `dab_id=160` en `anr=4`): reubicada de categoría `4` a categoría `9` (`Gestión de Residuos Sólidos`).
- **Consistencia macrodistrito–distrito en `dab_id=133`** (`3.02.02.02.06.csv`): `60` filas reparadas derivando el macrodistrito canónicamente desde el distrito municipal.
- **Preservación de residuos territoriales `1:0` (`168` filas)**: `Otro` (`130`), `Varios` (`15`), `Varios Macrodistritos` (`13`) y `Sur - Mallasa` (`10`) se preservan íntegramente con trazabilidad en crosswalks sin descartes silenciosos.
- **Salvaguarda catastral**: `4` series (`3.03.01.01.01.csv`, `3.03.01.01.02.csv`, `3.03.01.01.03.csv`, `3.03.01.01.06.csv`; `2,520` filas; **`42`** zonas catastrales) se etiquetan como `distrito_catastral` y nunca se cruzan contra los `23` distritos municipales.
- **Normalización de código INE DPA (`20101 → 020101`)**: **`58,089`** registros federados completados con cero a la izquierda (`elecciones-bolivia`: `39,520`; `bo-mortalidad`: `12,429`; `cartera-creditos`: `6,140`).
- **Encabezados, tipografías y valores nulos**: `3` overrides de unidad/encabezado (`%`, `m²`, `µgO3/m³`), `1` corrección de título (`2010-20224(p) → 2010-2024 (p)`), `15` correcciones de texto (`Macrodsitrito → Macrodistrito`) y `1,701` tokens faltantes (`<empty>`, `n.a.`, `n.d.`, `n.r.`) normalizados explícitamente a `null`.

### Guardias defensivas del ETL (activas para ediciones previas, `0` disparos en `anr=4`)

- **Deduplicación de subtotales (`dab_id=53` / `3.04.03.02.14.csv`)**: regla defensiva activa para filas de subtotal duplicadas en `anr=2`; `0` duplicados detectados en la edición `anr=4` actual.
- **Decodificación segura a nivel de bytes (`utf-8-sig → cp1252`)**: en la instantánea actual los 60 CSV resolvieron como `59` UTF-8, `1` UTF-8 BOM y `0` CP1252.
- **Reparación de tipografías en años (`dab_id=61` y anotaciones `p`/`pry`)**: implementada y cubierta por pruebas unitarias; `0` erratas de año registradas en `anr=4`.

---

## Estructura del repositorio

```text
lapaz-datos/
├── .github/workflows/
│   ├── ci.yml                     # Validación dual ODKN, pytest, Astro build y Playwright
│   ├── deploy-pages.yml           # Publicación en GitHub Pages + copia de odkn/
│   └── refresh-data.yml           # Refresco semanal + reconstrucción y validación ODKN
├── pyproject.toml                 # Python >=3.12, odkn==0.5.0, duckdb, pyarrow, shapely
├── uv.lock
├── src/lapaz_datos/
│   ├── cli.py                     # Comandos `lapaz-datos refresh` y `lapaz-datos build-odkn`
│   ├── gamlp.py                   # Extractor secuencial y normalizador GAMLP (60 series)
│   ├── geo.py                     # Cartografía oficial, TopoJSON, PIP y estaciones de aire
│   ├── federated.py               # Ingesta municipal 020101 y catálogo del ecosistema datos-bo
│   ├── pipeline.py                # Orquestador atómico, manifest.json y reconciliation_report.json
│   └── build_odkn.py              # Generador determinista del paquete ODKN v0.4 / OKF v0.3
├── data/
│   ├── manifest.json              # Índice SHA-256, tamaños y conteos de filas
│   ├── geo/                       # Capas vectoriales offline (TopoJSON y GeoJSON)
│   ├── normalized/                # 8 conjuntos en CSV UTF-8 sin BOM (LF) + Parquet
│   └── processed/
│       └── reconciliation_report.json
├── odkn/                          # Paquete federado ODKN v0.4 / OKF v0.3 (143 archivos)
│   ├── index.md
│   ├── log.md
│   ├── datasets/                  # 8 conjuntos (datapackage.yaml, ODCS, Table Schema, CSV)
│   ├── classifications/           # 5 clasificaciones canónicas
│   ├── crosswalks/                # 4 crosswalks XKOS
│   ├── variables/                 # 10 variables selectivas + índice `odkn schema-index`
│   ├── rules/                     # 7 reglas de calidad y reconciliación
│   ├── computations/              # 4 consultas reproducibles DuckDB
│   └── .odkn/{access,policy,drift}/
├── dashboard/                     # Explorador editorial Astro 5 + Observable JS (100% offline)
│   ├── astro.config.mjs
│   ├── package.json
│   ├── playwright.config.mjs
│   ├── scripts/sync-data.mjs      # Sincronización estrictamente read-only hacia public/data/
│   ├── src/
│   └── tests/editorial-explorer.spec.mjs
└── tests/
    ├── test_gamlp_etl.py
    ├── test_geo_and_federated.py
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
# Refrescar fuentes upstream manteniendo la instantánea vigente si algún portal falla
uv run lapaz-datos refresh --polite-delay 0.4 --keep-snapshot-on-error

# Regenerar odkn/ de forma determinista desde data/
uv run lapaz-datos build-odkn
```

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

### Pruebas Python (`66` pruebas unitarias y de integración)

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

# Verificación Playwright (HTTP 200, 0 red externa, 0 jerga ODKN, 0 overflow en 1440x900 y 390x844)
BASE_PATH=/lapaz-datos/ PLAYWRIGHT_SKIP_BUILD=1 npm --prefix dashboard run test:e2e
```

---

## Automatización GitHub Actions y activación de GitHub Pages

| Workflow | Disparadores | Responsabilidad |
|---|---|---|
| `.github/workflows/ci.yml` | `pull_request`, `push` (`main`), `workflow_dispatch` | Ejecuta los 5 gates estrictos ODKN/OKF, 66 pruebas `pytest`, compilación Astro 5, verificación read-only de `odkn/` y `data/`, paridad de `dashboard/dist/odkn/` y pruebas Playwright. |
| `.github/workflows/deploy-pages.yml` | `push` (`main`), `workflow_run` (`Refrescar Datos Abiertos de La Paz`), `workflow_dispatch` | Compila el explorador offline usando `SITE_URL: ${{ steps.pages.outputs.origin }}` y `BASE_PATH: /${{ github.event.repository.name }}/`, copia `odkn/` íntegro en `dashboard/dist/odkn/` con `.nojekyll` y despliega en GitHub Pages (`actions/deploy-pages@v4`). |
| `.github/workflows/refresh-data.yml` | `schedule` (`0 7 * * 1`), `workflow_dispatch` | Refresca las fuentes upstream (`--keep-snapshot-on-error`), regenera `odkn/`, valida los 5 gates estrictos ODKN/OKF y publica cambios únicamente en `data/` y `odkn/` (disparando automáticamente `deploy-pages.yml` vía `workflow_run`). |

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
  notes: Paquete federado ODKN v0.4 / OKF v0.3 del Municipio de Nuestra Señora de La Paz (020101) con las 60 series normalizadas del Anuario Estadístico Municipal del GAMLP, cartografía oficial de 9 Macrodistritos y 23 Distritos, monitoreo de calidad del aire e indicadores municipales federados de datos-bo.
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
  - **Gobierno Autónomo Municipal de La Paz (GAMLP)** — Portal de Datos Abiertos, Anuario Estadístico Municipal, Red MoniCA y capas cartográficas oficiales (`datos.lapaz.bo`, `sitservicios.lapaz.bo`).
  - **Instituto Nacional de Estadística (INE)** — División Político-Administrativa (`020101`), Censo 2024, estadísticas de precios y comercio exterior.
  - **Ministerio de Salud y Deportes (SNIS)**, **Ministerio de Medio Ambiente y Agua (MMAyA / SIARH)**, **Ministerio Público**, **Órgano Judicial**, **Observatorio Boliviano de Seguridad Ciudadana y Lucha Contra las Drogas (OBSCD)**, **Autoridad de Supervisión del Sistema Financiero (ASFI)**, **Servicio Plurinacional de Registro de Comercio (SEPREC)**, **Agencia Nacional de Hidrocarburos (ANH)**, **Mi Teleférico**, **SENAMHI**, **Órgano Electoral Plurinacional (OEP)** y contribuidores de [`andres-chirinos/datos-abiertos-lapaz`](https://github.com/andres-chirinos/datos-abiertos-lapaz) y [`andres-chirinos/datos-bo`](https://github.com/andres-chirinos/datos-bo).
