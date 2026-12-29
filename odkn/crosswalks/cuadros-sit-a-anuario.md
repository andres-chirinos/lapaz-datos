---
type: Crosswalk
title: Correspondencia XKOS de Cuadros del Portal SIT GAMLP al Anuario Estadístico
description: Tabla de correspondencia XKOS que empareja 57 cuadros del Portal Estadístico SIT (cdr_id) con sus cuadros homólogos del Anuario Estadístico Municipal (codigo_tabla).
resource: /crosswalks/cuadros-sit-a-anuario.csv
tags:
- crosswalk
- xkos
- sit
- gamlp
- deduplicacion
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-crosswalk
  resource: /crosswalks/cuadros-sit-a-anuario.csv
  title: Tabla CSV XKOS (57 filas)
- id: dp-crosswalks
  resource: /crosswalks/datapackage.yaml
  title: Data Package Frictionless v2 de correspondencias XKOS
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  metadata:
  - standard: datapackage/2.0
    path: /crosswalks/datapackage.yaml
    sha256: ebec1836a758e46ffe913fca9609d835ed428f82e8c6c4697e1d7b082b2e4826
  contracts:
  - standard: tableschema/2.0
    path: /crosswalks/cuadros-sit-a-anuario.schema.json
    sha256: 8d0dbaacef62f4687c5c2ba87cdecd18bbc755ee7566aada8d6b83a96c9f5e52
    format: csv
  distributions:
  - path: /crosswalks/cuadros-sit-a-anuario.csv
    sha256: 9b6b0582239b65239c26c632b592cb08f96b7fe90a0f3e3d3f72e701ff6ba294
    format: csv
    media_type: text/csv
    byte_size: 4288
  lineage:
  - relation: prov:used
    path: /classifications/capitulos-sit.md
  - relation: prov:used
    path: /datasets/gamlp-anuario-catalogo.md
  - relation: prov:used
    path: /datasets/catalogo-sit-indice.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: skos:related
    path: /rules/deduplicacion-sit-anuario.md
  - predicate: skos:related
    path: /datasets/catalogo-sit-crosswalk.md
---

# Correspondencia XKOS de Cuadros del Portal SIT GAMLP al Anuario Estadístico

Empareja los **57 cuadros equivalentes** entre el Portal Estadístico SIT (`cdr_id`) y el Anuario Estadístico Municipal (`codigo_tabla`): `57` correspondencias `1:1` y `0` `N:1` (emparejados por `dab_id=51` y `titulo_normalizado=6`). Tras aplicar [Regla de Deduplicación SIT vs Anuario](../rules/deduplicacion-sit-anuario.md), gana `sit` en **40** cuadros y `anuario` en **17** cuadros. El detalle completo de cobertura comparada y motivos se publica en [Emparejamiento SIT vs Anuario](../datasets/catalogo-sit-crosswalk.md).[^csv-crosswalk]

El contrato tabular XKOS (`source_code`, `target_code`, `valid_from`, `valid_to`, `cardinality`, `weight`, `rule_ref`) se declara en `crosswalks/datapackage.yaml` y `cuadros-sit-a-anuario.schema.json`.[^dp-crosswalks]

[^csv-crosswalk]: Tabla de correspondencia XKOS (`crosswalks/cuadros-sit-a-anuario.csv`, `57` filas).
[^dp-crosswalks]: Descriptor Frictionless v2 (`crosswalks/datapackage.yaml`).
