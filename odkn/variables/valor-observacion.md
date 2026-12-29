---
type: Variable
title: Valor Numérico de Observación Estadística (`valor`)
description: Medida numérica normalizada tras la conversión de formato numérico español (separador de miles '.' y decimal ',') y la nulificación auditable de tokens faltantes.
resource: /datasets/datapackage.yaml#gamlp-anuario-observaciones/valor
tags:
- variable
- observaciones
- estadistica
- gamlp
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: dp-ds
  resource: /datasets/datapackage.yaml
  title: Data Package Frictionless de Datasets
- id: rule-norm
  resource: /rules/normalizacion-gamlp.md
  title: Regla de Normalización GAMLP
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Valor Numérico de Observación Estadística (`valor`)

Almacena el valor numérico limpio en [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md) acompañado siempre por `unidad` y por la cadena original `valor_raw`. Los tokens faltantes (`n.d.`, `n.a.`, `n.r.`, vacío) se representan como celda vacía y se auditan en [Regla de Normalización GAMLP](../rules/normalizacion-gamlp.md).[^dp-ds][^rule-norm]

[^dp-ds]: Definición física en `datasets/datapackage.yaml#gamlp-anuario-observaciones/valor`.
[^rule-norm]: Regla de auditoría `rules/normalizacion-gamlp.md`.
