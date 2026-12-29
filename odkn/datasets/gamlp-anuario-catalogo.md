---
type: Dataset
title: Catálogo Normalizado del Anuario Estadístico Municipal de La Paz
description: Inventario canónico de las 60 series estadísticas del Anuario Estadístico Municipal del GAMLP resueltas a la edición más reciente (anr 4→3→2) con trazabilidad completa.
resource: /datasets/gamlp_catalogo.csv
tags:
- dataset
- catalogo
- gamlp
- anuario-estadistico
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/gamlp_catalogo.csv
  title: Instantánea CSV normalizada (60 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/gamlp-anuario-catalogo.odcs.yaml
  title: Contrato ODCS v3.2.0 de gamlp-anuario-catalogo
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '1992-01-01'
      end: '2025-12-31'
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
    path: /datasets/gamlp-anuario-catalogo.schema.json
    sha256: 36a41ade7ccb88df8e016aeb751b5cd9c0f06dc6a38532a8266a55a48198d1d3
    format: csv
  - standard: odcs/3.2
    path: /datasets/gamlp-anuario-catalogo.odcs.yaml
    sha256: 77deeeb7f3e0378f05e9169ae0d1ec394dfb760acadd18b8d2d9270ff367d824
  distributions:
  - path: /datasets/gamlp_catalogo.csv
    sha256: bce458f72cfcdb4ff3a7a5e01be515590ddd4e549e8e9e85684200e7446f4783
    format: csv
    media_type: text/csv
    byte_size: 29260
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/gamlp_catalogo.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    ref: gamlp-anuario:datasets/catalogo-anuario-estadistico
  - relation: prov:wasDerivedFrom
    ref: gamlp-anuario:datasets/series-anuario-estadistico
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: dcat:theme
    path: /classifications/categorias-tematicas.md
  - predicate: skos:related
    path: /classifications/fuentes-institucionales-gamlp.md
---

# Catálogo Normalizado del Anuario Estadístico Municipal de La Paz

Consolida los metadatos normalizados de las **60 series canónicas** del Anuario Estadístico Municipal del GAMLP, preservando la correspondencia histórica con `datos-abiertos-lapaz` (`anr=2`, `dab_id` 2..61) e incorporando la resolución prioritaria de las ediciones más recientes (`anr=4` y respaldo `anr=3`), la recuperación de `2.02.01.csv` (`dab_id=5`→`168`) y la reclasificación explícita de `dab_id=59` hacia Gestión de Residuos Sólidos.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `gamlp-anuario-catalogo.schema.json` y `gamlp-anuario-catalogo.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Observaciones del Anuario GAMLP](gamlp-anuario-observaciones.md)
- [Clasificación de Categorías Temáticas](../classifications/categorias-tematicas.md)
- [Clasificación de Fuentes Institucionales GAMLP](../classifications/fuentes-institucionales-gamlp.md)
- [Crosswalk de Normalización de Fuentes](../crosswalks/fuentes-gamlp-normalizacion.md)
- [Regla de Normalización GAMLP](../rules/normalizacion-gamlp.md)
- [Regla de Reclasificación dab_id=59](../rules/reclasificacion-dab59.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/gamlp_catalogo.csv`, `60` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/gamlp-anuario-catalogo.odcs.yaml`).
