---
type: Variable
title: Identificador de Categoría Temática GAMLP (`categoria_id`)
description: Código entero (1 a 9) de la categoría temática canónica del Anuario Estadístico Municipal de La Paz tras aplicar la reclasificación de dab_id=59.
resource: /datasets/datapackage.yaml#gamlp-anuario-catalogo/categoria_id
tags:
- variable
- categorias
- gamlp
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: cls-cat
  resource: /classifications/categorias-tematicas.md
  title: Clasificación de Categorías Temáticas GAMLP
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/categorias-tematicas.md
  - predicate: skos:exactMatch
    path: /classifications/categorias-tematicas.md
---

# Identificador de Categoría Temática GAMLP (`categoria_id`)

Asocia cada serie de [Catálogo GAMLP](../datasets/gamlp-anuario-catalogo.md) con una de las 9 categorías de [Categorías Temáticas](../classifications/categorias-tematicas.md), incluyendo la corrección documentada en [Regla dab_id=59](../rules/reclasificacion-dab59.md).[^dp-ds][^cls-cat]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#gamlp-anuario-catalogo/categoria_id`.
[^cls-cat]: Clasificación controlada `classifications/categorias-tematicas.md`.
