---
type: Dataset
title: Serie Mensual del Índice de Calidad del Aire (ICA) por Estación en La Paz
description: Agregación mensual histórica del Índice de Calidad del Aire (ICA promedio, máximo, días medidos y categoría) para las 3 estaciones verificadas de La Paz.
resource: /datasets/calidad_aire_mensual.csv
tags:
- dataset
- ambiente
- calidad-aire
- ica
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/calidad_aire_mensual.csv
  title: Instantánea CSV normalizada (133 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/calidad-aire-mensual.odcs.yaml
  title: Contrato ODCS v3.2.0 de calidad-aire-mensual
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '2016-01-01'
      end: '2026-06-30'
      accrual_periodicity: P1M
    spatial_bbox:
    - -68.133686
    - -16.544536
    - -68.018835
    - -16.497798
  metadata:
  - standard: datapackage/2.0
    path: /datasets/datapackage.yaml
    sha256: 80049d89aaf947b89b8c2f6cd1a65130d7c177766400e470c52059457afcefea
  contracts:
  - standard: tableschema/2.0
    path: /datasets/calidad-aire-mensual.schema.json
    sha256: dcc176b96bd729b236b9e673b02d7ac579b8b12eb4352702845a53603b18209a
    format: csv
  - standard: odcs/3.2
    path: /datasets/calidad-aire-mensual.odcs.yaml
    sha256: b328070f0b6ee1ad22491d768bc8e3845782743bc74c5afed8e08a118664a80e
  distributions:
  - path: /datasets/calidad_aire_mensual.csv
    sha256: 1cc2419327032d196fdf23b9b73bccb653e8c09787c2010f785afa80f9de23b4
    format: csv
    media_type: text/csv
    byte_size: 8542
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/calidad_aire_mensual.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/calidad-aire-estaciones.md
  - relation: prov:wasDerivedFrom
    ref: datos-bo:air-quality
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
---

# Serie Mensual del Índice de Calidad del Aire (ICA) por Estación en La Paz

Resume mensualmente el comportamiento del Índice de Calidad del Aire (ICA) por estación de monitoreo en el Municipio de Nuestra Señora de La Paz, preservando el número efectivo de días medidos por mes para cálculos ponderados y la clasificación cualitativa mensual.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `calidad-aire-mensual.schema.json` y `calidad-aire-mensual.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Estaciones de Calidad del Aire](calidad-aire-estaciones.md)
- [Variable ICA Promedio](../variables/ica-promedio.md)
- [Computación de Perfil de Calidad del Aire](../computations/perfil-calidad-aire-estaciones.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/calidad_aire_mensual.csv`, `133` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/calidad-aire-mensual.odcs.yaml`).
