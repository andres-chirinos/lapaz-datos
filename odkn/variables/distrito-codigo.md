---
type: Variable
title: Código Oficial de Distrito Municipal (`distrito_codigo`)
description: Identificador oficial (1 a 23) del Distrito Municipal de La Paz conforme a la Ley Municipal Autonómica 166/2016, estrictamente separado de distritos catastrales.
resource: /datasets/datapackage.yaml#territorio-distritos/distrito_codigo
tags:
- variable
- distritos
- territorio
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: cls-dist
  resource: /classifications/distritos-municipales-lapaz.md
  title: Clasificación Oficial de Distritos Municipales
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/distritos-municipales-lapaz.md
  - predicate: skos:exactMatch
    path: /classifications/distritos-municipales-lapaz.md
---

# Código Oficial de Distrito Municipal (`distrito_codigo`)

Identifica los 23 Distritos Municipales oficiales de [Territorio Distritos](../datasets/territorio-distritos.md) en correspondencia exacta con [Distritos Municipales de La Paz](../classifications/distritos-municipales-lapaz.md). Nunca se asigna a las 4 series catastrales (ver [Regla de Distritos Catastrales](../rules/regla-distritos-catastrales.md)).[^dp-ds][^cls-dist]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#territorio-distritos/distrito_codigo`.
[^cls-dist]: Clasificación controlada `classifications/distritos-municipales-lapaz.md`.
