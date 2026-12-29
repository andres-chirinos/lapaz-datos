---
type: Rule
title: Regla de Cero PII, Validación DMS y Reconciliación Jerárquica de Educación D5
description: Certifica 0 hallazgos PII en las tablas del Datatón, 203 UEs validadas dentro de polígonos y 18 reconciliaciones jerárquicas D5.
tags:
- rule
- privacidad
- pii
- educacion
- d5
- geodesia
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: ds-edu
  resource: /datasets/dataton-educacion-urbana.md
  title: Unidades Educativas D5
- id: ds-dist
  resource: /datasets/territorio-distritos.md
  title: Territorio Distritos Municipales
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Cero PII, Validación DMS y Reconciliación Jerárquica de Educación D5

Regula la ingestión pública segura del conjunto BD EDU DAT (`infraestructuras_2024` y `relevamiento_ue`) en [Unidades Educativas D5](../datasets/dataton-educacion-urbana.md) bajo clasificación `TLP:CLEAR` (`has_personal_data: false`):[^ds-edu][^ds-dist]

- **Cero datos personales (PII)**: lista blanca estricta de columnas y saneamiento por expresiones regulares (correos, CI y teléfonos). Resultado auditado: **`pii_check.total_hits = 0`**, `scrubbed_in_d5 = 0` (`dataton_base_digital`: `0`, `dataton_desafios_scorecard`: `0`, `dataton_educacion_urbana`: `0`, `dataton_metas_u4ssc`: `0`).
- **Consolidación por `codigo_sie`**: `427` filas de infraestructura + `211` filas no vacías de relevamiento → **435** establecimientos (`joined_both=196`, `only_infra=230`, `only_rel=9`, `infra_sie_merged_disjoint=1`, `infra_without_sie=15`, `rel_orphan_rows_skipped=6`).
- **Normalización DMS/decimal y validación espacial**: `204` coordenadas parseadas (incluyendo variantes `O`, comillas faltantes y pares decimales), **`1`** rechazada fuera de caja delimitadora municipal, **`203`** estrictamente dentro de polígonos TopoJSON oficiales y `204` puntos publicados en `data/geo/unidades_educativas.geojson` redondeados a 5 decimales.
- **Reconciliación jerárquica Macrodistrito→Distrito**: **18** discrepancias corregidas según [Territorio Distritos](../datasets/territorio-distritos.md) (excluyendo `5` establecimientos cerrados o limítrofes de los totales activos: `430` UEs / `147.658` estudiantes por macrodistrito y `429` UEs / `147.430` estudiantes por distrito).

[^ds-edu]: Concepto de dataset `datasets/dataton-educacion-urbana.md`.
[^ds-dist]: Concepto de dataset `datasets/territorio-distritos.md`.
