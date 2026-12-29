---
type: Classification
title: Clasificación de Desafíos U4SSC y Educación del Datatón Punto Cero (D1–D5)
description: Lista controlada de los 5 desafíos (D1 a D5) del Datatón Urbano Punto Cero La Paz con metas asociadas, nivel de preparación automático (tope 0..5) y responsable municipal.
resource: /classifications/desafios-u4ssc.csv
tags:
- classification
- dataton
- u4ssc
- desafios
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-clasificacion
  resource: /classifications/desafios-u4ssc.csv
  title: Tabla CSV de clasificación (5 códigos)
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
    path: /classifications/desafios-u4ssc.schema.json
    sha256: e72bd1621bb67b8da12ce3b9568c830fb28e18b33b007ae4e62aa9ea53733727
    format: csv
  distributions:
  - path: /classifications/desafios-u4ssc.csv
    sha256: f74baa8cc741e4e6970614d328b3d2eff29e975a4075d4894fff877d3352927c
    format: csv
    media_type: text/csv
    byte_size: 1640
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/dataton-desafios-scorecard.md
  - relation: prov:used
    ref: dataton-lapaz:README.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: skos:related
    path: /rules/escala-preparacion-dataton.md
---

# Clasificación de Desafíos U4SSC y Educación del Datatón Punto Cero (D1–D5)

Estandariza los **5 desafíos** (`D1..D5`) del Datatón Urbano Punto Cero La Paz: D1 (*Base digital*), D2 (*Servicios urbanos inteligentes*), D3 (*Oportunidades y bienestar*), D4 (*Sostenibilidad y resiliencia*) y D5 (*Educación urbana*). Todos los niveles automáticos respetan el tope `0..5` (ver [Regla de Escala de Preparación](../rules/escala-preparacion-dataton.md)).[^csv-clasificacion]

El esquema de columnas (`code`, `label`, `valid_from`, `valid_to`) se declara en `classifications/datapackage.yaml` y `desafios-u4ssc.schema.json` (ver [Variables](../variables/index.md)).[^dp-clasificaciones]

[^csv-clasificacion]: Tabla CSV controlada (`classifications/desafios-u4ssc.csv`, `5` códigos).
[^dp-clasificaciones]: Descriptor Frictionless v2 (`classifications/datapackage.yaml`).
