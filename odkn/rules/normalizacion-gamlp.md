---
type: Rule
title: Regla de Normalización y Reconciliación del Anuario Estadístico GAMLP
description: Criterios deterministas de resolución de ediciones (anr 4→3→2), decodificación segura, conversión numérica española, mapeo de fuentes y nulificación auditable.
tags:
- rule
- calidad-datos
- gamlp
- normalizacion
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: cat-gamlp
  resource: /datasets/gamlp-anuario-catalogo.md
  title: Catálogo Normalizado GAMLP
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

# Regla de Normalización y Reconciliación del Anuario Estadístico GAMLP

Establece el protocolo reproducible aplicado sobre las **60 series canónicas** del Anuario Estadístico Municipal del GAMLP en [Catálogo GAMLP](../datasets/gamlp-anuario-catalogo.md) y [Observaciones GAMLP](../datasets/gamlp-anuario-observaciones.md):[^cat-gamlp][^obs-gamlp]

- **Resolución de edición más reciente**: `59` series desde `anr=4` y `1` respaldo desde `anr=3` (`2.01.05.csv`, `dab_id=108`), preservando la trazabilidad `dab_id_ref_anr2` (`2..61`).
- **Recuperación de serie duplicada (`dab_id=5`)**: `2.02.01.csv` se recupera desde `anr=4` (`dab_id=168`) con **84** filas válidas.
- **Decodificación segura y separadores**: soporte determinista `utf-8-sig`→`cp1252` (corte actual: `59` UTF-8, `1` UTF-8 BOM, `0` CP1252) y conversión de separador de miles `.` y decimal `,`.
- **Correcciones de encabezados, títulos y celdas**: `3` correcciones de encabezado/unidad (`2.01.05.csv`, `3.03.02.01.06.csv`, `3.01.01.03.01.csv`), `1` corrección tipográfica de título y `15` filas con corrección `Macrodsitrito`→`Macrodistrito`.
- **Normalización de fuentes**: `13` variantes nuevas de `anr=3/4` mapeadas con `0` fallbacks heurísticos, más descomposición `M:N` de coautorías `+` con pesos decimales que suman `1.00` en [Normalización de Fuentes](../crosswalks/fuentes-gamlp-normalizacion.md).
- **Tokens faltantes auditados**: **1701** celdas nulificadas explícitamente (`<empty>`: `1414`, `n.a.`: `126`, `n.d.`: `67`, `n.r.`: `64`, `n.d`: `20`, `n.r`: `9`, `n.a`: `1`).
- **Cero pérdidas silenciosas**: `16783` filas crudas leídas → `16999` observaciones normalizadas emitidas (`silent_drops = 0`).

[^cat-gamlp]: Concepto de dataset `datasets/gamlp-anuario-catalogo.md`.
[^obs-gamlp]: Concepto de dataset `datasets/gamlp-anuario-observaciones.md`.
