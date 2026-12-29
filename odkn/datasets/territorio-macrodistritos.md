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
  at: '2026-12-29T12:49:24Z'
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
    sha256: 80049d89aaf947b89b8c2f6cd1a65130d7c177766400e470c52059457afcefea
  contracts:
  - standard: tableschema/2.0
    path: /datasets/territorio-macrodistritos.schema.json
    sha256: b08d80b289994cfd01d8e70c0c31079160b094df842637854c625a03b6728974
    format: csv
  - standard: odcs/3.2
    path: /datasets/territorio-macrodistritos.odcs.yaml
    sha256: 66a42804cf0393ca64802194eb63d2aed318648e75238521ee69ec47e6c9347e
  distributions:
  - path: /datasets/territorio_macrodistritos.csv
    sha256: e9960fbd8f270f0c588d5216f7080e9aa1be4bc5d470de68955fa535f492b271
    format: csv
    media_type: text/csv
    byte_size: 1157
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

Integra atributos oficiales de los **9 Macrodistritos** (`lapaz:macrodistritos_2020`), superficie geodésica real calculada sobre geometrías WGS84 sin simplificar (corrigiendo el atributo bruto de Sur de 2.305 ha a 4.784,77 ha), agregados espaciales verificados por punto en polígono (SEPREC, ASFI, robos 2025, estaciones de combustible, Mi Teleférico, oficinas de justicia, ofertas inmobiliarias y monitoreo de aire) e indicadores educativos D5 (430 UEs activas, 147.658 estudiantes 2024, cobertura de internet y laboratorio). La capa vectorial estática correspondiente se referencia como distribución remota TopoJSON (`EPSG:4326`).[^csv-local]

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
