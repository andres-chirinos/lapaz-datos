---
type: Rule
title: Regla de Salvaguarda entre Distritos Catastrales y Distritos Municipales
description: Prohíbe unir las 4 series catastrales del GAMLP (42 zonas catastrales) con los 23 Distritos Municipales de la Ley 166/2016.
tags:
- rule
- catastro
- distritos
- integridad
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: obs-gamlp
  resource: /datasets/gamlp-anuario-observaciones.md
  title: Observaciones Normalizadas GAMLP
- id: cls-dist
  resource: /classifications/distritos-municipales-lapaz.md
  title: Clasificación de Distritos Municipales
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Salvaguarda entre Distritos Catastrales y Distritos Municipales

Las **4 series catastrales** del Anuario Estadístico GAMLP (`3.03.01.01.01.csv`, `3.03.01.01.02.csv`, `3.03.01.01.03.csv`, `3.03.01.01.06.csv`) reportan **2,520** observaciones distribuidas en **42 distritos catastrales** (`Distrito 1`..`Distrito 47`), cuya delimitación técnica fiscal NO coincide con los 23 Distritos Municipales administrativos de la Ley 166/2016.

Esta salvaguarda exige etiquetar dichas filas con `nivel_territorial = 'distrito_catastral'` y mantener `distrito_codigo` vacío en [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md), impidiendo cruces espurios con [Distritos Municipales](../classifications/distritos-municipales-lapaz.md).[^obs-gamlp][^cls-dist]

[^obs-gamlp]: Concepto de dataset `datasets/gamlp-anuario-observaciones.md`.
[^cls-dist]: Clasificación controlada `classifications/distritos-municipales-lapaz.md`.
