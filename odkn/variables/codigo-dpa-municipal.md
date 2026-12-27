---
type: Variable
title: Código Municipal INE DPA (`020101`)
description: Código geográfico oficial de 6 dígitos (con cero inicial preservado) del Municipio de Nuestra Señora de La Paz conforme a ine-dpa.
resource: /crosswalks/datapackage.yaml#codigos-dpa-20101-a-020101/target_code
tags:
- variable
- ine-dpa
- '020101'
- territorio
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: cw-dpa
  resource: /crosswalks/codigos-dpa-20101-a-020101.md
  title: Crosswalk de Códigos DPA 20101 a 020101
- id: dp-cw
  resource: /crosswalks/datapackage.yaml
  title: Data Package Frictionless de Crosswalks
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  relations:
  - predicate: dct:conformsTo
    ref: ine-dpa:municipios
  - predicate: skos:exactMatch
    ref: ine-dpa:municipios
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Código Municipal INE DPA (`020101`)

Representa el identificador municipal canónico de 6 caracteres (`020101`) para el Municipio de Nuestra Señora de La Paz (Provincia Murillo `0201`, Departamento de La Paz `02`). Debe tratarse siempre como cadena (`all_varchar=true` en DuckDB) para evitar la pérdida del cero inicial documentada en [Regla de Padding DPA](../rules/pad-codigo-dpa.md) y en [Correspondencia DPA](../crosswalks/codigos-dpa-20101-a-020101.md).[^cw-dpa][^dp-cw]

[^cw-dpa]: Concepto de correspondencia (`crosswalks/codigos-dpa-20101-a-020101.md`).
[^dp-cw]: Contrato tabular Frictionless (`crosswalks/datapackage.yaml`).
