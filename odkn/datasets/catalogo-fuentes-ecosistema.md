---
type: Dataset
title: Catálogo Auditado de Fuentes del Ecosistema de Datos de La Paz
description: Registro transparente de las 37 fuentes auditadas del ecosistema datos-bo, GAMLP y repositorios hermanos, distinguiendo fuentes ingestadas, contexto departamental y solo catálogo.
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
  title: Instantánea CSV normalizada (37 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/catalogo-fuentes-ecosistema.odcs.yaml
  title: Contrato ODCS v3.2.0 de catalogo-fuentes-ecosistema
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  coverage:
    temporal:
      start: '1975-01-01'
      end: '2034-12-31'
      accrual_periodicity: P1W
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
    path: /datasets/catalogo-fuentes-ecosistema.schema.json
    sha256: e35b82e96d2c2211bf1eea20a68c0045fad9de15c18b6356f2cece6c3ac39eec
    format: csv
  - standard: odcs/3.2
    path: /datasets/catalogo-fuentes-ecosistema.odcs.yaml
    sha256: f6fa1189295c1de319b26d980aa9d4c818124c685fe08634b263d31ddaec7269
  distributions:
  - path: /datasets/fuentes_catalogo.csv
    sha256: ba9551ece6eabe561bd51e7f6f14d51fbf2746aa70e73894b7f08e16354b1eb1
    format: csv
    media_type: text/csv
    byte_size: 8268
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

Documenta con transparencia el estado de disponibilidad de las **37 fuentes** relevantes para La Paz (26 `ingestado`, 3 `contexto_departamental` y 8 `solo_catalogo`), incluyendo enlaces externos y motivo técnico cuando una fuente requiere autenticación externa o presenta indisponibilidad upstream, garantizando cero datos simulados.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `catalogo-fuentes-ecosistema.schema.json` y `catalogo-fuentes-ecosistema.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Indicadores Federados 020101](indicadores-federados-020101.md)
- [Clasificación de Fuentes del Ecosistema](../classifications/fuentes-ecosistema.md)
- [Variable Identificador de Fuente del Ecosistema](../variables/fuente-ecosistema-id.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/fuentes_catalogo.csv`, `37` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/catalogo-fuentes-ecosistema.odcs.yaml`).
