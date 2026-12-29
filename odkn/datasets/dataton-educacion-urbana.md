---
type: Dataset
title: Unidades Educativas de La Paz — Desafío D5 (BD EDU DAT)
description: Directorio normalizado de 435 establecimientos educativos de La Paz (infraestructura 2024 y relevamiento UE) con geocodificación validada, jerarquía reconciliada y cero PII.
resource: /datasets/dataton_educacion_urbana.csv
tags:
- dataset
- dataton
- educacion
- d5
- geoespacial
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/dataton_educacion_urbana.csv
  title: Instantánea CSV normalizada (435 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/dataton-educacion-urbana.odcs.yaml
  title: Contrato ODCS v3.2.0 de dataton-educacion-urbana
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '2024-01-01'
      end: '2024-12-31'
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
    path: /datasets/dataton-educacion-urbana.schema.json
    sha256: 01923b7da291eecace6e7741279bd5067c55ef831e377eca36f189b610317892
    format: csv
  - standard: odcs/3.2
    path: /datasets/dataton-educacion-urbana.odcs.yaml
    sha256: c1dfad97908b99e4cc42d08f2b193acb30ffe03a673d0c2fe014616ebfe322c5
  distributions:
  - path: /datasets/dataton_educacion_urbana.csv
    sha256: 6da274d66d3214ea6b5dc34b38fbe76cff054b1a84b3d80f3ca0b529afc4991e
    format: csv
    media_type: text/csv
    byte_size: 52794
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/dataton_educacion_urbana.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/geo/unidades_educativas.geojson
    format: geojson
    media_type: application/geo+json
  lineage:
  - relation: prov:wasDerivedFrom
    ref: dataton-lapaz:README.md
  - relation: prov:used
    path: /datasets/territorio-distritos.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: skos:related
    path: /classifications/desafios-u4ssc.md
  - predicate: skos:related
    path: /classifications/macrodistritos-lapaz.md
  - predicate: skos:related
    path: /classifications/distritos-municipales-lapaz.md
---

# Unidades Educativas de La Paz — Desafío D5 (BD EDU DAT)

Fusiona `infraestructuras_2024` y `relevamiento_ue` en **435 establecimientos** con `0` hallazgos PII, **203** ubicaciones estrictamente dentro de polígonos oficiales TopoJSON (`geo_validado=True`) y **18** discrepancias Macrodistrito→Distrito reconciliadas. La capa puntual segura se publica como distribución remota GeoJSON (`EPSG:4326`).[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `dataton-educacion-urbana.schema.json` y `dataton-educacion-urbana.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Regla de Privacidad y Reconciliación D5](../rules/privacidad-educacion-d5.md)
- [Variable Código SIE](../variables/codigo-sie.md)
- [Territorio Macrodistritos](territorio-macrodistritos.md)
- [Territorio Distritos Municipales](territorio-distritos.md)
- [Scorecard de Desafíos D1–D5](dataton-desafios-scorecard.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/dataton_educacion_urbana.csv`, `435` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/dataton-educacion-urbana.odcs.yaml`).
