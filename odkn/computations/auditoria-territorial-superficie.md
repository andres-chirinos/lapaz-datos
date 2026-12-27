---
type: Attested Computation
title: Auditoría Territorial de Superficie Geodésica y Agregación de 23 Distritos a 9 Macrodistritos
description: Consulta DuckDB sancionada que reconcilia la superficie geodésica corregida de los 9 Macrodistritos frente a la suma de sus 23 Distritos Municipales e indicadores espaciales.
runtime: duckdb
parameters:
- name: bundle_dir
  type: string
  description: 'Directorio raíz del paquete ODKN desde donde se resuelven las rutas relativas datasets/*.csv (por defecto: odkn).'
tags:
- computation
- duckdb
- territorio
- geodesia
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
  at: '2026-12-27T03:49:49Z'
x-odkn:
  lineage:
  - relation: prov:used
    path: /datasets/territorio-macrodistritos.md
  - relation: prov:used
    path: /datasets/territorio-distritos.md
  - relation: prov:used
    path: /crosswalks/distritos-a-macrodistritos.md
  relations:
  - predicate: dct:spatial
    ref: wd:Q1491
---

# Auditoría Territorial de Superficie Geodésica y Agregación de 23 Distritos a 9 Macrodistritos

Verifica la consistencia jerárquica entre [Territorio Macrodistritos](../datasets/territorio-macrodistritos.md) y [Territorio Distritos](../datasets/territorio-distritos.md), comprobando la corrección geodésica del Macrodistrito Sur (`4.784,77 ha`) y la suma exacta de los 23 distritos municipales (ver [Regla de Corrección de Superficie Sur](../rules/correccion-superficie-sur.md)).[^ds-macro][^ds-dist]

# Computation

```sql
WITH m AS (
  SELECT
    TRIM(macrodistrito_codigo) AS macro_cod,
    macrodistrito_nombre,
    tipo,
    TRY_CAST(superficie_ha AS DOUBLE) AS macro_ha,
    TRY_CAST(superficie_ha_raw AS DOUBLE) AS macro_ha_raw,
    TRY_CAST(num_distritos AS INTEGER) AS num_distritos_decl,
    TRY_CAST(empresas_seprec AS INTEGER) AS empresas_seprec,
    TRY_CAST(puntos_financieros_asfi AS INTEGER) AS puntos_asfi,
    TRY_CAST(robos_2025 AS INTEGER) AS robos_2025
  FROM read_csv('datasets/territorio_macrodistritos.csv', header=true, all_varchar=true)
),
d AS (
  SELECT
    TRIM(macrodistrito_codigo) AS macro_cod,
    COUNT(*) AS distritos_contados,
    ROUND(SUM(TRY_CAST(superficie_ha AS DOUBLE)), 2) AS suma_distritos_ha
  FROM read_csv('datasets/territorio_distritos.csv', header=true, all_varchar=true)
  GROUP BY 1
)
SELECT
  m.macro_cod,
  m.macrodistrito_nombre,
  m.tipo,
  m.num_distritos_decl,
  d.distritos_contados,
  m.macro_ha,
  m.macro_ha_raw,
  d.suma_distritos_ha,
  ROUND(m.macro_ha - d.suma_distritos_ha, 2) AS delta_2020_vs_2016_ha,
  m.empresas_seprec,
  m.puntos_asfi,
  m.robos_2025
FROM m
LEFT JOIN d ON m.macro_cod = d.macro_cod
ORDER BY CAST(m.macro_cod AS INTEGER);
```

[^ds-macro]: Concepto de dataset `datasets/territorio-macrodistritos.md`.
[^ds-dist]: Concepto de dataset `datasets/territorio-distritos.md`.
