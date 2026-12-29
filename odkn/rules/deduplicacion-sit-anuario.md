---
type: Rule
title: Regla de Deduplicación y Auditoría de Anomalías SIT vs Anuario GAMLP
description: Prioriza entre 57 pares equivalentes del Catálogo SIT y el Anuario GAMLP (sit=40, anuario=17) sin duplicar observaciones.
tags:
- rule
- deduplicacion
- sit
- gamlp
- calidad-datos
- lapaz
- TLP:CLEAR
status: draft
sources:
- id: cw-sit
  resource: /crosswalks/cuadros-sit-a-anuario.md
  title: Crosswalk Cuadros SIT a Anuario
- id: ds-sit-idx
  resource: /datasets/catalogo-sit-indice.md
  title: Índice del Catálogo SIT GAMLP
generated:
  by: lapaz-datos/build-odkn
  at: '2026-12-29T12:49:24Z'
x-odkn:
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Regla de Deduplicación y Auditoría de Anomalías SIT vs Anuario GAMLP

Reconcilia los **615** cuadros del índice SIT (`573` bundles descubiertos; Cap. 1: `4`, Cap. 2: `61`, Cap. 3: `526`, Cap. 4: `24`) con las 60 series del Anuario Estadístico GAMLP, emitiendo **618** registros en [Índice del Catálogo SIT](../datasets/catalogo-sit-indice.md), **66.671** observaciones en [Observaciones SIT](../datasets/catalogo-sit-observaciones.md) y **57** correspondencias en [Crosswalk Cuadros SIT a Anuario](../crosswalks/cuadros-sit-a-anuario.md):[^cw-sit][^ds-sit-idx]

- **Ganadores de deduplicación**: `sit=40` (actualizaciones limpias más recientes incluidas en `catalogo_sit_observaciones` con `codigo_tabla` poblado), `anuario=17` (empates, ediciones más recientes del Anuario o cuadros SIT con etiqueta de año corrupta; excluidos de `catalogo_sit_observaciones`), `solo_sit=558` y `solo_anuario=3`.
- **Medidas no aditivas**: **94** cuadros marcados con `es_tasa_no_aditiva=True` para impedir sumas indebidas sobre tasas, porcentajes o índices.

### Anomalías upstream auditadas en SIT

- `dimension_lista_normalizada`: **5** cuadros/incidencias auditadas.
- `etiqueta_anio_en_dimension`: **82** cuadros/incidencias auditadas.
- `meses_apilados_sin_anio`: **3** cuadros/incidencias auditadas.
- `multilista_omitida`: **17** cuadros/incidencias auditadas.
- `no_numerico_omitido`: **8** cuadros/incidencias auditadas.
- `sin_bundle_en_catalogo`: **42** cuadros/incidencias auditadas.
- `subtotales_filtrados`: **22** cuadros/incidencias auditadas.
- `tabla_directorio_sin_serie_numerica`: **50** cuadros/incidencias auditadas.

[^cw-sit]: Correspondencia XKOS `crosswalks/cuadros-sit-a-anuario.md`.
[^ds-sit-idx]: Concepto de dataset `datasets/catalogo-sit-indice.md`.
