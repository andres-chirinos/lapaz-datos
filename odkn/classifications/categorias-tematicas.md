---
type: Classification
title: Clasificación de Categorías Temáticas del Anuario Estadístico GAMLP
description: Lista controlada de las 9 categorías temáticas canónicas (1 a 9) que estructuran las 60 series del Anuario Estadístico Municipal del GAMLP.
resource: /classifications/categorias-tematicas.csv
tags:
- classification
- categorias
- gamlp
- anuario-estadistico
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-clasificacion
  resource: /classifications/categorias-tematicas.csv
  title: Tabla CSV de clasificación (9 códigos)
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
    path: /classifications/categorias-tematicas.schema.json
    sha256: 6d1f1641f34f496d80b9b0414fdd34c5b50f1c45ef5a7bab2e516bcb7ac63c85
    format: csv
  distributions:
  - path: /classifications/categorias-tematicas.csv
    sha256: d8ecf155cf1092372d4a12562f621836a0f519937affbfc1de77513335c16a9a
    format: csv
    media_type: text/csv
    byte_size: 1017
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/gamlp-anuario-catalogo.md
  - relation: prov:used
    ref: gamlp-anuario:classifications/categorias-tematicas
  relations:
  - predicate: skos:exactMatch
    ref: gamlp-anuario:classifications/categorias-tematicas
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Clasificación de Categorías Temáticas del Anuario Estadístico GAMLP

Estandariza las **9 categorías temáticas** del Anuario Estadístico Municipal de La Paz en correspondencia exacta con `datos-abiertos-lapaz`, incorporando la asignación corregida de `dab_id=59`/`160` en la categoría 9 (*Gestión de Residuos Sólidos*, ver [Regla de Reclasificación](../rules/reclasificacion-dab59.md)).[^csv-clasificacion]

El esquema de columnas (`code`, `label`, `valid_from`, `valid_to`) se declara en `classifications/datapackage.yaml` y `categorias-tematicas.schema.json` (ver [Variables](../variables/index.md)).[^dp-clasificaciones]

[^csv-clasificacion]: Tabla CSV controlada (`classifications/categorias-tematicas.csv`, `9` códigos).
[^dp-clasificaciones]: Descriptor Frictionless v2 (`classifications/datapackage.yaml`).
