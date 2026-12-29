---
type: Variable
title: Código de Desafío U4SSC del Datatón Punto Cero (`desafio`)
description: Identificador controlado (D1 a D5) de los desafíos temáticos del Datatón Urbano Punto Cero La Paz alineado con la clasificación desafios-u4ssc.
resource: /datasets/datapackage.yaml#dataton-desafios-scorecard/desafio
tags:
- variable
- dataton
- u4ssc
- desafios
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: cls-des
  resource: /classifications/desafios-u4ssc.md
  title: Clasificación de Desafíos U4SSC
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/desafios-u4ssc.md
  - predicate: skos:exactMatch
    path: /classifications/desafios-u4ssc.md
---

# Código de Desafío U4SSC del Datatón Punto Cero (`desafio`)

Conecta [Scorecard de Desafíos D1–D5](../datasets/dataton-desafios-scorecard.md) y [Metas U4SSC](../datasets/dataton-metas-u4ssc.md) con la taxonomía oficial [Desafíos U4SSC](../classifications/desafios-u4ssc.md).[^dp-ds][^cls-des]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#dataton-desafios-scorecard/desafio`.
[^cls-des]: Clasificación controlada `classifications/desafios-u4ssc.md`.
