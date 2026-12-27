---
type: Crosswalk
title: Correspondencia XKOS de Distritos Municipales a Macrodistritos de La Paz
description: Tabla de correspondencia XKOS que asigna cada uno de los 23 Distritos Municipales (Ley 166/2016) a su Macrodistrito oficial (1 a 9) sin traslapes temporales.
resource: /crosswalks/distritos-a-macrodistritos.csv
tags:
- crosswalk
- xkos
- territorio
- distritos
- macrodistritos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-crosswalk
  resource: /crosswalks/distritos-a-macrodistritos.csv
  title: Tabla CSV XKOS (23 filas)
- id: dp-crosswalks
  resource: /crosswalks/datapackage.yaml
  title: Data Package Frictionless v2 de correspondencias XKOS
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  metadata:
  - standard: datapackage/2.0
    path: /crosswalks/datapackage.yaml
    sha256: bdaf04834d8ba7dd8bdf43a4a4396bcca6d1a3442d17241685fbefda440fc6a5
  contracts:
  - standard: tableschema/2.0
    path: /crosswalks/distritos-a-macrodistritos.schema.json
    sha256: 8d0dbaacef62f4687c5c2ba87cdecd18bbc755ee7566aada8d6b83a96c9f5e52
    format: csv
  distributions:
  - path: /crosswalks/distritos-a-macrodistritos.csv
    sha256: 83363fe2ba3332ecbec7d5c571b065b92e3b0eecd6bb629140c886c9e547b9cd
    format: csv
    media_type: text/csv
    byte_size: 1443
  lineage:
  - relation: prov:used
    path: /classifications/distritos-municipales-lapaz.md
  - relation: prov:used
    path: /classifications/macrodistritos-lapaz.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: skos:related
    path: /rules/reparacion-dab133-gremiales.md
---

# Correspondencia XKOS de Distritos Municipales a Macrodistritos de La Paz

Asigna los **23 Distritos Municipales** oficiales (`1..23`) a sus **9 Macrodistritos** contenedores (`1..9`): 20 correspondencias `N:1` (macrodistritos multidistritales) y 3 correspondencias `1:1` (Mallasa D20, Hampaturi D22 y Zongo D23). Sirve como autoridad canónica para la regla [Reparación dab_id=133](../rules/reparacion-dab133-gremiales.md).[^csv-crosswalk]

El contrato tabular XKOS (`source_code`, `target_code`, `valid_from`, `valid_to`, `cardinality`, `weight`, `rule_ref`) se declara en `crosswalks/datapackage.yaml` y `distritos-a-macrodistritos.schema.json`.[^dp-crosswalks]

[^csv-crosswalk]: Tabla de correspondencia XKOS (`crosswalks/distritos-a-macrodistritos.csv`, `23` filas).
[^dp-crosswalks]: Descriptor Frictionless v2 (`crosswalks/datapackage.yaml`).
