---
type: Rule
title: Regla de Relleno con Cero Inicial para Código INE DPA (`20101` → `020101`)
description: Normaliza códigos municipales truncados como enteros de 5 dígitos (20101) y alias federados al identificador oficial de 6 dígitos 020101 de ine-dpa.
tags:
- rule
- ine-dpa
- '020101'
- normalizacion
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: cw-dpa
  resource: /crosswalks/codigos-dpa-20101-a-020101.md
  title: Crosswalk de Códigos DPA 20101 a 020101
- id: ds-fed
  resource: /datasets/indicadores-federados-020101.md
  title: Indicadores Federados 020101
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Relleno con Cero Inicial para Código INE DPA (`20101` → `020101`)

En múltiples repositorios del ecosistema `datos-bo`, el código municipal oficial `020101` fue serializado como entero de 5 dígitos (`20101`), provocando fallos de cruce por coincidencia exacta de texto. Esta regla aplica `zfill(6)` y normalización controlada vía [Crosswalk DPA](../crosswalks/codigos-dpa-20101-a-020101.md) sobre [Indicadores Federados 020101](../datasets/indicadores-federados-020101.md):[^cw-dpa][^ds-fed]

- **Total de registros rellenados (`20101` → `020101`)**: **58,089** filas.
- **`bo-mortalidad`**: `12,429` filas normalizadas.
- **`cartera-creditos`**: `6,140` filas normalizadas.
- **`elecciones-bolivia`**: `39,520` filas normalizadas.
- **`obscd`**: `245` filas municipales armonizadas desde `BO-L:LA_PAZ` separadas del contexto departamental `BO-L`.

[^cw-dpa]: Correspondencia oficial `crosswalks/codigos-dpa-20101-a-020101.md`.
[^ds-fed]: Concepto de dataset `datasets/indicadores-federados-020101.md`.
