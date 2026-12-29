---
type: Variable
title: Nivel de Preparación de Datos del Datatón (`nivel_actual`)
description: Escala ordinal 0..7 de madurez de datos del Datatón Punto Cero con tope automático estricto en 0..5 y revisión humana obligatoria para los niveles 6 y 7.
resource: /datasets/datapackage.yaml#dataton-desafios-scorecard/nivel_actual
tags:
- variable
- dataton
- calidad-datos
- gobernanza
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: rule-esc
  resource: /rules/escala-preparacion-dataton.md
  title: Regla de Escala de Preparación Datatón
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  relations:
  - predicate: skos:related
    path: /rules/escala-preparacion-dataton.md
---

# Nivel de Preparación de Datos del Datatón (`nivel_actual`)

Mide la madurez operativa de cada desafío y meta en [Scorecard de Desafíos D1–D5](../datasets/dataton-desafios-scorecard.md) y [Metas U4SSC](../datasets/dataton-metas-u4ssc.md). El pipeline automatizado restringe estrictamente el valor al rango `0..5`; los niveles `6` y `7` exigen validación humana institucional (ver [Regla de Escala de Preparación](../rules/escala-preparacion-dataton.md)).[^dp-ds][^rule-esc]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#dataton-desafios-scorecard/nivel_actual`.
[^rule-esc]: Regla de gobernanza `rules/escala-preparacion-dataton.md`.
