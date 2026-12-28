---
type: Variable
title: Código Oficial de Macrodistrito (`macrodistrito_codigo`)
description: Identificador oficial (1 a 9) de los Macrodistritos de Nuestra Señora de La Paz alineado con la clasificación macrodistritos-lapaz.
resource: /datasets/datapackage.yaml#territorio-macrodistritos/macrodistrito_codigo
tags:
- variable
- macrodistritos
- territorio
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: cls-macro
  resource: /classifications/macrodistritos-lapaz.md
  title: Clasificación Oficial de Macrodistritos de La Paz
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/macrodistritos-lapaz.md
  - predicate: skos:exactMatch
    path: /classifications/macrodistritos-lapaz.md
---

# Código Oficial de Macrodistrito (`macrodistrito_codigo`)

Vincula las observaciones macrodistritales de [Territorio Macrodistritos](../datasets/territorio-macrodistritos.md) y [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md) con la lista controlada [Macrodistritos de La Paz](../classifications/macrodistritos-lapaz.md). Permite vacío únicamente en residuos `1:0` preservados explícitamente.[^dp-ds][^cls-macro]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#territorio-macrodistritos/macrodistrito_codigo`.
[^cls-macro]: Clasificación controlada `classifications/macrodistritos-lapaz.md`.
