---
type: Variable
title: Nivel Territorial Explícito (`nivel_territorial`)
description: Etiqueta obligatoria que separa observaciones municipales (020101), macrodistritales, distritales municipales, distritales catastrales, de estación, departamentales y nacionales.
resource: /datasets/datapackage.yaml#gamlp-anuario-observaciones/nivel_territorial
tags:
- variable
- territorio
- granularidad
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: rule-cat
  resource: /rules/regla-distritos-catastrales.md
  title: Regla de Distritos Catastrales
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Nivel Territorial Explícito (`nivel_territorial`)

Garantiza la disciplina de granularidad en [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md) e [Indicadores Federados 020101](../datasets/indicadores-federados-020101.md), evitando mezclar silenciosamente cifras departamentales o nacionales con registros municipales `020101` y aislando los distritos catastrales (ver [Computación de Separación Municipal vs Departamental](../computations/separacion-municipal-vs-departamental.md)).[^dp-ds][^rule-cat]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#gamlp-anuario-observaciones/nivel_territorial`.
[^rule-cat]: Salvaguarda en `rules/regla-distritos-catastrales.md`.
