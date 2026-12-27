---
type: Dataset
title: Indicadores Federados del Ecosistema datos-bo para Nuestra Señora de La Paz (020101)
description: Indicadores estadísticos integrados desde 21 de 21 fuentes públicas evaluadas del ecosistema datos-bo y repositorios hermanos para el Municipio de La Paz (020101) con etiquetado explícito de contexto departamental.
resource: /datasets/federado_indicadores.csv
tags:
- dataset
- federado
- datos-bo
- '020101'
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/federado_indicadores.csv
  title: Instantánea CSV normalizada (1192 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/indicadores-federados-020101.odcs.yaml
  title: Contrato ODCS v3.2.0 de indicadores-federados-020101
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  coverage:
    temporal:
      start: '2001-01-01'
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
    path: /datasets/indicadores-federados-020101.schema.json
    sha256: bd64806bcca0dad41da4ef059623bb539af841eeb0a4debbbedd4e0d7783556a
    format: csv
  - standard: odcs/3.2
    path: /datasets/indicadores-federados-020101.odcs.yaml
    sha256: ad684be003812bac054b8f7a2f968821dcf260420511e5da49a59586d65e28bc
  distributions:
  - path: /datasets/federado_indicadores.csv
    sha256: 734a684ec98e06a18c9c7d5b35746aff68a3e7548b5b2a731fc6f31ed9f98192
    format: csv
    media_type: text/csv
    byte_size: 409685
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/federado_indicadores.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    ref: ine-dpa:municipios
  - relation: prov:wasDerivedFrom
    ref: geodatos:catalogo/
  - relation: prov:wasDerivedFrom
    ref: snis:index
  - relation: prov:wasDerivedFrom
    ref: obscd:index
  - relation: prov:wasDerivedFrom
    ref: obs-oj:index
  - relation: prov:wasDerivedFrom
    ref: inmo:index
  - relation: prov:wasDerivedFrom
    ref: seprec:index
  - relation: prov:wasDerivedFrom
    ref: comb:index
  - relation: prov:wasDerivedFrom
    ref: ine-data:index
  - relation: prov:wasDerivedFrom
    ref: ciencia:index
  - relation: prov:wasDerivedFrom
    ref: bocomex:index
  - relation: prov:wasDerivedFrom
    ref: sismos:index
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: skos:related
    path: /classifications/fuentes-ecosistema.md
  - predicate: skos:related
    path: /crosswalks/codigos-dpa-20101-a-020101.md
---

# Indicadores Federados del Ecosistema datos-bo para Nuestra Señora de La Paz (020101)

Consolida los indicadores públicos de acceso libre del ecosistema `datos-bo` y repositorios hermanos filtrados para el Municipio de Nuestra Señora de La Paz (`020101`), incluyendo Censo 2024 (`geodatos/ine_idg`), salud (`snis`, `bo-mortalidad`), seguridad y justicia (`portales-mp`, `obs-organo-judicial`, `obscd`), economía y vivienda (`seprec-data`, `cartera-creditos`, `asfidigital`, `inmobiliaria-bo`), energía, movilidad, ciencia, meteorología, elecciones y sismología. Separa explícitamente las series de contexto departamental (`ine-data-ipc`, `bo-comex`, `obscd` departamental) mediante `nivel_territorial`.[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `indicadores-federados-020101.schema.json` y `indicadores-federados-020101.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Catálogo de Fuentes del Ecosistema](catalogo-fuentes-ecosistema.md)
- [Clasificación de Fuentes del Ecosistema](../classifications/fuentes-ecosistema.md)
- [Crosswalk de Códigos DPA 20101 a 020101](../crosswalks/codigos-dpa-20101-a-020101.md)
- [Regla de Padding de Código DPA](../rules/pad-codigo-dpa.md)
- [Computación de Separación Municipal vs Departamental](../computations/separacion-municipal-vs-departamental.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/federado_indicadores.csv`, `1192` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/indicadores-federados-020101.odcs.yaml`).
