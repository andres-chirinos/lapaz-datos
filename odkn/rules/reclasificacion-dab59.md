---
type: Rule
title: Regla de Reclasificación Temática de la Serie dab_id=59 (Categoría 4 → 9)
description: Reasigna la serie 3.01.01.02.08.csv de residuos sólidos transportados por SIREMU desde la categoría errónea 4 (Catastro) a la categoría 9 (Gestión de Residuos Sólidos).
tags:
- rule
- reclasificacion
- gamlp
- residuos-solidos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: cat-gamlp
  resource: /datasets/gamlp-anuario-catalogo.md
  title: Catálogo Normalizado GAMLP
- id: cls-cat
  resource: /classifications/categorias-tematicas.md
  title: Clasificación de Categorías Temáticas
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Reclasificación Temática de la Serie dab_id=59 (Categoría 4 → 9)

La serie `3.01.01.02.08.csv` (`dab_id=160` en `anr=4`, equivalente a `dab_id=59` en `anr=2`), correspondiente a toneladas de residuos sólidos transportados a los rellenos sanitarios de Alpacoma y Sak'a Churu (fuente `GAMLP-SIREMU`), viene etiquetada en el portal de origen con `dab_dac_id=4` (*Catastro y Administración Territorial*).

La regla `clasificacion-anomala-dab59` reclasifica determinísticamente dicha serie hacia `categoria_id=9` (*Gestión de Residuos Sólidos*) en [Catálogo GAMLP](../datasets/gamlp-anuario-catalogo.md) y [Categorías Temáticas](../classifications/categorias-tematicas.md), manteniendo la nota de auditoría en `notas_calidad`.[^cat-gamlp][^cls-cat]

[^cat-gamlp]: Concepto de dataset `datasets/gamlp-anuario-catalogo.md`.
[^cls-cat]: Clasificación controlada `classifications/categorias-tematicas.md`.
