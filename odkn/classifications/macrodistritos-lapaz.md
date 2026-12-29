---
type: Classification
title: Clasificación Oficial de Macrodistritos de Nuestra Señora de La Paz
description: Lista controlada de los 9 Macrodistritos oficiales (7 urbanos y 2 rurales) del Municipio de Nuestra Señora de La Paz alineada con lapaz:macrodistritos_2020.
resource: /classifications/macrodistritos-lapaz.csv
tags:
- classification
- territorio
- macrodistritos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-clasificacion
  resource: /classifications/macrodistritos-lapaz.csv
  title: Tabla CSV de clasificación (9 códigos)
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
    path: /classifications/macrodistritos-lapaz.schema.json
    sha256: 0026e70589ee70595071ef771aa4f61078c62d1ec13b727e1010030f928f4ab7
    format: csv
  distributions:
  - path: /classifications/macrodistritos-lapaz.csv
    sha256: 399601d4e21d7e923492a4013eb9f4c46a95cfde3887c8b4231dd6ccb9a766fd
    format: csv
    media_type: text/csv
    byte_size: 984
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/territorio-macrodistritos.md
  - relation: prov:used
    ref: geodatos:lapaz_sit/
  relations:
  - predicate: skos:broader
    ref: ine-dpa:municipios
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Clasificación Oficial de Macrodistritos de Nuestra Señora de La Paz

Define la lista controlada oficial de los **9 Macrodistritos** del Municipio de Nuestra Señora de La Paz (`020101`), diferenciando los 7 macrodistritos urbanos (Cotahuma, Max Paredes, Periférica, San Antonio, Sur, Mallasa y Centro) y los 2 rurales (Hampaturi y Zongo). Se vincula jerárquicamente con `ine-dpa:municipios` y con [Distritos Municipales](distritos-municipales-lapaz.md).[^csv-clasificacion]

El esquema de columnas (`code`, `label`, `valid_from`, `valid_to`) se declara en `classifications/datapackage.yaml` y `macrodistritos-lapaz.schema.json` (ver [Variables](../variables/index.md)).[^dp-clasificaciones]

[^csv-clasificacion]: Tabla CSV controlada (`classifications/macrodistritos-lapaz.csv`, `9` códigos).
[^dp-clasificaciones]: Descriptor Frictionless v2 (`classifications/datapackage.yaml`).
