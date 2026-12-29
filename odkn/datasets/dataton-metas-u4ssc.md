---
type: Dataset
title: Matriz de Metas U4SSC y Fichas Educativas del Datatón Punto Cero
description: Seguimiento normalizado de 94 metas U4SSC (D1–D4) y fichas educativas (D5) cruzadas contra el Anuario GAMLP y el Catálogo SIT con tope automático de preparación 0..5.
resource: /datasets/dataton_metas_u4ssc.csv
tags:
- dataset
- dataton
- u4ssc
- metas
- gobernanza
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/dataton_metas_u4ssc.csv
  title: Instantánea CSV normalizada (94 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/dataton-metas-u4ssc.odcs.yaml
  title: Contrato ODCS v3.2.0 de dataton-metas-u4ssc
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '2026-01-01'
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
    path: /datasets/dataton-metas-u4ssc.schema.json
    sha256: e326055d6b68269d091e2ca42e87b7febe8d0a947ca6753de5ce30391fc7b90e
    format: csv
  - standard: odcs/3.2
    path: /datasets/dataton-metas-u4ssc.odcs.yaml
    sha256: cb1317614829078ac6d65f68e5c2b9f3792b86cbc25efd904702518ac1719208
  distributions:
  - path: /datasets/dataton_metas_u4ssc.csv
    sha256: d428d2c87bc7b47f491f2156724f8643e60f87303e7fbc2456d65f6e0bf02ea6
    format: csv
    media_type: text/csv
    byte_size: 34288
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/dataton_metas_u4ssc.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    ref: dataton-lapaz:README.md
  - relation: prov:used
    path: /datasets/gamlp-anuario-catalogo.md
  - relation: prov:used
    path: /datasets/catalogo-sit-indice.md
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

# Matriz de Metas U4SSC y Fichas Educativas del Datatón Punto Cero

Evalúa las **94 metas** del Datatón Urbano Punto Cero (`con_datos=25`, `fuente_candidata=14`, `brecha=55`) cruzando tanto `gamlp_catalogo` como `catalogo_sit_indice`. Todos los niveles automáticos respetan el tope `nivel_actual <= 5` con `revision_humana_pendiente=True`.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `dataton-metas-u4ssc.schema.json` y `dataton-metas-u4ssc.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Scorecard de Desafíos D1–D5](dataton-desafios-scorecard.md)
- [Clasificación de Desafíos U4SSC](../classifications/desafios-u4ssc.md)
- [Regla de Escala de Preparación Datatón](../rules/escala-preparacion-dataton.md)
- [Computación de Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md)
- [Variable Estado de Cobertura U4SSC](../variables/estado-cobertura-u4ssc.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/dataton_metas_u4ssc.csv`, `94` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/dataton-metas-u4ssc.odcs.yaml`).
