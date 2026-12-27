---
type: Crosswalk
title: Correspondencia XKOS de Variantes Textuales y Coautorías de Fuentes GAMLP
description: Tabla de correspondencia XKOS que normaliza 46 variantes textuales brutas de dab_fuente y 4 claves compuestas con '+' hacia 16 códigos institucionales canónicos.
resource: /crosswalks/fuentes-gamlp-normalizacion.csv
tags:
- crosswalk
- xkos
- fuentes
- gamlp
- coautoria
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-crosswalk
  resource: /crosswalks/fuentes-gamlp-normalizacion.csv
  title: Tabla CSV XKOS (64 filas)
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
    path: /crosswalks/fuentes-gamlp-normalizacion.schema.json
    sha256: 8d0dbaacef62f4687c5c2ba87cdecd18bbc755ee7566aada8d6b83a96c9f5e52
    format: csv
  distributions:
  - path: /crosswalks/fuentes-gamlp-normalizacion.csv
    sha256: 2e4cca6b8f95834ee0e1ef3e09806195782c8d2e35b9297d7f83c177685d2652
    format: csv
    media_type: text/csv
    byte_size: 10165
  lineage:
  - relation: prov:used
    path: /classifications/fuentes-institucionales-gamlp.md
  - relation: prov:used
    path: /datasets/gamlp-anuario-catalogo.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: skos:related
    path: /rules/normalizacion-gamlp.md
---

# Correspondencia XKOS de Variantes Textuales y Coautorías de Fuentes GAMLP

Mapea las 46 variantes textuales históricas (`anr=2`, `anr=3`, `anr=4`) y las 4 claves compuestas con `+` (`GAMLP-SMP+INE`, `INE+GAMLP-SMP`, `INE+UDAPE`, `UDAPE+INE`) presentes en `gamlp_catalogo.csv` hacia los **16 códigos institucionales** de [Fuentes Institucionales GAMLP](../classifications/fuentes-institucionales-gamlp.md). Cada una de las 14 coautorías se modela con cardinalidad `M:N` y pesos decimales equitativos que suman `1.00` (ver [Regla de Normalización GAMLP](../rules/normalizacion-gamlp.md)).[^csv-crosswalk]

El contrato tabular XKOS (`source_code`, `target_code`, `valid_from`, `valid_to`, `cardinality`, `weight`, `rule_ref`) se declara en `crosswalks/datapackage.yaml` y `fuentes-gamlp-normalizacion.schema.json`.[^dp-crosswalks]

[^csv-crosswalk]: Tabla de correspondencia XKOS (`crosswalks/fuentes-gamlp-normalizacion.csv`, `64` filas).
[^dp-crosswalks]: Descriptor Frictionless v2 (`crosswalks/datapackage.yaml`).
