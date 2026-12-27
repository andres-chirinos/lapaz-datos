---
type: Dataset
title: Observaciones Normalizadas del Anuario Estadístico Municipal de La Paz
description: Tabla larga normalizada con las observaciones anuales de las 60 series del Anuario Estadístico Municipal del GAMLP, con separación explícita de niveles territoriales y cero pérdidas silenciosas.
resource: /datasets/gamlp_observaciones.csv
tags:
- dataset
- observaciones
- gamlp
- anuario-estadistico
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: csv-local
  resource: /datasets/gamlp_observaciones.csv
  title: Instantánea CSV normalizada (16999 filas, UTF-8 sin BOM, LF)
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless v2 de datasets de La Paz Datos
- id: contrato-odcs
  resource: /datasets/gamlp-anuario-observaciones.odcs.yaml
  title: Contrato ODCS v3.2.0 de gamlp-anuario-observaciones
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  coverage:
    temporal:
      start: '1992-01-01'
      end: '2025-12-31'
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
    path: /datasets/gamlp-anuario-observaciones.schema.json
    sha256: e04eed73695d4b3dee04a98e708bf6a4cd6f3e3a6440589c21141b61b46cb292
    format: csv
  - standard: odcs/3.2
    path: /datasets/gamlp-anuario-observaciones.odcs.yaml
    sha256: e26452a281c3d8b08dcd8da6a030a6801886f38543f5aa10f7a72469ba24dacb
  distributions:
  - path: /datasets/gamlp_observaciones.csv
    sha256: 725e986fca9a1ae0cc9cc710b7cb141e5eeeb93934fd8a754dd19ae36a277bdc
    format: csv
    media_type: text/csv
    byte_size: 3171949
  - ref: https://raw.githubusercontent.com/andres-chirinos/lapaz-datos/main/data/normalized/gamlp_observaciones.parquet
    format: parquet
    media_type: application/vnd.apache.parquet
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/gamlp-anuario-catalogo.md
  - relation: prov:wasDerivedFrom
    ref: gamlp-anuario:datasets/series-anuario-estadistico
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
  - predicate: dct:spatial
    ref: ine-dpa:municipios
  - predicate: skos:related
    path: /classifications/macrodistritos-lapaz.md
  - predicate: skos:related
    path: /classifications/distritos-municipales-lapaz.md
  - predicate: dcat:theme
    path: /classifications/categorias-tematicas.md
---

# Observaciones Normalizadas del Anuario Estadístico Municipal de La Paz

Contiene la serie histórica consolidada en formato largo (`tidy`) para las 60 series del Anuario Estadístico Municipal del GAMLP. Preserva el valor textual bruto junto al valor numérico estandarizado, separa estrictamente las series de distritos catastrales (`nivel_territorial = distrito_catastral`) de los 23 distritos municipales (Ley 166/2016), repara la corrupción de `dab_id=133` y retiene explícitamente los residuos territoriales `1:0` (`Otro`, `Varios`, `Varios Macrodistritos`, `Sur - Mallasa`).[^csv-local]

El esquema físico y las reglas de frescura se declaran en `datapackage.yaml`, `gamlp-anuario-observaciones.schema.json` y `gamlp-anuario-observaciones.odcs.yaml` (ver índice derivado en [Variables](../variables/index.md)).[^dp-datasets][^contrato-odcs]

## Referencias relacionadas

- [Catálogo del Anuario GAMLP](gamlp-anuario-catalogo.md)
- [Crosswalk de Variantes de Macrodistritos](../crosswalks/macrodistritos-variantes-texto.md)
- [Regla de Distritos Catastrales](../rules/regla-distritos-catastrales.md)
- [Regla de Residuos Territoriales](../rules/residuos-territoriales.md)
- [Regla de Reparación dab_id=133](../rules/reparacion-dab133-gremiales.md)
- [Computación de Cobertura Macrodistrital](../computations/cobertura-gamlp-macrodistritos.md)
- [Índice de Variables](../variables/index.md)

[^csv-local]: Archivo CSV local normalizado (`datasets/gamlp_observaciones.csv`, `16999` filas).
[^dp-datasets]: Descriptor Frictionless v2 (`datasets/datapackage.yaml`).
[^contrato-odcs]: Contrato ODCS v3.2.0 con SLA de frescura (`datasets/gamlp-anuario-observaciones.odcs.yaml`).
