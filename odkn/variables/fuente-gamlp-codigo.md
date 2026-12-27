---
type: Variable
title: Código Institucional Normalizado GAMLP (`fuente_codigo`)
description: Código institucional normalizado de la entidad productora en el catálogo GAMLP; las series coautorales unen múltiples códigos con '+' y se desagregan mediante crosswalk.
resource: /datasets/datapackage.yaml#gamlp-anuario-catalogo/fuente_codigo
tags:
- variable
- fuentes
- gamlp
- coautoria
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: cw-fuentes
  resource: /crosswalks/fuentes-gamlp-normalizacion.md
  title: Crosswalk de Normalización de Fuentes GAMLP
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-27T03:49:49Z'
x-odkn:
  relations:
  - predicate: skos:closeMatch
    path: /classifications/fuentes-institucionales-gamlp.md
---

# Código Institucional Normalizado GAMLP (`fuente_codigo`)

Se modela como `skos:closeMatch` (y no `exactMatch` directo) porque 6 series de [Catálogo GAMLP](../datasets/gamlp-anuario-catalogo.md) presentan coautorías compuestas (`GAMLP-SMP+INE`, `INE+GAMLP-SMP`, `INE+UDAPE`, `UDAPE+INE`) que deben descomponerse con pesos decimales que suman `1.00` a través de [Normalización de Fuentes GAMLP](../crosswalks/fuentes-gamlp-normalizacion.md) hacia [Fuentes Institucionales](../classifications/fuentes-institucionales-gamlp.md).[^dp-ds][^cw-fuentes]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#gamlp-anuario-catalogo/fuente_codigo`.
[^cw-fuentes]: Correspondencia M:N `crosswalks/fuentes-gamlp-normalizacion.md`.
