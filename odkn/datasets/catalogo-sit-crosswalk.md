---
type: Dataset
title: Tabla de Emparejamiento y Deduplicación SIT vs Anuario Estadístico GAMLP
description: Registro auditable de 57 pares equivalentes entre cuadros del Portal Estadístico SIT GAMLP y series del Anuario Estadístico Municipal con cobertura comparada y ganador.
resource: /datasets/catalogo_sit_crosswalk.csv
tags:
- dataset
- crosswalk
- deduplicacion
- sit
- gamlp
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/catalogo_sit_crosswalk.csv
  title: Instantánea CSV normalizada (57 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/catalogo-sit-crosswalk.odcs.yaml
  title: Contrato ODCS v3.2.0 de catalogo-sit-crosswalk
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '1992-01-01'
      end: '2025-12-31'
      accrual_periodicity: P1M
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
    path: /datasets/catalogo-sit-crosswalk.schema.json
    sha256: 5a0c364388f5a0dd9d86077992cab323b45c0fd4910a8ad21f862fd27ceab5c0
    format: csv
  - standard: odcs/3.2
    path: /datasets/catalogo-sit-crosswalk.odcs.yaml
    sha256: 815bb7702a04970e5ce6b8613280402c8c95529c46802f2611b04f8dc7535f43
  distributions:
  - path: /datasets/catalogo_sit_crosswalk.csv
    sha256: 26b8f955c2d2805c065a89a8c8d43926bf1ce90e2987a7484fd2b38c019d20f1
    format: csv
    media_type: text/csv
    byte_size: 7677
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/catalogo_sit_crosswalk.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/catalogo-sit-indice.md
  - relation: prov:wasDerivedFrom
    path: /datasets/gamlp-anuario-catalogo.md
  - relation: prov:wasDerivedFrom
    ref: catalogo-lapaz:index
  - relation: prov:wasDerivedFrom
    ref: gamlp-anuario:datasets/catalogo-anuario-estadistico
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: skos:related
    path: /crosswalks/cuadros-sit-a-anuario.md
  - predicate: skos:related
    path: /rules/deduplicacion-sit-anuario.md
---

# Tabla de Emparejamiento y Deduplicación SIT vs Anuario Estadístico GAMLP

Documenta los **57 pares equivalentes** entre el Catálogo SIT y el Anuario Estadístico (`dab_id=51`, `titulo_normalizado=6`), con ganadores `sit=40` y `anuario=17`. La tabla formal XKOS reside en [Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md).[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `catalogo-sit-crosswalk.schema.json` y `catalogo-sit-crosswalk.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Crosswalk XKOS Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md)
- [Regla de Deduplicación SIT vs Anuario](../rules/deduplicacion-sit-anuario.md)
- [Índice del Catálogo SIT](catalogo-sit-indice.md)
- [Catálogo del Anuario GAMLP](gamlp-anuario-catalogo.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/catalogo_sit_crosswalk.csv`, `57` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/catalogo-sit-crosswalk.odcs.yaml`).
