---
type: Dataset
title: Observaciones Normalizadas del Catálogo Estadístico SIT GAMLP
description: Tabla larga normalizada con 66.671 observaciones numéricas del Portal Estadístico SIT del GAMLP tras deduplicación estricta frente al Anuario Estadístico Municipal.
resource: /datasets/catalogo_sit_observaciones.csv
tags:
- dataset
- observaciones
- sit
- gamlp
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/catalogo_sit_observaciones.csv
  title: Instantánea CSV normalizada (66671 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/catalogo-sit-observaciones.odcs.yaml
  title: Contrato ODCS v3.2.0 de catalogo-sit-observaciones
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
    path: /datasets/catalogo-sit-observaciones.schema.json
    sha256: 9b1274ae83b90bacb4102eca7988162902db42febdacbab8a153c6140fc4458c
    format: csv
  - standard: odcs/3.2
    path: /datasets/catalogo-sit-observaciones.odcs.yaml
    sha256: dd1b2bc8f8f7caeffac57d0715ab84093cb01cea5acca140567556fad4ca7726
  distributions:
  - path: /datasets/catalogo_sit_observaciones.csv
    sha256: b8dbca95b79cc77d84c208c096555ff10e92d9467f3ec8f49eea4f6e9e0a7b02
    format: csv
    media_type: text/csv
    byte_size: 4982352
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/catalogo_sit_observaciones.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/catalogo-sit-indice.md
  - relation: prov:wasDerivedFrom
    ref: catalogo-lapaz:index
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: skos:related
    path: /classifications/capitulos-sit.md
  - predicate: skos:related
    path: /classifications/macrodistritos-lapaz.md
  - predicate: skos:related
    path: /classifications/distritos-municipales-lapaz.md
---

# Observaciones Normalizadas del Catálogo Estadístico SIT GAMLP

Contiene **66.671 observaciones** normalizadas en formato largo (`tidy`) extraídas de `catalogo-lapaz`, unibles al índice por `cdr_id`. Incluye los cuadros exclusivos de SIT (`solo_sit`) y las **40** actualizaciones limpias donde SIT supera al Anuario (`codigo_tabla` poblado), sin duplicar observaciones.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `catalogo-sit-observaciones.schema.json` y `catalogo-sit-observaciones.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Índice del Catálogo SIT](catalogo-sit-indice.md)
- [Emparejamiento SIT vs Anuario](catalogo-sit-crosswalk.md)
- [Observaciones del Anuario GAMLP](gamlp-anuario-observaciones.md)
- [Regla de Deduplicación SIT vs Anuario](../rules/deduplicacion-sit-anuario.md)
- [Variable `cdr_id`](../variables/cdr-id.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/catalogo_sit_observaciones.csv`, `66671` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/catalogo-sit-observaciones.odcs.yaml`).
