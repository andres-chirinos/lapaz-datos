---
type: Classification
title: Clasificación de Capítulos Editoriales del Portal Estadístico SIT GAMLP
description: Lista controlada de los 4 capítulos (1 a 4) que organizan los cuadros del Portal Estadístico SIT del GAMLP (catalogo-lapaz).
resource: /classifications/capitulos-sit.csv
tags:
- classification
- sit
- capitulos
- gamlp
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-clasificacion
  resource: /classifications/capitulos-sit.csv
  title: Tabla CSV de clasificación (4 códigos)
- id: dp-clasificaciones
  resource: /classifications/datapackage.yaml
  title: Data Package Frictionless v2 de clasificaciones
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  metadata:
  - standard: datapackage/2.0
    path: /classifications/datapackage.yaml
    sha256: a4410581b1e44ee33583763a96ac9a1faadcb9eb7e5f8775946790a894dde0a6
  contracts:
  - standard: tableschema/2.0
    path: /classifications/capitulos-sit.schema.json
    sha256: 677b5e93206d4175cc0c74a175f9d505b7263a42877b050c09fa9a1ca0829180
    format: csv
  distributions:
  - path: /classifications/capitulos-sit.csv
    sha256: 5d0540dcffe8acb5790cdd356ca16b3e3792b7a682a56b12c5d28fd42d035244
    format: csv
    media_type: text/csv
    byte_size: 426
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/catalogo-sit-indice.md
  - relation: prov:used
    ref: catalogo-lapaz:index
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: skos:related
    path: /crosswalks/cuadros-sit-a-anuario.md
---

# Clasificación de Capítulos Editoriales del Portal Estadístico SIT GAMLP

Codifica los **4 capítulos editoriales** del Portal Estadístico SIT del GAMLP (`1` Aspectos Generales, `2` Información General, `3` Grandes Cifras y `4` Anexos), diferenciándolos de las 9 categorías temáticas del Anuario Estadístico ([Categorías Temáticas](categorias-tematicas.md)).[^csv-clasificacion]

El esquema de columnas (`code`, `label`, `valid_from`, `valid_to`) se declara en `classifications/datapackage.yaml` y `capitulos-sit.schema.json` (ver [Variables](../variables/index.md)).[^dp-clasificaciones]

[^csv-clasificacion]: Tabla CSV controlada (`classifications/capitulos-sit.csv`, `4` códigos).
[^dp-clasificaciones]: Descriptor Frictionless v2 (`classifications/datapackage.yaml`).
