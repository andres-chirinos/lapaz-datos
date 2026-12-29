---
type: Variable
title: Identificador de Cuadro del Portal Estadístico SIT (`cdr_id`)
description: Clave numérica del cuadro en el Portal Estadístico SIT GAMLP (catalogo-lapaz) que vincula el índice editorial con sus observaciones largas y el crosswalk al Anuario.
resource: /datasets/datapackage.yaml#catalogo-sit-indice/cdr_id
tags:
- variable
- sit
- catalogo
- gamlp
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: cw-sit
  resource: /crosswalks/cuadros-sit-a-anuario.md
  title: Crosswalk Cuadros SIT a Anuario
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  relations:
  - predicate: skos:related
    path: /classifications/capitulos-sit.md
  - predicate: skos:related
    path: /crosswalks/cuadros-sit-a-anuario.md
---

# Identificador de Cuadro del Portal Estadístico SIT (`cdr_id`)

Identifica de forma única cada cuadro originado en el Portal Estadístico SIT GAMLP dentro de [Índice del Catálogo SIT](../datasets/catalogo-sit-indice.md) y permite unir sus series en [Observaciones SIT](../datasets/catalogo-sit-observaciones.md). Permanece vacío exclusivamente en los registros `solo_anuario` que no existen en SIT (ver [Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md)).[^dp-ds][^cw-sit]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#catalogo-sit-indice/cdr_id`.
[^cw-sit]: Correspondencia XKOS `crosswalks/cuadros-sit-a-anuario.md`.
