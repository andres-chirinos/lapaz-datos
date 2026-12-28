---
type: Classification
title: Clasificación de Fuentes Auditadas del Ecosistema de Datos de La Paz
description: Lista controlada de las 32 fuentes estadísticas, geoespaciales y catálogos del ecosistema datos-bo y repositorios hermanos evaluados para La Paz (020101).
resource: /classifications/fuentes-ecosistema.csv
tags:
- classification
- fuentes
- datos-bo
- federacion
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-clasificacion
  resource: /classifications/fuentes-ecosistema.csv
  title: Tabla CSV de clasificación (32 códigos)
- id: dp-clasificaciones
  resource: /classifications/datapackage.yaml
  title: Data Package Frictionless v2 de clasificaciones
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  metadata:
  - standard: datapackage/2.0
    path: /classifications/datapackage.yaml
    sha256: e1669123ba36f5867eeeec61b4e90078bfa980610a56c74ac9fa7c2c4ebecb9e
  contracts:
  - standard: tableschema/2.0
    path: /classifications/fuentes-ecosistema.schema.json
    sha256: 0c7a67aae98b0054d01206712ea52d4fbd1540b2a7df54920bbf968dd31b0668
    format: csv
  distributions:
  - path: /classifications/fuentes-ecosistema.csv
    sha256: a1137cb6f238e69377074c9b7039788a47c776a3f7cb80a72fe32b46d80325b0
    format: csv
    media_type: text/csv
    byte_size: 7168
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/catalogo-fuentes-ecosistema.md
  - relation: prov:used
    ref: datos-bo:index
  relations:
  - predicate: skos:related
    ref: datos-bo:index
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Clasificación de Fuentes Auditadas del Ecosistema de Datos de La Paz

Cataloga las **32 fuentes del ecosistema** auditadas para el Municipio de Nuestra Señora de La Paz (`020101`), distinguiendo 22 fuentes municipales ingestadas, 2 fuentes de contexto departamental explícitamente etiquetadas y 8 fuentes registradas como `solo_catalogo` con enlace externo y cero datos inventados.[^csv-clasificacion]

El esquema de columnas (`code`, `label`, `valid_from`, `valid_to`) se declara en `classifications/datapackage.yaml` y `fuentes-ecosistema.schema.json` (ver [Variables](../variables/index.md)).[^dp-clasificaciones]

[^csv-clasificacion]: Tabla CSV controlada (`classifications/fuentes-ecosistema.csv`, `32` códigos).
[^dp-clasificaciones]: Descriptor Frictionless v2 (`classifications/datapackage.yaml`).
