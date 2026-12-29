---
type: Variable
title: Código Único de Unidad Educativa SIE (`codigo_sie`)
description: Identificador del Sistema de Información Educativa (SIE) tratado como texto para preservar ceros iniciales en las Unidades Educativas de La Paz.
resource: /datasets/datapackage.yaml#dataton-educacion-urbana/codigo_sie
tags:
- variable
- educacion
- d5
- sie
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: rule-d5
  resource: /rules/privacidad-educacion-d5.md
  title: Regla de Privacidad y Reconciliación D5
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  relations:
  - predicate: skos:related
    path: /rules/privacidad-educacion-d5.md
---

# Código Único de Unidad Educativa SIE (`codigo_sie`)

Clave de emparejamiento entre `infraestructuras_2024` y `relevamiento_ue` en [Educación Urbana D5](../datasets/dataton-educacion-urbana.md). Debe conservarse como cadena (`all_varchar=true` en DuckDB); permanece vacío en establecimientos sin código SIE declarado y preserva la trazabilidad de anomalías auditadas en [Regla de Privacidad y Reconciliación D5](../rules/privacidad-educacion-d5.md).[^dp-ds][^rule-d5]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#dataton-educacion-urbana/codigo_sie`.
[^rule-d5]: Salvaguarda en `rules/privacidad-educacion-d5.md`.
