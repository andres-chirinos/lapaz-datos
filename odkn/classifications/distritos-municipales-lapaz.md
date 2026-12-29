---
type: Classification
title: Clasificación Oficial de Distritos Municipales de La Paz (Ley 166/2016)
description: Lista controlada de los 23 Distritos Municipales oficiales de Nuestra Señora de La Paz conforme a la Ley Municipal Autonómica 166/2016 y sit:distritos2016.
resource: /classifications/distritos-municipales-lapaz.csv
tags:
- classification
- territorio
- distritos
- ley-166-2016
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-clasificacion
  resource: /classifications/distritos-municipales-lapaz.csv
  title: Tabla CSV de clasificación (23 códigos)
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
    path: /classifications/distritos-municipales-lapaz.schema.json
    sha256: 137caf490d89017fcd19a29cb1e4914c17d9c59fe1e375af71a5ead9a8816ae4
    format: csv
  distributions:
  - path: /classifications/distritos-municipales-lapaz.csv
    sha256: 469ce49216db5f036a95afc7b94ca936ca964fc5c148302382bf813e72f7c23c
    format: csv
    media_type: text/csv
    byte_size: 2956
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/territorio-distritos.md
  - relation: prov:used
    ref: geodatos:lapaz_sit/
  relations:
  - predicate: skos:broader
    path: /classifications/macrodistritos-lapaz.md
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Clasificación Oficial de Distritos Municipales de La Paz (Ley 166/2016)

Codifica los **23 Distritos Municipales** oficiales vigentes bajo la Ley Municipal Autonómica 166/2016 (`1..23`). Excluye estrictamente los 42 distritos catastrales regulados en [Regla de Distritos Catastrales](../rules/regla-distritos-catastrales.md).[^csv-clasificacion]

El esquema de columnas (`code`, `label`, `valid_from`, `valid_to`) se declara en `classifications/datapackage.yaml` y `distritos-municipales-lapaz.schema.json` (ver [Variables](../variables/index.md)).[^dp-clasificaciones]

[^csv-clasificacion]: Tabla CSV controlada (`classifications/distritos-municipales-lapaz.csv`, `23` códigos).
[^dp-clasificaciones]: Descriptor Frictionless v2 (`classifications/datapackage.yaml`).
