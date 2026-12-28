---
type: Dataset
title: Indicadores y Superficie Geodésica de los 9 Macrodistritos de La Paz
description: Resumen territorial de los 9 Macrodistritos oficiales de Nuestra Señora de La Paz con superficie geodésica WGS84 corregida y agregaciones espaciales federadas.
resource: /datasets/territorio_macrodistritos.csv
tags:
- dataset
- territorio
- macrodistritos
- geodesia
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/territorio_macrodistritos.csv
  title: Instantánea CSV normalizada (9 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/territorio-macrodistritos.odcs.yaml
  title: Contrato ODCS v3.2.0 de territorio-macrodistritos
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  coverage:
    temporal:
      start: '2020-01-01'
      end: '2026-12-31'
      accrual_periodicity: P1Y
    spatial_bbox:
    - -68.261104
    - -16.608977
    - -67.623439
    - -15.496734
  metadata:
  - standard: datapackage/2.0
    path: /datasets/datapackage.yaml
    sha256: 19f91aaea11ed65cc95f5407b821adf3a497dfff5c21b3582ea693c8eefa23d8
  contracts:
  - standard: tableschema/2.0
    path: /datasets/territorio-macrodistritos.schema.json
    sha256: 6b8c8f13c54761d876251e750e53935c7d7fa060350d6b40fc29ea3915fd57e3
    format: csv
  - standard: odcs/3.2
    path: /datasets/territorio-macrodistritos.odcs.yaml
    sha256: a2802945f4eec58ed92fac156eede8089bac2e39237c8d3ec4f82814079ba540
  distributions:
  - path: /datasets/territorio_macrodistritos.csv
    sha256: f9791289ebe57b2b522a988689e529d4f5b35e9ed8e9dcecfd78a256c4ba8f13
    format: csv
    media_type: text/csv
    byte_size: 918
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/territorio_macrodistritos.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/geo/macrodistritos.topojson
    format: topojson
    media_type: application/topo+json
  lineage:
  - relation: prov:wasDerivedFrom
    ref: geodatos:lapaz_sit/
  - relation: prov:wasDerivedFrom
    ref: ine-dpa:municipios
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: dct:conformsTo
    path: /classifications/macrodistritos-lapaz.md
---

# Indicadores y Superficie Geodésica de los 9 Macrodistritos de La Paz

Integra atributos oficiales de los **9 Macrodistritos** (`lapaz:macrodistritos_2020`), superficie geodésica real calculada sobre geometrías WGS84 sin simplificar (corrigiendo el atributo bruto de Sur de 2.305 ha a 4.784,77 ha) y agregados espaciales verificados por punto en polígono (SEPREC, ASFI, robos 2025, estaciones de combustible, Mi Teleférico, oficinas de justicia, ofertas inmobiliarias y monitoreo de aire). La capa vectorial estática correspondiente se referencia como distribución remota TopoJSON (`EPSG:4326`).[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `territorio-macrodistritos.schema.json` y `territorio-macrodistritos.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Territorio Distritos Municipales](territorio-distritos.md)
- [Clasificación de Macrodistritos](../classifications/macrodistritos-lapaz.md)
- [Crosswalk Distritos a Macrodistritos](../crosswalks/distritos-a-macrodistritos.md)
- [Regla de Corrección de Superficie Sur](../rules/correccion-superficie-sur.md)
- [Computación de Auditoría Territorial](../computations/auditoria-territorial-superficie.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/territorio_macrodistritos.csv`, `9` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/territorio-macrodistritos.odcs.yaml`).
