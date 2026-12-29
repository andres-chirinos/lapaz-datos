---
type: Dataset
title: Scorecard de Preparación de Datos por Desafío D1–D5 (Datatón Punto Cero)
description: Tablero resumen de los 5 desafíos del Datatón Urbano Punto Cero con conteos de cobertura, 8 dimensiones de calidad antes/después y tope automático de nivel 0..5.
resource: /datasets/dataton_desafios_scorecard.csv
tags:
- dataset
- dataton
- u4ssc
- scorecard
- calidad-datos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/dataton_desafios_scorecard.csv
  title: Instantánea CSV normalizada (5 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/dataton-desafios-scorecard.odcs.yaml
  title: Contrato ODCS v3.2.0 de dataton-desafios-scorecard
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '2026-10-26'
      end: '2026-12-31'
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
    path: /datasets/dataton-desafios-scorecard.schema.json
    sha256: 7acb968c9a8a4674eaa42e59f9438414446343df8e1a3b0992388a2d2bce1e55
    format: csv
  - standard: odcs/3.2
    path: /datasets/dataton-desafios-scorecard.odcs.yaml
    sha256: 925467693a6c15ec7786c5c7f7757f100e286e4436d426d818e995820cfc8bd7
  distributions:
  - path: /datasets/dataton_desafios_scorecard.csv
    sha256: c2b8f45d01cb3cbfe636a4cccbffc3b842a7f3ded37e1e993d0a03e28452f28d
    format: csv
    media_type: text/csv
    byte_size: 1920
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/dataton_desafios_scorecard.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/dataton-metas-u4ssc.md
  - relation: prov:wasDerivedFrom
    ref: dataton-lapaz:README.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: dct:conformsTo
    path: /classifications/desafios-u4ssc.md
  - predicate: skos:related
    path: /rules/escala-preparacion-dataton.md
---

# Scorecard de Preparación de Datos por Desafío D1–D5 (Datatón Punto Cero)

Resume el avance verificable de los **5 desafíos** (`D1..D5`) en ocho dimensiones de calidad (nivel máximo automático actual `3 <= 5`; los niveles `6..7` exigen revisión institucional humana).[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `dataton-desafios-scorecard.schema.json` y `dataton-desafios-scorecard.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Metas U4SSC del Datatón](dataton-metas-u4ssc.md)
- [Clasificación de Desafíos U4SSC](../classifications/desafios-u4ssc.md)
- [Regla de Escala de Preparación Datatón](../rules/escala-preparacion-dataton.md)
- [Computación de Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md)
- [Variable Nivel de Preparación Datatón](../variables/nivel-preparacion-dataton.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/dataton_desafios_scorecard.csv`, `5` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/dataton-desafios-scorecard.odcs.yaml`).
