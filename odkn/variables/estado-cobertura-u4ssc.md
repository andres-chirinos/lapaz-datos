---
type: Variable
title: Estado de Cobertura de Meta U4SSC (`estado_cobertura`)
description: Clasificación controlada (con_datos, fuente_candidata o brecha) de cada meta evaluada frente al Anuario GAMLP y al Catálogo SIT.
resource: /datasets/datapackage.yaml#dataton-metas-u4ssc/estado_cobertura
tags:
- variable
- dataton
- u4ssc
- cobertura
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: ds-metas
  resource: /datasets/dataton-metas-u4ssc.md
  title: Matriz de Metas U4SSC
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  relations:
  - predicate: skos:related
    path: /classifications/desafios-u4ssc.md
  - predicate: skos:related
    path: /computations/cobertura-metas-u4ssc.md
---

# Estado de Cobertura de Meta U4SSC (`estado_cobertura`)

Distingue de forma auditable en [Metas U4SSC](../datasets/dataton-metas-u4ssc.md) si una meta cuenta con datos normalizados (`con_datos`), una fuente pública o cuadro SIT identificado sin extracción específica (`fuente_candidata`), o carece de fuente verificada (`brecha`). Su agregación por desafío se reproduce en [Cobertura de Metas U4SSC](../computations/cobertura-metas-u4ssc.md).[^dp-ds][^ds-metas]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#dataton-metas-u4ssc/estado_cobertura`.
[^ds-metas]: Concepto de dataset `datasets/dataton-metas-u4ssc.md`.
