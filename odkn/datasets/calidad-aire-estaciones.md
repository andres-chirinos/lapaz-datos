---
type: Dataset
title: Estaciones Verificadas de Monitoreo de Calidad del Aire en La Paz
description: Directorio georreferenciado de las 3 estaciones verificadas de monitoreo del Índice de Calidad del Aire (ICA) en el Municipio de Nuestra Señora de La Paz.
resource: /datasets/calidad_aire_estaciones.csv
tags:
- dataset
- ambiente
- calidad-aire
- estaciones
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/calidad_aire_estaciones.csv
  title: Instantánea CSV normalizada (3 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/calidad-aire-estaciones.odcs.yaml
  title: Contrato ODCS v3.2.0 de calidad-aire-estaciones
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  coverage:
    temporal:
      start: '2016-01-01'
      end: '2026-06-26'
      accrual_periodicity: P1M
    spatial_bbox:
    - -68.133686
    - -16.544536
    - -68.018835
    - -16.497798
  metadata:
  - standard: datapackage/2.0
    path: /datasets/datapackage.yaml
    sha256: 19f91aaea11ed65cc95f5407b821adf3a497dfff5c21b3582ea693c8eefa23d8
  contracts:
  - standard: tableschema/2.0
    path: /datasets/calidad-aire-estaciones.schema.json
    sha256: 92286ab13943f7e4f8d9ebbee74a9b347a1d1a8dc33021b5606953ad4c3212af
    format: csv
  - standard: odcs/3.2
    path: /datasets/calidad-aire-estaciones.odcs.yaml
    sha256: 6824916447de26fcc03c2aeeed07e10cc790ca92d2de85693cee6648d35e71ff
  distributions:
  - path: /datasets/calidad_aire_estaciones.csv
    sha256: afcd5ff224eccddc8ea1281a5d57bacd095fde604da81c3e52e4e5934943a15b
    format: csv
    media_type: text/csv
    byte_size: 545
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/calidad_aire_estaciones.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/geo/estaciones_aire.geojson
    format: geojson
    media_type: application/geo+json
  lineage:
  - relation: prov:wasDerivedFrom
    ref: datos-bo:air-quality
  - relation: prov:used
    path: /datasets/territorio-distritos.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: skos:related
    path: /classifications/macrodistritos-lapaz.md
---

# Estaciones Verificadas de Monitoreo de Calidad del Aire en La Paz

Registra las **3 estaciones verificadas** de monitoreo ambiental en La Paz derivadas de 24.471 observaciones reales de ICA (GAMLP Garaje Municipal, GAMLP Hospital Los Pinos y SIARH Zona Sur). Documenta coordenadas WGS84, adscripción territorial a Macrodistrito y Distrito (incluyendo el ajuste documentado de 228,7 m de la estación SIARH al Distrito 19), cobertura temporal y estadísticas resumen de ICA.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `calidad-aire-estaciones.schema.json` y `calidad-aire-estaciones.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Serie Mensual de Calidad del Aire](calidad-aire-mensual.md)
- [Regla de Residuos Territoriales](../rules/residuos-territoriales.md)
- [Computación de Perfil de Calidad del Aire](../computations/perfil-calidad-aire-estaciones.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/calidad_aire_estaciones.csv`, `3` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/calidad-aire-estaciones.odcs.yaml`).
