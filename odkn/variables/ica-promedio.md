---
type: Variable
title: Índice de Calidad del Aire Promedio Mensual (`ica_promedio`)
description: Promedio mensual del Índice de Calidad del Aire (ICA) observado por estación verificada en el Municipio de Nuestra Señora de La Paz.
resource: /datasets/datapackage.yaml#calidad-aire-mensual/ica_promedio
tags:
- variable
- ambiente
- calidad-aire
- ica
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: ds-aire
  resource: /datasets/calidad-aire-mensual.md
  title: Serie Mensual de Calidad del Aire
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Índice de Calidad del Aire Promedio Mensual (`ica_promedio`)

Mide la calidad atmosférica mensual promedio por estación en [Serie Mensual de Calidad del Aire](../datasets/calidad-aire-mensual.md). Al tratarse de un índice intensivo (no aditivo), toda agregación intermensual debe ponderarse por `dias_medidos` como en [Perfil de Calidad del Aire](../computations/perfil-calidad-aire-estaciones.md).[^dp-ds][^ds-aire]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#calidad-aire-mensual/ica_promedio`.
[^ds-aire]: Concepto de dataset `datasets/calidad-aire-mensual.md`.
