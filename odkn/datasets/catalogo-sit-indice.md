---
type: Dataset
title: Índice Normalizado del Catálogo Estadístico SIT GAMLP
description: Inventario canónico de 618 cuadros del Portal Estadístico SIT GAMLP conciliado contra el Anuario Estadístico Municipal con banderas de calidad y deduplicación.
resource: /datasets/catalogo_sit_indice.csv
tags:
- dataset
- catalogo
- sit
- gamlp
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/catalogo_sit_indice.csv
  title: Instantánea CSV normalizada (618 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/catalogo-sit-indice.odcs.yaml
  title: Contrato ODCS v3.2.0 de catalogo-sit-indice
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '1992-01-01'
      end: '2034-12-31'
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
    path: /datasets/catalogo-sit-indice.schema.json
    sha256: c20bea09542b55323f8e473585633d27145ac3632bc4a46cf04ce59935984d8f
    format: csv
  - standard: odcs/3.2
    path: /datasets/catalogo-sit-indice.odcs.yaml
    sha256: 9c5564c673c728add59434f71cabdbad62d68cd19fdf54bd1a7474117ca2b382
  distributions:
  - path: /datasets/catalogo_sit_indice.csv
    sha256: a409c22f0abbacc785ea28f16fa2c682eaf3812e322bd70ad28c4ef4ce0775df
    format: csv
    media_type: text/csv
    byte_size: 241640
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/catalogo_sit_indice.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    ref: catalogo-lapaz:index
  - relation: prov:wasDerivedFrom
    ref: gamlp-anuario:datasets/catalogo-anuario-estadistico
  - relation: prov:wasDerivedFrom
    path: /datasets/gamlp-anuario-catalogo.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: skos:related
    path: /classifications/capitulos-sit.md
  - predicate: skos:related
    path: /crosswalks/cuadros-sit-a-anuario.md
---

# Índice Normalizado del Catálogo Estadístico SIT GAMLP

Consolida **618 cuadros** (`solo_sit=558`, `sit=40`, `anuario=17`, `solo_anuario=3`), identificando **94** cuadros con medidas no aditivas (`es_tasa_no_aditiva=True`) y exponiendo la trazabilidad de calidad y capítulo editorial del portal SIT.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `catalogo-sit-indice.schema.json` y `catalogo-sit-indice.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Observaciones del Catálogo SIT](catalogo-sit-observaciones.md)
- [Emparejamiento SIT vs Anuario](catalogo-sit-crosswalk.md)
- [Clasificación de Capítulos SIT](../classifications/capitulos-sit.md)
- [Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md)
- [Regla de Deduplicación SIT vs Anuario](../rules/deduplicacion-sit-anuario.md)
- [Variable `cdr_id`](../variables/cdr-id.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/catalogo_sit_indice.csv`, `618` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/catalogo-sit-indice.odcs.yaml`).
