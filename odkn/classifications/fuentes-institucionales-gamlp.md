---
type: Classification
title: Clasificación de Fuentes Institucionales del Anuario Estadístico GAMLP
description: Lista controlada de las 16 entidades institucionales canónicas (dependencias GAMLP, INE y UDAPE) productoras de las 60 series del Anuario Estadístico Municipal.
resource: /classifications/fuentes-institucionales-gamlp.csv
tags:
- classification
- fuentes
- instituciones
- gamlp
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-clasificacion
  resource: /classifications/fuentes-institucionales-gamlp.csv
  title: Tabla CSV de clasificación (16 códigos)
- id: dp-clasificaciones
  resource: /classifications/datapackage.yaml
  title: Data Package Frictionless v2 de clasificaciones
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  metadata:
  - standard: datapackage/2.0
    path: /classifications/datapackage.yaml
    sha256: e1669123ba36f5867eeeec61b4e90078bfa980610a56c74ac9fa7c2c4ebecb9e
  contracts:
  - standard: tableschema/2.0
    path: /classifications/fuentes-institucionales-gamlp.schema.json
    sha256: a26e45b8f0b6fe88b9596a163e5adda9d59c8a8c339236aca5226d6c75f7b574
    format: csv
  distributions:
  - path: /classifications/fuentes-institucionales-gamlp.csv
    sha256: d16b483f5d8119475204ecd48c9b0f36f5b95f01ecf36481e34e1cb8a7aba28e
    format: csv
    media_type: text/csv
    byte_size: 2622
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/gamlp-anuario-catalogo.md
  - relation: prov:used
    ref: gamlp-anuario:classifications/fuentes-institucionales
  relations:
  - predicate: skos:exactMatch
    ref: gamlp-anuario:classifications/fuentes-institucionales
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Clasificación de Fuentes Institucionales del Anuario Estadístico GAMLP

Define las **16 entidades institucionales canónicas** productoras del Anuario Estadístico GAMLP. Las cadenas textuales brutas y las combinaciones de coautoría unidas con `+` en `gamlp_catalogo.csv` se descomponen formalmente mediante [Normalización de Fuentes GAMLP](../crosswalks/fuentes-gamlp-normalizacion.md).[^csv-clasificacion]

El esquema de columnas (`code`, `label`, `valid_from`, `valid_to`) se declara en `classifications/datapackage.yaml` y `fuentes-institucionales-gamlp.schema.json` (ver [Variables](../variables/index.md)).[^dp-clasificaciones]

[^csv-clasificacion]: Tabla CSV controlada (`classifications/fuentes-institucionales-gamlp.csv`, `16` códigos).
[^dp-clasificaciones]: Descriptor Frictionless v2 (`classifications/datapackage.yaml`).
