---
type: Rule
title: Regla de Derivación Canónica de Macrodistrito y Reparación de dab_id=133 (Gremiales)
description: Deriva siempre el Macrodistrito a partir del Distrito Municipal oficial (Ley 166/2016), reparando 60 filas corrompidas en 3.02.02.02.06.csv (anr=4).
tags:
- rule
- reparacion
- gamlp
- distritos
- macrodistritos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: cw-dm
  resource: /crosswalks/distritos-a-macrodistritos.md
  title: Crosswalk Distritos a Macrodistritos
- id: obs-gamlp
  resource: /datasets/gamlp-anuario-observaciones.md
  title: Observaciones Normalizadas GAMLP
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Derivación Canónica de Macrodistrito y Reparación de dab_id=133 (Gremiales)

En la edición `anr=4` de la serie `3.02.02.02.06.csv` (`dab_id=133`, *Gremiales*), **60 filas** correspondientes a `Distrito 1` (30 filas) y `Distrito 2` (30 filas) fueron sobrescritas erróneamente en el portal de origen con el Macrodistrito `Mallasa`.

Con base en la autoridad jurídica de la Ley Municipal Autonómica 166/2016 codificada en [Distritos a Macrodistritos](../crosswalks/distritos-a-macrodistritos.md), toda observación con `distrito_codigo` válido deriva determinísticamente su `macrodistrito_codigo` canónico (`Distrito 1` y `Distrito 2` → `Centro (7)`), preservando la etiqueta bruta (`Distrito 1 (Mallasa)`, `Distrito 2 (Mallasa)`) en `unidad_territorial_raw` dentro de [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md).[^cw-dm][^obs-gamlp]

[^cw-dm]: Correspondencia oficial `crosswalks/distritos-a-macrodistritos.md`.
[^obs-gamlp]: Concepto de dataset `datasets/gamlp-anuario-observaciones.md`.
