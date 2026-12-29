---
type: Dataset
title: Base Digital, Conectividad y Censos 2012 del Datatón Urbano Punto Cero
description: Series normalizadas (374 filas) de conectividad TIC, ciudadanía digital y CPV 2012 del Datatón La Paz Punto Cero con separación territorial estricta.
resource: /datasets/dataton_base_digital.csv
tags:
- dataset
- dataton
- digital
- conectividad
- cpv-2012
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/dataton_base_digital.csv
  title: Instantánea CSV normalizada (374 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/dataton-base-digital.odcs.yaml
  title: Contrato ODCS v3.2.0 de dataton-base-digital
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '1996-01-01'
      end: '2021-12-31'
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
    path: /datasets/dataton-base-digital.schema.json
    sha256: bc4a944c5a911ceb624d7a814a3c25df87603e1039aecb0753848208f1237184
    format: csv
  - standard: odcs/3.2
    path: /datasets/dataton-base-digital.odcs.yaml
    sha256: be8364fb3a16d231a1d4edd12f7c69e299981514026c26f2100a4a8859f814b7
  distributions:
  - path: /datasets/dataton_base_digital.csv
    sha256: 79d1421f424ef3f68b584e631631dd7bb3e2412c58c199076ea0d96cc8746e23
    format: csv
    media_type: text/csv
    byte_size: 108459
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/dataton_base_digital.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    ref: dataton-lapaz:README.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: skos:related
    path: /classifications/desafios-u4ssc.md
  - predicate: skos:related
    path: /datasets/dataton-metas-u4ssc.md
---

# Base Digital, Conectividad y Censos 2012 del Datatón Urbano Punto Cero

Integra **374 observaciones** separadas explícitamente por ámbito territorial (`nacional=135`, `departamental=207`, `municipal=32`), explicitando que los registros D1 crudos no presentan desagregación municipal `020101`.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `dataton-base-digital.schema.json` y `dataton-base-digital.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Metas U4SSC del Datatón](dataton-metas-u4ssc.md)
- [Scorecard de Desafíos D1–D5](dataton-desafios-scorecard.md)
- [Clasificación de Desafíos U4SSC](../classifications/desafios-u4ssc.md)
- [Computación de Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/dataton_base_digital.csv`, `374` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/dataton-base-digital.odcs.yaml`).
