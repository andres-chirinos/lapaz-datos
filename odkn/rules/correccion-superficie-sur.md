---
type: Rule
title: Regla de Corrección Geodésica de Superficie del Macrodistrito Sur
description: Sustituye el atributo bruto ha=2305 del Macrodistrito Sur por su superficie geodésica real WGS84 (4.784,77 ha) y documenta los deltas limítrofes entre 2016 y 2020.
tags:
- rule
- geodesia
- territorio
- macrodistritos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: ds-macro
  resource: /datasets/territorio-macrodistritos.md
  title: Territorio Macrodistritos
- id: ds-dist
  resource: /datasets/territorio-distritos.md
  title: Territorio Distritos Municipales
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-28T17:29:18Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Corrección Geodésica de Superficie del Macrodistrito Sur

En la capa oficial WFS `lapaz:macrodistritos_2020`, el polígono del Macrodistrito **Sur** (`cod_macro=5`) cubre íntegramente los distritos municipales 18 (Calacoto), 19 (Ovejuyo) y 21 (Obrajes), pero su atributo `ha` bruto conserva únicamente **`2305.0 ha`** (correspondiente a Calacoto en la edición 2019).

El pipeline calcula la superficie geodésica real (`pyproj.Geod` sobre WGS84 antes de simplificación TopoJSON), corrigiendo Sur a **`4784.77 ha`** (diferencia `+2479.77 ha`, coincidiendo con `D18 + D19 + D21` con delta `0,00 ha`) y orientando los polígonos en orden `CW_CCW` para proyección D3 sin inversión esférica.[^ds-macro][^ds-dist]

### Deltas limítrofes documentados (`sit:distritos2016` vs `lapaz:macrodistritos_2020`)

- **Periférica** (`cod_macro=3`): 2020 = `1717.54 ha`, suma distritos 2016 = `1726.64 ha`, delta = `-9.1 ha`.
- **Mallasa** (`cod_macro=6`): 2020 = `3903.65 ha`, suma distritos 2016 = `3622.74 ha`, delta = `280.91 ha`.
- **Centro** (`cod_macro=7`): 2020 = `480.87 ha`, suma distritos 2016 = `471.76 ha`, delta = `9.11 ha`.

Ver verificación reproducible en [Auditoría Territorial](../computations/auditoria-territorial-superficie.md).

[^ds-macro]: Concepto de dataset `datasets/territorio-macrodistritos.md`.
[^ds-dist]: Concepto de dataset `datasets/territorio-distritos.md`.
