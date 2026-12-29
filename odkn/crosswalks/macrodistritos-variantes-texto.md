---
type: Crosswalk
title: Correspondencia XKOS de Variantes Textuales y Residuos 1:0 de Macrodistritos
description: Tabla de correspondencia XKOS que armoniza grafías de Macrodistritos (GAMLP y WFS) y preserva explícitamente las categorías residuales no poligonales con cardinalidad 1:0.
resource: /crosswalks/macrodistritos-variantes-texto.csv
tags:
- crosswalk
- xkos
- macrodistritos
- residuos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-crosswalk
  resource: /crosswalks/macrodistritos-variantes-texto.csv
  title: Tabla CSV XKOS (24 filas)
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
    path: /crosswalks/macrodistritos-variantes-texto.schema.json
    sha256: 8d0dbaacef62f4687c5c2ba87cdecd18bbc755ee7566aada8d6b83a96c9f5e52
    format: csv
  distributions:
  - path: /crosswalks/macrodistritos-variantes-texto.csv
    sha256: ee61b5e9bc50dd95dc6004fc000e2f1bf9734b0768a7bbfa2879be99c7c086ec
    format: csv
    media_type: text/csv
    byte_size: 1486
  lineage:
  - relation: prov:used
    path: /classifications/macrodistritos-lapaz.md
  - relation: prov:used
    path: /datasets/gamlp-anuario-observaciones.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: skos:related
    path: /rules/residuos-territoriales.md
---

# Correspondencia XKOS de Variantes Textuales y Residuos 1:0 de Macrodistritos

Armoniza las variantes tipográficas y de acentuación entre el Anuario Estadístico GAMLP y la capa WFS `lapaz:macrodistritos_2020` hacia los códigos `1..9`, y modela explícitamente con cardinalidad `1:0` (`target_code` vacío) los residuos territoriales no poligonales (`Otro`, `Varios`, `Varios Macrodistritos`, `Sur - Mallasa`) para garantizar cero pérdidas silenciosas (ver [Regla de Residuos Territoriales](../rules/residuos-territoriales.md)).[^csv-crosswalk]

El contrato tabular XKOS (`source_code`, `target_code`, `valid_from`, `valid_to`, `cardinality`, `weight`, `rule_ref`) se declara en `crosswalks/datapackage.yaml` y `macrodistritos-variantes-texto.schema.json`.[^dp-crosswalks]

[^csv-crosswalk]: Tabla de correspondencia XKOS (`crosswalks/macrodistritos-variantes-texto.csv`, `24` filas).
[^dp-crosswalks]: Descriptor Frictionless v2 (`crosswalks/datapackage.yaml`).
