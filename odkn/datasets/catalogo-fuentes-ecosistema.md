---
type: Dataset
title: Catálogo Auditado de Fuentes del Ecosistema de Datos de La Paz
description: Registro transparente de las 32 fuentes auditadas del ecosistema datos-bo, GAMLP y repositorios hermanos, distinguiendo fuentes ingestadas, contexto departamental y solo catálogo.
resource: /datasets/fuentes_catalogo.csv
tags:
- dataset
- catalogo
- fuentes
- datos-bo
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/fuentes_catalogo.csv
  title: Instantánea CSV normalizada (32 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/catalogo-fuentes-ecosistema.odcs.yaml
  title: Contrato ODCS v3.2.0 de catalogo-fuentes-ecosistema
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  coverage:
    temporal:
      start: '1975-01-01'
      end: '2026-12-31'
      accrual_periodicity: P1W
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
    path: /datasets/catalogo-fuentes-ecosistema.schema.json
    sha256: e35b82e96d2c2211bf1eea20a68c0045fad9de15c18b6356f2cece6c3ac39eec
    format: csv
  - standard: odcs/3.2
    path: /datasets/catalogo-fuentes-ecosistema.odcs.yaml
    sha256: 66674e7c9e157940ec4659138e9cd72a8b9df6f5b57bf231c9ca2163907ddc3b
  distributions:
  - path: /datasets/fuentes_catalogo.csv
    sha256: 31fa2f243a39c73a972784335fa438ab3eea94a5cbdaa96ec0417b8a59d77640
    format: csv
    media_type: text/csv
    byte_size: 6932
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/fuentes_catalogo.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    ref: datos-bo:index
  - relation: prov:wasDerivedFrom
    ref: gamlp-anuario:index
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: dct:conformsTo
    path: /classifications/fuentes-ecosistema.md
---

# Catálogo Auditado de Fuentes del Ecosistema de Datos de La Paz

Documenta con transparencia el estado de disponibilidad de las **32 fuentes** relevantes para La Paz (22 `ingestado`, 2 `contexto_departamental` y 8 `solo_catalogo`), incluyendo enlaces externos y motivo técnico cuando una fuente requiere autenticación externa o presenta indisponibilidad upstream, garantizando cero datos simulados.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `catalogo-fuentes-ecosistema.schema.json` y `catalogo-fuentes-ecosistema.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Indicadores Federados 020101](indicadores-federados-020101.md)
- [Clasificación de Fuentes del Ecosistema](../classifications/fuentes-ecosistema.md)
- [Variable Identificador de Fuente del Ecosistema](../variables/fuente-ecosistema-id.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/fuentes_catalogo.csv`, `32` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/catalogo-fuentes-ecosistema.odcs.yaml`).
