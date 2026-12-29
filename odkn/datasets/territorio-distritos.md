---
type: Dataset
title: Indicadores y Superficie Geodésica de los 23 Distritos Municipales de La Paz
description: Resumen territorial de los 23 Distritos Municipales vigentes (Ley Municipal Autonómica 166/2016) con superficie geodésica WGS84, pertenencia macrodistrital e indicadores federados.
resource: /datasets/territorio_distritos.csv
tags:
- dataset
- territorio
- distritos
- ley-166-2016
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/territorio_distritos.csv
  title: Instantánea CSV normalizada (23 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/territorio-distritos.odcs.yaml
  title: Contrato ODCS v3.2.0 de territorio-distritos
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '2016-01-01'
      end: '2026-12-31'
      accrual_periodicity: P1Y
    spatial_bbox:
    - -68.261104
    - -16.608977
    - -67.623439
    - -15.496734
  metadata:
  - standard: datapackage/2.0
    path: /datasets/datapackage.yaml
    sha256: 80049d89aaf947b89b8c2f6cd1a65130d7c177766400e470c52059457afcefea
  contracts:
  - standard: tableschema/2.0
    path: /datasets/territorio-distritos.schema.json
    sha256: cd04eecc7bb1b600af4743098206499b9d8ccd126df5056f73d291896da1f4c9
    format: csv
  - standard: odcs/3.2
    path: /datasets/territorio-distritos.odcs.yaml
    sha256: a5ce232da614e64bd9af5b8bfe8504b6aa53799e0d97008d2bf99e3d1733da32
  distributions:
  - path: /datasets/territorio_distritos.csv
    sha256: 4caca866618740da505568497fd8f1be95534ea7f9985c98a5f0350d0f21856f
    format: csv
    media_type: text/csv
    byte_size: 2698
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/territorio_distritos.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/geo/distritos.topojson
    format: topojson
    media_type: application/topo+json
  lineage:
  - relation: prov:wasDerivedFrom
    ref: geodatos:lapaz_sit/
  - relation: prov:wasDerivedFrom
    path: /datasets/territorio-macrodistritos.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: dct:conformsTo
    path: /classifications/distritos-municipales-lapaz.md
  - predicate: skos:broader
    path: /classifications/macrodistritos-lapaz.md
---

# Indicadores y Superficie Geodésica de los 23 Distritos Municipales de La Paz

Documenta los **23 Distritos Municipales** oficiales (`sit:distritos2016`, Ley 166/2016), su relación jerárquica con los 9 Macrodistritos y Subalcaldías, su superficie geodésica real en hectáreas y los conteos espaciales federados, incluyendo agregados educativos D5 (429 UEs activas, 147.430 estudiantes 2024, porcentaje con internet y laboratorio). No debe confundirse con los distritos catastrales de 42 zonas registrados en las series catastrales del GAMLP.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `territorio-distritos.schema.json` y `territorio-distritos.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Territorio Macrodistritos](territorio-macrodistritos.md)
- [Clasificación de Distritos Municipales](../classifications/distritos-municipales-lapaz.md)
- [Crosswalk Distritos a Macrodistritos](../crosswalks/distritos-a-macrodistritos.md)
- [Regla de Distritos Catastrales](../rules/regla-distritos-catastrales.md)
- [Computación de Auditoría Territorial](../computations/auditoria-territorial-superficie.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/territorio_distritos.csv`, `23` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/territorio-distritos.odcs.yaml`).
